# Terraform — local (minikube) — OPTIONAL

Same result as `terraform/local` (kind) but uses **minikube**. Terraform calls
the minikube CLI to start a cluster, build the API image into it, and apply
`overlays/local` (API + Postgres + Qdrant + MinIO + Prometheus + Grafana + Ollama).

```powershell
cd terraform/local-minikube
terraform init
terraform apply                       # minikube start + build + deploy
kubectl --context hr-hub -n hr-hub port-forward svc/hr-hub-api 8000:80
terraform destroy                     # minikube delete
```
Prereqs: Docker, minikube, kubectl. No cloud account, no credentials.

Tip: a community provider (`scott-the-programmer/minikube`) can model the
cluster as a real Terraform resource instead of this local-exec wrapper; the
wrapper is used here to avoid an extra provider dependency.
