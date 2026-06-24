# Deployment Verification Checklist

A one-pass, end-to-end check that the stack actually runs. Run these in order.
For each step the "✓ healthy" line tells you what a good result looks like; if you
don't see it, stop and fix that step before moving on. Commands are PowerShell
(Windows). Context = `kind-hr-hub`, namespace = `hr-hub`.

> Static cross-check already passed: env keys, ports (container 8000 → svc 80),
> image override (registry.example.eu/hr-hub → hr-hub:local), and `/healthz`
> `/readyz` probes all match the app. This checklist verifies the *runtime*.

---

## 0. Prerequisites
```powershell
docker version            # ✓ Docker Desktop running (WSL2)
kind version              # ✓ kind installed
kubectl version --client  # ✓ kubectl installed
```

## 1. Build the image (downloads the embedding model the first time)
```powershell
docker build -t hr-hub:local .
```
✓ healthy: ends with `naming to docker.io/library/hr-hub:local`. First build is
slower because it bakes `BAAI/bge-small-en-v1.5` (~130 MB). If offline, the build
still succeeds (the model line is non-fatal) and the app falls back to hashing.

## 2. Create the cluster (skip if it already exists)
```powershell
kind get clusters                                   # is hr-hub already there?
kind create cluster --name hr-hub                   # only if not
```
✓ healthy: `kubectl config current-context` shows `kind-hr-hub`.

## 3. Load the image into kind (kind can't see your local Docker images otherwise)
```powershell
kind load docker-image hr-hub:local --name hr-hub
```
✓ healthy: `Image: "hr-hub:local" with ID ... loaded`.

## 4. Apply the manifests
```powershell
kubectl --context kind-hr-hub apply -k k8s\overlays\local
```
✓ healthy: a list of `created`/`configured` resources, no errors.

## 5. Wait for pods to be Ready (this takes a while on first boot)
```powershell
kubectl --context kind-hr-hub -n hr-hub get pods -w
```
✓ healthy: every pod reaches `Running` and `READY 1/1`. Expected pods:
`hr-hub-api`, `postgres`, `qdrant`, `ollama-fast`, `ollama-strong`,
`prometheus`, `grafana`, (and `minio` if enabled).
- `ollama-fast` (Qwen) goes Ready quickly; `ollama-strong` (Mistral ~4 GB) is
  slowest — it pulls the model on first start. Be patient or press Ctrl+C to stop
  watching (pods keep starting).
- If `hr-hub-api` is stuck `0/1`: `kubectl ... logs deploy/hr-hub-api` and look
  for `Uvicorn running on http://0.0.0.0:8000` and `embeddings backend=...`.
- If anything is `OOMKilled` (`kubectl ... describe pod <name>`): the laptop node
  is out of RAM — see "Memory" below.

## 6. Port-forward and open the UI
```powershell
kubectl --context kind-hr-hub -n hr-hub port-forward svc/hr-hub-api 8000:80
```
Then open http://localhost:8000/ui/signin.html  (hard-refresh: Ctrl+F5)
✓ healthy: sign-in page loads. Log in as `hr` / `hr123`.
- "connection refused inside namespace" → the API isn't listening yet (step 5
  not finished). Wait, then re-run the port-forward.

## 7. Confirm embeddings are REAL (not the hashing fallback)
```powershell
kubectl --context kind-hr-hub -n hr-hub exec deploy/hr-hub-api -- python scripts/check_embeddings.py
```
✓ healthy: prints `backend: FastEmbedEmbeddings  dim=384` and in-scope scores
clearly above out-of-scope ones. If it says `HashingEmbeddings`, the model didn't
download — the app still works but the scope gate is weaker.

## 8. Smoke-test the core flows in the UI
- Type `hello` → ✓ short reply "Hello! How can I assist you today?" (route: smalltalk).
- Ask `How much parental leave do I get?` → ✓ grounded answer + citation chips;
  hover a chip → ✓ tooltip with document · version · score.
- Ask `What is the capital of France?` → ✓ polite out-of-scope refusal.
- (as `hr`) upload a small `.txt` → ✓ "✓ Ingested … N chunks".

## 9. Verify background ingestion with the big PDF
- Upload the 62-page PDF. ✓ healthy: status switches to "Processing
  (extracting/embedding)…" immediately (no hang), then "✓ Ingested … N chunks"
  after a while. Watch it server-side:
```powershell
kubectl --context kind-hr-hub -n hr-hub logs deploy/hr-hub-api -f
```
  ✓ you see the request return fast, then embedding work continue in the
  background until done.

---

## Terraform alternative to steps 2–4
```powershell
cd terraform\local
terraform init
terraform validate          # ✓ "Success! The configuration is valid."
terraform apply             # builds image, loads into kind, applies manifests
# optional: terraform apply -var wait_for_models=true   (also waits for Ollama)
```
Note: `terraform validate` is an OFFLINE syntax check — it passes regardless of
whether the cluster is up. Only `apply` actually provisions. If apply errors with
"could not locate control plane nodes" from stale state:
`terraform state rm kind_cluster.local` then `terraform apply` again.

## Memory (the most likely real-world failure on a laptop)
Two models pinned in RAM (`OLLAMA_KEEP_ALIVE=-1`: ~2 GB Qwen + ~5–6 GB Mistral)
plus the API + fastembed can exhaust a small node and cause `OOMKilled` pods or
dropped connections. If that happens:
- Give Docker Desktop more memory (Settings → Resources), or
- Change `OLLAMA_KEEP_ALIVE` from `-1` to `30m` in `k8s/overlays/local/ollama.yaml`
  so models aren't pinned forever.

## What "tested" honestly means
Automated: 18 pytest tests + the app logic (routing, ingest, RBAC) run in CI/dev.
This checklist is the runtime/infra verification that must be done on a machine
with Docker + kind; it is not covered by the automated tests.
