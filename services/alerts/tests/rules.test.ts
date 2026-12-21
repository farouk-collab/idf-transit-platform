import { describe, expect, it } from "vitest";
import { AlertEngine } from "../src/rules.js";
import type { Subscription } from "../src/types.js";

const rerB: Subscription = { userId: "u1", lines: ["C01743"], stops: ["IDFM:473364"], categories: [], notifyRecovery: true };
const onlyStrikes: Subscription = { userId: "u2", lines: ["C01743"], stops: [], categories: ["greve"], notifyRecovery: false };
const other: Subscription = { userId: "u3", lines: ["C01371"], stops: [], categories: [], notifyRecovery: true };
const subs = [rerB, onlyStrikes, other];

const disruption = (category: string, status = "open", severity = "major") => ({
  type: "disruption",
  data: { disruption_id: `D-${category}`, line_ref: "C01743", line_name: "RER B", category, status, severity,
          message: "Trafic interrompu entre Gare du Nord et Châtelet" },
});
const status = (state: string, window_end = 1) => ({
  type: "line_status", data: { line_ref: "C01743", line_name: "RER B", state, reason: "3 arrêts non desservis", window_end },
});

describe("perturbations", () => {
  it("alerte les abonnés de la ligne, filtrés par catégorie", () => {
    const alerts = new AlertEngine().evaluate(disruption("travaux", "announced"), subs);
    expect(alerts.map((a) => a.userId)).toEqual(["u1"]);
    expect(alerts[0].title).toBe("Annoncé — Travaux sur RER B");
  });

  it("une grève atteint aussi l'abonné « grèves seulement »", () => {
    const alerts = new AlertEngine().evaluate(disruption("greve"), subs);
    expect(alerts.map((a) => a.userId).sort()).toEqual(["u1", "u2"]);
  });

  it("la fin d'une perturbation ne prévient que ceux qui le veulent, en simple information", () => {
    const alerts = new AlertEngine().evaluate(disruption("greve", "closed"), subs);
    expect(alerts.map((a) => a.userId)).toEqual(["u1"]);
    expect(alerts[0].severity).toBe("info");
  });

  it("accidents, manifestations et intempéries sont tous gérés", () => {
    const e = new AlertEngine();
    for (const c of ["accident_personne", "manifestation", "intemperies", "colis_suspect"]) {
      expect(e.evaluate(disruption(c), [rerB])).toHaveLength(1);
    }
  });
});

describe("état de ligne détecté par Flink", () => {
  it("n'alerte pas au premier état connu, puis seulement sur changement", () => {
    let t = 0;
    const e = new AlertEngine(5 * 60_000, () => t);
    expect(e.evaluate(status("normal"), subs)).toHaveLength(0);
    expect(e.evaluate(status("normal", 2), subs)).toHaveLength(0);
    t = 60_000;
    const degraded = e.evaluate(status("interrompu", 3), subs);
    expect(degraded.map((a) => a.userId).sort()).toEqual(["u1", "u2"]);
    expect(degraded[0].severity).toBe("major");
    expect(e.evaluate(status("interrompu", 4), subs)).toHaveLength(0);
  });

  it("anti-rebond : pas de nouvelle alerte de dégradation avant 5 minutes", () => {
    let t = 0;
    const e = new AlertEngine(5 * 60_000, () => t);
    e.evaluate(status("normal"), subs);
    t = 10 * 60_000;
    expect(e.evaluate(status("perturbe", 2), subs)).not.toHaveLength(0);
    t += 60_000;
    expect(e.evaluate(status("normal", 3), subs).map((a) => a.kind)).toEqual(["line_recovered"]);
    t += 60_000;
    expect(e.evaluate(status("perturbe", 4), subs)).toHaveLength(0); // oscillation trop rapprochée
  });

  it("« ralenti » n'est pas une alerte", () => {
    const e = new AlertEngine();
    e.evaluate(status("normal"), subs);
    expect(e.evaluate(status("ralenti", 2), subs)).toHaveLength(0);
  });
});

describe("arrêts non desservis", () => {
  it("alerte les abonnés de l'arrêt", () => {
    const a = new AlertEngine().evaluate({ type: "stop_alert", data: {
      line_ref: "C01743", line_name: "RER B", stop_id: "IDFM:473364", stop_name: "Cité Universitaire", skipped: 3, window_end: 1 } }, subs);
    expect(a).toHaveLength(1);
    expect(a[0].title).toBe("Cité Universitaire : arrêt non desservi");
  });
});
