# Déploiement en production sur AWS

Cible : région **Paris (eu-west-3)**, Kubernetes managé (EKS), données sur des services managés.
L'infrastructure est décrite en Terraform ([deploy/terraform](../deploy/terraform)), l'application en
Kustomize ([deploy/k8s](../deploy/k8s)). Les deux sont validés à chaque commit par la CI ; rien n'est
créé automatiquement : un `terraform apply` engage des coûts et reste une décision humaine.

## Architecture

```mermaid
flowchart TB
  U[Voyageurs / exploitants] --> R53[Route 53] --> NLB[Load balancer]
  NLB --> ING[ingress-nginx + cert-manager<br/>TLS Let's Encrypt]
  subgraph EKS[EKS — sous-réseaux privés, nœuds Graviton]
    ING --> WEB[console · voyageur · back-office]
    ING --> API[API FastAPI<br/>HPA 2→8]
    ING --> AL[Alertes Node.js<br/>HPA 2→6]
    PROD[Producteur PRIM] --> MSK
    SINK[Consommateurs] --> TS
    FL[Flink<br/>opérateur Kubernetes] --> MSK
    CJ[CronJobs<br/>dbt 15 min · ML hebdo] --> TS
    MON[Prometheus · Grafana<br/>kube-prometheus-stack]
  end
  MSK[(Amazon MSK<br/>Kafka TLS)]
  TS[(Timescale Cloud<br/>PostgreSQL + TimescaleDB)]
  RED[(ElastiCache Redis<br/>TLS)]
  DOC[(DocumentDB / Atlas<br/>perturbations, alertes)]
  S3[(S3 — lac Parquet,<br/>artefacts MLflow)]
  SM[Secrets Manager] -.->|External Secrets| EKS
  API --> RED
  API --> TS
  AL --> DOC
  SINK --> MSK
```

## Choix et raisons

| Besoin | Choix | Pourquoi |
|---|---|---|
| Orchestration | **EKS** | Les manifestes Kustomize s'appliquent tels quels ; HPA, PDB, NetworkPolicies. |
| Kafka | **MSK** (3 brokers, TLS) | Plus de broker à opérer ; chiffrement client ↔ broker (constat 7 de l'audit). |
| Séries temporelles | **Timescale Cloud** (sur AWS) | RDS ne propose pas l'extension TimescaleDB (hypertables, agrégats continus). |
| Cache / pub-sub | **ElastiCache Redis** (2 nœuds, bascule auto, TLS) | Le relais temps réel API → alertes ne doit pas tomber avec un nœud. |
| Documents | **DocumentDB** ou MongoDB Atlas | Compatibilité API MongoDB, sauvegardes gérées. |
| Lac de données | **S3** chiffré, accès public bloqué, passage en Glacier IR à 90 jours | Archives Parquet peu relues : stockage froid. |
| Secrets | **Secrets Manager** + External Secrets Operator | Aucun secret dans le dépôt ni dans les manifestes. |
| Images | **GHCR** (workflow `release.yml` sur tag) + analyse Trivy | Gratuit pour un dépôt public, lié aux versions git. |

## Procédure

```bash
# 1. Infrastructure (une fois, puis à chaque évolution)
cd deploy/terraform
terraform init && terraform plan -out plan.tfplan     # relire le plan !
terraform apply plan.tfplan
aws eks update-kubeconfig --name $(terraform output -raw cluster_name) --region eu-west-3

# 2. Briques de cluster (une fois)
helm install ingress-nginx ingress-nginx/ingress-nginx -n ingress-nginx --create-namespace
helm install cert-manager jetstack/cert-manager -n cert-manager --create-namespace --set crds.enabled=true
helm install monitoring prometheus-community/kube-prometheus-stack -n monitoring --create-namespace

# 3. Version applicative
git tag v1.0.0 && git push --tags                      # la CI publie les images sur GHCR
cp deploy/k8s/overlays/prod/secret.env.example deploy/k8s/overlays/prod/secret.env   # remplir, jamais versionné
kubectl apply -k deploy/k8s/overlays/prod
kubectl -n idf-transit rollout status deploy/api
```

Retour arrière : `kubectl -n idf-transit rollout undo deploy/api`, ou réappliquer l'overlay avec le tag précédent.

## Ordre de grandeur des coûts

Estimation indicative (tarifs publics à revérifier, hors taxes, sans engagement de réservation) :
le poste principal est le plan de contrôle EKS et les nœuds, puis MSK. Pour un projet de
démonstration, un cluster local (`overlays/dev` sur kind ou Docker Desktop) ou un seul nœud
avec `components/data-in-cluster` suffit et ne coûte rien.

## Ce qui reste à industrialiser

- Flink sur EKS via le **Flink Kubernetes Operator** (FlinkDeployment + checkpoints sur S3) à la place
  du superviseur utilisé en local.
- Dagster et Airflow : Helm charts officiels, ou remplacement par les CronJobs déjà fournis.
- mTLS entre services (Linkerd), SASL/SCRAM sur MSK, rotation automatique des secrets.
- Sauvegardes : snapshots Timescale + réplication S3 inter-régions pour le lac.
