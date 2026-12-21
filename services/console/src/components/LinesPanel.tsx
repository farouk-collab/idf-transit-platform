import { STATE_COLOR, lineLabel, type Line, type LineState } from "../api";

interface Props {
  lines: Line[];
  states: Record<string, { state: LineState; reason?: string }>;
  selected: string | null;
  onSelect: (lineRef: string) => void;
}

const ORDER: Record<LineState, number> = { interrompu: 0, perturbe: 1, ralenti: 2, normal: 3 };

/** Lignes triées par gravité : ce qui va mal apparaît en premier. */
export function LinesPanel({ lines, states, selected, onSelect }: Props) {
  const rows = lines
    .map((l) => ({ ...l, live: states[l.line_ref] ?? { state: (l.state ?? "normal") as LineState, reason: l.reason ?? undefined } }))
    .sort((a, b) => ORDER[a.live.state] - ORDER[b.live.state] || lineLabel(a).localeCompare(lineLabel(b), "fr", { numeric: true }));
  const counts = rows.reduce<Record<string, number>>((acc, r) => ({ ...acc, [r.live.state]: (acc[r.live.state] ?? 0) + 1 }), {});
  return (
    <section className="panel">
      <h2>Lignes <small>{counts.interrompu ?? 0} interrompues · {counts.perturbe ?? 0} perturbées · {counts.ralenti ?? 0} ralenties</small></h2>
      <ul className="lines">
        {rows.map((l) => (
          <li key={l.line_ref} className={selected === l.line_ref ? "sel" : ""} onClick={() => onSelect(l.line_ref)}>
            <span className="badge" style={{ background: l.color ? `#${l.color}` : "#666" }}>{l.short_name}</span>
            <span className="name">{lineLabel(l)}</span>
            <span className="state" style={{ color: STATE_COLOR[l.live.state] }}>{l.live.state}</span>
            {l.live.reason && l.live.state !== "normal" && <span className="reason">{l.live.reason}</span>}
          </li>
        ))}
      </ul>
    </section>
  );
}
