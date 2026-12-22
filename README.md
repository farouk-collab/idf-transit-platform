# IDF Transit Platform — données temps réel des transports d'Île-de-France

Plateforme de données de bout en bout sur le réseau francilien : **retards en direct**,
**perturbations** (travaux, grèves, manifestations, accidents, intempéries…), **prédiction
des retards par ML**, carte live et alertes voyageurs.

> Projet de démonstration Data Engineering / MLOps / DevOps. Le plan complet, avec la
> couverture de chaque compétence, est dans [docs/PLAN.md](docs/PLAN.md).

![Console d'exploitation](docs/demo/console.jpg)

🎬 [Vidéo de démonstration (2 min 18)](docs/demo/demo.mp4) — console en direct, itinéraires Neomeo avec leur fiabilité et plusieurs correspondances,
bus, marche, vélo et voiture, alerte voyageur reçue en temps réel,
back-office, API, job Flink.

## État d'avancement

- [x] **E0 — Socle** : docker compose, CI GitHub Actions (ruff, pytest, build des images).
- [x] **E1 — Ingestion temps réel** : source PRIM (IDFM : SIRI Lite + perturbations, testée en réel) ou simulateur → Kafka →
  TimescaleDB (passages + journal des perturbations) et MongoDB (documents de perturbation).
- [x] **E2 — Batch Dagster** : GTFS officiel IDFM (lignes, arrêts, horaires du jour et du lendemain) → `ref.*`,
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
  - **application voyageur « Neomeo » (Nuxt / Vue, PWA)** : itinéraires calculés **en mémoire par un
    Connection Scan Algorithm** (numba, ≈ 0,1 s sur 2,8 millions de connexions) : métro, RER, train, tram et
    **bus**, **jusqu'à 3 correspondances**, correspondances **à pied entre stations proches** (Châtelet ↔
    Châtelet - Les Halles…), front de Pareto durée / correspondances puis alternatives sur d'autres lignes,
    **heure de départ au choix** (aujourd'hui ou demain) ou **« arriver avant »** (départ le plus tardif,
    par dichotomie), départ et arrivée à une **adresse** (Base Adresse Nationale, Géoplateforme IGN) ou à
    **ma position** (géolocalisation), rejointes **à pied ou à vélo** (vélo + transports : arrêts jusqu'à
    3,5 km, stationnement compris), frise des arrêts heure par heure, et **classés par
    fiabilité** au choix : chaque tronçon affiche la ponctualité historique de la ligne à cette heure (dbt)
    et son état en direct (Flink), avec l'arrivée probable ; le même trajet **à pied, à vélo et en voiture**
    (routeur OSRM d'OpenStreetMap, marge de trafic et CO₂ pour la voiture) ; prochains départs par station
    (tous les quais regroupés, vrai terminus des RER), info trafic en direct, trajets favoris, lignes
    suivies et alertes en direct (connexion GitHub) ; trois ambiances au choix (Riviera, Minuit, Crépuscule) ;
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
- [x] **E11 — Vitrine** : README, [vidéo de démonstration](docs/demo/demo.mp4) (2 min 18, script Playwright reproductible), ajout au CV et au portfolio.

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

## Architecture

```mermaid
flowchart LR
  PRIM[IDFM PRIM<br/>SIRI Lite] --> P[Producteur Python]
  SIM[Simulateur<br/>46 lignes réelles] --> P
  P --> K[(Kafka)]
  K --> F[Flink SQL<br/>état des lignes, alertes d'arrêt] --> K
  K --> SK[Sinks] --> TS[(TimescaleDB)]
  SK --> MG[(MongoDB<br/>perturbations)]
  GTFS[GTFS IDFM] --> DG[Dagster]
  METEO[Open-Meteo] --> DG
  DG --> TS
  DG --> LAKE[(Lac Parquet)]
  DG --> DBT[dbt<br/>46 tests] --> TS
  TS --> ML[scikit-learn<br/>+ MLflow]
  AF[Airflow<br/>réentraînement hebdo] --> ML
  TS --> API[FastAPI<br/>REST, WebSocket, JWT]
  ML --> API
  API --> R[(Redis<br/>cache + pub/sub)]
  R --> AL[Alertes Node.js / TS<br/>OAuth2 GitHub]
  API --> CON[Console React]
  AL --> VOY[App voyageur Nuxt PWA]
  TS --> DJ[Back-office Django]
  DJ --> API
  TS --> MB[Metabase / Power BI]
  NG[Nginx HTTPS] --> CON & VOY & API & AL & DJ & MB
  API & AL & F --> PR[Prometheus] --> GR[Grafana]
```

- **Exactement une fois en base** : offsets Kafka validés après l'écriture + insertions idempotentes.
- **Ordre par ligne** : la clé Kafka est le code de ligne IDFM.
- **Détection sans tricher** : Flink ne lit que les passages des trains, jamais les perturbations déclarées.
- **Pas de fuite du futur** dans le jeu d'entraînement ML (test dbt dédié).

## Résultats

Réseau simulé sur les **46 lignes réelles** (métro, RER, train, tram, VAL), ~700 000 passages,
93 perturbations. Ponctualité globale (retard ≤ 3 min) : **90,4 %**.

**Impact par type de perturbation** (comparé à la même ligne, à la même heure, hors perturbation) :

| Type | Nature | Effet | Nombre | Durée moy. | Retard en plus |
|---|---|---|---|---|---|
| Accident de personne | imprévue | trafic interrompu | 2 | 90 min | +129 s |
| Bagage abandonné | imprévue | trafic interrompu | 6 | 36 min | +103 s |
| Signalisation | imprévue | retards | 15 | 55 min | +73 s |
| Panne de matériel | imprévue | retards | 9 | 38 min | +33 s |
| Intempéries | imprévue | retards | 2 | 193 min | +15 s |
| Incident / malaise voyageur | imprévue | retards courts | 45 | 13 min | +1 à +7 s |
| Travaux | prévue (annoncés ~13 h avant) | trafic interrompu | 2 | 295 min | trains supprimés |
| Grève | prévue (annoncée ~26 h avant) | service réduit | 5 | 424 min | trains supprimés |
| Manifestation | prévue | stations fermées | 3 | 256 min | stations sautées |

Pour une grève, des travaux ou une manifestation, l'effet se mesure en trains ou en arrêts
supprimés, pas en retard : c'est voulu.

**Détection automatique par Flink, seuils appris par ligne et par heure.** Une règle fixe
(« ralentie au-delà de 2 min de retard moyen ») sonnait à chaque heure de pointe : 97 % des
fausses alertes venaient de là. dbt apprend désormais, pour chaque ligne et chaque heure, le
retard habituel hors perturbation (99ᵉ centile + marge) ; Flink lit ces seuils en direct par une
jointure JDBC (cache d'une heure, repli sur les règles fixes sans historique).

Évaluation honnête : seuils appris sur les 60 % les plus anciens de l'historique, testés sur les
40 % les plus récents, jamais vus ([fct_threshold_evaluation](transform/dbt/models/marts/fct_threshold_evaluation.sql)) :

| Sur la période de test | Règles fixes | Seuils par ligne et heure |
|---|---|---|
| **Fausses alertes** (fenêtres dégradées sans perturbation) | 31,8 % | **10,2 %** |
| Interruptions (accident, colis suspect, travaux) | 22 / 22 en 0,9 min | 22 / 22 en 0,9 min |
| Service réduit (grève) | 4 / 6 | 4 / 6 |
| Retards seuls (incidents, pannes…) | 39 / 139 (28 %) | 36 / 139 (26 %) |

Les fausses alertes sont divisées par trois sans rien perdre sur les interruptions ; en
contrepartie, trois petits incidents de retard de plus passent inaperçus. Les petits retards
restent le point faible : leur effet se confond souvent avec la variation normale.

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

## Compétences mobilisées

| Domaine | Outils |
|---|---|
| Streaming | Kafka (KRaft), Flink SQL, WebSocket |
| Batch & orchestration | Dagster, Airflow, dbt, lac Parquet |
| Bases | TimescaleDB / PostgreSQL, MongoDB, Redis |
| ML / MLOps | pandas, scikit-learn, MLflow (registre, alias « champion », promotion conditionnelle) |
| Back-end | FastAPI, Django, Node.js / TypeScript (Express), JWT, OAuth2 |
| Front-end | React (Vite, Leaflet, Recharts), Vue / Nuxt (PWA) |
| BI | Metabase provisionné par script, export Power BI + mesures DAX |
| DevOps | Docker Compose (profils), GitHub Actions, Kubernetes (Kustomize), Terraform AWS, GHCR + Trivy |
| Exploitation & sécurité | Nginx TLS, Prometheus, Grafana, Nmap, capture réseau |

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
ruff check . && pytest -q                       # 64 tests Python (simulateur, PRIM, Dagster, ML, API, itinéraires, back-office)
(cd services/alerts && npm ci && npx vitest run)     # 13 tests : règles d'alerte, OAuth2, anti-rebond
(cd services/console && npm ci && npx vitest run)    # 2 tests
(cd services/voyageur && npm ci && npx vitest run)   # 3 tests
docker compose --profile transform run --rm dbt build   # 46 tests dbt
```

La CI GitHub Actions lance tout cela, plus la validation Kubernetes (kubeconform), Terraform
(`fmt`, `validate`), Nginx (`nginx -t`) et la construction des images.

**Données réelles PRIM** : avec un jeton dans `.env`, le producteur interroge l'API réelle d'IDFM
(vérifié le 22/12/2026 : 46 lignes, ≈ 12 000 passages en 10 minutes, 27 perturbations en cours).
Deux écarts avec la documentation SIRI, gérés et testés : l'ancienne API `general-message` n'est plus
servie (404), les perturbations viennent de `disruptions_bulk` ; et les métros RATP ne publient que
l'heure estimée, sans heure théorique : leurs passages comptent pour la cadence et les suppressions,
pas pour le retard. Sans jeton, le projet tourne sur le simulateur.

---

<sub>Conçu et développé par Ayinde Farouk SALAMI · [github.com/farouk-collab](https://github.com/farouk-collab)</sub>
