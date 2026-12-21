/** Accès à l'API FastAPI (E6). L'URL est fixée à la compilation (VITE_API_URL). */
export const API_URL = (import.meta.env.VITE_API_URL as string | undefined) ?? "http://127.0.0.1:8010";

export type LineState = "normal" | "ralenti" | "perturbe" | "interrompu";

export interface Line {
  line_ref: string;
  short_name: string;
  mode: "metro" | "rail" | "tram";
  color: string | null;
  state: LineState | null;
  reason: string | null;
  avg_delay_s: number | null;
}

export interface NetworkLine {
  line_ref: string;
  name: string;
  mode: string;
  color: string | null;
  stops: { stop_id: string; name: string; lat: number; lon: number }[];
}

export interface Disruption {
  disruption_id: string;
  line_ref: string;
  line_name?: string;
  category: string;
  planned: boolean;
  effect: string;
  severity: string;
  message: string;
  last_status?: string;
  status?: string;
  started_at?: string;
  start_time?: number;
}

export async function get<T>(path: string, token?: string): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json() as Promise<T>;
}

export async function login(username: string, password: string): Promise<{ access_token: string; role: string }> {
  const res = await fetch(`${API_URL}/auth/token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ username, password }),
  });
  if (!res.ok) throw new Error("identifiants incorrects");
  return res.json();
}

export async function declareDisruption(token: string, body: object): Promise<Disruption> {
  const res = await fetch(`${API_URL}/disruptions`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}

export const STATE_COLOR: Record<LineState, string> = {
  normal: "#2e9d5b", ralenti: "#e3a008", perturbe: "#e8590c", interrompu: "#c92a2a",
};

export const CATEGORY_LABEL: Record<string, string> = {
  travaux: "Travaux", greve: "Grève", manifestation: "Manifestation", evenement: "Événement",
  accident_personne: "Accident de personne", colis_suspect: "Bagage abandonné", panne_materiel: "Panne",
  signalisation: "Signalisation", intemperies: "Intempéries", incident_voyageur: "Incident voyageur",
  malaise_voyageur: "Malaise voyageur",
};

/** Nom voyageur d'une ligne (même règle que le GTFS côté Dagster). */
export function lineLabel(l: Pick<Line, "mode" | "short_name">): string {
  if (l.mode === "metro") return `Métro ${l.short_name}`;
  if (l.mode === "rail") return ["A", "B", "C", "D", "E"].includes(l.short_name) ? `RER ${l.short_name}` : `Train ${l.short_name}`;
  return l.short_name.toUpperCase().endsWith("VAL") ? l.short_name : `Tram ${l.short_name}`;
}
