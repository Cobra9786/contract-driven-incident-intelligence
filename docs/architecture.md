# Architecture

## Authority hierarchy

1. `spec/` defines system meaning.
2. `ground_truth/scenario-families.yaml` contains reviewed dataset lineage and stable split intent.
3. `ground_truth/incidents.json` and `corpus/` contain deliberate human judgment.
4. `generated/` contains rebuildable mechanical derivatives.
5. runtime code consumes generated identities and schema rather than maintaining a private taxonomy.

## Canonical specifications

- `system.yaml`: project boundaries and propagation policy
- `taxonomy.yaml`: controlled vocabulary and valid relationships
- `annotation-contract.yaml`: output fields and semantic rules
- `dataset-plan.yaml`: required independent coverage, variants, splits, and diversity
- `versions.yaml`: compatibility and model-artifact lineage
- `corpus-requirements.yaml`: required authored diagnostic documents

## Generated artifacts

Propagation creates:

- JSON Schema
- typed Python model
- normalized taxonomy
- prompt taxonomy
- dataset requirements
- leakage-safe splits
- scenario reports
- corpus manifest
- coverage and diversity reports
- compatibility manifest
- evaluation fixtures
- artifact manifest
- change-impact report

## Authored/generated boundary

A missing corpus document may be scaffolded, but an existing document is never overwritten. A new failure mode can generate a schema enum and a document shell; it cannot generate trustworthy diagnosis, retrieval guidance, operational recommendations, or safety policy.

Likewise, propagation can prove that a dataset is missing three scenario families. It must not invent those incident narratives or their ground-truth judgment.

## Change completeness

A taxonomy edit is incomplete until:

- dataset coverage exists;
- authored corpus guidance is approved;
- prompts and compatibility identities are regenerated;
- parser/runtime regression tests pass;
- model artifacts are rebuilt or explicitly reported stale.

## Provenance

Every major generated artifact includes a specification fingerprint. `generated/artifact-manifest.json` records deterministic SHA-256 hashes so drift is visible in code review and CI.


## Scenario-family and split authority

Production engineering logs are not expected to arrive with scenario-family metadata. During dataset curation, related records are assigned a common `scenario_family_id` so cosmetic rewrites, repeated event logs, and records derived from one source cannot cross evaluation boundaries.

`ground_truth/scenario-families.yaml` is human-authored and script-validated. It defines each family's taxonomy relationship, grouping basis, approval status, and permanent split. Approved split assignments are immutable during normal propagation.

`generated/splits/split-manifest.json` is generated only. It records the registry fingerprint, family-to-split mapping, record counts, family counts, target ratios, and leakage result. Adding a family does not recalculate or move existing assignments.
