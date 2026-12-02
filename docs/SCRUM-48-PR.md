# Description de PR préparée — non publiée

Titre : `fix(ci): exiger les tests du SHA Utilisateurs et fiabiliser la livraison GKE (SCRUM-48)`

Base : `main` ; branche : `codex/scrum-48-users-ci-gate`.

## Problème et résultat

Le build central peut publier un SHA Utilisateurs sans vérifier sa CI, et le
déploiement automatique échoue lorsque le cluster éphémère renvoie `code=404`.
Le mode manuel permet aussi de sélectionner un digest sans preuve du scan final.

Cette PR exige les jobs lint/tests verts du SHA exact avant build et déploiement,
reporte la livraison automatique quand le cluster est absent, et impose un build
main réussi et son artefact pour tout digest manuel. Elle rend la concurrence
Argon2id explicite à 2, conserve 512Mi et relève disponibilité, image, ressources
et redémarrages des Pods après rollout. La provenance est vérifiée avant OIDC,
y compris le numéro de tentative du build ; les relances remplacent l'artefact.

## Validation

- 28 tests Python locaux réussis (API/Docker/kubectl/HTTP simulés).
- Contrôle CI exécuté contre la vraie API : SHA `4fba345…`, run `46748560177`,
  lint et 82 tests applicatifs réussis en CI.
- Terraform fmt et validate : cinq racines/modules ; 12 tests persistent et
  3 tests cloud_sql réussis avec fournisseur simulé, sans backend distant.
- Quatre rendus Kustomize, quatre workflows actionlint et diff --check réussis.
- Image runtime du main Utilisateurs construite localement, labels OCI vérifiés ;
  Trivy 0.76.1 image, dépôt et rendus Kubernetes : 0 CRITICAL. Détails et limites
  dans `docs/SCRUM-48.md`.

## Impacts et preuve restante

Le lancement manuel demande désormais `build_run_id` en plus d'`image_digest`.
Les anciens digests sans artefact admissible/CI verte et les artefacts expirés
sont refusés ; préparer une cible de rollback avant une session. Une CI en
cours ou une erreur API bloque le build et demande une relance après résolution.

Aucune modification Terraform/IAM, aucun code métier Utilisateurs modifié.
Aucune nouvelle publication distante ni preuve GKE complète pour cette version.
Le run post-fusion #10 prouve déjà `workflow_run` + téléchargement ; il échoue
sur le cluster absent. La preuve migration/rollout/HTTP du nouveau SHA et la
fermeture de session restent à exécuter après autorisation. Le rollback SQL
n'est jamais automatique ; les migrations doivent rester compatibles.

SCRUM-48 reste ouvert pour Ingestion, Analytique-API et Analytique-worker.
Le commentaire Jira et le découpage proposés sont dans la documentation ;
aucun nouveau ticket ni commentaire n'est créé par cette PR.
