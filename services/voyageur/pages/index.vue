<script setup lang="ts">
import {
  CATEGORIES, MODE_LABEL, STATE_LABEL, STATE_RANK, clock, formatWait, groupByMode, lineLabel, minutesUntil,
  parisSeconds, reliabilityTone, timeAgo, toggleFavorite, type FavoriteTrip, type Line, type LineState,
} from "~/utils/lines";
import type { Departure, Endpoint, Journey, OtherMode, Stop, When } from "~/composables/useNetwork";

type Tab = "itineraire" | "departs" | "trafic" | "favoris";
/** Une station, ou un point : adresse (Base Adresse Nationale) ou position du téléphone. */
type Place = Stop & { ids: string[]; kind?: "stop" | "address" | "here" };

const { token, user, alerts, connected, restore, loginGithub, loginDev, logout, getSubscription, saveSubscription, start } = useAlerts();
const { lines, network, disruptions, live, load, searchStops, departures, geocode, journeys, otherModes } = useNetwork();

const tab = ref<Tab>("itineraire");
const mapMode = ref<"trajet" | "reseau">("trajet");
const toast = ref("");
const error = ref("");
const now = ref(Date.now());
const drawer = ref(false);
const picker = ref(false);
const notifState = ref(typeof Notification === "undefined" ? "unsupported" : Notification.permission);

// --- Ambiance -------------------------------------------------------------------------------------
const theme = ref("riviera");
const THEME_NAMES: Record<string, string> = { riviera: "Riviera", minuit: "Minuit", crepuscule: "Crépuscule" };
watch(theme, (t) => {
  document.documentElement.dataset.theme = t;
  localStorage.setItem("neomeo-theme", t);
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", getComputedStyle(document.body).backgroundColor);
});

// --- Recherche de stations (partagée par l'itinéraire et les départs) ------------------------------
async function findPlaces(q: string): Promise<Place[]> {
  // L'API renvoie une ligne par station, avec tous ses quais (un identifiant par ligne et par sens).
  const found = await searchStops(q.trim()).catch(() => []);
  return found.map((s) => ({ ...s, ids: s.stop_ids ?? [s.stop_id], kind: "stop" as const }));
}
/** Stations d'abord, puis les adresses qui correspondent. */
async function findPlacesAndAddresses(q: string): Promise<Place[]> {
  const [stations, addresses] = await Promise.all([
    findPlaces(q),
    q.trim().length >= 4 ? geocode(q.trim()).catch(() => []) : Promise.resolve([]),
  ]);
  return [...stations.slice(0, 4), ...addresses.slice(0, 3).map((a) => ({
    stop_id: `adr:${a.label}`, name: a.label, lat: a.lat, lon: a.lon, ids: [], kind: "address" as const,
  }))];
}
async function placeNamed(name: string): Promise<Place | null> {
  return (await findPlaces(name)).find((p) => p.name === name) ?? null;
}
function useAutocomplete(withAddresses = false) {
  const text = ref("");
  const place = ref<Place | null>(null);
  const results = ref<Place[]>([]);
  let timer: ReturnType<typeof setTimeout> | undefined;
  watch(text, (q) => {
    clearTimeout(timer);
    if (q === place.value?.name) { results.value = []; return; }
    if (place.value && place.value.kind !== "stop") place.value = null;   // adresse modifiée : à rechoisir
    if (q.trim().length < 2) { results.value = []; return; }
    timer = setTimeout(async () => { results.value = await (withAddresses ? findPlacesAndAddresses(q) : findPlaces(q)); }, 250);
  });
  function choose(p: Place) { place.value = p; text.value = p.name; results.value = []; }
  /** Ce que l'API attend : le nom d'une station, ou un point avec ses coordonnées. */
  const endpoint = (): Endpoint => (place.value && place.value.kind !== "stop" && place.value.name === text.value
    ? { name: place.value.name, lat: place.value.lat, lon: place.value.lon } : { name: text.value.trim() });
  const isPoint = computed(() => !!place.value && place.value.kind !== "stop" && place.value.name === text.value);
  return { text, place, results, choose, endpoint, isPoint };
}

// --- Itinéraire ------------------------------------------------------------------------------------
const from = useAutocomplete(true);
const to = useAutocomplete(true);
const options = ref<Journey[]>([]);
const chosen = ref(0);
const sortBy = ref<"rapide" | "fiable">("rapide");
const others = ref<OtherMode[]>([]);
const otherShown = ref<OtherMode | null>(null);
const searching = ref(false);
// Heure : partir maintenant, partir à une heure, ou arriver avant une heure (aujourd'hui ou demain).
const whenMode = ref<"now" | "today" | "tomorrow" | "arrive-today" | "arrive-tomorrow">("now");
const whenAt = ref("08:30");
const when = (): When | null => {
  if (whenMode.value === "now") return null;
  const arrive = whenMode.value.startsWith("arrive-");
  return { day: whenMode.value.replace("arrive-", "") as When["day"], at: whenAt.value, arrive };
};
// Depuis une adresse ou une position : rejoindre les transports à pied ou à vélo.
const access = ref<"walk" | "bike">("walk");
const locating = ref(false);
function locateMe() {
  if (!("geolocation" in navigator)) { error.value = "Ce navigateur ne donne pas la position."; return; }
  locating.value = true; error.value = "";
  navigator.geolocation.getCurrentPosition((pos) => {
    locating.value = false;
    from.choose({ stop_id: "here", name: "Ma position", lat: pos.coords.latitude, lon: pos.coords.longitude, ids: [], kind: "here" });
  }, () => { locating.value = false; error.value = "Position indisponible : autorise la localisation ou tape une adresse."; },
  { enableHighAccuracy: true, timeout: 10000 });
}
const showResult = ref(false);
const journey = computed(() => options.value[chosen.value] ?? null);
const favorites = ref<FavoriteTrip[]>([]);
const isFavorite = computed(() => favorites.value.some((f) => f.from === from.text.value && f.to === to.text.value));
const ACTIVE = (m: string | null) => m === "walk" || m === "bike";

function swap() {
  const [p, t] = [from.place.value, from.text.value];
  from.place.value = to.place.value; from.text.value = to.text.value;
  to.place.value = p; to.text.value = t;
  from.results.value = []; to.results.value = [];
}

async function searchJourney() {
  if (from.text.value.trim().length < 2 || to.text.value.trim().length < 2) return;
  searching.value = true; error.value = "";
  try {
    const [o, f] = [from.endpoint(), to.endpoint()];
    options.value = await journeys(o, f, sortBy.value, when(), from.isPoint.value ? access.value : "walk");
    chosen.value = 0; otherShown.value = null; others.value = [];
    otherModes(o, f).then((x) => { others.value = x; }).catch(() => { others.value = []; });
    showResult.value = true;
    mapMode.value = "trajet";
    if (!options.value.length) {
      error.value = when()?.arrive ? "Aucun trajet n'arrive à temps : essaie une heure plus tardive."
        : "Aucun trajet trouvé dans les trois heures suivant le départ.";
    }
  } catch (e) { error.value = String(e); } finally { searching.value = false; }
}

function toggleFav() {
  const pt = (e: Endpoint) => (e.lat !== undefined && e.lon !== undefined ? { lat: e.lat, lon: e.lon } : undefined);
  favorites.value = toggleFavorite(favorites.value, { from: from.text.value, to: to.text.value, fromPt: pt(from.endpoint()), toPt: pt(to.endpoint()) });
  localStorage.setItem("neomeo-favorites", JSON.stringify(favorites.value));
  flash(isFavorite.value ? "Trajet ajouté aux favoris" : "Trajet retiré des favoris");
}
function removeFav(f: FavoriteTrip) {
  favorites.value = favorites.value.filter((x) => !(x.from === f.from && x.to === f.to));
  localStorage.setItem("neomeo-favorites", JSON.stringify(favorites.value));
}
async function openFav(f: FavoriteTrip) {
  tab.value = "itineraire";
  const asPlace = (name: string, p?: { lat: number; lon: number }): Place | null =>
    (p ? { stop_id: `adr:${name}`, name, lat: p.lat, lon: p.lon, ids: [], kind: "address" } : null);
  from.place.value = asPlace(f.from, f.fromPt); from.text.value = f.from;
  to.place.value = asPlace(f.to, f.toPt); to.text.value = f.to;
  await nextTick();
  from.results.value = []; to.results.value = [];
  await searchJourney();
}
async function resort(by: "rapide" | "fiable") {
  sortBy.value = by;
  options.value = await journeys(from.endpoint(), to.endpoint(), by, when(), from.isPoint.value ? access.value : "walk");
  chosen.value = 0; otherShown.value = null;
}
const probableArrival = (j: Journey) => j.arrival_s + (j.reliability?.expected_delay_s ?? 0);
const OTHER_ICON: Record<string, string> = { foot: "🚶", bike: "🚲", car: "🚗" };
const activeLabel = (l: { mode: string | null; walk_s?: number }) => `${l.mode === "bike" ? "Vélo" : "Marche"} ${walkMin(l)} min`;
const OTHER_COLOR: Record<string, string> = { foot: "#7c8aa5", bike: "#16a34a", car: "#ef6c00" };
const legLabel = (j: Journey) => (j.transfers === 0 ? "Direct" : `${j.transfers} correspondance${j.transfers > 1 ? "s" : ""}`);
const stopsCount = (j: Journey) => j.legs.reduce((n, l) => n + (ACTIVE(l.mode) ? 0 : l.stops.length - 1), 0);
const walkMin = (l: { walk_s?: number }) => Math.max(1, Math.round((l.walk_s ?? 60) / 60));

// Prochains départs à la station de départ (aperçu sur l'écran d'itinéraire).
const originBoards = ref<Departure[]>([]);
watch(() => from.place.value, async (p) => { originBoards.value = p?.kind === "stop" ? await loadBoards(p) : []; });

// --- Départs --------------------------------------------------------------------------------------
const station = useAutocomplete();
const stationBoards = ref<Departure[]>([]);
watch(() => station.place.value, async (p) => { stationBoards.value = p ? await loadBoards(p) : []; });

async function loadBoards(p: Place): Promise<Departure[]> {
  const all = await Promise.all(p.ids.slice(0, 8).map((id) => departures(id).catch(() => [] as Departure[])));
  return all.flat().sort((a, b) => a.departure_time.localeCompare(b.departure_time, "fr", { numeric: true }));
}
/** Un panneau par (ligne, direction) : attente du prochain et du suivant. */
function boardsOf(list: Departure[], max: number) {
  const nowS = parisSeconds(new Date(now.value));
  const map = new Map<string, { d: Departure; waits: number[] }>();
  for (const d of list) {
    const key = `${d.line_ref}|${d.headsign}`;
    const entry = map.get(key) ?? { d, waits: [] };
    entry.waits.push(minutesUntil(d.departure_time, nowS));
    map.set(key, entry);
  }
  return [...map.values()].slice(0, max);
}
function seeAllDepartures() {
  if (from.place.value?.kind === "stop") station.choose(from.place.value);
  tab.value = "departs";
}

// --- Info trafic ----------------------------------------------------------------------------------
const selected = ref<string | null>(null);
const modeFilter = ref<"all" | Line["mode"]>("all");
const visibleLines = computed(() =>
  lines.value
    .filter((l) => l.short_name !== "TER" && (modeFilter.value === "all" || l.mode === modeFilter.value))
    .sort((a, b) => STATE_RANK[(a.state ?? "normal") as LineState] - STATE_RANK[(b.state ?? "normal") as LineState]
      || a.mode.localeCompare(b.mode) || a.short_name.localeCompare(b.short_name, "fr", { numeric: true })),
);
const counts = computed(() => {
  const c = { interrompu: 0, perturbe: 0, ralenti: 0 } as Record<string, number>;
  for (const l of lines.value) if (l.state && l.state in c) c[l.state]++;
  return c;
});
const selectedLine = computed(() => lines.value.find((l) => l.line_ref === selected.value) ?? null);
const lineDisruptions = (ref: string) => disruptions.value.filter((d) => d.line_ref === ref && d.last_status !== "closed").slice(0, 4);
const stateOf = (l: Line) => (l.state ?? "normal") as LineState;
const lineOf = (ref: string | null) => lines.value.find((l) => l.line_ref === ref);
function selectLine(ref: string) {
  selected.value = selected.value === ref ? null : ref;
  mapMode.value = selected.value ? "trajet" : "reseau";
}
function onMapSelect(ref: string) { tab.value = "trafic"; selected.value = ref; mapMode.value = "trajet"; }

const CATEGORY_TAG: Record<string, string> = {
  travaux: "Travaux", greve: "Grève", manifestation: "Manifestation", evenement: "Événement",
  accident_personne: "Accident", colis_suspect: "Bagage abandonné", panne_materiel: "Panne",
  signalisation: "Signalisation", intemperies: "Intempéries", incident_voyageur: "Incident", malaise_voyageur: "Malaise",
};
const STATUS_TAG: Record<string, string> = { announced: "Prévu", open: "En cours", closed: "Terminé" };

// --- Carte : ce qu'elle montre selon l'onglet -------------------------------------------------------
const mapJourney = computed(() => (tab.value === "itineraire" && showResult.value && journey.value && !otherShown.value ? journey.value.legs : null));
const mapPath = computed(() => (tab.value === "itineraire" && showResult.value && otherShown.value
  ? { points: otherShown.value.geometry, color: OTHER_COLOR[otherShown.value.mode], label: otherShown.value.label } : null));
const mapSelected = computed(() => (tab.value === "trafic" ? selected.value : null));
const mapStop = computed(() => (tab.value === "departs" ? station.place.value : null));

// --- Session, lignes suivies et alertes ----------------------------------------------------------
const followed = ref<string[]>([]);
const categories = ref<string[]>([]);
const notifyRecovery = ref(true);
const devName = ref("");
const editLines = ref(false);

async function initSession() {
  if (!token.value) return;
  try {
    await start();
    const sub = await getSubscription();
    followed.value = sub.lines; categories.value = sub.categories; notifyRecovery.value = sub.notifyRecovery;
  } catch (e) {
    if (!String(e).includes("session expirée")) error.value = String(e); // jeton expiré : session fermée sans bruit
  }
}
async function devLogin() {
  if (!devName.value.trim()) return;
  try { await loginDev(devName.value.trim()); await initSession(); } catch (e) { error.value = String(e); }
}
async function save(message = "Réglages enregistrés") {
  try {
    await saveSubscription({ lines: followed.value, stops: [], categories: categories.value, notifyRecovery: notifyRecovery.value });
    flash(`${message} · ${followed.value.length} ligne(s) suivie(s)`);
  } catch (e) { error.value = String(e); }
}
async function toggleFollow(ref: string) {
  if (!token.value) { drawer.value = true; flash("Connecte-toi pour suivre une ligne"); return; }
  followed.value = followed.value.includes(ref) ? followed.value.filter((x) => x !== ref) : [...followed.value, ref];
  await save(followed.value.includes(ref) ? "Ligne suivie" : "Ligne retirée");
}
async function askNotifications() { notifState.value = await Notification.requestPermission(); }
function flash(msg: string) { toast.value = msg; setTimeout(() => { toast.value = ""; }, 3500); }

onMounted(async () => {
  theme.value = localStorage.getItem("neomeo-theme") ?? "riviera";
  document.documentElement.dataset.theme = theme.value;
  favorites.value = JSON.parse(localStorage.getItem("neomeo-favorites") ?? "null")
    ?? [{ from: "Gare de Lyon", to: "Saint-Lazare" }, { from: "Gare du Nord", to: "Gare de Lyon" }];
  restore();
  try { await load(); } catch (e) { error.value = "API injoignable : " + String(e); }
  const [a, b] = await Promise.all([placeNamed("Gare de Lyon"), placeNamed("Saint-Lazare")]);
  if (a && !from.place.value) from.choose(a);
  if (b && !to.place.value) to.choose(b);
  await initSession();
  setInterval(() => { now.value = Date.now(); }, 20_000);
});

const TABS: { id: Tab; label: string; icon: string }[] = [
  { id: "itineraire", label: "Itinéraire", icon: "M6 3h7a4 4 0 0 1 0 8H9a4 4 0 0 0 0 8h9M4 3a2 2 0 1 0 0 .01M20 19a2 2 0 1 0 0 .01" },
  { id: "departs", label: "Départs", icon: "M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z" },
  { id: "trafic", label: "Trafic", icon: "M4 20v-4M10 20v-9M16 20V8M22 20V4" },
  { id: "favoris", label: "Favoris", icon: "M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01z" },
];
const THEME_SWATCH: Record<string, [string, string]> = {
  riviera: ["#1455dc", "#19b3a6"], minuit: ["#c0fa64", "#9b6bff"], crepuscule: ["#ffad8b", "#d7a6ff"],
};
</script>

<template>
  <div class="app">
    <header class="top">
      <NeomeoLogo />
      <nav aria-label="Sections">
        <button v-for="t in TABS" :key="t.id" :class="{ active: tab === t.id }" @click="tab = t.id">
          <svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path :d="t.icon" /></svg>
          <span>{{ t.label }}</span>
        </button>
      </nav>
      <div class="right">
        <span :class="['live', live && 'on']"><i />{{ live ? "En direct" : "Reconnexion…" }}</span>
        <button class="theme-btn" aria-label="Changer d'ambiance" @click="picker = true">
          <span class="swatch"><i :style="{ background: THEME_SWATCH[theme][0] }" /><i :style="{ background: THEME_SWATCH[theme][1] }" /></span>
          <b>{{ THEME_NAMES[theme] }}</b>
          <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M6 9l6 6 6-6" /></svg>
        </button>
        <button class="round" :aria-label="'Alertes (' + alerts.length + ')'" @click="drawer = !drawer">
          <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.94 1.94 0 0 0 3.4 0" /></svg>
          <span v-if="alerts.length" class="dot">{{ alerts.length > 99 ? "99+" : alerts.length }}</span>
        </button>
        <button v-if="token" class="round who" :title="'Se déconnecter (' + user + ')'" @click="logout">
          {{ (user ?? "?").slice(0, 1).toUpperCase() }}
        </button>
      </div>
    </header>

    <div class="body">
      <aside class="panel">
        <p v-if="error" class="error">{{ error }}</p>

        <!-- ITINÉRAIRE -->
        <section v-if="tab === 'itineraire' && !showResult">
          <HeroCard />
          <div class="trip" style="margin-top: 18px">
            <div class="field">
              <span class="ic"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.5"><circle cx="12" cy="12" r="7" /></svg></span>
              <label>Départ<input v-model="from.text.value" placeholder="Une station ou une adresse" autocomplete="off"></label>
              <button class="locate" :disabled="locating" title="Partir de ma position" aria-label="Partir de ma position" @click="locateMe">
                <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3.5" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3" /><circle cx="12" cy="12" r="7.5" /></svg>
              </button>
              <ul v-if="from.results.value.length" class="suggest">
                <li v-for="p in from.results.value" :key="p.stop_id"><button @click="from.choose(p)"><span class="kind">{{ p.kind === "address" ? "📍" : "🚉" }}</span>{{ p.name }}</button></li>
              </ul>
            </div>
            <div class="field">
              <span class="ic to"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 22s7-6.2 7-12a7 7 0 1 0-14 0c0 5.8 7 12 7 12z" /><circle cx="12" cy="10" r="2.5" /></svg></span>
              <label>Arrivée<input v-model="to.text.value" placeholder="Une station ou une adresse" autocomplete="off" @keyup.enter="searchJourney"></label>
              <ul v-if="to.results.value.length" class="suggest">
                <li v-for="p in to.results.value" :key="p.stop_id"><button @click="to.choose(p)"><span class="kind">{{ p.kind === "address" ? "📍" : "🚉" }}</span>{{ p.name }}</button></li>
              </ul>
            </div>
            <button class="swap" aria-label="Inverser départ et arrivée" @click="swap">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><path d="M7 4v16M7 4L3 8M7 4l4 4M17 20V4M17 20l-4-4M17 20l4-4" /></svg>
            </button>
          </div>
          <div class="opts">
            <label class="ghost when">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></svg>
              <select v-model="whenMode" aria-label="Heure de départ ou d'arrivée">
                <option value="now">Partir maintenant</option>
                <option value="today">Partir aujourd'hui à</option>
                <option value="tomorrow">Partir demain à</option>
                <option value="arrive-today">Arriver aujourd'hui avant</option>
                <option value="arrive-tomorrow">Arriver demain avant</option>
              </select>
            </label>
            <input v-if="whenMode !== 'now'" v-model="whenAt" class="ghost when-time" type="time" aria-label="Heure">
          </div>
          <div v-if="from.isPoint.value" class="segmented access" role="group" aria-label="Rejoindre les transports">
            <button :class="{ on: access === 'walk' }" @click="access = 'walk'">🚶 À pied</button>
            <button :class="{ on: access === 'bike' }" @click="access = 'bike'">🚲 Vélo + transports</button>
          </div>
          <button class="primary" :disabled="searching" @click="searchJourney">
            {{ searching ? "Recherche…" : "Rechercher" }}
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
          </button>

          <template v-if="from.place.value">
            <h2>Prochains départs <button class="link" @click="seeAllDepartures">Tout voir →</button></h2>
            <p class="where"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 22s7-6.2 7-12a7 7 0 1 0-14 0c0 5.8 7 12 7 12z" /></svg>{{ from.place.value.name }}</p>
            <ul class="rows">
              <li v-for="b in boardsOf(originBoards, 3)" :key="b.d.trip_id" class="board">
                <LineBadge :mode="b.d.mode" :label="b.d.short_name" :color="lineOf(b.d.line_ref)?.color ?? null" />
                <span class="txt"><strong>{{ b.d.destination ?? b.d.headsign }}</strong><small>{{ lineOf(b.d.line_ref) ? lineLabel(lineOf(b.d.line_ref)!) : b.d.short_name }}</small></span>
                <span class="wait"><strong>{{ formatWait(b.waits[0]) }}</strong><small v-if="b.waits[1] !== undefined">puis {{ formatWait(b.waits[1]) }}</small></span>
              </li>
            </ul>
          </template>

          <h2>Trajets favoris <button class="link" @click="tab = 'favoris'">Gérer</button></h2>
          <ul class="favs">
            <li v-for="f in favorites" :key="f.from + f.to">
              <button @click="openFav(f)">
                <span class="icon"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 3h7a4 4 0 0 1 0 8H9a4 4 0 0 0 0 8h9" /></svg></span>
                <span class="txt"><strong>{{ f.from }}</strong><small>Vers {{ f.to }}</small></span>
              </button>
            </li>
            <li v-if="!favorites.length" class="muted">Ajoute un trajet après une recherche.</li>
          </ul>
        </section>

        <section v-else-if="tab === 'itineraire'">
          <button class="back" @click="showResult = false">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><path d="M19 12H5M11 6l-6 6 6 6" /></svg> Modifier le trajet
          </button>
          <template v-if="journey">
            <p class="big"><strong>{{ journey.duration_min }} min</strong></p>
            <div class="segmented" role="group" aria-label="Classer les trajets" style="margin-bottom: 12px">
              <button :class="{ on: sortBy === 'rapide' }" @click="resort('rapide')">Plus rapide</button>
              <button :class="{ on: sortBy === 'fiable' }" @click="resort('fiable')">Plus fiable</button>
            </div>
            <div class="options" style="margin-bottom: 14px">
              <button v-for="(o, i) in options" :key="i" :class="['option', chosen === i && !otherShown && 'on']" @click="chosen = i; otherShown = null">
                <span class="head"><span>{{ clock(o.departure_s) }} → {{ clock(o.arrival_s) }}</span><span>{{ o.duration_min }} min</span></span>
                <span class="badges">
                  <template v-for="(l, k) in o.legs" :key="k">
                    <span v-if="k" aria-hidden="true">›</span>
                    <span v-if="ACTIVE(l.mode)" :class="['walkchip', l.mode === 'bike' && 'bike']" :title="activeLabel(l)">{{ l.mode === "bike" ? "🚲" : "🚶" }}{{ walkMin(l) }}</span>
                    <LineBadge v-else :mode="l.mode" :label="l.short_name" :color="l.color" :size="24" />
                  </template>
                  <small style="margin-left: auto">{{ legLabel(o) }}</small>
                </span>
                <span class="badges">
                  <span :class="['rel', reliabilityTone(o.reliability?.score).tone]">{{ reliabilityTone(o.reliability?.score).label }}</span>
                  <span v-if="o.reliability?.disrupted_now" class="rel poor">⚠ perturbé maintenant</span>
                  <small v-if="o.reliability?.expected_delay_s" style="margin-left: auto">arrivée probable {{ clock(probableArrival(o)) }}</small>
                </span>
              </button>
            </div>
            <div class="journey">
              <div class="head"><span>{{ clock(journey.departure_s) }} → {{ clock(journey.arrival_s) }}</span><span>{{ legLabel(journey) }}</span></div>
              <div class="chipset">
                <span class="chip2">{{ stopsCount(journey) }} arrêts</span>
                <span class="chip2">Arrivée à {{ clock(journey.arrival_s) }}</span>
                <span v-for="(l, k) in journey.legs.filter((x) => lineOf(x.line_ref)?.state && lineOf(x.line_ref)?.state !== 'normal')" :key="'s' + k" :class="['chip2', 'state', lineOf(l.line_ref)?.state]">
                  {{ lineLabel(lineOf(l.line_ref)!) }} : {{ STATE_LABEL[lineOf(l.line_ref)!.state as LineState].toLowerCase() }}
                </span>
              </div>
              <ul class="timeline">
                <template v-for="(leg, k) in journey.legs" :key="k">
                  <li v-if="ACTIVE(leg.mode)" :class="['walk', leg.mode === 'bike' && 'bike']">{{ leg.mode === "bike" ? "🚲" : "🚶" }} {{ activeLabel(leg) }} jusqu'à {{ leg.destination }}<template v-if="k === 0"> · départ {{ clock(leg.departure_s) }}</template></li>
                  <li v-else-if="k && Math.round((leg.departure_s - journey.legs[k - 1].arrival_s) / 60) > 0" class="walk">Correspondance · {{ Math.round((leg.departure_s - journey.legs[k - 1].arrival_s) / 60) }} min d'attente</li>
                  <template v-for="(s, j) in (ACTIVE(leg.mode) ? [] : leg.stops)" :key="s.stop_id + j">
                    <li :style="{ '--leg': leg.color ? '#' + leg.color : undefined }">
                      <span>{{ s.name }}</span><time>{{ clock(j === 0 ? s.departure_s : s.arrival_s) }}</time>
                    </li>
                    <li v-if="j === 0" class="board-on" :style="{ '--leg': leg.color ? '#' + leg.color : undefined }">
                      <LineBadge :mode="leg.mode" :label="leg.short_name" :color="leg.color" :size="26" /> vers {{ leg.destination }}
                    </li>
                    <li v-if="j === 0 && leg.reliability" class="board-on rel-line" :style="{ '--leg': leg.color ? '#' + leg.color : undefined }">
                      <span v-if="leg.reliability.score !== null">
                        À cette heure : {{ Math.round((leg.reliability.on_time_rate ?? 0) * 100) }} % des trains à l'heure<template v-if="(leg.reliability.service_rate ?? 1) < 0.99">, {{ Math.round((1 - (leg.reliability.service_rate ?? 1)) * 100) }} % supprimés</template><template v-if="leg.reliability.avg_delay_s"> · retard habituel {{ leg.reliability.avg_delay_s }} s</template>
                      </span>
                      <span v-else>Pas encore d'historique de ponctualité pour cette ligne.</span>
                      <span v-if="leg.reliability.live_state && leg.reliability.live_state !== 'normal'" :class="['state', leg.reliability.live_state]"> · en ce moment : {{ leg.reliability.live_reason }}</span>
                      <span v-if="leg.reliability.open_disruptions" class="state perturbe"> · {{ leg.reliability.disruption_categories.map((c) => CATEGORY_TAG[c] ?? c).join(', ') }}</span>
                    </li>
                  </template>
                </template>
              </ul>
            </div>
            <p style="margin-top: 16px"><button class="textlink" @click="toggleFav">{{ isFavorite ? "★ Retirer des favoris" : "☆ Ajouter aux favoris" }}</button></p>
            <template v-if="others.length">
              <h2>Autrement</h2>
              <div class="options">
                <button v-for="m in others" :key="m.mode" :class="['option', otherShown?.mode === m.mode && 'on']" @click="otherShown = otherShown?.mode === m.mode ? null : m">
                  <span class="head"><span>{{ OTHER_ICON[m.mode] }} {{ m.label }}</span><span>{{ m.duration_min }} min</span></span>
                  <span class="badges">
                    <small>{{ m.distance_km }} km<template v-if="m.co2_g"> · {{ (m.co2_g / 1000).toFixed(1) }} kg CO₂</template><template v-else> · 0 g CO₂</template></small>
                    <small v-if="m.note" style="margin-left: auto" :title="m.note">{{ m.source === "estimation" ? "estimation" : "hors trafic réel" }}</small>
                  </span>
                </button>
              </div>
            </template>
            <p class="note">Horaires théoriques du GTFS IDFM, jusqu'à 3 correspondances (à pied entre stations proches comprises) ; l'état des lignes est en direct. Adresses : Base Adresse Nationale.</p>
          </template>
        </section>

        <!-- DÉPARTS -->
        <section v-else-if="tab === 'departs'">
          <h1>Départs</h1>
          <div class="search">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 22s7-6.2 7-12a7 7 0 1 0-14 0c0 5.8 7 12 7 12z" /><circle cx="12" cy="10" r="2.5" /></svg>
            <input v-model="station.text.value" placeholder="Une station : Gare de Lyon, Châtelet…" aria-label="Rechercher une station" autocomplete="off">
            <ul v-if="station.results.value.length" class="suggest">
              <li v-for="p in station.results.value" :key="p.stop_id"><button @click="station.choose(p)">{{ p.name }}</button></li>
            </ul>
          </div>
          <template v-if="station.place.value">
            <h2>Prochains passages</h2>
            <ul class="rows">
              <li v-for="b in boardsOf(stationBoards, 10)" :key="b.d.trip_id" class="board">
                <LineBadge :mode="b.d.mode" :label="b.d.short_name" :color="lineOf(b.d.line_ref)?.color ?? null" />
                <span class="txt">
                  <strong>{{ b.d.destination ?? b.d.headsign }}</strong>
                  <small>
                    {{ lineOf(b.d.line_ref) ? lineLabel(lineOf(b.d.line_ref)!) : b.d.short_name }}
                    <template v-if="b.d.mode === 'rail' && b.d.headsign && b.d.headsign !== b.d.destination"> · mission {{ b.d.headsign }}</template>
                    <template v-if="lineOf(b.d.line_ref)?.state && lineOf(b.d.line_ref)?.state !== 'normal'">
                      · <span :class="['state', lineOf(b.d.line_ref)?.state]">{{ STATE_LABEL[lineOf(b.d.line_ref)!.state as LineState] }}</span>
                    </template>
                  </small>
                </span>
                <span class="wait"><strong>{{ formatWait(b.waits[0]) }}</strong><small v-if="b.waits[1] !== undefined">puis {{ formatWait(b.waits[1]) }}</small></span>
              </li>
              <li v-if="!stationBoards.length" class="muted">Aucun départ prévu dans les prochaines heures.</li>
            </ul>
            <p class="note">Horaires théoriques du GTFS IDFM du jour.</p>
          </template>
          <p v-else class="lead">Cherche une station pour voir ses prochains passages, ligne par ligne.</p>
        </section>

        <!-- TRAFIC -->
        <section v-else-if="tab === 'trafic'">
          <h1>Info trafic</h1>
          <p class="lead">Situation en direct sur {{ lines.length }} lignes, calculée par Flink à partir des passages. Sélectionne une ligne pour suivre son état.</p>
          <div class="summary">
            <span class="sum interrompu">{{ counts.interrompu }} interrompue{{ counts.interrompu > 1 ? "s" : "" }}</span>
            <span class="sum perturbe">{{ counts.perturbe }} perturbée{{ counts.perturbe > 1 ? "s" : "" }}</span>
            <span class="sum ralenti">{{ counts.ralenti }} ralentie{{ counts.ralenti > 1 ? "s" : "" }}</span>
          </div>
          <div class="segmented" role="group" aria-label="Mode de transport">
            <button v-for="m in (['all', 'metro', 'rail', 'tram'] as const)" :key="m" :class="{ on: modeFilter === m }" @click="modeFilter = m">
              {{ m === "all" ? "Tout" : m === "metro" ? "Métro" : m === "rail" ? "RER / Train" : "Tram" }}
            </button>
          </div>
          <ul class="rows">
            <li v-for="l in visibleLines" :key="l.line_ref" :class="{ open: selected === l.line_ref }">
              <button class="row" @click="selectLine(l.line_ref)">
                <LineBadge :mode="l.mode" :label="l.short_name" :color="l.color" />
                <span class="txt"><strong>{{ lineLabel(l) }}</strong><small :class="['state', stateOf(l)]">{{ STATE_LABEL[stateOf(l)] }}</small></span>
                <span v-if="followed.includes(l.line_ref)" class="star" title="Ligne suivie">★</span>
                <svg class="arrow" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
              </button>
              <div v-if="selected === l.line_ref" class="detail">
                <p v-if="l.reason && stateOf(l) !== 'normal'" class="reason">{{ l.reason }}</p>
                <article v-for="d in lineDisruptions(l.line_ref)" :key="d.disruption_id" class="incident">
                  <div class="tags">
                    <span class="tag">{{ CATEGORY_TAG[d.category] ?? d.category }}</span>
                    <span :class="['tag', d.last_status]">{{ STATUS_TAG[d.last_status] ?? d.last_status }}</span>
                  </div>
                  <p>{{ d.message }}</p>
                </article>
                <p v-if="!lineDisruptions(l.line_ref).length && stateOf(l) === 'normal'" class="muted">Aucune perturbation en cours ni annoncée.</p>
                <button class="ghost" @click="toggleFollow(l.line_ref)">{{ followed.includes(l.line_ref) ? "★ Ligne suivie · ne plus suivre" : "☆ Suivre cette ligne" }}</button>
              </div>
            </li>
          </ul>
        </section>

        <!-- FAVORIS -->
        <section v-else>
          <h1>Mes favoris</h1>
          <ul class="favs">
            <li v-for="f in favorites" :key="f.from + f.to">
              <button @click="openFav(f)">
                <span class="icon"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 3h7a4 4 0 0 1 0 8H9a4 4 0 0 0 0 8h9" /></svg></span>
                <strong>{{ f.from }} → {{ f.to }}</strong>
              </button>
              <button class="x" :aria-label="'Retirer ' + f.from + ' → ' + f.to" @click="removeFav(f)">✕</button>
            </li>
            <li v-if="!favorites.length" class="muted">Aucun trajet favori. Ajoute-en un depuis un itinéraire.</li>
          </ul>

          <h2>Lignes suivies <button v-if="token" class="link" @click="editLines = !editLines">{{ editLines ? "Terminer" : "Modifier" }}</button></h2>
          <template v-if="!token">
            <p class="lead">Suis tes lignes pour recevoir en direct les travaux, grèves, manifestations et incidents.</p>
            <button class="primary" @click="loginGithub">Continuer avec GitHub <span aria-hidden="true">→</span></button>
            <form class="dev" @submit.prevent="devLogin">
              <input v-model="devName" placeholder="ou un pseudo (mode développement)" maxlength="40" aria-label="Pseudo">
              <button class="ghost">Entrer</button>
            </form>
          </template>
          <template v-else-if="!editLines">
            <div v-if="followed.length" class="chips">
              <LineBadge v-for="r in followed" :key="r" :mode="lineOf(r)?.mode ?? 'metro'" :label="lineOf(r)?.short_name ?? '?'" :color="lineOf(r)?.color ?? null" :size="34" />
            </div>
            <p v-else class="lead">Aucune ligne suivie. Choisis une ligne dans Info trafic, ou « Modifier ».</p>
          </template>
          <template v-else>
            <div v-for="[mode, ls] in groupByMode(lines)" :key="mode">
              <p class="where" style="margin-top: 14px">{{ MODE_LABEL[mode] }}</p>
              <div class="chips">
                <label v-for="l in ls" :key="l.line_ref" :class="['pick', followed.includes(l.line_ref) && 'on']" :title="lineLabel(l)">
                  <input v-model="followed" type="checkbox" :value="l.line_ref">
                  <LineBadge :mode="l.mode" :label="l.short_name" :color="l.color" :size="34" />
                </label>
              </div>
            </div>
            <button class="primary" :disabled="followed.length > 30" @click="save(); editLines = false">Enregistrer <span aria-hidden="true">→</span></button>
          </template>

          <details v-if="token" class="settings">
            <summary>Réglages des alertes</summary>
            <p class="where" style="margin-top: 14px">Types d'alertes (aucun coché = tous)</p>
            <div class="toggles">
              <label v-for="(label, key) in CATEGORIES" :key="key" :class="['toggle', categories.includes(key) && 'on']">
                <input v-model="categories" type="checkbox" :value="key">{{ label }}
              </label>
            </div>
            <label class="check"><input v-model="notifyRecovery" type="checkbox"> Me prévenir aussi du retour à la normale</label>
            <button v-if="notifState === 'default'" class="ghost" @click="askNotifications">Activer les notifications</button>
            <button class="primary" @click="save()">Enregistrer <span aria-hidden="true">→</span></button>
          </details>
        </section>

        <p class="credit">Ayinde Farouk SALAMI</p>
      </aside>

      <main class="stage">
        <ClientOnly>
          <MapView :network="network" :lines="lines" :selected="mapSelected" :stop="mapStop" :journey="mapJourney" :path="mapPath" :mode="mapMode" :theme="theme" @select="onMapSelect">
            <div class="mapmode" role="group" aria-label="Affichage de la carte">
              <button :class="{ on: mapMode === 'trajet' }" @click="mapMode = 'trajet'">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 3h7a4 4 0 0 1 0 8H9a4 4 0 0 0 0 8h9" /></svg> Trajet
              </button>
              <button :class="{ on: mapMode === 'reseau' }" @click="mapMode = 'reseau'">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 4L3 6v14l6-2 6 2 6-2V4l-6 2zM9 4v14M15 6v14" /></svg> Réseau
              </button>
            </div>
            <div v-if="mapPath && otherShown" class="card">
              <span style="font-size: 26px">{{ OTHER_ICON[otherShown.mode] }}</span>
              <div>
                <strong>{{ otherShown.duration_min }} min · {{ otherShown.label }}</strong>
                <small>{{ otherShown.distance_km }} km<template v-if="otherShown.note"> · {{ otherShown.source === "estimation" ? "estimation" : "hors trafic réel" }}</template></small>
              </div>
            </div>
            <div v-else-if="mapJourney && journey" class="card">
              <span style="display: flex; gap: 4px"><LineBadge v-for="(l, k) in journey.legs.filter((x) => !ACTIVE(x.mode))" :key="k" :mode="l.mode" :label="l.short_name" :color="l.color" :size="32" /></span>
              <div>
                <strong>{{ journey.duration_min }} min · {{ legLabel(journey) }}</strong>
                <small>{{ clock(journey.departure_s) }} → {{ clock(journey.arrival_s) }} · {{ reliabilityTone(journey.reliability?.score).label }}</small>
              </div>
            </div>
            <div v-else-if="selectedLine && tab === 'trafic'" class="card">
              <LineBadge :mode="selectedLine.mode" :label="selectedLine.short_name" :color="selectedLine.color" :size="36" />
              <div>
                <strong>{{ lineLabel(selectedLine) }}</strong>
                <small :class="['state', stateOf(selectedLine)]">
                  {{ STATE_LABEL[stateOf(selectedLine)] }}<template v-if="selectedLine.avg_delay_s"> · retard moyen {{ Math.round(selectedLine.avg_delay_s) }} s</template>
                </small>
              </div>
              <button class="follow" :aria-label="followed.includes(selectedLine.line_ref) ? 'Ne plus suivre' : 'Suivre'" @click="toggleFollow(selectedLine.line_ref)">
                {{ followed.includes(selectedLine.line_ref) ? "★" : "☆" }}
              </button>
            </div>
          </MapView>
        </ClientOnly>
      </main>
    </div>

    <aside v-if="drawer" class="drawer" aria-label="Mes alertes">
      <h2>Mes alertes <button class="link" @click="drawer = false">Fermer</button></h2>
      <template v-if="!token">
        <p class="lead">Connecte-toi pour recevoir en direct les alertes des lignes que tu suis.</p>
        <button class="primary" @click="loginGithub">Continuer avec GitHub <span aria-hidden="true">→</span></button>
        <form class="dev" @submit.prevent="devLogin">
          <input v-model="devName" placeholder="ou un pseudo (mode développement)" maxlength="40" aria-label="Pseudo">
          <button class="ghost">Entrer</button>
        </form>
      </template>
      <template v-else>
        <p class="lead">
          {{ connected ? "Connecté au flux d'alertes." : "Reconnexion au flux d'alertes…" }}
          <template v-if="!followed.length"> Tu ne suis aucune ligne : <a href="#" @click.prevent="tab = 'favoris'; drawer = false">choisis-en</a>.</template>
        </p>
        <ul class="alerts">
          <li v-for="a in alerts" :key="a.sourceId" :class="['alert', a.severity]">
            <LineBadge :mode="lineOf(a.lineRef)?.mode ?? 'metro'" :label="lineOf(a.lineRef)?.short_name ?? '?'" :color="lineOf(a.lineRef)?.color ?? null" :size="32" />
            <div>
              <header><strong>{{ a.title }}</strong><time>{{ timeAgo(a.createdAt, now) }}</time></header>
              <p>{{ a.message }}</p>
            </div>
          </li>
          <li v-if="!alerts.length" class="muted">Aucune alerte pour l'instant. Elles arrivent ici en direct.</li>
        </ul>
      </template>
    </aside>

    <ThemePicker v-if="picker" v-model="theme" @close="picker = false" />
    <div v-if="toast" class="toast" role="status">{{ toast }}</div>
  </div>
</template>
