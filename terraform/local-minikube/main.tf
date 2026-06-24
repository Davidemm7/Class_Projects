# OPTIONAL local path using MINIKUBE instead of kind. Terraform drives the
# minikube CLI via local-exec: start the cluster, build the API image into it,
# and apply overlays/local. Equivalent to `make k8s-local`, but Terraform-managed.
# Requires: Docker, minikube, kubectl on your machine. No cloud account.

terraform {
  required_version = ">= 1.5"
  required_providers {
    null = { source = "hashicorp/null", version = "~> 3.2" }
  }
}

variable "profile" { type = string  default = "hr-hub" }
variable "cpus"    { type = string  default = "6" }
variable "memory"  { type = string  default = "10g" }

resource "null_resource" "minikube" {
  triggers = { profile = var.profile }

  # create + deploy
  provisioner "local-exec" {
    interpreter = ["powershell", "-NoProfile", "-Command"]
    command     = <<-EOT
      $ErrorActionPreference = 'Stop'
      minikube start --profile ${var.profile} --cpus=${var.cpus} --memory=${var.memory}
      minikube --profile ${var.profile} image build -t hr-hub:local ${path.module}/../..
      kubectl --context ${var.profile} apply -k ${path.module}/../../k8s/overlays/local
      kubectl --context ${var.profile} -n hr-hub rollout status deployment/hr-hub-api --timeout=300s
    EOT
  }

  # tear down on `terraform destroy`
  provisioner "local-exec" {
    when        = destroy
    interpreter = ["powershell", "-NoProfile", "-Command"]
    command     = "minikube delete --profile ${self.triggers.profile}"
  }
}

output "next_steps" {
  value = "kubectl --context ${var.profile} -n hr-hub port-forward svc/hr-hub-api 8000:80"
}
