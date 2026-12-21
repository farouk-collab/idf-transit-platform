import { CATEGORY_LABEL, type Disruption } from "../api";

const STATUS: Record<string, string> = { announced: "Annoncé", open: "En cours", closed: "Terminé" };

export function DisruptionsFeed({ items }: { items: Disruption[] }) {
  return (
    <section className="panel">
      <h2>Perturbations <small>travaux, grèves, manifestations, accidents…</small></h2>
      <ul className="feed">
        {items.slice(0, 40).map((d, i) => {
          const status = d.status ?? d.last_status ?? "open";
          return (
            <li key={`${d.disruption_id}-${status}-${i}`} className={`sev-${d.severity} st-${status}`}>
              <span className="tag">{STATUS[status] ?? status}</span>
              <span className="tag cat">{CATEGORY_LABEL[d.category] ?? d.category}{d.planned ? " · prévu" : ""}</span>
              <p>{d.message}</p>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
