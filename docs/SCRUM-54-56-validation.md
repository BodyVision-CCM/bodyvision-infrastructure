# Validation SCRUM-54 et SCRUM-56 — 27 décembre 2026

## Résultat et périmètre

Le routage public et la collecte Prometheus ont fonctionné sur **Utilisateurs**
dans une session GKE réelle du projet `bodyvision-509616`, région `europe-west9`.
Raphaël a ensuite contrôlé les métriques et le routage dans la console GCP.
Après un passage en revue pour cette preuve, les deux tickets sont revenus en
**Bloqué** à la demande de Raphaël : leur périmètre complet attend encore les
services Ingestion et Analytique. La PR livre la partie Utilisateurs validée ;
elle ne clôture ni SCRUM-54 ni SCRUM-56.

Les services Ingestion et Analytique restent dépendants de leurs livraisons
backend et de SCRUM-114/115 ; ils ne sont pas déclarés déployés ou collectés ici.
Le certificat utilisé était temporaire, pour `api.bodyvision.invalid`, avec
résolution locale du nom vers l'IP de preuve. Aucun domaine ou DNS n'a été acheté.
SCRUM-55 conserve la gestion durable et automatique des certificats.

## Ce que fait SCRUM-54 et pourquoi

La Gateway est la porte d'entrée publique de l'application. Elle envoie les
requêtes autorisées au Service Kubernetes `users`, puis à son Pod. Elle utilise
la Gateway API gérée par GKE et non un contrôleur Nginx ajouté au cluster.

- HTTPS sur 443 ; HTTP sur 80 redirigé vers HTTPS.
- Hôte explicitement configuré et routes publiques `/v1/auth` et `/v1/users`.
- Préfixes de segments : `/v1/users-admin` ne devient pas une route Utilisateurs.
- Absence de route publique vers métriques, API interne, sondes et documentation.
- HealthCheckPolicy sur `/readyz`, port conteneur 8000, pour intégrer la santé SQL.
- Cloud Armor attaché au backend : limites par IP source et refus par défaut.

Cette séparation protège notamment `/metrics` et `/v1/internal`, qui utilisent
le même port applicatif que l'API publique. La limite auth réduit les requêtes
acceptées à la bordure, avant le traitement applicatif ; les clients partageant
une IP publique partagent le quota. Elle ne remplace pas l'authentification JWT.

Les valeurs prévues sont 30 requêtes auth/min/IP et 300 users/min/IP. Elles sont
paramétrables. La politique payante est activée explicitement dans le plan de
session ; la CI ne crée aucun load balancer automatiquement.

## Ce que fait SCRUM-56 et pourquoi

Terraform active explicitement Managed Service for Prometheus sur dev. Un
`PodMonitoring` sélectionne les Pods Utilisateurs, lit `/metrics` sur leur port
nommé `http` toutes les 60 secondes et envoie les séries vers Cloud Monitoring.

La collecte utilise le rôle d'écriture de métriques déjà attribué au compte des
nœuds. La NetworkPolicy exige le namespace `gmp-system` et le label Pod
`app.kubernetes.io/name=collector` sur le même pair. Elle filtre le port, pas le
chemin HTTP ; le choix de `/metrics` appartient au PodMonitoring.

Cela rend la disponibilité et les compteurs HTTP consultables par PromQL dans
GCP, et fournit les données pour les futures tâches Grafana, dashboards et
alertes. OpenTelemetry et les traces distribuées de SCRUM-60/62 restent séparés.

## Recette réelle

| Contrôle | Résultat observé |
| --- | --- |
| Plan persistent, après fin du démarrage SQL | Aucun changement ; aucun apply persistent |
| Plan dev initial | 24 créations, 0 modification, 0 suppression |
| Cluster / pool | GKE Standard régional, un nœud `e2-standard-2` en `europe-west9-a`, disque 50 Gio |
| Migrations et livraison Utilisateurs | Workflow réussi, Deployment 1/1, Pod 2/2, sans redémarrage au contrôle |
| Sondes internes | healthz, readyz/PostgreSQL et JWKS RS256 validés par le workflow |
| Gateway | Accepted=True, Programmed=True, backend HEALTHY sur 8000 |
| Cloud Armor | `bodyvision-dev-users-edge`, Attached=True et référence confirmée sur le backend GCP |
| `GET /v1/users/me` sans jeton | 401 applicatif : route publique atteinte, authentification exigée |
| `POST /v1/auth/login` avec `{}` | 422 applicatif : route atteinte, entrée invalide refusée |
| HTTP vers `/v1/users/me` | 301 vers HTTPS |
| `/metrics`, `/v1/internal/...`, probes, JWKS, docs, faux préfixes | 404 à la bordure |
| Traversées `..` et `%2e%2e` | 302 de normalisation, puis cible interne refusée en 404 |
| Limitation, seuil temporaire 3/min/IP | Sur une connexion HTTPS : 422, 422, 422, puis 429 |
| Restauration de la limite | Plan limité à une mise à jour Cloud Armor, retour à 30/min/IP |
| Prometheus | `up{namespace="bodyvision",job="users"}` = 1 |
| Métrique applicative | `http_requests_total` sur login : valeur 23 au relevé de preuve |
| Pod sans label autorisé | Accès `/metrics` bloqué par timeout réseau, Pod de preuve terminé avec succès |
| Validation opérateur | Contrôle des métriques et du routage effectué dans la console GCP |

La valeur du compteur est un relevé de session, pas une valeur à retrouver
exactement à chaque démonstration. La limite Cloud Armor est distribuée et
approximative ; la séquence observée ne garantit pas un refus exactement à la
quatrième requête dans toutes les conditions. La première séquence à connexions
distinctes n'a pas produit de 429 ; le test a ensuite utilisé une connexion
réutilisée, après propagation de la règle.

## Sources et traçabilité

Les contrôles locaux de livraison ont réussi : **44 tests Python**, **20 tests
Terraform simulés** (GKE 2, Cloud Armor 3, Cloud SQL 3, persistent 12), validation
des quatre racines Terraform, format et construction des six ensembles Kustomize.

- [Livraison Utilisateurs réussie](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/52113116646).
- [Build et scan ayant publié l'image](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/46948067260).
- [CI applicative du SHA exact](https://github.com/BodyVision-CCM/bodyvision-user-service/actions/runs/46748560177).
- Source applicative : `4fba34534e490f773a7f16e6525875ca3b9760bf`.
- Image : `europe-west9-docker.pkg.dev/bodyvision-509616/bodyvision-dev-docker/user-service@sha256:c989f6ff42816fefd0a0bdd41d6bb69025ca96cb466bdd85539733ffd7d2a871`.
- Base Infrastructure du workflow : `3d6839ab71d93d40a93f7a30bc171e46196354cc`.
- Le nouveau code Gateway/Prometheus a été appliqué par l'opérateur depuis le
  checkout de travail ; il n'est pas présenté comme déjà déployé par main.
- IP de preuve : `136.110.140.90`, temporaire. Utiliser l'IP retournée par la
  nouvelle Gateway pour une future présentation, jamais cette ancienne valeur.

Les extraits de preuves publiés ne contiennent ni valeurs de secrets, ni clé
TLS privée, ni kubeconfig, ni jeton d'accès. Les plans et fichiers de session
restent hors Git. Les références de build doivent être renouvelées si leurs
artefacts ont expiré avant une prochaine démonstration.

## Corrections issues de la session

1. L'API GKE refuse de mélanger `monitoring_config` et les anciens champs
   `logging_service` / `monitoring_service`. Dev utilise maintenant les deux
   blocs de configuration récents, avec maintien des logs système/applicatifs.
   Un test de régression couvre ce cas ; les appelants à variable `null`
   conservent le comportement antérieur.
2. Le CRD générique accepte un port explicite dans RequestRedirect, mais le
   contrôleur GKE le refuse. Le manifest omet désormais ce champ.
3. La fin de l'opération SQL, et pas seulement RUNNABLE/ALWAYS, doit précéder
   le plan persistent : une lecture trop précoce a signalé temporairement la
   base absente. La lecture après DONE a retrouvé `bodyvision` et un plan vide.
4. La propagation du frontend peut produire temporairement un échec TLS ou un
   502 ; les contrôles ne sont validés qu'après obtention des réponses attendues.
5. Attendre le nettoyage du load balancer **et du NEG du Service** avant de
   supprimer GKE évite des ressources orphelines.

## Fermeture

Le nettoyage a été suspendu à la demande de Raphaël pour sa vérification, puis
réautorisé. Le plan de destruction a été comparé au plan de création : exactement
les mêmes 24 adresses dev, avec 0 ajout et 0 modification. Terraform a terminé
avec **24 ressources détruites**.

| Contrôle final exécuté | Résultat |
| --- | --- |
| State Terraform dev | Vide |
| Clusters, VM et disques de nœuds de session | Aucun |
| Forwarding rules, backends, URL maps, proxies HTTP/HTTPS, health checks | Aucun |
| Certificats SSL, NEGs et politiques Cloud Armor de session | Aucun |
| Adresses externes | Aucune |
| NAT durable | Conservé, aucune IP NAT allouée |
| SQL | STOPPED / NEVER ; opération d'arrêt DONE |
| Plan persistent avant arrêt SQL | Aucun changement ; bases postgres et bodyvision présentes |
| Clé TLS de preuve et kubeconfig local | Retirés ; aucune clé ni aucun jeton dans Git |

La Gateway et ses routes ont été retirées d'abord ; le Service a ensuite été
supprimé, puis la disparition du NEG a été vérifiée avant destruction GKE.
Aucun apply/destroy persistent ou bootstrap n'a été exécuté. Le réseau, les
données SQL, le registre, les buckets et les secrets durables restent conservés.
Leur stockage et les autres postes durables peuvent continuer à être facturés.

Les [preuves synthétiques en JSON](evidence/SCRUM-54-56.json) sont un relevé de
la session, pas l'état courant d'un service allumé. Après cette fermeture, les
URLs de preuve ne répondent plus ; une nouvelle session est nécessaire pour
une démonstration en direct.

Procédure et commandes de reprise : [présentation](PRESENTATION-INFRA.md).
Configuration et retrait détaillés : [référence technique](SCRUM-54-56.md).
