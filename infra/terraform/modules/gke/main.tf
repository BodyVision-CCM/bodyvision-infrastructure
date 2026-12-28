resource "google_container_cluster" "this" {
  project  = var.project_id
  name     = var.cluster_name
  location = var.region

  network    = var.network_id
  subnetwork = var.subnetwork_id

  node_locations = var.node_locations

  remove_default_node_pool = true
  initial_node_count       = 1
  deletion_protection      = var.deletion_protection

  networking_mode   = "VPC_NATIVE"
  datapath_provider = "ADVANCED_DATAPATH"

  ip_allocation_policy {
    cluster_secondary_range_name  = var.pods_secondary_range_name
    services_secondary_range_name = var.services_secondary_range_name
  }

  private_cluster_config {
    enable_private_nodes    = true
    enable_private_endpoint = false
    master_ipv4_cidr_block  = var.master_ipv4_cidr_block
  }

  control_plane_endpoints_config {
    dns_endpoint_config {
      allow_external_traffic = true
    }
  }

  master_authorized_networks_config {
    dynamic "cidr_blocks" {
      for_each = var.master_authorized_networks

      content {
        cidr_block   = cidr_blocks.value.cidr_block
        display_name = cidr_blocks.value.display_name
      }
    }
  }
  workload_identity_config {
    workload_pool = "${var.project_id}.svc.id.goog"
  }

  secret_manager_config {
    enabled = true
  }

  release_channel {
    channel = "REGULAR"
  }

  gateway_api_config {
    channel = "CHANNEL_STANDARD"
  }

  # GKE rejects mixing either legacy *_service field with either *_config.
  logging_service    = var.enable_managed_prometheus == null ? "logging.googleapis.com/kubernetes" : null
  monitoring_service = var.enable_managed_prometheus == null ? "monitoring.googleapis.com/kubernetes" : null

  dynamic "logging_config" {
    for_each = var.enable_managed_prometheus == null ? [] : [true]
    content {
      enable_components = ["SYSTEM_COMPONENTS", "WORKLOADS"]
    }
  }

  dynamic "monitoring_config" {
    for_each = var.enable_managed_prometheus == null ? [] : [var.enable_managed_prometheus]
    content {
      enable_components = ["SYSTEM_COMPONENTS"]

      managed_prometheus {
        enabled = monitoring_config.value
      }
    }
  }

  resource_labels = {
    application = "bodyvision"
    environment = var.environment
    managed_by  = "terraform"
  }
}

resource "google_container_node_pool" "primary" {
  project  = var.project_id
  name     = "bodyvision-${var.environment}-primary"
  location = var.region
  cluster  = google_container_cluster.this.name

  node_locations = var.node_locations

  # Without an initial size, GKE can create an empty autoscaled pool.
  initial_node_count = var.min_node_count

  autoscaling {
    min_node_count = var.min_node_count
    max_node_count = var.max_node_count
  }

  management {
    auto_repair  = true
    auto_upgrade = true
  }

  upgrade_settings {
    max_surge       = 1
    max_unavailable = 0
  }

  node_config {
    machine_type = var.machine_type
    disk_type    = "pd-balanced"
    disk_size_gb = var.disk_size_gb

    service_account = var.node_service_account_email

    oauth_scopes = [
      "https://www.googleapis.com/auth/cloud-platform",
    ]

    labels = {
      application = "bodyvision"
      environment = var.environment
      managed_by  = "terraform"
    }

    metadata = {
      disable-legacy-endpoints = "true"
    }

    workload_metadata_config {
      mode = "GKE_METADATA"
    }

    shielded_instance_config {
      enable_secure_boot          = true
      enable_integrity_monitoring = true
    }
  }
}
