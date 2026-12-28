data "terraform_remote_state" "persistent" {
  backend = "gcs"
  config = {
    bucket = "${var.project_id}-bodyvision-tfstate"
    prefix = "environments/persistent"
  }

  lifecycle {
    postcondition {
      condition = (
        self.outputs.project_id == var.project_id &&
        self.outputs.region == var.region &&
        self.outputs.environment == var.environment
      )
      error_message = "Le state persistent doit correspondre au projet, à la région et à l'environnement dev."
    }
  }
}

locals {
  persistent_network = data.terraform_remote_state.persistent.outputs
}

module "iam" {
  source = "../../modules/iam"

  project_id                      = var.project_id
  environment                     = var.environment
  gke_nodes_service_account_email = data.terraform_remote_state.persistent.outputs.gke_nodes_service_account_email
}

module "gke" {
  source = "../../modules/gke"

  project_id  = var.project_id
  region      = var.region
  environment = var.environment

  cluster_name = "bodyvision-${var.environment}-gke"

  network_id                    = local.persistent_network.network_id
  subnetwork_id                 = local.persistent_network.subnetwork_id
  pods_secondary_range_name     = local.persistent_network.pods_secondary_range_name
  services_secondary_range_name = local.persistent_network.services_secondary_range_name

  master_ipv4_cidr_block = var.master_ipv4_cidr_block
  node_locations         = var.node_locations

  node_service_account_email = data.terraform_remote_state.persistent.outputs.gke_nodes_service_account_email

  machine_type   = var.gke_machine_type
  disk_size_gb   = 50
  min_node_count = var.gke_min_node_count
  max_node_count = var.gke_max_node_count

  master_authorized_networks = var.master_authorized_networks

  deletion_protection = false

  enable_managed_prometheus = var.enable_managed_prometheus

  depends_on = [module.iam]
}

resource "google_service_account_iam_member" "observability_workload_identity" {
  service_account_id = module.iam.observability_service_account_name
  role               = "roles/iam.workloadIdentityUser"

  member = "serviceAccount:${module.gke.workload_identity_pool}[bodyvision/observability]"

  depends_on = [
    module.gke,
  ]
}
