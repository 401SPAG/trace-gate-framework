"""Local, read-only document queries. Authority, session and trust keys come from the host."""

from __future__ import annotations

import hmac
import json
import math
from collections import deque
from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from functools import lru_cache
from hashlib import sha256
from time import monotonic
from uuid import uuid4

from jsonschema import Draft202012Validator, FormatChecker

from .resources import resource_root


def wire(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def digest(data):
    return sha256(data).hexdigest()


def unpack(data):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate key")
        return result

    def invalid(value):
        raise ValueError(value)

    return json.loads(
        data.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid
    )


@lru_cache
def schema(kind):
    path = resource_root() / "docs/trace-dm-0.3.0" / (kind + ".schema.json")
    return Draft202012Validator(
        json.loads(path.read_bytes()), format_checker=FormatChecker()
    )


class Decision(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


HOLD = ("SERVICE_UNAVAILABLE", "INDEX_LAG", "LIMIT_REACHED", "VALIDATOR_ERROR")
BASE = {
    "TRACE.DM.G00.INTAKE",
    "TRACE.DM.G01.IDENTITY",
    "TRACE.DM.G02.SCHEMA",
    "TRACE.DM.G03.AUTHORITY",
    "TRACE.DM.G06.FRESHNESS",
    "TRACE.DM.G08.CONTEXT",
    "TRACE.DM.G04.INTEGRITY",
    "TRACE.DM.G07.ACCESS",
    "TRACE.DM.G15.CAPABILITY",
}
VECTOR = {"TRACE.DM.G13.EMBEDDING", "TRACE.DM.G14.SEMANTIC_RETRIEVAL"}
RELATIONS = "TRACE.DM.G16.RELATIONS"
CONSISTENCY = "TRACE.DM.G17.CONSISTENCY"
CONFIG = {
    "base": set(),
    "vector": {"vector"},
    "relations": {"relations"},
    "split": {"vector", "relations"},
    "unified": {"vector", "relations"},
}


@dataclass(frozen=True)
class Grant:
    """One immutable authorized selector in one group. Replace on revocation."""

    actor: str
    purpose: str
    group: str
    configuration: str
    approval_ref: str
    policy_ref: str
    configuration_ref: str
    selector_ref: str
    targets: tuple[str, ...]
    expires_at: str
    required: tuple[str, ...] = ("base",)
    omittable: tuple[str, ...] = ()
    query_vector: tuple[float, ...] = ()
    model: str = ""
    top_k: int = 10
    max_bytes: int = 1000000
    minimum_score: float = -1.0
    vector_precision: str = "float"
    relation_reviewers: tuple[str, ...] = ()
    relation_types: tuple[str, ...] = ()
    max_hops: int = 4
    max_visits: int = 100
    max_results: int = 20
    timeout_ms: int = 1000
    review_suggestions: bool = False

    def __post_init__(self):
        if self.configuration not in CONFIG:
            raise Decision("POLICY_MISMATCH")
        available = CONFIG[self.configuration] | {"base"}
        required = set(self.required)
        if (
            "base" not in required
            or not required <= available
            or not set(self.omittable) <= available - required
        ):
            raise Decision("POLICY_MISMATCH")
        limits = (
            self.top_k,
            self.max_bytes,
            self.max_hops,
            self.max_visits,
            self.max_results,
            self.timeout_ms,
        )
        if any(type(n) is not int or n < 1 for n in limits):
            raise Decision("POLICY_MISMATCH")
        if (
            type(self.review_suggestions) is not bool
            or not -1 <= self.minimum_score <= 1
            or self.vector_precision not in ("float", "int8")
        ):
            raise Decision("POLICY_MISMATCH")


def check_request(raw):
    try:
        value = unpack(raw)
    except (ValueError, RecursionError):
        raise Decision("INVALID_REQUEST") from None
    if not isinstance(value, dict) or value.get("contract") != "trace-dm-query":
        raise Decision("INVALID_REQUEST")
    if (
        isinstance(value.get("contract_version"), str)
        and value["contract_version"] != "0.3.0"
    ):
        raise Decision("UNSUPPORTED_VERSION")
    if not schema("request").is_valid(value):
        raise Decision("INVALID_REQUEST")
    try:
        datetime.fromisoformat(value["query"]["expires_at"])
    except ValueError:
        raise Decision("INVALID_REQUEST") from None
    return value["query"]


def authorize(q, grant, actor, now):
    if not grant or actor != grant.actor or actor != q["actor"]:
        raise Decision("ACCESS_DENIED")
    if any(
        datetime.fromisoformat(ts) <= now for ts in (grant.expires_at, q["expires_at"])
    ):
        raise Decision("EXPIRED")
    expected = {
        "purpose": grant.purpose,
        "group_id": grant.group,
        "configuration": grant.configuration,
        "approval_ref": grant.approval_ref,
        "policy_ref": grant.policy_ref,
        "configuration_ref": grant.configuration_ref,
        "selector_ref": grant.selector_ref,
    }
    if (
        any(q[k] != v for k, v in expected.items())
        or tuple(q["targets"]) != grant.targets
    ):
        raise Decision("POLICY_MISMATCH")
    if not set(grant.required) <= set(q["required"]):
        raise Decision("POLICY_MISMATCH")
    rel = q.get("relations")
    if rel and (
        not set(rel["types"]) <= set(grant.relation_types)
        or ("suggested" in rel["states"] and not grant.review_suggestions)
    ):
        raise Decision("POLICY_MISMATCH")


def gates(features):
    result = set(BASE)
    if features:
        result.add("TRACE.DM.G05.LINEAGE")
    if "vector" in features:
        result.update(VECTOR)
    if "relations" in features:
        result.add(RELATIONS)
    if {"vector", "relations"} <= features:
        result.add(CONSISTENCY)
    return sorted(result)


def bind(name, revision, data):
    return {"id": name, "revision": revision, "sha256": digest(wire(data))}


def projected(snapshot, kind):
    """The authoritative provider supplies a current group revision and source ledger."""
    if kind == "vector":
        records = {
            k: v["embedding"]
            for k, v in snapshot["documents"].items()
            if "embedding" in v and not v.get("deleted")
        }
    elif kind == "relations":
        # The authority supplies an append-only ledger ordered by revision.
        latest = {}
        for row in snapshot["links"]:
            previous = latest.get(row["id"])
            expected = digest(wire(previous)) if previous else None
            if row.get("previous") != expected:
                raise Decision("INTEGRITY_FAILURE")
            latest[row["id"]] = row
        records = list(latest.values())
    else:
        raise ValueError("unknown projection")
    return snapshot["revision"], records


def visible(snapshot, actor):
    docs = {}
    for name, doc in snapshot["documents"].items():
        if not isinstance(doc["readers"], list):
            raise Decision("INTEGRITY_FAILURE")
        if doc.get("deleted") or actor not in doc["readers"]:
            continue
        if (
            not name
            or not doc["revision"]
            or digest(doc["text"].encode()) != doc["sha256"]
        ):
            raise Decision("INTEGRITY_FAILURE")
        docs[name] = doc
    return docs


def vector_matches(records, docs, grant):
    query = grant.query_vector

    def unit(vector):
        length = math.hypot(*vector)
        if not length or not math.isfinite(length):
            raise Decision("INTEGRITY_FAILURE")
        return [v / length for v in vector]

    axis = unit(query)
    if (
        not grant.model
        or grant.top_k < 1
        or grant.vector_precision not in ("float", "int8")
    ):
        raise Decision("POLICY_MISMATCH")
    ranked = []
    for name, record in records.items():
        if name not in docs:
            continue
        doc = docs[name]
        if (
            record["model"] != grant.model
            or len(record["values"]) != len(axis)
            or record["source_revision"] != doc["revision"]
            or record["source_sha256"] != doc["sha256"]
            or not record["chunk"]
            or not record["split_rule"]
        ):
            raise Decision("REVISION_MISMATCH")
        direction = unit(record["values"])
        score = sum(x * y for x, y in zip(axis, direction))
        rank_score = score
        if grant.vector_precision == "int8":
            rank_score = sum(
                round(127 * x) * round(127 * y) for x, y in zip(axis, direction)
            )
        if score >= grant.minimum_score:
            ranked.append((-rank_score, name))
    return [name for _, name in sorted(ranked)[: grant.top_k]]


def related(links, docs, q, grant, actor):
    opts = q["relations"]
    limits = {
        k: min(opts[k], getattr(grant, k))
        for k in ("max_hops", "max_visits", "max_results", "timeout_ms")
    }
    deadline = monotonic() + limits["timeout_ms"] / 1000
    frontier = deque((name, 0) for name in q["targets"] if name in docs)
    seen = {name for name, _ in frontier}
    found = []
    visits = 0
    while frontier:
        current, depth = frontier.popleft()
        if depth >= limits["max_hops"]:
            continue
        for link in links:
            if monotonic() >= deadline:
                raise Decision("LIMIT_REACHED")
            start, end = link["from"], link["to"]
            if opts["direction"] == "incoming":
                start, end = end, start
            if start != current or end in seen or end not in docs:
                continue
            if link["type"] not in opts["types"] or link["state"] not in opts["states"]:
                continue
            proof = docs.get(link["evidence"])
            if not isinstance(link["readers"], list):
                raise Decision("INTEGRITY_FAILURE")
            if actor not in link["readers"] or proof is None:
                continue
            visits += 1
            if visits > limits["max_visits"] or len(found) >= limits["max_results"]:
                raise Decision("LIMIT_REACHED")
            if (
                not link["id"]
                or not link["author"]
                or not link["at"]
                or not link["location"]
                or (
                    link["state"] == "confirmed"
                    and link["reviewer"] not in grant.relation_reviewers
                )
                or link["evidence_sha256"] != proof["sha256"]
                or link["evidence_revision"] != proof["revision"]
                or any(
                    link[k + "_revision"] != docs[link[k]]["revision"]
                    for k in ("from", "to")
                )
            ):
                raise Decision("REVISION_MISMATCH")
            seen.add(end)
            found.append(end)
            frontier.append((end, depth + 1))
    return found


def allowed_omissions(q, grant):
    allowed = set(q["optional"]) & set(grant.omittable) if q["allow_reduced"] else set()
    if q["retrieval_mode"] != "hybrid":
        allowed.discard("vector")
    return allowed


def bindings(grant, snapshot):
    rev = snapshot["revision"]
    policy = bind(grant.policy_ref, rev, asdict(grant))
    config = bind(
        grant.configuration_ref, rev, [grant.group, grant.configuration, snapshot]
    )
    return policy, config


def source_binding(name, doc):
    return {"id": name, "revision": doc["revision"], "sha256": doc["sha256"]}


def index_binding(kind, revision, records):
    return bind(kind, revision, records)


def read_projections(q, grant, snapshot, stores):
    requested = set(q["optional"] + q["required"]) - {"base"}
    if set(stores) != CONFIG[grant.configuration]:
        raise Decision("POLICY_MISMATCH")
    if len(stores) == 2:
        try:
            same = stores["vector"].identity == stores["relations"].identity
        except OSError:
            # Compare intended paths if a store is offline; reads determine availability.
            same = stores["vector"].path == stores["relations"].path
        if same != (grant.configuration == "unified"):
            raise Decision("POLICY_MISMATCH")
    loaded, unavailable, problems = {}, set(), set()
    for kind in sorted(requested):
        try:
            rev, data = stores[kind].read(grant.group, kind)
            expected_rev, expected_data = projected(snapshot, kind)
            if rev != expected_rev:
                problems.add("INDEX_LAG")
            elif digest(wire(data)) != digest(wire(expected_data)):
                problems.add("INTEGRITY_FAILURE")
            else:
                loaded[kind] = data
        except ConnectionError:
            unavailable.add(kind)
        except Decision:
            raise
        except (ValueError, UnicodeError):
            problems.add("INTEGRITY_FAILURE")
    if unavailable - allowed_omissions(q, grant):
        problems.add("SERVICE_UNAVAILABLE")
    for code in ("INTEGRITY_FAILURE", "SERVICE_UNAVAILABLE", "INDEX_LAG"):
        if code in problems:
            raise Decision(code)
    return loaded, unavailable


@dataclass(frozen=True)
class Exchange:
    """Private transport envelope; only verified_result returns caller data."""

    receipt: bytes
    proof: str
    result: bytes | None


def current(authority, actor):
    grant, snapshot = authority(actor)
    if grant is None:
        raise Decision("ACCESS_DENIED")
    if snapshot["group"] != grant.group or not snapshot["revision"]:
        raise Decision("POLICY_MISMATCH")
    return grant, deepcopy(snapshot)


def snapshot_hash(grant, snapshot):
    return digest(wire([asdict(grant), snapshot]))


class QueryService:
    """The host supplies the authenticated actor, current authority and protected audit sink."""

    def __init__(self, authority, stores, *, issuer, key, audit):
        if not issuer or not isinstance(key, bytes) or len(key) < 32:
            raise ValueError(
                "a named issuer and a private key of at least 32 bytes are required"
            )
        self.authority = authority
        self.stores = stores
        self.issuer = issuer
        self.key = key
        self.audit = audit

    def legacy(self, raw, *, actor, pinned_handler):
        """Guard the host's pinned legacy parser, including an unmodified archived validator."""
        try:
            value = unpack(raw)
            if not isinstance(value, dict):
                raise Decision("INVALID_REQUEST")
            if (
                "contract" in value
                or "contract_version" in value
                or value.get("schema_version", "0.2.0") != "0.2.0"
            ):
                raise Decision("UNSUPPORTED_VERSION")
        except (ValueError, RecursionError) as exc:
            code = exc.code if isinstance(exc, Decision) else "INVALID_REQUEST"
            return self._exchange(raw, actor, routing_error=code)
        return pinned_handler(value, actor=actor)

    def query(self, raw, *, actor):
        return self._exchange(raw, actor)

    def _exchange(self, raw, actor, routing_error=None):
        rid = str(uuid4())
        evidence = {}
        result = None
        q = None
        policy = config = None
        indexes, sources, omitted, checks = [], [], [], {}
        try:
            if routing_error:
                raise Decision(routing_error)
            q = check_request(raw)
            grant, snapshot = current(self.authority, actor)
            authorize(q, grant, actor, datetime.now(UTC))
            checkpoint = snapshot_hash(grant, snapshot)
            docs = visible(snapshot, actor)
            loaded, missing = read_projections(q, grant, snapshot, self.stores)
            names = [n for n in q["targets"] if n in docs]
            if "vector" in loaded:
                ranked = vector_matches(loaded["vector"], docs, grant)
                names = (
                    list(dict.fromkeys(names + ranked))
                    if q["retrieval_mode"] == "hybrid"
                    else ranked
                )
            if "relations" in loaded:
                linked = related(loaded["relations"], docs, q, grant, actor)
                names = (
                    [n for n in names if n in linked] if "vector" in loaded else linked
                )
            if len(names) > grant.max_results:
                raise Decision("LIMIT_REACHED")
            sources = [source_binding(name, docs[name]) for name in names]
            items = [dict(**b, text=docs[b["id"]]["text"]) for b in sources]
            if "relations" in loaded and "suggested" in q["relations"]["states"]:
                # Keep provisional paths out of ordinary and confirmed-only answers.
                only_confirmed = dict(
                    q, relations=dict(q["relations"], states=["confirmed"])
                )
                confirmed = set(
                    related(loaded["relations"], docs, only_confirmed, grant, actor)
                )
                for item in items:
                    item["relation_state"] = (
                        "confirmed"
                        if item["id"] in confirmed
                        and "confirmed" in q["relations"]["states"]
                        else "suggested"
                    )
            latest, latest_snapshot = current(self.authority, actor)
            authorize(q, latest, actor, datetime.now(UTC))
            if snapshot_hash(latest, latest_snapshot) != checkpoint:
                raise Decision("REVISION_MISMATCH")
            policy, config = bindings(grant, snapshot)
            indexes = [
                index_binding(k, snapshot["revision"], v) for k, v in loaded.items()
            ]
            omitted = [
                {"function": k, "scope": q["selector_ref"]} for k in sorted(missing)
            ]
            result = wire(items)
            if len(result) > grant.max_bytes:
                raise Decision("LIMIT_REACHED")
            decision, code = (
                ("reduced", "OPTIONAL_UNAVAILABLE") if missing else ("complete", "OK")
            )
            for gate in gates(set(loaded)):
                checks[gate] = {
                    "status": "pass",
                    "evidence_ref": rid + "/" + gate,
                    "reason": "verified in this query",
                }
            evidence = {
                "checkpoint": checkpoint,
                "sources": sources,
                "indexes": indexes,
                "selector": q["selector_ref"],
                "executed": sorted(checks),
                "records": {
                    v["evidence_ref"]: {
                        "check": k,
                        "checkpoint": checkpoint,
                        "request": digest(raw),
                        "result": digest(result),
                    }
                    for k, v in checks.items()
                },
            }
        except Exception as exc:  # noqa: BLE001 -- a validator fault must produce no result
            code = exc.code if isinstance(exc, Decision) else "VALIDATOR_ERROR"
            decision = "hold" if code in HOLD else "reject"
            evidence = {"failure": code, "exception": type(exc).__name__}
            sources, indexes, omitted, checks, result = [], [], [], {}, None
            if q:
                for gate in gates(set(q["required"] + q["optional"]) - {"base"}):
                    checks[gate] = {
                        "status": "not_run",
                        "evidence_ref": None,
                        "reason": code,
                    }

        receipt = {
            "contract": "trace-dm-receipt",
            "contract_version": "0.3.0",
            "receipt_id": rid,
            "request_id": q["request_id"] if q else None,
            "request_version": "0.3.0" if q else None,
            "request_sha256": digest(raw),
            "issuer": self.issuer,
            "origin_proof_ref": rid + "/mac",
            "validator": "trace-dm-query/0.3.0",
            "checked_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "group_id": q["group_id"] if q else None,
            "policy": policy,
            "configuration": config,
            "sources": sources,
            "indexes": indexes,
            "mandatory_checks": sorted(checks),
            "checks": checks,
            "decision": decision,
            "code": code,
            "rule_ref": "TRACE-DM-0.3.0/4.1",
            "evidence_ref": rid,
            "rationale": code,
            "omitted": omitted,
            "result": {"count": len(sources), "sha256": digest(result)}
            if result is not None
            else None,
        }
        schema("receipt").validate(receipt)
        payload = wire(receipt)
        exchange = Exchange(
            payload, hmac.digest(self.key, payload, "sha256").hex(), result
        )
        self.audit(rid, exchange, evidence)
        return exchange


def verified_result(exchange, raw, *, actor, authority, trusted_keys, load_audit):
    """Return documents only after the caller authenticates and independently checks the receipt."""
    try:
        receipt = unpack(exchange.receipt)
    except (ValueError, RecursionError):
        raise Decision("INVALID_REQUEST") from None
    if not isinstance(receipt, dict) or not isinstance(receipt.get("issuer"), str):
        raise Decision("UNTRUSTED_ISSUER")
    key = trusted_keys.get(receipt.get("issuer"))
    if not key or not hmac.compare_digest(
        hmac.digest(key, exchange.receipt, "sha256").hex(), exchange.proof
    ):
        raise Decision("UNTRUSTED_ISSUER")
    if (
        not schema("receipt").is_valid(receipt)
        or receipt["request_sha256"] != digest(raw)
        or receipt["origin_proof_ref"] != receipt["receipt_id"] + "/mac"
    ):
        raise Decision("INVALID_REQUEST")
    if receipt["decision"] in ("hold", "reject"):
        if exchange.result is not None:
            raise Decision("INTEGRITY_FAILURE")
        raise Decision(receipt["code"])
    q = check_request(raw)
    grant, snapshot = current(authority, actor)
    authorize(q, grant, actor, datetime.now(UTC))
    policy, config = bindings(grant, snapshot)
    if (
        receipt["request_id"] != q["request_id"]
        or receipt["group_id"] != grant.group
        or receipt["policy"] != policy
        or receipt["configuration"] != config
    ):
        raise Decision("POLICY_MISMATCH")
    missing = {row["function"] for row in receipt["omitted"]}
    if (
        not missing <= allowed_omissions(q, grant)
        or len(missing) != len(receipt["omitted"])
        or any(row["scope"] != q["selector_ref"] for row in receipt["omitted"])
    ):
        raise Decision("POLICY_MISMATCH")
    used = set(q["required"] + q["optional"]) - missing - {"base"}
    required = gates(used)
    if set(required) != set(receipt["mandatory_checks"]) or set(required) != set(
        receipt["checks"]
    ):
        raise Decision("MISSING_EVIDENCE")
    try:
        recorded, evidence = load_audit(receipt["receipt_id"])
    except (KeyError, FileNotFoundError):
        raise Decision("MISSING_EVIDENCE") from None
    checkpoint = snapshot_hash(grant, snapshot)
    if recorded != exchange or evidence.get("checkpoint") != checkpoint:
        raise Decision("MISSING_EVIDENCE")
    for gate in required:
        check = receipt["checks"][gate]
        if (
            check["status"] != "pass"
            or check["evidence_ref"] != receipt["receipt_id"] + "/" + gate
        ):
            raise Decision("MISSING_EVIDENCE")
        expected_record = {
            "check": gate,
            "checkpoint": checkpoint,
            "request": digest(raw),
            "result": receipt["result"]["sha256"],
        }
        if evidence.get("records", {}).get(check["evidence_ref"]) != expected_record:
            raise Decision("MISSING_EVIDENCE")
    expected_indexes = [index_binding(k, *projected(snapshot, k)) for k in sorted(used)]
    if receipt["indexes"] != expected_indexes:
        raise Decision("REVISION_MISMATCH")
    if exchange.result is None or receipt["result"]["sha256"] != digest(
        exchange.result
    ):
        raise Decision("INTEGRITY_FAILURE")
    items = unpack(exchange.result)
    if (
        not isinstance(items, list)
        or len(items) != receipt["result"]["count"]
        or len(items) > grant.max_results
        or len(exchange.result) > grant.max_bytes
    ):
        raise Decision("INTEGRITY_FAILURE")
    docs = visible(snapshot, actor)
    bindings_used = []
    for item in items:
        doc = docs.get(item["id"])
        if doc is None:
            raise Decision("ACCESS_DENIED")
        b = source_binding(item["id"], doc)
        if any(item[k] != v for k, v in b.items()) or item["text"] != doc["text"]:
            raise Decision("REVISION_MISMATCH")
        bindings_used.append(b)
    if bindings_used != receipt["sources"]:
        raise Decision("MISSING_EVIDENCE")
    final_grant, final_snapshot = current(authority, actor)
    authorize(q, final_grant, actor, datetime.now(UTC))
    if snapshot_hash(final_grant, final_snapshot) != checkpoint:
        raise Decision("REVISION_MISMATCH")
    return items
