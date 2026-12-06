from copy import deepcopy
from pathlib import Path
import runpy
from shutil import copyfile

import pytest

from trace_gate.validation import (
    MANAGED_DOCUMENT_MANIFEST,
    ROOT,
    load_yaml,
    managed_document_errors,
    validate_managed_documents,
    validate_value,
)


def test_all_repository_markdown_is_registered_and_current() -> None:
    paths = validate_managed_documents()
    assert len(paths) == 22
    assert {path.as_posix() for path in paths} == {
        "docs/trace-dm-0.3.0/spec.en.md",
        "docs/trace-dm-0.3.0/spec.ko.md",
        "CHANGELOG.md",
        "CONTRIBUTING.md",
        "LICENSING.md",
        "README.md",
        "README.ko.md",
        "CONTRIBUTING.en.md",
        "LICENSING.en.md",
        "examples/README.ko.md",
        "docs/README.md",
        "docs/README.ko.md",
        "docs/REFERENCE-IMPLEMENTATION.en.md",
        "docs/LICENSING-TRANSITION.ko.md",
        "docs/LICENSING-REVIEW-1.1.ko.md",
        "docs/REFERENCE-IMPLEMENTATION.ko.md",
        "docs/TRACE-GATE-FRAMEWORK.ko.md",
        "docs/subframeworks/TRACE-AGENT-HARNESS.ko.md",
        "docs/subframeworks/TRACE-DOCUMENT-MANAGEMENT.ko.md",
        "docs/subframeworks/TRACE-DM-MIGRATION.ko.md",
        "examples/README.md",
        "templates/HANDOFF.md",
    }


def test_manifest_rejects_an_unregistered_markdown_document() -> None:
    value = deepcopy(load_yaml(MANAGED_DOCUMENT_MANIFEST))
    value["documents"].pop()

    errors = managed_document_errors(value, ROOT)

    assert any("unregistered managed documents" in error for error in errors)


def test_refresh_records_running_tool_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    manifest = tmp_path / MANAGED_DOCUMENT_MANIFEST.name
    copyfile(MANAGED_DOCUMENT_MANIFEST, manifest)
    monkeypatch.setattr("trace_gate.validation.MANAGED_DOCUMENT_MANIFEST", manifest)
    monkeypatch.setattr("trace_gate.__version__", "9.8.7")

    refresh = runpy.run_path(str(ROOT / "scripts/update_document_manifest.py"))["main"]
    assert refresh([]) == 0

    value = load_yaml(manifest)
    for record in [value, *value["documents"]]:
        assert record["provenance"]["tool_version"] == "trace-gate-framework/9.8.7"


def test_manifest_rejects_stale_content_digest() -> None:
    value = deepcopy(load_yaml(MANAGED_DOCUMENT_MANIFEST))
    value["documents"][0]["integrity"]["sha256"] = "0" * 64

    errors = managed_document_errors(value, ROOT)

    assert "README.md: sha256 mismatch" in errors


def test_manifest_rejects_duplicate_document_identity_and_path() -> None:
    value = deepcopy(load_yaml(MANAGED_DOCUMENT_MANIFEST))
    value["documents"].append(deepcopy(value["documents"][0]))

    errors = managed_document_errors(value, ROOT)

    assert "managed document paths must be unique" in errors
    assert "managed document artifact ids must be unique" in errors


@pytest.mark.parametrize(
    ("area", "field"),
    [("scope", "stage"), ("time", "observed_at")],
)
def test_manifest_requires_every_section_eight_minimum_field(
    area: str,
    field: str,
) -> None:
    value = deepcopy(load_yaml(MANAGED_DOCUMENT_MANIFEST))
    del value["documents"][0][area][field]

    with pytest.raises(ValueError, match=f"'{field}' is a required property"):
        validate_value(MANAGED_DOCUMENT_MANIFEST.name, value)
