# Care Plan Generator — Design Doc

2026-11-17

## Overview

Build a web app where a medical assistant enters a patient's clinical data once and gets a downloadable, LLM-drafted care plan per medication, replacing the 20–40 minutes a pharmacist spends writing each one by hand.

**Problem.** The pharmacy must produce a care plan per patient and medication for compliance and to be reimbursed by Medicare and pharma. The team is short-staffed and backlogged.

**Solution.** A form-driven intake app that validates and de-duplicates data, calls an LLM to draft the plan from the clinicals, and returns a `.txt` file. A reporting export serves pharma submissions.

**Goals**

- Cut care plan creation to minutes of data entry plus pharmacist review.
- Block bad data at the door: every field validated, integrity rules always enforced.
- Catch duplicate orders, patients and providers before they pollute the record.
- Production-ready: modular code, automated tests on critical logic, runs end-to-end out of the box.

**Non-goals (v1)**

- Replacing pharmacist review: output is a draft a clinician must check.
- EHR integration, SSO, role management beyond one user role, billing, e-prescribing.
- Editing a plan after generation (regenerate instead).

## Users and functional requirements

The user is a CVS Health worker (medical assistant or pharmacy staff) responsible for writing care plans. One user role in v1. One care plan is generated per medication, not per patient.

| # | Requirement | Priority |
| --- | --- | --- |
| F1 | Web form capturing all intake fields, with inline validation | Must |
| F2 | Detect duplicate orders: error or warning per rules below | Must |
| F3 | Detect duplicate patients: warning per rules below | Must |
| F4 | Enforce one record per provider (NPI unique); entered once, reused after | Must |
| F5 | Generate a care plan per medication via LLM with 4 sections | Must |
| F6 | Output as a `.txt` file | Must |
| F7 | Download button for the generated plan | Must |
| F8 | Export of orders and plans for pharma reporting (CSV) | Must |
| F9 | List of past patients, orders and plans | Should |
| F10 | Pharmacist review/sign-off status on each plan | Could |

## Business rules: duplicates, errors and warnings

An **error** blocks submission and cannot be overridden. A **warning** is shown with the matched record; the user must explicitly confirm to continue (server enforces the confirmation, not just the UI).

| Entity | Condition | Severity | Behavior |
| --- | --- | --- | --- |
| Order | Same patient + same medication + same day | Error | Reject; show the existing order |
| Order | Same patient + same medication + different day | Warning | Likely refill; ask to confirm |
| Patient | Same MRN, different name or birthday | Warning | Show existing record; confirm it is the same person or fix |
| Patient | Different MRN, same name + birthday | Warning | Show possible match; confirm it is a new patient |
| Provider | Same NPI, different name | Error | NPI is unique; reuse existing provider |
| Provider | Same NPI, same name | Info | Reuse existing provider silently |

**Integrity guarantees**

- MRN and NPI have database unique constraints; the same-day order rule is a unique index on (patient, medication, order date). Checks in code are for friendly messages, the database is the source of truth.
- Warning confirmation is carried as an explicit flag on the submit request, listing which warnings were acknowledged. Unacknowledged warnings return a conflict response, never a silent save.
- Name matching is normalized (trim, case-fold, collapse whitespace) before comparing.
- Patient and provider creation plus order insert happen in one transaction.

## Data model and validation

Three entities: Provider, Patient, Order (one order = one medication for one patient, and it owns one CarePlan). Validation runs twice from one shared schema: in the browser for fast feedback, and on the server as the authority.

| Field | Entity | Type | Validation |
| --- | --- | --- | --- |
| First name, last name | Patient | string | Required, trimmed, 1–80 chars, letters, spaces, hyphens, apostrophes |
| Date of birth | Patient | date | Required, valid date, not in the future (added: needed for duplicate rule) |
| MRN | Patient | string | Exactly 6 digits, unique |
| Referring provider name | Provider | string | Required, trimmed, 1–120 chars |
| Referring provider NPI | Provider | string | Exactly 10 digits, unique; Luhn check (NPI uses prefix 80840) |
| Primary diagnosis | Order | ICD-10 code | Required, ICD-10-CM format (e.g. `E11.9`), one value |
| Additional diagnoses | Order | list of ICD-10 | Optional, each valid format, no duplicates, none equal to primary |
| Medication name | Order | string | Required, 1–200 chars |
| Medication history | Order | list of strings | Optional, each non-empty, max 50 items |
| Patient records | Order | text or PDF | Required: pasted text (max 50k chars) or PDF (max 10 MB, type checked by content, text-extractable) |

**Storage notes**

- MRN and NPI are strings, never numbers, so leading zeros survive.
- ICD-10 is checked by format (`^[A-TV-Z][0-9][0-9AB](\.[0-9A-TV-Z]{1,4})?$`); a bundled code list for existence checks is a later option.
- Database: SQLite for out-of-the-box run, accessed through a repository layer so Postgres is a config change.
- The original PDF is kept on disk; extracted text is stored with the order for audit.

## Architecture and repo layout

A layered TypeScript monorepo: thin routes, business rules in services, SQL only in repositories, and the LLM behind an interface so tests and local runs never need a real key.

```mermaid
flowchart TD
    UI["Web UI (React + TypeScript)<br/>intake form, warning dialog, download, export"]
    API["HTTP API (Fastify)<br/>shared-schema validation, safe typed errors"]
    INTAKE["Intake service<br/>duplicate rules, provider reuse by NPI, one transaction"]
    EXPORT["Export service<br/>pharma CSV, date filter, read-only"]
    PLAN["Care plan service<br/>builds prompt, checks 4 sections, renders .txt"]
    ADAPTER["LLM adapter<br/>timeout and retry, swappable, no PHI in logs"]
    DB[("Repositories + SQLite<br/>unique indexes: NPI, MRN, one order per patient/drug/day")]
    LLM["LLM API (external)"]

    UI --> API
    API --> INTAKE
    API --> EXPORT
    API --> PLAN
    PLAN --> ADAPTER
    ADAPTER --> LLM
    INTAKE --> DB
    EXPORT --> DB
    PLAN --> DB
```

The UI never talks to the database or LLM; the intake service is the single path that writes patients, providers and orders.

```
care-plan-app/
├─ README.md, Makefile, .env.example    # one-command setup and run
├─ packages/shared/                     # Zod schemas, NPI/MRN/ICD-10 validators, error codes
├─ apps/api/src/
│  ├─ routes/                           # HTTP only: parse, call service, map errors
│  ├─ services/                         # intake, duplicates, carePlan, export
│  ├─ repositories/                     # SQL access and transactions
│  ├─ llm/                              # provider interface, prompt builder, real + fake adapters
│  ├─ errors/                           # typed errors to safe HTTP responses
│  └─ db/                               # schema, migrations, seed data
├─ apps/web/                            # React form, warning dialog, download, export
└─ tests/                               # unit, integration, end-to-end
```

**Stack decisions**

- TypeScript end to end so the same Zod schema validates in browser and server.
- SQLite for zero-setup runs; repository layer keeps Postgres a config change.
- `LLM_PROVIDER=fake` is the default when no API key is set, so the app runs end to end out of the box.
- Vitest for unit and integration tests, Playwright for one end-to-end happy path.

## Care plan generation

Each order produces one plain-text care plan with four fixed sections: Problem List, Goals, Pharmacist Interventions, Monitoring Plan.

**Flow**

1. Order passes validation and duplicate checks and is saved.
2. Care plan service builds a prompt from the diagnoses, medication, medication history and record text (PDF text extracted first).
3. LLM adapter calls the model with a timeout and limited retries.
4. Output is checked: all four headings present and non-empty. If not, one retry, then a clear failure the user can retry.
5. Plan is stored against the order and rendered to `.txt` for download.

**Output format**

```
CARE PLAN
Patient: <Last>, <First>   MRN: <6 digits>
Medication: <name>   Primary Dx: <ICD-10>
Referring provider: <name> (NPI <10 digits>)
Generated: <date>   DRAFT - requires pharmacist review

1. PROBLEM LIST
2. GOALS
3. PHARMACIST INTERVENTIONS
4. MONITORING PLAN
```

**Prompt design**

- System prompt fixes the role, the four-section structure, and the rule to use only facts present in the record and to write "not documented" rather than guess.
- Patient data goes in a delimited block treated as data, so text inside a record cannot change the instructions.
- Model name, temperature and prompt version are stored with each plan for audit.

**PHI safeguards**

- Patient data leaves the system only to the configured LLM provider, which must be covered by a BAA before real data is used.
- No PHI in application logs or error messages; logs carry order and plan IDs only.
- Every plan is labelled a draft for pharmacist review.

## API, web form and exports

| Endpoint | Purpose | Notable responses |
| --- | --- | --- |
| `POST /api/orders/check` | Dry run: validate and return errors and warnings, writes nothing | 200 with findings |
| `POST /api/orders` | Create patient, provider and order; body lists `acknowledgedWarnings` | 201 created; 409 unacknowledged warning; 409 same-day duplicate or NPI conflict; 422 invalid field |
| `POST /api/orders/:id/care-plan` | Generate (or regenerate) the plan | 200; 502 LLM failed, retryable |
| `GET /api/orders/:id/care-plan.txt` | Download the plan as a file | `text/plain` attachment |
| `GET /api/exports/orders.csv` | Pharma reporting export, with date-range filter | `text/csv` attachment |

**Web form behavior**

- Fields validate on blur and on submit with the same schema as the server; errors sit next to the field.
- Provider NPI is looked up as the user types; a known NPI fills the provider name and locks it.
- On submit the form calls the check endpoint. Errors block. Warnings open a dialog showing the matched record with "Continue" and "Go back".
- After creation, the page shows the order and a Generate care plan button, then a Download .txt button when ready.

**Pharma export columns (CSV)**

Order ID, order date, MRN, patient name, date of birth, medication, primary and additional diagnoses, provider name, provider NPI, care plan generated (yes/no), care plan generated at.

## Error handling, testing and run-out-of-the-box

**Error handling.** Every failure is a typed error with a stable code, mapped in one place to an HTTP status and a plain-language message. Users never see stack traces, SQL or raw LLM output; details go to logs without PHI. An LLM failure leaves the saved order intact and offers a retry.

| Class | Status | Example |
| --- | --- | --- |
| Validation | 422 | NPI has 9 digits; field-level messages returned |
| Business error | 409 | Same patient, drug and day; NPI already used by another name |
| Unacknowledged warning | 409 | Likely refill submitted without confirmation |
| Upstream failure | 502 | LLM timeout or malformed output; retryable |
| Unexpected | 500 | Generic message plus a request ID |

**Automated tests (critical logic first)**

- Unit: NPI Luhn, MRN, ICD-10 and name validators; duplicate order, patient and provider rule matrix, including boundary cases (midnight, case and whitespace differences).
- Unit: care plan output checker, prompt builder, CSV export formatting and escaping.
- Integration: API against a real temporary SQLite; unique constraints hold under concurrent submits; transaction rolls back on failure; LLM faked.
- End to end: one Playwright run from form to downloaded `.txt` with a warning confirmed.
- CI runs lint, type check and all tests on every push.

**Runs out of the box**

- `make setup && make dev` (or `docker compose up`) installs, migrates, seeds sample data and starts web and API.
- `.env.example` lists every setting; with no `ANTHROPIC_API_KEY` the fake LLM adapter returns a deterministic sample plan.
- `make test` runs the full suite; README covers setup, architecture and the rules table.

## Milestones and open questions

**Build order** (each step ends with its tests passing)

1. Scaffold: monorepo, shared schemas, DB schema with unique indexes, CI, one-command run.
2. Intake: validation, provider reuse by NPI, patient and order duplicate rules, check and create endpoints.
3. Web form: inline validation, warning dialog, order confirmation page.
4. Care plan: LLM adapter (fake and real), prompt, output checker, `.txt` download.
5. Export: pharma CSV with date filter; PDF record upload and text extraction.
6. Hardening: error mapping review, concurrency tests, end-to-end test, README.

**Open questions**

- [ ] Date of birth is not in the required input list but the patient duplicate rule needs it. Add it as a required field?
- [ ] Should same-day orders for the same drug be blocked even if the first was entered in error (needs a cancel/void path)?
- [ ] What columns does pharma require in the export? The list above is a placeholder.
- [ ] Which LLM provider and data agreement (BAA) is approved for real patient data?
- [ ] Do scanned PDFs (images, no text) need OCR in v1, or should they be rejected with a clear message?
- [ ] Is a login and audit trail needed before real PHI is entered, or does the pharmacy front this with its own access control?
