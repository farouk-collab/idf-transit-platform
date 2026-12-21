# IDF Transit Platform — plan du projet

Plateforme de données temps réel sur les transports d'Île-de-France : retards en direct,
prédiction des retards par ML, carte live, alertes voyageurs et outils internes.
Objectif : mobiliser **toutes** les compétences du CV dans un projet cohérent, différent de
la plateforme crypto (autre domaine, autres outils : Flink, Dagster, MongoDB, Redis, Django,
Vue/Nuxt, Node.js, OAuth2, AWS, Nginx, Metabase, Power BI, sécurité).

## Sources de données (réelles, open data)

| Source | Contenu | Accès |
|---|---|---|
| IDFM — GTFS statique | lignes, arrêts, horaires théoriques | open data, sans clé |
| IDFM PRIM — GTFS-RT / SIRI | passages temps réel, perturbations | **jeton PRIM gratuit (compte à créer par Farouk)** |
| Météo (Open-Meteo) | pluie, température (variable explicative ML) | sans clé |
| Simulateur interne | rejoue des passages réalistes si pas de jeton | inclus dans le projet |

## Architecture cible

```mermaid
flowchart LR
  PRIM[IDFM PRIM<br/>SIRI / GTFS-RT] --> P[Producteur Python asyncio]
  SIM[Simulateur] --> P
  P --> K[(Kafka)]
  K --> F[Flink<br/>retards fenêtrés, détection d'incidents]
  F --> K
  K --> C[Consommateur] --> TS[(TimescaleDB)]
  K --> MG[(MongoDB<br/>perturbations brutes)]
  GTFS[GTFS statique] --> DAG[Dagster<br/>assets batch]
  METEO[Open-Meteo] --> DAG
  DAG --> TS
  DAG --> HD[(Lac Parquet<br/>partitionné par date)]
  TS --> DBT[dbt marts]
  DBT --> ML[scikit-learn + MLflow<br/>prédiction de retard]
  AF[Airflow<br/>réentraînement hebdo] --> ML
  DBT --> API[FastAPI<br/>REST + WebSocket]
  ML --> API
  API --> R[(Redis<br/>cache + pub/sub)]
  R --> NOTIF[Node.js / TypeScript<br/>alertes WebSocket, JWT/OAuth2]
  API --> APP[Vue / Nuxt<br/>app voyageur PWA]
  API --> OPS[React<br/>console d'exploitation]
  TS --> ADM[Django admin<br/>référentiel + back-office]
  DBT --> MB[Metabase / Power BI]
  NGINX[Nginx<br/>reverse proxy TLS] --> APP & OPS & API & NOTIF
  API --> PROM[Prometheus] --> GRAF[Grafana]
```

## Couverture des compétences du CV

| Compétence (CV) | Où dans le projet |
|---|---|
| Python, pandas, Scikit-Learn, MLflow | features, modèle de retard, registre MLflow |
| SQL, PostgreSQL, TimescaleDB | entrepôt temps réel (hypertables, agrégats continus) |
| MongoDB | stockage des perturbations SIRI brutes (documents) |
| Redis | cache API + pub/sub des alertes |
| Power BI, Metabase | tableaux de bord ponctualité (Metabase en conteneur, export Power BI) |
| ETL / ELT, Airflow, Dagster, dbt | Dagster pour le batch (GTFS, météo), Airflow pour le réentraînement, dbt pour les marts |
| Kafka, Flink | bus d'événements, état des lignes en flux (Flink SQL) ; archive en lac Parquet partitionné (pas de cluster Hadoop/HDFS : non justifié à cette échelle) |
| Docker, Kubernetes, Git, GitHub Actions, CI/CD | compose en dev, manifests Kustomize, CI lint/tests/build |
| Prometheus, Grafana, Linux, Bash | métriques de chaque service, scripts d'exploitation |
| AWS, Render, Vercel | déploiement : S3 (archive), EKS ou EC2 ; front Nuxt sur Vercel |
| FastAPI, Django, Node.js, TypeScript | API data, back-office, service d'alertes |
| React, Vue.js / Nuxt | console d'exploitation (React), app voyageur (Nuxt PWA) |
| API REST, WebSocket, JWT, OAuth2 | API + flux live, auth JWT, connexion OAuth2 (GitHub/Google) |
| Proxmox, Nginx, Wireshark, Nmap | Nginx reverse proxy TLS ; doc d'audit sécurité (scan Nmap, capture Wireshark) |
| Jira, Postman, Agile Scrum | backlog en sprints, collection Postman de l'API |

## Étapes (une PR et une vérification par étape)

- [x] **E0 — Socle** : dépôt, docker compose, conventions, CI minimale.
- [x] **E1 — Ingestion temps réel** : producteur (PRIM ou simulateur) → Kafka → TimescaleDB, MongoDB.
- [x] **E2 — Batch** : Dagster (GTFS statique, météo) + archive en lac Parquet.
- [x] **E3 — Streaming** : job Flink de retards fenêtrés et détection d'incidents.
- [x] **E4 — dbt** : staging → marts (ponctualité par ligne/arrêt/heure), tests.
- [x] **E5 — ML** : prédiction de retard, MLflow, évaluation honnête vs référence ; Airflow pour le réentraînement.
- [x] **E6 — API** : FastAPI REST + WebSocket, cache Redis, JWT.
- [x] **E7 — Alertes** : service Node.js/TypeScript, OAuth2, abonnements par ligne.
- [x] **E8 — Fronts** : console React, app voyageur Nuxt (PWA), back-office Django.
- [x] **E9 — BI** : Metabase + export Power BI.
- [x] **E10 — Prod** : Nginx TLS, Kubernetes (Kustomize), Prometheus/Grafana, déploiement AWS, doc sécurité.
- [ ] **E11 — Vitrine** : README, vidéo de démo, ajout au CV et au portfolio.
