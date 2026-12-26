# IMPLEMENTATION_PLAN.md — FinGuard

**Updated for handoff:** 2026-12-26
**Build order:** Phase 1 → Phase 2 → Phase 3 → Phase 4 → Phase 5 → Phase 6. Verify each phase's exit criteria rather than marking tasks complete based on generated code. Phase 4 depends on foundation but should follow Phase 3 in the current implementation sequence unless Aryan explicitly reprioritizes.

**Status legend:** [x] has direct evidence or explicitly stated historical completion (see PROGRESS.md for distinctions); [~] user-reported/supplied, needs local/live verification; [ ] planned. Items marked [~] are not acceptance-test passes.

| Phase | Goal | Dependencies | Current status |
|---|---|---|---|
| 1 | Foundation: AWS setup, repo, hardened S3 state, OIDC, tagging | — | Core verified, CI hardening follow-ups |
| 2 | Daily cost collection, two-state idempotency, reliable storage and operation | 1 | Baseline collector live, refresh and cleanup tested locally |
| 3 | Authenticated API, dashboard, private frontend hosting | 2 | Planned |
| 4 | Pre-merge Infracost/Terraform cost and compliance gate, approved deploy | 1 (and selected 3 / 2 resources) | Planned |
| 5 | Budget notifications, actions, scoped break-glass | 4 | Planned |
| 6 | Audit, drift, operational readiness, demo | 5 (and prior phases) | Planned |

Original estimates ~11.5–15 focused working days for all phases, excluding delays or access limitations, not an updated delivery promise. Ship small testable increments. Do not incur paid cloud spend unnecessarily.

## Phase 1 — Foundation

Goal: Repeatable Terraform and identity-safe AWS access. No long-lived AWS keys for workloads or CI.

- [x] **1.1 Account and security:** Building Things workload account upgraded/advanced features enabled enough to resolve SCP creation block; management account handles org billing. CLI profile finops with temporary browser-backed login; MFA and personal safety budget reported configured; Cost Explorer queried successfully in us-east-1. Group platform-cost-owners created; its purpose is cost review, not blanket IAM permissions. Verify group usage only if needed (AWS group does not authorize GitHub labels). Confirm whether old Aryan1 access keys still exist and whether MFA on root/other relevant identities was configured; do not recreate credentials or edit identities automatically.
- [x] **1.2 Tools:** AWS CLI, Terraform, Node, Python, jq verified; Infracost installed and logged in. Use existing versions and local virtual environment. Do not install Go for this project.
- [x] **1.3 Remote state:** Bootstrap S3 versioning, encryption, block public access, restricted principals and TLS; dev key + native S3 lockfile. Do NOT add DynamoDB lock table from original design. Restrict state access and avoid deleting committed state.
- [x] **1.4 OIDC:** GitHub provider and two exact environment-subject roles, boundaries and state/lock permissions. Both OIDC authentication test workflows passed. Privileged workflow trust and deployment permissions will need controlled expansion in Phase 4.
- [x] **1.5 Repo:** Public GitHub repo FinGuard, .gitignore, Terraform skeleton, default tags, CODEOWNERS, main ruleset and PR practice; lockfile committed. Verify actual branch protections before enabling new checks.
- [x] **1.6 First deploy:** Foundation SNS topic created, state consistent, plan exit 0. Do not recreate or destroy.

### Foundation acceptance
- [x] Terraform S3 backend initialized, lock acquired/released, first resource with six default tags, plan after deploy no changes. Historical S3 encryption/versioning/public block reported done and bucket-policy retrieval/head-bucket shown.
- [x] OIDC test for terraform-plan and terraform-apply succeeds using environment-based GitHub identity without permanent AWS keys.
- [ ] Audit any remaining historical long-lived keys / old profiles safely; verify current root/MFA and budget settings if required. Do not claim "no keys anywhere" until checked.
- [ ] Demonstrate actual governed plan/apply in Phase 4; authenticated OIDC smoke test alone does not prove deploy permissions or public-fork safety.

## Phase 2 — Cost collection (CURRENT)

Goal: Daily AWS actuals/forecast ingestion, coherent historical snapshots, resilience, actionable monitoring.

### 2.1 DynamoDB
- [x] finguard-dev-cost-history deployed via Terraform. PK/SK, GSI by-team/by-owner, PAY_PER_REQUEST, TTL expires_at configured, default encryption, deletion protection. PITR deferred (discuss cost/backup in Phase 6).
- [x] Verify table name/ARN and schema; existing resource appears in remote state. Do not change PK/SK/GSI in place without migration.

### 2.2 Collector IAM and logs
- [x] Lambda role plus inline least-privilege policy (CE, table CRUD/query/ConditionCheck, log streams/events, custom metric namespace), precreated 14-day log group. Verified live Lambda CE/logs. Confirm table permission at integration.

### 2.3 Collector read-only implementation
- [x] **2.3.1** Normalize Cost Explorer account total + three independent SERVICE+TAG views, handle pagination, fallback tag values, Decimal precision and reconciliation. Five tests passed.
- [x] **2.3.2** Forecast remaining month, calendar rollover, explicit UNAVAILABLE, UTC handler/date resolution, JSON strings, timeouts and retry, structured logs. Ten combined unit tests explicitly passed.
- [x] **2.3.3** Archive provider, explicit ZIP source list, SHA-256 hash, Python 3.12 Lambda, local Terraform deploy after PR. Verify real AWS invoke, CloudWatch log/metrics and drift 0. Live PREVIEW_COMPLETED status proved integration; no DynamoDB writes or scheduler yet.

### 2.4 Persistence and idempotency (first write and repeat live verified)

#### 2.4.1 — Execution lease
- [x] Local execution lease and six tests verified 2026-12-26 UTC.
- Required behavior: date-based lock item, unique UUID, conditional lease acquire (including expired leases), consistent read on conditional rejection, ALREADY_COMPLETED/BUSY, conditional release by run_id; 240s lease vs 180s runtime.
- Mock tests cover first acquisition, duplicate, busy, expiry condition, failed release, stale owner. Live concurrency not proved yet.

#### 2.4.2 — Persistent snapshots
- [x] Local persistence verified 2026-12-26 UTC. All 22 original tests plus seven hardening tests passed.
- Required: calculate/verify reconciliation from Decimal source rows; validate date/currency and detect duplicates. Keys use day/run/dimension/hash. TypeSerializer + standalone low-level DynamoDB client; transactional staged chunks (25 puts + ConditionCheck). Final atomic Put summary + conditional state Update; COMMITTED snapshot readable by summary pointer only. No TTL on permanent data/coordination. Do not overwrite/delete an older committed snapshot during staging.
- Six supplied tests: serialization, build cost items, reconciliation failure (no writes), successful persistence, atomic commit request, failure prevents commit; expected 22 total. Added multi-batch, fencing, duplicate-key and later-batch failure tests. Actual transaction semantics require live verification.
- Acceptance: compile and all prior/new unit tests pass; no credentials/live database calls in tests; review DynamoDB request contracts and size limits.

#### 2.4.3 — Wire collector handler, deploy and validate (deployed e88547c)
1. [x] Establish clean understanding of checkout, feature branch `phase2/cost-persistence`, actual tests/contents, Terraform archive packaging. Do not recreate prior steps. Ensure local venv Boto3 and record dependency version.
2. [x] Refactor handler carefully: preserve target date resolution and existing preview tests (pure helper can remain for diagnostics; default production path becomes persistent). Extract an orchestration helper with injected CE client, DynamoDB Table resource for leases, separate low-level client for serialized transactions, today/event/table name. Obtain table name via env `COST_TABLE_NAME` (Terraform `aws_dynamodb_table.cost_history.name`, Lambda environment variable). Don't hardcode AWS account credentials/table in application. Region from Lambda AWS_REGION for DDB; CE us-east-1. Validate canonical ISO date in past and reject malformed event before acquisition.
3. [x] Handle lease result immediately: ALREADY_COMPLETED returns early and does no CE or data writes; BUSY is explicitly retryable for scheduler (avoid successful async acknowledgement that loses the date; map to a controlled retryable exception or other documented mechanism); ACQUIRED collects actuals/forecast, verifies consistency, persists. Use raw Decimals internally, JSON-safe summary response (COMPLETED, date, run_id, records_written, currency/estimated/forecast status and counts as appropriate).
4. [x] Handle failure: conditional release of same lease on failed run; preserve original exception and structured diagnostic; release failure should not mask original error. If commit response is lost, check consistent status/summary (same committed run => success; other completed run => duplicate; unresolved => fail safely). Timeout leaves lease to expire. No cleanup by date. Do not report PREVIEW_COMPLETED for successful persistent run. Never treat forecast UNAVAILABLE as collection failure by itself.
5. [x] Unit tests: handler first run persists and returns JSON-safe response; already completed skips CE/writes; busy retries without CE; reconciliation fail/no commit; CE failure releases; stale owner cannot release/finalize; DB failure before and during later batches cannot publish; ambiguous final commit recovery; date validation; forecast missing is valid. Check SDK serialization with realistic request structure (mock/stub) and all previous tests. Add `idempotency.py`, `persistence.py` to Terraform archive; any imported helper modules too. Keep tests out of package; add table name env to Lambda.
6. [x] Local compile, 44 tests and Terraform fmt/validate passed 2026-12-26 UTC. Inspect a fresh saved plan after authorized AWS access. Expected update-in-place collector ZIP/hash/env, no table/role replacement. Ensure existing IAM policy covers PutItem, GetItem, UpdateItem and ConditionCheckItem; amend least privilege only if verified deficiency. Check .gitignore, commit explicit files and PR (only with user approval).
7. [x] After PR merge and user-approved apply, use one explicit past ISO date for live test so subsequent same-date invocation exercises dedup, not a new day. Check invocation metadata no FunctionError; query RUN#date STATUS, DAY#date SUMMARY, base-table cost prefix matching committed_run_id with ConsistentRead. Confirm summary counts = records and each independent dimension reconciles. Don't assume the Dec 17 sample still has the same values.
8. [x] Repeat exact date returned ALREADY_COMPLETED with unchanged run ID and counts. CE skip verified offline.
   - [ ] Test concurrency and partial failure with mocked/stub fixtures first and a scoped test date / disposable test fixture only with permission; verify stale lease can be reclaimed and old staged records invisible. Never corrupt valid history or deliberately break production IAM. Document actual test evidence and update PROGRESS.md.
#### 2.4.4 — Versioned refresh
- [x] Local explicit refresh, atomic stage registration, expected-version checks, request receipts and immutable versions. See docs/runbook.md and PROGRESS.md.
- [ ] After deployment approval, verify a scoped live refresh and duplicate separately.

#### 2.4.5 — Abandoned staging cleanup
- [x] Local manual dry-run, seven-day configurable retention, permanent fencing and guarded batch deletion. Verified interrupted cleanup, ownership races, active and committed data protection and CLI safeguards offline.
- [ ] Validate the deployed protocol and review a separately authorized dry run before scheduling. Actual record deletion always requires explicit approval.

**2.4 acceptance:** First live invocation commits coherent records; second same date performs no CE/writes; conditional concurrency and partial failure recovery verified; no stale writer publication; unavailable forecast stored as null/status; Decimal in DDB, no premature rounding; reader contract only exposes summary's run.

### 2.5 Scheduling and reliable failure handling
- [ ] EventBridge daily schedule 06:00 UTC (11:30 IST). Decide between EventBridge Scheduler with scoped invocation role vs scheduled rule + Lambda permission; original plan favors scheduler role, preserve one coherent design.
- [ ] Use event's scheduled UTC timestamp to derive collection date (or pass explicit date via trusted event adapter) so retries across midnight process same date, not a new yesterday. Validate invocation shape and bound retry/age appropriately. Prevent double schedule creation.
- [ ] Provision SNS failure topic, SQS DLQ, Lambda async on-failure destination (and scheduler DLQ/target delivery failure handling as applicable; these protect different stages). Scope queue policy/permissions and encryption; specify message retention, replay procedure; avoid unbounded retry or silent loss of BUSY.
- [ ] Add single-purpose scheduler role with lambda:InvokeFunction only on collector if Scheduler used. Lambda failure destination role must be allowed to send to specific SQS queue. Present monthly estimated API cost and obtain approval before enabling daily schedule. Deploy disabled first if desired. Avoid two concurrent schedulers.
- [ ] Acceptance: scheduled event targeting correct Lambda/date, successful run and duplicate handling; test delivery vs execution failure paths using scoped test; DLQ receives failures and can be safely replayed; no recurring charges without approval.

### 2.6 Monitoring and alerts
- [ ] CloudWatch custom namespace `FinGuard/CostCollector`: publish absolute per-view reconciliation delta (or max absolute delta) with clear consistent dimensions; publish completion, availability signal and freshness as appropriate. Do not publish actual dollar spend unnecessarily. Ensure IAM condition matches namespace; decide whether metric failure is non-fatal after commit (log and retry monitoring safely without rewriting data).
- [ ] CloudWatch alarms: Errors >0, duration >80% timeout, DLQ depth >0, absolute reconciliation >0.01 USD, forecast UNAVAILABLE ≥3 consecutive collection days (state/counter based on distinct dates, not duplicate retries). Alarm on missing/stale collection separately; handle missing metric data deliberately.
- [ ] SNS failure notifications, Slack notifier Python Lambda with secure parameter, SNS permissions, DLQ, structured error handling and duplicate-aware notifications. Use test endpoint/sample messages before contacting real Slack. Cost and privacy review custom metrics/alarms/log retention. Existing foundation test SNS is separate; no production Slack confirmed.
- [ ] Acceptance: metrics reconcile within tolerance, failure/lag/forecast streak alarm works without false duplicate streak, SNS/Slack destination verified with safe message. No secrets in messages/logs.

### 2.7 Phase-2 end-to-end validation
- [ ] Manual and scheduled good/duplicate/busy/partial-failure cases with reproducible tests. Verify snapshot visibility through base table, record counts, estimated/forecast states, permissions, bounded retries and drift no changes.
- [ ] Document sample response with synthetic values or redacted real evidence, run ID and UTC date, operational costs, limitations/recovery. Confirm no unexpected infrastructure replacements or unapproved schedule.
- [ ] Exit: reliable collector actually writes and schedules, observable and replayable, no false claims of real-time cost or exactly-once delivery; clear refresh/cleanup policy.

## Phase 3 — Authenticated dashboard

Depends on coherent snapshots from Phase 2. Use actual read-only cost data only with authenticated private access.

- [ ] **3.1 Auth decision:** Real data => Option B (Cognito User Pool + API Gateway REST Cognito authorizer). Define authorized users, avoid unauthenticated self-registration for private billing, no embedded API key or real cost in public demo. Option A synthetic-only public demo can be separately chosen/labeled.
- [ ] **3.2 Reader Lambda:** separate iam reader role (GetItem/Query on table+required GSI ARNs; logs only). Implement /costs, /forecast, /freshness, structured errors, date/dimension validation and pagination. Reuse committed summary pointer, filter GSI rows to committed version, use consistent base queries where necessary; bounded max 90 days, avoid Scan, no double counting. JSON amounts as strings. Tests auth/error/range/empty/zero/missing/tag/forecast/partial-version/freshness. Beware account-level vs service/team forecast and current vs historical period.
- [ ] **3.3 API Gateway REST:** correct routes/proxy integration/authorizer, least-privilege invoke permission, CORS locked to actual CloudFront hostname for production, OPTIONS preflight, gateway error CORS as required, target 10 rps/20 burst throttles; no credentials in logs or frontend. Implement restricted dev origin only for local testing.
- [ ] **3.4 React/Vite/Recharts:** real data integration with auth, loading/error/empty states, freshness banner (as_of, lag_hours, forecast_status, last_run_status), service chart + top movers, team (UNTAGGED distinct), environment, owner table, remaining-month forecast label, tag coverage. Handle unavailable/zero/negative data, estimates and data-as-of time. Don't imply live billing.
- [ ] **3.5 Hosting:** private S3, no public objects, CloudFront OAC, restricted bucket policy to distribution, HTTPS, SPA fallback. Build/deploy frontend via later approved OIDC workflow, avoid caching sensitive authenticated API responses on public CDN.

**Acceptance:** unauthenticated access blocked (401/403 as configured); valid token returns authorized data; unauthorized origin not granted CORS, direct request still requires auth; invalid dimension/date/range >90 days yields 400; dashboard reconciles and distinguishes estimated/unknown; reader avoids partial snapshots; S3 direct public access denied; verified test/build and cloud plan cost reviewed.

## Phase 4 — CI/CD cost gate

Depends on foundation and stable Terraform application code. This is the inner loop's main build, not already implemented.

- [ ] **4.1 PR checks** `.github/workflows/pr-checks.yml`: pull_request to main; separate offline checks for untrusted forks. For trusted, approved plan workflow/ref/environment, minimal contents/read, id-token/write only where necessary, PR-write comment permissions only on trusted comment job. Setup tested Terraform/Infracost versions, assume existing plan role via OIDC; init fmt validate plan -> plan JSON; validate required cost tags on applicable taggable resources and detect cost-critical via plan JSON, not Infracost internals. Infracost estimate baseline/delta, post redacted summary only; use Decimal policy thresholds, test boundaries (<50, =50, =500, >500), negative/unknown estimates, critical tag, missing mandatory tags independent of override. Do not leak plan.json/state/billing or secret via public artifacts/logs. Require approval of exact current commit/plan/cost impact; stale approvals invalidated for new commits.
- [ ] **4.2 Approval gate** `.github/workflows/verify-label.yml`: restricted `cost-approved` label application and verification, reject/remove unauthorized and self-approved label; confirm actor is authorized through GitHub-native repository/team permissions or explicit controlled allowlist (personal repo limitations). AWS IAM group is not a GitHub team. Use trusted metadata/events without executing PR code; verify again in merge gate, avoid race/stale label. If sole maintainer, be honest and use synthetic demonstration / documented limitation rather than claiming independent owner review.
- [ ] **4.3 Deploy** `.github/workflows/deploy.yml`: main merge, environment terraform-apply (or reviewed future environment migration), approval/protection, verify exact OIDC environment/repo claim. Prepare plan and apply roles/boundaries with resource-scoped permissions only after review; maintain backend lock rights. Replan merged trusted config, review exact plan, retain matching ZIP artifact only securely between plan/apply, serialize concurrency. Do not auto-approve unseen changes or allow PR role writes; frontend sync/invalidation scope only needed resources. Need actual proof OIDC deployment, not just STS auth.
- [ ] **4.4 Protection:** configure required status checks once workflows exist; require PR, CODEOWNERS/independent approvals where feasible, block direct pushes/force pushes/deletions, stale approval; don't disable restrictions to bypass check. Report platform/plan limitations.
- [ ] **4.5 Optional** Checkov/tfsec nonblocking initially; investigate real alerts before enforcing.
- [ ] **4.6 Test** synthetic/offline plan fixtures and plan-only PRs: small (~0), warning (~60), high (~700), critical tag, missing tags, unauthorized label, self-approval, new commit, public fork. Never launch expensive EC2/RDS merely to prove gate. Verify safe OIDC operation using harmless reviewed resource changes.

**Acceptance:** gate thresholds/mandatory tags/critical policy deterministic, non-author approvals authorized and scoped to commit, untrusted PRs cannot access credentials/state, branch protections enforced within repo limitations, actual approved deploy via short-lived OIDC without keys, Terraform drift exit 0.

## Phase 5 — Budget guardrails

Separate from self-protection budget already configured. Depends on Phase 4 so developers have preventive checks.

- [ ] **5.1** Terraform monthly AWS Budget scoped to agreed account/tag/amount/currency and notifications (80 and 100, actual and forecast). SNS budget alerts -> secure notifier, review SNS policy principal and subscriptions. User chooses budget amount; don't guess and don't change personal safety budget.
- [ ] **5.2** Separate aws_budgets_budget_action.manual_100 (MANUAL), auto_120 (AUTOMATIC). Confirm provider/API semantics, budget action service role/permissions and account support. Deny target ONLY dev-provisioning; never apply to admin/CI/workload role. Automation disabled until deliberate review.
- [ ] **5.3** Scoped deny-expensive-actions policy: ec2:RunInstances, rds:CreateDBInstance, ec2:CreateNatGateway, elasticache:CreateCacheCluster. Verify exact current APIs. Explicit Deny wins over Allow. No blanket Deny, NotPrincipal or catch-all guardrail targeting unrelated roles. Document rollback/reversal.
- [ ] **5.4** Separate finops-break-glass role, MFA-required trust suitable for actual federated identity (validate MFA context support, do not assume condition works for every federated principal), max session 3600, region restricted, only necessary provisioning, no destructive rights. Avoid PowerUserAccess.
- [ ] **5.5** CloudTrail event + EventBridge on AssumeRole of break-glass -> notifier alert user/role/time (avoid needless personal/IP disclosure in public logs), no polling session tracker.
- [ ] **5.6** Notifier reuses approved Slack module, SSM SecureString read narrowly scoped, retries and failure destination. No webhook in frontend/code.
- [ ] **5.7** Test ladder with synthetic events / explicitly approved low-risk test role/budget; assess charging and impact first. 80 warning, 100 manual pending until authorized console approval, 120 automatic on test scope; verify deny via simulation or safe authorized provisioning test, separately verify break-glass trust/expiry/alert and rollback. Do not force genuine runaway spend or disrupt real roles.

**Acceptance:** thresholds distinct; manual and automatic actions validated in safe scope; budget action not portrayed as hard cap; restricted deny and emergency path proven; MFA/region/session checks; event alert and rollback documented; no production role accidentally denied.

## Phase 6 — Audit, operability and portfolio readiness

- [ ] **6.1** AWS Config required-tags detection only, compliance event handling / digest via SNS+Lambda+Slack. Review AWS Config resource recording charges/scope and user approval.
- [ ] **6.2** Scheduled drift workflow via trusted plan OIDC. Capture terraform plan -detailed-exitcode correctly (0 clean; 1 error -> escalation; 2 change -> drift alert) without accidental exit-code swallowing; avoid always running privileged plan on forks. Daily rate/charges considered.
- [ ] **6.3** CloudWatch operational dashboard: collection errors/duration/invocations, reconciliation, forecast unavailable streak, DLQ, reader 4xx/5xx, freshness. Confirm metrics and alarms on safe test. Define/assess backup strategy (PITR/budget), restore to a separate test table/fixture; do not test deletion on live history. Runbook docs/runbook.md: failing collector/expired lease/partial snapshot/replay, Slack failures, false budget Deny rollback, stale data/last committed run, credential expiry, state locks, Terraform git revert/approved plan/apply rollback. Operational ownership and cleanup.
- [ ] **6.4** Audit no permanent secret in workflows, repo history/artifacts or local project files; legacy keys review/revoke only with user consent; verify OIDC least privilege, no unapproved deployment path. Re-evaluate data protection, thumbnail/cost export privacy, least privilege.
- [ ] **6.5** README purpose, accurate architecture and verified behaviors, known costs/limits, testing/deployment, runbook, future work. Include actual measured evidence only. Update diagrams to match implementation.
- [ ] **6.6** Rehearsed 3-minute demo: pre-merge cost gate (safe fixture) -> approved path -> dashboard freshness/actual attribution -> safe budget threshold demonstration -> scoped break-glass event alert -> drift detection. Use synthetic billing where exposing live account data risks privacy.

**Acceptance:** detection tested, drift error vs drift distinguished, runbook and backup/restore exercise documented, operations dashboard and scoped alarms functional, demo works without overspending, no false claims.

## Scope/time-cut policy (if needed)
Must ship foundation and secure OIDC, robust collector lease + atomic publication + TTL safety, authenticated real-data access (or clearly synthetic demo), safe pre-merge gate with restricted approvals, 80% notification + 100% manual guardrail if safe. Automatic 120% action, Config, Checkov, advanced dashboards and backup refinements may be deferred explicitly. Do not weaken authentication, idempotency, secret handling, branch protection or financial-record integrity to meet a deadline. Document missing acceptance criteria and tradeoffs honestly.
