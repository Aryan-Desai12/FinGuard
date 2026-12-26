# PROGRESS.md — FinGuard handoff

**Prepared:** 2026-12-26 (handoff from ChatGPT to Codex VS Code)

## START HERE — 2026-12-26 UTC

**Next** — Obtain approval to push `phase2/snapshot-refresh` and open a PR targeting `main`. Merge, AWS deployment, live validation and any deletion require separate approval. Deployed revision remains e88547c. Keep EventBridge disabled.

### Local commits — 2026-12-26 UTC

- Approved collector commit `bb51bc9` and maintenance commit `706c559` are local. Pre-commit checks passed all 77 tests, Python compilation, isolated Lambda ZIP import, Terraform formatting and validation, and staged whitespace checks. Documentation includes the earlier uncommitted deployment and live validation notes.

### Step 2.4.4 — 2026-12-26 UTC, locally verified

- Preserved the uncommitted Step 2.4.3 evidence when branching from synchronized main. Initial and refresh acquisitions now atomically register STAGING metadata. Conditional publication archives versions, retains the old snapshot and completes a date-scoped request receipt. Terraform packages refresh.py.
- Python compilation and 48 collector tests passed (all 44 prior scenarios adapted for transactional acquisition, plus four new checks). Ten additional Moto 5.2.7 tests passed, covering legacy versions, duplicate replay, competing requests, expired ownership, partial batches, stale versions and ambiguous responses. Terraform fmt/check, validate and git diff --check passed. No deployment or live refresh.

### Step 2.4.5 — 2026-12-26 UTC, locally verified

- Added the manual CLI, consistent paginated candidate review and operator runbook. Default retention is seven days from registered lease expiry. Execution requires a matching review digest and explicit run scope. Permanent FENCED/CLEANED markers prevent stale writes or publication. The script skips unregistered legacy data and guards every transaction against current and historical publication and lease changes.
- Final verification passed 77 tests (48 collector, 12 version scenarios, 14 cleanup scenarios, 3 CLI safeguards). The emulator recovered after interruption with one of 26 synthetic rows remaining and rejected stale approval. Both delayed writes and delayed commits failed against a permanently fenced execution. Tests used Moto 5.2.7 and Boto3/Botocore 1.45.3 in temporary local directories. See docs/runbook.md for reproduction.
- Python compilation, isolated import of the six-module package, Terraform fmt/check and validate, and tracked and untracked whitespace checks passed. No IAM changes, live AWS tests, deployment, real deletion, scheduling, commits or push in these substeps. The active repository venv needs the operator CRT dependency before browser-login maintenance use.

### Local verification log

- 2026-12-26 UTC · 2.4.1 and 2.4.2 baseline verified. Both modules and their tests were present as untracked files. All 22 original tests passed in the local Python 3.12.3 venv with Boto3 and Botocore 1.45.3.
- 2026-12-26 UTC · 2.4.2 hardened locally. `persistence.py` now rejects unexpected dimensions and stale summary deltas before staging. Seven new tests in `test_persistence.py` cover metadata, dates, currency, duplicate identities, signed tolerance, null forecasts, lease conditions and later failure. A synthetic 51-row run produced batches of 25/25/1 plus a final transaction. Botocore request validation passed. From lambda/collector with the venv active, `python -m py_compile *.py && python -m unittest -v` passed all 29 tests. See subsequent live validation below.

- 2026-12-26 UTC · 2.4.3 local integration passed. `handler.py` now acquires before CE, skips completed dates, raises on busy leases, publishes snapshots and checks both metadata records on ambiguous writes. Conditional release preserves the initial error. `test_handler.py` adds 15 offline tests. The same compile and unittest commands passed all 44 tests. Synthetic success returned COMPLETED with six rows, duplicate returned ALREADY_COMPLETED without CE or snapshot writes, and conflicting metadata propagated the timeout.
- 2026-12-26 UTC · `terraform/collector_lambda.tf` now lists five source files and sets COST_TABLE_NAME from the existing table. Terraform 1.17.3 fmt -recursive, fmt -check -recursive and validate passed with installed providers (validation required running outside the sandbox). A temporary ZIP assembled from those source declarations imported handler.lambda_handler in isolated Python. This checks the source list only. Inspect the real Terraform ZIP and hash during approved planning. Git diff --check passed. No AWS plan, apply, invocation, IAM change, commit or push.

- 2026-12-26 UTC · Added the branch, Conventional Commit, approval, CI and post-merge deployment workflow to AGENTS.md. Reviewed the Terraform diff on phase2/cost-persistence. Local backend settings and initialized backend agree on the allowed workload account, S3 bucket, key, region and native locking. The finops session expired before STS identity verification. No plan generated. Resume by verifying the refreshed session against the independent account configuration. A feature-branch plan is for review only. Regenerate from synchronized main after merge.

- 2026-12-26 UTC · Step 2.4.3 review plan verified. Refreshed finops STS identity matched the independently configured workload account. Two temporary Terraform plans with -detailed-exitcode returned 2 (0 add, 1 change, 0 destroy). Only aws_lambda_function.collector updates in place with source_code_hash, COST_TABLE_NAME and computed last_modified. No output, IAM or table changes. ZIP contained exactly the five expected modules matching local source and the planned Base64 SHA-256. The second inspection confirmed layers and tags drift was null to empty collections with unchanged tags_all. No deployment plans retained, no apply or live invocation.

- 2026-12-26 UTC · Created approved local collector commit `76c3fa6` with seven implementation and test files. Python compilation, 44 tests, Terraform formatting and staged whitespace checks passed. Documentation and workflow rules are tracked separately. No push, merge or deployment.

- 2026-12-26 UTC · Pushed approved commits `76c3fa6` and `f7cf249` to origin/phase2/cost-persistence. Opened PR #6 targeting main. GitHub reported head f7cf249, 11 files, mergeable, no checks reported and zero required approvals under the active PR rule. No merge or deployment.

- 2026-12-26 UTC · GitHub confirmed PR #6 merged at 17:33:48 UTC. Fast-forwarded local main to origin/main at `e88547c`. Python compilation, 44 tests, Terraform formatting, validation and git diff --check passed. The finops STS account matched the trusted workload configuration.
- 2026-12-26 UTC · Fresh merged-main plan returned exit 2. Only aws_lambda_function.collector updates in place (package hash, existing table name in COST_TABLE_NAME and computed last_modified). No additions, deletions, IAM, table or output changes. Empty layers and tags differ only in representation with unchanged effective tags. The ZIP matches the five merged sources and planned hash. Saved collector-e88547c.tfplan and cost-collector.zip privately under terraform/.terraform/. No apply or invocation.

### Deployment verification — 2026-12-26 UTC

- Rechecked the finops STS account against trusted backend settings, main and origin/main at e88547c, and the reviewed plan and ZIP hashes. Applied the approved saved plan successfully, with 0 added, 1 changed and 0 destroyed. The plan is consumed and must never be reused.
- Lambda reported Active and Successful, last modified 17:38:15 UTC. The deployed hash matched the reviewed ZIP. Verified Python 3.12, handler.lambda_handler, 256 MB, 180 seconds, the existing collector role and COST_TABLE_NAME. The cost history table reported ACTIVE.
- Post-apply Terraform plan -detailed-exitcode returned 0 with no changes. No collector invocation or live snapshot validation performed.

### Live persistence validation — 2026-12-26 UTC

- Verified the workload account and deployed ZIP hash. Consistent reads found no existing run or day rows for 2026-12-24. Exactly two synchronous invocations returned HTTP 200 without FunctionError. CloudWatch recorded both statuses against the same run (redacted prefix `0a0a2123`).
- First invocation returned COMPLETED in 4222.71 ms. Consistent reads of RUN, SUMMARY and the committed cost prefix confirmed nine cost rows, three each for team, owner and environment. Each independent USD total reconciled within one cent, with matching stored deltas and deterministic keys. No durable item had TTL and the completed run had no lease. Actuals were estimated. The remaining-month forecast for 2026-12-26 through 2027-01-01 exclusive was UNAVAILABLE with a null amount.
- Repeat returned ALREADY_COMPLETED in 55.16 ms. Run ID, completion marker, summary and all day rows matched exactly. No extra rows appeared. Skipping CE is covered by the handler test and early return path. Individual live CE calls were not independently metered.
- Post-test Terraform plan -detailed-exitcode returned 0. No additional resources, schedule or notifications. Concurrency, stale writers, partial failure and ambiguous responses remain offline test scenarios only.

## Original handoff instructions (historical reference only)

### First commands (local, non-destructive)

From the user's actual checkout (VS Code workspace terminal):
```bash
git rev-parse --show-toplevel
git remote -v
git branch --show-current
git status --short --branch
git log -5 --oneline
ls -la lambda/collector
ls -la terraform
git check-ignore terraform/backend.dev.hcl terraform/collector-lambda.tfplan .venv/
```
If the checkout is still on an earlier branch, or has uncommitted changes, preserve them and determine where 2.4.x files actually reside; don't blindly switch/reset/pull. Inspect `handler.py`, `idempotency.py`, `persistence.py`, tests, `collector_lambda.tf`, `collector_iam.tf`, `dynamodb.tf`. If the user has continued in another chat/editor, re-evaluate this checkpoint rather than reimplementing.

After confirming a venv exists (`python3 -m venv .venv` if not):
```bash
source .venv/bin/activate
python -m pip show boto3       # if absent, install in venv only
(cd lambda/collector && python -m py_compile *.py && python -m unittest -v)
git diff --check
```
If Boto3 is absent, install using existing requirements if present, otherwise `python -m pip install boto3`. Record actual version; no global system install. Confirm 22 expected tests if supplied files unchanged. Existing 10 tests are directly verified; do not silently skip them.

### Original next steps (superseded by local verification log)
Follow IMPLEMENTATION_PLAN.md §2.4.3 and PROJECT_CONTEXT.md snapshot protocol. Integrate read-only handler with lease acquisition, early duplicate skip, retryable BUSY, persistence, conditional error release and ambiguous-commit handling; expose table name via Terraform environment; package new modules; add integration tests; plan/PR/apply only with approval. Validate same-date duplicate, committed run query, failure/recovery and no drift. No scheduler yet.

## Status ledger

| Step | Status | Evidence / boundary |
|---|---|---|
| 1.1 AWS account preparation | Verified principal/billing and group creation; MFA/budget reported | Temporary CLI, CE works, SCP block resolved; exact root MFA and legacy keys not audited |
| 1.2 Tools | Verified historical | AWS CLI, Terraform, Python, Node, jq and Infracost auth output |
| 1.3 S3 remote state | Verified | head-bucket, restrictive policy readback, successful backend/locking, deployed state |
| 1.4 GitHub OIDC | Verified auth | Provider, exact trusts, policies/boundaries, both test runs green |
| 1.5 Repo/protection | Historical user-confirmed | PR #1 merged and main pulled; ruleset configured, later PR workflow pending |
| 1.6 Foundation deployment | Verified | SNS test resource created; no changes on repeat plan |
| 2.1 Cost allocation tags/table | User reported tag activation; table verified | Refresh in Terraform state and plan, DDB name; recheck tag attribution if needed |
| 2.2 Collector IAM/logs | Verified live subset | Role/policy refresh; real CE invocation and logging succeed, baseline DDB write verified |
| 2.3.1 Cost retrieval | Verified | Five unit tests (later 10 combined output) |
| 2.3.2 Forecast/handler | Verified | All 10 unit tests with exact names; read-only live output |
| 2.3.3 Lambda deployment | Verified | 1 resource add, ZIP 3 files, invoke StatusCode 200 no FunctionError, drift 0 |
| 2.4.1 Lease module | Verified locally | Six lease tests passed |
| 2.4.2 Persistence module | Verified locally | 29 combined tests after hardening, live baseline verified |
| 2.4.3 Handler integration | Live first write and duplicate verified | 44 local tests, nine reconciled cost rows, repeat unchanged, drift 0 |
| 2.4.4 Versioned refresh | Verified locally | Live deployment and validation pending |
| 2.4.5 Cleanup | Verified locally | Manual CLI only, no real data deleted |
| 2.5 Scheduling | Planned | EventBridge, SNS production failure path, SQS DLQ not deployed |
| 2.6 Monitoring | Partial foundation only | Logs verified; custom metrics/alarms/Slack planned |
| 2.7 Phase-2 closure | Planned | Live recovery/concurrency/refresh/drift end-to-end |
| 3 Dashboard | Planned | Reader/API/Cognito/frontend/CDN not verified |
| 4 Cost gate/CI deploy | Planned | Infracost CLI and OIDC foundation only |
| 5 Budget guardrails | Planned | Personal safety budget configured; not automated 80/100/120 actions |
| 6 Audit and operability | Planned | Config/CloudTrail/drift/runbook/demo not implemented |

## Environment and identity

- User: Aryan. Repo public `https://github.com/Aryan-Desai12/FinGuard`, main, local `~/FinGuard`; Ubuntu on Lenovo LOQ. Install/deploy in user's actual VS Code workspace; not ChatGPT scratch.
- Workload account selector **Building Things** (AWS account ID ending 6337). Management account ending 0418 for organization-level billing, activation of cost allocation tags/SCP oversight; identity delegated admin ending 8380 for centralized identity administration. These are three distinct accounts, not temporary accounts; temporary credentials are sessions. Do not use either administrative account for deployment. Full AWS account identifiers are deliberately omitted here to make public-repo documentation safer; compare against known trusted local configuration and user confirmation.
- Profile `finops` uses browser-backed temporary assumed-role credentials (AccountFullAccessRole under role/managed). Region `ap-southeast-2` for workload, `us-east-1` for CE. If credentials expired, user completes `aws login --profile finops --remote --region ap-southeast-2`; use `aws sts get-caller-identity --profile finops` to check identity without dumping credentials. Do not use initial IAM user/static keys or log session identifiers.
- Export for authorized infrastructure work:
```bash
export AWS_PROFILE=finops
export AWS_REGION=ap-southeast-2
export AWS_PAGER=""
# EXPECTED_ACCOUNT_ID must come from trusted existing local configuration
# or user confirmation (do NOT blindly accept any caller identity).
test "$(aws sts get-caller-identity --query Account --output text)" = "$EXPECTED_ACCOUNT_ID" || { echo "Wrong account"; exit 1; }
export TF_VAR_aws_account_id="$EXPECTED_ACCOUNT_ID"
```
Use check in a subshell or abort if mismatched; do not proceed if variable unset. Compare account independently; do not print full identifiers into repo docs or public PRs.
- Observed tools: AWS CLI v2.43.2, Terraform v1.17.3, Node v22.17.1, Python 3.12.3, jq 1.7; Infracost CLI initially missing then installed/authenticated and org created. Go v1.27.2 installed but not selected for Lambda. Versions may have changed; check locally rather than reinstalling.

## Foundation evidence and bootstrap map

Manual bootstrap files were created in `~/finguard-bootstrap/iam` (outside repo): terraform-plan-trust.json, terraform-apply-trust.json, terraform-plan-permissions.json, terraform-apply-permissions.json, state-bucket-policy.json; also boundaries created/attached. Do not assume bootstrap scripts are tracked or recreate these resources. Review actual local files only with authorization; never copy credentials.

| Item | Verified configuration/name |
|---|---|
| OIDC provider | token.actions.githubusercontent.com, audience sts.amazonaws.com; provider get succeeded |
| GitHub IDs | repo id 1498326558, owner id 158265772, default main/public; exact environment subject in PROJECT_CONTEXT.md |
| IAM roles | finguard-terraform-plan-role / finguard-terraform-apply-role; session duration 3600s |
| Inline policies | FinGuardTerraformPlanPolicy / FinGuardTerraformApplyPolicy; plan read state + lock, apply additionally put state |
| Boundaries | FinGuardTerraformPlanBoundary / FinGuardTerraformApplyBoundary, attachment readbacks |
| State bucket | finguard-tfstate-<BUILDING_THINGS_ACCOUNT_ID>, ap-southeast-2, dev/terraform.tfstate, .tflock; restricted allowed ARN list; HTTPS only; versioned, encrypted, no public access (user confirmed setup) |
| Bucket policy test | Successful put/get policy, head-bucket returned Sydney region; no unauthorized broad principals allowed |
| GitHub | .github/workflows/oidc-test.yml two manual environment runs green; main protected via ruleset, CODEOWNERS file added |
| Terraform | backend.tf, backend.dev.hcl.example, providers.tf, variables.tf, main.tf, .terraform.lock.hcl, .gitignore tracked; local backend.dev.hcl ignored |
| Initial deploy | SNS topic finguard-dev-foundation-test, state tracked, no drift; not main notification topic |

Actual trust patterns and IAM scoping in PROJECT_CONTEXT.md. AWS account ID and bucket name can be reconstructed locally from known selected account without copying secret credentials.

### Cost allocation tags
User checked Cost Explorer in management and member accounts; member CE list-cost-allocation-tags denied because linked accounts can't manage activation. Tag activation was performed from management console and user reported done. A screenshot specifically showed **account** ManagedBy activated; this alone is not proof of all six lower-case custom resource tags active. Verify exact resource tag keys in the management account only if needed, using user-approved context, and allow billing lag. Do not recreate resources just to force attribution.

## Last real collector deployment and tests

Deployed fields:
```text
function_name = finguard-dev-cost-collector
handler       = handler.lambda_handler
runtime       = python3.12
architectures = [x86_64]
memory_size   = 256 MB
timeout       = 180 s
role          = finguard-dev-collector-role
reserved_concurrent_executions = -1 (unreserved)
publish       = false
log_group     = /aws/lambda/finguard-dev-cost-collector
retention     = 14 days
table         = finguard-dev-cost-history
```
Archive explicitly contained cost_explorer.py (3946 bytes), forecast.py (1075), handler.py (2427), 7448 bytes uncompressed. Plan created only Lambda: 1 add, 0 change, 0 destroy. After PR merge and apply the function was Active and invoked.

Directly observed unit-test output:
```text
test_account_total ... ok
test_estimated_status ... ok
test_pagination ... ok
test_reconciliation ... ok
test_untagged_costs ... ok
test_available_forecast ... ok
test_default_collection_date ... ok
test_month_boundary ... ok
test_preview_serialization ... ok
test_unavailable_forecast ... ok
Ran 10 tests in 0.002s
OK
```
All five Python files compiled, no syntax errors. User reported `wc -l`: 155 cost_explorer.py, 38 forecast.py, 91 handler.py, 102 test_cost_explorer.py, 118 test_forecast.py (actual code may have comments/spacing). Baseline tests should be preserved.

Actual live response (historical Dec 18 UTC invocation; zero-valued billing sample safely reproduced; no credentials):
```json
{
  "status": "PREVIEW_COMPLETED",
  "date": "2026-12-17",
  "currency": "USD",
  "account_total": "0",
  "estimated": true,
  "record_counts": {"team": 5, "owner": 5, "environment": 5},
  "reconciliation": {
    "passed": true,
    "deltas": {"team": "0", "owner": "0", "environment": "0"}
  },
  "forecast": {
    "forecast_start": "2026-12-18",
    "forecast_end_exclusive": "2027-01-01",
    "currency": "USD",
    "remaining_month_cost": null,
    "status": "UNAVAILABLE",
    "reason": "Forecast data unavailable"
  }
}
```
Invocation metadata StatusCode 200, ExecutedVersion $LATEST, no FunctionError. CloudWatch structured event cost_collection_preview emitted. Duration 5513.56 ms, billed duration 5585 ms, max memory 88 of 256 MB (34.4%), init duration 71.39 ms. Not a load benchmark. Keep memory for now until persistence measured. Forecast unavailable handled normally, not proof of missing permissions. Counts represent grouped rows, not unique people/teams/envs. Follow-up CE grouping verified five services (CloudShell, Cost Explorer, Glue, SNS, S3), team$ (no attributed value), cost 0. Do not claim fixed future costs from this sample.

Last verified Terraform state list:
```text
data.archive_file.collector
aws_cloudwatch_log_group.collector
aws_dynamodb_table.cost_history
aws_iam_role.collector
aws_iam_role_policy.collector
aws_lambda_function.collector
aws_sns_topic.foundation_test
```
`terraform plan -detailed-exitcode` → no changes; echo $? → 0. This is evidence at the historical checkpoint, not a current drift guarantee.

## Original code supplied after last live deploy (historical)

### 2.4.1 idempotency.py (reported)
Interface/behavior:
- `LEASE_DURATION_SECONDS=240`.
- `run_key(collection_date)` returns PK RUN#date, SK STATUS.
- `acquire_run(table, collection_date, now=None)` uses time.time integer, uuid4; creates IN_PROGRESS, started_at, lease_until. Conditional put on missing row or expired IN_PROGRESS. On ConditionalCheckFailedException, get consistent status; return ACQUIRED/run_id/lease_until, ALREADY_COMPLETED/run_id or BUSY/run_id.
- `release_failed_run(table, collection_date, run_id)` conditional UpdateItem only if current IN_PROGRESS and run_id matches; lease_until=0; returns bool. No deletion or TTL. Expired lease reclaimed by new UUID.
- Unit tests expected six: first_execution; duplicate_completed_execution; concurrent_execution; expired_lease_condition; release_failed_execution; old_execution_cannot_release_new_lease. Combined total 16 expected, user says done; not observed directly.

### 2.4.2 persistence.py (provided; verify)
Latest specified implementation:
- BATCH_SIZE=25, TOLERANCE Decimal("0.01"), DIMENSIONS {team:TEAM, owner:OWNER, environment:ENV}, boto3.dynamodb.types.TypeSerializer.
- `serialize_item(item)` maps each native value to AttributeValue; Decimal stored as N.
- `build_cost_items(collection_date, run_id, costs)` requires correct date/currency, recomputes each view's total; rejects mismatch > tolerance/duplicate SK; generates `COST#<run_id>#<dimension-prefix>#sha256(canonical identity)`, keeps raw tag/service and amount/metadata.
- `lease_condition(run_id)` checks #status=IN_PROGRESS, run_id match, lease_until > now with serialized values.
- `write_cost_batches(client, table_name, collection_date, run_id, items)` standalone low-level client.transact_write_items per 25 cost rows plus ConditionCheck on run key.
- `commit_snapshot(client, table_name, collection_date, run_id, costs, forecast)` transactional Put DAY SUMMARY (committed_run_id, count, delta, forecast, account amount, estimated, currency, date, committed_at), Update RUN status=COMPLETED and completed_at, REMOVE lease_until conditional on lease owner/active. Both succeed or fail together.
- `persist_snapshot(client, table_name, collection_date, run_id, costs, forecast)` builds, stages, commits, returns {status: COMPLETED, run_id, records_written}. No handler integration yet.
- Six expected tests: decimal_serialization, build_cost_items, reconciliation_failure, successful_persistence, atomic_final_commit, failure_prevents_commit. Total 22 if files present. Add richer multi-batch/fencing tests; these mocks don't prove service concurrency.
- `collector_lambda.tf` currently packages only first 3 modules; update explicit source blocks for idempotency/persistence during next step. Expected only in-place Lambda update to archive and env, not new table/role. Existing IAM actions should cover transaction operations; confirm actual policy.

## Resolved errors and lessons (do not repeat)

| Prior issue | Resolution / lesson |
|---|---|
| aws configure sso asked for session fields, IAM console password unknown | Adopted temporary browser sign-in using aws login --profile finops --remote --region ap-southeast-2. User authorizes browser and terminal; no IAM password/access keys needed. Never copy authorization code/URL into docs. |
| Browser redirected to localhost ERR_CONNECTION_REFUSED; finops profile not found | Remote login avoids local callback dependency; complete flow, set profile region, verify STS identity. If profile really missing inspect aws configure list-profiles first. |
| iam:CreateGroup explicit Deny from organization SCP even with AccountFullAccessRole | User upgraded account, activated advanced features/setup in project; retried successfully creating platform-cost-owners. Do not attempt to bypass SCP via broader role. |
| Cost Explorer tag listing from linked account denied | Management account controls tag activation; normal CE usage in Building Things still works; don't deploy workloads from management. |
| Infracost command not found | Installed then auth login/whoami worked. |
| GitHub API repo lookup 404; OIDC subject lacked IDs | GITHUB_REPO variable missing/incorrect; fixed with direct public repo API and jq verified owner/repo IDs. Trust JSON written in correct directory; both roles verified. |
| aws CLI output stuck at END/pager | Quit with q/interrupt if necessary; set AWS_PAGER="" or --no-cli-pager to disable. |
| Apply policy existed but plan policy list empty | Attached missing FinGuardTerraformPlanPolicy, later expected output confirmed. Both boundaries attached; verify as needed. |
| Missing S3 bucket policy / malformed terminal paste | Correct JSON, jq validate, apply verified owner, get-bucket-policy & head-bucket succeeded. No state migration or recreation. |
| Terraform missing provider; missing backend block and backend configuration changed | Wrong branch created from stale local main; terraform/ untracked, tracked .tf files absent. Fetch/merge correct PR and git pull --ff-only before init, avoid reconfigure/migrate-state until actual config/state confirmed. |
| Plan/apply said 0 resources when expecting SNS | Feature branch not merged; main didn't contain foundation_test.tf. Merge/re-pull, regenerate plan → 1 resource created. Always confirm PR merged before deploy. |
| Bash errors from/import/not found; terminal showed > | Python pasted directly into Bash after touch. Use VS Code file editor or quoted heredoc, Ctrl+C out of incomplete shell, compile and unittest. Don't install irrelevant shell-suggested packages. |
| Equal record_counts=5 or estimated cost=0 | SERVICE+TAG group counts, not unique tags; team$ normalized UNTAGGED; billing lag and credits explain possible zero. No code fix needed. |
| Forecast UNAVAILABLE | Expected supported state; retain null/reason, future streak alarm (>=3 distinct days), don't treat as $0. |

## Known issues / limitations to preserve honestly

- Local inspection supersedes the original handoff. Live first write and duplicate passed. Fault injection remains offline.
- Legacy IAM user Aryan1 used initially, long-lived credentials once configured; unknown if revoked. Review/rotate/revoke safely with user, and never include in Git. Root-specific MFA status not proven.
- Actual OIDC plan/application permissions currently state-only with boundaries; CI deployment and repo approvals not complete. Personal public repo limits independent GitHub approval. Verify default branch rules and workflow environment restrictions; public fork privilege leakage is a key threat.
- Cost data/tag activation is delayed; resource tag activation status of all six keys isn't demonstrated. Reconciliation passing at zero is weak evidence for nonzero spend; use synthetic tests for positive/negative values.
- Local handler requires a past YYYY-MM-DD date when provided. No additional historical lookback limit has been set. Cost data may be provisional and revised; permanent dedup without explicit refresh freezes first snapshot. Explicit refresh is available on the feature branch only.
- Staged partial data from failed runs not deleted; reader must use committed_run_id (GSI eventually consistent). Manual cleanup tested locally; no TTL on financial history/completion markers. DDB PITR deferred.
- Transaction batch count capped but payload size limit/very large workloads need safeguards. Lease duration fixed based on timeout, no renewal; revisit if timeout increases, or if workload beyond Lambda window. Fencing protects concurrent takeover; exact event delivery not guaranteed. Test lost commit acknowledgement.
- Runtime Boto3 not pinned in deployed archive; local dependency versions may diverge. Keep dependency management explicit.
- EventBridge, failure queue, custom metrics/alarms, Slack, dashboard/reader/auth, PR cost policy, budget actions, Config and drift workflow are pending. Do not claim they work in README/resume until validated.
- CE costs per page, ongoing scheduler and other AWS services can incur real costs. Personal safety budget is monitoring, not a hard cap. No tests that provision expensive compute.
- Full-account cost/tag data must not leak to public GitHub, preview artifacts, frontend public hosting, or webhook logs. No secret material in these handoff documents.

## Safe live validation reference (only after approval)

After main contains reviewed code, init the same dev backend, terraform fmt/validate and plan. Verify expected change only and matching generated ZIP; apply a fresh reviewed plan. Use active temporary credentials and approved scope, not automatic apply.

For a persistent collector live test, choose a single explicit eligible past date (not necessarily prior historical sample) and use that same date twice. E.g. set TEST_DATE from validated user choice, not a new dynamic date on each retry:
```bash
response=$(mktemp)
aws lambda invoke --profile finops --region ap-southeast-2 \
  --function-name finguard-dev-cost-collector \
  --invocation-type RequestResponse --cli-binary-format raw-in-base64-out \
  --cli-read-timeout 210 --payload "$(jq -nc --arg date "$TEST_DATE" '{date:$date}')" \
  "$response"
jq . "$response"       # check status and actual FunctionError metadata; don't commit private output
```
Read RUN#date STATUS and DAY#date SUMMARY using consistent DynamoDB get-item; query DAY#date and begins_with SK COST#<committed_run_id># with consistent read, pagination. Compare actual row counts/dim sums, then repeat date and confirm unchanged committed run and skip path (not new CE call). Delete only local temp response when done (not AWS records). Confirm logs `aws logs tail /aws/lambda/finguard-dev-cost-collector --since 15m` and final Terraform detailed-exitcode 0; if changes/error investigate, don't blindly apply.

## Handoff working protocol

- Update this file with date and evidence after each validated substep; explicitly distinguish user report, mock tests, Terraform plan, and live result. Keep legacy evidence as historical.
- For each step, report changed files, exact commands/tests and expected output, unresolved issues/cost impact, then 4–5 short sentences of what/how/why for interview preparation.
- The user now wants Codex to do local implementation rather than manually copy every code block. Follow AGENTS.md review/approval boundaries, proceed with local edits/tests, never silently perform external cloud/financial/security changes.
