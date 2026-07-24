# Architecture

## Authority hierarchy

1. `spec/` defines system meaning.
2. `ground_truth/` and `corpus/` contain deliberate human judgment.
3. `generated/` contains rebuildable mechanical derivatives.
4. runtime code consumes generated identities and schema rather than maintaining a private taxonomy.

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
