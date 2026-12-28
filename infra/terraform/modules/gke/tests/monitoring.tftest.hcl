mock_provider "google" {
  mock_resource "google_container_cluster" {
    # Unset legacy fields resolve to empty strings in this mock. An explicit
    # legacy service name must fail the managed-config regression assertion.
    defaults = { logging_service = "", monitoring_service = "" }
  }
}

variables {
  project_id                    = "bodyvision-509616"
  region                        = "europe-west9"
  environment                   = "dev"
  cluster_name                  = "bodyvision-dev-gke"
  network_id                    = "projects/bodyvision-509616/global/networks/bodyvision-dev-vpc"
  subnetwork_id                 = "projects/bodyvision-509616/regions/europe-west9/subnetworks/bodyvision-dev-subnet"
  pods_secondary_range_name     = "pods"
  services_secondary_range_name = "services"
  master_ipv4_cidr_block        = "172.16.0.0/28"
  node_locations                = ["europe-west9-a"]
  node_service_account_email    = "nodes@bodyvision-509616.iam.gserviceaccount.com"
  master_authorized_networks    = [{ cidr_block = "203.0.113.10/32", display_name = "test" }]
}

run "managed_collection_enabled_on_private_gke" {
  command = apply
  variables { enable_managed_prometheus = true }

  assert {
    condition     = google_container_cluster.this.logging_service == "" && google_container_cluster.this.monitoring_service == ""
    error_message = "GKE refuse de mélanger les champs legacy *_service et les nouveaux *_config."
  }
  assert {
    condition     = google_container_cluster.this.monitoring_config[0].managed_prometheus[0].enabled
    error_message = "La collecte gérée Prometheus doit être activée explicitement."
  }
  assert {
    condition     = toset(google_container_cluster.this.monitoring_config[0].enable_components) == toset(["SYSTEM_COMPONENTS"])
    error_message = "Les métriques système doivent être conservées."
  }
  assert {
    condition     = toset(google_container_cluster.this.logging_config[0].enable_components) == toset(["SYSTEM_COMPONENTS", "WORKLOADS"])
    error_message = "Le passage aux nouveaux champs de monitoring doit conserver les logs système et applicatifs."
  }
  assert {
    condition     = google_container_cluster.this.private_cluster_config[0].enable_private_nodes && google_container_cluster.this.datapath_provider == "ADVANCED_DATAPATH"
    error_message = "Prometheus ne doit pas désactiver les nœuds privés ni les politiques réseau."
  }
}

run "collection_can_be_explicitly_disabled" {
  command = plan
  variables { enable_managed_prometheus = false }
  assert {
    condition     = !google_container_cluster.this.monitoring_config[0].managed_prometheus[0].enabled
    error_message = "Un utilisateur du module doit conserver le choix de désactiver la collecte."
  }
}
