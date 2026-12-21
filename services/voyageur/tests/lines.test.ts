import { describe, expect, it } from "vitest";
import { groupByMode, lineLabel, pushAlert, timeAgo, type Alert } from "../utils/lines";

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
