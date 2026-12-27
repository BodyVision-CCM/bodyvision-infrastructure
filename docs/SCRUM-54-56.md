# SCRUM-54 / SCRUM-56 — Gateway Utilisateurs et Prometheus

## Périmètre livré dans le code

Cette première étape utilise uniquement le service Utilisateurs existant.
Elle configure le routage public, la limitation des requêtes et la collecte
interne. Ingestion et Analytique seront ajoutés lorsqu'ils seront disponibles ;
aucun backend fictif ne les remplace. Les contrôles GKE ont été exécutés sur
Utilisateurs le 27 décembre 2026, puis vérifiés par Raphaël dans GCP.
Voir le [bilan avec preuves](SCRUM-54-56-validation.md), le
[guide de présentation](PRESENTATION-INFRA.md) et l'[avancement](AVANCEMENT-RAPHAEL.md).

| Élément | Comportement |
| --- | --- |
| Gateway | `gke-l7-global-external-managed`, compatible avec les règles réseau existantes |
| HTTPS | Listener 443, certificat fourni par le Secret `bodyvision-api-tls` |
| HTTP | Redirection 301 vers HTTPS ; aucun backend applicatif sur ce listener |
| Routes publiques | `/v1/auth` et `/v1/users`, préfixes de segments uniquement |
| Autres routes | Aucun routage public vers `/metrics`, `/v1/internal`, JWKS, probes ou documentation |
| Santé du backend | HealthCheckPolicy sur `/readyz`, port **conteneur 8000**, pas le port Service 80 |
| Cloud Armor | 30 requêtes auth/minute/IP, 300 users/minute/IP, puis 429 ; défaut 403 |
| Logs Gateway | Échantillonnage de 10 % (`sampleRate: 100000` dans l'API GKE) |
| Prometheus | Collecte gérée activée dans Terraform dev, PodMonitoring `users`, `/metrics` sur port nommé `http`, toutes les 60 s |
| Réseau de collecte | Namespace `gmp-system` **et** label Pod `app.kubernetes.io/name=collector` |

Les limites Cloud Armor sont partagées par IP source, y compris derrière un NAT,
et leur application est approximative et distribuée. Les valeurs sont des
défauts de travail à ajuster aux mesures ; elles ne constituent pas une défense
par compte. Le JWKS reste joignable par les autres services en interne.
Les champs `logging_config` et `monitoring_config` sont utilisés ensemble pour
dev ; GKE refuse leur mélange avec les anciens champs `*_service`. Les logs
système et applicatifs sont conservés. Les autres appelants du module, dont
prod, gardent le comportement antérieur quand la variable reste à `null`.
La redirection utilise `scheme: https` sans champ `port` : GKE refuse un port
explicite dans RequestRedirect, même si le schéma générique Gateway API l'accepte.

## Nom DNS, certificat et facturation INSSET

Aucun nom DNS n'est encore choisi. La base utilise `api.bodyvision.invalid`, un
nom réservé aux exemples, et le renderer exige un nom fourni explicitement.
Les manifests Gateway ne sont inclus ni dans le bootstrap ni dans la CI de
livraison : leur application reste une opération explicite d'opérateur.

La Gateway exige un certificat avant de pouvoir servir l'application. Pour une
preuve temporaire, un certificat de test et un nom `.invalid` résolu localement
avec `curl --resolve` suffisent ; le client doit faire confiance à cette CA de
test via `--cacert`. Pour un usage réel, choisir le domaine et fournir un
certificat valide pour ce nom. La gestion automatique et le renouvellement des
certificats restent dans SCRUM-55. Le présent code n'achète aucun domaine,
ne crée aucune zone DNS et ne change aucun enregistrement DNS.

Les frais seront rattachés au compte de facturation INSSET. Vérifier la devise,
les taxes, les conditions des crédits et le prix proposé dans ce compte avant
achat ou déploiement. Tarifs publics USD consultés pour préparer le travail :

- [Cloud Domains](https://cloud.google.com/domains/pricing) : `.fr` 10 USD/an,
  `.com` 12 USD/an. Hors compte de facturation domicilié au Brésil, l'année
  complète est facturée au premier cycle mensuel suivant l'achat ; renouvellement
  automatique annuel. Le pays du compte INSSET reste à vérifier.
- [Cloud DNS](https://cloud.google.com/dns/pricing) : une zone dans le premier
  palier coûte 0,20 USD/mois, plus les requêtes. Un sous-domaine fourni par
  l'établissement pourrait éviter un achat de domaine.
- [Load Balancing](https://cloud.google.com/load-balancing/pricing) : premier
  groupe de cinq règles globales, 0,025 USD/h, hors trafic et autres ressources.
- [Cloud Armor](https://cloud.google.com/armor/pricing) : politique, règles et
  requêtes facturées séparément. Le module crée une politique et trois règles,
  uniquement avec `enable_gateway_security=true` (désactivé par défaut).
- [Managed Prometheus](https://cloud.google.com/managed-prometheus) : premier
  palier public à 0,060 USD/million d'échantillons ingérés, plus les éventuelles
  lectures facturables. Le nombre de séries, de pods et la durée déterminent le
  volume ; la cadence de 60 s évite de collecter inutilement toutes les 15 s.

Ces postes s'ajoutent à GKE, ses nœuds/disques, SQL, NAT, logs, IP et trafic.
Ils ne sont pas un devis de la session complète ni une garantie de prise en
charge par les crédits INSSET. Garder la session bornée et vérifier le retrait
du load balancer avant de supprimer GKE.

## Contrôles locaux sans déploiement

```powershell
python -m unittest discover -s tests -v
terraform -chdir=infra/terraform fmt -check -recursive
terraform -chdir=infra/terraform/environments/dev init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra/terraform/environments/dev validate
terraform -chdir=infra/terraform/modules/gke init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra/terraform/modules/gke test
terraform -chdir=infra/terraform/modules/gateway_security init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra/terraform/modules/gateway_security test
kubectl kustomize infra/kubernetes/gateway-dev
kubectl kustomize infra/kubernetes/monitoring-dev
kubectl kustomize infra/kubernetes/bootstrap-dev
```

Une racine déjà initialisée avec le backend GCS peut lire son état même avec
`init -backend=false`. Pour une validation entièrement hors GCP, utiliser un
`TF_DATA_DIR` temporaire propre et un cache local des fournisseurs vérifiés.
Les tests Terraform des deux modules sont simulés par `mock_provider` et ne
créent aucune ressource distante. La CI construit les manifests et lance ces
tests ; elle n'applique ni Gateway ni PodMonitoring et ne démarre pas GKE.

## Session de validation SCRUM-56

1. Reprendre le protocole de session de [SCRUM-48](SCRUM-48.md) : projet
   `bodyvision-509616`, région `europe-west9`, contexte vérifié, SQL si nécessaire,
   plan persistent relu avant dev. Conserver les protections et ressources
   persistantes. Une zone et un nœud peuvent suffire à la preuve économique ;
   conserver les mêmes variables pour le plan de fermeture.
   Attendre aussi que l'opération SQL de démarrage soit **DONE** avant le plan
   persistent : durant la reprise, l'API peut annoncer RUNNABLE/ALWAYS alors que
   les bases sont encore indisponibles. Un plan pris trop tôt peut indiquer à
   tort que la base `bodyvision` a disparu. Attendre la fin, vérifier sa présence
   par `gcloud sql databases list`, puis régénérer le plan ; ne pas appliquer
   une recréation de base sur cette seule lecture transitoire.
2. Relire le plan dev avec `enable_managed_prometheus=true`. Aucun remplacement
   inattendu ou changement de ressource persistante n'est acceptable. Appliquer
   uniquement le plan approuvé puis le bootstrap et une image Utilisateurs
   validée selon SCRUM-48.
3. Vérifier l'installation gérée et le schéma de PodMonitoring avant application :

```powershell
kubectl config current-context
kubectl -n gmp-system get pods -l app.kubernetes.io/name=collector
kubectl get crd podmonitorings.monitoring.googleapis.com
kubectl apply --dry-run=server -k infra/kubernetes/monitoring-dev
kubectl diff -k infra/kubernetes/monitoring-dev
kubectl apply -k infra/kubernetes/monitoring-dev
kubectl -n bodyvision get podmonitoring users -o yaml
```

4. Depuis Cloud Monitoring > Metrics Explorer, sélectionner PromQL et interroger
   `up{namespace="bodyvision",job="users"}`. Vérifier les labels réellement
   présents si la série est vide. Attendre plusieurs collectes : `up=1` et une
   série applicative d'Utilisateurs doivent être consultables, par exemple
   `http_requests_total{namespace="bodyvision",job="users"}`. Conserver la
   requête, la fenêtre et une preuve assainie ; `up` seul ne prouve pas qu'une
   métrique métier ou HTTP est exploitable.
5. Si le scrape échoue, vérifier le label/port du Pod, les logs du collecteur,
   `/metrics` via un port-forward **local**, le rôle `monitoring.metricWriter`
   déjà attribué au compte des nœuds et la NetworkPolicy. Ne pas élargir le
   namespace ni publier `/metrics` pour contourner un échec.

Le port nommé `http` sert aussi l'API : la politique réseau est L4, elle ne
restreint pas le collecteur au seul chemin `/metrics`. Cela justifie de limiter
à la fois le namespace et le label source. Le refus des autres Pods et les
limites des flux hostNetwork restent à vérifier sur le Dataplane réel.

## Session de validation SCRUM-54

Prérequis : session GKE autorisée, Utilisateurs prêt, certificat de test ou réel
disponible hors Git, nom retenu et politique Cloud Armor effectivement créée.
Le nom ne doit pas obliger à acheter un domaine pour une preuve temporaire.

1. Activer `enable_gateway_security=true` dans les variables **de session**,
   conserver `enable_managed_prometheus=true`, produire un nouveau plan complet
   dev et le relire avant application. Le seul nouveau module de routage
   Terraform doit être `module.gateway_security[0]` ; GKE crée lui-même les
   ressources de load balancing après application de la Gateway.
2. Installer le Secret TLS opérateur `bodyvision-api-tls` dans `bodyvision`
   depuis les fichiers de certificat/clé hors Git, avec un accès administrateur
   contrôlé. La CI de livraison Utilisateurs ne reçoit aucun droit sur ce Secret.
3. Rendre les manifests hors Git, depuis la sortie effective du plan appliqué :

```powershell
$apiHostname = 'api.exemple.fr' # ou le nom .invalid du certificat de preuve
$securityPolicy = terraform -chdir=infra/terraform/environments/dev output -raw gateway_security_policy_name
if ($LASTEXITCODE -ne 0) { throw 'Politique Cloud Armor indisponible' }
$gatewayManifest = Join-Path $env:TEMP 'bodyvision-gateway.json'
$renderedGateway = python scripts/render_gateway.py --hostname $apiHostname --security-policy $securityPolicy
if ($LASTEXITCODE -ne 0) { throw 'Rendu Gateway refusé' }
$renderedGateway | Set-Content -LiteralPath $gatewayManifest -Encoding utf8
kubectl apply --dry-run=server -f $gatewayManifest
kubectl diff -f $gatewayManifest
# Après revue du diff :
kubectl apply -f $gatewayManifest
kubectl -n bodyvision get gateway,httproute,gcpbackendpolicy,healthcheckpolicy
kubectl -n bodyvision describe gateway bodyvision-api
kubectl -n bodyvision describe httproute users-public
kubectl -n bodyvision describe gcpbackendpolicy users-edge
```

4. Attendre `Programmed=True` sur Gateway, `Accepted=True` et
   `ResolvedRefs=True` sur les parents HTTPRoute, et une politique backend
   acceptée. Vérifier le backend sain et l'association effective de la politique
   Cloud Armor dans le load balancer, pas seulement la présence des manifests.
   GKE gère automatiquement les NEGs du Service ; ne pas ajouter d'annotation
   NEG manuelle. N'ouvrir le DNS aux utilisateurs qu'après ces contrôles.
5. Sur le nom de preuve, utiliser `curl.exe --resolve NOM:443:IP --cacert CA.pem`.
   La validation TLS doit rester active. Contrôler :

| Requête | Résultat attendu |
| --- | --- |
| `GET https://NOM/v1/users/me`, sans jeton | 401 applicatif : le backend est bien atteint |
| `POST https://NOM/v1/auth/login`, JSON vide | 422 applicatif, avec très peu de requêtes |
| `GET http://NOM/v1/users/me` | 301 vers HTTPS ; ne jamais y envoyer un mot de passe |
| `GET https://NOM/metrics`, `/v1/internal/users/00000000-0000-0000-0000-000000000000/morphology` | 403 ou 404 à la bordure ; aucun contenu backend |
| `/healthz`, `/readyz`, `/.well-known/jwks.json`, `/docs`, `/openapi.json` | 403 ou 404 à la bordure |
| `/v1/users-admin`, `/v1/authz`, chemins encodés/traversées | aucun accès à un endpoint privé ; utiliser `--path-as-is` pour les essais |

Google Front End peut normaliser un chemin contenant `..` via une redirection
302. Dans ce cas, vérifier aussi que sa cible HTTPS sur le même hôte est refusée
(404 observé pendant la preuve). Ne pas considérer la seule 302 comme un échec
ou comme une preuve suffisante. À la première propagation du load balancer,
une erreur de handshake ou un 502 peut être transitoire : attendre les conditions
et le backend sain, puis obtenir les codes applicatifs attendus avant validation.

Une 401/422 sur un chemin **privé** signifierait que le backend a été atteint :
ce n'est pas une preuve d'isolation. Une 500/502/503 ne prouve aucun des contrôles
ci-dessus. Utiliser uniquement des données fictives pour les essais.

6. Vérifier les 429 avec une limite auth temporairement réduite (par exemple
   3/min/IP dans le plan de session), une petite séquence bornée de JSON vides
   et les logs Cloud Armor. Ne pas simuler de brute force sur des comptes.
   Réutiliser une même connexion HTTPS pour stabiliser ce petit essai ; une
   première séquence avec de nouvelles connexions n'a pas suffi dans la session
   de preuve. Le contrôle est distribué : ne pas exiger que la quatrième requête
   soit exactement celle refusée. Restaurer ensuite la limite approuvée par un plan
   relu. Conserver une preuve de l'application de la règle et de la réponse 429.

## Retrait et retour arrière

Le chemin de retrait ci-dessous vise la Gateway créée par cette session, pas le
namespace ni Utilisateurs. Vérifier les noms et le contexte avant chaque action.

1. Retirer le trafic DNS si un enregistrement a été ajouté pour la session.
2. Supprimer `HTTPRoute/users-public`, `HTTPRoute/http-to-https`, puis
   `Gateway/bodyvision-api` dans `bodyvision`. Attendre la disparition effective
   des forwarding rules, proxies, backend services et de l'IP de cette Gateway
   dans GCP **avant de détruire le cluster**. Sinon le contrôleur ne peut plus
   terminer le nettoyage des ressources facturées.
3. Retirer `GCPBackendPolicy/users-edge` et `HealthCheckPolicy/users-ready`
   après nettoyage du load balancer. Supprimer le Secret TLS seulement s'il a
   été créé exclusivement pour cette preuve. La suppression d'un Secret réel
   partagé ou la révocation d'un certificat n'est pas implicite.
4. Supprimer le Deployment et le Service Utilisateurs de cette session après
   retrait du load balancer, puis attendre la disparition de son NEG. La
   suppression du Service peut précéder de quelques minutes le nettoyage du
   NEG. Ne pas supprimer le cluster tant que ce NEG reste présent : son
   contrôleur doit encore pouvoir terminer le nettoyage.
   Supprimer `PodMonitoring/users` pour arrêter le scrape applicatif si le
   cluster doit rester allumé. Le collecteur géré et d'autres cibles peuvent
   continuer à consommer des ressources ; ce retrait seul n'éteint pas GKE.
5. Revenir aux manifests précédents pour le rollback d'une configuration.
   Retirer la politique Cloud Armor uniquement après son détachement effectif
   des backends, via un plan dev relu avec `enable_gateway_security=false`.
6. Pour fermer entièrement la session, relire puis appliquer le plan de
   destruction **dev uniquement**, avec les mêmes variables, et suivre le
   protocole SCRUM-48 pour arrêter SQL. Vérifier state dev vide, absence de
   cluster/VM/LB/IP de session, et SQL `STOPPED / NEVER`. Aucun destroy
   `persistent` ou `bootstrap` n'est nécessaire.

Références : [Gateway et politiques GKE](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/configure-gateway-resources),
[collecte gérée](https://docs.cloud.google.com/stackdriver/docs/managed-prometheus/setup-managed),
[diagnostic et NetworkPolicy du collecteur](https://docs.cloud.google.com/stackdriver/docs/managed-prometheus/troubleshooting),
[règles Terraform Cloud Armor](https://registry.terraform.io/providers/hashicorp/google/8.2.0/docs/resources/compute_security_policy).
