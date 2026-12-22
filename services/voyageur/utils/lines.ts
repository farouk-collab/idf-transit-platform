/** Fonctions pures (testées) : noms de lignes, regroupement, présentation des alertes. */
export interface Line {
  line_ref: string; short_name: string; mode: "metro" | "rail" | "tram" | "bus"; color: string | null;
  state?: string | null; reason?: string | null; avg_delay_s?: number | null;
}
export interface Alert {
  kind: "disruption" | "line_degraded" | "line_recovered" | "stop_skipped";
  lineRef: string; lineName: string; title: string; message: string; category?: string;
  severity: "info" | "minor" | "major"; sourceId: string; createdAt: number;
}

export function lineLabel(l: Pick<Line, "mode" | "short_name">): string {
  if (l.mode === "metro") return `Métro ${l.short_name}`;
  if (l.mode === "rail") return ["A", "B", "C", "D", "E"].includes(l.short_name) ? `RER ${l.short_name}` : `Train ${l.short_name}`;
  if (l.mode === "bus") return `Bus ${l.short_name}`;
  return l.short_name.toUpperCase().endsWith("VAL") ? l.short_name : `Tram ${l.short_name}`;
}

const MODE_ORDER = { metro: 0, rail: 1, tram: 2, bus: 3 } as const;
export const MODE_LABEL = { metro: "Métro", rail: "RER et Transilien", tram: "Tramway", bus: "Bus" } as const;

export function groupByMode(lines: Line[]): [keyof typeof MODE_LABEL, Line[]][] {
  const groups = new Map<keyof typeof MODE_LABEL, Line[]>();
  for (const l of lines.filter((x) => x.short_name !== "TER")) {
    groups.set(l.mode, [...(groups.get(l.mode) ?? []), l]);
  }
  return [...groups.entries()]
    .sort(([a], [b]) => MODE_ORDER[a] - MODE_ORDER[b])
    .map(([m, ls]) => [m, ls.sort((a, b) => a.short_name.localeCompare(b.short_name, "fr", { numeric: true }))]);
}

export function timeAgo(ts: number, now = Date.now()): string {
  const s = Math.max(0, Math.round((now - ts) / 1000));
  if (s < 60) return "à l'instant";
  if (s < 3600) return `il y a ${Math.floor(s / 60)} min`;
  if (s < 86400) return `il y a ${Math.floor(s / 3600)} h`;
  return `il y a ${Math.floor(s / 86400)} j`;
}

export const CATEGORIES: Record<string, string> = {
  travaux: "Travaux", greve: "Grèves", manifestation: "Manifestations", evenement: "Événements (affluence)",
  accident_personne: "Accidents de personne", colis_suspect: "Bagages abandonnés", panne_materiel: "Pannes",
  signalisation: "Signalisation", intemperies: "Intempéries", incident_voyageur: "Incidents voyageurs",
  malaise_voyageur: "Malaises voyageurs",
};

/** Insère une alerte en tête, sans doublon (même événement reçu deux fois), 100 max. */
export function pushAlert(list: Alert[], a: Alert): Alert[] {
  if (list.some((x) => x.sourceId === a.sourceId)) return list;
  return [a, ...list].slice(0, 100);
}

// --- Présentation façon « Voya » -------------------------------------------------------------

export type LineState = "normal" | "ralenti" | "perturbe" | "interrompu";

export const STATE_LABEL: Record<LineState, string> = {
  normal: "Trafic normal", ralenti: "Trafic ralenti", perturbe: "Trafic perturbé", interrompu: "Trafic interrompu",
};

/** Gravité pour trier les lignes (les plus touchées d'abord). */
export const STATE_RANK: Record<LineState, number> = { interrompu: 0, perturbe: 1, ralenti: 2, normal: 3 };

/** Forme de la pastille : rond pour le métro, carré arrondi pour RER/train, pilule pour le tram. */
export function roundelShape(mode: Line["mode"]): "circle" | "square" | "pill" | "bus" {
  return mode === "metro" ? "circle" : mode === "rail" ? "square" : mode === "bus" ? "bus" : "pill";
}

/** Fiabilité (0–1) → libellé et ton (vert / orange / rouge) ; null = pas d'historique (bus). */
export function reliabilityTone(score: number | null | undefined): { label: string; tone: "good" | "fair" | "poor" | "unknown" } {
  if (score === null || score === undefined) return { label: "Fiabilité inconnue", tone: "unknown" };
  const pct = Math.round(score * 100);
  return { label: `Fiable à ${pct} %`, tone: score >= 0.9 ? "good" : score >= 0.75 ? "fair" : "poor" };
}

/** Couleur de texte lisible (sombre ou blanc) sur la couleur officielle de la ligne. */
export function textOn(hex: string | null | undefined): string {
  const h = (hex ?? "").replace("#", "");
  if (!/^[0-9a-f]{6}$/i.test(h)) return "#ffffff";
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  const luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  return luminance > 0.35 ? "#15200c" : "#ffffff";
}

/** Secondes écoulées depuis minuit, heure de Paris. */
export function parisSeconds(date = new Date()): number {
  const parts = new Intl.DateTimeFormat("fr-FR", {
    timeZone: "Europe/Paris", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
  }).formatToParts(date);
  const v = (t: string) => Number(parts.find((p) => p.type === t)?.value ?? 0);
  return v("hour") * 3600 + v("minute") * 60 + v("second");
}

/** Minutes avant un départ GTFS « HH:MM:SS » (peut dépasser 24:00 après minuit). */
export function minutesUntil(departure: string, nowS: number): number {
  const [h, m, s] = departure.split(":").map(Number);
  return Math.max(0, Math.floor((h * 3600 + m * 60 + (s || 0) - nowS) / 60));
}

export function formatWait(min: number): string {
  if (min <= 0) return "À quai";
  if (min < 60) return `${min} min`;
  return `${Math.floor(min / 60)} h ${String(min % 60).padStart(2, "0")}`;
}

/** « 20:35 » à partir de secondes depuis minuit (au-delà de 24 h après minuit). */
export function clock(seconds: number): string {
  const h = Math.floor(seconds / 3600) % 24;
  const m = Math.floor((seconds % 3600) / 60);
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

export interface FavoriteTrip { from: string; to: string; fromPt?: { lat: number; lon: number }; toPt?: { lat: number; lon: number } }

/** Ajoute ou retire un trajet favori (sans doublon, 8 au plus, le plus récent en tête). */
export function toggleFavorite(list: FavoriteTrip[], trip: FavoriteTrip): FavoriteTrip[] {
  const same = (f: FavoriteTrip) => f.from === trip.from && f.to === trip.to;
  return list.some(same) ? list.filter((f) => !same(f)) : [trip, ...list].slice(0, 8);
}
