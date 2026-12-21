export type LineState = "normal" | "ralenti" | "perturbe" | "interrompu";

export interface Subscription {
  userId: string;
  lines: string[];            // codes IDFM, ex. "C01743" (RER B)
  stops: string[];            // arrêts surveillés (alertes « arrêt non desservi »)
  categories: string[];       // vide = toutes (travaux, greve, manifestation, accident_personne…)
  notifyRecovery: boolean;    // prévenir aussi du retour à la normale
}

export interface LiveMessage {
  type: "disruption" | "line_status" | "stop_alert" | string;
  data: Record<string, any>;
}

export interface Alert {
  userId: string;
  kind: "disruption" | "line_degraded" | "line_recovered" | "stop_skipped";
  lineRef: string;
  lineName: string;
  title: string;
  message: string;
  category?: string;
  severity: "info" | "minor" | "major";
  sourceId: string;           // identifiant de l'événement d'origine (dédoublonnage)
  createdAt: number;
}
