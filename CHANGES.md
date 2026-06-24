# Corrections applied

Scope: application code, web UI, and `requirements.txt` only. The `k8s/` base and
overlays (and their service networking) are byte-for-byte unchanged.

## Bug fixes
- **`requirements.txt`**: added `psycopg[binary]` (the local & cloud overlays set a
  `postgresql+psycopg://` URL, but the Dockerfile installs only this file, so the
  driver was missing → `ModuleNotFoundError: No module named 'psycopg'`).
- **LLM 500 on slow/unavailable model**: `app/services/llm.py` now reads the
  request timeout from `SHH_LLM_TIMEOUT_SECONDS`; `app/services/generation.py`
  catches any model/transport failure and degrades to the built-in extractive
  generator (controlled by `SHH_LLM_FALLBACK_ON_ERROR`, default on). A timed-out
  ollama no longer returns HTTP 500 — it returns a grounded answer.
- **`/metrics`**: `app/main.py` now exposes Prometheus metrics (`shh_requests_total`,
  `shh_request_duration_seconds`) via `prometheus-client` and a request middleware,
  matching `monitoring/prometheus.yml`. No fastapi/starlette version pinning needed.

## New: pre-generation validator (guardrail)
- `app/agents/validator_agent.py` runs **after retrieval and strictly before the
  LLM**. It blocks prompt-injection/jailbreak attempts and raw PII in the question,
  escalating to a human instead of calling the model.
- Wired as a first-class node in both orchestrators (`app/agents/graph.py`): the
  LangGraph path is now `router → … → retrieve → validate → generate → synthesize`.
- `AgentState.validation` and `AskResponse.validation` expose the result
  (`passed` / `failed:<reason>` / `skipped`); the chat UI shows it in the message meta.
- Toggles: `SHH_VALIDATOR_ENABLED`, `SHH_VALIDATOR_BLOCK_PII`.

## New: standalone sign-in page
- `web/signin.html` is a self-contained, distinctly-styled entry page (separate from
  the chat UI). `/` now redirects there; the chat app reads the session token and
  redirects back to sign-in when absent, with a Sign out control.

All 18 existing tests pass; the validator, fallback, redirect and metrics were
additionally smoke-tested.

## Local overlay hardening (services/ports unchanged)
- `k8s/overlays/local/configmap-patch.yaml`: added `SHH_LLM_TIMEOUT_SECONDS: "120"`
  to absorb CPU cold-start latency on the small ollama model.
- `k8s/overlays/local/ollama.yaml`: readiness probe now execs
  `ollama list | grep -q "$OLLAMA_MODEL"` instead of a plain HTTP check, so the
  API is not routed to ollama until the model has finished pulling. The Service
  and port 11434 are unchanged.

## UI overhaul + persistent conversations
- **Minimal black sign-in** (`web/signin.html`): plain username/password form, no
  decoration. Posts to a new `POST /auth/login` endpoint.
- **Username/password login** (`app/api/routes_auth.py`): demo credentials —
  `alice/alice123`, `bob/bob123`, `hr/hr123` (replaced by OIDC in production).
  The legacy `/auth/dev-login` is retained for tests.
- **ChatGPT/Claude-style UI** (`web/index.html`, `app.js`, `styles.css`): left
  sidebar with New chat, a message search box, and the conversation list; main
  chat pane. The validator pipeline trace is shown on each answer.
- **Persistent per-user history**: new `conversations` + `messages` tables
  (`app/data/models_db.py`, `app/data/conversations.py`), endpoints
  `GET/POST /conversations`, `GET /conversations/{id}/messages`,
  `DELETE /conversations/{id}`, and `GET /search?q=`. `/ask` now persists the
  user + assistant turns and returns `conversation_id`. All history is scoped to
  the signed-in user (verified: other users get 404 / empty lists).

Tests: 18/18 pass; login, persistence, search, isolation and the validator were
end-to-end smoke-tested.

## Model-router agent (Qwen + Mistral)
- Both models are pulled at launch: `qwen2.5:1.5b` (fast, ~1GB) and
  `mistral:7b` (strong, ~4.1GB). See `k8s/overlays/local/ollama.yaml`
  (pulls both, readiness waits for both; PVC 20Gi, memory limit 10Gi) and the
  compose `ollama` service.
- New `app/services/model_router.py` selects a model per request:
  * complexity score (compare/explain/why/calculate/length/multi-part/#chunks)
    → strong model; otherwise the fast model;
  * filtered by **live availability** (`/api/tags`) so a model still pulling is
    skipped; the non-preferred model is the failover, then the extractive
    generator.
- Per-model timeouts: `SHH_LLM_TIMEOUT_SECONDS` (fast) and
  `SHH_LLM_STRONG_TIMEOUT_SECONDS` (strong). On timeout the router fails over to
  the next candidate, then to extractive — never a 500.
- The chosen model is returned as `AskResponse.model`, persisted in history, and
  shown on the UI Generate chip, e.g. `Generate (mistral:7b)`.
- Toggles: `SHH_LLM_ROUTER_ENABLED`, `SHH_LLM_MODEL_FAST`, `SHH_LLM_MODEL_STRONG`.

## First-boot race fix + unlimited Terraform wait
- `k8s/overlays/local/api-patch.yaml`: added a `wait-for-postgres` init container
  (busybox `nc -z postgres 5432`) so the API never starts before Postgres DNS/port
  are reachable — fixes `failed to resolve host 'postgres'` on a cold cluster.
  Also set the local API to a single replica.
- `terraform/local/main.tf`: the deploy step no longer uses a fixed
  `--timeout=300s`. It polls for `hr-hub-api` readiness with **no time limit**
  (press Ctrl-C to abort), so slow first-boots / large model pulls don't fail the
  apply. Cloud overlay is unchanged.

## UI refresh + HR document upload + thinking indicator
- **Sign-in**: light theme with green accents and the Smart HR logo (SVG), real
  username/password fields.
- **Header (both roles)**: Smart HR logo + "Connected as <name>" with a role chip
  and a Sign out button beside it.
- **HR document upload**: HR/admin see "+ Add document". New endpoint
  `POST /ingest/file` accepts txt, md, csv, tsv, json, **docx, pdf, xlsx** — text
  is extracted server-side (python-docx / pypdf / openpyxl) and run through the
  ingestion pipeline. Employees are blocked (403, `ingest.write` capability).
- **Thinking indicator**: while a question is processed, a progress bar with live
  status cycles through Routing → Validator → Retrieving → Generating with
  <model>, where the model is predicted from the same complexity heuristic the
  server uses (Mistral for complex, Qwen for simple). The final answer shows the
  actual model in the pipeline trace.
- New deps: `python-docx`, `pypdf`, `openpyxl`.

## Live SSE thinking + OCR for scanned PDFs
- **Live progress (SSE)**: new `POST /ask/stream` (text/event-stream) emits a
  `stage` event as each agent node runs (router → retrieve → validate →
  generate). The generate event carries the *actual* model the router picked, so
  the UI progress bar shows real stages and the real model — not a guess. The UI
  reads the stream with fetch + ReadableStream (Authorization header preserved).
  `POST /ask` (blocking) is unchanged for API clients.
- **OCR for scanned PDFs**: if a PDF has no text layer, ingestion falls back to
  OCR (pytesseract + pdf2image). The Dockerfile installs `tesseract-ocr` and
  `poppler-utils`. Toggle with `SHH_OCR_ENABLED` (default true). New Python deps:
  `pytesseract`, `pdf2image`, `Pillow`.

## Layout fixes + document preview + Terraform wait option
- **Independent scroll panes** (both employee & HR views): the sidebar
  conversation list and the chat message log now scroll independently; the page
  itself doesn't scroll. The header and composer are pinned, so the message
  scrollbar no longer overlaps the header.
- **Document preview on upload**: HR sees the extracted text of a just-ingested
  file in a scrollable box (`/ingest/file` now returns `extracted_text`,
  capped at 20k chars), so they can review content before relying on it.
- **Terraform `wait_for_models`**: new variable (default false). When
  `terraform apply -var wait_for_models=true`, apply also waits for the ollama
  pod (both models pulled) before returning. Default keeps apply waiting only
  for the API.

## Split LLM pods + upload-as-message + scrollbar/preview UX
- **Two Ollama pods**: `ollama-fast` (qwen2.5:1.5b) and `ollama-strong`
  (mistral:7b), each gating readiness on its own model. The app starts answering
  with Qwen as soon as ollama-fast is ready — it no longer waits for Mistral.
  Router config gains `SHH_LLM_BASE_URL_FAST` / `SHH_LLM_BASE_URL_STRONG`; the
  router checks each endpoint's availability and routes per model. Compose split
  into `ollama-fast` (11434) and `ollama-strong` (11435). `wait_for_models` now
  waits on both pods.
- **Upload saved as a message**: `/ingest/file` persists the document into the
  conversation (a "📎 Uploaded document" turn + the extracted content), so it
  appears in the message pane and history; the UI opens that conversation.
- **Message scrollbar at far right**: the chat scroller is full-width with a
  centered inner column, so the scrollbar sits at the right edge of the pane
  (both roles).
- **Preview close icon**: the document preview box has an × to dismiss it.

## Doc-message collapse + faster model pickup
- **Collapsible document messages**: an uploaded document shown in the pane now
  has an × to collapse its content (and + to re-expand), so long files don't
  force scrolling.
- **Faster model switchover**: the router's per-endpoint availability cache TTL
  dropped 15s -> 4s, so a model that just finished loading is used within a few
  seconds instead of being treated as offline for a longer window. (No answer is
  cached; while a model is still offline the deterministic extractive fallback is
  used, which is why repeated identical questions returned identical text — the
  Generate chip shows whether a model or the fallback answered.)

## Conversation menu + LLM answers greetings/short inputs
- **3-dots menu**: each conversation has a ⋮ menu with **Rename** and **Delete**
  (both roles). New `PATCH /conversations/{id}` renames; delete unchanged.
- **LLM handles greetings / short / low-confidence inputs**: the confidence gate
  now only hard-escalates to a human when NO model is online. When Qwen or
  Mistral is up, those inputs (e.g. "hello") go to the model, which answers or
  declines per its prompt — the deterministic extractive generator is used only
  when no model can answer. Generation also runs with empty retrieved context so
  greetings reach the model.
- **Failover order**: a question tries the available models in order
  (Qwen→Mistral or Mistral→Qwen by complexity) and only falls back to extractive
  if all fail.

## Targeted greeting gate + model pre-warming
- **Precise gate**: low-confidence inputs go to the model only when they're
  greetings/small talk (`is_smalltalk`: greeting patterns or 1-2 word inputs) AND
  a model is online. Any other out-of-scope question keeps the strict
  human-escalation guardrail. Real policy questions are unaffected.
- **No cold-start miss**: both ollama pods warm the model into memory after
  pulling (`ollama run <model> hi`) and keep it resident (`OLLAMA_KEEP_ALIVE=-1`),
  so the first user request hits a warm model instead of timing out. Same in
  docker-compose.

## Escalate to the stronger model before "I don't know"
- When a model successfully replies but the reply is a refusal/non-answer
  (matched conservatively: "I don't know", "not in the policy", "contact HR",
  "nie wiem", etc., and short), generation now tries the next candidate model
  (e.g. Qwen -> Mistral) before accepting it. Only if every available model
  declines is the refusal returned (from the strongest model tried); extractive
  remains the last resort. Trade-off: a low-confidence question may run both
  models in sequence, so worst-case latency is the sum.

## Fix void answers + per-model spinner
- **Critical fix**: a refactor had dropped the module-level logger in
  generation.py, so the first model error/empty response raised NameError and
  aborted generation — surfacing as a blank/void answer (notably "why"
  questions routed to Mistral). Logger restored; failover works again.
- **Empty responses fail over**: an empty model completion is now treated as a
  non-answer and the next candidate (then extractive) is used; the API never
  returns a blank answer. Response parsing is None-safe.
- **Per-model spinner**: the SSE stream emits a generate event per model attempt,
  so the thinking label updates (e.g. mistral:7b -> qwen2.5:1.5b) as generation
  escalates. Frontend also guards against an empty answer with a friendly note.

## Clear endings: HR hand-off vs deterministic fallback
- If a model is online but no candidate can answer (error / empty / refusal after
  trying Qwen then Mistral, or Mistral then Qwen for "why"), the reply is now the
  HR hand-off message and decision=escalated — not a deterministic answer.
- The deterministic (extractive) generator is used ONLY when no model is online;
  it now also emits a generate event so the spinner shows "Generating answer
  (local fallback)…".
- Spinner relabels per model as generation escalates (Qwen→Mistral / Mistral→Qwen).

## Deterministic fallback before HR hand-off
- When models are online but none answer (timeout/error/empty/refusal), the
  pipeline now tries the deterministic generator from the KB BEFORE escalating.
  Order: Qwen/Mistral (by complexity) -> extractive -> HR hand-off only if the KB
  also has nothing. So a slow/cold model no longer costs an answer the KB covers.

## Different routing for complex vs simple questions
- **Complex ("why"/reasoning)**: try the single highest-priority AVAILABLE model
  (Mistral; Qwen only if Mistral is offline). If that model is online but can't
  answer -> HR hand-off immediately (no second model, no deterministic). The
  deterministic generator runs only when NO model is online.
- **Simple**: unchanged — Qwen -> Mistral -> deterministic -> HR.

## Refusal vs timeout routing (corrected)
- A *refusal* (model replied "I don't know") and a *timeout* (unavailable /
  errored / empty / slow) are now treated differently.
- Complex ("why"): Mistral first. Mistral refusal -> HR. Mistral TIMEOUT (even if
  online) -> Qwen; Qwen refusal -> HR; Qwen timeout/unavailable -> deterministic.
  A timeout NEVER escalates to HR for complex questions.
- Simple: Qwen -> (refusal) Mistral -> (refusal) HR. Any timeout -> deterministic.

## Simple: Qwen timeout tries Mistral before deterministic
- For simple questions, a Qwen timeout now falls through to Mistral before the
  deterministic generator (previously it went straight to deterministic).
- Terminal action for simple = status of the LAST model actually tried:
  last refused -> HR; last timed out (or no model online) -> deterministic.

## Block out-of-scope questions (keep greetings)
- Reinforced the scope gate so questions not found in the HR knowledge base are
  blocked with a polite "I can only help with HR/onboarding" message, instead of
  the model answering from general knowledge (e.g. "capital of France").
- confidence_threshold raised 0.18 -> 0.28 (out-of-scope examples scored ~0.14-0.18,
  in-scope HR questions ~0.29-0.43). Tunable via SHH_CONFIDENCE_THRESHOLD.
- System prompt hardened: answer only from context, never from outside knowledge,
  and reply with a fixed scope-refusal otherwise (backstop for borderline cases).
- Greetings/small talk still pass to the model when one is online.
- escalation_reason for this case is "out_of_scope" (was "low_confidence").

## Real embeddings for a dependable scope gate
- New `fastembed` (ONNX, no torch) embeddings backend; local overlay now uses
  `BAAI/bge-small-en-v1.5`. Falls back to hashing if the model can't load.
- `confidence_threshold` is now backend-aware: unset -> the backend's recommended
  value (hashing 0.28, fastembed ~0.55, bge 0.45); override via
  SHH_CONFIDENCE_THRESHOLD. A fallback to hashing therefore can't over-block.
- `embed_dim` is dynamic (matches the loaded model), so any model size works.
- Dockerfile pre-downloads the model at build (non-fatal if offline).
- scripts/check_embeddings.py prints in-scope vs out-of-scope scores and suggests
  a threshold. NOTE: real-embedding quality wasn't verifiable in the build
  sandbox (no HuggingFace egress); the fallback path was verified. Run the script
  on your machine after building to confirm separation and tune the threshold.

## Guard against refuse-then-ramble
- If a model emits the refusal phrase and then keeps rambling with irrelevant
  context, the whole output is now classified as a refusal (marker matched
  anywhere, no length cap), so the ramble is discarded and a clean message is
  returned. Note: the model is stateless per request (only system + current
  question + freshly-retrieved context is sent; no history, no answer cache);
  recurring content across different questions was weak-retrieval pulling the
  same chunks, which real embeddings + the scope gate address.

## Validate inline citations
- Inline [n] markers in a model answer are checked against the retrieved set;
  any [n] outside 1..N (hallucinated) is stripped and spacing tidied, so the
  answer only references passages that actually exist. Valid citations are kept.

## Sync citation chips with the answer
- Citation chips under a model answer now show only the passages actually cited
  inline (original numbers preserved). If the model cited none, all retrieved
  chips are shown as a fallback so evidence isn't lost.

## Short, consistent greeting replies
- Greetings/courtesies (hi/hello/hey/thanks/bye, EN+PL) now short-circuit to a
  fixed brief reply ("Hello! How can I assist you today?") via a `smalltalk`
  route — no retrieval, no model, no context chunks. Stops the model rambling a
  long onboarding spiel on "hello". Uses a strict greeting match (is_greeting),
  so 1-2 word real queries like "leave" still go through the normal pipeline.
  Applied in both the plain and LangGraph orchestrators and the SSE path.

## Citation chip tooltips
- Hovering a citation chip now shows the underlying source document, version, and
  similarity score (e.g. "Parental leave — hr_policy_EN.md · v1 · score 0.78"),
  so [n] maps visibly to a real document section. Chips show a help cursor.

## Background document ingestion (fixes large-PDF upload timeouts)
- POST /ingest/file now returns immediately with a job id and processes the
  document (extraction, OCR, embedding) in a background task, so large PDFs
  (e.g. a 62-page manual) can't time out the upload connection.
- New GET /ingest/file/status/{job_id} reports progress (queued/extracting/
  embedding/done|error). The UI polls it, shows the stage, and reveals the
  document + preview when done.
- Job registry is in-memory (local overlay runs replicas:1); for multi-replica
  deployments this should move to a shared store/queue. The conversation and the
  "uploaded document" message are created up front; the extracted-text message
  is added when processing completes.

## Upload progress bar + deferred "Uploaded" message
- A progress bar shows in the upload panel while a document is processing
  (indeterminate animation through extracting/embedding) and fills to 100% on
  completion, then hides; it clears on error.
- The "📎 Uploaded document" chat message (and the document body) is now added
  ONLY after ingestion succeeds, in the background task. A still-processing or
  failed upload no longer shows as "Uploaded" in the conversation.

## True progress percentage during ingestion
- ingest_document now embeds chunks in batches of 16 and reports (done, total)
  via a progress callback; the background job records embedded/total_chunks and
  the status endpoint returns them.
- The upload progress bar shows a real percentage during embedding
  ("Embedding 32/40 chunks (80%)…"), staying indeterminate only briefly during
  extraction before the chunk count is known.

## OCR progress on the bar
- _ocr_pdf reports per-page progress; extract_text threads an ocr_progress
  callback through; the job/status expose ocr_page/ocr_total. The bar now shows
  "OCR page N/M (x%)" during extraction of scanned PDFs, then switches to
  "Embedding N/M (x%)" — two determinate phases, no indeterminate gap for
  scanned docs.

## Docs: replaced make commands with direct commands
- Removed all `make ...` invocations from README.md, RUN.md, k8s/README.md,
  terraform/README.md and terraform/local/README.md, replacing them with the
  underlying commands (uvicorn / pytest / ruff / kubectl) so the docs work on
  Windows/PowerShell where `make` isn't installed. The Makefile is kept for
  Linux/Mac/WSL users.

## Docs: Windows/PowerShell-friendly (removed bash syntax)
- Replaced bash-only syntax across README.md, k8s/README.md and the terraform
  READMEs: `&&` chaining, `source .venv/bin/activate` (-> .venv\Scripts\
  Activate.ps1), `eval $(minikube docker-env)`, `export VAR=…` (-> $env:VAR=…),
  `$(...)` command substitution, and trailing `&` backgrounding. Code fences are
  now ```powershell and the local Kubernetes commands use kind to match the
  project's setup.

## Docs: reset (delete-first) + restart-without-recreating for all three run paths
- README.md and RUN.md now give, for each option (Docker Compose, kind,
  Terraform): a clean "delete any existing first" command so a run always works
  even if resources already exist, AND a "restart without recreating" command
  that reuses the existing containers/cluster (e.g. `docker start
  hr-hub-control-plane` after a Docker Desktop restart stops the kind node).

## Docs: Terraform run + restart added to README
- README.md now has a dedicated "Run with Terraform" section (clean
  destroy-then-apply run, plus a restart-without-recreating command), matching
  RUN.md so all three run paths are documented consistently in both files.

## Docs: consistent working directory across README and RUN
- Standardized both docs to "run from the project root (shh/)": removed the bare
  `cd shh` lines from RUN.md and changed `cd shh\terraform\local` to
  `cd terraform\local` so the paths match README exactly (no confusion about
  where to stand).

## Docs: kind + minikube methods, with install commands
- README.md and RUN.md now document BOTH local Kubernetes methods (kind and
  minikube), each with a clean run and a restart-without-recreating command.
- Added PowerShell install commands (winget for kubectl/kind/minikube, choco
  alternatives, and a direct-download fallback for kind) so someone without the
  tools can install them.
- Confirmed the direct pip run (no containers) is present in both files.
