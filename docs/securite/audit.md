# Audit de sécurité — IDF Transit Platform

Audit réalisé le 21/12/2026 sur la pile locale (Docker Compose), avec **Nmap** (exposition réseau, TLS)
et une **capture réseau tcpdump** (lecture façon Wireshark). Périmètre : la machine de développement
uniquement. Chaque constat est suivi de sa correction et de la preuve qu'elle fonctionne.

## Synthèse

| # | Constat | Gravité | État |
|---|---|---|---|
| 1 | 15 ports publiés sur toutes les interfaces, dont PostgreSQL, MongoDB, Redis et Kafka avec des identifiants de développement | **Critique** | Corrigé |
| 2 | Pas de chiffrement : jetons JWT et mots de passe en clair sur le réseau | **Haute** | Corrigé (Nginx TLS) |
| 3 | Aucune limitation de débit sur les connexions (force brute possible) | Haute | Corrigé |
| 4 | CORS ouvert à toutes les origines (`*`) sur l'API | Moyenne | Corrigé (liste explicite derrière Nginx) |
| 5 | Métriques internes (`/metrics`) accessibles publiquement | Moyenne | Corrigé (bloquées par Nginx) |
| 6 | Version du serveur annoncée, en-têtes de sécurité absents | Faible | Corrigé |
| 7 | Trafic interne Nginx → services en clair | Faible (réseau privé) | Accepté en local, mTLS recommandé en production |
| 8 | Secrets de développement par défaut (`transit`, `admin`, `dev-secret-change-me`) | Haute en production | Secrets Kubernetes / AWS (voir déploiement) |

## 1. Exposition réseau

**Avant** : le `docker-compose.yml` publiait 15 ports sous la forme `"5434:5432"`, c'est-à-dire sur
**toutes les interfaces** de la machine. Sur un réseau Wi-Fi partagé (école, café), n'importe quel
appareil pouvait se connecter à PostgreSQL (`transit/transit`), MongoDB, Redis (sans mot de passe) ou
Kafka (sans authentification).

**Correction** : tous les ports sont publiés sur `127.0.0.1` uniquement ; seul Nginx (9080, 9443) est
exposé en mode « production locale ».

**Preuve** (Nmap depuis un conteneur, vers l'IP de la machine sur le réseau local, 18 ports testés —
[nmap-apres.txt](nmap-apres.txt)) :

```
9080/tcp open  glrpc            ← Nginx (redirige vers HTTPS)
9443/tcp open  tungsten-https   ← Nginx (TLS)
```

Les 16 autres ports (base, MongoDB, Redis, Kafka, API, Flink, MLflow, Airflow, Metabase…) ne
répondent plus depuis le réseau.

## 2. Chiffrement (TLS)

Nginx termine le TLS (TLS 1.2 et 1.3 uniquement). Audit `ssl-enum-ciphers` ([nmap-tls.txt](nmap-tls.txt)) :
**note A** pour les deux versions du protocole.

**Preuve par capture réseau** : une connexion (`POST /auth/token`) avec le mot de passe de test
`MotDePasseDeTest-42`, capturée simultanément de deux côtés :

| Point de capture | Lignes capturées | Mot de passe visible |
|---|---|---|
| Côté public, port 443 (navigateur → Nginx) | 73 | **non** (flux chiffré) |
| Réseau Docker interne, port 8000 (Nginx → API) | 452 | **oui** : `username=lecteur&password=MotDePasseDeTest-42` |

D'où le constat n° 7 : le TLS s'arrête à Nginx. C'est la pratique courante sur un réseau privé
isolé, mais en production on chiffrera aussi le trafic interne (mTLS via un service mesh — Linkerd
ou Istio — sur Kubernetes).

## 3. Force brute

Zone `limit_req` de 5 requêtes/minute par IP sur `/auth/token` (API), `/auth/` (alertes) et la page de
connexion Django, avec une marge de 5. Sur 12 tentatives rapides :

```
401 401 401 401 401 401 429 429 429 429 429 429
```

Au-delà de la 6e tentative, Nginx répond **429 Too Many Requests** sans même solliciter l'API.
Metabase applique en plus son propre blocage après plusieurs échecs (constaté pendant les tests).

## 4 à 6. Durcissement HTTP

- CORS de l'API configurable (`CORS_ORIGINS`) : en mode Nginx, seules la console et l'application
  voyageur sont autorisées ; méthodes et en-têtes limités au nécessaire.
- `/metrics` → 403 depuis l'extérieur ; Prometheus lit les métriques par le réseau interne.
- `server_tokens off`, `Strict-Transport-Security`, `X-Content-Type-Options`, `X-Frame-Options: DENY`,
  `Referrer-Policy`, `Permissions-Policy`, et une `Content-Security-Policy` par interface.
- Un nom d'hôte inconnu reçoit une fermeture de connexion (code 444) au lieu d'une page.
- Django en mode sécurisé derrière Nginx (`DJANGO_SECURE=true`) : cookies `Secure`, HSTS, redirection HTTPS ;
  `manage.py check --deploy` sans erreur.

## 8. Secrets

Les mots de passe de développement restent dans `docker-compose.yml` par commodité locale. Pour la
production : Secrets Kubernetes générés hors dépôt (`deploy/k8s/overlays/prod`, `secretGenerator`
alimenté par un fichier non versionné) ou AWS Secrets Manager. Les mots de passe générés en local
(Metabase, Grafana) vivent dans `.env`, ignoré par git.

## Points restant à traiter avant une vraie mise en production

- Authentification Kafka (SASL/SCRAM) et TLS entre clients et brokers.
- Mot de passe Redis (`requirepass`) et utilisateur MongoDB dédié à chaque service.
- Rotation des secrets JWT ; durée de vie des jetons courte + jeton de rafraîchissement.
- Analyse des images (Trivy) dans la CI.
