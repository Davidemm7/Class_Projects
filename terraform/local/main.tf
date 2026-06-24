# OPTIONAL — use Terraform to spin up a LOCAL cluster too (kind) and deploy the
# local overlay. Lets you drive both local and cloud from Terraform if you want
# one consistent workflow. Requires Docker + kind + kubectl on your machine.
# (The simplest local path remains `make k8s-local`; this is for parity.)

terraform {
  required_version = ">= 1.5"
  required_providers {
    kind = { source = "tehcyx/kind", version = "~> 0.5" }
    null = { source = "hashicorp/null", version = "~> 3.2" }
  }
}

provider "kind" {}

resource "kind_cluster" "local" {
  name           = "hr-hub"
  wait_for_ready = true
}

resource "null_resource" "deploy_local" {
  depends_on = [kind_cluster.local]
  triggers   = { always = timestamp() }
  provisioner "local-exec" {
    interpreter = ["powershell", "-NoProfile", "-Command"]
    command     = <<-EOT
      $ErrorActionPreference = 'Stop'
      docker build -t hr-hub:local ${path.module}/../..
      kind load docker-image hr-hub:local --name hr-hub
      kubectl --context kind-hr-hub apply -k ${path.module}/../../k8s/overlays/local
      Write-Host 'Waiting for hr-hub-api to become ready (no time limit - press Ctrl-C to stop)...'
      while ($true) {
        $ready = (kubectl --context kind-hr-hub -n hr-hub get deployment hr-hub-api -o jsonpath='{.status.readyReplicas}' 2>$null)
        if ($ready -and [int]$ready -ge 1) { Write-Host 'hr-hub-api is ready.'; break }
        Start-Sleep -Seconds 5
      }
      if ('${var.wait_for_models}' -eq 'true') {
        Write-Host 'wait_for_models=true: waiting for ollama-fast and ollama-strong...'
        foreach ($dep in @('ollama-fast','ollama-strong')) {
          while ($true) {
            $om = (kubectl --context kind-hr-hub -n hr-hub get deployment $dep -o jsonpath='{.status.readyReplicas}' 2>$null)
            if ($om -and [int]$om -ge 1) { Write-Host "$dep is ready."; break }
            Start-Sleep -Seconds 10
          }
        }
      }
    EOT
  }
}

output "next_steps" {
  value = "kubectl --context kind-hr-hub -n hr-hub port-forward svc/hr-hub-api 8000:80"
}
