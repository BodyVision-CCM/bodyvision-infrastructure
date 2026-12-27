# Politique Cloud Armor Utilisateurs — SCRUM-54

Une politique **globale** compatible avec `gke-l7-global-external-managed`.
Les seuls chemins autorisés sont `/v1/auth` et `/v1/users` et leurs sous-chemins
sur une borne de segment. Chacun est limité par IP source : 30 et 300 requêtes
par fenêtre de 60 secondes par défaut, réponse 429 au dépassement. La limite
auth est commune à login, register et refresh, pas une limite par compte.
Les clients derrière une même IP partagent donc leur quota. Cloud Armor applique
une limitation distribuée approximative, pas une garantie de comptage exact.
La règle finale refuse tous les autres chemins avec 403.

Le module ne crée aucun load balancer. Sa sortie `policy_name` est référencée
par le `GCPBackendPolicy` appliqué séparément. La racine dev n'instancie le module
que si `enable_gateway_security=true` ; cette politique et ses trois règles
sont payantes même sans trafic. Elle appartient au state éphémère dev.

`terraform test` utilise exclusivement `mock_provider "google"`. Le `apply`
du test résout les champs calculés dans la simulation ; il ne contacte pas GCP.

Déploiement, limites et retrait : [SCRUM-54/56](../../../../docs/SCRUM-54-56.md).
