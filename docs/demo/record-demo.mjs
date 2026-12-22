// Enregistre la vidéo de démo d'IDF Transit Platform (pile locale déjà lancée).
// Usage : pile lancée (profils streaming + ui), puis : npm i playwright && node docs/demo/record-demo.mjs <dossier>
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

// 1. Console d'exploitation
await page.goto("http://127.0.0.1:8030", { waitUntil: "networkidle" });
await page.waitForSelector(".leaflet-container", { timeout: 60000 });
await sleep(2500);
await caption(page, "Console d'exploitation — 46 lignes réelles d'Île-de-France, état calculé en direct par Flink");
await sleep(6000);
await caption(page, "Lignes triées par gravité et fil des perturbations : travaux, grèves, manifestations, accidents…");
await smoothScroll(page, 700);
await sleep(4500);
await caption(page, "Analyse dbt : impact de chaque type de perturbation, qualité de la détection, ponctualité");
await smoothScroll(page, 900);
await sleep(5000);

// 2. Application voyageur Neomeo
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
await caption(page, "Neomeo, l'application voyageur (Nuxt, PWA) : métro, RER, train, tram et 1 953 lignes de bus");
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

// 3. Back-office Django
await page.goto("http://127.0.0.1:8050/admin/login/", { waitUntil: "networkidle" });
await page.fill("#id_username", "admin");
await page.fill("#id_password", "admin");
await page.click('input[type="submit"]');
await page.goto("http://127.0.0.1:8050/admin/reseau/", { waitUntil: "networkidle" }).catch(() => {});
await caption(page, "Back-office Django : référentiel GTFS, journal des perturbations, annonces planifiées");
await sleep(3500);
await page.getByRole("link", { name: "Perturbations", exact: true }).click();
await page.waitForLoadState("networkidle");
await caption(page, "Journal des perturbations, filtrable par type (grève, travaux, accident…)");
await sleep(5000);

// 4. API et Flink
await page.goto(`${API}/docs`, { waitUntil: "networkidle" });
await caption(page, "API FastAPI : REST, WebSocket, JWT, cache Redis, prédiction du modèle MLflow");
await sleep(5000);
await page.goto("http://127.0.0.1:8091/#/job/running", { waitUntil: "networkidle" });
await sleep(1500);
await caption(page, "Job Flink SQL en continu : détecte les lignes interrompues sans lire les incidents déclarés");
await sleep(5000);
await page.setContent(`<html><body style="margin:0;height:100vh;display:flex;flex-direction:column;align-items:center;justify-content:center;background:#0f172a;color:#fff;font-family:system-ui,sans-serif;text-align:center">
  <div style="font-size:44px;font-weight:700">IDF Transit Platform</div>
  <div style="font-size:22px;margin-top:14px;color:#cbd5e1">Kafka · Flink · Dagster · dbt · MLflow · Airflow · FastAPI · Node.js · React · Nuxt · Django</div>
  <div style="font-size:22px;margin-top:6px;color:#cbd5e1">Metabase · Power BI · Nginx · Prometheus · Grafana · Kubernetes · Terraform AWS</div>
  <div style="font-size:24px;margin-top:34px;color:#38bdf8">github.com/farouk-collab/idf-transit-platform</div>
  <div style="font-size:15px;margin-top:18px;color:#64748b">Ayinde Farouk SALAMI</div>
</body></html>`);
await sleep(5000);

await context.close();
await browser.close();
console.log("ok");
