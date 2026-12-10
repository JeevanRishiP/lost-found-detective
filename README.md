# The Lost & Found Detective

An AI-powered, privacy-first Lost & Found platform that matches `LOST` and `FOUND` items across photos, descriptions, attributes, timestamps, and locations, then autonomously verifies ownership and coordinates safe-zone physical handovers.

## 1. Chosen Vertical & Problem Statement

- **Vertical:** **The Lost & Found Detective** (Civic & Campus Recovery / Trust-and-Safety AI).
- **Target Personas:** University campus and public-venue **finders** (students, visitors, front-desk staff) reporting found property, and **item owners (claimants)** trying to recover lost belongings safely.
- **Problem Solved:** Traditional lost-and-found boards fail at three points: text/photo matching across noisy descriptions is slow, raw uploads and descriptions leak sensitive PII and EXIF/GPS metadata, and publishing detailed photos lets opportunistic strangers falsely claim items. Lost & Found Detective automates cross-modal matching while isolating hidden identifying traits behind a blind verification gate and a PIN-confirmed public safe-zone handover.

## 2. Approach & Contextual Decision Logic

Four specialized agents coordinate recovery from report to physical return, making deterministic guard decisions from item, spatial, temporal, and verification context:

1. **`IntakeAgent` (Privacy Guard & Multimodal Indexing):**
   - **Pre-LLM PII Redaction:** Scans title, description, and optional `private_note` for emails, 13–19 digit payment cards (evaluated before Aadhaar), `4-4-4` Aadhaar numbers, E.164 / Indian 10-digit phones, and PAN IDs (`pii_redacted_count` tracked) before any Gemini call or persistence.
   - **Non-Blocking Image Guard:** Enforces the `5 MB` upload cap (`413`) prior to Pillow decode, checks JPEG/PNG/WEBP magic bytes and a `25,000,000`-pixel decompression-bomb limit (`400`), transposes EXIF orientation, downscales longest side to `<= 1280 px`, and re-encodes stripped WEBP bytes off the event loop via `asyncio.to_thread(...)`.
   - **Private Vault Isolation:** Subtle visual traits extracted from `FOUND` photos plus optional finder `private_note` hints are stored solely in `PrivateVaultTrait` records and stripped from `PublicItemResponse` (`extra="forbid"`). `LOST` reports never store private vault traits.
2. **`MatcherAgent` (Spatio-Temporal Pruning + Hybrid Scoring):**
   - Runs **inline inside `POST /api/v1/items`** so Cloud Run never throttles post-response background tasks.
   - **Stage 1 Deterministic Pruning (before vector scoring):** Filters by opposite type (`LOST`/`FOUND`), active status (`OPEN`/`MATCHED`), compatible category (`OTHER` cross-matches), time window (`-2 h` to `+720 h`), and Haversine radius (`<= 15 km`).
   - **Stage 2 Hybrid Scoring:** Computes `0.55 * semantic_cosine + 0.20 * normalized_attributes + 0.15 * geo_proximity + 0.10 * time_proximity` (`168 h` decay), keeping up to top `3` matches `>= MATCH_THRESHOLD` (`0.70`), generating public-only match rationales, and emitting `MATCH_FOUND` notifications to both parties.
3. **`VerifierAgent` (Blind Ownership Challenge & Anti-Fraud):**
   - Generates 3 open-ended verification questions from hidden `PrivateVaultTrait`s without exposing trait descriptions.
   - Grades claimant answers inside `<user_input>` prompt sandboxing (`0–100`, pass threshold `>= 75`, structured `GradingResult` JSON schema); answers shorter than `2` characters deterministically score `0` without invoking Gemini.
   - **2-Attempt Anti-Fraud Limit:** Two failed attempts transition the match to `REJECTED` and reopen items with no other active matches back to `OPEN`.
4. **`CoordinatorAgent` (Safe-Zone Routing & Hashed PIN Handover):**
   - Picks the nearest verified public safe zone via Haversine distance.
   - Generates a cryptographic 6-digit PIN stored only as a per-handover salted HMAC-SHA256 hash (`HANDOVER_PEPPER`), revealed once to the verified Claimant.
   - Enforces a **48-hour expiry** (`410 Gone`) and **5-attempt lockout** (`423 Locked`) when the Finder confirms physical return (`RECOVERED`).
5. **Deterministic Fallback on AI Timeout/Failure:**
   - Every `google-genai` call uses `run_with_timeout_and_retry` (`15.0 s` timeout, `1` retry) and falls back cleanly to `FakeAIClient` heuristics, logging `FALLBACK` in the immutable `AgentEvent` trace.

## 3. How the Solution Works

```mermaid
flowchart LR
    Report["Item Report (LOST / FOUND)"] --> Intake["IntakeAgent: PII Redact + Async Image Guard + Geocode + Embed"]
    Intake --> Stage1["Matching Engine Stage 1: Category, -2h..720h Window, <=15km Haversine"]
    Stage1 --> Stage2["Matching Engine Stage 2: 0.55 Semantic + 0.20 Attr + 0.15 Geo + 0.10 Time"]
    Stage2 --> Matcher["MatcherAgent: Public Match Rationale + Notify Finder & Claimant"]
    Matcher --> Verifier["VerifierAgent: 3 Blind Questions + Sandboxed Grading (0-100)"]
    Verifier -->|"Score >= 75"| Coordinator["CoordinatorAgent: Salted HMAC 6-Digit PIN + Safe Zone"]
    Verifier -->|"2 Failed Attempts"| Rejected["Match REJECTED & Items Reopened"]
    Coordinator --> Handover["Handover Confirm (Finder Enters Claimant PIN)"]
    Handover --> Recovered["Match & Items RECOVERED"]
```

### End-to-End API & UI Flow

1. **Guided Case or Report (`#home` / `#report`):** Click **Try a guided case** on **Recovery desk** (or **Load demo data** under **Help**, `POST /api/v1/demo/seed`) to create 4 matching items (`demo-claimant` and `demo-finder`), or submit `POST /api/v1/items` with `consent=true` (and optional photo / `private_note`).
2. **Inspect Item & Candidate Matches (`#items/{id}` / `#matches/{id}`):** View Lost/Found comparison cards, `<meter>` + yellow confidence pill, icon evidence chips, and human-friendly match rationales via `GET /api/v1/items/{item_id}/matches`.
3. **Blind Ownership Verification (`#verify/{match_id}` or modal sheet):** Claimant answers 3 blind questions (`POST /api/v1/matches/{match_id}/verify/start` & `/verify/submit`). Passing (`>= 75`) reveals a one-time 6-digit PIN (with copy, full-screen, and print views) and safe-zone coordinates.
4. **Safe-Zone Physical Return (`#handover/{match_id}`):** Finder enters the Claimant's 6-digit PIN (`POST /api/v1/matches/{match_id}/handover/confirm`) to transition the match and both items to `RECOVERED`.
5. **Audit & Erasure (`#trace/{match_id}`, `DELETE /api/v1/items/{item_id}`):** Inspect the chronological 4-agent decision trace (`GET /api/v1/matches/{match_id}/trace`), or erase an item, its embedding, and its stored photo when not locked in active verification/handover.

### Google Services & Adapter Matrix

| Google Service | Production Adapter | Local / Test Adapter | Selection Rule |
| --- | --- | --- | --- |
| Gemini (`google-genai`, `gemini-2.5-flash`, `gemini-embedding-001`) | `GeminiAIClient` | `FakeAIClient` | `GEMINI_API_KEY` set |
| Cloud Firestore (Native Mode) | `FirestoreRepository` (single-field queries) | `InMemoryRepository` | `USE_FIRESTORE=true` & `GCP_PROJECT_ID` set |
| Cloud Storage | `GCSStorageService` (off-loop `asyncio.to_thread`, streamed via API) | `LocalStorageService` (off-loop `asyncio.to_thread`) | `GCS_BUCKET_NAME` set |
| Google Maps Geocoding API | `GoogleMapsGeoService` (shared `httpx.AsyncClient`) | `FallbackGeoService` | `GOOGLE_MAPS_API_KEY` set |
| Cloud Run & Secret Manager | Single non-root container (`$PORT`) + JSON stdout | Uvicorn + `.env` | Runtime environment |

Active adapters are exposed at `GET /health` and verified for readiness at `GET /ready`.

## 4. Assumptions Made

- **Frictionless Pseudonymous Identity:** Uses a pseudonymous `X-Reporter-ID` header and UI **Your ID** field (defaulting to `demo-claimant` / `demo-finder`) instead of mandatory account signup/login so evaluators can test both claimant and finder flows end-to-end immediately; production deployments would bind user IDs to verified OAuth/JWT tokens.
- **Vercel Demo vs. Cloud Run Persistence:** The Vercel evaluation deployment (`https://lost-found-detective-beige.vercel.app`) uses `InMemoryRepository` and `/tmp/lost-found-storage` fallback (`USE_FIRESTORE=false`) for zero-friction serverless evaluation, whereas Cloud Run production uses persistent Cloud Firestore (`USE_FIRESTORE=true`) and Google Cloud Storage (`GCS_BUCKET_NAME`).
- **Campus/City-Scale Spatio-Temporal Defaults:** Stage-1 pruning bounds (`<= 15 km` Haversine radius, `-2 h` to `+720 h` window, `168 h` temporal decay, and static fallback campus landmarks when `GOOGLE_MAPS_API_KEY` is unset) assume campus or local city-scale recovery events.
- **Regex-Based Pre-LLM PII Redaction:** Automated redaction targets common email, payment card (`13–19` digits), `4-4-4` Aadhaar, E.164 / Indian 10-digit phone, and PAN patterns prior to Gemini calls; unstructured personal identifiers without standard formats are not guaranteed to match.
- **DPDP Act Design Alignment:** Consent gating (`consent=true`), Private Vault minimization, and item erasure (`DELETE /api/v1/items/{item_id}`) are designed around India's DPDP Act principles (consent, purpose limitation, erasure) rather than claiming formal legal compliance certification.

## 5. Security, Privacy, Performance & Accessibility

- **HTTP & Transport Hardening:** `GZipMiddleware(minimum_size=500)`, `Cache-Control: public, max-age=3600` on `/styles.css` and `/js/*.js` (status `< 400`), `Cache-Control: no-store` on `/verify/*`, `/handover/*`, and `DELETE /api/v1/items/*`, `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`, `Strict-Transport-Security: max-age=31536000; includeSubDomains` when `ENV=prod`, `X-Request-ID` correlation, sliding-window IP rate limiting (`429` + `Retry-After`), RFC 7807 `application/problem+json` errors, and non-root `python:3.12-slim` multi-stage `Dockerfile`.
- **Prompt Injection Defense:** Untrusted strings are tag-escaped and wrapped in `<user_input>...</user_input>` with explicit untrusted-data instructions, strict Pydantic `response_schema`, and server-side `[0, 100]` score clamping.
- **Right to Erasure (`DELETE /api/v1/items/{item_id}`):** Enforces `X-Reporter-ID == item.reporter_id` (`403` otherwise, `404` if missing), blocks with `409` while any match is `VERIFYING`, `VERIFIED`, or `HANDOVER_SCHEDULED`, withdraws `PENDING` matches and notifies counterparts (`MATCH_WITHDRAWN`), deletes stored WEBP blobs via `StorageService.delete`, removes the item + embedding, and logs a clean `item_erased` event with zero user text.
- **WCAG 2.2 AA Zero-Bundler Frontend ("Clear Glass"):** Semantic HTML5 + CSS custom properties + modular ES modules (`api.js`, `dom.js`, `components.js`, `motion.js`, `a11y-prefs.js`, `labels.js`, `shell.js`, `shortcuts.js`, `guided-case.js`, `router.js`, `app.js`, and `views/*.js`, each `< 300` lines) with zero `innerHTML`, zero inline `<script>`/`<style>`/`on*` handlers, accessible `404.html` + SPA `#unknown` view, `role="status"` / `role="alert"` live regions, `:focus-visible` outlines, and `>= 44x44 px` touch targets (`48 px` mobile bottom tab bar) down to `375 px`.

## Design system

- **Thesis ("Clear Glass"):** Apple-inspired layered interface in [styles.css](backend/app/static/styles.css) where translucent glass (`backdrop-filter: blur(24px) saturate(180%)`) is strictly confined to floating navigation chrome (desktop/tablet sidebar, slim sticky top bar, mobile bottom tab bar, `<dialog>` modal sheet headers, popovers, and toasts), while all reading, forms, and match cards stay on solid high-contrast surfaces.
- **Themes & Tokens:** Light default (`#F5F5F7` canvas, `#FFFFFF` solid surface, `#1D1D1F` ink, `#0066CC` action tint) and dark mode (`#000000` / `#1C1C1E` / `#F5F5F7` / `#4DA3FF`), controlled via a persistent `System / Light / Dark` Appearance selector. Signature `#FFC629` yellow is reserved solely for the brand mark and match confidence score pill (always paired with `#1D1D1F` ink).
- **Typography & Scale:** Native system sans (`-apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, system-ui, sans-serif`) and monospace stacks (`ui-monospace, "SF Mono", Menlo, Consolas, monospace`) with zero external font fetches, `1.0625 rem` body text, and fluid `clamp(2.25rem, 1.5rem + 3vw, 3.5rem)` page titles.
- **Glass Fallbacks & Motion:** Automatic solid-surface + 2 px border fallbacks under `@supports not (backdrop-filter: blur(1px))`, `prefers-reduced-transparency: reduce`, `prefers-contrast: more`, `forced-colors: active`, and in-app overrides; View Transitions API route swaps with instant fallback and `transform`/`opacity`-only motion tokens (`140 ms`, `240 ms`, `360 ms`).

## Accessibility

- **Standard Targeted:** **WCAG 2.2 Level AA** (also satisfies EN 301 549 web clauses and India's GIGW 3.0 accessibility expectations).
- **User Controls (`#accessibility`):** Persistent `localStorage` preferences on `<html>` `data-*` attributes for **Text size** (`100% / 125% / 150% / 200%` reflowable without horizontal scroll), **High contrast** (`>= 7:1` ink, 2 px borders, solid surfaces), **Reduce motion** & **Reduce transparency** (`System / On / Off` overrides), **Readable spacing** (`line-height: 1.8`, `letter-spacing: 0.05em`, `word-spacing: 0.12em`, `2x` paragraph spacing), **Underline all links**, and a **Keyboard shortcuts** disable toggle (WCAG 2.1.4).
- **Navigation, Forms & Modals:** Skip link (`#main`), `scroll-padding` bar clearance (WCAG 2.4.11), `Alt`/Option + letter shortcuts + `?` help dialog, Web Speech dictation (progressive enhancement), touch camera capture, polite 80%/100% character counter announcements, blur validation + clickable error summary, `<dialog>.showModal()` Verify sheet with `Esc` focus restoration, and accessible `"More"` menu buttons (`aria-haspopup="menu"`).
- **How Tested:** Automated static/CSP/WCAG audits via `backend/tests/unit/test_frontend_a11y.py` plus live headless Chromium + `axe-core` runs across all routes at `1280x800` and `375x812` in light/dark themes, `200%` text size, high contrast, `reducedMotion: 'reduce'`, and a full keyboard-only pass of the 6-step Guided Case.

## Credits

- **Heading Word Reveal (`backend/app/static/vendor/codrops-text-reveal/`):** Ported from [codrops/TextBlockTransitions](https://github.com/codrops/TextBlockTransitions) (**MIT License**) without GSAP, using pure DOM word wrappers and CSSOM `--word-i` custom properties (`opacity: 1` at `t=0`, disabled under reduced motion).
- **Card Entry & View Transitions (`backend/app/static/vendor/codrops-card-transitions/`):** Ported from [codrops/astro-shop-view-transitions](https://github.com/codrops/astro-shop-view-transitions) (**MIT License**) as CSP-safe CSS classes (`--card-i` stagger and `prefers-reduced-motion` guard).

## 6. Testing & Quality Metrics

- **83 automated unit & integration tests passing** (`97.26%` combined line + branch coverage across `backend/app/`: `98.72%` statement coverage across `2,191` statements and `89.91%` branch coverage across `436` branches, zero `# pragma: no cover`).
- Static verification passes with `ruff check .`, `ruff format --check .`, `mypy app --ignore-missing-imports`, `uv lock --check`, and `test_frontend_a11y.py` HTML/CSS/JS WCAG & CSP audits.

## Local Run & Verification

```bash
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8080
```

Run lint, formatting, type-check, and the 97%+ line+branch coverage suite:

```bash
cd backend
uv run ruff check .
uv run ruff format --check .
uv run --with mypy mypy app --ignore-missing-imports
uv run pytest --cov --cov-fail-under=97 --cov-report=term-missing -q
```

## Cloud Run & Vercel Deployment

```bash
gcloud run deploy lost-found-detective \
  --source . \
  --region asia-south1 \
  --allow-unauthenticated \
  --set-env-vars "ENV=prod,USE_FIRESTORE=true,GCP_PROJECT_ID=YOUR_GCP_PROJECT_ID,GCS_BUCKET_NAME=YOUR_GCS_BUCKET_NAME,GEMINI_API_KEY=YOUR_GEMINI_API_KEY,HANDOVER_PEPPER=YOUR_HANDOVER_PEPPER"
```

> Bind `GEMINI_API_KEY` and `HANDOVER_PEPPER` via `--set-secrets` from Secret Manager and set `ALLOWED_ORIGINS` to your deployed Cloud Run URL.

For **Vercel** deployment, set **Root Directory** to `backend` (using `backend/.python-version` `3.12`, `backend/vercel.json`, `backend/pyproject.toml`, `backend/uv.lock`, and `app` in `backend/app/main.py`) with `ENV=prod`, `USE_FIRESTORE=false`, `GEMINI_API_KEY`, and `HANDOVER_PEPPER`. When `VERCEL` is set (or the configured storage path is not writable), `LocalStorageService` falls back to `/tmp/lost-found-storage` via `tempfile.gettempdir()`.
