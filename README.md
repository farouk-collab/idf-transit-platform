# IDF Transit Platform — données temps réel des transports d'Île-de-France

Plateforme de données de bout en bout sur le réseau francilien : **retards en direct**,
**perturbations** (travaux, grèves, manifestations, accidents, intempéries…), **prédiction
des retards par ML**, carte live et alertes voyageurs.

> Projet de démonstration Data Engineering / MLOps / DevOps. Le plan complet, avec la
> couverture de chaque compétence, est dans [docs/PLAN.md](docs/PLAN.md).

## État d'avancement

- [x] **E0 — Socle** : docker compose, CI GitHub Actions (ruff, pytest, build des images).
- [x] **E1 — Ingestion temps réel** : source PRIM (IDFM, SIRI Lite) ou simulateur → Kafka →
  TimescaleDB (passages + journal des perturbations) et MongoDB (documents de perturbation).
- [x] **E2 — Batch Dagster** : GTFS officiel IDFM (lignes, arrêts, horaires du jour) → `ref.*`,
  parcours réels de toutes les lignes métro / RER / tram pour le simulateur, météo horaire
  Open-Meteo (5 zones) → `raw.weather_hourly`, archive Parquet quotidienne du lac partitionnée par date.
- [x] **E3 — Streaming Flink** : job Flink SQL qui calcule en continu l'état de chaque ligne
  (fenêtre glissante de 10 min, pas d'une minute : retard moyen, part de trains en retard, arrêts non
  desservis → `normal` / `ralenti` / `perturbe` / `interrompu`) et repère les arrêts non desservis à
  répétition. La détection se fait **uniquement à partir des passages**, sans lire les perturbations
  déclarées ; elle retrouve les accidents, colis suspects et interruptions en cours.
- [x] **E4 — dbt** (orchestré par Dagster toutes les 15 min via dagster-dbt, 34 tests) :
  staging → intermediate (chaque passage relié à la perturbation active et à la météo) → marts :
  ponctualité par ligne/heure et par arrêt, **impact de chaque perturbation** comparé au fonctionnement
  normal de la ligne, **synthèse par type** (travaux, grève, manifestation, accident…), **qualité de la
  détection Flink** (rappel, délai, fausses alertes) ; jeu d'entraînement ML sans fuite du futur (testé).
- [x] **E5 — ML / MLOps** : prédiction du retard d'un train à l'arrêt suivant (scikit-learn,
  HistGradientBoosting), suivie et versionnée dans **MLflow** (métriques, importance des variables,
  erreur par type de perturbation, registre de modèles). Le modèle n'est promu « champion » que s'il
  bat la persistance ET l'ancien champion sur le même test. **Airflow** le réentraîne chaque lundi
  (vérification des données → entraînement dans un conteneur isolé).
- [x] **E6 — API FastAPI** : état des lignes (Flink), historique et ponctualité (dbt), recherche
  d'arrêts et prochains départs (GTFS), perturbations et leur impact, qualité de détection,
  **prédiction de retard** par le modèle champion MLflow, **déclaration de perturbation** par un
  opérateur (publiée dans Kafka), **WebSocket** `/ws/live` filtrable par ligne et relais Redis pub/sub ;
  cache **Redis**, authentification **JWT** (rôles lecteur / opérateur, mots de passe bcrypt),
  métriques **Prometheus** sur `/metrics`. Documentation interactive : `/docs`.
- [x] **E7 — Alertes voyageurs (Node.js / TypeScript)** : connexion **OAuth2 GitHub** (code
  d'autorisation, `state` signé anti-CSRF) ou jeton de l'API, abonnement à des lignes, des arrêts et
  des types de perturbation ; le service écoute le canal Redis publié par l'API et pousse en
  **WebSocket** les alertes « annoncé / en cours / terminé » (travaux, grève, manifestation,
  accident…), les dégradations **détectées par Flink** (avec anti-rebond) et les arrêts non desservis ;
  historique dans **MongoDB** (dédoublonné, expiration 7 jours), métriques Prometheus, 13 tests vitest.
- [x] **E8 — Interfaces** :
  - **console d'exploitation React** (Vite, Leaflet, Recharts) : carte du réseau réel colorée par l'état
    Flink en direct (portions interrompues en pointillés, arrêts non desservis), lignes triées par gravité,
    fil des perturbations, impact par type, qualité de détection, ponctualité, déclaration opérateur ;
  - **application voyageur Nuxt / Vue** (PWA installable, service worker, notifications) : connexion
    GitHub, choix des lignes et des types d'alertes, alertes en direct ;
  - **back-office Django** : référentiel GTFS, journal des perturbations filtrable, **annonces planifiées**
    (travaux, grève, manifestation…) publiées en un clic vers le réseau.
- [x] **E9 — BI** : couche dbt `bi` (vues en français, modèle en étoile) lisible par le seul rôle
  PostgreSQL **`bi_reader`** ; **Metabase** provisionné par script (« BI as code » : source de données,
  10 questions SQL, tableau de bord « Réseau IDF — perturbations et ponctualité » recréés à l'identique) ;
  export **Power BI** quotidien par Dagster (CSV UTF-8 « ; » et Parquet) avec mesures DAX, thème et guide
  de connexion directe ([docs/powerbi](docs/powerbi/README.md)).
- [x] **E10 — Production** :
  - **Nginx** en entrée unique HTTPS (TLS 1.2/1.3, note A), routage par sous-domaine, en-têtes de sécurité,
    anti force brute (429 après 6 tentatives), `/metrics` fermé ; surcouche `docker-compose.edge.yml` ;
  - **Prometheus + Grafana** (tableau de bord d'exploitation provisionné, règles d'alerte : service tombé,
    erreurs 5xx, latence, job Flink arrêté, ingestion à l'arrêt) ;
  - **Kubernetes** (Kustomize base + dev + prod) : Pod Security « restricted », images non-root, HPA, PDB,
    NetworkPolicies zéro confiance, Ingress TLS, CronJobs dbt / ML, Job de migration — 67 objets validés ;
  - **AWS** en **Terraform** (VPC, EKS Graviton, MSK TLS, ElastiCache, S3 chiffré, Secrets Manager), validé ;
    livraison des images sur GHCR à chaque tag, analysées par Trivy ([docs/deploiement-aws.md](docs/deploiement-aws.md)) ;
  - **audit de sécurité** Nmap + capture réseau, 8 constats et leurs corrections ([docs/securite/audit.md](docs/securite/audit.md)) ;
  - pile **modulaire** (profils Compose) et limites mémoire : le socle tient en ~3 Go.
- [ ] E11 vitrine.

## Perturbations prises en compte

Chaque perturbation a une **catégorie**, est **prévue** ou **imprévue**, et a un **effet** précis
sur le service, appliqué par le simulateur et reconnu dans les messages PRIM :

| Catégorie | Prévue | Effet sur le service |
|---|---|---|
| Travaux | oui (annoncés) | portion **interrompue** : arrêts non desservis, retard au-delà |
| Grève / mouvement social | oui (annoncée) | **service réduit** : une partie des trains supprimée sur toute la ligne |
| Manifestation | oui (annoncée) | **stations fermées** : les trains passent sans s'arrêter |
| Événement (match, concert) | oui | affluence : **retards** autour des stations concernées |
| Accident de personne | non | portion **interrompue** (45 min à 2 h) |
| Bagage abandonné | non | portion **interrompue** (20 min à 1 h) |
| Panne de matériel, signalisation | non | **retards** sur la portion |
| Intempéries | non (plus probables s'il pleut) | **retards** sur toute la ligne |
| Incident / malaise voyageur | non | **retards** courts |

Cycle de vie : `announced` (prévues uniquement) → `open` → `closed`. Chaque passage indique s'il
a été desservi (`served`) ou supprimé (`skipped`) et quelle perturbation l'explique.

## Architecture (E1)

```mermaid
flowchart LR
  PRIM[IDFM PRIM<br/>SIRI Lite] --> P[Producteur]
  SIM[Simulateur<br/>perturbations typées] --> P
  P --> K1[(transit.passages)]
  P --> K2[(transit.disruptions)]
  K1 --> TS[(TimescaleDB<br/>raw.passages<br/>agrégat 5 min)]
  K2 --> TS2[(TimescaleDB<br/>raw.disruption_events)]
  K2 --> MG[(MongoDB<br/>disruptions)]
```

- **Exactement une fois en base** : offsets Kafka validés après l'écriture + insertions idempotentes.
- **Ordre par ligne** : la clé Kafka est le code de ligne IDFM.
- **Agrégat continu** TimescaleDB : ponctualité par ligne et par tranche de 5 minutes.

## Premiers résultats (4 h simulées, ~98 000 passages, 30 perturbations)

| Mesure | Valeur |
|---|---|
| Interruptions (accident, colis suspect) détectées par Flink | **3 / 3**, en **1,6 min** (médiane) |
| Petits incidents à effet « retard » détectés | 2 / 14 (leur effet est souvent de quelques secondes) |
| Fenêtres dégradées sans perturbation en cours (fausses alertes) | **2,5 %** |
| Retard supplémentaire moyen : accident de personne / colis suspect / signalisation | +222 s / +182 s / +161 s |

### Modèle de retard : résultat honnête

Prédire le retard à l'arrêt suivant est difficile à améliorer : la référence « le retard reste
celui de l'arrêt précédent » (persistance) est déjà très forte. Le modèle apprend donc **l'écart** à
cette référence. Sur le test (20 % les plus récents, jamais vus) :

| | Erreur moyenne (MAE) |
|---|---|
| Moyenne historique ligne × heure | 38,5 s |
| Persistance | 10,7 s |
| **Modèle** | **10,7 s (+0,4 %)** |
| — pendant un incident de signalisation | 32,9 s contre 35,3 s (**-7 %**) |
| — pendant un colis suspect | 29,6 s contre 30,3 s (-2 %) |
| — heures de pointe | 13,3 s contre 13,5 s (-1,5 %) |

Le gain est concentré là où il compte (perturbations, pointe) ; en trafic normal le modèle
se comporte comme la persistance. Le résultat est reporté tel quel, sans maquillage.

## Démarrer

```bash
cp .env.example .env          # mettre PRIM_API_KEY pour les vraies données IDFM, sinon simulateur
docker compose up -d --build                                   # socle (~3 Go)
docker compose --profile streaming --profile ui up -d          # + Flink et interfaces
COMPOSE_PROFILES=streaming,batch,ml,ui,bi,monitoring docker compose up -d   # tout (≥ 12 Go libres)
# « production locale » : tout derrière Nginx en HTTPS
docker compose -f docker-compose.yml -f docker-compose.edge.yml --profile ui --profile monitoring up -d --build
# → https://console.idf.localhost:9443 (certificat auto-signé)
docker exec idf-timescaledb psql -U transit -d transit \
  -c "SELECT line_name, count(*), avg(delay_s) FROM raw.passages GROUP BY 1;"
```

Grafana : http://127.0.0.1:3003 · Prometheus : http://127.0.0.1:9090 ·
Metabase : http://127.0.0.1:3002 (compte admin créé au 1er démarrage, mot de passe dans `.env`) ·
Console : http://127.0.0.1:8030 · App voyageur : http://127.0.0.1:8040 ·
Back-office : http://127.0.0.1:8050 (admin / admin, local) · API : http://127.0.0.1:8010/docs · Alertes : http://127.0.0.1:8020 · MLflow : http://localhost:5501 · Airflow : http://localhost:8093 (admin / admin, local) ·
Flink : http://localhost:8091 · Dagster : http://localhost:3001 (jobs `gtfs_quotidien`, `meteo_horaire`, `archive_quotidienne`) ·
Kafka UI : http://localhost:8090 · TimescaleDB : `localhost:5434` · MongoDB : `localhost:27018`.

## Tests

```bash
pip install -r services/ingestion/requirements.txt pytest ruff
ruff check . && pytest -q
```

Les tests couvrent le simulateur (déterminisme, unicité, effet de chaque type de perturbation,
annonce avant ouverture) et l'adaptateur PRIM (lecture SIRI Lite, classement des messages).
L'adaptateur PRIM est testé sur des réponses d'exemple ; il n'a pas encore été branché sur
l'API réelle (il faut un jeton PRIM).
