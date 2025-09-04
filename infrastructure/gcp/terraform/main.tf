terraform {
  required_version = ">= 1.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
    google-beta = {
      source  = "hashicorp/google-beta"
      version = "~> 5.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

provider "google-beta" {
  project = var.project_id
  region  = var.region
}

# Variables
variable "project_id" {
  description = "GCP Project ID"
  type        = string
}

variable "region" {
  description = "GCP Region"
  type        = string
  default     = "us-central1"
}

variable "environment" {
  description = "Environment (dev, staging, prod)"
  type        = string
  default     = "dev"
}

# Enable required APIs
resource "google_project_service" "required_apis" {
  for_each = toset([
    "compute.googleapis.com",
    "container.googleapis.com",
    "alloydb.googleapis.com",
    "aiplatform.googleapis.com",
    "storage.googleapis.com",
    "secretmanager.googleapis.com",
    "cloudkms.googleapis.com",
    "pubsub.googleapis.com",
    "bigquery.googleapis.com",
    "cloudsql.googleapis.com",
    "monitoring.googleapis.com",
    "logging.googleapis.com",
    "cloudtrace.googleapis.com"
  ])

  service = each.value
  project = var.project_id

  disable_dependent_services = true
}

# VPC Network
resource "google_compute_network" "quantum_vpc" {
  name                    = "quantum-platform-vpc"
  auto_create_subnetworks = false
  mtu                     = 1460

  depends_on = [google_project_service.required_apis]
}

# Subnets
resource "google_compute_subnetwork" "quantum_subnet" {
  name          = "quantum-platform-subnet"
  ip_cidr_range = "10.0.0.0/16"
  region        = var.region
  network       = google_compute_network.quantum_vpc.id

  secondary_ip_range {
    range_name    = "gke-pods"
    ip_cidr_range = "10.1.0.0/16"
  }

  secondary_ip_range {
    range_name    = "gke-services"
    ip_cidr_range = "10.2.0.0/16"
  }

  private_ip_google_access = true
}

# Cloud NAT for private instances
resource "google_compute_router" "quantum_router" {
  name    = "quantum-platform-router"
  region  = var.region
  network = google_compute_network.quantum_vpc.id
}

resource "google_compute_router_nat" "quantum_nat" {
  name                               = "quantum-platform-nat"
  router                             = google_compute_router.quantum_router.name
  region                             = var.region
  nat_ip_allocate_option             = "AUTO_ONLY"
  source_subnetwork_ip_ranges_to_nat = "ALL_SUBNETWORKS_ALL_IP_RANGES"

  log_config {
    enable = true
    filter = "ERRORS_ONLY"
  }
}

# GKE Cluster
resource "google_container_cluster" "quantum_gke" {
  name     = "quantum-platform-gke"
  location = var.region

  remove_default_node_pool = true
  initial_node_count       = 1

  network    = google_compute_network.quantum_vpc.name
  subnetwork = google_compute_subnetwork.quantum_subnet.name

  ip_allocation_policy {
    cluster_secondary_range_name  = "gke-pods"
    services_secondary_range_name = "gke-services"
  }

  private_cluster_config {
    enable_private_nodes    = true
    enable_private_endpoint = false
    master_ipv4_cidr_block  = "172.16.0.0/28"
  }

  master_auth {
    client_certificate_config {
      issue_client_certificate = false
    }
  }

  workload_identity_config {
    workload_pool = "${var.project_id}.svc.id.goog"
  }

  addons_config {
    http_load_balancing {
      disabled = false
    }
    horizontal_pod_autoscaling {
      disabled = false
    }
    network_policy_config {
      disabled = false
    }
  }

  network_policy {
    enabled = true
  }

  depends_on = [google_project_service.required_apis]
}

# GKE Node Pool
resource "google_container_node_pool" "quantum_nodes" {
  name       = "quantum-platform-nodes"
  location   = var.region
  cluster    = google_container_cluster.quantum_gke.name
  node_count = 2

  node_config {
    preemptible  = var.environment != "prod"
    machine_type = var.environment == "prod" ? "e2-standard-4" : "e2-standard-2"

    service_account = google_service_account.gke_service_account.email
    oauth_scopes = [
      "https://www.googleapis.com/auth/cloud-platform"
    ]

    labels = {
      environment = var.environment
      platform    = "quantum-financial"
    }

    tags = ["quantum-platform", "gke-node"]

    workload_metadata_config {
      mode = "GKE_METADATA"
    }
  }

  autoscaling {
    min_node_count = 1
    max_node_count = 10
  }

  management {
    auto_repair  = true
    auto_upgrade = true
  }
}

# Service Account for GKE
resource "google_service_account" "gke_service_account" {
  account_id   = "quantum-gke-sa"
  display_name = "Quantum Platform GKE Service Account"
}

resource "google_project_iam_member" "gke_service_account_roles" {
  for_each = toset([
    "roles/logging.logWriter",
    "roles/monitoring.metricWriter",
    "roles/monitoring.viewer",
    "roles/stackdriver.resourceMetadata.writer"
  ])

  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.gke_service_account.email}"
}

# AlloyDB Cluster
resource "google_alloydb_cluster" "quantum_alloydb" {
  cluster_id = "quantum-platform-alloydb"
  location   = var.region
  network    = google_compute_network.quantum_vpc.id

  initial_user {
    user     = "quantum_admin"
    password = random_password.alloydb_password.result
  }

  automated_backup_policy {
    location      = var.region
    backup_window = "23:00-01:00"
    enabled       = true

    weekly_schedule {
      days_of_week = ["MONDAY", "WEDNESDAY", "FRIDAY"]
      start_times {
        hours   = 23
        minutes = 0
      }
    }

    quantity_based_retention {
      count = 7
    }
  }

  depends_on = [google_project_service.required_apis]
}

resource "google_alloydb_instance" "quantum_alloydb_primary" {
  cluster       = google_alloydb_cluster.quantum_alloydb.name
  instance_id   = "quantum-primary"
  instance_type = "PRIMARY"

  machine_config {
    cpu_count = var.environment == "prod" ? 4 : 2
  }

  depends_on = [google_alloydb_cluster.quantum_alloydb]
}

resource "random_password" "alloydb_password" {
  length  = 16
  special = true
}

# Store AlloyDB password in Secret Manager
resource "google_secret_manager_secret" "alloydb_password" {
  secret_id = "alloydb-password"

  replication {
    auto {}
  }

  depends_on = [google_project_service.required_apis]
}

resource "google_secret_manager_secret_version" "alloydb_password" {
  secret      = google_secret_manager_secret.alloydb_password.id
  secret_data = random_password.alloydb_password.result
}

# Cloud Storage Buckets
resource "google_storage_bucket" "quantum_documents" {
  name          = "${var.project_id}-quantum-documents"
  location      = var.region
  force_destroy = var.environment != "prod"

  uniform_bucket_level_access = true

  versioning {
    enabled = true
  }

  lifecycle_rule {
    condition {
      age = 90
    }
    action {
      type = "Delete"
    }
  }

  encryption {
    default_kms_key_name = google_kms_crypto_key.quantum_storage_key.id
  }

  depends_on = [google_project_service.required_apis]
}

resource "google_storage_bucket" "quantum_models" {
  name          = "${var.project_id}-quantum-models"
  location      = var.region
  force_destroy = var.environment != "prod"

  uniform_bucket_level_access = true

  versioning {
    enabled = true
  }

  depends_on = [google_project_service.required_apis]
}

# KMS for encryption
resource "google_kms_key_ring" "quantum_keyring" {
  name     = "quantum-platform-keyring"
  location = var.region

  depends_on = [google_project_service.required_apis]
}

resource "google_kms_crypto_key" "quantum_storage_key" {
  name     = "quantum-storage-key"
  key_ring = google_kms_key_ring.quantum_keyring.id

  rotation_period = "7776000s" # 90 days

  lifecycle {
    prevent_destroy = true
  }
}

resource "google_kms_crypto_key" "quantum_pii_key" {
  name     = "quantum-pii-tokenization-key"
  key_ring = google_kms_key_ring.quantum_keyring.id

  rotation_period = "7776000s" # 90 days

  lifecycle {
    prevent_destroy = true
  }
}

# BigQuery Dataset
resource "google_bigquery_dataset" "quantum_analytics" {
  dataset_id  = "quantum_analytics"
  location    = var.region
  description = "Quantum Platform Analytics Dataset"

  default_encryption_configuration {
    kms_key_name = google_kms_crypto_key.quantum_storage_key.id
  }

  access {
    role          = "OWNER"
    user_by_email = google_service_account.quantum_analytics_sa.email
  }

  depends_on = [google_project_service.required_apis]
}

# Service Account for Analytics
resource "google_service_account" "quantum_analytics_sa" {
  account_id   = "quantum-analytics-sa"
  display_name = "Quantum Platform Analytics Service Account"
}

resource "google_project_iam_member" "analytics_sa_roles" {
  for_each = toset([
    "roles/bigquery.dataEditor",
    "roles/bigquery.jobUser",
    "roles/storage.objectViewer"
  ])

  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.quantum_analytics_sa.email}"
}

# Pub/Sub Topics
resource "google_pubsub_topic" "application_events" {
  name = "application-events"

  message_retention_duration = "604800s" # 7 days

  depends_on = [google_project_service.required_apis]
}

resource "google_pubsub_topic" "kyc_events" {
  name = "kyc-events"

  message_retention_duration = "604800s" # 7 days

  depends_on = [google_project_service.required_apis]
}

resource "google_pubsub_topic" "fraud_events" {
  name = "fraud-events"

  message_retention_duration = "604800s" # 7 days

  depends_on = [google_project_service.required_apis]
}

# Pub/Sub Subscriptions
resource "google_pubsub_subscription" "application_events_sub" {
  name  = "application-events-subscription"
  topic = google_pubsub_topic.application_events.name

  ack_deadline_seconds = 20

  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "600s"
  }

  dead_letter_policy {
    dead_letter_topic     = google_pubsub_topic.dead_letter.id
    max_delivery_attempts = 5
  }
}

resource "google_pubsub_topic" "dead_letter" {
  name = "dead-letter-topic"

  depends_on = [google_project_service.required_apis]
}

# Firewall Rules
resource "google_compute_firewall" "allow_internal" {
  name    = "quantum-allow-internal"
  network = google_compute_network.quantum_vpc.name

  allow {
    protocol = "tcp"
    ports    = ["0-65535"]
  }

  allow {
    protocol = "udp"
    ports    = ["0-65535"]
  }

  allow {
    protocol = "icmp"
  }

  source_ranges = ["10.0.0.0/16", "10.1.0.0/16", "10.2.0.0/16"]
}

resource "google_compute_firewall" "allow_ssh" {
  name    = "quantum-allow-ssh"
  network = google_compute_network.quantum_vpc.name

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }

  source_ranges = ["35.235.240.0/20"] # Google Cloud IAP
  target_tags   = ["quantum-platform"]
}

# Outputs
output "gke_cluster_name" {
  value = google_container_cluster.quantum_gke.name
}

output "gke_cluster_endpoint" {
  value = google_container_cluster.quantum_gke.endpoint
}

output "alloydb_cluster_name" {
  value = google_alloydb_cluster.quantum_alloydb.name
}

output "storage_bucket_documents" {
  value = google_storage_bucket.quantum_documents.name
}

output "storage_bucket_models" {
  value = google_storage_bucket.quantum_models.name
}

output "bigquery_dataset" {
  value = google_bigquery_dataset.quantum_analytics.dataset_id
}

output "kms_keyring" {
  value = google_kms_key_ring.quantum_keyring.name
}

output "pii_encryption_key" {
  value = google_kms_crypto_key.quantum_pii_key.name
}
