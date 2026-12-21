import { describe, expect, it } from "vitest";
import { reliabilityTone, clock, toggleFavorite, formatWait, groupByMode, lineLabel, minutesUntil, pushAlert, roundelShape, textOn, timeAgo, type Alert } from "../utils/lines";

describe("application voyageur", () => {
  it("regroupe les lignes par mode, triées naturellement, sans TER", () => {
    const groups = groupByMode([
      { line_ref: "1", short_name: "10", mode: "metro", color: null },
      { line_ref: "2", short_name: "2", mode: "metro", color: null },
      { line_ref: "3", short_name: "B", mode: "rail", color: null },
      { line_ref: "4", short_name: "TER", mode: "rail", color: null },
      { line_ref: "5", short_name: "T7", mode: "tram", color: null },
    ]);
    expect(groups.map(([m]) => m)).toEqual(["metro", "rail", "tram"]);
    expect(groups[0][1].map((l) => l.short_name)).toEqual(["2", "10"]);
    expect(groups[1][1]).toHaveLength(1);
    expect(lineLabel(groups[1][1][0])).toBe("RER B");
  });

  it("n'affiche pas deux fois la même alerte", () => {
    const a = { sourceId: "D1:open", createdAt: 1 } as Alert;
    const list = pushAlert(pushAlert([], a), a);
    expect(list).toHaveLength(1);
  });

  it("indique l'ancienneté", () => {
    expect(timeAgo(0, 30_000)).toBe("à l'instant");
    expect(timeAgo(0, 5 * 60_000)).toBe("il y a 5 min");
    expect(timeAgo(0, 3 * 3600_000)).toBe("il y a 3 h");
  });
});

describe("présentation Voya", () => {
  it("choisit un texte lisible sur la couleur de la ligne", () => {
    expect(textOn("FFCD00")).toBe("#15200c"); // jaune du métro 1 : texte sombre
    expect(textOn("6E1E78")).toBe("#ffffff"); // violet du métro 14 : texte blanc
    expect(textOn(null)).toBe("#ffffff");
  });

  it("calcule l'attente, y compris après minuit", () => {
    expect(minutesUntil("12:10:30", 12 * 3600)).toBe(10);
    expect(minutesUntil("24:05:00", 23 * 3600 + 58 * 60)).toBe(7);
    expect(minutesUntil("11:00:00", 12 * 3600)).toBe(0);
    expect(formatWait(0)).toBe("À quai");
    expect(formatWait(75)).toBe("1 h 15");
  });

  it("donne la forme de pastille par mode", () => {
    expect(roundelShape("metro")).toBe("circle");
    expect(roundelShape("rail")).toBe("square");
    expect(roundelShape("tram")).toBe("pill");
  });
});

describe("itinéraires et favoris", () => {
  it("formate l'heure, y compris après minuit", () => {
    expect(clock(20 * 3600 + 35 * 60)).toBe("20:35");
    expect(clock(24 * 3600 + 5 * 60)).toBe("00:05");
  });

  it("ajoute puis retire un trajet favori, sans doublon", () => {
    const t = { from: "Gare de Lyon", to: "Saint-Lazare" };
    const once = toggleFavorite([], t);
    expect(once).toEqual([t]);
    expect(toggleFavorite(once, { ...t })).toEqual([]);
  });
});

describe("fiabilité et bus", () => {
  it("traduit un score de fiabilité en libellé et en ton", () => {
    expect(reliabilityTone(0.93)).toEqual({ label: "Fiable à 93 %", tone: "good" });
    expect(reliabilityTone(0.8).tone).toBe("fair");
    expect(reliabilityTone(0.5).tone).toBe("poor");
    expect(reliabilityTone(null)).toEqual({ label: "Fiabilité inconnue", tone: "unknown" });
  });

  it("nomme les bus et leur donne une pastille propre", () => {
    expect(lineLabel({ mode: "bus", short_name: "91" })).toBe("Bus 91");
    expect(roundelShape("bus")).toBe("bus");
  });
});
