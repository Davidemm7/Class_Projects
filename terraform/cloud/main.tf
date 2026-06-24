# Layer 10 — EU-sovereign platform (Scaleway). `terraform apply` provisions the
# cluster (+ GPU pool for vLLM) and then deploys the whole app stack onto it.

# Managed Kubernetes (Kapsule).
resource "scaleway_k8s_cluster" "hr_hub" {
  name                        = "hr-hub-${var.environment}"
  version                     = "1.30"
  cni                         = "cilium"
  region                      = var.region
  delete_additional_resources = true
}

# CPU pool — API, orchestrator, Postgres/Qdrant/MinIO containers, pipelines.
resource "scaleway_k8s_pool" "cpu" {
  cluster_id  = scaleway_k8s_cluster.hr_hub.id
  name        = "cpu-pool"
  node_type   = var.cpu_node_type
  size        = 2
  autoscaling = true
  min_size    = 2
  max_size    = 8
}

# GPU pool — self-hosted vLLM inference. Created only when vLLM is enabled.
resource "scaleway_k8s_pool" "gpu" {
  count       = var.enable_vllm ? 1 : 0
  cluster_id  = scaleway_k8s_cluster.hr_hub.id
  name        = "gpu-pool"
  node_type   = var.gpu_node_type
  size        = 1
  autoscaling = true
  min_size    = 0
  max_size    = 2
}

# --- Optional managed data services (instead of in-cluster containers) ---
resource "scaleway_rdb_instance" "hr_db" {
  count         = var.use_managed_data ? 1 : 0
  name          = "hr-hub-db-${var.environment}"
  node_type     = "DB-DEV-S"
  engine        = "PostgreSQL-16"
  is_ha_cluster = var.environment == "prod"
  user_name     = "hr"
  password      = var.db_password
  region        = var.region
}

resource "scaleway_object_bucket" "bronze" {
  count  = var.use_managed_data ? 1 : 0
  name   = "hr-hub-bronze-${var.environment}"
  region = var.region
}
