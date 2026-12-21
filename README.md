# Context Governance Gateway

`context-governance-gateway` is the implementation home for Operational Context Governance and Context Admission Control.

This is not a log platform, prompt compressor, LLM gateway, observability
backend, object store, or security scanner. Its purpose is to govern raw
operational context before that context reaches AI agents, operator workflows,
CI, or automation.

## Target Pipeline

```text
raw context
  -> capture
  -> normalize
  -> classify
  -> redact
  -> slice
  -> budget
  -> project
  -> audit
  -> model-safe/operator-safe context packet
```

## Operator Surfaces

Start with the [Operating Model Index](docs/operating-model/README.md). It
routes local CLI use, the active dev-integration service lifecycle, and each
admitted projection contract without treating CGG as workflow or approval
authority.

## What This Repo Owns

- CLI and SDK implementation for context capture and packet projection.
- Deterministic normalization, classification, redaction, slicing, and
  budgeting logic.
- Context manifests, redaction reports, model-safe packets, operator receipts,
  artifact digests, and audit-ledger events.
- API, worker, local dev-integration storage proof, and later
  storage-adapter/downstream-adapter implementation after the relevant runtime
  lane gates are admitted.

## What This Repo Does Not Own

- Workspace contracts, maturity rules, or workspace-root routing.
- Workspace Governance Control Fabric validation planning, readiness, or ART
  mutation authority.
- Platform deployment authority, version pinning, promotion, or release gates.
- Security standards, security acceptance, or trust-boundary review output.
- Custom LLM gateway, custom scanner, custom observability backend, or custom
  object store implementations.

## Ownership Boundaries

- `workspace-governance` owns contracts, schemas, maturity rules, and context
  admission standards.
- `context-governance-gateway` owns the implementation of context capture,
  classification, redaction, projection, packets, receipts, and ledger events.
- `platform-engineering` owns approved deployment state, runtime profile
  admission, version pinning, promotion, and adoption gates.
- `security-architecture` owns trust-boundary review, sensitive-data custody
  expectations, and security acceptance.
- `operator-orchestration-service` owns broker and operator workflow adapters
  that may later consume CGG packets through governed integration.
- `workspace-governance-control-fabric` may consume compact context packets and
  receipts, but this repo does not replace WGCF.

## Security Binding

CGG handles sensitive operational context and AI-adjacent packet projection, so
active workspace admission depends on the security architecture binding:

- Security review checklist:
  [docs/reviews/security-review-checklist.md](https://github.com/mfshaf7/security-architecture/blob/main/docs/reviews/security-review-checklist.md)
- Current dated security review:
  [docs/reviews/components/2026-05-05-context-governance-gateway-phase-1-local-custody.md](https://github.com/mfshaf7/security-architecture/blob/main/docs/reviews/components/2026-05-05-context-governance-gateway-phase-1-local-custody.md)
- Service-mode security delta:
  [docs/reviews/components/2026-05-05-context-governance-gateway-service-mode-admission-gates.md](https://github.com/mfshaf7/security-architecture/blob/main/docs/reviews/components/2026-05-05-context-governance-gateway-service-mode-admission-gates.md)
- Active dev-integration security delta:
  [docs/reviews/components/2026-05-05-context-governance-gateway-active-devint-runtime.md](https://github.com/mfshaf7/security-architecture/blob/main/docs/reviews/components/2026-05-05-context-governance-gateway-active-devint-runtime.md)
- Service-mode security requirements:
  [docs/architecture/components/context-governance-gateway/service-mode-security-requirements.md](https://github.com/mfshaf7/security-architecture/blob/main/docs/architecture/components/context-governance-gateway/service-mode-security-requirements.md)
- AI security standard:
  [docs/standards/ai-security-and-governance.md](https://github.com/mfshaf7/security-architecture/blob/main/docs/standards/ai-security-and-governance.md)
- AI and agentic domain:
  [docs/architecture/domains/ai-and-agentic.md](https://github.com/mfshaf7/security-architecture/blob/main/docs/architecture/domains/ai-and-agentic.md)

## Current Phase

The current accepted ART scope is Phase 1 local foundation:

- local CLI workflow only
- local raw artifact preservation
- deterministic redaction and secret-like detection
- compact model-safe packet projection
- operator receipt generation
- local ledger append

Runtime-lane decision:

- Phase 1 is `local-only`.
- The `context-governance-gateway` `dev-integration` profile is
  `active`, which authorizes local-k3s service-shape proof through the shared
  platform runner.
- Active dev-integration is local evidence only. It does not authorize governed
  stage or production runtime, raw model projection, downstream adapters,
  debug override, or CGG approval authority.
- Profile activation is backed by runnable owner commands, read-only smoke,
  `platform-engineering` activation evidence, and current
  `security-architecture` active-devint evidence.

## Dev-Integration Profile

The active profile lives at:

- `dev-integration/profiles/context-governance-gateway/profile.yaml`
- `dev-integration/profiles/context-governance-gateway/README.md`

Current command behavior:

- `status` reports the active local dev-integration runtime shape.
- `up` creates the local-k3s namespace, PVCs, PostgreSQL, MinIO, API, worker,
  and API service only after the workspace registry marks the profile active.
- `access` port-forwards the API to `http://localhost:18280` only when active.
- `smoke` is read-only. Active smoke reads
  health, readiness, packet, receipt, manifest, dashboard, metrics, and trace
  surfaces from seeded safe devint context.
- `down` scales active deployments to zero while preserving persistent volumes.
- `reset` removes the active namespace and local state.
- `promote-check` lists the gates required before governed stage rehearsal.

Do not interpret the active dev-integration profile as governed stage or
production readiness. It is a local service-shape proof lane; governed runtime
launch still requires later platform promotion, security review, and release
gates.

## Service-Mode Source Contract

The current service-mode foundation adds source contracts only:

- `apps/api/src/cgg_api` exposes health, readiness, text admission, packet,
  receipt, manifest lookup, and receipt-bound Work Design, Refinement,
  lifecycle, and Agent Console projection surfaces.
- Mutating admission is denied unless `CGG_RUNTIME_PROFILE_STATE=active`.
- `packages/context_storage` provides local filesystem custody plus explicit
  PostgreSQL/pgvector and MinIO/S3 integration seams.
- `packages/context_policy` provides the deterministic context-admission policy
  evaluator, detector registry, OPA seam, and Presidio/Gitleaks/TruffleHog
  scanner seams.
- `packages/context_adapters` provides downstream packet and receipt adapter
  contracts for WGCF, OOS, the governed AI gateway, and operators without
  mutation, approval, model-selection, invocation, or raw-artifact authority.
- `packages/context_observability` provides Prometheus-compatible metric
  samples, OpenTelemetry-compatible span payloads, and operator dashboard view
  models from already governed packet/receipt/manifest metadata.
- `apps/dashboard` provides the bounded source surface for operator dashboard
  summaries; it is not yet a live Next.js deployment.
- The API reuses `ContextPipeline`; it does not create a second redaction,
  projection, packet, receipt, or ledger path.

Work Design context projection is an admitted local dev-integration contract:

- OOS is the only default admitted caller, and the route remains fail-closed
  until Platform supplies the caller shared secret.
- The active profile consumes that secret only through the registered
  `work-design-advice` or complete `refinement-catalog` composition, stores it in a dedicated ephemeral
  namespace secret, verifies the binding without disclosing it, and removes it
  during composition teardown. Standalone CGG launch does not activate the
  Work Design caller boundary.
- Requests bind the Delivery package, source revision, operator, workflow
  session, execution, task contract, output schema, and logical model profile.
- Identical retries replay the original projection; conflicting reuse of an
  idempotency key is denied.
- The projection returns only model-safe content and digest-bound packet,
  redaction-receipt, and projection-receipt references.
- CGG does not invoke a model, approve advice, or mutate Delivery.

The primary integration procedure is
[`docs/operating-model/work-design-projection.md`](docs/operating-model/work-design-projection.md).

Refinement context projection is a separate contract-admitted boundary:

- OOS remains the only default admitted caller and uses a Refinement-specific
  credential; Work Design and Refinement replay and denial records cannot
  collide.
- The request embeds the versioned `oos.delivery-refinement.v1` assist request
  and binds its canonical digest, workflow session, execution, and
  idempotency key.
- CGG returns only redacted, budgeted content with packet, redaction-receipt,
  and projection-receipt references. It cannot select or invoke a model,
  approve a suggestion, or mutate Delivery.
- The route is implemented but remains fail-closed until the later Platform
  profile and composition work supplies its dedicated caller binding.

The primary contract and operator guidance is
[`docs/operating-model/refinement-projection.md`](docs/operating-model/refinement-projection.md).

Typed lifecycle context projection is implemented as a source contract:

- OOS is the only default admitted caller and uses a lifecycle-specific
  credential and replay namespace.
- Requests bind the current lifecycle operation and state to exact typed ART,
  repository, validation, and runtime source captures.
- The separate closed Prototype subject binds its registry and selected source
  revisions without inventing a Delivery work item. Existing Delivery request,
  response and replay contracts stay unchanged. This identity projection does
  not authorize Prototype generation or prove canonical registry currentness.
- Available sources require matching content digests. Unavailable sources are
  represented explicitly with a bounded reason instead of invented context.
- Responses contain only redacted, budgeted content, safe source bindings,
  explicit truncation and availability signals, and custody receipt refs.
- CGG cannot choose or execute a lifecycle action, invoke a model, mutate ART
  or source, or decide a raw-context fallback.
- The source contract is not runtime activation. Later OOS, Security, and
  Platform Landing Units own consumption, review, credential delivery, and
  composition.

The primary contract and operator guidance is
[`docs/operating-model/lifecycle-context-projection.md`](docs/operating-model/lifecycle-context-projection.md).

Agent Console context projection is implemented as a separate source contract:

- OOS is the only default admitted caller and uses an Agent Console-specific
  credential and replay namespace.
- Requests bind one exact page- or workspace-scoped source candidate to the
  Agent Console session, invocation, operator, interaction mode, and budget.
- Candidate content must match its SHA-256 digest and cannot be newer than the
  request that consumes it.
- Responses contain only redacted, budgeted content, safe source bindings, and
  custody receipt refs; raw source content is not copied into replay bindings.
- CGG cannot select or invoke a model, authorize an action, mutate owner state,
  or choose a raw-context fallback.
- The route is a source contract, not live activation. OOS, Platform, Console,
  and Security own the remaining sequenced Landing Units.

The primary contract and operator guidance is
[`docs/operating-model/agent-console-projection.md`](docs/operating-model/agent-console-projection.md).

## Safety Model

Default posture is deny raw model projection. If detection is uncertain or
secret-like material is found, the full artifact stays local or in the approved
artifact backend, while the model-safe packet receives only redacted,
budgeted, and policy-admitted context.

Enterprise mode must preserve auditability:

- raw artifact location
- artifact digest
- manifest
- redaction report
- context-admission policy decisions
- detector sources and unavailable external scanner integrations
- adapter envelopes for downstream consumers when packets are projected out of
  CGG
- observability and dashboard projections that expose only safe metadata, never
  raw context or raw artifact paths
- model-safe packet
- operator receipt
- ledger event

## Development

This repository is currently a governed foundation shell. Add implementation
only through the accepted ART plan and keep source changes tied to Review
Packet evidence when the work is source-backed.

The owner [evidence profile](contracts/delivery-art-work-session/evidence-profile.json)
exposes the existing complete test suite for both real-Git and bounded
sandbox-runtime cases. The latter includes the actual ASGI application and
private filesystem custody/replay tests; it is not deployed-backend evidence.
Neither entry activates a workflow or proves a model invocation. Run
`python3 scripts/run_delivery_art_evidence.py --tests` for the suite and
`python3 scripts/run_delivery_art_evidence.py --validate` for source validation.
The API tests load the application through `tests/isolated_api.py` so discovery
uses temporary local storage even if the shell points to a deployed service.
The individual tests still create their own application settings and workspaces.

### Checking sensitive context

Use synthetic values when changing capture, redaction, or projection. Check
the full returned packet, receipt, manifest and command result for the
original value. Check that the raw copy still preserves the original bytes.
A masking marker alone proves only that one occurrence was replaced.

For refused projections, check the error code and verify which records
remain. In particular, an inactive service must refuse a new projection
before it saves the record. For a schema rejection, check the rule and field
that failed. Use a valid request as the starting point so an unrelated input
error cannot satisfy the test.

Classification and failure samples use redacted text. Source labels, paths
and command descriptions pass through the same detectors. A finding in the
source alone also triggers the selected profile. Enterprise mode suppresses
sample text and repeated lines on findings. The original input remains in
the approved raw store. A captured command that matches a detector can have
its returned argument list replaced by a single redaction marker. Keep
credentials out of command arguments because detection has limits.

Stored packets, receipts, manifests and replay responses also pass a
read-time check for exposed values. If a record fails, create a fresh
projection from the authorized source with a new request key. The check
leaves the original and its digest intact. It does not certify old records
against unknown formats or change access to raw storage.

## Phase 1 CLI

Install in editable mode:

```bash
python3 -m pip install -e .
```

Run without installation from the repo root:

```bash
PYTHONPATH=packages/context_core/src:packages/context_policy/src:apps/cli/src python3 -m cgg_cli init
PYTHONPATH=packages/context_core/src:packages/context_policy/src:apps/cli/src python3 -m cgg_cli run --profile developer --budget 2000 -- python3 -c "print('hello')"
```

Supported Phase 1 commands:

```bash
cgg init
cgg run --profile developer --budget 2000 -- <command>
cgg pack --path <file-or-directory> --budget 3000
cgg project --artifact <artifact-path> --profile developer
cgg inspect --packet <packet-path>
```

Generated local outputs:

- `.cgg/artifacts/raw/`
- `.cgg/artifacts/redacted/`
- `.cgg/manifests/`
- `.cgg/packets/`
- `.cgg/receipts/`
- `.cgg/ledger.jsonl`

The packet includes purpose, source command/path, timestamp, artifact digest,
failure summary, key signals, redactions, budget use, safe excerpt, and policy
profile. The receipt explains what was captured, what was redacted, what was
included, what was denied or suppressed, where the raw artifact is stored, the
digest, and the profile decision.
