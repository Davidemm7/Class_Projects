# Terraform — provision EU infrastructure AND deploy the app (incl. vLLM)

A single `terraform apply` will:
1. Create a managed Kubernetes cluster (Scaleway Kapsule) with a CPU pool and,
   when `enable_vllm = true` (default), a **GPU pool**.
2. Deploy the full stack onto it via `kubectl apply -k ../k8s`:
   namespace, config/secret, **Postgres**, **Qdrant**, **MinIO**, and the **API**.
3. Install the NVIDIA device plugin, label the GPU nodes, and deploy **vLLM**
   (Mistral/Qwen) so generation runs on EU-hosted GPUs.

```
terraform/  -> platform + deploy orchestration (this folder)
../k8s/      -> the manifests it applies
```

## Prerequisites
* `terraform >= 1.5`, `kubectl` on your PATH.
* Scaleway credentials: `$env:SCW_ACCESS_KEY="…"; $env:SCW_SECRET_KEY="…"; $env:SCW_DEFAULT_PROJECT_ID="…"`
* The API image built and pushed to a registry the cluster can pull:
  ```powershell
  docker build -t <registry>/hr-hub:1.0.0 ..
  docker push   <registry>/hr-hub:1.0.0
  ```
  For real `bge-m3` embeddings, build with the optional deps too
  (`pip install -r requirements-optional.txt` inside the image); otherwise the
  app gracefully falls back to hashing embeddings.

## Run
```powershell
cd terraform/cloud
terraform init
terraform apply -var="api_image=<registry>/hr-hub:1.0.0"
$env:KUBECONFIG = (terraform output -raw kubeconfig_path)
kubectl -n hr-hub get pods
kubectl -n hr-hub port-forward svc/hr-hub-api 80:80   # then open http://localhost
```

## Toggles
| Variable | Default | Effect |
|---|---|---|
| `enable_vllm` | `true` | provision GPU pool + deploy vLLM (costs GPU hours) |
| `gpu_node_type` | `RENDER-S` | Scaleway GPU instance type |
| `use_managed_data` | `false` | use managed Postgres + object bucket instead of in-cluster containers |
| `api_image` | placeholder | your pushed API image |

Disable GPU/vLLM (and use the offline answerer) with:
```powershell
terraform apply -var="enable_vllm=false"
```
When `enable_vllm=false`, also unset `SHH_LLM_BASE_URL` in `k8s/configmap.yaml`
so the API uses the built-in fallback instead of trying to reach vLLM.

## Cost & sovereignty notes
* The GPU pool incurs real cost; scale it to 0 (`min_size=0`) when idle.
* All resources are created in an EU region (`fr-par`); no employee data or
  inference leaves the EU.
* `secret.example.yaml` is a placeholder — use sealed-secrets / SOPS / a cloud
  secret manager in production.
