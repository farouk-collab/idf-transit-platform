/** Point d'entrée : MongoDB + abonnement Redis au canal `transit:live` publié par l'API. */
import { createClient } from "redis";
import { createAlertsServer } from "./server.js";
import { MongoStore } from "./store.js";

const env = process.env;
const store = new MongoStore(env.MONGO_URI ?? "mongodb://transit:transit@mongodb:27017", env.MONGO_DB ?? "transit");
await store.connect();

const { server, handleLive } = createAlertsServer(store, {
  jwtSecret: env.JWT_SECRET ?? "dev-secret-change-me",
  githubClientId: env.GITHUB_CLIENT_ID || undefined,
  githubClientSecret: env.GITHUB_CLIENT_SECRET || undefined,
  publicUrl: env.PUBLIC_URL ?? "http://127.0.0.1:8020",
  frontUrl: env.FRONT_URL || undefined,
  devLogin: env.ALERTS_DEV_LOGIN === "true",
});

const subscriber = createClient({ url: env.REDIS_URL ?? "redis://redis:6379/0" });
subscriber.on("error", (e) => console.error("[alerts] Redis :", e.message));
await subscriber.connect();
await subscriber.subscribe("transit:live", async (raw) => {
  try {
    const alerts = await handleLive(JSON.parse(raw));
    if (alerts.length) console.log(`[alerts] ${alerts.length} alerte(s) : ${alerts[0].title}`);
  } catch (e) {
    console.error("[alerts] message ignoré :", e);
  }
});

const port = Number(env.PORT ?? 8020);
server.listen(port, () => console.log(`[alerts] prêt sur :${port}, abonné à transit:live`));
for (const sig of ["SIGINT", "SIGTERM"]) process.on(sig, async () => { await subscriber.quit(); server.close(); process.exit(0); });
