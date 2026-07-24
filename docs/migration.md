# Migration from engineering-incident-annotation-v1

The v1 repository is evidence and source material, not disposable history.

## Quarantine import

```bash
python scripts/import_v1_dataset.py \
  --source ../engineering-incident-annotation \
  --output staging/imported-incidents.json
```

The importer:

- copies candidate records into `staging/`;
- records the source repository and source file;
- does not modify canonical specifications;
- does not append records to `ground_truth/incidents.json`;
- marks every record as unapproved migration material.

## Admission workflow

For each candidate:

1. map component, failure mode, and probable cause to the v2 taxonomy;
2. rewrite or reject values that do not map cleanly;
3. assign a defensible scenario-family identity;
4. check exact and near duplicates;
5. verify every evidence string occurs in the report;
6. review the operational recommendation and safety implications;
7. add the approved record deliberately to `ground_truth/incidents.json`;
8. run propagation.

Migration is a review process, not a bulk copy.
