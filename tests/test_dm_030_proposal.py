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


def test_public_replay_inventory_is_limited_to_framework_fixtures():
    baseline = load("baseline")
    assert set(baseline) == {"revisions", "recomputed"}
    for record in baseline["revisions"].values():
        assert set(record) == {"commit", "blob", "path", "sha256", "size_bytes"}
        assert record["path"] == "docs/subframeworks/TRACE-DOCUMENT-MANAGEMENT.ko.md"


def test_excluding_an_optional_input_cannot_complete_the_receipt():
    receipt = load("receipt.example")
    receipt["omitted"] = [{"function": "vector", "scope": "synthetic appendix"}]
    assert not RECEIPT.is_valid(receipt)
    receipt.update(decision="reduced", code="OPTIONAL_UNAVAILABLE")
    RECEIPT.validate(receipt)
    del receipt["checks"]["TRACE.DM.G04.INTEGRITY"]
    assert not RECEIPT.is_valid(receipt)
