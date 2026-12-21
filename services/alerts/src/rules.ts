/**
 * Règles d'alerte : fonctions pures, sans réseau ni base, entièrement testées.
 *
 * - perturbation (annoncée / ouverte / terminée) → alerte aux abonnés de la ligne, filtrée par catégorie ;
 * - état de ligne calculé par Flink → alerte seulement sur CHANGEMENT d'état (pas toutes les minutes),
 *   avec un délai anti-rebond pour éviter les alertes en rafale quand l'état oscille ;
 * - arrêt non desservi à répétition → alerte aux abonnés de cet arrêt.
 */
import type { Alert, LineState, LiveMessage, Subscription } from "./types.js";

const RANK: Record<LineState, number> = { normal: 0, ralenti: 1, perturbe: 2, interrompu: 3 };
const LABEL: Record<string, string> = {
  travaux: "Travaux", greve: "Grève", manifestation: "Manifestation", evenement: "Événement",
  accident_personne: "Accident de personne", colis_suspect: "Bagage abandonné", panne_materiel: "Panne",
  signalisation: "Signalisation", intemperies: "Intempéries", incident_voyageur: "Incident voyageur",
  malaise_voyageur: "Malaise voyageur",
};
const STATUS_TITLE: Record<string, string> = { announced: "Annoncé", open: "En cours", closed: "Terminé" };

export interface LineMemory {
  state: LineState;
  lastAlertAt: number;
}

export class AlertEngine {
  private lines = new Map<string, LineMemory>();

  constructor(private cooldownMs = 5 * 60_000, private now: () => number = Date.now) {}

  evaluate(msg: LiveMessage, subs: Subscription[]): Alert[] {
    switch (msg.type) {
      case "disruption":
        return this.disruption(msg.data, subs);
      case "line_status":
        return this.lineStatus(msg.data, subs);
      case "stop_alert":
        return this.stopAlert(msg.data, subs);
      default:
        return [];
    }
  }

  private disruption(d: Record<string, any>, subs: Subscription[]): Alert[] {
    const label = LABEL[d.category] ?? "Information";
    const title = `${STATUS_TITLE[d.status] ?? "Info"} — ${label} sur ${d.line_name ?? d.line_ref}`;
    const severity = d.status === "closed" ? "info" : d.severity === "major" ? "major" : "minor";
    return subs
      .filter((s) => s.lines.includes(d.line_ref))
      .filter((s) => s.categories.length === 0 || s.categories.includes(d.category))
      .filter((s) => d.status !== "closed" || s.notifyRecovery)
      .map((s) => ({
        userId: s.userId, kind: "disruption", lineRef: d.line_ref, lineName: d.line_name ?? d.line_ref, title,
        message: d.message ?? "", category: d.category, severity, sourceId: `${d.disruption_id}:${d.status}`,
        createdAt: this.now(),
      }));
  }

  private lineStatus(d: Record<string, any>, subs: Subscription[]): Alert[] {
    const line: string = d.line_ref;
    const cur = (d.state ?? "normal") as LineState;
    const prev = this.lines.get(line);
    const now = this.now();
    if (!prev) {
      // Premier état connu : on le mémorise sans alerter (pas de rafale au démarrage).
      this.lines.set(line, { state: cur, lastAlertAt: Number.NEGATIVE_INFINITY });
      return [];
    }
    if (prev.state === cur) return [];
    const degraded = RANK[cur] > RANK[prev.state] && RANK[cur] >= RANK.perturbe;
    const recovered = cur === "normal" && RANK[prev.state] >= RANK.perturbe;
    prev.state = cur;
    if (!degraded && !recovered) return [];
    if (degraded && now - prev.lastAlertAt < this.cooldownMs) return [];
    prev.lastAlertAt = now;
    const name = d.line_name ?? line;
    return subs
      .filter((s) => s.lines.includes(line))
      .filter((s) => degraded || s.notifyRecovery)
      .map((s) => ({
        userId: s.userId, kind: degraded ? "line_degraded" : "line_recovered", lineRef: line, lineName: name,
        title: degraded ? `${name} : trafic ${cur === "interrompu" ? "interrompu" : "perturbé"}` : `${name} : retour à la normale`,
        message: degraded ? `Détecté automatiquement : ${d.reason ?? ""}` : "Le trafic est de nouveau normal.",
        severity: degraded ? (cur === "interrompu" ? "major" : "minor") : "info",
        sourceId: `${line}:${d.window_end}:${cur}`, createdAt: now,
      }));
  }

  private stopAlert(d: Record<string, any>, subs: Subscription[]): Alert[] {
    return subs
      .filter((s) => s.stops.includes(d.stop_id))
      .map((s) => ({
        userId: s.userId, kind: "stop_skipped", lineRef: d.line_ref, lineName: d.line_name ?? d.line_ref,
        title: `${d.stop_name} : arrêt non desservi`,
        message: `${d.skipped} trains de la ligne ${d.line_name ?? d.line_ref} ne s'y sont pas arrêtés en 5 minutes.`,
        severity: "major", sourceId: `${d.line_ref}:${d.stop_id}:${d.window_end}`, createdAt: this.now(),
      }));
  }
}
