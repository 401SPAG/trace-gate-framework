"""Perform a base lookup with a private local audit directory and an authenticated caller."""

import json
import secrets
from datetime import UTC, datetime, timedelta
from tempfile import TemporaryDirectory

from trace_gate.dm_audit import FileAudit
from trace_gate.dm_query import Grant, QueryService, digest, verified_result, wire
from trace_gate.resources import resource_root


def main():
    template = resource_root() / "docs/trace-dm-0.3.0/request.example.json"
    envelope = json.loads(template.read_bytes())
    query = envelope["query"]
    expiry = (
        (datetime.now(UTC) + timedelta(minutes=5)).isoformat().replace("+00:00", "Z")
    )
    query["expires_at"] = expiry
    # In a host application the grant and principal come from its trusted access service.
    grant = Grant(
        "reviewer",
        "lookup",
        "reports",
        "base",
        "approval-1",
        "policy-1",
        "config-1",
        "selector-1",
        ("report-1",),
        expiry,
    )
    doc = {
        "text": "Example report",
        "revision": "1",
        "readers": ["reviewer"],
        "sha256": digest(b"Example report"),
    }
    snapshot = {
        "group": "reports",
        "revision": "1",
        "documents": {"report-1": doc},
        "links": [],
    }

    def authority(actor):
        return (grant if actor == "reviewer" else None), snapshot

    key = secrets.token_bytes(32)
    raw = wire(envelope)
    with TemporaryDirectory() as private:
        audit = FileAudit(private)
        service = QueryService(authority, {}, issuer="local", key=key, audit=audit)
        exchange = service.query(raw, actor="reviewer")
        items = verified_result(
            exchange,
            raw,
            actor="reviewer",
            authority=authority,
            trusted_keys={"local": key},
            load_audit=audit.__getitem__,
        )
        assert [item["text"] for item in items] == ["Example report"]


if __name__ == "__main__":
    main()
