import { useState } from "react";
import { CATEGORY_LABEL, declareDisruption, lineLabel, login, type Line } from "../api";

const EFFECTS: Record<string, string> = {
  interrupted: "Trafic interrompu", reduced_service: "Service réduit", stations_closed: "Stations fermées", delay: "Retards",
};
const DEFAULT_EFFECT: Record<string, string> = {
  travaux: "interrupted", greve: "reduced_service", manifestation: "stations_closed", accident_personne: "interrupted",
  colis_suspect: "interrupted",
};

/** Déclaration d'une perturbation par un opérateur (JWT rôle « operator ») → publiée dans Kafka par l'API. */
export function DeclareForm({ lines }: { lines: Line[] }) {
  const [token, setToken] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [form, setForm] = useState({ line_ref: "", category: "travaux", effect: "interrupted", message: "", starts_in_min: 0, duration_min: 120 });

  if (!token) {
    return (
      <form className="panel declare" onSubmit={async (e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        try {
          const r = await login(String(f.get("u")), String(f.get("p")));
          if (r.role !== "operator") throw new Error("compte sans rôle opérateur");
          setToken(r.access_token); setError(null);
        } catch (err) { setError(String(err)); }
      }}>
        <h2>Déclarer une perturbation <small>réservé aux opérateurs</small></h2>
        <input name="u" placeholder="identifiant" autoComplete="username" />
        <input name="p" type="password" placeholder="mot de passe" autoComplete="current-password" />
        <button>Se connecter</button>
        {error && <p className="error">{error}</p>}
      </form>
    );
  }
  const set = (k: string, v: string | number) => setForm({ ...form, [k]: v });
  return (
    <form className="panel declare" onSubmit={async (e) => {
      e.preventDefault();
      try {
        const d = await declareDisruption(token, { ...form, planned: form.starts_in_min > 0 || ["travaux", "greve", "manifestation", "evenement"].includes(form.category) });
        setDone(`Publié : ${d.disruption_id}`); setError(null);
      } catch (err) { setError(String(err)); }
    }}>
      <h2>Déclarer une perturbation</h2>
      <select required value={form.line_ref} onChange={(e) => set("line_ref", e.target.value)}>
        <option value="">Ligne…</option>
        {lines.map((l) => <option key={l.line_ref} value={l.line_ref}>{lineLabel(l)}</option>)}
      </select>
      <select value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value, effect: DEFAULT_EFFECT[e.target.value] ?? "delay" })}>
        {Object.entries(CATEGORY_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      <select value={form.effect} onChange={(e) => set("effect", e.target.value)}>
        {Object.entries(EFFECTS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      <textarea required minLength={5} placeholder="Message voyageurs" value={form.message} onChange={(e) => set("message", e.target.value)} />
      <label>Début dans (min) <input type="number" min={0} value={form.starts_in_min} onChange={(e) => set("starts_in_min", Number(e.target.value))} /></label>
      <label>Durée (min) <input type="number" min={5} value={form.duration_min} onChange={(e) => set("duration_min", Number(e.target.value))} /></label>
      <button>Publier</button>
      {done && <p className="ok">{done}</p>}
      {error && <p className="error">{error}</p>}
    </form>
  );
}
