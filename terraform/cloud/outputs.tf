output "cluster_id"     { value = scaleway_k8s_cluster.hr_hub.id }
output "kubeconfig_path" {
  value       = local_sensitive_file.kubeconfig.filename
  description = "Use: export KUBECONFIG=$(terraform output -raw kubeconfig_path)"
}
output "vllm_enabled"   { value = var.enable_vllm }
output "managed_db_endpoint" {
  value = var.use_managed_data ? scaleway_rdb_instance.hr_db[0].endpoint_ip : "in-cluster postgres (k8s/postgres.yaml)"
}
output "bronze_bucket" {
  value = var.use_managed_data ? scaleway_object_bucket.bronze[0].name : "in-cluster minio (k8s/minio.yaml)"
}
