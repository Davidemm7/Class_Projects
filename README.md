# Smart HR & Onboarding Hub

A private, **EU-sovereign, bilingual (EN/PL) RAG assistant** for HR policy Q&A and
onboarding. This repository is the **reference implementation of the 10-layer
High-Level Design**: every layer maps to real, running code (see
[`docs/LAYER_MAP.md`](docs/LAYER_MAP.md)).

It is built to **run end-to-end on a laptop with no GPU and no external
services** — and to switch to the full production stack (vLLM, Qdrant,
PostgreSQL, MinIO, OIDC) by setting environment variables only.

## Why it runs anywhere
Every external dependency has a transparent in-process fallback:

| Concern | Production backend | Offline fallback (default) |
|---|---|---|
| LLM generation (L6) | vLLM serving Mistral/Qwen (OpenAI-compatible) | deterministic **grounded extractive** answerer |
| Embeddings (L6) | BAAI/**bge-m3** (sentence-transformers) | deterministic **hashing** embeddings |
| Vector store (L8) | **Qdrant** | in-memory cosine index |
| Object store (L8) | **MinIO**/S3 | local filesystem |
| Records DB (L7) | **PostgreSQL** | SQLite file |
| Auth (L9) | **OIDC** (RS256/JWKS) | signed local dev tokens |
| Orchestration (L5) | **LangGraph** StateGraph | equivalent plain-Python graph |

The fallbacks honour the same contracts (grounded + cited answers, RBAC,
audit, lineage), so the behaviour you see offline matches production.

## Quickstart — zero dependencies
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000   # http://localhost:8000  (DB seeded automatically)
```
Open **http://localhost:8000**, click **Sign in (SSO)**, and ask:
* *"How much parental leave do I get?"* → grounded, **cited** policy answer
* *"How many leave days do I have left?"* → **NL-to-SQL** record lookup (16 remain)
* *"Ile dni urlopu mam jeszcze?"* → answered in **Polish**
* *"I'd like to report harassment"* → **escalated** to a human (human-in-the-loop)

Or start the server directly:
```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000   # start server (Ctrl+C to stop)
```
(`scripts/smoke.sh` is a bash helper for WSL / Git Bash users.)

## Run on local Kubernetes (everything in-cluster, no cloud)

Pick one local cluster: **kind** or **minikube**. Install the tools first if needed:
```powershell
winget install -e --id Kubernetes.kubectl     # kubectl (needed for both)
winget install -e --id Kubernetes.kind        # kind     (or: choco install kind)
winget install -e --id Kubernetes.minikube    # minikube (or: choco install minikube)
```
No winget? Direct-download kind:
```powershell
curl.exe -Lo kind.exe https://kind.sigs.k8s.io/dl/v0.23.0/kind-windows-amd64
# then move kind.exe to a folder on your PATH
```

### Method 1 — kind
```powershell
kind delete cluster --name hr-hub          # clean start (safe even if it doesn't exist)
kind create cluster --name hr-hub
docker build -t hr-hub:local .
kind load docker-image hr-hub:local --name hr-hub
kubectl --context kind-hr-hub apply -k k8s/overlays/local
kubectl --context kind-hr-hub -n hr-hub rollout status deployment/hr-hub-api --timeout=300s
kubectl --context kind-hr-hub -n hr-hub port-forward svc/hr-hub-api 8000:80     # http://localhost:8000
kubectl --context kind-hr-hub -n hr-hub port-forward svc/grafana    3000:3000   # Grafana  (admin/admin)
kubectl --context kind-hr-hub -n hr-hub port-forward svc/prometheus 9090:9090   # Prometheus
```
Restart without recreating (kind node stopped after a Docker Desktop restart — keeps data):
```powershell
docker start hr-hub-control-plane
kubectl --context kind-hr-hub -n hr-hub rollout restart deployment/hr-hub-api
kubectl --context kind-hr-hub -n hr-hub port-forward svc/hr-hub-api 8000:80
```

### Method 2 — minikube
```powershell
minikube delete                            # clean start (safe even if none)
minikube start --cpus=6 --memory=10g
docker build -t hr-hub:local .
minikube image load hr-hub:local           # make the image visible to minikube
kubectl apply -k k8s/overlays/local
kubectl -n hr-hub rollout status deployment/hr-hub-api --timeout=300s
kubectl -n hr-hub port-forward svc/hr-hub-api 8000:80     # http://localhost:8000
```
Restart without recreating (reuse the existing cluster — keeps data):
```powershell
minikube start                             # starts the existing cluster
kubectl -n hr-hub rollout restart deployment/hr-hub-api
kubectl -n hr-hub port-forward svc/hr-hub-api 8000:80
```

This runs the API, PostgreSQL, Qdrant, MinIO, Prometheus + Grafana, and a local
**Ollama** LLM (`qwen2.5:1.5b`, CPU) — real generated answers, no GPU, no cloud.
Have a local GPU and prefer vLLM? Use the override:
`$env:HF_TOKEN="…"; docker compose -f docker-compose.yml -f docker-compose.gpu.yml up`.
See [`k8s/README.md`](k8s/README.md). To move to the cloud later, apply
`k8s/overlays/cloud` (vLLM on GPU) or use `terraform/`.


## Run with Terraform (drives kind end-to-end)
Run from PowerShell. Clean run — destroys any existing Terraform-managed cluster first:
```powershell
cd terraform\local
terraform init
terraform destroy -auto-approve       # remove any existing cluster it manages (safe if none)
terraform apply
kubectl --context kind-hr-hub -n hr-hub port-forward svc/hr-hub-api 8000:80
```
**Restart without recreating** (reuse the existing cluster, keep data):
```powershell
docker start hr-hub-control-plane     # if the kind node stopped
cd terraform\local
terraform apply                       # no-op if nothing changed; reuses the cluster
kubectl --context kind-hr-hub -n hr-hub port-forward svc/hr-hub-api 8000:80
```
`terraform destroy` tears the cluster down. If `apply` errors with "could not
locate control plane nodes" (stale state after a manual delete):
`terraform state rm kind_cluster.local` then `terraform apply`.

## Quickstart — full production-like stack

**Run (clean — deletes any existing containers first, so it always works):**
```powershell
docker compose down -v         # remove existing containers + volumes (safe if none)
docker compose up --build      # api + postgres + qdrant + minio + ollama + prometheus + grafana
```

**Restart without recreating** (reuse existing containers, keep data):
```powershell
docker compose up -d           # reuses existing; rebuilds only what changed
# if they are merely stopped: docker compose start
```

The compose stack now also runs **Ollama** (local LLM), **Prometheus** and
**Grafana** (admin/admin at http://localhost:3000). Switch embeddings to bge-m3 with `SHH_EMBEDDINGS_BACKEND=bge`.

## API
| Method | Path | Capability | Purpose |
|---|---|---|---|
| POST | `/auth/dev-login` | — | mint a dev token (disabled when OIDC is set) |
| POST | `/ask` | `rag.query` | ask a question (router → RAG / NL-to-SQL / escalate) |
| POST | `/ingest` | `ingest.write` | ingest a document through the medallion pipeline |
| DELETE | `/gdpr/subject/{id}` | `gdpr.erase` | GDPR Art.17 cascade erasure |
| GET | `/healthz` `/readyz` `/metrics` | — | liveness / readiness / Prometheus |

Interactive docs at **`/docs`**.

## Configuration
All settings are environment variables prefixed `SHH_` (see `.env.example`).
Copy it to `.env` and adjust. Unset values activate the offline fallbacks.

## Tests & quality
```powershell
pytest        # 18 tests: pii, rbac, chunker, nl2sql guard, orchestrator, api
ruff check .  # lint
```

## Optional production backends
```powershell
pip install -r requirements-optional.txt   # bge-m3, qdrant, langgraph, minio, psycopg
```

## Repository layout
```
app/
  config.py logging_conf.py deps.py main.py
  api/        # L4 — FastAPI routes + schemas
  agents/     # L5 — router / rag / nl2sql / synthesis + LangGraph orchestrator
  services/   # L6/L8 — llm, embeddings, vectorstore, objectstore, retrieval, generation, records
  security/   # L9 — auth (OIDC), rbac, pii, audit
  data/       # L7 — db, models, medallion pipeline, chunker, lineage, governance, seed + samples
web/          # L2 — chat UI (HTML/CSS/JS)
k8s/ terraform/ monitoring/ docker-compose.yml Dockerfile   # L10
tests/ scripts/ docs/
```

## Note on the offline LLM fallback
The bundled fallback is **extractive and lexical** so the demo is fully
reproducible without a model server. It deliberately abstains when the
question doesn't overlap the knowledge base, but lexical matching is weaker
than the production path — attach vLLM + bge-m3 for fluent, robust answers.
