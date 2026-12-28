# Revue initiale du plan de session SCRUM-54/56

Préparation locale sur le dépôt `bodyvision-infrastructure`, base `3d6839a`, avec
les changements SCRUM-54/56 alors non commités. Le plan ci-dessous a été généré
contre l'état GCS dev existant avant autorisation. La session a ensuite été
autorisée, exécutée et vérifiée le 27 décembre 2026 : voir le
[bilan de validation](SCRUM-54-56-validation.md). Ce document conserve la revue
initiale ; son empreinte ne désigne pas le plan de reprise corrigé ni le plan
de destruction utilisés ensuite.

## Résultat vérifié

**24 créations, 0 modification, 0 suppression**, toutes dans la racine dev.

| Groupe | Créations |
| --- | ---: |
| Cluster GKE régional et node pool | 2 |
| Comptes de service de session (SQL x3, observabilité) | 4 |
| Attributions de rôles de projet de session | 10 |
| Liaisons Workload Identity | 4 |
| Accès IAM aux trois secrets Utilisateurs existants | 3 |
| Politique Cloud Armor globale `bodyvision-dev-users-edge` | 1 |

Les 23 ressources du socle de session correspondent au périmètre dev déjà
utilisé par SCRUM-48. La 24e est la politique Cloud Armor, avec deux règles de
limitation et le refus par défaut. Le plan ne crée ni ne remplace le VPC,
PostgreSQL, le registre d'images, les valeurs de secrets ou un domaine.

Le load balancer, ses backends et son IP seront créés **en plus** par le
contrôleur GKE lorsque la Gateway sera appliquée. Ils ne sont donc pas comptés
dans les 24 ressources Terraform. La collecte gérée ajoute ses composants GKE
et le PodMonitoring devra être appliqué séparément.

## Paramètres relus

- Projet : `bodyvision-509616`, région : `europe-west9`.
- Un seul emplacement de nœud : `europe-west9-a`.
- Machine `e2-standard-2`, disque `pd-balanced` de 50 Gio.
- Node pool : min=1, max=1. Les opérations de création/remplacement du pool par
  défaut et de mise à niveau avec surge peuvent temporairement ajouter un nœud.
- Managed Prometheus activé ; métriques système conservées.
- Cloud Armor activé : auth 30/min/IP, users 300/min/IP ; dépassement 429.
- Pas de DNS ni de certificat achetés/provisionnés par ce plan.

Variables de session non versionnées :
`infra/terraform/environments/dev/scrum54-56-session.tfvars.json`.

Plan binaire non versionné :
`infra/terraform/environments/dev/scrum54-56.tfplan`.

SHA-256 du plan relu :

```text
7185D72C4D0022F06C95878D28B6EBA1CF117E67DD2B9ABB215B1EDFFEFDEFD9
```

Le plan et le fichier de variables sont exclus par `.gitignore`. Ne pas publier
le JSON complet du plan ou ses états : ils peuvent contenir des informations
non destinées au dépôt. Le plan devra être régénéré et relu si le state ou la
configuration change avant la session ; un accord sur ce résumé n'autorise pas
l'application d'un plan différent sans nouvelle revue du diff.

## Contrôles déjà exécutés

- 44 tests Python réussis, dont 7 sur les frontières Gateway/collecte.
- 5 tests Terraform réussis avec fournisseur simulé, sans ressource GCP créée.
- `terraform validate` réussi pour dev et prod, qui utilisent le module GKE.
- Format Terraform, YAML du workflow, `git diff --check` : réussis.
- Rendus Kustomize Gateway, PodMonitoring et bootstrap : réussis.
- Rendu Gateway paramétré : JSON valide, cinq ressources attendues.
- Plan réel dev : uniquement les 24 créations indiquées ci-dessus.

## Suite nécessaire pour accepter les tickets

Autoriser la session sur GCP et son coût, vérifier l'état SQL et le plan
persistent, puis démarrer dev. Déployer l'image Utilisateurs déjà validée,
collecter une métrique via PromQL, et tester les routes permises/refusées, HTTPS
et le rate-limiting sur un nom/certificat de preuve. Le domaine réel peut être
choisi plus tard ; une preuve locale avec `.invalid` évite l'achat.

Les preuves GKE, CRD côté serveur, réponses HTTP, 429 Cloud Armor et scrape
effectif ont été obtenues pendant la session. Le suivi de fermeture et le statut
de revue sont consignés dans le bilan ; la liste ci-dessus correspond à l'état
des contrôles au moment de la préparation initiale.

Voir la [procédure détaillée, les prix et le retrait](SCRUM-54-56.md).
