# 10-Layer HLD → Code Map

Each HLD layer maps directly to code. The right column shows how to swap the
offline fallback for the production backend (environment variables only).

## L1 — Business
* **What:** objectives, target users, value, use cases.
* **Where:** `README.md`, this document, and the seeded use cases exercised by
  `tests/test_orchestrator.py` (policy Q&A, records, onboarding, escalation).

## L2 — User Experience
* **What:** conversational UI, citations, role switch, escalation styling.
* **Where:** `web/index.html`, `web/styles.css`, `web/app.js` (served at `/`).
* **Channels:** web UI + REST API (`/ask`); mobile/intranet embed via the same API.

## L3 — Business Process
* **What:** workflows (onboarding, policy Q&A, record request, escalation) and
  the AI-vs-human delegation.
* **Where:** `app/agents/graph.py` (router → specialist → synthesis, with the
  sensitive/low-confidence **interrupt** to a human).

## L4 — Application Services
* **What:** the microservice functions behind one API gateway.
* **Where:** `app/main.py` (gateway), `app/api/*` (routes/schemas),
  `app/services/*` (retrieval, generation, records, embeddings, llm,
  vectorstore, objectstore), `app/deps.py` (DI wiring).

## L5 — AI Agent
* **What:** agents + decision logic + interactions.
* **Where:** `app/agents/` — `router_agent.py`, `rag_agent.py` (confidence gate),
  `nl2sql_agent.py`, `synthesis_agent.py`, `state.py`, `graph.py`.
* **Prod swap:** `SHH_USE_LANGGRAPH=true` runs the real LangGraph StateGraph;
  the plain-Python graph is the drop-in fallback.

## L6 — Foundation Model
* **What:** the LLM + embedding models, with rationale and limitations.
* **Where:** `app/services/llm.py` (vLLM client / extractive fallback),
  `app/services/embeddings.py` (bge-m3 / hashing fallback).
* **Prod swap:** `SHH_LLM_BASE_URL=http://vllm:8000/v1`,
  `SHH_EMBEDDINGS_BACKEND=bge`.

## L7 — Data
* **What:** sources, structured/unstructured split, storage, medallion flow.
* **Where:** `app/data/` — `pipeline.py` (bronze→silver→gold), `chunker.py`,
  `lineage.py`, `models_db.py`, `db.py`, `governance.py`, `seed.py`,
  `samples/*` (EN/PL policies + onboarding).
* **Prod swap:** `SHH_DATABASE_URL=postgresql+psycopg://…`.

## L8 — Integration
* **What:** APIs, external systems, connectors, data exchanges.
* **Where:** `app/services/vectorstore.py` (Qdrant), `objectstore.py` (MinIO),
  `app/security/auth.py` (OIDC), `app/services/records.py` (SQL connector),
  `app/services/llm.py` (vLLM HTTP API).
* **Prod swap:** `SHH_QDRANT_URL`, `SHH_OBJECTSTORE_BACKEND=minio`, OIDC vars.

## L9 — Security & Governance
* **What:** authN, authZ, privacy, compliance.
* **Where:** `app/security/` — `auth.py` (OIDC/JWT), `rbac.py` (roles +
  capabilities), `pii.py` (de-identification), `audit.py` (audit trail);
  `app/data/governance.py` (GDPR Art.17 cascade erasure);
  lineage in `app/data/lineage.py` + `ChunkLineage`.
* **Prod swap:** set `SHH_OIDC_ISSUER/AUDIENCE/JWKS_URL` to enforce real SSO.

## L10 — Infrastructure
* **What:** platform, compute, networking, scalability, monitoring.
* **Where:** `Dockerfile`, `docker-compose.yml`, `k8s/*` (deployment, service,
  ingress, HPA, config/secret), `terraform/*` (EU K8s CPU+GPU pools, managed
  Postgres, object bucket), `monitoring/prometheus.yml`, `/metrics`,
  `/healthz`, `/readyz`.

## Request lifecycle (end to end)
1. `POST /ask` → `deps.current_principal` validates the token (L9) and RBAC.
2. `agents.graph.answer_question` runs the router (L5) → locale + intent.
3. **Sensitive** → escalate to human; **records** → NL-to-SQL (L5/L7);
   **policy** → retrieve (L7/L8) → confidence gate → grounded generate (L6).
4. `synthesis` finalises; `audit.write_audit` records who/what/route/decision (L9).
5. Response returns the answer, citations, route, decision and confidence (L4),
   rendered by the UI (L2).
