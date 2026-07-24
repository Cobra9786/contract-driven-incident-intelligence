import json


def test_corpus_scaffolds_remain_explicit_human_work(project_root):
    manifest = json.loads(
        (project_root / "generated/corpus-manifest.json").read_text()
    )
    statuses = [doc["status"] for doc in manifest["documents"]]
    assert statuses.count("approved") == 1
    assert statuses.count("needs_human_review") == 3


def test_untrained_model_is_reported_stale(project_root):
    report = json.loads(
        (project_root / "generated/change-impact-report.json").read_text()
    )
    model = report["required_follow_up"]["model_artifacts"]
    assert model["lora_adapter_stale"] is True
    assert model["reasons"]
