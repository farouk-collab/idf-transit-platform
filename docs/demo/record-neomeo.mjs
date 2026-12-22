// Enregistre la vidéo de démo de Neomeo, l'application voyageur d'IDF Transit Platform (pile locale déjà lancée).
// Usage : pile lancée (profils streaming + ui + ml), puis : npm i playwright && node docs/demo/record-neomeo.mjs <dossier>
import { chromium } from "playwright";

const OUT = process.argv[2];
const API = "http://127.0.0.1:8010";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function caption(page, text) {
  await page.evaluate((t) => {
    let el = document.getElementById("__demo_caption");
    if (!el) {
      el = document.createElement("div");
      el.id = "__demo_caption";
      Object.assign(el.style, {
        position: "fixed", left: "50%", bottom: "24px", transform: "translateX(-50%)", zIndex: 999999,
        background: "rgba(15,23,42,.92)", color: "#fff", padding: "10px 18px", borderRadius: "10px",
        font: "600 20px system-ui, sans-serif", maxWidth: "88%", textAlign: "center", pointerEvents: "none",
        boxShadow: "0 6px 24px rgba(0,0,0,.35)",
      });
      document.body.appendChild(el);
    }
    el.textContent = t;
  }, text);
}

async function smoothScroll(page, total, steps = 30, pause = 120) {
  for (let i = 0; i < steps; i++) {
    await page.mouse.wheel(0, total / steps);
    await sleep(pause);
  }
}

async function token(user) {
  const r = await fetch(`${API}/auth/token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ username: user, password: user }),
  });
  return (await r.json()).access_token;
}

// CHROME_PATH : un Chromium déjà installé, si la version attendue par Playwright n'est pas téléchargée.
const browser = await chromium.launch(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {});
const context = await browser.newContext({
  viewport: { width: 1280, height: 720 },
  recordVideo: { dir: OUT, size: { width: 1280, height: 720 } },
  locale: "fr-FR",
  timezoneId: "Europe/Paris",
});
const page = await context.newPage();

async function card(title, lines, ms) {
  await page.setContent(`<html><body style="margin:0;height:100vh;display:flex;flex-direction:column;align-items:center;justify-content:center;background:#0f172a;color:#fff;font-family:system-ui,sans-serif;text-align:center">
  <div style="font-size:56px;font-weight:800;letter-spacing:-1px">${title}</div>
  ${lines.map((l, i) => `<div style="font-size:${i ? 20 : 26}px;margin-top:${i ? 8 : 16}px;color:${i ? "#94a3b8" : "#cbd5e1"}">${l}</div>`).join("")}
</body></html>`);
  await sleep(ms);
}
await card("Neomeo", ["L'appli qui vous dit si vous arriverez vraiment à l'heure", "Métro, RER, train, tram, bus · marche, vélo, voiture · Île-de-France"], 4500);

async function typeStation(label, text, exact) {
  const box = page.getByRole("textbox", { name: label });
  await box.fill("");
  await box.pressSequentially(text, { delay: 70 });
  await sleep(1000);
  const opts = page.locator(".suggest button", exact ? { hasText: exact } : {});
  await opts.first().click();
  await sleep(500);
}
await page.goto("http://127.0.0.1:8040", { waitUntil: "networkidle" });
await caption(page, "Application voyageur (Nuxt, PWA) : métro, RER, train, tram et 1 953 lignes de bus");
await sleep(3500);
await typeStation("Départ", "Châtelet", /^Châtelet$/);
await typeStation("Arrivée", "La Défense");
await page.click('button.primary:has-text("Rechercher")');
await page.waitForSelector(".options .option", { timeout: 30000 });
await caption(page, "Chaque trajet affiche sa fiabilité : ponctualité historique de chaque ligne à cette heure (dbt)");
await sleep(5500);
await page.click('button:has-text("Plus fiable")');
await caption(page, "« Plus fiable » : le trajet le plus sûr d'arriver à l'heure, pas seulement le plus court");
await sleep(5000);
await page.locator(".rel-line").first().scrollIntoViewIfNeeded();
await caption(page, "Détail par tronçon : % de trains à l'heure, retard habituel, état de la ligne en direct (Flink)");
await sleep(5000);
const others = page.locator("h2:has-text('Autrement') + .options .option");
await others.first().waitFor({ timeout: 20000 });
await others.nth(1).scrollIntoViewIfNeeded();
await caption(page, "Le même trajet à pied, à vélo ou en voiture (routeur OpenStreetMap), avec le CO₂");
await sleep(2500);
await others.nth(1).click();
await sleep(3500);
await others.nth(2).click();
await sleep(3500);
// Trajet plus long : heure de départ choisie, plusieurs correspondances, marche entre stations.
await page.click("button.back");
await sleep(800);
await typeStation("Départ", "Nation", /^Nation$/);
await typeStation("Arrivée", "Orly 4");
await page.selectOption('select[aria-label="Heure de départ"]', "tomorrow");
await page.fill('input[aria-label="Heure"]', "08:30");
await caption(page, "Heure de départ au choix : aujourd'hui ou demain");
await sleep(2500);
await page.click('button.primary:has-text("Rechercher")');
await page.waitForSelector(".options .option", { timeout: 60000 });
await caption(page, "Calcul en mémoire (Connection Scan Algorithm) : jusqu'à 3 correspondances, à pied entre stations proches");
await sleep(5500);
await page.locator(".timeline li.walk").first().scrollIntoViewIfNeeded();
await caption(page, "Chaque correspondance à pied est détaillée et tracée sur la carte");
await sleep(4500);
await page.locator("nav button", { hasText: "Départs" }).click();
await page.getByLabel("Rechercher une station").fill("");
await page.getByLabel("Rechercher une station").pressSequentially("Gare de Lyon", { delay: 70 });
await sleep(1000);
await page.locator(".suggest button").first().click();
await caption(page, "Prochains départs d'une station : métro, RER et bus, sur les horaires GTFS du jour");
await sleep(5000);

// Alertes : le voyageur suit ses lignes, un opérateur annonce une grève, l'alerte arrive en direct.
await page.locator("nav button", { hasText: "Favoris" }).click();
await caption(page, "Connexion GitHub OAuth2 (ou pseudo en développement) pour suivre ses lignes");
await page.fill('input[placeholder^="ou un pseudo"]', `lea-${Date.now() % 100000}`);
await sleep(1500);
await page.locator("form.dev button").first().click();
await page.locator('button.link:has-text("Modifier")').click();
await caption(page, "Le voyageur suit le RER B et le métro 14");
await sleep(1200);
for (const ref of ["C01743", "C01384"]) {
  const pick = page.locator("label.pick", { has: page.locator(`input[value="${ref}"]`) });
  if (await pick.count()) { await pick.scrollIntoViewIfNeeded(); await pick.click(); }
  await sleep(800);
}
await page.locator('button.primary:has-text("Enregistrer")').first().click();
await sleep(1500);
await page.locator("button.round[aria-label^='Alertes']").click();
await caption(page, "Un opérateur annonce une grève sur le RER B…");
await sleep(2500);
const op = await token("operateur");
await fetch(`${API}/disruptions`, {
  method: "POST",
  headers: { "Content-Type": "application/json", Authorization: `Bearer ${op}` },
  body: JSON.stringify({
    line_ref: "C01743", category: "greve", effect: "reduced_service",
    message: "Mouvement social : 1 train sur 2 demain matin", starts_in_min: 720, duration_min: 360,
  }),
});
await sleep(2000);
await caption(page, "… et l'alerte arrive en direct (Kafka → API → Redis → service Node.js → WebSocket)");
await sleep(6000);

await card("Neomeo", ["Fiabilité de chaque trajet · alertes en direct · tous les modes", "Kafka · Flink · dbt · MLflow · FastAPI · Nuxt", "github.com/farouk-collab/idf-transit-platform", "Ayinde Farouk SALAMI"], 5500);

await context.close();
await browser.close();
console.log("ok");
