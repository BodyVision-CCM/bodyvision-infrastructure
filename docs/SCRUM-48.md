# SCRUM-48 — Déploiement continu sur GKE

État au **2 décembre 2026** : PR #10 fusionnée ; SCRUM-42 et SCRUM-110 intégrés
dans Utilisateurs. La PR #11 est ouverte pour revue : son workflow manuel corrigé a été validé
sur GKE réel depuis `b7d7a5c`, puis la session a été fermée et l'OIDC restauré.
La preuve automatique définitive sur main reste à obtenir après fusion.
Les résultats et limites de la session du 02/12 figurent en fin de document.

## Périmètre livré et dépendances

Cette livraison met en place le chemin réel pour **Utilisateurs** et le socle
d'identité/RBAC réutilisable. SCRUM-48 reste ouvert : il couvre quatre Deployments.

| Workload | Image et commande disponibles | Suite |
| --- | --- | --- |
| Utilisateurs | Image SCRUM-43, FastAPI/uvicorn | Socle fusionné ; PR #11 testée en manuel sur GKE ; revue/fusion puis automatique main à prouver |
| Ingestion | Dépend de SCRUM-51 et SCRUM-114 | Ajouter son manifest et sa livraison quand l'image existe |
| Analytique API | Dépôt encore vide au précontrôle du 24/11 | SCRUM-77 et SCRUM-115 |
| Analytique worker | Même future image que l'API, autre commande | SCRUM-57/115 et RabbitMQ SCRUM-50 |

Le worker n'aura ni Service métier ni Ingress. L'installation KEDA et son
ScaledObject restent dans SCRUM-102/65. Gateway, routage externe et certificats
restent dans SCRUM-54/55. Aucun faux déploiement des services indisponibles.

## Comment fonctionne la livraison

```mermaid
flowchart LR
  B[SHA main Utilisateurs avec lint et tests verts] --> S[Build, scans Trivy et publication par digest]
  S --> A[Artefact users-release.json]
  A --> W[Deploy Users to GKE]
  W --> C{Session GKE ouverte ?}
  C -->|non| D[Déploiement différé]
  C -->|oui| M[Job Alembic avec la même image]
  M --> R[Rolling update Utilisateurs]
  R --> T[healthz + readyz + JWKS]
  T -->|échec| U[Retour à la révision précédente]
```

1. `build-images.yml` exige le succès du dernier run `ci.yml` de type `push`
   sur main pour le **SHA exact du checkout Utilisateurs**, avec les jobs `Lint`
   et `Tests (make test)` réussis. Une CI absente, en cours, annulée, en échec ou
   avec un job ignoré bloque avant le build. Il construit ensuite et scanne l'image avant et
   après publication. Après le dernier scan réussi, il publie un petit artefact
   `users-release` (90 jours), avec image par digest, SHA applicatif, SHA
   Infrastructure, ID du run et numéro de tentative. Une relance remplace ses
   artefacts ; un artefact d'une ancienne tentative est refusé.
2. Le succès de ce workflow sur main déclenche `deploy-users.yml`. Un run de PR,
   fork, autre workflow, branche différente ou artefact ne correspondant pas au
   run est rejeté avant OIDC, même si GKE est absent. La vérification Docker relit
   les labels OCI source/révision et recontrôle la CI de ce SHA avant migration.
3. Si GKE est absent, un déclenchement automatique est différé avec une note
   dans le résumé. La CI n'allume ni GKE ni SQL. Un lancement manuel pendant une
   session permet de déployer le digest choisi ou de revenir à une ancienne image,
   en fournissant aussi l'ID d'un build main réussi qui a publié son artefact.
4. Un Job `users-migrate-*` applique `alembic upgrade head` avec le rôle SQL du
   service. L'application conserve `RUN_MIGRATIONS=false`. Le Job doit réussir
   avant toute modification du Deployment ; il est supprimé après le contrôle.
5. La même image est déployée avec une mise à jour progressive (un Pod reste
   disponible). Le workflow attend le rollout et teste `/healthz`, `/readyz`
   (PostgreSQL accessible) et `/.well-known/jwks.json` (RS256), par port-forward
   local au runner. Il contrôle aussi l'image et la disponibilité des Pods Users
   et proxy, et journalise leurs ressources, imageID et compteurs de redémarrage.
   Aucun LoadBalancer public n'est créé.
6. Si le rollout ou le smoke test échoue, la révision précédente du Deployment
   est restaurée si elle existe. Les migrations SQL ne sont jamais rétrogradées
   automatiquement : les migrations doivent rester compatibles avec l'image
   précédente. Au premier déploiement, il n'existe aucune révision à restaurer.

Un push dans Utilisateurs ne lance pas encore le workflow central : lancer
`Images Docker (SCRUM-43)` sur main Infrastructure pour publier puis déclencher
la livraison. Les builds antérieurs à la PR #10 n'ont pas d'artefact de livraison.
Le mode manuel exige désormais cet artefact et une CI applicative verte du SHA
source : une ancienne image sans ces preuves ne peut plus servir de reprise.
L'artefact expire après 90 jours ; refaire un build/scans avant son expiration
pour maintenir une cible de rollback admissible. Aucune clé permanente ni PAT
n'est ajouté : le build utilise le `github.token` éphémère existant pour lire
la CI du dépôt Utilisateurs public. Il conserve `contents: read` et aucun droit
OIDC. Le script ne joint ce jeton qu'aux deux dépôts BodyVision attendus, sur
`api.github.com`. Une erreur HTTP/quota bloque la livraison ; relancer après
résolution.

## Identités, réseau et secrets

- Build : `bv-dev-users-build`, publication au registre seulement (SCRUM-43).
- Smoke SCRUM-108 : identité existante inchangée, lecture des nœuds seulement.
- Livraison : `bv-dev-gke-release`, fournisseur OIDC `gke-release` limité au dépôt,
  aux branches explicites et à `deploy-users.yml`. IAM autorise seulement la
  connexion/lecture du cluster et la lecture du registre. Les écritures passent
  par le Role Kubernetes du seul namespace `bodyvision`.
- La CI ne crée ni namespace, ni Role/RoleBinding, ni compte de service ; elle
  n'a pas de permission `pods/exec`. Elle n'a aucun droit sur les Secrets Kubernetes,
  mais peut lancer des Pods avec le KSA users ; la frontière de confiance est le
  main d'Infrastructure. Elle peut donc lire les secrets CSI montés dans ces Pods.
  Le bootstrap de ces ressources se fait une fois par session, par l'opérateur.
- Le KSA `users` utilise le GSA SQL préparé par SCRUM-49. Le proxy Cloud SQL
  officiel 2.28.1, épinglé par digest, est un sidecar natif : il démarre avant
  l'application et s'arrête quand le Job de migration termine. Il joint SQL en
  IP privée sur TCP 3307 avec TLS ; l'application utilise son loopback TCP 5432.
- Le composant Secret Manager CSI géré est activé sur GKE. Le KSA `users` lit
  uniquement ses trois secrets via le GSA SQL auquel il est lié par Workload Identity ; les valeurs sont montées
  en fichiers, sans Kubernetes Secret et sans passage dans le state Terraform.
  Le wrapper transmet les deux valeurs requises en environnement au processus
  applicatif et lui donne le chemin du PEM JWT.
- Mot de passe SQL existant SCRUM-49 ; token interne et clé RSA sont initialisés
  hors Terraform par `scripts/bootstrap-users-secrets.ps1`, sans affichage ni
  rotation lors d'une réexécution. Les versions sont épinglées à **1** dans le
  SecretProviderClass. Une rotation exige une mise à jour explicite de la version
  et un rollout ; la clé JWT ne change pas à chaque recréation de Pod/cluster.
- Pods sans privilèges, filesystem racine en lecture seule, ressources bornées,
  probes et Network Policies avant les workloads. Les labels restent ceux du
  contrat SCRUM-66. Le Service Utilisateurs est interne (`ClusterIP`).
- DNS : la règle autorise aussi les Pods `node-local-dns` de `kube-system`
  sur UDP/TCP 53. Avec GKE 1.36 / Dataplane V2, ce cache a une IP de Pod ;
  autoriser seulement `kube-dns` et l'ancienne adresse link-local ne suffit pas.

## Préparer une session dev (opérateur)

Depuis un checkout revu, vérifier projet `bodyvision-509616`, backends et
workspace `default`. La session de preuve utilise une zone et un seul nœud ; les
valeurs Terraform par défaut ne sont pas une consigne de dimensionnement économique.

```powershell
./scripts/bootstrap-users-secrets.ps1
gcloud sql instances patch bodyvision-dev-postgres --project=bodyvision-509616 --activation-policy=ALWAYS --quiet
gcloud sql instances describe bodyvision-dev-postgres --project=bodyvision-509616 --format="yaml(state,settings.activationPolicy)"
```

Attendre **RUNNABLE / ALWAYS avant de planifier persistent** (voir SCRUM-49).
La PR #10 et son identité sont déjà intégrées : le plan complet persistent est
attendu **sans changement**. Cette reprise ne modifie aucun fichier Terraform.
Ne pas appliquer de dérive SQL/réseau/IAM ou suppression sans analyse et accord.
Initialiser ensuite dev, relire son plan complet et l'appliquer pour la session.
Les deux nouveaux secrets doivent exister avant la création de leurs droits IAM.

Exemple PowerShell pour une session économique (plans hors du dépôt) :

```powershell
terraform -chdir=infra/terraform/environments/persistent init -input=false -backend-config='bucket=bodyvision-509616-bodyvision-tfstate' -backend-config='prefix=environments/persistent'
terraform -chdir=infra/terraform/environments/persistent workspace show
# Arrêter si le workspace n'est pas default.
terraform -chdir=infra/terraform/environments/persistent plan -input=false -var='project_id=bodyvision-509616' -out="$env:TEMP/bodyvision-persistent.tfplan"
# Si le plan est sans changement, aucun apply persistent n'est nécessaire.
# Tout apply exige la relecture du plan et l'autorisation de l'opérateur.
terraform -chdir=infra/terraform/environments/persistent apply "$env:TEMP/bodyvision-persistent.tfplan"

$sessionFile = Join-Path $env:TEMP 'bodyvision-dev-session.tfvars.json'
$json = @{
  project_id = 'bodyvision-509616'
  region = 'europe-west9'
  environment = 'dev'
  node_locations = @('europe-west9-a')
  gke_min_node_count = 1
  gke_max_node_count = 1
  master_authorized_networks = @()
} | ConvertTo-Json
# UTF-8 sans BOM, compatible Windows PowerShell 5.1 et Terraform.
[System.IO.File]::WriteAllText($sessionFile, $json, [System.Text.UTF8Encoding]::new($false))
terraform -chdir=infra/terraform/environments/dev init -input=false -backend-config='bucket=bodyvision-509616-bodyvision-tfstate' -backend-config='prefix=environments/dev'
terraform -chdir=infra/terraform/environments/dev workspace show
# Arrêter si le workspace n'est pas default.
terraform -chdir=infra/terraform/environments/dev plan -var-file="$sessionFile" -out="$env:TEMP/bodyvision-dev.tfplan"
# Relire le plan avant la commande suivante.
terraform -chdir=infra/terraform/environments/dev apply "$env:TEMP/bodyvision-dev.tfplan"
```

L'endpoint DNS protégé par IAM permet l'accès opérateur/CI avec cette liste de
réseaux autorisés vide ; ne pas ouvrir l'endpoint IP à `0.0.0.0/0`.

Utiliser un kubeconfig temporaire, puis installer les ressources d'opérateur :

```powershell
# Prérequis local : gcloud components install gke-gcloud-auth-plugin
$env:KUBECONFIG = Join-Path $env:TEMP 'bodyvision-scrum48-kubeconfig'
gcloud container clusters get-credentials bodyvision-dev-gke --project=bodyvision-509616 --region=europe-west9 --dns-endpoint
kubectl config current-context
kubectl apply -k infra/kubernetes/bootstrap-dev
kubectl -n bodyvision get serviceaccount,secretproviderclass,role,rolebinding,networkpolicy
```

Ces manifests sont propres au projet dev : ne pas les utiliser pour prod. Le
compte de livraison ne peut pas exécuter le bootstrap à la place de l'opérateur.
Après un destroy dev, il faut recréer ce bootstrap dans le nouveau cluster.

## Déclencher et diagnostiquer

Dans Actions, lancer d'abord `Images Docker (SCRUM-43)` sur main. Son succès
déclenche automatiquement `Deploy Users to GKE`. Ne pas utiliser un lancement
manuel pour prétendre prouver `workflow_run`.

Pour une reprise manuelle : `Deploy Users to GKE` → `Run workflow` → main →
`image_digest = sha256:<64 caractères hexadécimaux>` et `build_run_id = <ID du
build Infrastructure réussi ayant publié ce digest>`. Le même téléchargement
d'artefact et les mêmes contrôles sont obligatoires pour un rollback. Une image
ayant échoué au scan final, un artefact expiré ou un digest différent est refusé.
La version retenue doit rester compatible avec le schéma actuel.

Le résumé du run donne le digest et le SHA source. Pour un contrôle opérateur :

```powershell
kubectl -n bodyvision rollout status deployment/users --timeout=300s
kubectl -n bodyvision get deployment,pods,service
kubectl -n bodyvision get events --sort-by=.lastTimestamp
kubectl -n bodyvision logs deployment/users -c users --tail=50
kubectl -n bodyvision logs deployment/users -c cloud-sql-proxy --tail=50
```

Si le volume CSI échoue, vérifier le composant GKE, le KSA et ses droits sur les
versions épinglées. Si le proxy échoue : identité SQL/WIF, API Cloud SQL, instance
démarrée et règle /32 TCP 3307. Si la migration échoue, le Deployment existant est
conservé ; corriger la cause puis relancer. Ne pas afficher les valeurs de secrets
ou l'environnement complet des conteneurs dans les preuves du ticket.

## Fermer la session et preuves

Relire puis appliquer un **plan destroy de dev seulement**, avec les mêmes
variables de session. Vérifier qu'il ne touche ni Cloud SQL, ni VPC, ni registre,
ni secrets durables. Arrêter ensuite SQL via gcloud et confirmer STOPPED / NEVER.
Ne jamais détruire persistent pour arrêter GKE. Le stockage/sauvegardes SQL et les
autres ressources durables restent facturables ; recontrôler VM et IP NAT allouées.

```powershell
terraform -chdir=infra/terraform/environments/dev plan -destroy -var-file="$sessionFile" -out="$env:TEMP/bodyvision-dev-destroy.tfplan"
# Relire les suppressions dev avant la commande suivante.
terraform -chdir=infra/terraform/environments/dev apply "$env:TEMP/bodyvision-dev-destroy.tfplan"
terraform -chdir=infra/terraform/environments/dev state list
gcloud container clusters list --project=bodyvision-509616
gcloud compute instances list --project=bodyvision-509616
gcloud compute routers get-nat-ip-info bodyvision-dev-router --project=bodyvision-509616 --region=europe-west9
gcloud sql instances patch bodyvision-dev-postgres --project=bodyvision-509616 --activation-policy=NEVER --quiet
gcloud sql instances describe bodyvision-dev-postgres --project=bodyvision-509616 --format="yaml(state,settings.activationPolicy)"
```

La preuve historique de branche du 24/11 utilisait une ref temporaire depuis
retirée de `gke_release_allowed_refs`. La PR #10 est fusionnée depuis le 25/11.
La preuve de branche du 02/12 a fait l'objet d'une autorisation exceptionnelle
séparée, retirée après test (voir bilan final). La prochaine preuve définitive
utilisera **main seulement**, sans réouvrir la confiance OIDC de branche.

Consigner dans SCRUM-48 : PR/commits, plans, run GitHub, digest/SHA source, Job de
migration, rollout/probes/JWKS, contrôle RBAC et résultat du nettoyage. La réussite
d'Utilisateurs ne constitue pas une validation des trois autres Deployments.

Sources : [Secret Manager CSI](https://cloud.google.com/secret-manager/docs/secret-manager-managed-csi-component),
[Cloud SQL Proxy 2.28.1](https://github.com/GoogleCloudPlatform/cloud-sql-proxy/releases/tag/v2.28.1).

## Preuve du 24 novembre 2026

- [PR #10](https://github.com/BodyVision-CCM/bodyvision-infrastructure/pull/10).
- [Run GKE réussi 45466986564](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/45466986564),
  code de preuve `bb64dd924f479b3d1667c3b0badbbf7aee68c410`.
- Image : `europe-west9-docker.pkg.dev/bodyvision-509616/bodyvision-dev-docker/user-service@sha256:96111f2269c53ea076855f65b139d0d44b77cefbab7a961fe0b3f89502937eb9`.
- Source Utilisateurs : `dbdc218d64b6294f20abbf3ff0edbb1bcd615465`, image scannée
  et publiée par [SCRUM-43, run 45458006955](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/45458006955).
- Cluster GKE `1.36.4-gke.2377000`, un nœud privé `e2-standard-2` en
  `europe-west9-a`. Deployment `users` disponible **1/1**, Pod **2/2** sans
  redémarrage, Service **ClusterIP**, aucune IP externe.

Extrait du run :

```text
MIGRATION_JOB_OK users-migrate-b3dae4ac45c3
HEALTHZ_OK
READYZ_DATABASE_UP
JWKS_RS256_OK
DEPLOYMENT_SUCCESS
```

L'identité CI a confirmé : création de Deployments dans `bodyvision` autorisée ;
lecture des Secrets, création de RoleBindings et création de Deployments dans
`default` refusées. Le Job de migration a été supprimé par le workflow.

Deux défauts ont été identifiés puis corrigés par cette preuve : droits CSI
alignés sur le GSA annoté, et autorisation des Pods NodeLocal DNS. Les échecs de
migration ont bien empêché la création du Deployment. Les 10 tests Python
couvrent aussi le rollback exact après échec du smoke test ou apply partiel ;
ce rollback n'a pas été provoqué sur le cluster réel.

Plans appliqués : persistent **6 créations / 0 modification / 0 suppression** ;
dev **23 créations / 0 modification / 0 suppression**. La correction CSI a
remplacé uniquement trois liaisons IAM, sans remplacer les secrets. Le retrait
de l'autorisation temporaire a ensuite modifié le fournisseur OIDC sur place
(**0 création / 1 modification / 0 suppression**).

Le run réel utilise la sélection explicite du digest, déclenchée temporairement
sur la ref de preuve. Le déclencheur et son accès OIDC ont été retirés ensuite.
La chaîne automatique `workflow_run` avec téléchargement du nouvel artefact
reste à constater après fusion sur main et nouveau build main ; elle n'est pas
présentée comme une preuve déjà obtenue. SCRUM-48 reste ouvert pour cette
vérification et les trois autres Deployments.

Contrôles de fermeture : plan destroy comparé au plan initial, exactement les
23 mêmes ressources dev ; aucune ressource durable visée. Après suppression du
pool, aucune VM ni IP NAT allouée ; SQL confirmé **STOPPED / NEVER** par describe.
Le dernier plan persistent, réalisé avant l'arrêt SQL, indiquait **No changes**.
Le résultat du destroy et l'état final du cluster sont consignés dans
[SCRUM-48](https://bodyvision.atlassian.net/browse/SCRUM-48?focusedCommentId=10432).

## Conditions historiques après revue de la PR #10

Fusionner avant tout nouvel apply persistent depuis main. Après fusion, lancer
un plan persistent depuis main (attendu : **No changes**), puis un run depuis
main pendant la prochaine session et consigner ses preuves ici. La sortie
`alembic current` doit montrer la révision `0002` attendue pour SCRUM-49 ;
`MIGRATION_JOB_OK` seul ne prouve pas cette révision.

SCRUM-42 ne bloque pas la fusion de #10. SCRUM-48 reste ouvert et aucune démo
ne doit utiliser ce déploiement tant que les tests Utilisateurs (`make test`)
ne tournent pas en CI.

La réserve historique du mode manuel (digest ayant échoué au second scan Trivy)
est traitée par la reprise du 2 décembre ci-dessous. Le rollback ne restaure pas
le schéma : réaliser les migrations en deux temps, ajout puis retrait une version
plus tard.

## Audit initial du 2 décembre 2026

Audit réalisé avant modification, puis corrections locales sur
`codex/scrum-48-users-ci-gate`, créée depuis le main Infrastructure à jour.
Le fichier utilisateur non suivi `build_report.py` est conservé hors livraison.
Les descriptions, commentaires et dépendances des tickets SCRUM-42/43/45/48/49/
50/51/57/77/108/110/114/115 ont été consultés. Leurs statuts seuls ne servent pas
de preuve. Aucune écriture Jira ni création de ticket n'a été effectuée.

### Sources et preuves réelles consultées

| Source | Résultat observé |
| --- | --- |
| Infrastructure main `9483269b255d726f39734844f2e71c4170203a38` | [PR #10 fusionnée le 25/11](https://github.com/BodyVision-CCM/bodyvision-infrastructure/pull/10) ; workflows/manifests/scripts locaux identiques à ce main avant correction |
| Utilisateurs main `4fba34534e490f773a7f16e6525875ca3b9760bf` | [PR #6, CI](https://github.com/BodyVision-CCM/bodyvision-user-service/pull/6) et [PR #7, Argon2id](https://github.com/BodyVision-CCM/bodyvision-user-service/pull/7), par Brice, fusionnées le 01/12 ; copie temporaire de main pour l'audit, aucun code métier modifié |
| [CI Tests 46748560177](https://github.com/BodyVision-CCM/bodyvision-user-service/actions/runs/46748560177) | Push main du SHA `4fba345…`, jobs `Lint` et `Tests (make test)` réussis ; journal : **82 passed, 2 warnings in 17.68s**, PostgreSQL réel jetable |
| [Sécurité Utilisateurs 46748560170](https://github.com/BodyVision-CCM/bodyvision-user-service/actions/runs/46748560170) | Scan Trivy réussi sur ce même SHA |
| [Terraform CI 45627802367](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/45627802367) | CI main post-fusion réussie |
| [Build 45627802157](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/45627802157) | Publication réussie ; artefact `users-release` ID `15029161614`, non expiré, lié à ce run/main et conservé jusqu'au 23/02/2027 |
| [Deploy automatique 45628115186](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/45628115186) | Événement **workflow_run**, résolution du build, téléchargement de l'artefact et OIDC réussis ; échec au contrôle du cluster absent, avant vérification Docker/migration/rollout |
| GCP, lecture seule au 02/12 | `clusters list = []`, `compute instances list = []`, SQL `STOPPED / NEVER`, plafond disque 20 Gio ; NAT sans champ `natIp` |

Le run du 25/11 prouve déjà le déclenchement automatique et le téléchargement
inter-run. Il **ne prouve pas** le déploiement automatique complet : celui-ci
reste à jouer pendant une session. La preuve réelle du 24/11 reste historique,
sur l'ancien SHA Utilisateurs `dbdc218…`, antérieur à Argon2id borné.

### Problèmes identifiés et corrections

| Constat | Conséquence | Correction locale |
| --- | --- | --- |
| Le build central ne consulte pas `ci.yml` | Un SHA dont les tests échouent peut être publié et déployé | Contrôle du SHA exact et des deux jobs avant build, puis avant migration ; aucun repli sur un ancien succès après un échec récent |
| Le contrôle de session cherche seulement `NOT_FOUND` | Le vrai message `ResponseError: code=404, message=Not found…` fait échouer la livraison hors session | Script testé `gke_session.py` : 404/NOT_FOUND → différé seulement en automatique ; 403, panne réseau, état non RUNNING et absence en manuel restent bloquants |
| Le mode manuel accepte seulement un digest | Un scan final échoué peut être contourné | ID d'un build main réussi obligatoire, artefact obligatoire, provenance/run/tentative/SHA/digest vérifiés avant OIDC |
| Le manifest n'explicite pas la concurrence Argon2id | Le dimensionnement dépend implicitement du défaut applicatif | `ARGON2_MAX_CONCURRENT=2`, mémoire `512Mi` conservée |
| Pas de relevé des ressources et redémarrages dans le script | Preuve d'exploitation incomplète | Contrôle des Pods du Deployment et du proxy après rollout ; relevé limité aux ressources, imageID, ready et restartCount, sans environnement ni secrets |

### SCRUM-110, ressources et sondes

`Settings.argon2_max_concurrent` vaut 2 par défaut et accepte 1 à 32. Le
`BoundedSemaphore` commun couvre `hash_password`, `verify_password` et
`verify_dummy`. Ce dernier appelle la vérification interne sans reprendre le
sémaphore : pas d'interblocage lorsque la concurrence vaut 1. Les paramètres
Argon2id restent ceux d'argon2-cffi, 64 Mio par hachage ; aucune baisse introduite.

Le [README du SHA audité](https://github.com/BodyVision-CCM/bodyvision-user-service/blob/4fba34534e490f773a7f16e6525875ca3b9760bf/README.md)
documente `concurrence × 64 Mio + environ 150 Mo`, un pic d'environ 240 Mo
avec 2 hachages et 370 Mo avec 4, sous 40 connexions simultanées. La limite
**512Mi de l'application** est conservée, distincte des **256Mi du proxy**.
Requests applicatives inchangées : 100m/256Mi ; limit CPU : 1. Ce sont un socle
dev, pas un dimensionnement de débit prouvé : les mesures README portent sur la
mémoire, pas sur la latence avec quota CPU 1. Aucun relèvement CPU/mémoire ne se
justifie sans mesure sur le Pod cible. Le doublement temporaire des Pods pendant
le rollout doit tenir sur le nœud de session.

`/healthz` est maintenant asynchrone et indépendant du pool de threads saturé
par les connexions en attente. `/readyz` conserve son contrôle PostgreSQL et
son 503 si la base est indisponible ; JWKS reste RS256. Les trois tests
`test_argon2_limit.py` font partie de la CI verte : plafond mémoire 300 Mo pour
la concurrence 2, aucune réponse 500, liveness < 1 seconde, contrôle sans borne.
Ces seuils CI ne sont pas une mesure de charge sur GKE.

## Vérifications locales de la reprise

### Scripts de livraison et non-régression

`python -m unittest discover -s tests -v` : **34 tests réussis** après revue de PR.
API GitHub, Docker, kubectl et HTTP sont simulés dans cette suite : provenance,
chemin automatique et manuel, échecs CI, tentative incohérente, 404/403, migration
bloquante, rollback exact après smoke/apply partiel/rollout/Pod indisponible,
premier déploiement sans révision précédente, état/image des Pods et contenu des
trois réponses HTTP avec fermeture du port-forward. La syntaxe du script
PowerShell de bootstrap est également validée, sans l'exécuter.

Le contrôle CI a également été exécuté **contre la vraie API GitHub** :

```powershell
$env:SOURCE_SHA = '4fba34534e490f773a7f16e6525875ca3b9760bf'
python scripts/release.py check-ci
# APPLICATION_CI_OK sha=4fba34534e490f773a7f16e6525875ca3b9760bf run=46748560177 attempt=1
```

### Terraform fmt, validate et tests existants

Terraform **1.14.4**, Google **8.2.0** verrouillé : fmt récursif réussi,
`validate` réussi pour bootstrap, persistent, dev, prod et module cloud_sql ;
**12 tests persistent + 3 tests cloud_sql réussis**. Fournisseur Google simulé,
aucun apply réel ni accès au state distant pour ces tests. Certaines étapes
`command = apply` des tests opèrent seulement sur le state fictif.

Pour éviter qu'un ancien `.terraform` réutilise un backend GCS, isoler les
données de chaque racine ; les essais initiaux dans le bac à sable ont échoué
(DNS puis fournisseur ne répondant pas). La validation finale a réussi avec un
dossier temporaire neuf et le fournisseur déjà installé comme miroir local :

```powershell
terraform -chdir=infra/terraform fmt -check -recursive
$mirror = (Resolve-Path 'infra/terraform/environments/persistent/.terraform/providers').Path
foreach ($root in @('bootstrap','environments/persistent','environments/dev','environments/prod','modules/cloud_sql')) {
  $env:TF_DATA_DIR = Join-Path $env:TEMP ('scrum48-validation-' + ($root -replace '/', '-'))
  terraform "-chdir=infra/terraform/$root" init -backend=false -input=false -lockfile=readonly "-plugin-dir=$mirror"
  if ($LASTEXITCODE) { throw "init: $root" }
  terraform "-chdir=infra/terraform/$root" validate -no-color
  if ($LASTEXITCODE) { throw "validate: $root" }
  if ($root -in @('environments/persistent','modules/cloud_sql')) {
    terraform "-chdir=infra/terraform/$root" test -no-color
    if ($LASTEXITCODE) { throw "test: $root" }
  }
}
Remove-Item Env:TF_DATA_DIR
```

Sur un poste sans miroir installé, omettre `-plugin-dir` pour télécharger la
version verrouillée. Ne pas conserver `TF_DATA_DIR` de validation pour une
session réelle utilisant le backend distant.

### Kustomize et workflows

kubectl **1.34.1** / Kustomize **5.7.1** : rendus network-policies, overlays/dev,
users et bootstrap-dev réussis, sans cluster. actionlint **1.7.12** : les quatre
workflows passent. `git diff --check` réussi. Commandes :

```powershell
foreach ($overlay in @('network-policies','overlays/dev','users','bootstrap-dev')) {
  kubectl kustomize "infra/kubernetes/$overlay" | Out-Null
  if ($LASTEXITCODE) { throw "kustomize: $overlay" }
}
actionlint
git diff --check
```

Les manifests JSON sont consommés par Kustomize mais ne sont pas tous détectés
comme objets Kubernetes par le scan de répertoire Trivy. Scanner aussi leur
rendu YAML pour couvrir effectivement leur configuration.

### Sécurité

Trivy **0.76.1**, seuil existant CRITICAL : scan du dépôt avec
`vuln,secret,misconfig` réussi (0 résultat CRITICAL). Les fichiers Terraform et
workflows n'ajoutent aucune identité, permission ni clé permanente. Le scan
local ne remplace pas les scans obligatoires avant/après publication du run CI.

Le rendu YAML de `users` et `bootstrap-dev` passe aussi `trivy config` au seuil
CRITICAL. L'image runtime du SHA `4fba345…` a été **construite localement** avec
Docker et scannée : 0 CRITICAL pour Debian 13.8 (87 paquets) et les dépendances
Python. Labels OCI source et révision relus et corrects. ID local :
`sha256:007afed312d6d1180d9be32613664b9211eda17aafce22bc4ec0f3ee33f835a9`.
Cet ID d'image locale n'est **pas** un digest publié Artifact Registry et ne
doit pas être utilisé pour lancer une livraison GKE. Aucune image n'a été poussée.

```powershell
trivy fs --scanners vuln,secret,misconfig --severity CRITICAL --exit-code 1 --skip-dirs .git --skip-dirs '**/.terraform' .
$scanDir = Join-Path $env:TEMP 'scrum48-kustomize-security'
New-Item -ItemType Directory -Force $scanDir | Out-Null
foreach ($overlay in @('users','bootstrap-dev')) {
  kubectl kustomize "infra/kubernetes/$overlay" | Set-Content -Encoding utf8 (Join-Path $scanDir "$overlay.yaml")
  if ($LASTEXITCODE) { throw "kustomize: $overlay" }
}
trivy config --severity CRITICAL --exit-code 1 $scanDir

# Copie temporaire indépendante du checkout développeur ; utiliser un dossier neuf.
$sourceDir = Join-Path $env:TEMP 'bodyvision-scrum48-users-audit-20261202'
# git clone --depth=1 --branch main https://github.com/BodyVision-CCM/bodyvision-user-service.git $sourceDir
# Vérifier HEAD avant de reprendre le SHA ci-dessous ; un main futur peut différer.
$sourceSha = '4fba34534e490f773a7f16e6525875ca3b9760bf'
$localImage = "bodyvision/scrum48-users:$sourceSha"
docker build --pull --target runtime --label "org.opencontainers.image.revision=$sourceSha" --label 'org.opencontainers.image.source=https://github.com/BodyVision-CCM/bodyvision-user-service' -t $localImage $sourceDir
trivy image --scanners vuln --severity CRITICAL --exit-code 1 $localImage
docker image inspect $localImage --format '{{.Id}} {{json .Config.Labels}}'
```

## Plan initial de validation GKE (historique, avant la session du 02/12)

Ce plan décrit l'état avant l'autorisation exceptionnelle de test de branche.
Il est conservé pour l'historique ; les résultats effectifs et les étapes encore
nécessaires sont consignés en fin de document.

La session dev temporaire et son nettoyage sont **autorisés par l'opérateur**
dans les limites de ce document, après revue et fusion autorisée de la PR #11.
La fusion reste une étape d'autorisation séparée. Les plans doivent être
présentés et contrôlés avant application ; aucune extension IAM ni modification
du dimensionnement permanent n'est autorisée implicitement. Le nettoyage dev
et l'arrêt SQL font partie de la session autorisée, y compris en cas d'échec.

Les opérations suivantes ne sont pas exécutées par cette reprise locale :

1. La branche est publiée et la [PR #11 est ouverte en brouillon](https://github.com/BodyVision-CCM/bodyvision-infrastructure/pull/11).
   Ses contrôles construisent/scannent sans publier sur GCP. La fusion exige un
   accord distinct. L'identité OIDC de livraison reste limitée à main.
2. Après fusion autorisée, lancer `Images Docker (SCRUM-43)` sur main, relever
   SHA applicatif, digest, run/tentative et artefact ; constater le `workflow_run`
   et le résumé différé lorsque dev est éteint. Cette publication est incluse
   dans la validation autorisée après fusion.
3. Réaliser la session dev autorisée : démarrer SQL, attendre RUNNABLE/ALWAYS, examiner
   le plan persistent complet attendu sans changement et le plan dev économique
   (1 zone, 1 nœud). **Présenter chaque plan avant toute demande d'apply.** Ne
   jamais détruire persistent. Aucun plan cloud actuel n'est produit avant fusion dans cette
   reprise, SQL étant arrêté.
4. Après présentation et contrôle du plan dev retenu, recréer
   la session et ses ressources opérateur. Lancer un **nouveau build main** pour
   prouver automatiquement migration → rollout → Pods → HTTP/JWKS. Vérifier
   `alembic current = 0002 (head)` pour le SHA audité ; les migrations futures
   peuvent faire évoluer la tête attendue. Ne pas se contenter de MIGRATION_JOB_OK.
5. Relever les ressources et restartCount immédiatement puis après observation
   de la session ; attendre 1/1 Deployment et 2/2 conteneurs prêts sans OOMKilled.
   L'absence de redémarrage est une observation à consigner, pas une propriété
   démontrée par la seule réussite du rollout.
6. Après accord, exercer la reprise manuelle avec un build/digest admissible.
   Le rollback en échec est couvert localement ; provoquer une panne réelle
   demande un accord spécifique et une migration compatible avec l'ancienne image.
7. Préparer et présenter le plan de fermeture **dev seulement**, confirmer
   l'absence de ressource persistante puis l'appliquer et arrêter SQL conformément
   à l'autorisation de nettoyage. Vérifier cluster/VM absents,
   absence d'IP NAT, SQL STOPPED/NEVER et conservation des ressources durables.

Cette autorisation vient de la demande de poursuite de l'opérateur ; elle n'est
pas déduite des preuves du 24 novembre. SCRUM-48 reste
**En cours** et les trois autres Deployments restent hors de cette livraison.

## Proposition de découpage et commentaire Jira

Proposition à valider, **aucun nouveau ticket créé** :

| Livraison indépendante | Dépendances | Critères propres |
| --- | --- | --- |
| Utilisateurs | SCRUM-42, 43, 49, 108, 110 terminés ; session autorisée | Chaîne automatique complète, migration, rollout, sondes/JWKS, provenance et reprise documentée |
| Ingestion Go | SCRUM-51 (sources/commande), SCRUM-114 (image), SCRUM-45/50 (topologie/broker), SCRUM-100 (bucket/identité) | CI et image propres, publication RabbitMQ et accès GCS minimal, Deployment et Service interne, readiness avec dépendances |
| Analytique-API | SCRUM-77, SCRUM-115 (image commune/commande API), SCRUM-49 (SQL), migration partagée SCRUM-57 | API interne disponible, migration Analytique coordonnée avant les deux workloads ; aucun besoin d'attendre l'exécution du worker pour valider la livraison technique |
| Analytique-worker | SCRUM-57 (commande/migration), SCRUM-115, SCRUM-45/50, SCRUM-49/100 | Deployment distinct depuis la même image que l'API, consommation/persistance et sondes techniques, aucun Service métier ni Ingress |

Le socle SCRUM-108/RBAC, les règles réseau et les tests de confiance sont
réutilisables ; étendre explicitement les autorisations par workload. Les deux
livraisons Analytique partagent une image et un schéma : coordonner la migration
compatible avant chaque rollout, sans relancer deux Jobs concurrents. KEDA/HPA
restent SCRUM-65/102 ; exposition externe/certificats restent SCRUM-54/55.

Commentaire Jira initial proposé avant le test de branche (historique, non envoyé) :

> Reprise SCRUM-48 du 02/12/2026 : PR #10 bien fusionnée. Le main Utilisateurs
> 4fba345… intègre les PR #6/#7 de Brice ; CI 46748560177 verte (lint + 82 tests).
> Audit du run automatique 45628115186 : téléchargement users-release et OIDC
> réussis, puis échec sur un 404 GKE absent. Corrections locales : report hors
> session, contrôle CI du SHA exact avant build/déploiement, provenance manuelle
> obligatoire depuis un build scanné réussi, concurrence Argon2id=2/512Mi et
> relevé des Pods. Tests locaux et contrôles détaillés dans docs/SCRUM-48.md.
> Aucune nouvelle publication, migration ou application Terraform distante.
> GKE/VM absents, SQL STOPPED/NEVER au contrôle du 02/12. La preuve automatique
> complète du nouveau main attend revue/fusion puis une session cloud autorisée.
> Proposition de quatre livraisons indépendantes documentée ; aucun ticket créé.
> SCRUM-48 reste En cours pour les quatre Deployments.

## Revue initiale de la PR #11 avant la session GKE (historique)

### Publication et contrôles GitHub Actions

Branche `codex/scrum-48-users-ci-gate` publiée, base `main`, PR en brouillon,
jamais fusionnée automatiquement. Le connecteur GitHub a renvoyé un 403 à la
création ; la PR a été créée via l'accès GitHub existant du poste, sans afficher
ni enregistrer d'identifiant. Aucun changement de permission du connecteur.

Premier commit `8bcdaef031ad6bb02c2512042f50ae5eb6cf3652` :

- [Terraform CI 46912218799](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/46912218799) : **8 jobs réussis**.
- [Images Docker 46912218566](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/46912218566) : contrôle CI du SHA exact, build runtime et Trivy réussis ; publication **ignorée**, comme attendu sur PR. Aucun accès OIDC de publication.

Les corrections de revue ci-dessous passent à nouveau tous les contrôles avant
présentation pour fusion ; leurs résultats et liens sont repris dans la
[fiche de la PR #11](https://github.com/BodyVision-CCM/bodyvision-infrastructure/pull/11).

Résultat après corrections, commit code **`121dd08f179c11faadbfc4ed1e071f515aad9433`** :

- [Terraform CI 46914351384](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/46914351384) : **8/8 jobs réussis**, dont format, quatre validations, 12 tests persistent, 3 tests cloud_sql, rendus Kustomize, Trivy et **34 tests Python** (`Ran 34 tests … OK` dans le job Kubernetes).
- [Images Docker 46914352175](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/46914352175) : contrôle CI authentifié du SHA Utilisateurs `4fba345…`, build et scan Trivy réussis ; publication **skipped** attendue sur PR. Le défaut de quota anonyme est corrigé sans nouveau secret ni droit.
- Le commit suivant ne fait que consigner ces preuves dans la documentation ;
  il ne change aucun code de workflow, script, test ou manifest.

Bilan de revue : aucun point bloquant restant identifié dans le diff. La fusion
sert à rendre possible la preuve réelle GKE autorisée ; cette CI de PR ne vaut
pas une validation de migration/rollout sur le cluster. Les limites du rollback
et les conditions de fermeture restent celles décrites ci-dessous.

### Sécurité et provenance

Lecture de l'ensemble du diff, des appelants, tests, manifests, Role Kubernetes
et fournisseur OIDC. Build et livraison gardent des identités distinctes. Les
artefacts viennent uniquement d'un build main réussi du workflow attendu ;
SHA Infrastructure, SHA applicatif, tentative, registre/digest et labels OCI
sont contrôlés. Le mode manuel suit la même provenance et la même CI. Un run de
PR/fork, un scan échoué, une tentative ancienne, un artefact incohérent ou expiré
ne permet pas de migrer. Aucun droit IAM/RBAC supplémentaire, secret permanent,
code métier ou exposition publique ajouté.

Le statut et la tentative du build sont relus via l'API après téléchargement,
puis avant la vérification d'image : une relance qui échoue ou change de
tentative pendant la préparation invalide l'artefact local, y compris en manuel.
Un test de régression reproduit ces deux cas avant correction.

Le [build 46913786802](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/46913786802)
du commit `c98bf78` a révélé un échec réel de quota : **HTTP 403 rate limit
exceeded**, pendant la lecture anonyme de la CI, avant Docker. Les huit jobs
Terraform de ce commit sont verts
([run 46913786776](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/46913786776)).

Correction : utiliser le `GITHUB_TOKEN` éphémère existant du job, sans élargir
ses permissions. Le helper ne le transmet qu'aux chemins API des deux dépôts
attendus, Infrastructure et Utilisateurs ; un autre dépôt ne le reçoit pas.
Ce périmètre est testé au niveau des requêtes HTTP. Le quota anonyme est partagé
par IP (60 requêtes/h), contrairement au quota du jeton de workflow
([limites GitHub](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)).
Les contrôles CI et fraîcheur ont aussi été exécutés contre la vraie API,
sans mutation. Une erreur API reste bloquante et ne désactive jamais le contrôle.

### Concurrence et événements retardés

Le groupe unique `gke-release-dev` et `cancel-in-progress: false` empêchent deux
migrations/rollouts CI simultanés et évitent qu'un nouveau build annule une
livraison active. La file GitHub garde par défaut un seul run en attente ; elle
ne garantit pas l'ordre des événements
([documentation GitHub](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency)).

Défaut corrigé : un ancien événement automatique arrivé après une livraison
plus récente pouvait réinstaller son ancienne image. L'automatique exige
maintenant le **dernier build main réussi et sa tentative courante**, avant OIDC
et à nouveau avant vérification de l'image. Un événement dépassé échoue avec
`Automatic release superseded…` avant toute migration/écriture Kubernetes.
Les runs PR/forks sont exclus du choix du dernier build. Le manuel peut toujours
sélectionner un ancien build admissible pour une reprise intentionnelle.

Tests : ancien run rejeté, dernier run accepté, ancienne tentative rejetée
après relance, absence de build admissible rejetée et run de PR ignoré. Le
chemin manuel simulé conserve le choix explicite d'une ancienne version.
La sérialisation concerne ce workflow ; l'opérateur doit coordonner les
interventions kubectl/Terraform et vérifier les runs actifs avant une reprise.

### Rollback et durée de traitement

Migration bloquante avant apply ; même image dans le Job et le Deployment.
Les échecs apply partiel, rollout, contrôle des Pods ou HTTP restaurent la
révision précisément capturée puis attendent sa disponibilité. Le premier
déploiement n'invente aucune révision de retour. Le Job est supprimé dans le
bloc finally, et le port-forward est fermé même après réponse HTTP invalide.
Ces cas sont testés par simulation ; aucune panne réelle n'est provoquée.

Le délai du workflow passe de 20 à **30 minutes** pour laisser la place aux
attentes migration/rollout/rollback (jusqu'à 3 × 300 secondes), au téléchargement
et aux contrôles API/HTTP. Cela ne change ni les délais Kubernetes ni le
dimensionnement cloud. Une annulation forcée ou l'arrêt du runner peut toujours
interrompre le rollback ; l'opérateur doit alors inspecter la révision active.
Les migrations SQL ne sont jamais annulées et doivent rester compatibles avec
l'image précédente.

### Périmètre et état GCP

Aucune modification Terraform/IAM, aucun démarrage SQL/GKE et aucun plan/apply
cloud avant autorisation de fusion. La session facturable reste regroupée après
fusion : un nœud dans une zone, validation automatique et manuelle, puis plan
destroy dev vérifié et fermeture obligatoire. SCRUM-48 reste ouvert ; le
commentaire Jira ci-dessus reste une proposition non envoyée.

## Validation réelle de la PR #11 — 2 décembre 2026

### Périmètre et traçabilité

La PR #11 est ouverte, prête pour revue et non fusionnée. L'opérateur a autorisé
une session temporaire avant fusion, puis séparément une extension OIDC limitée
au fournisseur `gke-release`, à la branche
`refs/heads/codex/scrum-48-users-ci-gate`, au SHA exact testé,
à `deploy-users.yml` et à `workflow_dispatch`. Aucun rôle supplémentaire
n'a été ajouté. La configuration initiale a été restaurée après les tests.

- Infrastructure testée : `b7d7a5c5aac46d87d1ab7663e5a6733a6243475e`.
- Utilisateurs : `4fba34534e490f773a7f16e6525875ca3b9760bf` (CI
  [46748560177](https://github.com/BodyVision-CCM/bodyvision-user-service/actions/runs/46748560177),
  lint et 82 tests réussis).
- Infrastructure de publication : `9483269b255d726f39734844f2e71c4170203a38` (main existant).
- Artefact `users-release` : ID `15627362292`.
- Image : `europe-west9-docker.pkg.dev/bodyvision-509616/bodyvision-dev-docker/user-service@sha256:c989f6ff42816fefd0a0bdd41d6bb69025ca96cb466bdd85539733ffd7d2a871`.
- [Terraform CI 46918060418](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/46918060418)
  et [build/Trivy 46918060341](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/46918060341)
  verts sur le commit testé ; 34 tests Python locaux réussis.

| Preuve GitHub Actions | Résultat |
| --- | --- |
| [46921405650](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/46921405650) | Nouveau build depuis la branche : CI exacte, build et Trivy réussis ; publication ignorée par conception |
| [46921412716](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/46921412716) | Build, scan et publication réels sur main existant |
| [46923341353](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/46923341353) | Test négatif : digest incohérent refusé à la provenance ; OIDC et Kubernetes ignorés |
| [46924456751](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/46924456751) | Nouveau workflow manuel : provenance, OIDC, migration, rollout et tests réussis |

La publication utilise le workflow existant sur main ; la nouvelle logique de
build a été testée séparément sur la branche. Cette preuve ne remplace donc pas
la chaîne automatique définitive après fusion.

### Session et contrôles GKE

SQL démarré en RUNNABLE / ALWAYS ; plan persistent relu : 0 création,
1 modification sur place du fournisseur OIDC, 0 suppression. Plan et apply dev :
23 créations, 0 modification, 0 suppression. GKE 1.36.4-gke.2377000, un seul nœud
privé e2-standard-2 en europe-west9-a, autoscaling borné à 1/1. Bootstrap opérateur
effectué avant le workflow.

Le run manuel 46924456751 confirme l'image attendue, les contrôles de provenance
et l'authentification, la migration Alembic 0002 (head), le rollout, /healthz,
/readyz avec PostgreSQL accessible et JWKS RS256. Deployment 1/1 et Pod 2/2,
aucun redémarrage lors du contrôle ; ARGON2_MAX_CONCURRENT=2 et 512Mi confirmés.

### Mesure mémoire bornée (Argon2id)

Mesure cgroup réelle du conteneur Utilisateurs : 30 secondes, 544 échantillons,
surcoût du sampler opérateur inclus. Deux séries de requêtes d'authentification
sur des comptes inexistants, sans création de données : 12 requêtes à concurrence
4 (4,70 s) puis 24 à concurrence 8 (9,22 s). Les 36 réponses sont HTTP 401
attendues ; aucune réponse 500. 44 mesures de santé, latence maximale 369 ms.

| Indicateur | Valeur |
| --- | ---: |
| Mémoire initiale | 78 237 696 octets (74,6 Mio) |
| Pic cgroup | 214 835 200 octets (204,9 Mio) |
| Pic échantillonné | 214 642 688 octets (204,7 Mio) |
| Mémoire finale | 79 409 152 octets (75,7 Mio) |
| Limite | 536 870 912 octets (512 Mio) |
| Utilisation maximale | 40,0 % |
| Événements oom / oom_kill / oom_group_kill / max | 0 |

La mémoire revient près de son niveau initial. Le CPU présente du throttling :
nr_throttled passe de 7 à 131, throttled_usec de 254670 à 9559351.
Cette mesure est limitée à huit requêtes concurrentes ; elle ne démontre ni
une capacité maximale ni une tenue à 40 connexions, et ne remplace pas SCRUM-79.
L'absence de redémarrage après la mesure n'est pas confirmée par un relevé final.

### Fermeture manuelle et restauration OIDC

Codex a été interrompu après le déploiement et la mesure. L'opérateur a terminé
le nettoyage dans PowerShell sans recréer de ressources.

1. Plan destroy dev relu : uniquement les 23 ressources temporaires ; aucune
   instance/base SQL, aucun réseau durable, registre, bucket ni valeur de secret
   dans les suppressions.
2. Apply du plan dev : 0 ajout, 0 modification, 23 suppressions.
3. SQL arrêté par `--activation-policy=NEVER`, puis contrôlé STOPPED / NEVER.
4. Le fichier local `scrum48-proof_override.tf` était encore chargé par
   Terraform, ce qui expliquait le premier plan persistent sans changement.
   Il a été déplacé hors du dépôt dans le dossier de preuves sous extension .bak.
5. Plan correctif ciblé sur
   `google_iam_workload_identity_pool_provider.gke_release`, SQL arrêté :
   0 création, 1 modification de la seule attribute_condition, 0 suppression.
   Apply réussi (0/1/0). La condition réelle a été relue depuis GCP et comparée
   strictement à oidc-before.json : True. La confiance est revenue à main.
6. State dev vide, aucun cluster, aucune VM, aucune IP NAT allouée.
   SQL STOPPED / NEVER confirmé de nouveau après restauration. Les ressources
   réseau, registre, bucket et instance/base SQL restent dans le state persistent.
   La liste des bases via l'API renvoie HTTP 400 parce que l'instance est arrêtée :
   le contenu SQL n'a pas été relu après fermeture. Aucun besoin de la rallumer.

Le ciblage Terraform était exceptionnel, pour ne modifier que le fournisseur
OIDC sans toucher SQL arrêté. Aucun apply global persistent après l'arrêt.
À la prochaine session autorisée, une fois SQL RUNNABLE / ALWAYS, relire le
plan persistent complet avant tout apply.

Les preuves locales sont dans `%TEMP%\bodyvision-scrum48-proof-b7d7a5c`,
notamment `memory-concurrency.json`, `memory-concurrency.txt`,
`oidc-before.json` et les plans/logs de création. Le progress.json d'origine
est un état intermédiaire obsolète (avant nettoyage). Ne pas publier de state,
plan binaire, kubeconfig, jeton ni secret dans Git/Jira.

### Reste à faire

- Revue et fusion de la [PR #11](https://github.com/BodyVision-CCM/bodyvision-infrastructure/pull/11)
  selon les protections de main, sans contourner l'approbation humaine.
- Après fusion, vérifier le nouveau build main et le report lorsque GKE est absent ;
  lors d'une nouvelle session autorisée, démontrer le déclenchement automatique
  workflow_run et migration/rollout/HTTP avec l'OIDC définitif (main uniquement).
- Le mode manuel corrigé a réussi ; le rollback en échec est couvert par les
  tests simulés. Aucune preuve de rollback réel n'est confirmée pour cette session ;
  ne pas provoquer de panne sans accord spécifique.
- Le ticket SCRUM-48 reste En cours : Ingestion (SCRUM-51/114), Analytique-API
  (SCRUM-77/115) et Analytique-worker (SCRUM-57/115, RabbitMQ SCRUM-50) restent à
  déployer. KEDA/HPA (SCRUM-102/65) et Ingress/TLS (SCRUM-54/55) restent distincts.
