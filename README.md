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
- **Image Guard**: Enforces a `5 MB` upload limit (`413`), magic-byte checks for JPEG/PNG/WEBP (`400`), `25,000,000` pixel bomb cap, EXIF orientation transposition, `1280 px` longest-side downscaling, and clean WEBP re-encoding with zero EXIF/GPS metadata.
- **Prompt Injection Defense**: Untrusted user strings are tag-escaped and wrapped in `<user_input>...</user_input>` with explicit untrusted-data system instructions, Pydantic `response_schema` structured outputs, and Python score clamping (`0–100`). Answers shorter than 2 characters score `0` without calling Gemini.
- **Handover PIN Security**: Cryptographic 6-digit PINs are HMAC-SHA256 hashed with a per-handover random salt and server `HANDOVER_PEPPER` (mandatory when `ENV=prod`), expire after 48 hours (`410`), and lock after 5 failed attempts (`423`).
- **HTTP & Container Hardening**: Every response includes `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, and `X-Request-ID`, plus `Cache-Control: no-store` on `/verify/*` and `/handover/*`, sliding-window IP rate limiting (`429` + `Retry-After`), RFC 7807 `application/problem+json` errors, and a non-root `python:3.12-slim` multi-stage `Dockerfile`.

## Frontend & Accessibility (WCAG 2.1 AA/AAA)

- **Zero-bundler ES Modules**: Plain semantic HTML5, CSS custom properties, and 3 compact ES modules (`api.js`, `views.js`, `app.js`, each under 300 lines) served from `backend/app/static/` with zero `innerHTML`, zero inline `<script>`/`<style>`, and zero inline `on*` handlers under strict CSP.
- **Landmarks & Navigation**: Skip-to-content link (`#main`), `<header>`, `<nav aria-label="Main">`, `<main id="main">`, `<footer>`, sequential `h1 -> h2 -> h3` headings, and automatic focus transfer on route changes.
- **Forms, Status & Imagery**: Every control has a `<label for>`, validation links via `aria-describedby` and `aria-invalid="true"`, async feedback uses polite `role="status"` and assertive `role="alert"` live regions, match scores render with native `<meter>` bars, and every item image uses its generated `alt_text`.
- **Keyboard, Contrast & Mobile**: High-contrast light/dark themes (`>= 4.5:1`), `3px` `:focus-visible` outlines, `@media (prefers-reduced-motion: reduce)`, `>= 44x44 px` touch targets, and responsive stacking down to `375 px` width.
- **First-Load Demo UX**: Click **Load demo data** on `#report` (`POST /api/v1/demo/seed`) to load 4 matching items (`demo-claimant` and `demo-finder`) and walk through matching, 3-question verification, PIN issuance, handover confirmation, and the 4-agent decision trace.
- **Live Browser Verification**: Verified in headless Chromium at `1280x800` (desktop) and `375x812` (mobile) across all views (`#report`, `#items`, `#matches`, `#verify`, `#handover`, `#trace`, `#notifications`) with zero console errors, zero HTTP >= 400 responses, zero CSP violations, zero horizontal overflow (`scrollWidth == innerWidth`), `>= 44x44 px` touch targets, `>= 16 px` input font sizes, `prefers-reduced-motion: reduce` (`animationName: none`), and full keyboard-only skip-link (`#main`), focus-transfer, verification, PIN copy, handover, and mark-read flows.

## Testing & Quality Metrics

- **71 automated unit & integration tests passing** (`97.01%` total coverage across `backend/app/`).
- Covers state machine transitions, matching engine boundaries (`-2 h` / `720 h` / `15 km`), image EXIF stripping & magic bytes, PII redaction, prompt injection defense, PIN brute-force lockout (`423`), RFC 7807 error contracts, recursive HTTP privacy leak scans, mocked `GeminiAIClient` / `FirestoreRepository` / `GCSStorageService` / `GoogleMapsGeoService` adapters, and static HTML/CSS/JS WCAG & CSP audits.

## Local Run & Verification

```bash
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8080
```

Run lint, formatting, and the 90%+ coverage test suite:

```bash
cd backend
uv run ruff check .
uv run ruff format --check .
uv run pytest --cov=app --cov-fail-under=90 -v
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
