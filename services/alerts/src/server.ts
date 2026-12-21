/** Application HTTP (Express) + WebSocket : construite à partir de ses dépendances pour être testable. */
import { createServer, type Server } from "node:http";
import express, { type NextFunction, type Request, type Response } from "express";
import { Counter, Gauge, Registry, collectDefaultMetrics } from "prom-client";
import { WebSocketServer, type WebSocket } from "ws";
import { z } from "zod";
import { AlertEngine } from "./rules.js";
import { checkOauthState, githubAuthorizeUrl, githubExchange, issueToken, oauthState, verifyToken, type Claims } from "./auth.js";
import type { Store } from "./store.js";
import type { Alert, LiveMessage } from "./types.js";

export interface Config {
  jwtSecret: string;
  githubClientId?: string;
  githubClientSecret?: string;
  publicUrl: string;     // URL publique de ce service (callback OAuth)
  frontUrl?: string;     // où renvoyer le voyageur après connexion (front E8)
  devLogin: boolean;     // connexion sans OAuth, UNIQUEMENT en développement
}

const SubscriptionIn = z.object({
  lines: z.array(z.string().regex(/^C\d{5}$/)).max(30),
  stops: z.array(z.string().max(80)).max(30).default([]),
  categories: z.array(z.enum(["travaux", "greve", "manifestation", "evenement", "accident_personne", "colis_suspect",
    "panne_materiel", "signalisation", "intemperies", "incident_voyageur", "malaise_voyageur"])).default([]),
  notifyRecovery: z.boolean().default(true),
});

export function createAlertsServer(store: Store, cfg: Config, engine = new AlertEngine()) {
  const app = express();
  app.use(express.json());
  // CORS : l'application voyageur (Nuxt) est servie depuis une autre origine.
  app.use((req, res, next) => {
    res.setHeader("Access-Control-Allow-Origin", cfg.frontUrl ?? "*");
    res.setHeader("Access-Control-Allow-Headers", "Authorization, Content-Type");
    res.setHeader("Access-Control-Allow-Methods", "GET, PUT, POST, OPTIONS");
    if (req.method === "OPTIONS") { res.sendStatus(204); return; }
    next();
  });
  const registry = new Registry();
  collectDefaultMetrics({ register: registry });
  const sent = new Counter({ name: "alerts_sent_total", help: "Alertes envoyées", labelNames: ["kind"], registers: [registry] });
  const connected = new Gauge({ name: "alerts_ws_clients", help: "Voyageurs connectés en WebSocket", registers: [registry] });
  const sockets = new Map<string, Set<WebSocket>>();

  const auth = (req: Request, res: Response, next: NextFunction) => {
    const header = req.headers.authorization ?? "";
    try {
      res.locals.user = verifyToken(header.replace(/^Bearer /, ""), cfg.jwtSecret);
      next();
    } catch {
      res.status(401).json({ error: "jeton manquant ou invalide" });
    }
  };

  app.get("/health", (_req, res) => {
    res.json({ status: "ok", oauth: Boolean(cfg.githubClientId), connectedUsers: sockets.size });
  });
  app.get("/metrics", async (_req, res) => {
    res.set("Content-Type", registry.contentType).send(await registry.metrics());
  });

  // --- OAuth2 GitHub -------------------------------------------------------------------------------
  app.get("/auth/github", (_req, res) => {
    if (!cfg.githubClientId) {
      res.status(503).json({ error: "OAuth GitHub non configuré (GITHUB_CLIENT_ID / GITHUB_CLIENT_SECRET)" });
      return;
    }
    res.redirect(githubAuthorizeUrl(cfg.githubClientId, `${cfg.publicUrl}/auth/github/callback`, oauthState(cfg.jwtSecret)));
  });

  app.get("/auth/github/callback", async (req, res) => {
    if (!cfg.githubClientId || !cfg.githubClientSecret) { res.status(503).end(); return; }
    if (!checkOauthState(String(req.query.state ?? ""), cfg.jwtSecret)) {
      res.status(400).json({ error: "paramètre state invalide (CSRF)" });
      return;
    }
    try {
      const user = await githubExchange(String(req.query.code ?? ""), cfg.githubClientId, cfg.githubClientSecret);
      await store.upsertUser(user.id, user.login, "github");
      const token = issueToken({ sub: user.id, name: user.login, provider: "github" }, cfg.jwtSecret);
      if (cfg.frontUrl) res.redirect(`${cfg.frontUrl}#token=${token}`);
      else res.json({ token, user: user.login });
    } catch (e) {
      res.status(502).json({ error: String(e) });
    }
  });

  if (cfg.devLogin) {
    app.post("/auth/dev-login", async (req, res) => {
      const name = String(req.body?.name ?? "voyageur").slice(0, 40);
      await store.upsertUser(`dev:${name}`, name, "dev");
      res.json({ token: issueToken({ sub: `dev:${name}`, name, provider: "dev" }, cfg.jwtSecret) });
    });
  }

  // --- Abonnements et historique ------------------------------------------------------------------
  app.get("/me", auth, (_req, res) => { res.json(res.locals.user as Claims); });

  app.get("/subscriptions", auth, async (_req, res) => {
    const user = res.locals.user as Claims;
    res.json((await store.getSubscription(user.sub)) ?? { userId: user.sub, lines: [], stops: [], categories: [], notifyRecovery: true });
  });

  app.put("/subscriptions", auth, async (req, res) => {
    const parsed = SubscriptionIn.safeParse(req.body);
    if (!parsed.success) { res.status(422).json({ error: parsed.error.flatten() }); return; }
    const sub = { userId: (res.locals.user as Claims).sub, ...parsed.data };
    await store.saveSubscription(sub);
    res.json(sub);
  });

  app.get("/alerts", auth, async (req, res) => {
    const limit = Math.min(Number(req.query.limit ?? 50), 200);
    res.json(await store.alertsFor((res.locals.user as Claims).sub, limit));
  });

  // --- WebSocket : ws://…/ws?token=… ------------------------------------------------------------
  const server: Server = createServer(app);
  const wss = new WebSocketServer({ server, path: "/ws" });
  wss.on("connection", (ws, req) => {
    let claims: Claims;
    try {
      claims = verifyToken(new URL(req.url ?? "", "http://x").searchParams.get("token") ?? "", cfg.jwtSecret);
    } catch {
      ws.close(4401, "jeton invalide");
      return;
    }
    const set = sockets.get(claims.sub) ?? new Set();
    set.add(ws);
    sockets.set(claims.sub, set);
    connected.set(sockets.size);
    ws.send(JSON.stringify({ type: "hello", user: claims.name }));
    ws.on("close", () => {
      set.delete(ws);
      if (!set.size) sockets.delete(claims.sub);
      connected.set(sockets.size);
    });
  });

  /** Traite un message du flux live (Redis) : calcule, dédoublonne, stocke et pousse les alertes. */
  async function handleLive(msg: LiveMessage): Promise<Alert[]> {
    const subs = await store.subscriptionsForLine(msg.data?.line_ref, msg.data?.stop_id);
    const alerts = await store.saveAlerts(engine.evaluate(msg, subs));
    for (const a of alerts) {
      sent.inc({ kind: a.kind });
      for (const ws of sockets.get(a.userId) ?? []) ws.send(JSON.stringify({ type: "alert", alert: a }));
    }
    return alerts;
  }

  return { app, server, handleLive };
}
