# Changelog

## Proposed — 3.0.0.dev0

The following Core execution templates require `framework_id: TRACE-GATE` and `schema_version: "0.2.0"`:

- `agent-run.yaml`
- `tool-definition.yaml`
- `subagent-task.yaml`

Use these templates for new records. Keep existing records in their original format. Use the validator for the revision that produced each record.

TRACE-DM retains its proposed 0.3.0 request and receipt schemas. The public tests use synthetic inputs. The read-only reference service checks versioned requests, issues authenticated receipts, and verifies the evidence before it returns results. An optional SQLite distribution supports vector and relation projections in one or two stores.

## Unreleased — Python 3.15 archive compatibility

- Open gzip migration archives in binary read mode. CI now runs the full suite and checks the installed distributions on Python 3.12 and 3.15.

## Unreleased — Documentation and CI (2026-11-27)

- Updated the bilingual guides with reproducible Gate and runtime examples.
- Updated checkout to v7.0.1 and setup-python to v7.1.0 for Node.js 24. The workflow tests the Python package on Python 3.12. [PR #14](https://github.com/401SPAG/trace-gate-framework/pull/14)
- Corrected the Core example to use evaluator 1.1.1 and aligned the TRACE-DM access plan with the receipt template. [PR #15](https://github.com/401SPAG/trace-gate-framework/pull/15)
- Manifest refreshes now record the running package version. The TRACE-DM migration document's effective date is unconfirmed.

## Unreleased — Optional DM provenance profile 0.1.0 / package 2.1.0

- Add source locators, relation direction checks, context-use receipts and run lineage as an opt-in schema alongside the existing Core and DM contracts.
- Add offline Docling, PROV, OpenLineage and Croissant adapters, host-bound read grants, cell review checks and optional PostgreSQL projection scripts.
- Package the canonical contracts, examples and managed documents for installed validators.

## Unreleased — Bilingual documentation (2026-11-14)

- Added English/Korean entry READMEs, documentation maps and examples, an English implementation guide, and English contribution/licensing reading translations.
- Clarified Core/DM responsibilities, timeout and resumption limits, canonical context, and independent version markers without changing execution logic or license grants.
- Registered language counterparts and provenance in TRACE-DM; updated documentation coverage checks. Detailed Korean specifications and historical agreement texts are retained.
- 국·영문 안내·예제와 영문 사용·기여·라이선스 안내를 추가했다. 개념과 구현의 범위, 타임아웃·재개 조건 및 용어를 맞췄으며 실행 로직·허락 조건은 변경하지 않았다. 상세 국문 규격과 과거 합의 원문을 보존하고 문서 등록·검증을 동기화했다.

## Unreleased — License clarification / package 2.0.1 (2026-11-14)

- 코드 조건 `1.1`에서 상업적 배포 제한과 비상업적 원본 배포 허용의 충돌을 교정하고 사업 목적 PoC·내부/외부 수신자·원격 기능·독립 입력/출력의 경계를 명시했다.
- README·LICENSING·CONTRIBUTING을 대조해 기존 자료의 기여 예외와 새 기여자의 리뷰·통합·상업적 재허락 동의를 분리했다. 실제 계약 당사자·대상 commit·합의 버전·동의 기록을 수동 확인하며 GitHub 약관상 독립 권한과 기존 허락을 보존한다.
- [검토 기록](docs/LICENSING-REVIEW-1.1.ko.md)에 L1–L8, 14개 사용 사례와 남는 한계를 기록했다. 이전 코드 1.0·CONTRIBUTING 원문을 보존하고 배포 조건·패키지 메타데이터·TRACE-DM 문서 등록을 동기화했다. 버전 상수 외 실행 로직은 변경하지 않는다.

## Unreleased — Licensing transition / package 2.0.0 (2026-11-14)

- 문서 공개 조건을 CC BY-NC-ND 4.0으로, 신규 코드 허락을 상업적 이용·수정본 외부 배포를 제한하는 별도 소프트웨어 조건으로 정리했다. 공식 기여 제출·검토용 예외와 신규 기여자의 명시적 권리 허락을 함께 제공한다.
- 기존 CC BY 등으로 유효하게 허락된 권한은 보존한다. 변경 전 커밋·전체 파일 해시와 이전 LICENSE 원문을 보존하고 적용 범위를 [라이선스 안내](LICENSING.md)와 [전환 기록](docs/LICENSING-TRANSITION.ko.md)에 명시했다.
- README·CONTRIBUTING·관련 문서·TRACE-DM manifest를 동기화했다. Python 패키지를 `2.0.0`으로 구별하고 배포 메타데이터와 라이선스 파일 동봉을 추가했다. 이 버전 변경은 실행 로직이나 Core/DM 계약을 변경하지 않으며, 패키지 레지스트리 게시나 새 릴리스 태그 생성을 뜻하지 않는다.

## Unreleased — Core/DM boundary hardening (2026-10-17)

- 리뷰의 6개 취약 동작을 먼저 실패 회귀로 고정한 뒤 교정했다. verifier 필수, checkpoint chain 검증, 실패 시도 예산·절대 deadline·명시 resume·결과 불명 쓰기 차단을 추가했다.
- evaluator `1.1.1`은 finite/type/schema 검증과 evidence refs 필수를 적용한다. bound evaluator는 외부 신뢰 digest와 run/revision/Gate/facts/freshness를 결합한다. 기존 receipt는 소급 갱신하지 않는다.
- Context selector는 active profile, 명시 대상, 건수·유효기간·필드·tier digest를 검증한다. 기존 adapter는 검증 metadata를 추가해야 하며 자동 호환 우회는 없다.
- writer의 조상/자손·로컬 alias 충돌 및 미조정 만료 lease 재사용을 차단한다. 분산 fencing과 cancellation ACK는 여전히 운영 adapter 책임이다.
- 적합성 연결표와 승인 범위 재사용 규칙, 품질 adapter의 합성 연결 검증을 추가했다. 코드 게시와 운영 활성화를 분리하며 실제 서비스·데이터·모델 호출은 변경하지 않는다.

## Unreleased — TRACE-DM-MIGRATION 0.1.0

- 후속 호환성 교정: migration plan/package의 payload revision과 relocation old/new payload revision 네 필드만 최소 길이 3→1로 바꿔 `r1`/`r5` 원문을 보존한다. 기존 link/stream revision과 맞추며 다른 ID·management revision·core schema는 변경하지 않는다. 네 필드의 허용 alphabet은 유지하고 정규식의 정확한 끝 검사를 보강해 trailing newline도 거부한다. JSON/YAML·synthetic archive roundtrip, 내용/hash 보존·invalid revision·다른 ID 제약 회귀를 추가했다. 다른 core 소비자 전체의 짧은 revision 호환성을 뜻하지 않는다.
- 8단계 scoped migration 방법론과 수신 완료·bilateral cutover·업무 재개 분리 계약을 추가했다.
- 기존 TRACE-DM lifecycle/core schema를 변경하지 않는 additive schema와 템플릿 11개(전체 24개)를 추가했다.
- 승인 plan digest, scope/parent/shared owner, writer fencing 증적, relocation revision, 단일 cutover receipt·입력 digest, idempotent 재개·실패 이력·신규 데이터 보존 보상 계약을 검증한다.
- 제한형 USTAR/gzip 안전 해제와 archive/내부 manifest/per-file·복원 hash 검증, path/link/권한/압축폭탄 음성 테스트를 추가했다.
- failure checkpoint/PASS 주입을 통한 단계 우회와 abort 전이 누락을 재현하고 회귀 테스트로 교정했다. 실패/abort는 직전 checkpoint를 유지하며 abort는 명시 승인·writer-hold 증적을 요구하는 terminal 상태다.
- 상대 링크 descriptor 정적 검증과 opt-in 실제 복원 adapter를 분리했다. 원 target 문자열/ID/hash, containment·cycle·target 검증과 일반 파일 후 마지막 링크 생성, 후속 regular restore 차단을 검사한다. 기본 archive 링크 거부는 유지한다.
- raw `alias/../file`의 lexical/OS 해석 불일치를 실제 synthetic symlink로 재현·교정했다. 정규화로 제거되는 경로까지 중간 symlink·missing/non-directory를 거부하고 정상 `../file`·terminal chain은 유지한다. runtime raw no-follow 검사와 생성/사후/replay의 readlink·OS target identity 대조, hash 불일치·완료 receipt 차단 회귀 테스트를 추가했다.
- 별도 raw chunk-set 형식에 bounded streaming pack/restore, 단일 대형 파일 분할, offset·part/whole hash·exact inventory, 예산·디스크 경계, 실패 보존과 명시적 동일 정책 resume를 추가했다. 기본 archive 256MiB 한도는 유지한다.
- 물리 이전과 reference-only 계획·증적·digest·완료 의미를 구분했다. 외부 payload owner/위치/version/hash/권한/지속성·dependency/rollback을 결합하며 reference-only로 자동 축소하지 않는다.
- 공개 예제를 외부 저장소·개발/실행 엔진 의존성·상대 참조·대형 artifact로 일반화했다. 실제 distributed writer fencing, 외부 저장소 복원·엔진 검증·프로젝트 이전·업무 활성화는 제공하지 않는다. 작은 synthetic fixture PASS는 실제 대형 자료의 복원 증명이 아니다.

## 1.1.0 — 2026-08-02

### Added

- TRACE core, TRACE-DM 통합 JSON Schema
- semantic validator와 fail-closed 네거티브 테스트
- deterministic Gate evaluator, input digest와 receipt digest
- TRACE-DM context selector와 provider-neutral Prompt Envelope
- typed model/tool/verifier Run Kernel
- read-only 병렬 batch와 serial mutation Tool Gateway
- append-only JSONL checkpoint와 resume
- bounded subagent scope, writer lease, cancellation과 conflict-safe merge
- GitHub Actions conformance workflow와 실행 예제
- TRACE-DM `0.2.0`의 선택적 객체 그룹 embedding과 governed semantic retrieval
- 그룹별 flat·graph·provider-managed index 선택 계약
- 저장소 Markdown 전체의 TRACE-DM 공통 metadata partition manifest와 drift 검증

### Changed

- TRACE core 문서 버전을 `1.1.0`으로 갱신했다.
- `gate-decision.yaml`은 사람이 `status`를 입력하지 않고 evaluator가 facts에서 계산하도록 변경했다.
- TRACE-DM에서 검증된 Summary의 context projection 역할과 원본 확대 조건을 명확히 했다.

### Compatibility note

1.0.0 Gate Decision을 이전할 때 기존 status는 historical evidence로 보존한다. `thresholds`를 `required`로 옮기고 evaluator ID·version을 지정한 뒤 원본 facts에서 새 receipt를 생성한다.
