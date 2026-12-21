import { Bar, BarChart, CartesianGrid, Line as ChartLine, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CATEGORY_LABEL } from "../api";

export interface Impact { category: string; disruptions: number; avg_extra_delay_s: number | null; avg_duration_min: number | null; skipped_stops: number }
export interface Detection { effect: string; disruptions: number; detected: number; recall: number; median_detection_delay_min: number | null; false_alarm_share: number | null }
export interface Punct { service_date: string; hour_paris: number; on_time_rate: number; avg_delay_s: number }

/** Impact par type de perturbation, qualité de la détection Flink et ponctualité de la ligne choisie (dbt). */
export function Analytics({ impact, detection, punctuality, lineName }: { impact: Impact[]; detection: Detection[]; punctuality: Punct[]; lineName: string | null }) {
  // PostgreSQL renvoie les NUMERIC en texte dans le JSON : conversion explicite en nombres.
  const impactData = impact.filter((i) => i.avg_extra_delay_s !== null)
    .map((i) => ({ label: CATEGORY_LABEL[i.category] ?? i.category, avg_extra_delay_s: Number(i.avg_extra_delay_s) }))
    .sort((a, b) => b.avg_extra_delay_s - a.avg_extra_delay_s);
  const punctData = [...punctuality].reverse().map((p) => ({ h: `${p.hour_paris}h`, ponctualite: Math.round(Number(p.on_time_rate) * 1000) / 10, retard: Number(p.avg_delay_s) }));
  return (
    <section className="panel analytics">
      <h2>Analyse <small>modèles dbt</small></h2>
      <h3>Retard supplémentaire moyen par type de perturbation (s)</h3>
      <ResponsiveContainer width="100%" height={Math.max(140, impactData.length * 26)}>
        <BarChart data={impactData} layout="vertical" margin={{ left: 20 }}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis type="number" />
          <YAxis type="category" dataKey="label" width={150} interval={0} />
          <Tooltip />
          <Bar dataKey="avg_extra_delay_s" name="retard en plus (s)" fill="#e8590c" />
        </BarChart>
      </ResponsiveContainer>
      <h3>Détection automatique (Flink)</h3>
      <table>
        <thead><tr><th>Effet</th><th>Détectées</th><th>Rappel</th><th>Délai médian</th><th>Fausses alertes</th></tr></thead>
        <tbody>
          {detection.map((d) => (
            <tr key={d.effect}>
              <td>{d.effect}</td><td>{d.detected} / {d.disruptions}</td><td>{Math.round(Number(d.recall) * 100)} %</td>
              <td>{d.median_detection_delay_min !== null ? `${Number(d.median_detection_delay_min).toFixed(1)} min` : "—"}</td>
              <td>{d.false_alarm_share !== null ? `${(Number(d.false_alarm_share) * 100).toFixed(1)} %` : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h3>Ponctualité {lineName ? `— ${lineName}` : "(cliquez une ligne)"}</h3>
      {punctData.length > 0 && (
        <ResponsiveContainer width="100%" height={160}>
          <LineChart data={punctData}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="h" />
            <YAxis domain={[0, 100]} unit=" %" />
            <Tooltip />
            <ChartLine type="monotone" dataKey="ponctualite" name="à l'heure (%)" stroke="#2e9d5b" dot={false} />
          </LineChart>
        </ResponsiveContainer>
      )}
    </section>
  );
}
