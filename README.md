# The Lost & Found Detective

An AI-powered, privacy-first Lost & Found platform that matches `LOST` and `FOUND` items across text, attributes, photos, timestamps, and locations, then autonomously verifies ownership and coordinates safe-zone physical handovers in a single deployable container.

## Problem Alignment

People who lose or find an object want a fast, trustworthy match without exposing personal data, private photos, or identifying secrets to strangers.

- **Zero manual triage**: Reporting an item immediately triggers `IntakeAgent` and `MatcherAgent` inline within the same request (no Cloud Run background CPU throttling).
- **Blind ownership verification**: Subtle visual details extracted from `FOUND` photos and optional `private_note` hints stay inside `PrivateVaultTrait` records and are never returned by HTTP APIs. `VerifierAgent` challenges claimants with 3 generated questions without revealing the answers.
- **Accountable agent trail**: Every action across all four agents produces an immutable `AgentEvent` with latency and status (`SUCCESS`, `FALLBACK`, or `FAILED`) visible on `GET /api/v1/matches/{id}/trace`.

## Agent Flow

```mermaid
flowchart LR
    Report["Item Report (LOST / FOUND)"] --> Intake["IntakeAgent: PII Redact + Sanitize Image + Geocode + Embed"]
    Intake --> Matcher["MatcherAgent: Stage-1 Filter + Stage-2 Score + Explain"]
    Matcher -->|Score >= Threshold| NotifyMatch["Notify Finder & Claimant (MATCH_FOUND)"]
    NotifyMatch --> Verifier["VerifierAgent: 3 Blind Questions + Sandboxed Grade"]
    Verifier -->|Score >= 75| Coordinator["CoordinatorAgent: 6-Digit PIN + Safe Zone"]
    Verifier -->|2 Failures| Rejected["Match REJECTED & Items Reopened"]
    Coordinator --> Handover["Handover Confirm (Finder enters PIN)"]
    Handover --> Recovered["Items & Match RECOVERED"]
```

## Google Services & Adapter Architecture

| Capability | Production Adapter | Local / Test Adapter | Selection Condition |
| --- | --- | --- | --- |
| Multimodal AI & Embeddings | `GeminiAIClient` (`google-genai`, `gemini-2.5-flash`, `gemini-embedding-001`) | `FakeAIClient` | `GEMINI_API_KEY` non-empty |
| Persistence | `FirestoreRepository` (Native mode, single-field queries) | `InMemoryRepository` | `USE_FIRESTORE=true` & `GCP_PROJECT_ID` set |
| Image Storage | `GCSStorageService` (streamed via `/items/{id}/image`) | `LocalStorageService` | `GCS_BUCKET_NAME` set |
| Geocoding | `GoogleMapsGeoService` (shared `httpx.AsyncClient`) | `FallbackGeoService` | `GOOGLE_MAPS_API_KEY` set |
| Hosting & Config | Cloud Run + Secret Manager + Cloud Logging JSON stdout | Uvicorn + `.env` | Container runtime (`$PORT`, default `8080`) |

Active adapters are reported at `GET /health`.

## Security, Privacy & Accessibility

- **PII Redaction**: Emails, payment cards (13–19 digits, evaluated before Aadhaar), Aadhaar (4-4-4), Indian/E.164 phone numbers, and PAN identifiers are redacted before any Gemini call.
- **Image Guard**: Enforces a 5 MB payload limit (`413`), magic-byte checks for JPEG/PNG/WEBP (`400`), `25,000,000` pixel bomb cap, EXIF orientation transposition, 1280 px max dimension resize, and clean WEBP re-encoding without EXIF/GPS metadata.
- **Prompt Injection Defense**: Untrusted inputs are escaped and wrapped in `<user_input>...</user_input>` with explicit untrusted-data system instructions and strict Pydantic `response_schema` parsing; scores are clamped to `[0, 100]` in Python.
- **Handover PIN Security**: Cryptographic 6-digit PINs are HMAC-SHA256 hashed with a random per-handover salt and server `HANDOVER_PEPPER` (required when `ENV=prod`), expire after 48 hours (`410`), and lock after 5 failed attempts (`423`).
- **HTTP Hardening**: Security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, strict CSP, `X-Request-ID`), `Cache-Control: no-store` on `/verify/*` and `/handover/*`, sliding-window per-IP rate limiting (`429` + `Retry-After`), and RFC 7807 `application/problem+json` error payloads.
- **Accessibility**: Accessible `aria_summary` descriptions on matches and `alt_text` descriptions on images, plus semantic static UI served from `backend/app/static/`.

## Local Run

```bash
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8080
```

Open `http://localhost:8080` in your browser, or view API docs at `http://localhost:8080/docs`.

## Test & Lint Commands

```bash
cd backend
uv run ruff check .
uv run ruff format --check .
uv run pytest --cov=app --cov-fail-under=80 -q
```

## Cloud Run Deployment

```bash
gcloud run deploy lost-found-detective \
  --source . \
  --region asia-south1 \
  --allow-unauthenticated \
  --set-env-vars "ENV=prod,USE_FIRESTORE=true,GCP_PROJECT_ID=YOUR_PROJECT_ID,GCS_BUCKET_NAME=YOUR_BUCKET,ALLOWED_ORIGINS=https://YOUR_SERVICE_URL" \
  --set-secrets "GEMINI_API_KEY=GEMINI_API_KEY:latest,HANDOVER_PEPPER=HANDOVER_PEPPER:latest"
```
