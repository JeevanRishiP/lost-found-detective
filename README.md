# The Lost & Found Detective

An AI-powered, privacy-first Lost & Found platform that matches `LOST` and `FOUND` items across photos, descriptions, attributes, timestamps, and locations, then autonomously verifies ownership and coordinates safe-zone physical handovers from a single Cloud Run container.

## Problem Alignment

Finding a lost personal item requires fast cross-modal matching without exposing private details, contact info, or hidden physical traits to unverified strangers:

- **End-to-end agentic recovery**: Reporting a `LOST` or `FOUND` item runs `IntakeAgent` and `MatcherAgent` inline in the same HTTP request (preventing Cloud Run post-response CPU throttling), then `VerifierAgent` and `CoordinatorAgent` handle blind ownership checks and safe-zone handovers.
- **2-Stage Hybrid Matching Engine**: Stage 1 deterministically filters by opposite type (`LOST`/`FOUND`), active status, category (`OTHER` cross-matches), time window (`-2 h` to `+720 h`), and Haversine radius (`<= 15 km`). Stage 2 computes weighted scores (`0.55` cosine semantic embedding + `0.20` normalized attributes + `0.15` geo proximity + `0.10` time proximity) and keeps top 3 matches above `MATCH_THRESHOLD` (`0.70`).
- **Private Vault Isolation**: Subtle details extracted from `FOUND` photos and optional `private_note` hints stay inside `PrivateVaultTrait` records and are stripped from all public HTTP schemas (`PublicItemResponse` with `extra="forbid"`).

## Architecture & Agent Flow

```mermaid
flowchart LR
    Report["Item Report (LOST / FOUND)"] --> Intake["IntakeAgent: PII Redact + Image Guard + Geocode + Embed"]
    Intake --> Stage1["Matching Engine Stage 1: Category, -2h..720h Window, <=15km Haversine"]
    Stage1 --> Stage2["Matching Engine Stage 2: 0.55 Semantic + 0.20 Attr + 0.15 Geo + 0.10 Time"]
    Stage2 --> Matcher["MatcherAgent: Explain Public Match + Notify Finder & Claimant"]
    Matcher --> Verifier["VerifierAgent: 3 Blind Questions + Sandboxed Grading (0-100)"]
    Verifier -->|"Score >= 75"| Coordinator["CoordinatorAgent: Hashed 6-Digit PIN + Safe Zone"]
    Verifier -->|"2 Failed Attempts"| Rejected["Match REJECTED & Items Reopened"]
    Coordinator --> Handover["Handover Confirm (Finder Enters Claimant PIN)"]
    Handover --> Recovered["Match & Items RECOVERED"]
```

## Google Services & Adapter Matrix

| Google Service | Production Adapter | Local / Test Adapter | Selection Rule |
| --- | --- | --- | --- |
| Gemini (`google-genai`, `gemini-2.5-flash`, `gemini-embedding-001`) | `GeminiAIClient` | `FakeAIClient` | `GEMINI_API_KEY` set |
| Cloud Firestore (Native Mode) | `FirestoreRepository` (single-field queries) | `InMemoryRepository` | `USE_FIRESTORE=true` & `GCP_PROJECT_ID` set |
| Cloud Storage | `GCSStorageService` (streamed via API) | `LocalStorageService` | `GCS_BUCKET_NAME` set |
| Google Maps Geocoding API | `GoogleMapsGeoService` (shared `httpx.AsyncClient`) | `FallbackGeoService` | `GOOGLE_MAPS_API_KEY` set |
| Cloud Run & Secret Manager | Single non-root container (`$PORT`) + JSON stdout | Uvicorn + `.env` | Runtime environment |

Active adapters are exposed at `GET /health` and verified for readiness at `GET /ready`.

## Security, Privacy & Efficiency

- **PII Redaction**: Emails, payment cards (`13–19` digits, evaluated before Aadhaar), Aadhaar (`4-4-4`), E.164 / Indian 10-digit phone numbers, and PAN IDs are redacted before any Gemini call (`pii_redacted_count` tracked).
- **Image Guard**: Enforces a `5 MB` upload limit (`413`), magic-byte checks for JPEG/PNG/WEBP (`400`), `25,000,000` pixel bomb cap (`DecompressionBombWarning` promoted to error and mapped with `DecompressionBombError`, `UnidentifiedImageError`, and `OSError` to `InvalidImageError` `400`), EXIF orientation transposition, `1280 px` longest-side downscaling, and clean WEBP re-encoding with zero EXIF/GPS metadata.
- **Prompt Injection Defense**: Untrusted user strings are tag-escaped and wrapped in `<user_input>...</user_input>` with explicit untrusted-data system instructions, Pydantic `response_schema` structured outputs, and Python score clamping (`0–100`). Answers shorter than 2 characters score `0` without calling Gemini.
- **Handover PIN Security**: Cryptographic 6-digit PINs are HMAC-SHA256 hashed with a per-handover random salt and server `HANDOVER_PEPPER` (mandatory when `ENV=prod`), expire after 48 hours (`410`), and lock after 5 failed attempts (`423`).
- **HTTP & Container Hardening**: Every response includes `Content-Security-Policy` (`default-src 'self'; script-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; img-src 'self' data: blob:; style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, and `X-Request-ID`, plus `Cache-Control: no-store` on `/verify/*`, `/handover/*`, and `DELETE /api/v1/items/{item_id}`, sliding-window IP rate limiting (`429` + `Retry-After`), RFC 7807 `application/problem+json` errors (including unknown `/api/*` paths), and a non-root `python:3.12-slim` multi-stage `Dockerfile`.

## Privacy & Data Lifecycle

Lost & Found Detective is **designed around India's DPDP Act principles** of purpose limitation, data minimization, and user erasure (this describes implemented software behavior, not legal compliance certification):

- **Server-Enforced Consent**: `POST /api/v1/items` requires `consent=true` (enforced server-side with `422` field error `consent` if missing or not `true`) and `#report` includes a required `#consent` checkbox linking to `#privacy`.
- **What Is Stored & Why**: Item title, description, optional private verification note, sanitized WEBP photo, location label, geocoded coordinates, event timestamp, embedding vector, and your chosen reporter ID — used solely for matching, ownership verification, and safe-zone return. No account, password, or tracking cookie is required.
- **Right to Erasure (`DELETE /api/v1/items/{item_id}`)**: Requires `X-Reporter-ID` matching `item.reporter_id` (`403` for non-owners, `404` for unknown items). Blocked with `409` while the item has a match in `VERIFYING`, `VERIFIED`, or `HANDOVER_SCHEDULED`. Otherwise, rejects `PENDING` matches, reopens counterpart items (`MATCHED` -> `OPEN` if no other active match exists), notifies the counterpart (`MATCH_WITHDRAWN`), deletes the stored photo via `StorageService.delete`, deletes the item record and its embedding, logs a structured `item_erased` INFO event without user text (and writes no `AgentEvent`), and returns `{"deleted": true, "item_id": "...", "image_deleted": bool}` with `Cache-Control: no-store`. Data remains stored until you delete it.

## Frontend & Accessibility (WCAG 2.1 AA/AAA)

- **Zero-bundler ES Modules**: Plain semantic HTML5, CSS custom properties, and 5 compact ES modules (`api.js`, `dom.js`, `views.js`, `views_info.js`, `app.js`, each under 300 lines) served from `backend/app/static/` with zero `innerHTML`, zero inline `<script>`/`<style>`, and zero inline `on*` handlers under strict CSP.
- **Landmarks & Navigation**: Skip-to-content link (`#main`), `<header>`, `<nav aria-label="Main">`, `<main id="main">`, `<footer>` (with `#privacy` link), sequential `h1 -> h2 -> h3` headings, accessible `404.html` (HTTP `404` HTML with CSP headers for unknown web paths like `/nope`), in-app `Page not found` view (updates `document.title` and focuses `<h2>` for unknown SPA hashes like `#unknown`), and automatic focus transfer on route changes and in-page delete confirmation (`Cancel` focused first, never `confirm()`).
- **Forms, Status & Imagery**: Every control has a `<label for>`, validation links via `aria-describedby` and `aria-invalid="true"`, async feedback uses polite `role="status"` and assertive `role="alert"` live regions, match scores render with native `<meter>` bars, and every item image uses its generated `alt_text`.
- **Keyboard, Contrast & Mobile**: High-contrast light/dark themes (`>= 4.5:1`), `3px` `:focus-visible` outlines, `@media (prefers-reduced-motion: reduce)`, `>= 44x44 px` touch targets, and responsive stacking down to `375 px` width.
- **First-Load Demo UX**: Click **Load demo data** on `#report` (`POST /api/v1/demo/seed`) to load 4 matching items (`demo-claimant` and `demo-finder`) and walk through matching, 3-question verification, PIN issuance, handover confirmation, and the 4-agent decision trace.
- **Browser & Static Audits**: Verified via `test_frontend_a11y.py` across `index.html`, `404.html`, `styles.css`, and all `js/*.js` modules, plus headless Chromium keyboard-only verification at `1280x800` and `375x812` across `#report` (consent validation focus-move to `#consent` and submission with `consent=true`), `#items` (in-page delete flow `Delete item` -> `Cancel` -> `Delete` -> `role="status"` announcement), `#unknown` (SPA 404 + `document.title` + `<h2>` focus), `/nope` (HTTP `404` HTML + CSP headers), and `#privacy` (footer link + keyboard navigation) with zero JS console errors, zero page errors, zero CSP violations, and zero horizontal overflow at `375 px`.

## Testing & Quality Metrics

- **80 automated unit & integration tests passing** (`97.20%` combined line + branch coverage across `backend/app/`: `98.70%` line coverage across `2,147` statements and `89.62%` branch coverage across `424` branches, with `[tool.coverage.run] branch = true, source = ["app"]`).
- Covers state machine transitions, matching engine boundaries (`-2 h` / `720 h` / `15 km`) and `ValueError` on mismatched vector lengths, image EXIF stripping, magic bytes, decompression bomb warnings/errors (`1x–2x` and `>2x` `MAX_IMAGE_PIXELS`), and truncated JPEGs, storage key traversal/symlink containment, PII redaction, prompt injection defense, PIN brute-force lockout (`423`), RFC 7807 error contracts, API/web/SPA 404 routes, server-enforced consent (`422`), item erasure (`DELETE /api/v1/items/{item_id}` with `403`/`404`/`409` and `MATCH_WITHDRAWN`), recursive HTTP privacy leak scans, mocked `GeminiAIClient` / `FirestoreRepository` / `GCSStorageService` / `GoogleMapsGeoService` (and lifespan client closure) adapters, and static HTML/CSS/JS WCAG & CSP audits.

## Local Run & Verification

```bash
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8080
```

Run lint, formatting, and the 97%+ line+branch coverage test suite:

```bash
cd backend
uv run ruff check .
uv run ruff format --check .
uv run pytest --cov --cov-fail-under=97 --cov-report=term-missing -q
```

## Cloud Run Deployment

```bash
gcloud run deploy lost-found-detective \
  --source . \
  --region asia-south1 \
  --allow-unauthenticated \
  --set-env-vars "ENV=prod,USE_FIRESTORE=true,GCP_PROJECT_ID=YOUR_GCP_PROJECT_ID,GCS_BUCKET_NAME=YOUR_GCS_BUCKET_NAME,GEMINI_API_KEY=YOUR_GEMINI_API_KEY,HANDOVER_PEPPER=YOUR_HANDOVER_PEPPER"
```

> For production hardening on Google Cloud, bind `GEMINI_API_KEY` and `HANDOVER_PEPPER` via `--set-secrets` from Secret Manager and set `ALLOWED_ORIGINS` to your deployed Cloud Run URL.

### Vercel Deployment

Deploy directly as a FastAPI project on Vercel by setting the **Root Directory** to `backend` (using `backend/.python-version` `3.12`, `backend/vercel.json`, `backend/pyproject.toml`, `backend/uv.lock`, and top-level `app` in `backend/app/main.py`):

- `ENV=prod`
- `USE_FIRESTORE=false`
- `GEMINI_API_KEY` (your Gemini API key)
- `HANDOVER_PEPPER` (64-character hex secret)

When `VERCEL` is set (or the configured storage path is not writable), `LocalStorageService` automatically falls back to `/tmp/lost-found-storage` via `tempfile.gettempdir()`.
