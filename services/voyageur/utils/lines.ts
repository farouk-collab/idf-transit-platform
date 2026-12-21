/** Fonctions pures (testées) : noms de lignes, regroupement, présentation des alertes. */
export interface Line { line_ref: string; short_name: string; mode: "metro" | "rail" | "tram"; color: string | null; state?: string | null }
export interface Alert {
  kind: "disruption" | "line_degraded" | "line_recovered" | "stop_skipped";
  lineRef: string; lineName: string; title: string; message: string; category?: string;
  severity: "info" | "minor" | "major"; sourceId: string; createdAt: number;
}

export function lineLabel(l: Pick<Line, "mode" | "short_name">): string {
  if (l.mode === "metro") return `Métro ${l.short_name}`;
  if (l.mode === "rail") return ["A", "B", "C", "D", "E"].includes(l.short_name) ? `RER ${l.short_name}` : `Train ${l.short_name}`;
  return l.short_name.toUpperCase().endsWith("VAL") ? l.short_name : `Tram ${l.short_name}`;
}

const MODE_ORDER = { metro: 0, rail: 1, tram: 2 } as const;
export const MODE_LABEL = { metro: "Métro", rail: "RER et Transilien", tram: "Tramway" } as const;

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
