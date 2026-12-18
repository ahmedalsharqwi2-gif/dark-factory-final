# Exposure Service Stage 1 - Implementation Plan

## Overview
Build the Exposure service (Stage 1) conforming strictly to the specification in `/tmp/starfield/challenges/exposure/spec/stage-1.md`.

## Work Items
1. **Core Service Setup & Storage / Routing Framework**
   - Setup project structure in `stage-1/` (source code, Dockerfile, RUN.md).
   - Implement state management with persistent storage across container restarts.
   - Implement HTTP server, routing, authentication, and validation middleware.
2. **Business Logic: Releases, Advisories, Scans, Changes & Tokens**
   - Implement `/_test/reset`, `POST /tokens`, `POST /releases`, `POST /advisories`, `POST /advisories/{id}/exploited`, and `POST /deployments/{id}/scans`, `POST /deployments/{id}/changes`.
3. **Exposures, Plans, Summary & Idempotency**
   - Implement `GET /exposures`, `POST /plans`, `GET /summary`, `GET /_test/export`, `POST /_test/import`.
   - Implement strict idempotency handling, day rules, validation errors, risk calculation, and testing.
