# Description de la PR #11 — brouillon publié

Titre : `fix(ci): exiger les tests du SHA Utilisateurs et fiabiliser la livraison GKE (SCRUM-48)`

Base : `main` ; branche : `codex/scrum-48-users-ci-gate`.

PR : https://github.com/BodyVision-CCM/bodyvision-infrastructure/pull/11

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
Les événements automatiques dépassés par un build réussi plus récent sont
refusés avant migration. Le manuel conserve la sélection d'un ancien build
admissible. Le jeton éphémère existant authentifie les lectures des deux dépôts
BodyVision attendus pour éviter le quota anonyme, sans permission supplémentaire.
Il n'est transmis à aucun autre dépôt. Le délai de livraison de
30 minutes laisse le temps aux attentes migration/rollout/rollback.

## Validation

- 34 tests Python locaux réussis (API/Docker/kubectl/HTTP simulés).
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
Aucune nouvelle publication d'image ni preuve GKE complète pour cette version.
Le run post-fusion #10 prouve déjà `workflow_run` + téléchargement ; il échoue
sur le cluster absent. La preuve migration/rollout/HTTP du nouveau SHA et la
fermeture de session sont autorisées dans le périmètre dev après revue et fusion
explicitement autorisée, avec plans présentés avant application. Le rollback SQL
n'est jamais automatique ; les migrations doivent rester compatibles.

SCRUM-48 reste ouvert pour Ingestion, Analytique-API et Analytique-worker.
Le commentaire Jira et le découpage proposés sont dans la documentation ;
aucun nouveau ticket ni commentaire n'est créé par cette PR.
