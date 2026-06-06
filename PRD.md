# Artifact Registry — Product Requirements Document

**Version:** 1.0  
**Status:** Draft  
**Author:** Engineering  
**Last Updated:** 2026-06-06

---

## 1. Background & Motivation

Many software and data platforms accumulate artifact management logic that becomes tightly coupled to a specific host application (e.g., Ritoo, aida). This coupling makes the registry hard to reuse, test, or evolve independently.

This document specifies a **standalone, reusable Artifact Registry** that:

- Runs as an independent service with its own persistence layer and API.
- Has zero runtime dependencies on Ritoo, aida, or any other host application.
- Exposes a clean contract (REST + Python SDK) that any consumer can integrate with.
- Enforces governance policies at the query and write layer with structured violations.
- Ships with a conversational frontend (chatbot) powered by Claude that can ingest user data and generate + execute registry operations.

---

## 2. Goals

| # | Goal |
|---|------|
| G1 | Provide a versioned, typed registry for any artifact (software builds, datasets, ML models, config bundles, documents). |
| G2 | Enforce schema validation and policy rules; surface violations as first-class objects, not silent failures. |
| G3 | Ship sample data, a sample query library (valid and policy-violating), and a full test suite that any developer can run locally. |
| G4 | Provide a chatbot UI that accepts natural-language descriptions of artifacts, generates registry API calls, and executes them. |
| G5 | Be deployable as a standalone Docker service with a single `docker compose up`. |

## 3. Non-Goals

- This service does not store artifact binaries. It stores **metadata and lineage**; binaries live in a blob store (S3, GCS, Azure Blob) referenced by URI.
- This service does not replicate or replace Ritoo/aida logic. It exposes a clean API they can call if needed.
- Multi-tenancy beyond namespace-level isolation is out of scope for v1.

---

## 4. Core Concepts

| Concept | Description |
|---------|-------------|
| **Artifact** | A versioned, typed unit of output: a software build, a dataset snapshot, an ML model, a config bundle, etc. |
| **ArtifactType** | A schema definition: required fields, allowed field types, retention policies, access policies. |
| **Version** | A specific immutable snapshot of an artifact. Versions are SemVer strings or auto-incrementing integers. |
| **Tag** | An arbitrary key-value label attached to an artifact or version (e.g. `env=prod`, `team=mlops`). |
| **Lineage** | A directed edge between artifact versions: `derived_from`, `depends_on`, `replaces`. |
| **Policy** | A named rule evaluated at read or write time. Violations are returned in a structured `PolicyViolation` response. |
| **Query** | A structured request against the registry: filter by type, tag, status, version range, lineage depth. |

---

## 5. Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     Docker Compose Stack                     │
│                                                             │
│  ┌──────────────┐    ┌──────────────┐    ┌───────────────┐ │
│  │  React UI    │◄──►│  FastAPI     │◄──►│  PostgreSQL   │ │
│  │  (Chatbot +  │    │  Backend     │    │  (metadata,   │ │
│  │   Explorer)  │    │  :8000       │    │   policies)   │ │
│  │  :3000       │    │              │    │  :5432        │ │
│  └──────────────┘    └──────┬───────┘    └───────────────┘ │
│                             │                               │
│                    ┌────────▼────────┐                      │
│                    │  Claude API     │                      │
│                    │  (chatbot NL →  │                      │
│                    │   code gen)     │                      │
│                    └─────────────────┘                      │
└─────────────────────────────────────────────────────────────┘
```

### Component Responsibilities

**FastAPI Backend (`/api/v1/`)**  
- CRUD for ArtifactTypes, Artifacts, Versions, Tags, Lineage.
- Policy engine: evaluates policies on every read/write; returns `PolicyViolation` objects instead of raising HTTP 4xx (so callers can decide how to handle).
- `/api/v1/query` — structured query endpoint with filter, sort, pagination.
- `/api/v1/chat` — streaming endpoint consumed by the chatbot UI; accepts natural-language prompts, calls Claude, streams back generated code + execution results.

**PostgreSQL**  
- Single source of truth for metadata.
- SQLite swapped in for unit/integration tests (via environment variable).

**React Frontend**  
- **Registry Explorer**: browse artifacts by type, tag, lineage graph view.
- **Query Builder**: form-based structured query builder; shows policy violations inline.
- **Chatbot Panel**: full-page chat interface; user describes what they want; assistant generates Python/SQL code, shows it in a diff block, then executes it and shows results.

---

## 6. Data Model

### 6.1 artifact_types

```sql
CREATE TABLE artifact_types (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name          VARCHAR(128) UNIQUE NOT NULL,         -- e.g. "ml_model", "dataset"
    description   TEXT,
    schema        JSONB NOT NULL,                       -- JSON Schema for artifact fields
    policies      JSONB NOT NULL DEFAULT '[]',          -- array of Policy objects
    retention_days INTEGER,                             -- NULL = keep forever
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

### 6.2 artifacts

```sql
CREATE TABLE artifacts (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    type_id       UUID NOT NULL REFERENCES artifact_types(id),
    name          VARCHAR(256) NOT NULL,
    namespace     VARCHAR(128) NOT NULL DEFAULT 'default',
    status        VARCHAR(32) NOT NULL DEFAULT 'active',  -- active | deprecated | archived
    metadata      JSONB NOT NULL DEFAULT '{}',
    created_by    VARCHAR(256),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (namespace, name, type_id)
);
```

### 6.3 artifact_versions

```sql
CREATE TABLE artifact_versions (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    artifact_id   UUID NOT NULL REFERENCES artifacts(id) ON DELETE CASCADE,
    version       VARCHAR(64) NOT NULL,                 -- SemVer or integer string
    uri           TEXT,                                 -- blob store URI (optional)
    checksum      VARCHAR(128),
    size_bytes    BIGINT,
    metadata      JSONB NOT NULL DEFAULT '{}',
    is_latest     BOOLEAN NOT NULL DEFAULT FALSE,
    created_by    VARCHAR(256),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (artifact_id, version)
);
```

### 6.4 tags

```sql
CREATE TABLE tags (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    artifact_id   UUID REFERENCES artifacts(id) ON DELETE CASCADE,
    version_id    UUID REFERENCES artifact_versions(id) ON DELETE CASCADE,
    key           VARCHAR(128) NOT NULL,
    value         VARCHAR(256) NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (artifact_id IS NOT NULL OR version_id IS NOT NULL)
);
```

### 6.5 lineage

```sql
CREATE TABLE lineage (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id     UUID NOT NULL REFERENCES artifact_versions(id) ON DELETE CASCADE,
    target_id     UUID NOT NULL REFERENCES artifact_versions(id) ON DELETE CASCADE,
    relationship  VARCHAR(64) NOT NULL,                 -- derived_from | depends_on | replaces
    metadata      JSONB NOT NULL DEFAULT '{}',
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (source_id, target_id, relationship)
);
```

### 6.6 policy_violations (audit log)

```sql
CREATE TABLE policy_violations (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    policy_name   VARCHAR(128) NOT NULL,
    artifact_id   UUID REFERENCES artifacts(id),
    version_id    UUID REFERENCES artifact_versions(id),
    query_payload JSONB,
    message       TEXT NOT NULL,
    severity      VARCHAR(16) NOT NULL DEFAULT 'warn',  -- info | warn | error
    created_by    VARCHAR(256),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

---

## 7. API Design

### Base URL: `/api/v1`

### 7.1 Artifact Types

| Method | Path | Description |
|--------|------|-------------|
| GET | `/artifact-types` | List all types |
| POST | `/artifact-types` | Create a new type |
| GET | `/artifact-types/{id}` | Get a type by ID |
| PUT | `/artifact-types/{id}` | Update a type |
| DELETE | `/artifact-types/{id}` | Delete a type (only if no artifacts reference it) |

### 7.2 Artifacts

| Method | Path | Description |
|--------|------|-------------|
| GET | `/artifacts` | List artifacts (filter: type, namespace, status, tags) |
| POST | `/artifacts` | Register a new artifact |
| GET | `/artifacts/{id}` | Get artifact + all versions |
| PATCH | `/artifacts/{id}` | Update artifact status/metadata |
| DELETE | `/artifacts/{id}` | Soft-delete (sets status=archived) |

### 7.3 Versions

| Method | Path | Description |
|--------|------|-------------|
| GET | `/artifacts/{id}/versions` | List all versions |
| POST | `/artifacts/{id}/versions` | Publish a new version |
| GET | `/artifacts/{id}/versions/{version}` | Get a specific version |
| PATCH | `/artifacts/{id}/versions/{version}/promote` | Set `is_latest = true` |

### 7.4 Tags

| Method | Path | Description |
|--------|------|-------------|
| POST | `/artifacts/{id}/tags` | Attach tags to an artifact |
| DELETE | `/artifacts/{id}/tags` | Remove tags |
| POST | `/versions/{id}/tags` | Attach tags to a version |

### 7.5 Lineage

| Method | Path | Description |
|--------|------|-------------|
| POST | `/lineage` | Record a lineage edge |
| GET | `/lineage/{version_id}/upstream` | Traverse upstream dependencies |
| GET | `/lineage/{version_id}/downstream` | Traverse downstream dependents |

### 7.6 Queries

| Method | Path | Description |
|--------|------|-------------|
| POST | `/query` | Execute a structured registry query |
| GET | `/query/violations` | Retrieve recent policy violations |

**Query Request Body:**

```json
{
  "filters": {
    "type": "ml_model",
    "namespace": "prod",
    "status": ["active"],
    "tags": {"env": "prod"},
    "version_range": {"min": "1.0.0", "max": "2.0.0"},
    "created_after": "2025-01-01T00:00:00Z"
  },
  "include_lineage": false,
  "page": 1,
  "page_size": 50,
  "sort_by": "created_at",
  "sort_order": "desc"
}
```

**Query Response:**

```json
{
  "results": [...],
  "total": 42,
  "page": 1,
  "violations": [
    {
      "policy_name": "no_deprecated_query",
      "severity": "warn",
      "message": "Query includes deprecated artifacts; set include_deprecated=false to suppress."
    }
  ]
}
```

### 7.7 Chat (Streaming)

| Method | Path | Description |
|--------|------|-------------|
| POST | `/chat` | Send a message; returns SSE stream |

**Request:**

```json
{
  "message": "Find all ml_model artifacts tagged env=prod created in the last 30 days",
  "conversation_id": "uuid",
  "execute": true
}
```

**SSE Stream events:**

```
event: thinking
data: {"text": "I'll construct a registry query for..."}

event: code
data: {"language": "python", "code": "registry.query(filters={...})"}

event: result
data: {"artifacts": [...], "violations": [...]}

event: summary
data: {"text": "Found 7 ml_model artifacts matching your criteria."}
```

---

## 8. Policy Engine

Policies are defined per `ArtifactType` as JSON rules. The engine evaluates them on every read and write operation. Violations are returned in the response rather than causing HTTP errors (callers decide whether to block or warn).

### Policy Rule Schema

```json
{
  "name": "require_owner_tag",
  "description": "All artifacts of this type must have an 'owner' tag.",
  "trigger": "on_write",
  "severity": "error",
  "rule": {
    "type": "required_tag",
    "key": "owner"
  }
}
```

### Built-in Rule Types

| Rule Type | Parameters | Description |
|-----------|------------|-------------|
| `required_tag` | `key` | Tag key must be present |
| `tag_value_in` | `key`, `allowed_values[]` | Tag value must be in the allowed set |
| `no_deprecated_read` | — | Querying deprecated artifacts triggers a warning |
| `version_semver` | — | Version strings must be valid SemVer |
| `max_versions` | `limit` | Artifact cannot have more than N versions |
| `field_required` | `field_path` | A metadata field must be present |
| `field_pattern` | `field_path`, `pattern` | A metadata field must match a regex |
| `retention_enforced` | — | Versions older than `retention_days` trigger a warn |

---

## 9. Sample Data

The seed script (`seed_data.py`) populates the registry with a realistic multi-domain dataset.

### ArtifactTypes

| Name | Schema Fields | Policies |
|------|--------------|----------|
| `ml_model` | `framework`, `accuracy`, `training_dataset_uri` | `require_owner_tag`, `version_semver`, `no_deprecated_read` |
| `dataset` | `row_count`, `format`, `source_uri` | `require_owner_tag`, `field_required:format` |
| `service_build` | `git_sha`, `branch`, `ci_run_id` | `version_semver`, `required_tag:env`, `tag_value_in:env:[dev,staging,prod]` |
| `config_bundle` | `target_service`, `environment` | `required_tag:env`, `max_versions:10` |

### Sample Artifacts (30 total, across 4 types)

**ML Models (8 artifacts)**

| Name | Namespace | Status | Latest Version | Tags |
|------|-----------|--------|----------------|------|
| `fraud-detector` | prod | active | 2.1.0 | env=prod, owner=mlops |
| `churn-predictor` | prod | active | 1.4.2 | env=prod, owner=mlops |
| `sentiment-v1` | staging | deprecated | 0.9.1 | env=staging, owner=nlp-team |
| `image-classifier` | dev | active | 0.3.0 | env=dev, owner=cv-team |
| `recommender` | prod | active | 3.0.1 | env=prod, owner=mlops |
| `anomaly-detector` | prod | archived | 1.0.0 | env=prod, owner=security |
| `intent-classifier` | staging | active | 1.1.0 | env=staging, owner=nlp-team |
| `price-forecast` | prod | active | 2.0.0 | env=prod, owner=pricing |

**Datasets (10 artifacts)**

| Name | Namespace | Status | Latest Version | Tags |
|------|-----------|--------|----------------|------|
| `user-events-2025` | prod | active | 12 | env=prod, owner=data-eng |
| `product-catalog` | prod | active | 5 | env=prod, owner=commerce |
| `transaction-log-q1` | prod | active | 1 | env=prod, owner=finance |
| `raw-clickstream` | staging | active | 3 | env=staging, owner=analytics |
| `training-labels-v2` | prod | active | 2 | env=prod, owner=mlops |
| ... (5 more) | | | | |

**Service Builds (8 artifacts)**

| Name | Namespace | Status | Latest Version | Tags |
|------|-----------|--------|----------------|------|
| `api-gateway` | prod | active | 4.2.1 | env=prod, team=platform |
| `auth-service` | prod | active | 2.0.3 | env=prod, team=identity |
| `data-pipeline` | prod | active | 1.9.0 | env=prod, team=data-eng |
| ... (5 more) | | | | |

**Config Bundles (4 artifacts)**

| Name | Namespace | Status | Latest Version | Tags |
|------|-----------|--------|----------------|------|
| `feature-flags-prod` | prod | active | 7 | env=prod, owner=platform |
| `rate-limits` | prod | active | 3 | env=prod, owner=platform |
| ... (2 more) | | | | |

---

## 10. Sample Query Library

### 10.1 Valid Queries

```python
# Q1 — Get all active ML models in prod
registry.query(filters={
    "type": "ml_model",
    "namespace": "prod",
    "status": ["active"]
})

# Q2 — Find artifacts tagged with a specific owner
registry.query(filters={
    "tags": {"owner": "mlops"},
    "status": ["active"]
})

# Q3 — Get latest version of a specific artifact
registry.get_artifact("fraud-detector", namespace="prod").latest_version

# Q4 — Find all artifacts created in the last 7 days
from datetime import datetime, timedelta
registry.query(filters={
    "created_after": (datetime.utcnow() - timedelta(days=7)).isoformat()
})

# Q5 — Upstream lineage of a model version (what data was it trained on?)
registry.lineage("fraud-detector", version="2.1.0", direction="upstream", depth=3)

# Q6 — All service builds for a specific git SHA
registry.query(filters={
    "type": "service_build",
    "metadata": {"git_sha": "a3f9c21"}
})

# Q7 — Multi-type query with version range
registry.query(filters={
    "type": ["ml_model", "dataset"],
    "version_range": {"min": "1.0.0"},
    "namespace": "prod"
})

# Q8 — Paginated browse
registry.query(filters={"namespace": "prod"}, page=2, page_size=10, sort_by="updated_at")
```

### 10.2 Policy-Violating Queries

Each query below executes and returns results **but also returns a `violations` list** describing which policies were triggered.

```python
# V1 — Querying a deprecated artifact (triggers: no_deprecated_read → severity: warn)
registry.query(filters={
    "type": "ml_model",
    "status": ["active", "deprecated"]   # including deprecated triggers no_deprecated_read
})
# Violation: {"policy": "no_deprecated_read", "severity": "warn",
#             "message": "Results include 2 deprecated artifacts."}

# V2 — Registering an artifact without required 'owner' tag (triggers: require_owner_tag → severity: error)
registry.register(
    type="ml_model",
    name="unowned-model",
    namespace="prod",
    metadata={"framework": "pytorch", "accuracy": 0.91},
    tags={"env": "prod"}                 # missing 'owner' tag
)
# Violation: {"policy": "require_owner_tag", "severity": "error",
#             "message": "Artifact must have an 'owner' tag."}

# V3 — Publishing a version with non-SemVer string (triggers: version_semver → severity: error)
registry.publish_version(
    artifact="fraud-detector",
    version="latest",                    # not valid SemVer
    uri="s3://models/fraud/latest.pkl"
)
# Violation: {"policy": "version_semver", "severity": "error",
#             "message": "Version 'latest' is not valid SemVer (expected X.Y.Z)."}

# V4 — Config bundle exceeding max_versions (triggers: max_versions:10 → severity: warn)
registry.publish_version(
    artifact="feature-flags-prod",
    version="11"                         # artifact already has 10 versions
)
# Violation: {"policy": "max_versions", "severity": "warn",
#             "message": "Artifact 'feature-flags-prod' has reached the version limit (10)."}

# V5 — Invalid tag value for 'env' (triggers: tag_value_in:env:[dev,staging,prod] → severity: error)
registry.register(
    type="service_build",
    name="experimental-service",
    namespace="test",
    tags={"env": "test", "team": "platform"}  # 'test' not in allowed env values
)
# Violation: {"policy": "tag_value_in", "severity": "error",
#             "message": "Tag 'env' value 'test' not in allowed values: dev, staging, prod."}

# V6 — Querying archived artifacts without explicit opt-in (triggers: no_archived_read → severity: info)
registry.query(filters={"namespace": "prod"})
# Violation: {"policy": "no_archived_read", "severity": "info",
#             "message": "1 archived artifact excluded. Pass status=['archived'] to include it."}

# V7 — Reading versions older than retention window (triggers: retention_enforced → severity: warn)
registry.get_version("user-events-2025", version="1")  # version 1 is 400 days old, retention=365
# Violation: {"policy": "retention_enforced", "severity": "warn",
#             "message": "Version 1 is past retention_days (365). Consider archiving."}
```

---

## 11. Test Suite Specification

All tests are in `/tests` and runnable with `pytest`. SQLite is swapped in via `DATABASE_URL=sqlite:///./test.db`.

### 11.1 Test Structure

```
tests/
├── conftest.py               # shared fixtures, test DB setup/teardown
├── unit/
│   ├── test_policy_engine.py # all policy rule types, valid + violating
│   ├── test_query_builder.py # filter parsing, pagination, sort
│   ├── test_versioning.py    # SemVer validation, is_latest promotion
│   └── test_lineage.py       # edge creation, cycle detection
├── integration/
│   ├── test_artifact_crud.py # full CRUD via HTTP client
│   ├── test_query_api.py     # all sample queries (valid + violating)
│   ├── test_chat_api.py      # chatbot endpoint with mocked Claude
│   └── test_seed_data.py     # seed script produces expected state
└── e2e/
    └── test_chatbot_flow.py  # Playwright: chatbot ingest → generate → execute
```

### 11.2 Coverage Targets

| Area | Target |
|------|--------|
| Policy engine | 100% branch coverage |
| API endpoints | All happy paths + all policy violation paths |
| Query filters | All filter types individually + combinations |
| Lineage | Depth=1, depth=3, cycle detection |
| Chatbot | Code generation round-trip with mocked LLM |

### 11.3 Key Test Cases

```python
# Unit: policy engine
def test_require_owner_tag_blocks_write_without_tag(): ...
def test_version_semver_rejects_non_semver(): ...
def test_tag_value_in_rejects_unlisted_value(): ...
def test_max_versions_warns_at_limit(): ...

# Integration: valid query round-trips
def test_query_active_prod_ml_models_returns_correct_count(): ...
def test_query_by_owner_tag_returns_only_matching(): ...
def test_lineage_upstream_traversal_correct_depth(): ...

# Integration: violation round-trips
def test_query_deprecated_status_returns_violation(): ...
def test_register_without_owner_tag_returns_error_violation(): ...
def test_publish_non_semver_version_returns_error_violation(): ...

# Integration: chatbot (mocked Claude)
def test_chat_generates_valid_python_code(): ...
def test_chat_execute_true_returns_real_results(): ...
def test_chat_with_policy_violation_includes_violation_in_result(): ...
```

---

## 12. Frontend Chatbot Specification

### 12.1 Layout

```
┌──────────────────────────────────────────────────────────────┐
│  Artifact Registry           [Explorer] [Query] [Chat] [Docs] │
├──────────────────────────────────────────────────────────────┤
│                                                              │
│  ┌────────────────────────────────────────────────────────┐ │
│  │  Chat                                          [Clear] │ │
│  │                                                        │ │
│  │  [Assistant] Hello! I can help you query the          │ │
│  │  artifact registry, register new artifacts, or        │ │
│  │  explore lineage. What would you like to do?          │ │
│  │                                                        │ │
│  │  [User] Find all ML models owned by mlops team        │ │
│  │         that were updated in the last 30 days         │ │
│  │                                                        │ │
│  │  [Assistant] I'll query the registry for that.        │ │
│  │  ┌──────────────────────────────────────────────────┐ │ │
│  │  │ Generated Code                         [Run] [Copy]│ │ │
│  │  │ registry.query(filters={               │ │ │
│  │  │   "type": "ml_model",                  │ │ │
│  │  │   "tags": {"owner": "mlops"},           │ │ │
│  │  │   "updated_after": "2026-05-07"        │ │ │
│  │  │ })                                     │ │ │
│  │  └──────────────────────────────────────────────────┘ │ │
│  │                                                        │ │
│  │  ┌──────────────────────────────────────────────────┐ │ │
│  │  │ Results (3 artifacts)              [Export CSV] │ │ │
│  │  │ • fraud-detector v2.1.0  [prod]   2026-06-01   │ │ │
│  │  │ • recommender v3.0.1     [prod]   2026-05-28   │ │ │
│  │  │ • price-forecast v2.0.0  [prod]   2026-05-15   │ │ │
│  │  └──────────────────────────────────────────────────┘ │ │
│  └────────────────────────────────────────────────────────┘ │
│                                                              │
│  ┌─────────────────────────────────────────┐ [Send] [Upload] │
│  │  Ask anything about your artifacts...   │                 │
│  └─────────────────────────────────────────┘                 │
└──────────────────────────────────────────────────────────────┘
```

### 12.2 Chatbot Capabilities

| Capability | Example Prompt | Action |
|------------|---------------|--------|
| **Query generation** | "Find all prod models owned by mlops" | Generates + executes `registry.query(...)` |
| **Artifact ingestion** | "Register a new dataset called user-events-june" | Guides user through fields, generates `registry.register(...)` |
| **Lineage exploration** | "What was fraud-detector 2.1.0 trained on?" | Generates + executes upstream lineage traversal |
| **Policy explanation** | "Why can't I publish version 'latest'?" | Explains `version_semver` policy in plain English |
| **Code export** | "Give me Python code to list all my models" | Generates SDK snippet user can copy + run locally |
| **Data upload** | User attaches CSV | Parses columns, maps to artifact schema, generates bulk registration code |
| **Comparison** | "Compare v1 and v2 of fraud-detector" | Fetches both versions, diffs metadata |

### 12.3 Data Ingestion via Upload

The Upload button accepts:
- **CSV**: each row becomes one artifact. Columns are mapped to artifact fields via a guided mapping UI.
- **JSON / JSONB array**: direct artifact payload.
- **Drag-and-drop**: accepted anywhere on the chat panel.

The chatbot confirms the schema mapping before executing any writes, and shows a preview of the first 5 rows. All writes go through the policy engine; violations are shown inline before committing.

### 12.4 Code Execution Sandbox

Generated code is executed server-side in the `/api/v1/chat` endpoint via a sandboxed Python subprocess that has access only to the registry SDK. It cannot import arbitrary modules. The sandbox returns stdout, stderr, and the structured result JSON.

---

## 13. Development Milestones

| Milestone | Deliverable | 
|-----------|-------------|
| M1 — Foundation | DB schema, Alembic migrations, FastAPI skeleton, Docker Compose |
| M2 — Core API | Artifact CRUD, versioning, tags, lineage endpoints |
| M3 — Policy Engine | All built-in rule types, violation response format |
| M4 — Query API | Structured query endpoint, filter/sort/paginate |
| M5 — Seed & Tests | Seed script (30 artifacts), full test suite (unit + integration) |
| M6 — Chatbot Backend | `/api/v1/chat` streaming endpoint, code generation + sandbox |
| M7 — Frontend | React Explorer, Query Builder, Chatbot Panel |
| M8 — E2E Tests | Playwright tests for chatbot flow |

---

## 14. File Structure

```
artifa/
├── docker-compose.yml
├── .env.example
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── alembic/
│   │   └── versions/
│   ├── app/
│   │   ├── main.py
│   │   ├── db.py
│   │   ├── models/
│   │   │   ├── artifact_type.py
│   │   │   ├── artifact.py
│   │   │   ├── version.py
│   │   │   ├── tag.py
│   │   │   └── lineage.py
│   │   ├── schemas/           # Pydantic models
│   │   ├── routers/
│   │   │   ├── artifact_types.py
│   │   │   ├── artifacts.py
│   │   │   ├── versions.py
│   │   │   ├── tags.py
│   │   │   ├── lineage.py
│   │   │   ├── query.py
│   │   │   └── chat.py
│   │   ├── services/
│   │   │   ├── policy_engine.py
│   │   │   ├── query_service.py
│   │   │   ├── chat_service.py
│   │   │   └── sandbox.py
│   │   └── seed_data.py
│   └── tests/
│       ├── conftest.py
│       ├── unit/
│       └── integration/
└── frontend/
    ├── Dockerfile
    ├── package.json
    ├── src/
    │   ├── App.tsx
    │   ├── pages/
    │   │   ├── Explorer.tsx
    │   │   ├── QueryBuilder.tsx
    │   │   └── Chat.tsx
    │   ├── components/
    │   │   ├── ArtifactCard.tsx
    │   │   ├── CodeBlock.tsx
    │   │   ├── ViolationBadge.tsx
    │   │   └── FileUpload.tsx
    │   └── api/
    │       └── registry.ts
    └── tests/
        └── e2e/
```

---

## 15. Open Questions

| # | Question | Owner |
|---|----------|-------|
| OQ1 | Should policies be editable at runtime (via API) or only set at type-creation time? | Engineering |
| OQ2 | Does the chatbot need user authentication (per-user conversation history)? | Product |
| OQ3 | Should lineage support arbitrary depth traversal or cap at a configured max depth? | Engineering |
| OQ4 | What blob stores need to be supported in v1 (S3 only, or GCS + Azure too)? | Platform |
| OQ5 | Should the frontend's code execution sandbox be opt-in (preview-only by default)? | Security |
