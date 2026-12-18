# Exposure Service - Stage 1 Implementation Plan

## Architecture Overview
The Exposure service is a backend API tracking software deployments, advisories, exposures, and upgrade plans. It uses persistent storage (surviving container restarts), robust idempotency tracking, time-based ordering (`day`), authentication tokens, and strict validation.

## Work Items

1. **Item 1: Core Framework, Storage, Auth, Idempotency, and Test/Health Endpoints**
   - Specification: `/tmp/starfield/challenges/exposure/spec/stage-1.md` (Sections 2, 4, 12, 13)
   - Owner: `@a7med851/implementer`
   - Acceptance: `/health` returns `200`, `POST /_test/reset`, `/_test/export`, `/_test/import` function correctly, persistence across restart works, bearer auth (`401`, `403`), idempotency (`422`, `409`, replay) works.

2. **Item 2: Token Management and Time Validation**
   - Specification: `/tmp/starfield/challenges/exposure/spec/stage-1.md` (Sections 3, 5)
   - Owner: `@a7med851/implementer`
   - Acceptance: `POST /tokens` creates/revokes tokens correctly; `stale_time` (`409`) enforced on requests with `day`.

3. **Item 3: Releases and Advisories**
   - Specification: `/tmp/starfield/challenges/exposure/spec/stage-1.md` (Sections 6, 7)
   - Owner: `@a7med851/implementer`
   - Acceptance: `POST /releases`, `POST /advisories`, `POST /advisories/{id}/exploited`, `GET /advisories/{id}` work according to rules and error codes.

4. **Item 4: Deployments, Scans, and Changes**
   - Specification: `/tmp/starfield/challenges/exposure/spec/stage-1.md` (Section 8)
   - Owner: `@a7med851/implementer`
   - Acceptance: `POST /deployments/{id}/scans`, `GET /deployments/{id}`, `POST /deployments/{id}/changes` operate correctly.

5. **Item 5: Exposures, Plans, Summary, and Risk Calculation**
   - Specification: `/tmp/starfield/challenges/exposure/spec/stage-1.md` (Sections 9, 10, 11, 14)
   - Owner: `@a7med851/implementer`
   - Acceptance: `GET /exposures`, `POST /plans`, `GET /summary` calculate exposures, weights, risk scores, and upgrade plans accurately.

6. **Item 6: Dockerfile and RUN.md**
   - Specification: `/tmp/starfield/challenges/exposure/spec/stage-1.md` (Section 2)
   - Owner: `@a7med851/implementer`
   - Acceptance: `Dockerfile` and `RUN.md` build and start the service with zero manual setup.

## Arch JSON
```json
{
  "kind": "layered",
  "title": "Exposure Service Architecture",
  "layers": [
    { "id": "api", "title": "HTTP API & Auth", "items": [
      { "id": "router", "label": "Express/FastAPI Router" },
      { "id": "auth_idemp", "label": "Auth & Idempotency" }
    ] },
    { "id": "logic", "title": "Business Logic", "items": [
      { "id": "exposure_engine", "label": "Exposures & Plans Engine" }
    ] },
    { "id": "storage", "title": "Persistent Storage", "items": [
      { "id": "db", "label": "Persistent Store" }
    ] }
  ],
  "flows": [
    { "from": "api", "to": "logic", "label": "Requests" },
    { "from": "logic", "to": "storage", "label": "State & Persistence" }
  ]
}
```
