# Kubernetes deployment — local first, cloud later

Structured as a kustomize **base** plus two **overlays**, so the same app
deploys locally today and to the cloud later by switching one path.

```
k8s/
  base/                 # shared: namespace, config, postgres, qdrant, minio,
                        #         api, and monitoring (Prometheus + Grafana)
  overlays/local/       # + Ollama (local CPU LLM), dev secret, local image
  overlays/cloud/       # + vLLM (GPU), ingress, HPA, prod config + secret
```
You always apply an overlay, never `base/` directly (the base has no secret).

## Local (minikube / kind / k3s) — everything in-cluster, no cloud
```powershell
docker build -t hr-hub:local .                            # from the repo root
kind load docker-image hr-hub:local --name hr-hub         # make the image visible to kind
kubectl apply -k k8s/overlays/local
kubectl -n hr-hub get pods                                # wait for Ready (Ollama pulls a model on first start)

# access (separate terminals)
kubectl -n hr-hub port-forward svc/hr-hub-api 8000:80     # http://localhost:8000
kubectl -n hr-hub port-forward svc/grafana    3000:3000   # http://localhost:3000 (admin/admin)
kubectl -n hr-hub port-forward svc/prometheus 9090:9090   # http://localhost:9090
```
On kind, build then `kind load docker-image hr-hub:local --name hr-hub`. (minikube users build the image into the cluster's own Docker instead of loading it.)

**What runs locally:** API, PostgreSQL, Qdrant, MinIO, Prometheus, Grafana, and
**Ollama** serving `qwen2.5:1.5b` over an OpenAI-compatible API — so generated
answers are real, on CPU, with no GPU and no cloud.

## Monitoring
Prometheus scrapes the API's `/metrics` every 15s; Grafana auto-provisions a
Prometheus datasource. Open Grafana → Explore → query `shh_requests_total` or
`shh_escalations_total`. Both are deployed by the **base**, so local and cloud
both get monitoring.

## Cloud (later) — one command switch
Either apply the cloud overlay against any managed cluster:
```powershell
kubectl apply -k k8s/overlays/cloud
```
…or use Terraform to provision the cluster **and** apply this overlay in one
shot (`terraform/`, see its README). The cloud overlay swaps Ollama for **vLLM
on GPU**, bge-m3 embeddings, an Ingress and an HPA. Nothing in the app code
changes — only the overlay.

## Notes
* Local uses `imagePullPolicy: IfNotPresent` with image `hr-hub:local`; build it
  into the cluster (minikube docker-env, or `kind load docker-image`).
* The local secret holds laptop-only values; the cloud overlay ships a
  `secret.example.yaml` placeholder to replace with a real secret manager.
