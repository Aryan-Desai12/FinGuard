# PROJECT_CONTEXT.md — FinGuard

**Project:** FinGuard · automated cloud cost governance for AWS
**Repository:** https://github.com/Aryan-Desai12/FinGuard (public; default branch main)
**Purpose of this document:** Durable architecture and implementation contracts for the Codex VS Code handoff, 2026-12-26. The current checkout and approved live observations—not an older design draft—determine what is actually implemented.

## Problem statement and objectives

Cloud spend is often discovered only after provisioning or receiving a bill. Engineers may launch resources without clear cost ownership, review, or visibility; bills are delayed and missing tags make accountability difficult. FinGuard closes the feedback loop: estimate and govern infrastructure costs before changes merge, measure actual and forecasted spend after deployment, and raise proportionate warnings/actions if thresholds are exceeded.

**Design principle:** Do not block every cost increase; block unexplained, unapproved or runaway increases.

Objectives:
- Terraform-managed infrastructure, safe PR workflows and OIDC-only cloud CI credentials.
- Daily cost ingestion by service and cost-attribution tags, reconciliation to account totals, exact money arithmetic, recovery-safe writes and clear billing freshness.
- Authenticated dashboard and REST API for real cost history, forecasts, tag coverage and operational status.
- Pre-deployment Infracost gate, restricted cost approvals and required tagging validated against Terraform plan JSON.
- Actionable budget alerts, narrowly scoped enforcement, MFA-controlled break-glass, audit and drift detection.
- Cost-conscious, modular, testable architecture that can be explained clearly in SDE/backend interviews.

## Architecture and scope

The project is commonly described as **dual-loop cost governance**. The original design also depicts a third feedback path: budget enforcement and audit. These complement, rather than replace, the two core loops.

```mermaid
flowchart TD
    PR[GitHub pull request] --> CI[GitHub Actions: fmt, validate, plan]
    CI --> PLAN[Terraform plan JSON: tags and critical resource policy]
    CI --> IC[Infracost: monthly cost delta]
    PLAN --> GATE[Cost gate and restricted approval]
    IC --> GATE
    GATE -->|Approved merge| APPLY[Terraform apply via separate OIDC role]
    APPLY --> AWS[AWS resources]
    SCHED[EventBridge daily schedule] --> COLL[Python cost collector Lambda]
    CE[AWS Cost Explorer: actuals and forecast] <--> COLL
    COLL --> DDB[(DynamoDB: leases and committed snapshots)]
    DDB --> READ[Reader Lambda]
    READ --> API[REST API Gateway + Cognito]
    API --> UI[React / Vite / Recharts dashboard]
    CDN[CloudFront + private S3 / OAC] --> UI
    COLL --> CW[CloudWatch logs / metrics / alarms]
    BUD[AWS Budgets: notifications and separate actions] --> SNS[SNS]
    CW --> SNS
    SNS --> SLACK[Notifier Lambda -> Slack]
    COLL -. failure .-> DLQ[SQS DLQ]
    AUDIT[CloudTrail / AWS Config / scheduled drift] --> SNS
    BUD --> DENY[Scoped provisioning role Deny policy]
    AWS -. billing .-> CE
```

**Status:** Only Phase 1 foundation and Phase 2 table/role/read-only Lambda have direct live verification; execution lease, snapshot publication and handler integration passed local tests on 2026-12-26, and the scheduler, reader/API/dashboard, actual PR gate, budget actions and audit are planned. A personal safety budget exists separately, and manual OIDC authentication tests passed.

### Inner (pre-deployment) loop — planned

PR -> Terraform fmt/validate/plan -> plan JSON policy checks -> Infracost cost delta -> status/comment -> approved merge -> controlled apply. Monthly proposed infrastructure cost change, not realized spend. Policy:
- Missing required cost tags: fail independently of cost approval.
- Delta < $50 USD/month: comment only, policy checks still required.
- $50 <= delta <= $500: warn, require owner review under intended policy.
- Delta > $500: fail until restricted approval is established.
- Any `cost-critical=true` resource change: mandatory approval regardless of cost.
- GitHub-native approval only (CODEOWNERS/protected environments/restricted `cost-approved` label). Never use AWS Budget actions to approve a PR.
- Use Decimal, not shell comparisons or floats. Plan JSON is the policy source of truth; Infracost is for estimates. Handle unknown/unpriced costs honestly, do not silently coerce to zero.

### Outer (post-deployment) loop — partly implemented

Daily EventBridge trigger at **06:00 UTC** (11:30 IST) -> Python collector Lambda -> Cost Explorer (actuals + forecast) -> DynamoDB -> reader Lambda -> REST API -> authenticated React dashboard -> notifications and monitoring. Billing is delayed/estimated; dashboard is not real-time. Scheduled collection and a historical refresh mechanism cannot guarantee a finalized bill.

### Budget enforcement/audit loop — planned

- AWS Budgets sends notifications at 80% and 100% (actual and forecast as appropriate). SNS -> notifier Lambda -> Slack; secrets in SSM SecureString, failure path to SQS DLQ.
- Separate budget actions: at 100% manual approval in AWS console, at 120% automatic narrowly scoped Deny applied only to a dedicated `dev-provisioning` role. A budget is not a hard spend cap and actions do not necessarily stop existing spend.
- Scoped, region-controlled MFA break-glass role with maximum session 3600 seconds, limited provisioning actions, no broad PowerUserAccess/destructive grants. CloudTrail AssumeRole event -> EventBridge -> alert, not polling/scanning sessions. Explicit Deny cannot be overridden by Allow; break-glass is a separate role outside the Deny target.
- Config required-tags rule detects violations, not prevention. Preventive controls are Terraform default tags + plan policy + optional purpose-specific IAM conditions. Scheduled Terraform plan detects drift; distinguish exit 1 (error) from exit 2 (change).

## Stack and environment (actual choices)

| Layer | Technology / configuration | Status |
|---|---|---|
| Dev | Ubuntu, Git, VS Code/Codex; Python 3.12.3, Node v22.17.1, jq 1.7, AWS CLI v2.43.2 observed | verified historical versions |
| IaC | Terraform v1.17.3; hashicorp/aws 6.75.0 locked (constraint ~>6.0); archive ~>2.0 | verified |
| Accounts | Building Things member/workload account; management account for org billing/tag activation; identity delegated admin for IAM Identity Center | verified historical account structure |
| AWS CLI | profile `finops`, temporary `aws login` credentials, workload region `ap-southeast-2`; CE client explicitly `us-east-1` | verified |
| Terraform state | S3, native S3 .tflock locking, encrypted/versioned/restricted bucket | verified |
| Compute | AWS Lambda Python 3.12, Boto3/Botocore; initial collector x86_64, 256 MB, 180 s | verified live |
| Data | DynamoDB PAY_PER_REQUEST single table, sparse GSIs by-team/by-owner, TTL attribute configured | verified table deployed; data persistence not verified |
| CI | GitHub Actions OIDC issuer; separate plan and apply roles; tested auth workflow | verified auth only |
| Cost estimate | Infracost installed, authenticated org owner | reported/verified login output |
| Dashboard | React + Vite + Recharts, private S3 + CloudFront OAC | planned |
| API | API Gateway REST + Cognito user pool authorizer + Python reader Lambda | planned |
| Messaging / observability | SNS, SQS DLQ, EventBridge, CloudWatch, Slack; CloudTrail/Config audit | log group and foundation SNS verified; automation planned |

Go 1.27.2 was discussed for Lambda, but the user explicitly chose to continue in Python. Do not switch to Go. Default tags: `team=platform`, `service=finguard`, `environment=dev`, `cost-center=platform-engineering`, `owner=Aryan-Desai12`, `managed-by=terraform`.

## Foundation configuration

- Existing S3 state bucket name format `finguard-tfstate-<BUILDING_THINGS_ACCOUNT_ID>`; key `dev/terraform.tfstate`; region `ap-southeast-2`; `use_lockfile=true`. The actual account ID belongs in trusted local configuration, not these portable handoff files. Derive bucket name from confirmed account ID. Backend settings are loaded using `terraform init -backend-config=backend.dev.hcl`. That file is local/ignored; `backend.dev.hcl.example` is tracked. Do not create a new lock table or move state to a different prefix.
- S3 bucket policy explicit denies: `DenyInsecureTransport` (aws:SecureTransport false), `RestrictUnauthorizedPrincipals` (ArnNotEquals aws:PrincipalArn, allowlisted for exemption from deny: IAM role path `role/managed/AccountFullAccessRole`, `role/finguard-terraform-plan-role`, `role/finguard-terraform-apply-role`, account root). The exemption does not independently grant allow. Use IAM role ARN, not an STS assumed-role session ARN.
- GitHub OIDC provider `https://token.actions.githubusercontent.com`; audience `sts.amazonaws.com`. Existing trust uses **ID-bearing immutable repository subject** `repo:Aryan-Desai12@158265772/FinGuard@1498326558:environment:terraform-plan` and corresponding `terraform-apply`. IDs are public repository identifiers, not credentials. Check actual workflow claim and environment rules if behavior changes; do not substitute conventional PR/ref subject or wildcard without a reviewed migration.
- Roles `finguard-terraform-plan-role`, `finguard-terraform-apply-role`, each max session 3600s; managed permissions boundaries `FinGuardTerraformPlanBoundary`, `FinGuardTerraformApplyBoundary`; inline state policies `FinGuardTerraformPlanPolicy`, `FinGuardTerraformApplyPolicy`.
- Both roles can list/get bucket location, get state, and get/put/delete the specific .tflock object. Plan cannot change state; apply can also put state (no broad object delete). State/bootstrap manually administered once; existing roles not Terraform-managed resources in the verified root state. Do not duplicate/import without review.
- `.github/workflows/oidc-test.yml` manually tests environment selection and STS identity using id-token write; both runs green. This was not actual infrastructure CI/CD deployment. Main ruleset/CODEOWNERS set up, independent approvals/required checks to revisit in Phase 4.
- First test resource: `aws_sns_topic.foundation_test`, name `finguard-dev-foundation-test`. Keep until the user explicitly requests cleanup; it is not the production failure/notification topic.

## Collector contracts and workflow

### Current local implementation (2026-12-26 UTC)

The local Lambda entry point validates an object with an optional canonical past date, defaults to yesterday UTC and calls collect_snapshot. It uses cached regional DynamoDB Table and standalone writer clients plus a us-east-1 CE client. Terraform packages five modules and passes COST_TABLE_NAME from the existing table. Lambda still supplies Boto3, which may differ from local Boto3/Botocore 1.45.3.

An acquired lease leads to COMPLETED with date, run ID, row counts, currency, estimated flag and forecast status. ALREADY_COMPLETED skips CE and snapshot writes. BUSY raises CollectionBusy for retry. Ambiguous write recovery requires strongly consistent matching completed run and summary IDs. A different confirmed winner returns ALREADY_COMPLETED. Unresolved failures propagate after conditional release. The preview helper remains available for diagnostics. See PROGRESS.md for evidence and deployment status.

### Last live-verified files and settings (historical)
- `terraform/dynamodb.tf`: `aws_dynamodb_table.cost_history`, `finguard-dev-cost-history`; hash/range keys PK, SK (String). GSIs `by-team` (team, date) and `by-owner` (owner, date), projection ALL; sparse indexes (only items with those keys indexed). TTL `expires_at`, on-demand billing, deletion protection enabled, default AWS-owned encryption, PITR deferred. Outputs `cost_table_name`, `cost_table_arn`.
- `terraform/collector_iam.tf`: local `collector_function_name = "finguard-${var.environment}-cost-collector"`, `collector_metric_namespace = "FinGuard/CostCollector"`. `aws_cloudwatch_log_group.collector` /aws/lambda/finguard-dev-cost-collector, 14-day retention; `aws_iam_role.collector` (finguard-dev-collector-role, Lambda service trust), inline `aws_iam_role_policy.collector` (FinGuardCollectorPolicy), `collector_role_arn` output. Cost Explorer GetCostAndUsage/GetCostForecast, scoped DynamoDB GetItem/PutItem/UpdateItem/DeleteItem/Query/ConditionCheckItem, logs CreateLogStream/PutLogEvents on exact group streams, cloudwatch:PutMetricData constrained to namespace. Review actual policy before assuming permissions, especially GSI ARNs for future reader.
- `terraform/collector_lambda.tf`: `data.archive_file.collector` packages explicitly named files into `.terraform/cost-collector.zip`, `aws_lambda_function.collector` uses `handler.lambda_handler`, `python3.12`, x86_64, 256 MB, timeout 180, existing role, source_code_hash (archive output_base64sha256), depends_on role policy and log group. Outputs collector_lambda_name/arn. Native runtime Boto3; no additional packaged dependencies originally.
- `lambda/collector/cost_explorer.py`:
  - `fetch_pages(client, params)` handles NextPageToken; `extract_amount(metric)` checks USD and returns Decimal.
  - `fetch_daily_costs(client, target_date, dimension=None)` uses one-day exclusive-end range, DAILY, UnblendedCost, account total ungrouped or group SERVICE + TAG dimension. Ensures date present; propagates Estimated. Split raw tag key at first dollar delimiter, retain non-empty tag value. Fallback team=UNTAGGED, owner=UNASSIGNED, environment=UNCLASSIFIED. Aggregate duplicate groups by service/value.
  - `collect_daily_costs(client, target_date: date)` returns `date`, `currency`, `account_total: Decimal`, `estimated: bool`, `views` mapping each dimension to records `{service, <dimension>, amount: Decimal}`, `reconciliation_delta` map (view sum minus total). Separate views describe same dollars; do not sum all three. Keep zero/negative values where valid.
- `lambda/collector/forecast.py`: `collect_forecast(client, today: date)` uses calendar.monthrange + one day to calculate first of next month (works for December/leap year); GetCostForecast Metric=UNBLENDED_COST, MONTHLY, interval level 80, TimePeriod Start=today UTC, End=next-month first day exclusive. Returns forecast_start, forecast_end_exclusive, currency USD, remaining_month_cost Decimal or None, status AVAILABLE/UNAVAILABLE, optional reason. Catch only CE DataUnavailableException. This is **remaining current month**, not full-month total or a group-by forecast. A historical backfill still gets today's forecast; store its as-of metadata. Do not imply account forecast per-team; if later allocating proportionally, label estimates and disclose method.
- `lambda/collector/handler.py`: `resolve_target_date(event,today)` defaults yesterday UTC, accepts past ISO date; `build_preview(client,target_date,today)` retrieves actuals and forecast, returns PREVIEW_COMPLETED with date, currency, account_total string, estimated, record_counts, reconciliation {passed,deltas}, forecast (Decimal strings). CE Boto3 client standard retry total_max_attempts=3/connect 3s/read 10s (not original adaptive/60s suggestion). Prints structured log with counts/status, no detailed cost values. Last deployed version read-only.

### Cost and data semantics
Four actuals queries (account total + team, owner, environment) plus one forecast query per typical invocation, 5 calls before pagination/retries. Historical pricing verified $0.01 per CE API request/page in primary billing view; approximately $0.05/run, $1.50/30 days before extra calls and other services. Validate current AWS pricing/credit behavior before activating ongoing schedules. No secret or actual spend in public logs.
- CE data may lag ~24–48h or longer. Preserve estimated flag. Zero estimated spend is not proof of no spend. Credits can produce negative or zero net unblended results. Forecast unavailable is valid; distinguish it from API failure and from zero.
- Return counts of grouped records, not unique users, teams or environments. On Dec 17 2026, CE returned five SERVICE+team rows with `team$`, all cost 0: CloudShell, Cost Explorer, Glue, SNS, S3. These records lack tag attribution; not evidence all resources untagged. Preserve fallbacks and don't discard rows. Management account controls activation of cost allocation tags; resource tags vs account tags differ, case matters (`managed-by` vs `ManagedBy`).
- Reconcile each dimension independently within Decimal("0.01"), and publish monitoring later using absolute discrepancies to catch both positive and negative drift.

## DynamoDB snapshot protocol (architecture agreed; persistence not yet deployed)

DynamoDB is used as a database **and** an execution coordinator. One physical table, multiple logical item types:

| PK | SK | Essential attributes |
|---|---|---|
| RUN#YYYY-MM-DD | STATUS | collection_date, run_id, status IN_PROGRESS/COMPLETED, started_at, lease_until (IN_PROGRESS), completed_at (COMPLETED) |
| DAY#YYYY-MM-DD | SUMMARY | date, record_type SUMMARY, committed_run_id, account_total Decimal, currency, estimated, record_counts, reconciliation_delta, forecast, committed_at |
| DAY#YYYY-MM-DD | COST#<run_id>#<TEAM/OWNER/ENV>#<sha256> | record_type COST, date, run_id, dimension, one relevant tag attribute, service, amount Decimal, currency, estimated |

Earlier sketches used raw values in sort keys. Latest specified persistence uses SHA-256 of canonical compact JSON `[dimension, value, service]` (ensure_ascii=False, separators comma/colon, UTF-8) to avoid delimiter collisions/bounds. Preserve actual tag/service attributes. Readers query date/committed-run prefix, not raw hash values. GSI reads may include staged/obsolete versions and are eventually consistent; always resolve and validate against the committed summary/run ID. For coherent daily results, strongly consistent base table queries are preferred. Never expose partial/abandoned data.

1. **Acquire** `idempotency.acquire_run(table, collection_date: ISO str, now=None)`: UUID, put item under `run_key(date)`, conditional attribute_not_exists(PK) OR (status=IN_PROGRESS AND lease_until <= now). Lease 240s vs Lambda 180s timeout. On rejected condition do strongly consistent get: ALREADY_COMPLETED or BUSY. Store no TTL on durable status item. Local table resource accepts native values. A duplicate completed run must not call CE.
2. **Collect and validate** actuals/forecast. If a required daily dimension does not reconcile within one cent, fail before writes. Permit unavailable forecast with null value.
3. **Stage** `persistence.build_cost_items` builds deterministic items, rejects date/currency mismatch, duplicate keys and bad reconciliation. TypeSerializer preserves Decimal. `write_cost_batches` uses low-level DynamoDB client, up to 25 cost puts + lease ConditionCheck per transaction. Check status, exact run_id and nonexpired lease for every write. Batches bounded by count; validate actual 4 MB transaction size if records grow. Pass a standalone `boto3.client("dynamodb")` for typed AttributeValue payloads; don't double-serialize with resource client.
4. **Publish** `commit_snapshot` uses one transaction to Put SUMMARY with committed_run_id and conditional Update RUN to COMPLETED, remove lease_until, set completed_at. Both succeed or neither. `persist_snapshot` orchestrates these steps, returns COMPLETED/run_id/records_written.
5. **Recover** `release_failed_run(table,date,run_id)` sets lease_until=0 conditionally on status+owner; stale owner cannot release a new lease. If timed out, lease expires. Next attempt gets new ID. If final transaction response is ambiguous, strongly read status/summary and accept same committed run if confirmed, else conditionally relinquish lease/retry. Never report successful commit without evidence. Do not delete partials by date; abandoned run data is invisible until publication. Design safe cleanup of only uncommitted/obsolete staging rows later.
6. **Refresh / no accidental data loss** historical estimates can be revised. Default completed-date retry skips, so add an explicit safe refresh path later (acquire with expected previous version, retain old committed snapshot until atomic replacement; do not automatically overwrite). TTL is enabled at table level but use only for safe transient markers if needed, never permanent summary/costs or durable completion marker on which dedup depends. No automatic cleanup implemented yet.

The current plan is **idempotent snapshot publication**, not exactly-once event delivery. If an execution times out after collecting CE data, a retry may incur repeated API charges; no duplicate committed totals. Lambda asynchronous delivery can duplicate, be delayed or fail. A stable event collection date and failure retries will be integrated before scheduling.

## Expected API/dashboard contracts (planned)

- Reader `GET /costs?dimension=team|service|environment|owner&from=YYYY-MM-DD&to=YYYY-MM-DD`, `GET /forecast`, `GET /freshness`. Public API range semantics should be documented (propose inclusive from/to, max 90 days inclusive). Validate dimension, canonical ISO dates and range/order; structured 400. Query committed snapshots only; for service derive from one canonical dimension view (team) instead of summing all.
- Freshness fields: as_of, lag_hours, forecast_status, last_run_status; banner distinguishes delay/estimated/unknown. Forecast display explicitly remaining-month with as-of and end; full-month projection requires actual month-to-date addition and aligned periods.
- Auth: real AWS data requires Cognito user pool and API Gateway REST Cognito authorizer; private frontend origin locked CORS. Rate limit target 10 rps / 20 burst. S3 block-public-access+OAC CloudFront, HTTPS and SPA fallback. Public synthetic demo optional only if clearly labeled.
- Dashboard views: service stacked area + top-five week-over-week movers, team bar (UNTAGGED distinct), environment, owner sortable table, forecast, tag coverage (% spend tagged; handle zero/negative totals honestly). JSON Decimal amounts remain strings, use safe numeric conversion for chart display, not authoritative calculations.

## Repository structure (known and intended)

```text
FinGuard/
  AGENTS.md / PROJECT_CONTEXT.md / IMPLEMENTATION_PLAN.md / PROGRESS.md
  README.md, .gitignore
  .github/CODEOWNERS
  .github/workflows/oidc-test.yml        # verified historical
  .github/workflows/{pr-checks,verify-label,deploy,drift}.yml # planned
  terraform/
    backend.tf, backend.dev.hcl.example, providers.tf, variables.tf, main.tf
    .terraform.lock.hcl
    foundation_test.tf, dynamodb.tf, collector_iam.tf, collector_lambda.tf
    backend.dev.hcl                       # local, ignored
    .terraform/ and *.tfplan              # generated, ignored
    eventbridge.tf, reader/API/frontend/budgets/config/monitoring files # planned
    policies/                             # later scoped budget policy documents
  lambda/
    collector/
      cost_explorer.py, forecast.py, handler.py
      test_cost_explorer.py, test_forecast.py, test_handler.py
      idempotency.py, test_idempotency.py   # verified locally
      persistence.py, test_persistence.py   # verified locally
    reader/ and slack_notifier/            # planned
  frontend/                                # planned React app
  docs/runbook.md                          # planned
  infrastructure/, inner-loop/, outer-loop/, dashboard/, policies/, tests/
    # initial scaffold seen in GitHub; inspect actual contents before reuse
```

Avoid unnecessary folder moves; use working Terraform/lambda paths. Bootstrap local notes/policies previously in `~/finguard-bootstrap/iam` are outside repo; never indiscriminately copy them into public Git. See PROGRESS.md for evidence and exact next task.

## Sources and limitations

Reconciled from the project conversation and the original supplied Markdown architecture/implementation plan (2026-12-15). Later concrete results supersede original suggestions (private repo, ap-south-1, static IAM user credentials, DynamoDB lock table, direct raw-tag keys, 60s timeout, adaptive retry, delete partials). Those are not current requirements. Attached original diagram pixels were not available in this handoff environment; the textual architecture is covered. The user's live local checkout and AWS were not directly accessed during this migration. No credentials are included.
