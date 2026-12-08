# TRACE-DM 0.3.0 reference specification

Local reference implementation · Based on draft 4

## 1 Scope

This specification defines five TRACE-DM configurations. Each configuration includes document control. Each document group can use vector search, relation search, or the two functions together.

Use [TRACE-DM 0.2.0][dm] for all requirements that this specification does not change. Use TRACE Core 1.1.0 for approval. A satisfactory check gives no approval for publication, deployment, external transfer, or operational writes.

Sections 2 to 7 give the requirements of this specification. In these sections, instructions and “must” show mandatory requirements after adoption. “Can” shows a capability or an option. The author recommends the trial sequence in section 8.

| Sections in 0.2.0 | Change in this specification |
|---|---|
| 1–8 and 14–19 | Use access and recovery controls for indexes. |
| 9 and 23 | Add relation search with two or more links. |
| 10–13 | Add a request format, a decision receipt, and three checks. |
| 20–22 | Add tests for each configuration and migration path. |

## 2 Group configuration

① Document control identifies the authoritative record, its owner, and its revisions. It includes the manifest, access rules, and integrity checks. The owner is the custodian of the authoritative record. A person or an organization can be the owner.

② Vector search uses embeddings to find content with a high similarity score. ③ Relation search uses the links in the relation register to find a path between objects.

| ID | Configuration | Vector search | Relation search | Storage |
|---|---|---|---|---|
| base | ① | Off | Off | Document store |
| vector | ①+② | On | Off | Vector index |
| relations | ①+③ | Off | On | Files, tables, or a graph database |
| split | ①+②+③ | On | On | Two different stores |
| unified | ①+(②+③) | On | On | One logical database |

Select one row for each document group in each project. If the settings do not agree with the selected row, reject them. Two databases can operate independently on the same server. This configuration is `split`.

Document control can use the project store. In `unified`, the model can operate independently of the database. The authoritative record can stay in a different store.

Do not change the definitions of `exact`, `semantic`, `hybrid`, or SEM-0 to SEM-3. The `graph` index type includes HNSW. This index type does not activate relation search. Keep the 0.2.0 limits for document structure searches.

## 3 Request and checks

The configuration shows the available functions. The request and the group policy identify the mandatory functions. In `unified`, document control can be sufficient for an ID lookup. For each request, do all mandatory checks in the group policy.

### 3.1 Validator selection

1. Before you select a validator, read the contract name and version.
2. For 0.3.0 requests, use a different schema and a different entry point from those for 0.2.0.
3. Do not put mandatory 0.2.0 fields at the top level of a 0.3.0 request.
4. If the version, a mandatory function, or a policy field is unknown, reject the request.
5. After the expiry time, reject the request.
6. If the same function is mandatory and optional, reject the request.
7. If the validator gives an error, stop the operation.
8. Do not send the request again in the 0.2.0 format.

If the validator cannot use the specified version, issue a rejection receipt under section 4.2. After a validator error, do not use the result.

### 3.2 Checks

Do the applicable checks from G00 to G12. For vector search, do G13 and G14. Before the search, examine the access rights. Immediately before you send the result, examine the access rights again.

| Check in this specification | Time | Items for the check |
|---|---|---|
| TRACE.DM.G15.CAPABILITY | Before each 0.3.0 request | Request, policy, and validator versions. Group, configuration, mandatory functions, and conditions for a reduced result. |
| TRACE.DM.G16.RELATIONS | During relation search | Access rights for each item in the path, evidence, relation status, revisions, and search limits. |
| TRACE.DM.G17.CONSISTENCY | Before you use the two results together | For each object in the intersection of the two results, compare the revisions and hashes. Examine access rights, deletions, and index coverage. |

The check numbers do not show the sequence of the checks. Include the evidence and the decision in the Core Confirm, Elevate, and handoff records.

### 3.3 Example

Find reports with a high similarity score and a `cites` link to the same indicator. Vector search and relation search are mandatory. If a temporary outage prevents relation search, use the “Hold” decision. If all checks are satisfactory and the search finds no reports, send the caller an empty result.

This complete request uses synthetic references.

```yaml
contract: trace-dm-query
contract_version: 0.3.0
query:
  request_id: example-001
  group_id: reports
  configuration: unified
  actor: reviewer
  purpose: lookup
  targets:
  - report-1
  expires_at: '2030-01-01T00:00:00Z'
  approval_ref: approval-1
  policy_ref: policy-1
  configuration_ref: unified-config-1
  selector_ref: selector-1
  required:
  - base
  - vector
  - relations
  optional: []
  allow_reduced: false
  retrieval_mode: semantic
  relations:
    types:
    - cites
    direction: outgoing
    states:
    - confirmed
    max_hops: 1
    max_results: 20
    max_visits: 100
    timeout_ms: 1000
```

## 4 Result and decision receipt

A receipt in this specification is a record of the checks and the decision. **Validator** — Record the request ID and hash. Record the revisions and hashes of the policy and configuration. Identify the validator, the time of the check, the source revisions, and the index versions.

Record the mandatory checks. Record the result of each check. For each check without a result, record the cause. Record the result hash. Identify the evidence and the rule for the decision. Show how you used the rule and the evidence to make the decision.

**Caller** — Do an authentication check on the issuer of the receipt. Make sure that the issuer is a trusted issuer. Make sure that this issuer is the source of this receipt. If an issuer or origin check has no satisfactory result or no evidence, reject the receipt. A hash is not sufficient for these checks. Compare the receipt with the request and the policy.

If the receipt does not agree with the request or policy, reject the result. If a mandatory check has no evidence of a satisfactory result, do not use the result.

### 4.1 Version routing and decision order

Use a separate legacy endpoint for a legacy envelope without a version. Pin the project validator and policy to a specific revision. Reject a new envelope at that endpoint. Do not infer the version from missing fields. Reject duplicate JSON keys before validation. Reject a missing or conflicting discriminator at the new endpoint. Use UNSUPPORTED_VERSION for an unknown version and INVALID_REQUEST for malformed input.

Apply the first applicable row. If several codes apply within a row, use the first applicable code in the receipt schema list. Keep all reasons in the protected audit record.

| Decision | Condition | Result |
|---|---|---|
| reject | Invalid, unsupported or expired request, access violation, integrity or revision conflict, policy mismatch, untrusted issuer or missing proof of a claimed check | null |
| hold | Required or non-waivable service unavailable, index behind the required checkpoint, incomplete search at a limit or validator error | null |
| reduced | Only a waivable optional service is unavailable. Both policy and request permit omission. All mandatory checks pass. | Authorized subset and omitted scope |
| complete | All applicable checks pass and the requested scope is complete. | Authorized result, including zero matches |

Use hold for an explicitly unfinished check. Reject a claim of success without evidence. A trusted dispatcher can issue a hold after an exception. If no trusted receipt is available, stop. The caller must reject an unverifiable receipt locally. Never return results or retry automatically after hold or reject.

### 4.2 Wire contract

Use the [request](request.schema.json) and [receipt](receipt.schema.json) schemas. The [request example](request.example.json) and [receipt example](receipt.example.json) are structural fixtures only. Use UTF-8 JSON and validate date-time formats in UTC. Hash the exact received request bytes and delivered result bytes with SHA-256. For malformed input, hash the received bytes. Set unavailable bindings to null. Never invent an identity or a check result.

Resolve references to immutable, authorized revisions. The selector specifies the search criteria and scope. Bind the actor to the authenticated session. Verify approval, group, configuration, policy, targets and expiry before execution and before delivery. Only explicit review requests can select suggested links. Enforce the stricter of the requested and policy limits. Reject a policy conflict.

Compute the mandatory checks independently from the request and trusted policy. Always include G04, G07 and G15 for release. Add G13–G14 for vector use, G16 for paths and G17 for combined results. Include all other applicable checks. Require identical mandatory lists as sets. Record unavailable optional services in omitted and in protected evidence. Exclude checks for omitted functions only if policy permits this. Verify source and index bindings for every used item. Check result count, hash and omitted scope against the authorized response.

Keep the full receipt in protected storage. Give an authorized verifier access to the proof. Authenticate the exact receipt bytes with detached proof at origin_proof_ref. Check trust, revocation and request binding. Give other callers only a safe status and an opaque reference. Never disclose restricted metadata. Schema validation alone cannot verify these runtime requirements.

For a reduced result, identify the missing function and scope. If an object is restricted, do not tell the caller that there is such an object. Do not give the caller the IDs, number, or paths of restricted objects. Use the sensitivity classification in the access policy. Keep sensitive data in the restricted audit record.

## 5 Relations and indexes

### 5.1 Relation register

Give each relation a permanent ID. Record the ID and revision of each endpoint. Record the type, direction, access rules, and status.

Identify the author, reviewer, and event time. Record the evidence location, source revision, and source hash.

A `cites` link points from a report to the object in the citation. A `derived_from` link points from a derivative to its source. For a time series, identify the observation and its publication or revision time.

Use the states `suggested`, `confirmed`, and `withdrawn`. Before you select `confirmed`, get the evidence and a record from an authorized reviewer. Do not use only a similarity score as evidence.

For a correction or withdrawal, add a record with a reference to the previous record. For standard answers, use only links with the state `confirmed`. Without a review request from the user, do not show links with the state `suggested`. In the review, identify the `suggested` links as a different group.

### 5.2 Path limits

Use only the permitted relation types and directions. Set limits for path depth, visit count, result count, and search time. In a cycle, prevent more than one visit to the same object.

Examine each object, link, and evidence item in the path. If you cannot read an item, do not use the path. If a limit stops the search, show that the result does not include all paths.

### 5.3 Index controls

For each vector, record the source revision and hash, chunk ID, and segmentation rules. Record the model ID, version, and vector dimensions. Include the vector and index hashes.

Approval for relation search gives no approval for embedding generation. Before an external transfer, examine the applicable policy and consent.

Keep the relations with the state `confirmed` and the withdrawal records independently of the indexes. Make sure that you can make each index again from the authoritative records and the relation register.

During each search, immediately prevent access to deleted items and restricted items. For historical data, use the access rules applicable when you do the search. Do not use previous access rights for historical data.

| Configuration | Consistency check |
|---|---|
| split | Record one cutoff for the two stores. Record the last applied change in each store. During replay, prevent duplicate entries. If changes at or before the cutoff are missing from a store, do not use the results together. |
| unified | Use the same snapshot for the two searches. As an alternative, compare revisions for each object in the intersection of the results. Do a check of each asynchronous index. |

## 6 Compatibility and migration

In the default migration plan, the two versions operate at the same time. For 0.2.0 requests, use the project validator. For 0.3.0 requests, use the 0.3.0 validator. If the 0.2.0 route can give results without a mandatory check, deactivate this route for the group.

Keep the 0.3.0 drivers and templates optional. After full migration, prevent new requests and writes on the 0.2.0 route. Keep the 0.2.0 records and validators for read-only audits.

Use the [migration procedure][migration] for each approved scope.

1. Identify the records, policies, validators, and all processes with write access.
2. Record the specification version, repository commit, Git file ID, and SHA-256. Identify the type of each value.
3. Make a copy for the trial.
4. When you change a copy of a record to the 0.3.0 format, give the copy a new revision.
5. Keep the source bytes, IDs, revisions, decisions, approvals, and failure records.
6. Record the hashes before and after conversion. Record the conversion rules. Record each problem without a solution and each item without a decision.
7. Compare the decisions and recovery results for the two versions.
8. In the approved scope, stop operational writes at the source and the destination.
9. Examine the last changes and the evidence that the destination received the data.
10. After the transfer, make sure that the authoritative record has only one owner. Make sure that the approval for write access includes each person or service with this access.
11. Until you complete the transfer, keep the write restrictions at the source and the destination.
12. After the transfer, prevent operational writes in the approved scope at the source. Before you start operational writes at the destination, get approval for these writes. Approval for the transfer is not sufficient.

If a failure occurs after the transfer, keep all new records. Before recovery, get approval for the recovery procedure. Approval for the transfer is not sufficient. Use the approved procedure. Do not overwrite new records with data from a previous backup.

## 7 Acceptance tests before adoption

| Test | Acceptance criteria |
|---|---|
| 0.2.0 records | For each 0.2.0 validator, use the inputs from its previous test. Compare the decisions and result hashes with the previous results of the same validator. The decisions and hashes must agree. Do this test for the two specification revisions. |
| Version boundary | The 0.2.0 route must reject a 0.3.0 request with mandatory checks. The caller must reject a receipt without evidence for these checks. |
| base and vector | The base configuration must operate without optional drivers. The vector configuration must keep the 0.2.0 modes, group limits, and fallback rules. |
| relations | Relation search must operate without embeddings. Do tests for paths with two or more links, restricted paths, relation states, cycles, and limits. |
| split and unified | Use the same test data for the two configurations. The decisions about access, revisions, and relations must agree. Compare recall for approximate search with the specified minimum. |
| Recovery | Do tests for delays, deletion, revocation, replay, partial transfer, and restoration. Recovery must not activate revoked permissions or links with the state `withdrawn`. |
| Installation | Do an installation test for the base package without optional drivers. Do an isolated installation test for each optional driver. Do all previous tests and the new configuration tests. |

If access rights increase or an ID or revision is missing, stop migration. If a link changes from `suggested` to `confirmed` without a review, stop migration. If a mandatory check is missing, stop migration. If the decision changes and the receipt does not show the cause, stop migration. If the recovery test result is not satisfactory, stop migration.

## 8 Trial sequence and decisions before adoption

Test isolated copies. Compare base and relations first. Then test all five configurations with permitted records. Keep existing services and disabled features unchanged.

After the synthetic trials, review the document access policy. Before adoption, select the check IDs, schemas, issuer authentication method, search limits, quality thresholds, and recovery targets. This specification gives no decision about the database, package version, or transfer date.

## 9 Evidence and status

The [baseline](baseline.json) identifies two revisions of the TRACE-DM 0.2.0 specification. It gives the expected status and result hash for seven synthetic retrieval tests.

A separate test starts with two citations. It keeps one citation in the first case and removes both in the second. In both cases, the IDs of the selected block and chunk and their total byte count stay the same. A citation alone does not show that a source supports a claim.

Another test omits an optional input. The receipt schema accepts `reduced` when all mandatory checks pass. It rejects `complete` for the same omission. If the mandatory integrity check is missing, it also rejects `reduced`.

For the local reference implementation, the adoption decision uses the available historical comparisons and the tests for all five configurations. The owner excluded comparisons whose original operating evidence could not be recovered. Record these comparisons as excluded. Omit them from both the number of tests evaluated and the number passed. Retain earlier decisions and failure records. This exclusion applies only to this adoption decision. See the [manifest][manifest] and the [license][license].

### Local reference implementation

Use `trace_gate.dm_query.QueryService.query` for 0.3.0. Put `QueryService.legacy` in front of each pinned 0.2.0 handler. The host must pass the authenticated principal and a consistent current grant and group snapshot. Read the grant from the authority on each call. The approved selector fixes the target IDs, group, vector model and query vector. The source provider owns document revision hashes, readers, deletions and the ordered link ledger. A model identifier includes its version. Link corrections refer to the digest of the previous link record.

The base package needs no projection driver. Run the [base example](../../examples/document_query.py). For the reference vector and relation stores, install the distribution built from `drivers/sqlite`. Use one SQLite path for `unified` or two independent paths for `split`. Call `ProjectionStore.rebuild` with the output of `projected` for the current revision. Repeat the rebuild after a restore. Each query compares the checkpoints and record content with the current authority. Old projections cannot grant access. The driver reads a group projection into memory and is intended for small, bounded groups.

Keep the receipt, detached MAC, result and evidence in the protected audit sink. Use `verified_result` before delivery. `FileAudit` stores each exchange once. Keep the MAC key in one trusted service boundary. Both the issuer and verifier can create a MAC. Remove a revoked issuer from the caller's key map. Return only approved fields to a client. For separate trust domains use an independently approved issuer authentication scheme.

The synthetic installation test uses a minimum recall@5 of 0.95 for int8 ranking against exhaustive cosine ranking. The recovery criterion is zero released stale or revoked items during partial rebuild or restoration. These are reference test criteria. An operator must set the workload, quality target and recovery time for the selected service.

[dm]: https://github.com/401SPAG/trace-gate-framework/blob/eb25e7f7970191b71bf3e4c5e774e68f099c7f18/docs/subframeworks/TRACE-DOCUMENT-MANAGEMENT.ko.md
[migration]: https://github.com/401SPAG/trace-gate-framework/blob/eb25e7f7970191b71bf3e4c5e774e68f099c7f18/docs/subframeworks/TRACE-DM-MIGRATION.ko.md
[license]: https://github.com/401SPAG/trace-gate-framework/blob/eb25e7f7970191b71bf3e4c5e774e68f099c7f18/LICENSING.md
[manifest]: ../managed-document-manifest.yaml
