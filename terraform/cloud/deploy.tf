# Layer 10 — deploy the workloads onto the provisioned cluster (cloud overlay).
# Single `terraform apply` => cluster + full app stack (incl. vLLM on GPU).

resource "local_sensitive_file" "kubeconfig" {
  content         = scaleway_k8s_cluster.hr_hub.kubeconfig[0].config_file
  filename        = "${path.module}/.kubeconfig"
  file_permission = "0600"
}

resource "null_resource" "wait_cluster" {
  depends_on = [scaleway_k8s_pool.cpu, scaleway_k8s_pool.gpu]
  triggers   = { cluster = scaleway_k8s_cluster.hr_hub.id }
  provisioner "local-exec" {
    environment = { KUBECONFIG = local_sensitive_file.kubeconfig.filename }
    command     = "kubectl wait --for=condition=Ready nodes --all --timeout=600s"
  }
}

# Prepare GPU nodes for vLLM (device plugin + scheduling label).
resource "null_resource" "prep_gpu" {
  count      = var.enable_vllm ? 1 : 0
  depends_on = [null_resource.wait_cluster]
  provisioner "local-exec" {
    environment = { KUBECONFIG = local_sensitive_file.kubeconfig.filename }
    command     = <<-EOT
      set -euo pipefail
      kubectl apply -f https://raw.githubusercontent.com/NVIDIA/k8s-device-plugin/v0.15.0/deployments/static/nvidia-device-plugin.yml || true
      kubectl label nodes -l k8s.scaleway.com/pool-name=${scaleway_k8s_pool.gpu[0].name} gpu=true --overwrite
    EOT
  }
}

# Deploy the cloud overlay (base + vLLM + ingress + hpa).
resource "null_resource" "deploy_app" {
  depends_on = [null_resource.wait_cluster, null_resource.prep_gpu]
  triggers = {
    manifests = sha1(join("", [for f in concat(
      tolist(fileset("${path.module}/../../k8s/base", "*.yaml")),
      [for g in fileset("${path.module}/../../k8s/overlays/cloud", "*.yaml") : "cloud/${g}"]
    ) : f]))
    image = var.api_image
  }
  provisioner "local-exec" {
    environment = { KUBECONFIG = local_sensitive_file.kubeconfig.filename }
    command     = <<-EOT
      set -euo pipefail
      kubectl apply -k ${path.module}/../../k8s/overlays/cloud
      kubectl -n hr-hub set image deployment/hr-hub-api api=${var.api_image}
      kubectl -n hr-hub rollout status deployment/hr-hub-api --timeout=300s
    EOT
  }
}
