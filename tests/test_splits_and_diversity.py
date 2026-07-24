import json


def test_no_scenario_family_crosses_splits(project_root):
    split_root = project_root / "generated/splits"
    locations = {}
    for split_name in ("train", "validation", "held_out_test"):
        records = json.loads((split_root / f"{split_name}.json").read_text())
        for record in records:
            locations.setdefault(record["scenario_family_id"], set()).add(split_name)
    assert all(len(value) == 1 for value in locations.values())


def test_split_counts_are_8_2_2(project_root):
    manifest = json.loads(
        (project_root / "generated/splits/split-manifest.json").read_text()
    )
    assert manifest["counts"] == {
        "held_out_test": 2,
        "train": 8,
        "validation": 2,
    }
    assert manifest["family_counts"] == manifest["counts"]
    assert manifest["assignment_source"] == "ground_truth/scenario-families.yaml"


def test_diversity_report_passes(project_root):
    report = json.loads((project_root / "generated/diversity-report.json").read_text())
    assert report["passed"] is True
    assert report["exact_duplicate_groups"] == []
    assert report["near_duplicate_pairs"] == []
