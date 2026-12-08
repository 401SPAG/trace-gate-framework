from dataclasses import asdict

from trace_gate.gates import evaluate_gate
from trace_gate.validation import TEMPLATE_DIR, load_yaml


def policy() -> dict:
    return load_yaml(TEMPLATE_DIR / "gate-decision.yaml")


def test_gate_pass_is_reproducible() -> None:
    facts = {
        "success_rate": 99.5,
        "duplicate_writes": 0,
        "forbidden_changes": 0,
        "rollback_rehearsal": "pass",
        "evidence_refs": ["EVD.1"],
    }
    first = evaluate_gate(policy(), facts, observed_at="2026-01-01T00:00:00Z")
    second = evaluate_gate(policy(), facts, observed_at="2026-01-01T00:00:00Z")
    assert first.status == "pass"
    assert asdict(first) == asdict(second)
    assert first.input_digest.startswith("sha256:")
    assert first.receipt_digest.startswith("sha256:")


def test_gate_fails_on_threshold() -> None:
    facts = {
        "success_rate": 98,
        "duplicate_writes": 0,
        "forbidden_changes": 0,
        "rollback_rehearsal": "pass",
        "evidence_refs": ["EVD.1"],
    }
    assert evaluate_gate(policy(), facts).status == "fail"


def test_gate_blocks_on_missing_evidence() -> None:
    assert evaluate_gate(policy(), {"success_rate": 100}).status == "blocked"


def test_bound_replay_preserves_failed_receipt_and_excluded_evidence(tmp_path):
    from trace_gate.gates import digest, evaluate_bound_gate
    import json
    import pytest

    checked_at = "2026-01-01T00:00:00Z"
    rule = policy()
    facts = load_yaml(TEMPLATE_DIR.parent / "examples/gate-facts.yaml")
    facts["success_rate"] = 0
    facts["evidence_refs"] = ["EVD.FIXTURE"]
    record = {
        "run_id": "RUN.FIXTURE", "subject_revision": "r1", "gate_id": rule["gate_id"],
        "facts_digest": digest({k: v for k, v in facts.items() if k != "evidence_refs"}),
        "observed_at": checked_at, "expires_at": "2026-01-01T00:01:00Z", "passed": True,
    }
    evidence = {"EVD.FIXTURE": record}
    binding = dict(trusted_evidence_digests={"EVD.FIXTURE": digest(record)},
                   run_id="RUN.FIXTURE", subject_revision="r1",
                   evaluated_at=checked_at, max_age_seconds=60)

    original = evaluate_bound_gate(rule, facts, evidence, **binding)
    assert original.status == "fail"
    archive = tmp_path / "receipt.json"
    archive.write_text(json.dumps(asdict(original), sort_keys=True))
    assert asdict(evaluate_bound_gate(rule, facts, evidence, **binding)) == json.loads(archive.read_text())
    with pytest.raises(ValueError, match="coverage mismatch"):
        evaluate_bound_gate(rule, facts, {}, **binding)
    with pytest.raises(ValueError, match="untrusted evidence digest"):
        evaluate_bound_gate(rule, facts, {"EVD.FIXTURE": dict(record, passed=False)}, **binding)
    assert json.loads(archive.read_text())["status"] == "fail"
