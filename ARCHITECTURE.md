# Smart HR & Onboarding Hub — Implementation Notes

A concise, defense-ready explanation of how the key pieces are built. File paths
are relative to the project root (`shh/`).

---

## 1. Authentication — OIDC with a dev fallback

File: `app/security/auth.py`

The app supports two authentication modes and chooses automatically based on
whether an identity provider (IdP) is configured.

**Production — OIDC (OpenID Connect) JWT validation.**
When `oidc_issuer` is set, `principal_from_token()` calls `_decode_oidc()`:

1. `PyJWKClient(jwks_url)` fetches the IdP's public signing keys from its JWKS
   endpoint (cached with `@lru_cache`).
2. The correct key for the incoming token is selected and the JWT signature is
   verified with **RS256**, also checking `audience` and `issuer`.
3. The IdP holds the private key and signs tokens; the app only *verifies* with
   the public key and never handles passwords.

**Development — locally-signed HS256 token.**
When no IdP is configured, the app issues and verifies its own token:

- `issue_dev_token()` builds a payload (`sub`, `name`, `role`, `external_id`,
  `iat`, `exp`, `iss`) and signs it with a shared secret (`dev_jwt_secret`)
  using **HS256**.
- `_decode_dev()` verifies it with the same secret.
- This powers the demo logins (`alice` / `hr` / `bob`) so the system runs with no
  external IdP.

Either path produces a verified `Principal` (`sub`, `name`, `role`,
`external_id`). That object drives **RBAC** (e.g. only HR/admin can ingest
documents) and record scoping. An unknown/invalid role defaults to `employee`.

---

## 2. Two independent scrollbars (sidebar vs. messages)

File: `web/styles.css`

The layout is a CSS grid in which **only the inner lists scroll** — the page
itself never does.

- `.shell { height:100vh; overflow:hidden }` — the page can't scroll.
- `.sidebar` and `.main` are each `height:100vh; overflow:hidden` — locked to the
  viewport height.
- The only scroll regions are the inner lists:
  - left: `.convlist { flex:1 1 auto; min-height:0; overflow-y:auto }`
  - right: `.log { flex:1 1 auto; min-height:0; overflow-y:scroll }`

Because the two scroll regions are separate elements, scrolling the messages
cannot move the conversation list and vice-versa. The crucial detail is
`min-height:0`: without it a flex child refuses to shrink below its content size,
so `overflow` never activates.

**Scrollbar at the far right of the message pane.** `.log` is full width
(`width:100%`) so its scrollbar sits at the pane edge, while the messages stay
centered via an inner wrapper `.log-inner { max-width:840px; margin:0 auto }`.

---

## 3. Fixed header / composer (don't scroll)

File: `web/styles.css`

`.main` is a vertical flexbox:

- Header, upload panel and composer are `flex:0 0 auto` — "don't grow, don't
  shrink, keep natural height."
- `.log` is `flex:1 1 auto` — it absorbs all remaining space and is the **only**
  element with `overflow-y`.

So messages scroll *between* a header and composer that are pinned. The header is
not `position:fixed`; it simply never receives any scrollable overflow, so it
cannot move.

---

## 4. The "thinking" spinner + live progress

Files: `web/app.js` (`makeThinking`, `STAGE_INFO`), `web/styles.css`

- `makeThinking()` injects a `.spinner` circle and a `.progress` bar into the
  chat.
- The spin is pure CSS: `.spinner { animation: spin .8s linear infinite }` with
  `@keyframes spin { to { transform: rotate(360deg) } }` (a circle with one
  coloured edge rotating).
- The label and bar are **driven by the SSE stream**: each pipeline `stage` event
  (`router` → `retrieve` → `validate` → `generate`) maps via `STAGE_INFO` to a
  label and a width %, so the bar advances and the text updates in real time —
  including switching to "Generating answer with mistral:7b…" when generation
  escalates to the stronger model.
- A `@media (prefers-reduced-motion: reduce)` rule disables the animation for
  accessibility.

(See §9 for how the stream is produced server-side.)

---

## 5. Conversation menu — three dots (rename / delete)

File: `web/app.js` (`renderList`)

Each conversation row renders a `⋮` button (`.conv-kebab`) and a hidden floating
menu (`.conv-menu`) containing **Rename** and **Delete**.

- Clicking `⋮` toggles `.open` on that menu and closes any other open menu; a
  document-level click listener closes menus when clicking elsewhere.
- `e.stopPropagation()` prevents the row's own click (which opens the
  conversation) from firing when you use the menu.
- **Rename** → `prompt()` for a new title → `PATCH /conversations/{id}`.
- **Delete** → `DELETE /conversations/{id}` (clears the view if it was open).

Backend: `app/api/routes_conversations.py` (`PATCH` rename, `DELETE`) and
`app/data/conversations.py` (`rename_conversation`, `delete_conversation`).

---

## 6. Upload text zone + close button

Files: `web/index.html`, `web/app.js`, `web/styles.css`

Two related previews:

- **Upload panel preview** — after an HR upload, the extracted text is shown in a
  scrollable `<pre>` (`max-height:320px; overflow-y:auto`). The header `×`
  (`uppreviewclose`) hides it by removing the `.show` class.
- **Document message in chat** — the uploaded document is also saved as a
  conversation message with a collapsible body (`.doc-body`,
  `max-height:260px; overflow-y:auto`). Its `×` toggles the body's `display`
  (flipping to `+` to re-expand) so a long document doesn't force scrolling the
  whole pane.

The extracted text is returned by the upload endpoint as `extracted_text`
(full document), and persisted into the conversation so it appears in history.

---

## 7. Document extraction + OCR (PDF and others)

File: `app/api/routes_ingest.py` (`extract_text`, `_ocr_pdf`)

`extract_text()` dispatches by file type:

- `.txt/.md/.csv/.tsv/.json` → decoded directly.
- `.docx` → `python-docx` (paragraphs + table cells).
- `.xlsx/.xlsm` → `openpyxl` (rows joined per sheet).
- `.pdf` → **two-stage**:
  1. Try the text layer with `pypdf`: `PdfReader(...).pages` →
     `page.extract_text()`. If real text is found, use it (fast, exact).
  2. If empty, the PDF is almost certainly **scanned** (page images, no text).
     If `ocr_enabled`, fall back to `_ocr_pdf()`:
     - `pdf2image.convert_from_bytes()` rasterizes each page to an image (uses
       the **poppler** binary),
     - `pytesseract.image_to_string()` runs the **Tesseract** OCR engine on each
       image to recover the text.

The `tesseract-ocr` and `poppler-utils` binaries are installed in the Docker
image. If OCR libraries/binaries are missing, extraction returns empty and the
caller raises a clear "couldn't extract text" error instead of crashing.

RBAC: ingestion requires the `ingest.write` capability (HR/admin only).

**Background ingestion.** `POST /ingest/file` returns a job id immediately and
runs extraction + OCR + embedding in a background task; the UI polls
`GET /ingest/file/status/{job_id}` for progress. This prevents large PDFs from
timing out the upload connection. The job registry is in-memory (single replica).

---

## 8. Embeddings + scope gate (context for the above)

Files: `app/services/embeddings.py`, `app/agents/rag_agent.py`

- Backends: `fastembed` (real ONNX embeddings, default for local —
  `BAAI/bge-small-en-v1.5`), `bge` (sentence-transformers, bilingual), and a
  `hashing` offline fallback. Each exposes a `recommended_threshold` so the
  confidence gate stays calibrated even on fallback.
- The scope gate (`retrieve_context`) blocks questions not found in the HR
  knowledge base with a polite scope message, **except** greetings/small talk
  (which a model may answer). The threshold is backend-aware
  (`SHH_CONFIDENCE_THRESHOLD` overrides).
- Inline citations `[n]` are validated against the retrieved set: hallucinated
  numbers are stripped, and the citation chips are pruned to those actually
  cited.

---

## 9. Streaming pipeline (how the spinner gets real stages)

Files: `app/api/routes_chat.py` (`/ask/stream`), `app/agents/graph.py`

- `POST /ask/stream` returns `text/event-stream` (SSE). The orchestrator
  (`answer_question_events`) yields a `{stage: ...}` event as each agent node
  runs and one `generate` event per model attempt.
- The browser reads the stream with `fetch` + `ReadableStream` (so the
  `Authorization` header is preserved) and updates the spinner per event.

**Model routing (by question type):**
- *Complex ("why")*: Mistral first; a refusal → HR; a timeout → Qwen → timeout →
  deterministic (a timeout never escalates to HR).
- *Simple*: Qwen → Mistral on refusal → HR; any timeout → deterministic.
- The deterministic (extractive) generator is grounded in the knowledge base and
  always available; it is the last resort.
