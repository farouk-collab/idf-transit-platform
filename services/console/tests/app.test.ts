import { describe, expect, it } from "vitest";
import { lineLabel } from "../src/api";
import { applyLive } from "../src/state";

describe("console", () => {
  it("nomme les lignes comme les voyageurs", () => {
    expect(lineLabel({ mode: "rail", short_name: "B" })).toBe("RER B");
    expect(lineLabel({ mode: "rail", short_name: "H" })).toBe("Train H");
    expect(lineLabel({ mode: "tram", short_name: "T7" })).toBe("Tram T7");
    expect(lineLabel({ mode: "metro", short_name: "14" })).toBe("Métro 14");
  });

  it("met à jour l'état d'une ligne depuis le flux live, sans recréer l'objet si rien ne change", () => {
    const s0 = { C01742: { state: "normal" as const } };
    const s1 = applyLive(s0, { type: "line_status", data: { line_ref: "C01742", state: "interrompu", reason: "3 arrêts" } });
    expect(s1.C01742.state).toBe("interrompu");
    expect(applyLive(s1, { type: "line_status", data: { line_ref: "C01742", state: "interrompu", reason: "3 arrêts" } })).toBe(s1);
    expect(applyLive(s1, { type: "disruption", data: {} })).toBe(s1);
  });
});
