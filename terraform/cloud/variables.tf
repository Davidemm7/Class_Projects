variable "environment"   { type = string  default = "staging" }
variable "region"        { type = string  default = "fr-par" }
variable "zone"          { type = string  default = "fr-par-1" }
variable "cpu_node_type" { type = string  default = "DEV1-L" }

# vLLM (GPU). Enabled by default. Provisions a GPU pool and deploys vLLM.
variable "enable_vllm"   { type = bool    default = true }
variable "gpu_node_type" { type = string  default = "L4-1-24G" }   # Scaleway L4 24GB (good for 7B inference)

# Container image for the API (build + push first; see README).
variable "api_image"     { type = string  default = "registry.example.eu/hr-hub:1.0.0" }

# Use managed Postgres + object storage instead of in-cluster containers.
# When false (default) the app uses the StatefulSets in k8s/.
variable "use_managed_data" { type = bool default = false }
variable "db_password"      { type = string  default = ""  sensitive = true }
