import request from "supertest";
import { describe, expect, it } from "vitest";
import { checkOauthState, issueToken, oauthState, githubExchange } from "../src/auth.js";
import { createAlertsServer } from "../src/server.js";
import { MemoryStore } from "../src/store.js";

const SECRET = "test-secret";
const cfg = { jwtSecret: SECRET, publicUrl: "http://alerts", devLogin: true };

describe("API du service d'alertes", () => {
  it("refuse sans jeton, accepte un jeton de l'API Python (même secret)", async () => {
    const { app } = createAlertsServer(new MemoryStore(), cfg);
    await request(app).get("/subscriptions").expect(401);
    const pyToken = issueToken({ sub: "lecteur", provider: "api", role: "viewer" }, SECRET);
    const me = await request(app).get("/me").set("Authorization", `Bearer ${pyToken}`).expect(200);
    expect(me.body.sub).toBe("lecteur");
  });

  it("abonnement validé, puis alerte stockée une seule fois", async () => {
    const store = new MemoryStore();
    const { app, handleLive } = createAlertsServer(store, cfg);
    const { body } = await request(app).post("/auth/dev-login").send({ name: "farouk" }).expect(200);
    const auth = { Authorization: `Bearer ${body.token}` };
    await request(app).put("/subscriptions").set(auth).send({ lines: ["pas-un-code"] }).expect(422);
    await request(app).put("/subscriptions").set(auth).send({ lines: ["C01743", "C01384"], categories: ["greve", "travaux"] }).expect(200);

    const msg = { type: "disruption", data: { disruption_id: "D1", line_ref: "C01743", line_name: "RER B", category: "greve",
                                               status: "announced", severity: "major", message: "1 train sur 2" } };
    expect(await handleLive(msg)).toHaveLength(1);
    expect(await handleLive(msg)).toHaveLength(0); // même événement rejoué : pas de doublon
    const alerts = await request(app).get("/alerts").set(auth).expect(200);
    expect(alerts.body[0].title).toBe("Annoncé — Grève sur RER B");
  });

  it("OAuth : 503 si non configuré, redirection GitHub sinon", async () => {
    await request(createAlertsServer(new MemoryStore(), cfg).app).get("/auth/github").expect(503);
    const { app } = createAlertsServer(new MemoryStore(), { ...cfg, githubClientId: "abc", githubClientSecret: "x" });
    const r = await request(app).get("/auth/github").expect(302);
    expect(r.headers.location).toMatch(/^https:\/\/github\.com\/login\/oauth\/authorize\?client_id=abc/);
    await request(app).get("/auth/github/callback?code=1&state=falsifie").expect(400);
  });

  it("le state OAuth est signé et vérifié", () => {
    expect(checkOauthState(oauthState(SECRET), SECRET)).toBe(true);
    expect(checkOauthState(oauthState("autre"), SECRET)).toBe(false);
  });

  it("échange du code GitHub (réseau simulé)", async () => {
    const fake = (async (url: string) => ({
      json: async () => (url.includes("access_token") ? { access_token: "t" } : { id: 42, login: "farouk-collab" }),
    })) as unknown as typeof fetch;
    expect(await githubExchange("code", "id", "secret", fake)).toEqual({ id: "github:42", login: "farouk-collab" });
  });
});
