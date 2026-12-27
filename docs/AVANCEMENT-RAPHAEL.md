# Avancement des tickets de Raphaël — 27 décembre 2026

## Lecture du bilan

Source : tickets SCRUM assignés au compte Raphaël dans Jira, lus pour cette
livraison, et preuves présentes dans le dépôt. Les statuts historiques Terminé
ne constituent pas un nouvel audit exhaustif de chaque ancienne livraison.
Après leur passage en revue, les deux tickets 54/56 ont été remis en Bloqué à
la demande de Raphaël : la partie Utilisateurs est validée, mais Ingestion et
Analytique restent à intégrer. La PR livre ce premier périmètre et ne clôture
pas ces tickets.
Les autres statuts ne sont pas modifiés par cette livraison.

**39 tâches/stories : 14 terminées, 0 en cours de revue, 18 bloquées et 7 à
faire.** Les 4 epics SCRUM-6, 7, 12 et 13 sont des regroupements, exclus du
comptage pour éviter un double compte. Leur statut À faire dans Jira ne reflète
pas à lui seul l'avancement des enfants. Ces nombres comptent des tickets de
tailles différentes ; ils ne sont pas un pourcentage d'effort ou de produit.

## Chemin réalisé et suite

```mermaid
flowchart LR
  A[GitHub, GCP et state distant] --> B[Réseau, IAM, GKE et registre]
  B --> C[PostgreSQL privé et données durables]
  B --> D[CI, Trivy, OIDC et images par digest]
  C --> E[Livraison Utilisateurs éprouvée]
  D --> E
  E --> F[Gateway et Prometheus validés sur Utilisateurs]
  F --> G[Grafana, dashboards et alerting à réaliser]
  H[Topologie et backend à livrer] --> I[RabbitMQ, autres images et déploiements]
  I --> J[Autoscaling, charge et Chaos à valider]
  G --> J
```

La progression concrète est donc : un socle reproductible, une livraison
Utilisateurs sécurisée et vérifiée, puis une entrée publique contrôlée et une
collecte de métriques. Les intégrations Ingestion/Analytique, l'observabilité
avancée et les validations de résilience restent à faire.

## Terminé — 14

| Ticket | Sujet | Livré ou prochaine étape |
| --- | --- | --- |
| [SCRUM-17](https://bodyvision.atlassian.net/browse/SCRUM-17) | Organisation GitHub BodyVision-CCM et conventions Git | Organisation des dépôts et conventions Git (statut Jira terminé). |
| [SCRUM-18](https://bodyvision.atlassian.net/browse/SCRUM-18) | Créer le projet GCP, crédits étudiants et alertes de facturation | Projet GCP et cadrage des crédits/alertes (statut Jira terminé). |
| [SCRUM-19](https://bodyvision.atlassian.net/browse/SCRUM-19) | Bootstrap Terraform (state distant, structure des modules) | Structure des modules et state distant ; racines bootstrap/persistent/dev. |
| [SCRUM-29](https://bodyvision.atlassian.net/browse/SCRUM-29) | Module Terraform réseau (VPC, sous-réseaux, Cloud NAT) | VPC, sous-réseaux et NAT ; réseau durable consommé par dev. |
| [SCRUM-33](https://bodyvision.atlassian.net/browse/SCRUM-33) | Module Terraform cluster GKE | GKE privé, Gateway API, Dataplane V2 et node pool ; réutilisé dans la preuve. |
| [SCRUM-34](https://bodyvision.atlassian.net/browse/SCRUM-34) | Module Terraform IAM et Workload Identity | Comptes et Workload Identity ; séparation des identités et permissions. |
| [SCRUM-39](https://bodyvision.atlassian.net/browse/SCRUM-39) | Provisionner Google Artifact Registry | Registre Docker durable ; les images survivent à la fermeture de dev. |
| [SCRUM-42](https://bodyvision.atlassian.net/browse/SCRUM-42) | Pipeline CI : lint et tests sur chaque Pull Request | Lint/tests et contrôles du SHA applicatif exact avant livraison. |
| [SCRUM-43](https://bodyvision.atlassian.net/browse/SCRUM-43) | Pipeline build et push de l’image Docker Utilisateurs | Build/scan/push Utilisateurs et artefact de livraison par digest. |
| [SCRUM-44](https://bodyvision.atlassian.net/browse/SCRUM-44) | Scan de vulnérabilités des images avec Trivy | Scans Trivy bloquants sur les vulnérabilités critiques. |
| [SCRUM-49](https://bodyvision.atlassian.net/browse/SCRUM-49) | Provisionner PostgreSQL sur GCP | PostgreSQL privé durable ; rôles, schémas et protocole de session documentés. |
| [SCRUM-100](https://bodyvision.atlassian.net/browse/SCRUM-100) | Bucket Cloud Storage de télémétrie brute et règle de rétention | Bucket brut et rétention ; intégration dans le parcours Ingestion encore à venir. |
| [SCRUM-103](https://bodyvision.atlassian.net/browse/SCRUM-103) | Arbitrer le dimensionnement et les coûts de l'infrastructure GCP | Dimensionnement, coûts et séparation des cycles de vie. |
| [SCRUM-108](https://bodyvision.atlassian.net/browse/SCRUM-108) | Accès de GitHub Actions à GCP : Workload Identity Federation et plan de contrôle GKE | OIDC GitHub/GCP et accès au control plane ; aucune clé GCP permanente de CI. |

## En cours de revue — 0

La PR du périmètre Utilisateurs peut être relue ; les tickets 54/56 restent
bloqués jusqu'à la disponibilité et à la validation des deux autres services.

## Bloqué — 18

| Ticket | Sujet | Livré ou prochaine étape |
| --- | --- | --- |
| [SCRUM-48](https://bodyvision.atlassian.net/browse/SCRUM-48) | Déploiement continu sur GKE | Utilisateurs livré et revalidé par le run 52113116646. Les quatre Deployments attendus ne sont pas tous disponibles : SCRUM-51/57/77, 114/115 et RabbitMQ. |
| [SCRUM-50](https://bodyvision.atlassian.net/browse/SCRUM-50) | Déployer RabbitMQ sur GKE | Topologie RabbitMQ de Brice à livrer dans SCRUM-45, puis déploiement du broker. |
| [SCRUM-54](https://bodyvision.atlassian.net/browse/SCRUM-54) | Configurer le routage Ingress / API Gateway sur GKE | Gateway, Cloud Armor et routage Utilisateurs validés. Attente des workloads/Services et chemins/ports Ingestion et Analytique ; compléter les routes et leur recette avant retour en revue. |
| [SCRUM-55](https://bodyvision.atlassian.net/browse/SCRUM-55) | Terminaison TLS et gestion des certificats | Choix DNS/certificat durable et renouvellement automatique. La preuve TLS temporaire de SCRUM-54 ne termine pas ce ticket. |
| [SCRUM-56](https://bodyvision.atlassian.net/browse/SCRUM-56) | Activer Managed Prometheus et le scraping des services | Collecte gérée et cible Utilisateurs validées. Attente des workloads et endpoints métriques Ingestion et Analytique ; ajouter les cibles et vérifier up=1 et les métriques de chaque service avant retour en revue. |
| [SCRUM-61](https://bodyvision.atlassian.net/browse/SCRUM-61) | Déployer Grafana avec Prometheus et Cloud Logging | Précondition Prometheus désormais prouvée sur Utilisateurs. Préparer Grafana après revue/intégration de SCRUM-56 ; statut bloqué conservé dans ce bilan. |
| [SCRUM-62](https://bodyvision.atlassian.net/browse/SCRUM-62) | Propager le contexte de trace à travers RabbitMQ | Instrumentation SCRUM-60, producteur/consumer SCRUM-51/57 et broker SCRUM-50. |
| [SCRUM-65](https://bodyvision.atlassian.net/browse/SCRUM-65) | Configurer l'autoscaling des pods (HPA sur les API, KEDA sur le worker) | KEDA SCRUM-102 et workloads à mettre à l'échelle ; HPA et ScaledObject à valider. |
| [SCRUM-69](https://bodyvision.atlassian.net/browse/SCRUM-69) | Dashboards Grafana techniques (RED / USE) | Grafana SCRUM-61 et métriques exploitables ; maquettes de panneaux préparables. |
| [SCRUM-76](https://bodyvision.atlassian.net/browse/SCRUM-76) | Alerting basé sur les symptômes | Chaîne de métriques/alerting opérationnelle et règles à éprouver. |
| [SCRUM-79](https://bodyvision.atlassian.net/browse/SCRUM-79) | Campagne de load testing et validation de l'autoscaling | Scénarios SCRUM-78, services du parcours déployés et autoscaling SCRUM-65. |
| [SCRUM-87](https://bodyvision.atlassian.net/browse/SCRUM-87) | Chaos : destruction de pods et auto-guérison | Plan SCRUM-83, workloads ciblés et observabilité permettant de mesurer la récupération. |
| [SCRUM-88](https://bodyvision.atlassian.net/browse/SCRUM-88) | Chaos : coupure de PostgreSQL / RabbitMQ et reprise | Broker, consumer/persistance et scénario de coupure/reprise prêts. |
| [SCRUM-94](https://bodyvision.atlassian.net/browse/SCRUM-94) | Gel des fonctionnalités et tag de release v1.0 | Périmètre final livré et validations terminées avant gel/tag v1.0. |
| [SCRUM-95](https://bodyvision.atlassian.net/browse/SCRUM-95) | Scénario de démo live : panne, détection, auto-guérison | Panne reproductible, détection et récupération démontrées (SCRUM-76/87/88). |
| [SCRUM-102](https://bodyvision.atlassian.net/browse/SCRUM-102) | Installer l'opérateur KEDA sur le cluster GKE | RabbitMQ SCRUM-50 disponible après SCRUM-45, puis opérateur KEDA. |
| [SCRUM-114](https://bodyvision.atlassian.net/browse/SCRUM-114) | Étendre le pipeline build/push Docker au service Ingestion | Sources/Dockerfile/point d'entrée Ingestion SCRUM-51 ; un squelette fonctionnel suffit pour démarrer. |
| [SCRUM-115](https://bodyvision.atlassian.net/browse/SCRUM-115) | Étendre le pipeline build/push à l’image commune Analytique API/worker | Sources et commandes API/worker Analytique SCRUM-57/77 ; squelettes exécutables suffisants. |

## À faire — 7

| Ticket | Sujet | Livré ou prochaine étape |
| --- | --- | --- |
| [SCRUM-60](https://bodyvision.atlassian.net/browse/SCRUM-60) | Instrumenter les microservices avec OpenTelemetry | Commencer par l'instrumentation du service Utilisateurs disponible, puis les autres services. |
| [SCRUM-66](https://bodyvision.atlassian.net/browse/SCRUM-66) | Network Policies Kubernetes | Socle NetworkPolicies déjà appliqué via SCRUM-48 et complété ici ; un refus de scrape a été éprouvé. La matrice complète de flux reste à valider. |
| [SCRUM-72](https://bodyvision.atlassian.net/browse/SCRUM-72) | Définir les SLI/SLO et l'error budget | Définir les indicateurs, objectifs et budget d'erreur ; s'appuyer sur les métriques maintenant disponibles. |
| [SCRUM-78](https://bodyvision.atlassian.net/browse/SCRUM-78) | Écrire les scénarios de tests de charge | Écrire les scénarios depuis les contrats ; la campagne réelle reste SCRUM-79. |
| [SCRUM-83](https://bodyvision.atlassian.net/browse/SCRUM-83) | Plan d'expériences Chaos Engineering | Écrire hypothèses, périmètre et critères d'arrêt avant les expériences. |
| [SCRUM-92](https://bodyvision.atlassian.net/browse/SCRUM-92) | Runbooks d'incidents et template de postmortem | Formaliser les procédures et le postmortem à partir des composants effectivement livrés. |
| [SCRUM-99](https://bodyvision.atlassian.net/browse/SCRUM-99) | Plan d'extinction de l'infra GCP après la soutenance | Le protocole de fermeture des sessions est éprouvé ; le plan d'extinction finale, données et ressources durables incluses, reste un travail distinct. |

## Prochaines décisions utiles

1. Relire la PR du périmètre Utilisateurs et ses preuves ; sa fusion éventuelle
   après CI et validation ne clôture pas SCRUM-54/56, qui restent bloqués.
2. Reconsidérer les blocages de SCRUM-55/61 après revue : les prérequis
   Gateway/Prometheus sur Utilisateurs sont maintenant disponibles, mais le
   certificat durable/DNS et Grafana ne sont pas livrés par cette PR.
3. Avancer sur SCRUM-60/66 et les travaux de préparation SLO, charge, Chaos,
   runbooks ; ne pas assimiler leurs bases déjà présentes à leur recette complète.
4. Reprendre SCRUM-50/114/115 dès disponibilité des livrables de Brice, puis
   compléter les quatre Deployments de SCRUM-48 et les routes/cibles manquantes
   de SCRUM-54/56 ; refaire leur recette avant retour en revue.
5. Enchaîner HPA/KEDA, dashboards/alertes, campagnes de charge et Chaos ; enfin
   stabilisation, release et soutenance.

[Bilan 54/56](SCRUM-54-56-validation.md) · [Commandes de présentation](PRESENTATION-INFRA.md)
