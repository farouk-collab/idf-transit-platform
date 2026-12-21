"""Provisionne Metabase de façon idempotente : compte admin, source de données (lecture seule sur
le schéma `bi`), questions SQL et tableau de bord « Réseau IDF — perturbations et ponctualité ».

Relancer le script met à jour les questions et le tableau de bord existants au lieu d'en créer
de nouveaux : la BI est versionnée dans le dépôt comme le reste (« BI as code »).
"""
import os
import sys
import time

import requests

MB = os.getenv("MB_URL", "http://metabase:3000")
ADMIN_EMAIL = os.getenv("MB_ADMIN_EMAIL", "admin@idf-transit.local")
ADMIN_PASSWORD = os.getenv("MB_ADMIN_PASSWORD", "")
DB_NAME = "IDF Transit (BI)"
DB_DETAILS = {
    "host": os.getenv("PG_HOST", "timescaledb"), "port": 5432, "dbname": os.getenv("PG_DB", "transit"),
    "user": os.getenv("BI_USER", "bi_reader"), "password": os.getenv("BI_PASSWORD", "bi_reader"),
    "schema-filters-type": "inclusion", "schema-filters-patterns": "bi", "ssl": False,
}
DASHBOARD = "Réseau IDF — perturbations et ponctualité"
COLLECTION = "IDF Transit"

# (nom, type d'affichage, SQL, réglages d'affichage, position [ligne, colonne, largeur, hauteur])
CARDS = [
    ("Ponctualité (dernières 24 h)", "scalar",
     """SELECT round(100 * sum(taux_ponctualite * passages) / nullif(sum(passages), 0), 1) AS "Ponctualité (%)"
        FROM bi.fait_ponctualite_horaire
        WHERE (jour + make_interval(hours => heure)) >= (now() AT TIME ZONE 'Europe/Paris') - interval '24 hours'""",
     {"scalar.suffix": " %"}, [0, 0, 6, 4]),
    ("Lignes dégradées en ce moment", "scalar",
     """SELECT count(*) AS "Lignes" FROM bi.etat_lignes_actuel WHERE etat IN ('perturbe', 'interrompu')""",
     {}, [0, 6, 6, 4]),
    ("Perturbations en cours ou annoncées", "scalar",
     """SELECT count(*) AS "Perturbations" FROM bi.fait_perturbation WHERE NOT terminee""", {}, [0, 12, 6, 4]),
    ("Interruptions détectées automatiquement", "scalar",
     """SELECT round(100 * taux_detection, 0) AS "Taux (%)" FROM bi.qualite_detection
        WHERE effet = 'Trafic interrompu'""", {"scalar.suffix": " %"}, [0, 18, 6, 4]),
    ("Ponctualité par heure (réseau)", "line",
     """SELECT heure AS "Heure", round(100 * sum(taux_ponctualite * passages) / nullif(sum(passages), 0), 1) AS "Ponctualité (%)",
               round(sum(retard_moyen_s * passages) / nullif(sum(passages), 0), 0) AS "Retard moyen (s)"
        FROM bi.fait_ponctualite_horaire GROUP BY heure ORDER BY heure""",
     {"graph.dimensions": ["Heure"], "graph.metrics": ["Ponctualité (%)"], "graph.y_axis.min": 0}, [4, 0, 12, 6]),
    ("Retard supplémentaire par type de perturbation (s)", "bar",
     """SELECT type_perturbation AS "Type", retard_supplementaire_moyen_s AS "Retard en plus (s)"
        FROM bi.synthese_type_perturbation WHERE retard_supplementaire_moyen_s IS NOT NULL
        ORDER BY retard_supplementaire_moyen_s DESC""",
     {"graph.dimensions": ["Type"], "graph.metrics": ["Retard en plus (s)"]}, [4, 12, 12, 6]),
    ("Lignes les moins ponctuelles", "table",
     """SELECT l.ligne AS "Ligne", l.mode AS "Mode",
               round(100 * sum(f.taux_ponctualite * f.passages) / nullif(sum(f.passages), 0), 1) AS "Ponctualité (%)",
               sum(f.arrets_non_desservis) AS "Arrêts non desservis", sum(f.nb_perturbations) AS "Perturbations"
        FROM bi.fait_ponctualite_horaire f JOIN bi.dim_ligne l USING (code_ligne)
        GROUP BY l.ligne, l.mode ORDER BY 3 ASC NULLS LAST LIMIT 10""", {}, [10, 0, 12, 7]),
    ("Perturbations par type", "bar",
     """SELECT type_perturbation AS "Type", nature AS "Nature", count(*) AS "Nombre"
        FROM bi.fait_perturbation GROUP BY 1, 2 ORDER BY 3 DESC""",
     {"graph.dimensions": ["Type", "Nature"], "graph.metrics": ["Nombre"], "stackable.stack_type": "stacked"},
     [10, 12, 12, 7]),
    ("Détection automatique par Flink", "table",
     """SELECT effet AS "Effet", perturbations_evaluees AS "Évaluées", detectees AS "Détectées",
               round(100 * taux_detection, 0) AS "Taux (%)", delai_median_min AS "Délai médian (min)",
               round(100 * part_fausses_alertes, 1) AS "Fausses alertes (%)"
        FROM bi.qualite_detection ORDER BY effet""", {}, [17, 0, 12, 5]),
    ("Dernières perturbations", "table",
     """SELECT p.debut AS "Début", l.ligne AS "Ligne", p.type_perturbation AS "Type", p.effet AS "Effet",
               round(p.duree_min) AS "Durée (min)", p.arrets_non_desservis AS "Arrêts non desservis",
               p.retard_supplementaire_s AS "Retard en plus (s)",
               CASE WHEN p.detectee_par_flink THEN 'oui' WHEN p.detectee_par_flink IS NULL THEN '—' ELSE 'non' END
                 AS "Détectée"
        FROM bi.fait_perturbation p LEFT JOIN bi.dim_ligne l USING (code_ligne)
        ORDER BY p.debut DESC LIMIT 25""", {}, [17, 12, 12, 9]),
]


class Metabase:
    def __init__(self):
        self.s = requests.Session()

    def call(self, method: str, path: str, **kw):
        r = self.s.request(method, f"{MB}/api{path}", timeout=60, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} → {r.status_code} {r.text[:300]}")
        return r.json() if r.content else None

    def wait_ready(self) -> None:
        for _ in range(120):
            try:
                if requests.get(f"{MB}/api/health", timeout=5).json().get("status") == "ok":
                    return
            except Exception:  # noqa: BLE001
                pass
            time.sleep(5)
        raise RuntimeError("Metabase ne démarre pas")

    def setup_or_login(self) -> None:
        props = self.call("GET", "/session/properties")
        if props.get("setup-token") and not props.get("has-user-setup"):
            self.call("POST", "/setup", json={
                "token": props["setup-token"],
                "user": {"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD, "first_name": "Admin",
                         "last_name": "IDF Transit", "site_name": "IDF Transit"},
                "prefs": {"site_name": "IDF Transit", "site_locale": "fr", "allow_tracking": False},
            })
            print("[metabase] instance initialisée")
        session = self.call("POST", "/session", json={"username": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
        self.s.headers["X-Metabase-Session"] = session["id"]

    def database(self) -> int:
        existing = [d for d in self.call("GET", "/database")["data"] if d["name"] == DB_NAME]
        if existing:
            db_id = existing[0]["id"]
            self.call("PUT", f"/database/{db_id}", json={"details": DB_DETAILS})
        else:
            db_id = self.call("POST", "/database", json={"engine": "postgres", "name": DB_NAME,
                                                         "details": DB_DETAILS, "is_full_sync": True})["id"]
            print(f"[metabase] source de données créée (id {db_id})")
        self.call("POST", f"/database/{db_id}/sync_schema")
        return db_id

    def collection(self) -> int:
        for c in self.call("GET", "/collection"):
            if c.get("name") == COLLECTION and not c.get("archived"):
                return c["id"]
        return self.call("POST", "/collection", json={"name": COLLECTION, "color": "#1d2433"})["id"]

    def upsert_cards(self, db_id: int, coll_id: int) -> dict[str, int]:
        existing = {c["name"]: c["id"] for c in self.call("GET", "/card") if c.get("collection_id") == coll_id}
        ids = {}
        for name, display, sql, viz, _ in CARDS:
            body = {"name": name, "display": display, "collection_id": coll_id, "visualization_settings": viz,
                    "dataset_query": {"type": "native", "database": db_id, "native": {"query": sql}}}
            if name in existing:
                self.call("PUT", f"/card/{existing[name]}", json=body)
                ids[name] = existing[name]
            else:
                ids[name] = self.call("POST", "/card", json=body)["id"]
        return ids

    def dashboard(self, coll_id: int, card_ids: dict[str, int]) -> int:
        found = [d for d in self.call("GET", "/dashboard") if d["name"] == DASHBOARD and not d.get("archived")]
        dash_id = found[0]["id"] if found else self.call("POST", "/dashboard", json={
            "name": DASHBOARD, "collection_id": coll_id,
            "description": "Ponctualité, impact des travaux, grèves, manifestations et accidents, détection Flink.",
        })["id"]
        dashcards = [{"id": -(i + 1), "card_id": card_ids[name], "row": pos[0], "col": pos[1],
                      "size_x": pos[2], "size_y": pos[3], "parameter_mappings": [], "visualization_settings": {}}
                     for i, (name, _, _, _, pos) in enumerate(CARDS)]
        self.call("PUT", f"/dashboard/{dash_id}", json={"dashcards": dashcards})
        return dash_id


def main() -> None:
    if len(ADMIN_PASSWORD) < 8:
        sys.exit("MB_ADMIN_PASSWORD manquant ou trop court (8 caractères minimum)")
    mb = Metabase()
    mb.wait_ready()
    mb.setup_or_login()
    db_id = mb.database()
    time.sleep(10)  # laisse Metabase découvrir les vues du schéma bi
    coll = mb.collection()
    cards = mb.upsert_cards(db_id, coll)
    dash = mb.dashboard(coll, cards)
    public = os.getenv("MB_PUBLIC_URL", MB)
    print(f"[metabase] {len(cards)} questions, tableau de bord : {public}/dashboard/{dash}")


if __name__ == "__main__":
    main()
