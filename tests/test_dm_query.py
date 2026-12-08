"""End-to-end synthetic acceptance for the public Python API and optional store."""

import hmac
import sqlite3
import sys
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from trace_gate.dm_query import (
    Decision,
    Exchange,
    Grant,
    QueryService,
    digest,
    projected,
    unpack,
    verified_result,
    wire,
)
from trace_gate.validation import validate_value

try:
    from trace_dm_sqlite import ProjectionStore
except ImportError:
    # Source-checkout tests. The package job imports both installed distributions in isolation.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "drivers/sqlite/src"))
    from trace_dm_sqlite import ProjectionStore


CONFIGS = ("base", "vector", "relations", "split", "unified")
MIN_RECALL = 1.0  # Fixed before running the exact cosine reference driver.
KEY = b"synthetic-local-test-key".ljust(32, b".")


def fixture(tmp, config):
    docs = {}
    for name, vector in zip("abcd", [[0, 1], [1, 0], [0.8, 0.6], [-1, 0]]):
        sha = digest(name.encode())
        docs[name] = {
            "revision": "1",
            "text": name,
            "sha256": sha,
            "readers": ["reader"],
            "embedding": {
                "model": "example@1",
                "chunk": name + "-1",
                "split_rule": "whole@1",
                "source_revision": "1",
                "source_sha256": sha,
                "values": vector,
            },
        }

    def link(start, end, state="confirmed"):
        return dict(
            id=start + end,
            type="cites",
            state=state,
            readers=["reader"],
            evidence="a",
            evidence_sha256=docs["a"]["sha256"],
            evidence_revision="1",
            author="author",
            reviewer="reviewer",
            at="2026-01-01",
            location="paragraph-1",
            **{"from": start, "to": end, "from_revision": "1", "to_revision": "1"},
        )

    snap = {
        "group": "g",
        "revision": "1",
        "documents": docs,
        "links": [
            link("a", "b"),
            link("b", "c"),
            link("c", "a"),
            link("c", "d", "suggested"),
        ],
    }
    grant = Grant(
        "reader",
        "lookup",
        "g",
        config,
        "approval",
        "policy",
        "config",
        "selector",
        ("a",),
        "2099-01-01T00:00:00Z",
        query_vector=(1, 0),
        model="example@1",
        top_k=2,
        relation_types=("cites",),
        relation_reviewers=("reviewer",),
    )
    available = {
        "base": [],
        "vector": ["vector"],
        "relations": ["relations"],
        "split": ["vector", "relations"],
        "unified": ["vector", "relations"],
    }[config]
    stores = {}
    for kind in available:
        stores[kind] = ProjectionStore(
            tmp / ("shared" if config == "unified" else kind)
        )
        stores[kind].rebuild("g", {kind: projected(snap, kind)})
    q = {
        "request_id": "q",
        "group_id": "g",
        "configuration": config,
        "actor": "reader",
        "purpose": "lookup",
        "targets": ["a"],
        "expires_at": grant.expires_at,
        "approval_ref": "approval",
        "policy_ref": "policy",
        "configuration_ref": "config",
        "selector_ref": "selector",
        "required": ["base", *available],
        "optional": [],
        "allow_reduced": False,
        "retrieval_mode": "semantic" if "vector" in available else "exact",
    }
    if "relations" in available:
        q["relations"] = {
            "types": ["cites"],
            "direction": "outgoing",
            "states": ["confirmed"],
            "max_hops": 4,
            "max_visits": 100,
            "max_results": 20,
            "timeout_ms": 1000,
        }
    auth = [grant, snap]
    audit = {}

    def append(rid, exchange, evidence):
        assert rid not in audit
        audit[rid] = exchange, evidence

    service = QueryService(
        lambda actor: auth, stores, issuer="local", key=KEY, audit=append
    )
    return q, auth, service, audit


def request(q):
    return wire({"contract": "trace-dm-query", "contract_version": "0.3.0", "query": q})


def verify(service, audit, raw, exchange):
    return verified_result(
        exchange,
        raw,
        actor="reader",
        authority=service.authority,
        trusted_keys={"local": KEY},
        load_audit=audit.__getitem__,
    )


def run(q, service, audit):
    raw = request(q)
    exchange = service.query(raw, actor="reader")
    return [item["id"] for item in verify(service, audit, raw, exchange)]


def rebuild(service, snap):
    for kind, store in service.stores.items():
        store.rebuild("g", {kind: projected(snap, kind)})


@pytest.mark.parametrize("config", CONFIGS)
def test_installed_modes(tmp_path, config):
    q, auth, s, a = fixture(tmp_path, config)
    if config == "relations":
        for doc in auth[1]["documents"].values():
            del doc["embedding"]
    ids = run(q, s, a)
    assert ids == (["a"] if config == "base" else ["b", "c"])
    if config in ("split", "unified", "vector"):
        assert len({"b", "c"} & set(ids)) / 2 >= MIN_RECALL
    if config != "base":
        q.update(required=["base"], retrieval_mode="exact")
        q.pop("relations", None)
        assert run(q, s, a) == ["a"]


def test_version_routing_and_receipt_integrity(tmp_path):
    q, _auth, s, a = fixture(tmp_path, "unified")
    raw = request(q)
    with pytest.raises(ValueError, match="UNSUPPORTED_VERSION"):
        validate_value("document-access-intent.yaml", unpack(raw))
    for malformed, code in [
        (raw.replace(b"0.3.0", b"9.0.0"), "UNSUPPORTED_VERSION"),
        (b'{"x":1,"x":1}', "INVALID_REQUEST"),
        (b"{}", "INVALID_REQUEST"),
    ]:
        x = s.query(malformed, actor="reader")
        assert x.result is None and unpack(x.receipt)["code"] == code
    x = s.query(raw, actor="reader")
    with pytest.raises(Decision, match="UNTRUSTED_ISSUER"):
        verify(s, a, raw, replace(x, proof="0" * 64))
    r = unpack(x.receipt)
    r["mandatory_checks"].remove("TRACE.DM.G16.RELATIONS")
    del r["checks"]["TRACE.DM.G16.RELATIONS"]
    payload = wire(r)
    with pytest.raises(Decision, match="MISSING_EVIDENCE"):
        verify(
            s,
            a,
            raw,
            Exchange(payload, hmac.digest(KEY, payload, "sha256").hex(), x.result),
        )
    a[r["receipt_id"]][1]["records"].clear()
    with pytest.raises(Decision, match="MISSING_EVIDENCE"):
        verify(s, a, raw, x)


@pytest.mark.parametrize("config", ["split", "unified"])
def test_recovery_lag_deletion_and_replay(tmp_path, config):
    q, auth, s, a = fixture(tmp_path, config)
    snap = auth[1]
    old = request(q)
    response = s.query(old, actor="reader")
    backups = {}
    for path in {store.path for store in s.stores.values()}:
        backups[path] = path.with_suffix(".backup")
        with (
            closing(sqlite3.connect(path)) as original,
            closing(sqlite3.connect(backups[path])) as backup,
        ):
            original.backup(backup)
    snap["revision"] = "2"
    snap["links"].append(
        dict(
            snap["links"][0], state="withdrawn", previous=digest(wire(snap["links"][0]))
        )
    )
    snap["documents"]["c"]["deleted"] = True
    snap["documents"]["b"]["readers"] = []
    s.stores["vector"].rebuild("g", {"vector": projected(snap, "vector")})
    with pytest.raises(Decision, match="INDEX_LAG"):
        run(q, s, a)
    with pytest.raises(Decision):
        verify(s, a, old, response)
    rebuild(s, snap)
    rebuild(s, snap)
    assert run(q, s, a) == []
    for path, backup in backups.items():
        with (
            closing(sqlite3.connect(backup)) as source,
            closing(sqlite3.connect(path)) as destination,
        ):
            source.backup(destination)
    with pytest.raises(Decision, match="INDEX_LAG"):
        run(q, s, a)
    rebuild(s, snap)
    assert run(q, s, a) == []


def test_paths_grants_limits_and_review(tmp_path):
    q, auth, s, a = fixture(tmp_path, "relations")
    q["relations"]["max_results"] = 1
    with pytest.raises(Decision, match="LIMIT_REACHED"):
        run(q, s, a)
    q["relations"]["max_results"] = 10
    q["relations"]["states"] = ["suggested", "confirmed"]
    with pytest.raises(Decision, match="POLICY_MISMATCH"):
        run(q, s, a)
    auth[0] = replace(auth[0], review_suggestions=True)
    raw = request(q)
    items = verify(s, a, raw, s.query(raw, actor="reader"))
    assert [(i["id"], i["relation_state"]) for i in items] == [
        ("b", "confirmed"),
        ("c", "confirmed"),
        ("d", "suggested"),
    ]
    auth[1]["documents"]["b"]["readers"] = []
    assert run(q, s, a) == []


def test_optional_vector_and_required_outage(tmp_path):
    q, auth, s, a = fixture(tmp_path, "vector")
    s.stores["vector"].path.unlink()
    with pytest.raises(Decision, match="SERVICE_UNAVAILABLE"):
        run(q, s, a)
    auth[0] = replace(auth[0], omittable=("vector",))
    q.update(
        optional=["vector"],
        required=["base"],
        allow_reduced=True,
        retrieval_mode="hybrid",
    )
    assert run(q, s, a) == ["a"]
    assert unpack(next(reversed(a.values()))[0].receipt)["decision"] == "reduced"
    q["retrieval_mode"] = "semantic"
    with pytest.raises(Decision, match="SERVICE_UNAVAILABLE"):
        run(q, s, a)


def test_corrupt_projection(tmp_path):
    q, _auth, s, a = fixture(tmp_path, "unified")
    with sqlite3.connect(s.stores["vector"].path) as db:
        db.execute("UPDATE projections SET records='{}' WHERE kind='vector'")
    with pytest.raises(Decision, match="INTEGRITY_FAILURE"):
        run(q, s, a)


def test_legacy_adapter_protects_pinned_handler(tmp_path):
    q, _auth, s, a = fixture(tmp_path, "relations")

    def legacy(value, *, actor):
        assert actor == "reader"
        return value["old"]

    assert (
        s.legacy(b'{"old":"previous decision"}', actor="reader", pinned_handler=legacy)
        == "previous decision"
    )
    response = s.legacy(request(q), actor="reader", pinned_handler=legacy)
    assert unpack(response.receipt)["decision"] == "reject"
    assert response.result is None
    with pytest.raises(Decision, match="UNSUPPORTED_VERSION"):
        verify(s, a, request(q), response)


@pytest.mark.parametrize(
    "mutation", ["acl", "withdraw", "delete", "evidence", "reviewer"]
)
def test_revocations_individually(tmp_path, mutation):
    q, auth, s, a = fixture(tmp_path, "relations")
    assert run(q, s, a) == ["b", "c"]
    snap = auth[1]
    snap["revision"] = "2"
    if mutation == "acl":
        snap["links"][0]["readers"] = []
    elif mutation == "withdraw":
        row = snap["links"][0]
        snap["links"].append(dict(row, state="withdrawn", previous=digest(wire(row))))
    elif mutation == "delete":
        snap["documents"]["b"]["deleted"] = True
    elif mutation == "evidence":
        snap["documents"]["a"]["readers"] = []
    else:
        auth[0] = replace(auth[0], relation_reviewers=())
    rebuild(s, snap)
    if mutation == "reviewer":
        with pytest.raises(Decision, match="REVISION_MISMATCH"):
            run(q, s, a)
    else:
        assert run(q, s, a) == []


def test_approximate_recall_and_store_equivalence(tmp_path):
    import math
    import random

    # Fixed deterministic workload. The exact oracle does not call the driver.
    minimum_recall = 0.95
    rng = random.Random(1903)

    def direction():
        values = [rng.gauss(0, 1) for _ in range(8)]
        length = math.sqrt(sum(v * v for v in values))
        return [v / length for v in values]

    corpus = {str(i): direction() for i in range(128)}
    queries = [direction() for _ in range(24)]
    results = {}
    for config in ("split", "unified"):
        store = tmp_path / config
        store.mkdir()
        q, auth, s, a = fixture(store, config)
        snap = auth[1]
        snap["links"] = []
        for name, vector in corpus.items():
            sha = digest(name.encode())
            snap["documents"][name] = {
                "text": name,
                "readers": ["reader"],
                "revision": "1",
                "sha256": sha,
                "embedding": {
                    "model": "example@1",
                    "chunk": name,
                    "split_rule": "whole@1",
                    "source_revision": "1",
                    "source_sha256": sha,
                    "values": vector,
                },
            }
            row = dict(
                id="a/" + name,
                type="cites",
                state="confirmed",
                readers=["reader"],
                evidence="a",
                evidence_sha256=snap["documents"]["a"]["sha256"],
                evidence_revision="1",
                author="owner",
                reviewer="reviewer",
                at="2026-01-01",
                location="p1",
                **{"from": "a", "to": name, "from_revision": "1", "to_revision": "1"},
            )
            snap["links"].append(row)
        for name in "abcd":
            del snap["documents"][name]["embedding"]
        rebuild(s, snap)
        q["relations"].update(max_hops=1, max_results=150, max_visits=150)
        results[config] = []
        hits = 0
        for query in queries:
            auth[0] = replace(
                auth[0],
                query_vector=tuple(query),
                vector_precision="int8",
                top_k=5,
                max_results=150,
                max_visits=150,
            )
            oracle = sorted(
                corpus, key=lambda n: -sum(a * b for a, b in zip(query, corpus[n]))
            )[:5]
            observed = run(q, s, a)
            hits += len(set(observed) & set(oracle))
            results[config].append(observed)
        print(config, "recall@5", hits, "/", len(queries) * 5)
        assert hits / (len(queries) * 5) >= minimum_recall
    assert results["split"] == results["unified"]


def test_audit_and_check_immediately_before_release(tmp_path):
    from trace_gate.dm_audit import FileAudit

    q, auth, s, _ = fixture(tmp_path, "base")
    journal = FileAudit(tmp_path / "protected")
    s.audit = journal
    raw = request(q)
    exchange = s.query(raw, actor="reader")
    assert verify(s, journal, raw, exchange)[0]["id"] == "a"
    rid = unpack(exchange.receipt)["receipt_id"]
    with pytest.raises(FileExistsError):
        journal(rid, *journal[rid])
    auth[0] = None
    with pytest.raises(Decision, match="ACCESS_DENIED"):
        verify(s, journal, raw, exchange)


@pytest.mark.parametrize("code", ["EXPIRED", "ACCESS_DENIED", "POLICY_MISMATCH"])
def test_fail_closed_session_and_policy(tmp_path, code):
    q, _auth, s, a = fixture(tmp_path, "base")
    if code == "EXPIRED":
        q["expires_at"] = "2000-01-01T00:00:00Z"
    elif code == "ACCESS_DENIED":
        q["actor"] = "another reader"
    else:
        q["selector_ref"] = "unknown"
    with pytest.raises(Decision, match=code):
        run(q, s, a)


def test_no_release_on_authority_change_during_search(tmp_path):
    q, auth, s, _a = fixture(tmp_path, "vector")

    def latest(actor):
        nonlocal calls
        calls += 1
        return auth if calls == 1 else [None, auth[1]]

    calls = 0
    s.authority = latest
    x = s.query(request(q), actor="reader")
    assert unpack(x.receipt)["code"] == "ACCESS_DENIED" and x.result is None


def test_reject_data_after_revocation_while_checking_evidence(tmp_path):
    q, auth, service, audit = fixture(tmp_path, "base")
    raw = request(q)
    exchange = service.query(raw, actor="reader")

    def read_and_revoke(rid):
        auth[0] = None
        return audit[rid]

    with pytest.raises(Decision, match="ACCESS_DENIED"):
        verified_result(
            exchange,
            raw,
            actor="reader",
            authority=service.authority,
            trusted_keys={"local": KEY},
            load_audit=read_and_revoke,
        )


def test_edge_evidence_must_be_visible_without_disclosing_the_edge(tmp_path):
    q, auth, service, audit = fixture(tmp_path, "relations")
    snapshot = auth[1]
    row = snapshot["links"][0]
    row.update(evidence="d", evidence_sha256=snapshot["documents"]["d"]["sha256"])
    rebuild(service, snapshot)
    assert run(q, service, audit) == ["b", "c"]
    snapshot["documents"]["d"]["readers"] = []
    assert run(q, service, audit) == []


def test_reject_wrong_storage_topology(tmp_path):
    q, _, service, audit = fixture(tmp_path, "split")
    service.stores["relations"] = service.stores["vector"]
    with pytest.raises(Decision, match="POLICY_MISMATCH"):
        run(q, service, audit)
