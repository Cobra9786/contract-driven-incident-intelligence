# Contract-Driven Incident Intelligence (CDII)

CDII is a small, working reference implementation of a contract-driven AI system.

> Nothing important is independently hand-maintained when it can be generated or validated from a canonical specification.

The canonical specification lives in `spec/`. Human-authored incident narratives and judgment live in `ground_truth/` and `corpus/`. Mechanical artifacts are regenerated into `generated/`.

## Vertical slice

The starter proves the architecture with:

- 2 components
- 2 failure modes per component
- 3 independent scenario families per failure mode
- 12 total incidents
- leakage-safe train/validation/held-out-test splits
- generated schema, typed models, taxonomy, prompt taxonomy, reports, fixtures, and manifests
- corpus scaffolding that is created but never silently overwritten
- change-impact reporting
- model-independent regression tests

## Repository boundaries

```text
spec/                       Canonical system definitions
ground_truth/               Deliberately authored incident judgments
corpus/                     Deliberately authored diagnostic/retrieval documents
prompts/                    Deliberately authored prompt policy
src/cdii/                   Propagation and runtime implementation
scripts/                    User-facing commands
generated/                  Rebuildable mechanical artifacts
staging/                    Quarantine area for imported v1 records
tests/                      Architecture and regression tests
```

`ground_truth/incidents.json` is not the source of truth for system definitions. It is authored data that must conform to the source of truth.

## Quick start

```bash
cd ~/Projects
unzip ~/Downloads/contract-driven-incident-intelligence-starter.zip
cd contract-driven-incident-intelligence

python -m venv .venv
source .venv/bin/activate

python -m pip install --upgrade pip
python -m pip install -e ".[dev]"

python scripts/propagate.py
python scripts/validate_dataset.py
python -m pytest
```

The first propagation validates 12 incidents and intentionally reports three corpus documents plus the untrained LoRA adapter as requiring human work.

## GitHub over SSH

Do not create a one-line README first; this starter already includes the project README.

```bash
cd ~/Projects/contract-driven-incident-intelligence

git init
git branch -M main

git add .
git commit -m "Initialize contract-driven incident intelligence architecture"

git remote add origin git@github.com:cobra9786/contract-driven-incident-intelligence.git

git remote -v
git push -u origin main
```

Expected remote:

```text
origin  git@github.com:cobra9786/contract-driven-incident-intelligence.git (fetch)
origin  git@github.com:cobra9786/contract-driven-incident-intelligence.git (push)
```

If `origin` already exists with HTTPS:

```bash
git remote set-url origin git@github.com:cobra9786/contract-driven-incident-intelligence.git
git remote -v
```

## One-command propagation

```bash
python scripts/propagate.py
```

The command:

1. validates canonical specifications;
2. generates JSON Schema and typed Python models;
3. validates all ground-truth incidents;
4. validates coverage and diversity;
5. detects duplicate and near-duplicate narratives;
6. validates scenario-family identities;
7. builds leakage-safe splits;
8. generates component/failure-mode scenario reports;
9. creates missing corpus scaffolds without overwriting authored content;
10. validates corpus documents;
11. generates prompt taxonomy;
12. validates parser/API compatibility;
13. generates regression fixtures and runs model-independent checks;
14. produces a change-impact report.

Run propagation after every canonical specification change. Commit both the authored change and its regenerated artifacts.

## Controlled change example

Add a failure mode under `spec/taxonomy.yaml`, add its required coverage under `spec/dataset-plan.yaml`, bump the relevant versions, and run:

```bash
python scripts/propagate.py
```

Propagation will report missing incidents, missing corpus documents, compatibility changes, and stale model artifacts. A schema accepting a new value is not considered a completed system change.

## Importing v1 records

The old repository remains intact. Import into quarantine:

```bash
python scripts/import_v1_dataset.py \
  --source ../engineering-incident-annotation \
  --output staging/imported-incidents.json
```

Imported records do not enter `ground_truth/` automatically. Review, classify, deduplicate, assign scenario families, and approve them first.

See `docs/architecture.md` and `docs/migration.md`.
