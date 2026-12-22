/** Réseau en direct : lignes et leur état (Flink), tracés (GTFS), perturbations, flux WebSocket de l'API. */
import type { Line, LineState } from "~/utils/lines";

export interface NetworkStop { stop_id: string; name: string; lat: number; lon: number }
export interface NetworkLine { line_ref: string; name: string; mode: string; color: string | null; stops: NetworkStop[] }
export interface Disruption {
  disruption_id: string; line_ref: string; category: string; planned: boolean; effect: string;
  severity: string; message: string; last_status: string; started_at: string | null; ended_at: string | null;
}
export interface Departure { line_ref: string | null; short_name: string | null; mode: Line["mode"] | null; headsign: string; destination?: string | null; trip_id: string; departure_time: string }
export interface Stop { stop_id: string; name: string; lat: number; lon: number; stop_ids?: string[] }
export interface JourneyStop { stop_id: string; name: string; lat: number; lon: number; arrival_s: number; departure_s: number }
export interface LegReliability {
  score: number | null; on_time_rate: number | null; service_rate: number | null; avg_delay_s: number | null;
  samples: number; live_state: string | null; live_reason: string | null; open_disruptions: number; disruption_categories: string[];
}
export interface JourneyLeg {
  line_ref: string | null; short_name: string | null; mode: Line["mode"] | "walk" | "bike" | null; color: string | null;
  destination: string | null; departure_s: number; arrival_s: number; stops: JourneyStop[]; reliability?: LegReliability;
  walk_s?: number;
}
export interface Journey {
  legs: JourneyLeg[]; departure_s: number; arrival_s: number; duration_min: number; transfers: number; walk_min?: number; bike_min?: number;
  reliability?: { score: number | null; covered_legs: number; expected_delay_s: number; live_score: number | null; disrupted_now: boolean };
}
export interface OtherMode {
  mode: "foot" | "bike" | "car"; label: string; duration_min: number; distance_km: number; co2_g: number;
  geometry: [number, number][]; source: "osrm" | "estimation"; note: string | null;
}

/** Départ ou arrivée : une station (nom seul) ou un point (adresse, position) avec ses coordonnées. */
export interface Endpoint { name: string; lat?: number; lon?: number }
export interface Address { label: string; lat: number; lon: number; type?: string }
export interface When { day: "today" | "tomorrow"; at: string; arrive?: boolean }

const endpointQuery = (key: "from" | "to", e: Endpoint) =>
  `${key}=${encodeURIComponent(e.name)}` + (e.lat !== undefined && e.lon !== undefined ? `&${key}_lat=${e.lat}&${key}_lon=${e.lon}` : "");

const lines = ref<Line[]>([]);
const network = ref<NetworkLine[]>([]);
const disruptions = ref<Disruption[]>([]);
const live = ref(false);
let socket: WebSocket | null = null;

export function useNetwork() {
  const api = useRuntimeConfig().public.apiUrl;
  const get = async <T>(path: string): Promise<T> => {
    const res = await fetch(`${api}${path}`);
    if (!res.ok) throw new Error(`${path} : ${res.status}`);
    return res.json() as Promise<T>;
  };

  async function load() {
    const [l, n, d] = await Promise.all([
      get<Line[]>("/lines"),
      get<NetworkLine[]>("/network").catch(() => []),
      get<Disruption[]>("/disruptions?limit=200").catch(() => []),
    ]);
    lines.value = l; network.value = n; disruptions.value = d;
    connect();
  }

  function connect() {
    if (socket) return;
    socket = new WebSocket(`${api.replace(/^http/, "ws")}/ws/live`);
    socket.onopen = () => { live.value = true; };
    socket.onclose = () => { live.value = false; socket = null; setTimeout(connect, 3000); };
    socket.onmessage = (e) => {
      const msg = JSON.parse(e.data) as { type: string; data: Record<string, unknown> };
      if (msg.type === "line_status") {
        const s = msg.data as { line_ref: string; state: LineState; reason: string; avg_delay_s: number };
        const l = lines.value.find((x) => x.line_ref === s.line_ref);
        if (l) Object.assign(l, { state: s.state, reason: s.reason, avg_delay_s: s.avg_delay_s });
      } else if (msg.type === "disruption") {
        const d = msg.data as unknown as Disruption & { status?: string };
        const rest = disruptions.value.filter((x) => x.disruption_id !== d.disruption_id);
        disruptions.value = [{ ...d, last_status: d.status ?? d.last_status }, ...rest].slice(0, 300);
      }
    };
  }

  const searchStops = (q: string) => get<Stop[]>(`/stops?q=${encodeURIComponent(q)}&limit=6`);
  const departures = (stopId: string) => get<Departure[]>(`/stops/${encodeURIComponent(stopId)}/departures?limit=14`);

  const geocode = (q: string) => get<Address[]>(`/geocode?q=${encodeURIComponent(q)}`);

  /** when : partir maintenant, ou partir (arriver avec arrive) aujourd'hui / demain à une heure HH:MM.
   *  access : rejoindre les transports à pied ou à vélo depuis une adresse ou une position. */
  const journeys = (from: Endpoint, to: Endpoint, sort: "rapide" | "fiable" = "rapide",
    when: When | null = null, access: "walk" | "bike" = "walk") =>
    get<Journey[]>(`/journeys?${endpointQuery("from", from)}&${endpointQuery("to", to)}&sort=${sort}&access=${access}`
      + (when ? `&day=${when.day}&at=${encodeURIComponent(when.at)}${when.arrive ? "&arrive_by=true" : ""}` : ""));
  const otherModes = (from: Endpoint, to: Endpoint) =>
    get<OtherMode[]>(`/journeys/other?${endpointQuery("from", from)}&${endpointQuery("to", to)}`);

  return { lines, network, disruptions, live, load, searchStops, departures, geocode, journeys, otherModes };
}
