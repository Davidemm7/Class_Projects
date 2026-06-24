# Terraform — local (kind) — OPTIONAL

Provisions a local **kind** Kubernetes cluster and deploys `overlays/local`
(API + Postgres + Qdrant + MinIO + Prometheus + Grafana + Ollama). Use this if
you want Terraform to drive local too; otherwise a plain `kubectl apply -k k8s/overlays/local` is simpler.

Prerequisites: Docker, `kind`, `kubectl`, `terraform`.
```powershell
cd terraform/local
terraform init
terraform apply
kubectl --context kind-hr-hub -n hr-hub port-forward svc/hr-hub-api 8000:80
```
No cloud account or credentials needed.
