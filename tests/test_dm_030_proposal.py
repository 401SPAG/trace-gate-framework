"""Offline contract checks. These tests do not authorize any operation."""
import hashlib
import json
from pathlib import Path
import runpy

from jsonschema import Draft202012Validator, FormatChecker
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "docs/trace-dm-0.3.0"
G15 = "TRACE.DM.G15.CAPABILITY"


def load(name):
    return json.loads((P / (name + ".json")).read_bytes())


def validator(name):
    schema = load(name + ".schema")
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


REQUEST = validator("request")
RECEIPT = validator("receipt")


def test_examples():
    REQUEST.validate(load("request.example"))
    r = load("receipt.example")
    RECEIPT.validate(r)
    assert r["request_sha256"] == hashlib.sha256((P / "request.example.json").read_bytes()).hexdigest()
    assert r["result"] == {"count": 0, "sha256": hashlib.sha256(b"[]").hexdigest()}
    examples = []
    for language in ("en", "ko"):
        text = (P / f"spec.{language}.md").read_text(encoding="utf-8")
        example = yaml.safe_load(text.split("```yaml")[1].split("```")[0])
        REQUEST.validate(example)
        examples.append(example)
    assert examples[0] == examples[1]
    query = examples[0]["query"]
    query["configuration"] = "split"
    REQUEST.validate(examples[0])
    query.update(configuration="relations", required=["base", "relations"], retrieval_mode="exact")
    REQUEST.validate(examples[0])
    query["relations"]["states"] = ["withdrawn"]
    assert not REQUEST.is_valid(examples[0])
    del query["relations"]
    query.update(configuration="vector", required=["base", "vector"], retrieval_mode="hybrid")
    REQUEST.validate(examples[0])


@pytest.mark.parametrize("version", ["0.2.0", "9.9.9", None])
def test_version_boundary(version):
    r = load("request.example")
    r["contract_version"] = version
    assert not REQUEST.is_valid(r)
    del r["contract_version"]
    assert not REQUEST.is_valid(r)
    assert not REQUEST.is_valid(r["query"])


@pytest.mark.parametrize("fields", [
    {"allow_reduced": True}, {"required": []}, {"extra": True}, {"purpose": " "},
    {"configuration": "unified", "required": ["base", "relations"]},
    {"required": ["base", "vector"], "retrieval_mode": "semantic"},
    {"configuration": "vector", "required": ["base", "vector"],
     "optional": ["vector"], "retrieval_mode": "hybrid"},
])
def test_invalid_query(fields):
    r = load("request.example")
    r["query"].update(fields)
    assert not REQUEST.is_valid(r)


@pytest.mark.parametrize("decision,code", [("hold", "INDEX_LAG"), ("reject", "INVALID_REQUEST")])
def test_non_release(decision, code):
    r = load("receipt.example")
    r.update(decision=decision, code=code)
    assert not RECEIPT.is_valid(r)
    r["result"] = None
    if decision == "reject":
        r.update(request_id=None, request_version=None, group_id=None, configuration=None,
                 policy=None, mandatory_checks=[], checks={})
    RECEIPT.validate(r)
    r["code"] = "OK"
    assert not RECEIPT.is_valid(r)


def test_reduced_and_missing_evidence():
    r = load("receipt.example")
    r.update(decision="reduced", code="OPTIONAL_UNAVAILABLE")
    assert not RECEIPT.is_valid(r)
    r["omitted"] = [{"function": "vector", "scope": "rank"}]
    RECEIPT.validate(r)
    r["checks"][G15]["evidence_ref"] = None
    assert not RECEIPT.is_valid(r)
    del r["checks"][G15]
    assert not RECEIPT.is_valid(r)


def test_additional_mandatory_gate():
    r = load("receipt.example")
    r["mandatory_checks"].append("TRACE.DM.G16.RELATIONS")
    assert not RECEIPT.is_valid(r)
    r["checks"]["TRACE.DM.G16.RELATIONS"] = dict(status="fail", evidence_ref=None, reason="denied")
    assert not RECEIPT.is_valid(r)


def test_legacy_replay(monkeypatch):
    baseline = load("baseline")
    fixtures = runpy.run_path(str(ROOT / "tests/test_semantic.py"))
    original = fixtures["select_semantic_candidates"]
    observed = {}

    def capture(**kwargs):
        result = original(**kwargs)
        observed[name] = [result.status, result.digest]
        return result

    for name in sorted(baseline["recomputed"]):
        test = fixtures[name]
        monkeypatch.setitem(test.__globals__, "select_semantic_candidates", capture)
        test()
    assert len(observed) == 7
    assert observed == baseline["recomputed"]


def test_jnb_replay_preserves_warnings_and_separates_overlapping_evidence():
    replay = load("baseline")["jnb_replay"]
    rounds = replay["rounds"]
    assert [item["round"] for item in rounds] == list(range(9, 19))
    assert all(item["decision"] == "warn" for item in rounds)
    assert [item["round"] for item in rounds if item["mode"] == "full_historical_generator"] == [12]
    assert rounds[3]["sha256"] == "ebd3ed59db33454cd7be1c5affd39f19df200e19b86712bf3840050dd0beedae"

    records = replay["separate_records"]
    methods = records["authoring"]
    assert records["archive_blob_equal"] == records["records"] == sum(methods.values()) == 170
    assert records["authoring_byte_equal"] == records["records"] - methods["no_authoring_replay"]
    assert sum(records["reference_checks"].values()) == records["records"]
    assert 0 <= records["git_commit_patch_only"] <= min(
        methods["no_authoring_replay"], records["git_commit_patches_equal"]
    )


def test_jnb_replay_followups_continue_the_preserved_baseline():
    baseline = load("baseline")
    initial = baseline["jnb_replay"]
    records = initial["separate_records"]
    parent = initial["private_manifest_sha256"]
    matches = records["authoring_byte_equal"]
    missing = records["unavailable_distinct_reference_digests"]
    for update in baseline["jnb_replay_followups"]:
        assert update["parent_private_manifest_sha256"] == parent
        assert update["prior_authoring_matches"] == matches
        matches += update["additional_authoring_matches"]
        assert matches == update["cumulative_authoring_matches"]
        assert matches + update["git_commit_patch_only"] + update["archive_comparison_only"] == update["records"]
        assert update["records"] == records["records"] == sum(update["reference_checks"].values())
        missing -= update["additional_verified_input_digests"]
        assert missing == update["unavailable_distinct_reference_digests"]
        parent = update["private_manifest_sha256"]


def test_jnb_scope_exclusion_does_not_count_as_input_verification():
    revisions = {r["evidence_revision"]: r for r in load("baseline")["jnb_replay_followups"]}
    before = revisions["REV.20261208.10"]
    after = revisions["REV.20261208.11"]
    scope = after["input_verdict_scope"]

    assert scope["decision"] == "exclude_from_input_verdict"
    assert scope["affected_receipts"] == [35, 49, 55, 91, 92, 93, 94]
    excluded = scope["excluded_distinct_input_digests"]
    assert excluded == after["unavailable_distinct_reference_digests"] == 7
    assert scope["outstanding_required_input_digests"] == 0
    assert after["additional_verified_input_digests"] == 0
    assert after["reference_checks"] == before["reference_checks"] == {
        "complete": 134, "partial": 7, "no_digest": 29,
    }
