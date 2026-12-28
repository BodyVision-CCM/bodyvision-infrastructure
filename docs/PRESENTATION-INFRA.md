# Présentation de l'infrastructure : Terraform puis console GCP

Le parcours principal est : **plan Terraform → création dev → démonstration
dans GCP → retrait de la Gateway → destruction dev → arrêt SQL**.
Les commandes de recette exhaustives sont dans l'[annexe technique](PRESENTATION-INFRA-DETAIL.md).
Le [bilan de validation](SCRUM-54-56-validation.md) conserve les preuves du
27 décembre 2026 ; la session de cette preuve a été fermée.

## Ce que Terraform pilote aujourd'hui

| Racine ou outil | Responsabilité |
| --- | --- |
| Terraform `bootstrap` | State distant et API du projet ; déjà préparés |
| Terraform `persistent` | Réseau, PostgreSQL, données, registre, buckets et identités durables |
| Terraform `dev` | GKE, node pool, droits de session, configuration Prometheus du cluster et politique Cloud Armor |
| Kubernetes / Kustomize | Namespace, RBAC, application, Gateway/HTTPRoute, certificats de preuve et PodMonitoring |
| GitHub Actions | Build/scans et livraison de l'image Utilisateurs par digest |
| `gcloud sql instances patch` | Démarrage/arrêt de l'instance SQL existante |

Terraform est le point d'entrée de la session d'infrastructure. Le load balancer
est ensuite créé par le contrôleur GKE à partir de la Gateway Kubernetes ; ses
ressources ne sont pas déclarées directement dans le state Terraform dev.
La configuration SQL ignore volontairement les changements de politique
d'activation, pour permettre son démarrage et son arrêt sans apply persistent.

Les manifests Kubernetes ne sont pas encore gérés par un provider Terraform.
Tout regrouper sous Terraform demanderait une étape Kubernetes après création de
GKE et une gestion explicite de l'ordre de destruction. Cette PR conserve le
fonctionnement testé et cette séparation de cycles de vie.

## 1. Préparer une seule fois les paramètres de présentation

Depuis un poste déjà authentifié, avec les backends Terraform initialisés :

```powershell
$projectId = 'bodyvision-509616'
$sessionFile = Join-Path $env:TEMP 'bodyvision-presentation.tfvars'
$createPlan = Join-Path $env:TEMP 'bodyvision-presentation.tfplan'
$destroyPlan = Join-Path $env:TEMP 'bodyvision-presentation-destroy.tfplan'
Copy-Item infra/terraform/environments/dev/session-presentation.tfvars.example $sessionFile
```

Le fichier regroupe les paramètres : une zone, un nœud, Prometheus actif,
Cloud Armor actif et limites 30/300. Les frais vont au compte de facturation
INSSET ; relire le plan et prévoir la fermeture. Installation, authentification
et initialisation d'un nouveau poste : [annexe, étapes 1 à 3](PRESENTATION-INFRA-DETAIL.md).

## 2. Démarrer l'instance SQL existante et appliquer dev

```powershell
# Attend la fin du démarrage de SQL.
gcloud sql instances patch bodyvision-dev-postgres --project=$projectId --activation-policy=ALWAYS --quiet

# Contrôle uniquement : le plan persistent doit être sans changement.
terraform -chdir=infra/terraform/environments/persistent plan '-var=project_id=bodyvision-509616'

terraform -chdir=infra/terraform/environments/dev plan "-var-file=$sessionFile" "-out=$createPlan"
# Lire le plan avant de poursuivre.
terraform -chdir=infra/terraform/environments/dev apply $createPlan
```

La preuve sur un dev vide a créé 24 ressources ; ne pas supposer que ce nombre
restera identique si le code évolue. Aucun apply/destroy persistent ou bootstrap
n'est nécessaire pour la présentation.

## 3. Préparer les workloads, puis présenter dans GCP

Il reste une étape Kubernetes après Terraform : se connecter au nouveau cluster,
appliquer le bootstrap, livrer Utilisateurs par le workflow main et installer le
certificat de test. Ces préparatifs sont décrits dans
l'[annexe, étapes 3 à 5](PRESENTATION-INFRA-DETAIL.md).

Une fois ces prérequis prêts, les deux configurations Kubernetes sont :

```powershell
kubectl apply -k infra/kubernetes/monitoring-dev
# Base de démonstration api.bodyvision.invalid, Secret bodyvision-api-tls déjà créé.
kubectl apply -k infra/kubernetes/gateway-dev
```

Pour un autre nom DNS ou une autre politique, utiliser le renderer de l'annexe.
Lancer ces commandes seules sans cluster, application et certificat prêts ne
constitue pas une démonstration complète.

Dans la console GCP, montrer :

1. **GKE** : cluster dev, un nœud et application Utilisateurs disponible.
2. **Load balancing** : frontend HTTPS 443, HTTP 80 redirigé vers HTTPS,
   backend sain, routes `/v1/auth` et `/v1/users`.
3. **Cloud Armor** : limites auth/users et refus par défaut ; `/metrics` et
   `/v1/internal` n'ont pas de route publique.
4. **Monitoring > Metrics Explorer > PromQL** : exécuter séparément
   `up{namespace="bodyvision",job="users"}` (attendu : 1) et
   `http_requests_total{namespace="bodyvision",job="users"}`.

Les requêtes curl, le test 429 et le Pod de test réseau sont des contrôles de
recette optionnels pour la présentation, conservés dans
l'[annexe, étapes 6 et 7](PRESENTATION-INFRA-DETAIL.md). Il n'est pas nécessaire de
les exécuter tous pour expliquer le fonctionnement dans la console.

## 4. Fermer proprement avec Terraform

**Avant de détruire GKE**, retirer Gateway/routes et le Service de session, puis
attendre le nettoyage du load balancer et du NEG par les contrôleurs Kubernetes.
La [séquence courte de retrait](PRESENTATION-INFRA-DETAIL.md#8-fermer-la-présentation)
reste nécessaire tant que ces objets sont hors du state Terraform. Détruire le
cluster en premier pourrait laisser des ressources de load balancing orphelines.

```powershell
terraform -chdir=infra/terraform/environments/dev plan -destroy "-var-file=$sessionFile" "-out=$destroyPlan"
# Vérifier : uniquement les ressources dev de la session.
terraform -chdir=infra/terraform/environments/dev apply $destroyPlan

gcloud sql instances patch bodyvision-dev-postgres --project=$projectId --activation-policy=NEVER --quiet
terraform -chdir=infra/terraform/environments/dev state list
gcloud sql instances describe bodyvision-dev-postgres --project=$projectId --format='yaml(state,settings.activationPolicy)'
```

Attendu : state dev vide et SQL STOPPED/NEVER. Le contrôle final des VM, IP et
ressources de load balancing est dans l'annexe. Les données et ressources
durables restent conservées ; leur stockage peut continuer à être facturé.
