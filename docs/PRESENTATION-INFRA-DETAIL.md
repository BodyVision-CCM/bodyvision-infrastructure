# Annexe technique — toutes les commandes de recette et de reprise

Le [guide principal de présentation](PRESENTATION-INFRA.md) suit le parcours
court centré sur Terraform et la console GCP. Cette annexe sert à préparer la
session, diagnostiquer et reproduire les contrôles détaillés ; elle n'est pas
une liste de commandes à dérouler intégralement devant le jury.

## Ce que la présentation démontre

Le socle Terraform, les accès GitHub/GCP sans clé permanente, la livraison
Utilisateurs, sa base privée, le routage HTTPS protégé et les métriques
Prometheus. RabbitMQ, Ingestion, Analytique, Grafana, HPA/KEDA et Chaos ne sont
pas présentés comme opérationnels dans cette démonstration.

Pour une démonstration sans frais de calcul, montrer d'abord les tests locaux,
les fichiers et les [preuves de session](SCRUM-54-56-validation.md). Les vues
Cloud Monitoring peuvent conserver l'historique après extinction ; choisir la
fenêtre du 27 décembre 2026 pour les preuves historiques, et la fenêtre courante
seulement pendant une nouvelle session. Un ancien `up=1` n'est pas une preuve
qu'un cluster éteint fonctionne encore.

Toutes les commandes ci-dessous partent de la racine du dépôt, sur la branche
de la PR relue ou sur main après sa fusion. Terraform 1.14.4, Python, kubectl,
gcloud et son plugin GKE sont nécessaires. OpenSSL est utilisé pour le certificat
de preuve. Les commandes de création et d'arrêt sont des opérations distinctes
à exécuter dans une session autorisée, avec plans relus.

## 1. Vérifications locales

```powershell
python -m unittest discover -s tests -v
terraform -chdir=infra/terraform fmt -check -recursive

# Sur un checkout neuf : init ne configure pas de backend distant ici.
foreach ($root in @('bootstrap','environments/persistent','environments/dev','environments/prod')) {
  terraform "-chdir=infra/terraform/$root" init -backend=false -input=false -lockfile=readonly
  if ($LASTEXITCODE -ne 0) { throw "Init échoué : $root" }
  terraform "-chdir=infra/terraform/$root" validate
  if ($LASTEXITCODE -ne 0) { throw "Validation échouée : $root" }
}
foreach ($module in @('gke','gateway_security','cloud_sql')) {
  terraform "-chdir=infra/terraform/modules/$module" init -backend=false -input=false -lockfile=readonly
  if ($LASTEXITCODE -ne 0) { throw "Init échoué : $module" }
  terraform "-chdir=infra/terraform/modules/$module" test
  if ($LASTEXITCODE -ne 0) { throw "Test échoué : $module" }
}
terraform -chdir=infra/terraform/environments/persistent test

foreach ($manifest in @('network-policies','overlays/dev','users','bootstrap-dev','gateway-dev','monitoring-dev')) {
  kubectl kustomize "infra/kubernetes/$manifest" > $null
  if ($LASTEXITCODE -ne 0) { throw "Kustomize échoué : $manifest" }
}
```

Une racine déjà initialisée avec GCS peut lire son état pendant `init`, même avec
`-backend=false`. Pour une exécution entièrement hors GCP, utiliser un checkout
propre ou un `TF_DATA_DIR` temporaire propre et un cache des fournisseurs. Les
tests des modules utilisent des fournisseurs simulés. Les contrôles Trivy et
la matrice CI complète sont aussi visibles sur la PR GitHub.

## 2. Vérifier les ressources durables et démarrer SQL

```powershell
$projectId = 'bodyvision-509616'
$region = 'europe-west9'
$demoDir = Join-Path $env:TEMP 'bodyvision-demo'
New-Item -ItemType Directory -Path $demoDir -Force | Out-Null

gcloud auth list --filter=status:ACTIVE --format='value(account)'
gcloud sql instances describe bodyvision-dev-postgres --project=$projectId --format='yaml(state,settings.activationPolicy)'

# Démarrage de l'instance EXISTANTE ; cette commande attend la fin de l'opération.
gcloud sql instances patch bodyvision-dev-postgres --project=$projectId --activation-policy=ALWAYS --quiet
if ($LASTEXITCODE -ne 0) { throw 'Démarrage SQL échoué' }
gcloud sql databases list --instance=bodyvision-dev-postgres --project=$projectId

terraform -chdir=infra/terraform/environments/persistent init -input=false '-backend-config=backend.hcl'
terraform -chdir=infra/terraform/environments/persistent workspace show
terraform -chdir=infra/terraform/environments/persistent plan -input=false '-var=project_id=bodyvision-509616' "-out=$demoDir/persistent-check.tfplan"
```

Résultat attendu : workspace `default`, base `bodyvision` présente, plan
persistent sans changement. Si SQL démarre en asynchrone, attendre son opération
DONE avant cette lecture. **Aucun apply ou destroy persistent n'est nécessaire
pour cette présentation.** Un diff imprévu doit être analysé avant de continuer.
Pour la preuve des secrets/SQL et du bucket, voir [SCRUM-49](SCRUM-49.md) ; ne pas
afficher les valeurs des secrets ou une chaîne de connexion.

## 3. Créer uniquement dev pour une session économique

```powershell
$sessionFile = Join-Path $demoDir 'session.tfvars.json'
$sessionVariables = @{
  project_id = $projectId
  region = $region
  environment = 'dev'
  node_locations = @('europe-west9-a')
  gke_min_node_count = 1
  gke_max_node_count = 1
  master_authorized_networks = @()
  enable_managed_prometheus = $true
  enable_gateway_security = $true
  gateway_auth_requests_per_minute = 30
  gateway_users_requests_per_minute = 300
}
$sessionVariables | ConvertTo-Json | Set-Content -LiteralPath $sessionFile -Encoding utf8
terraform -chdir=infra/terraform/environments/dev init -input=false '-backend-config=backend.hcl'
terraform -chdir=infra/terraform/environments/dev workspace show
terraform -chdir=infra/terraform/environments/dev plan -input=false "-var-file=$sessionFile" "-out=$demoDir/dev.tfplan"

# Relire le plan complet avant l'application.
terraform -chdir=infra/terraform/environments/dev apply "$demoDir/dev.tfplan"

$env:KUBECONFIG = Join-Path $demoDir 'kubeconfig'
gcloud container clusters get-credentials bodyvision-dev-gke --project=$projectId --region=$region --dns-endpoint
kubectl config current-context
kubectl get nodes
kubectl apply -k infra/kubernetes/bootstrap-dev
kubectl apply --dry-run=server -k infra/kubernetes/monitoring-dev
kubectl apply -k infra/kubernetes/monitoring-dev
```

Le plan vide de départ de la preuve comportait 24 créations dev et aucune
modification/destruction. Le nombre peut changer avec l'évolution du code :
relire plutôt que réutiliser un ancien binaire. Les créations incluent les droits
de session sur des secrets persistants, pas de nouvelles valeurs de secrets.
Le node pool vise un nœud ; création initiale et surge d'upgrade peuvent en
ajouter temporairement un autre. La preuve a utilisé GKE 1.36.6-gke.1146000.

## 4. Déployer l'image Utilisateurs testée

Dans GitHub Actions du dépôt Infrastructure, lancer **Images Docker (SCRUM-43)**
sur `main` : le succès du build et des scans déclenche le déploiement. Pour une
reprise manuelle, choisir un build main réussi avec artefact `users-release`
encore valide, puis **Deploy Users to GKE**, également sur main. Fournir son ID
de build et son digest immuable. Ne pas réutiliser automatiquement les références
historiques ci-dessous si l'artefact a expiré.

Avec GitHub CLI déjà installé et authentifié, l'équivalent est :

```powershell
# D'abord un nouveau build/scans sur main, si nécessaire.
gh workflow run build-images.yml --repo BodyVision-CCM/bodyvision-infrastructure --ref main
# Reprise manuelle optionnelle, à renseigner avec les preuves du build retenu :
# gh workflow run deploy-users.yml --repo BodyVision-CCM/bodyvision-infrastructure --ref main -f image_digest=sha256:<DIGEST> -f build_run_id=<RUN_ID>
```

Les chevrons sont des paramètres à remplacer ; ne pas lancer la ligne commentée
telle quelle. Aucun élargissement de confiance OIDC à la branche de PR n'est
nécessaire. La preuve historique utilise le [run 52113116646](https://github.com/BodyVision-CCM/bodyvision-infrastructure/actions/runs/52113116646).

```powershell
kubectl -n bodyvision rollout status deployment/users --timeout=300s
kubectl -n bodyvision get deployment,pods,service
kubectl -n bodyvision get events --sort-by=.lastTimestamp
kubectl -n gmp-system get pods -l app.kubernetes.io/name=collector
```

Attendu : Deployment 1/1, Pod Utilisateurs 2/2, collecteur prêt. La migration,
healthz, readyz/PostgreSQL et le JWKS sont contrôlés par le workflow.

## 5. Installer le certificat de preuve et la Gateway

Le nom réservé évite l'achat d'un domaine ; seuls les clients qui le résolvent
localement et font confiance au certificat de preuve peuvent le tester comme
ci-dessous. Le certificat auto-signé n'est pas une solution de production.

```powershell
$apiName = 'api.bodyvision.invalid'
$certPath = Join-Path $demoDir 'tls.crt'
$keyPath = Join-Path $demoDir 'tls.key'
# OpenSSL doit être disponible. Avec Git for Windows, son chemin courant est
# C:\Program Files\Git\usr\bin\openssl.exe.
openssl req -x509 -newkey rsa:2048 -nodes -keyout $keyPath -out $certPath -sha256 -days 1 -subj "/CN=$apiName" -addext "subjectAltName=DNS:$apiName"
if ($LASTEXITCODE -ne 0) { throw 'Création du certificat échouée' }
kubectl -n bodyvision create secret tls bodyvision-api-tls "--cert=$certPath" "--key=$keyPath"
if ($LASTEXITCODE -ne 0) { throw 'Secret TLS non créé' }
Remove-Item -LiteralPath $keyPath

$securityPolicy = terraform -chdir=infra/terraform/environments/dev output -raw gateway_security_policy_name
if ($LASTEXITCODE -ne 0) { throw 'Politique Cloud Armor non disponible' }
$gatewayPath = Join-Path $demoDir 'gateway.json'
$renderedGateway = python scripts/render_gateway.py --hostname $apiName --security-policy $securityPolicy
if ($LASTEXITCODE -ne 0) { throw 'Rendu Gateway échoué' }
$renderedGateway | Set-Content -LiteralPath $gatewayPath -Encoding utf8
kubectl apply --dry-run=server -f $gatewayPath
kubectl diff -f $gatewayPath
# Après revue du diff :
kubectl apply -f $gatewayPath
kubectl -n bodyvision get gateway,httproute,gcpbackendpolicy,healthcheckpolicy
kubectl -n bodyvision describe gateway bodyvision-api
kubectl -n bodyvision describe gcpbackendpolicy users-edge
```

Attendre Gateway Programmed=True, les routes Accepted/ResolvedRefs=True, la
politique Attached=True et le backend HEALTHY dans GCP. Le frontend peut encore
avoir une courte propagation : un handshake échoué ou un 502 n'est pas une
recette réussie. Refaire le contrôle jusqu'aux codes applicatifs attendus.

## 6. Montrer le routage dans GCP puis par HTTP

Dans **Network Services > Load balancing**, repérer l'IP de la nouvelle Gateway :
frontend HTTPS 443, backend Utilisateurs sain, hôte et règles auth/users. Le
frontend HTTP 80 doit rediriger vers HTTPS. Dans **Cloud Armor**, vérifier la
politique `bodyvision-dev-users-edge`, ses deux limites et le refus par défaut.
Le routage est une Gateway/HTTPRoute, pas un objet Ingress classique.

```powershell
$gatewayStatus = kubectl -n bodyvision get gateway bodyvision-api -o json | ConvertFrom-Json
$gatewayIp = $gatewayStatus.status.addresses[0].value
if (-not $gatewayIp) { throw 'Adresse Gateway non attribuée' }
$tlsArgs = @('--noproxy','*','--resolve',"${apiName}:443:${gatewayIp}",'--cacert',$certPath,'-i')

# 401 : le backend exige un jeton.
curl.exe @tlsArgs "https://${apiName}/v1/users/me"
# 422 : le backend reçoit le login et refuse le JSON incomplet.
curl.exe @tlsArgs -H 'Content-Type: application/json' --data '{}' "https://${apiName}/v1/auth/login"
# 404 à la bordure : métriques et API interne inaccessibles publiquement.
curl.exe @tlsArgs "https://${apiName}/metrics"
curl.exe @tlsArgs "https://${apiName}/v1/internal/users/00000000-0000-0000-0000-000000000000/morphology"
# 301 : redirection HTTPS, sans transmettre de mot de passe.
curl.exe --noproxy '*' --resolve "${apiName}:80:${gatewayIp}" -I "http://${apiName}/v1/users/me"
```

Pour reproduire la preuve 429 avec peu de trafic, abaisser temporairement le
seul seuil auth. Relire le diff avant chaque application et laisser la règle se
propager. Ne pas employer de comptes réels ; les JSON vides sont refusés avant
le traitement d'un mot de passe.

```powershell
terraform -chdir=infra/terraform/environments/dev plan -input=false "-var-file=$sessionFile" '-var=gateway_auth_requests_per_minute=3' "-out=$demoDir/rate.tfplan"
# Vérifier : une seule mise à jour Cloud Armor, seuil auth 30 -> 3.
terraform -chdir=infra/terraform/environments/dev apply "$demoDir/rate.tfplan"

$env:BV_DEMO_HOST = $apiName
$env:BV_DEMO_IP = $gatewayIp
$env:BV_DEMO_CA = $certPath
@'
import http.client, os, socket, ssl, time
host, ip = os.environ['BV_DEMO_HOST'], os.environ['BV_DEMO_IP']
original = socket.getaddrinfo
socket.getaddrinfo = lambda name, port, *a, **k: original(ip if name == host else name, port, *a, **k)
context = ssl.create_default_context(cafile=os.environ['BV_DEMO_CA'])
connection = http.client.HTTPSConnection(host, context=context, timeout=20)
try:
    for attempt in range(20):
        connection.request('POST', '/v1/auth/login', body=b'{}', headers={'Content-Type':'application/json'})
        response = connection.getresponse()
        response.read()
        print(response.status)
        if response.status == 429:
            print('RATE_LIMIT_429_VERIFIED')
            break
        if response.status != 422:
            raise RuntimeError('Réponse applicative inattendue')
        time.sleep(0.5)
    else:
        raise RuntimeError('Pas de 429 dans cet essai borné ; vérifier propagation et règle')
finally:
    connection.close()
'@ | python -

# Restaurer le fichier de session, où auth=30, après l'essai, même s'il échoue.
terraform -chdir=infra/terraform/environments/dev plan -input=false "-var-file=$sessionFile" "-out=$demoDir/restore-rate.tfplan"
# Vérifier : seule restauration du seuil 3 -> 30.
terraform -chdir=infra/terraform/environments/dev apply "$demoDir/restore-rate.tfplan"
```

Le résultat réel a été trois 422 puis 429 sur une connexion réutilisée. La
séquence exacte reste approximative. Un essai ne produisant pas de 429 ne doit
pas être transformé en rafale illimitée : examiner la propagation, les décisions
Cloud Armor et les paramètres, puis conserver une petite séquence bornée.

## 7. Montrer Prometheus dans GCP

Dans **Monitoring > Metrics Explorer**, choisir une fenêtre récente et le mode
PromQL. Exécuter séparément les deux requêtes :

```promql
up{namespace="bodyvision",job="users"}
http_requests_total{namespace="bodyvision",job="users"}
```

La première requête doit donner 1. La seconde fournit les compteurs HTTP par
handler/méthode/classe de statut ; attendre au moins quelques collectes de 60 s
pour constater de nouvelles requêtes. Le compteur peut commencer à 0.

Vérification équivalente par l'API, sans afficher le jeton :

```powershell
$query = 'up{namespace="bodyvision",job="users"}'
$accessToken = gcloud auth print-access-token
if ($LASTEXITCODE -ne 0) { throw 'Authentification Monitoring échouée' }
$queryUrl = "https://monitoring.googleapis.com/v1/projects/$projectId/location/global/prometheus/api/v1/query?query=" + [uri]::EscapeDataString($query)
Invoke-RestMethod -Uri $queryUrl -Headers @{Authorization="Bearer $accessToken"} | ConvertTo-Json -Depth 15
$accessToken = $null
```

Le test réseau négatif a également été exécuté : un Pod non autorisé dans
`bodyvision` résout le DNS mais son accès `/metrics` expire. La fixture utilise
un Pod non privilégié, sans secret ni label métier/collecteur. Réutiliser l'image
du Deployment en cours, puis supprimer le Pod :

```powershell
$probe = Get-Content tests/fixtures/deny-scrape.json -Raw | ConvertFrom-Json -Depth 30
$currentDeployment = kubectl -n bodyvision get deployment users -o json | ConvertFrom-Json -Depth 40
$probe.spec.containers[0].image = ($currentDeployment.spec.template.spec.containers | Where-Object name -eq 'users').image
$probe | ConvertTo-Json -Depth 40 | kubectl apply -f -
kubectl -n bodyvision wait pod/proof-unlabelled-scrape '--for=jsonpath={.status.phase}=Succeeded' --timeout=45s
kubectl -n bodyvision logs proof-unlabelled-scrape
kubectl -n bodyvision delete pod proof-unlabelled-scrape
```

Attendu : `UNLABELLED_POD_SCRAPE_BLOCKED`. La fixture vérifie le DNS et exige un
timeout réseau ; une erreur DNS ou une réponse HTTP reçue ne valide pas ce
contrôle. Ne pas assouplir les NetworkPolicies pour le faire passer.

## 8. Fermer la présentation

Les noms ci-dessous désignent uniquement les objets de la session de ce guide.
Lire le contexte et attendre la fin du nettoyage GCP avant de détruire dev.

```powershell
kubectl config current-context
kubectl -n bodyvision delete httproute users-public http-to-https --ignore-not-found
kubectl -n bodyvision delete gateway bodyvision-api --ignore-not-found --wait=false
# Attendre sa disparition ; répéter l'attente si nécessaire.
kubectl -n bodyvision wait --for=delete gateway/bodyvision-api --timeout=45s

gcloud compute forwarding-rules list --project=$projectId
gcloud compute backend-services list --project=$projectId
gcloud compute url-maps list --project=$projectId
gcloud compute ssl-certificates list --project=$projectId

# Après disparition des ressources du load balancer de la session :
kubectl -n bodyvision delete gcpbackendpolicy users-edge --ignore-not-found
kubectl -n bodyvision delete healthcheckpolicy users-ready --ignore-not-found
kubectl -n bodyvision delete podmonitoring users --ignore-not-found
kubectl -n bodyvision delete secret bodyvision-api-tls --ignore-not-found
kubectl -n bodyvision delete deployment users --ignore-not-found
kubectl -n bodyvision delete service users --ignore-not-found
gcloud compute network-endpoint-groups list --project=$projectId
# Attendre la disparition du NEG de cette session.

terraform -chdir=infra/terraform/environments/dev plan -destroy -input=false "-var-file=$sessionFile" "-out=$demoDir/dev-destroy.tfplan"
# Relire : uniquement les ressources dev de la session, aucune ressource durable.
terraform -chdir=infra/terraform/environments/dev apply "$demoDir/dev-destroy.tfplan"
terraform -chdir=infra/terraform/environments/dev state list

gcloud sql instances patch bodyvision-dev-postgres --project=$projectId --activation-policy=NEVER --quiet
gcloud sql instances describe bodyvision-dev-postgres --project=$projectId --format='yaml(state,settings.activationPolicy)'
gcloud container clusters list --project=$projectId
gcloud compute instances list --project=$projectId
gcloud compute forwarding-rules list --project=$projectId
gcloud compute security-policies list --project=$projectId
gcloud compute network-endpoint-groups list --project=$projectId
gcloud compute routers get-nat-ip-info bodyvision-dev-router --project=$projectId --region=$region
```

Attendu : state dev vide ; pas de cluster, VM, LB, certificat ou NEG de session ;
SQL STOPPED/NEVER ; pas d'IP NAT allouée. Le réseau, les données SQL, le registre,
les buckets et secrets persistent. Leur stockage et autres frais durables ne
disparaissent pas en arrêtant dev. Aucun `destroy persistent` ou `bootstrap`
ne fait partie de cette procédure. Retirer le kubeconfig temporaire après la
fermeture et conserver seulement les preuves publiques nécessaires.
