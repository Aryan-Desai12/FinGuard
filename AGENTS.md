# AGENTS.md — FinGuard

## Mission and first action

FinGuard is a dual-loop AWS cloud cost governance platform: a pre-merge cost/policy gate and a post-deployment cost collection/dashboard loop, with budget enforcement, alerting and audit layered on top. This repository is a learning/portfolio project, but implement reliability and security as real engineering requirements.

Read these files before making changes:

1. [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md) — architecture, contracts, decisions and environment.
2. [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) — phase order, dependencies and exit criteria.
3. [PROGRESS.md](PROGRESS.md) — evidence, exact resume point and known issues.

**Resume from the latest verified checkpoint in PROGRESS.md.** Confirm it against the working tree. Preserve the foundation and deployed resources, and keep collector persistence tests in the verification suite.

### Repository discovery

- Work in the user's existing FinGuard checkout (normally `~/FinGuard` on Ubuntu). Confirm `git rev-parse --show-toplevel`, `git remote -v`, `git branch --show-current`, `git status --short --branch`.
- Expected remote: `https://github.com/Aryan-Desai12/FinGuard`; default branch `main`; expected current feature branch `phase2/cost-persistence`. These are historical expectations, not permission to reset or overwrite the actual checkout.
- Read actual Terraform, Python, tests, ignore rules, README, workflows and any nested AGENTS.md. Existing valid repository code is the implementation source of truth; the handoff states intent and evidence. Report meaningful discrepancies, reconcile them safely and update the handoff.
- Preserve local work, including uncommitted changes. Do not reset hard, clean, stash, force-push, delete branches, re-create infrastructure or import/migrate state without explicit approval. Avoid touching files unrelated to the current task.
- Work on the next small, reviewable substep; explain the plan, implement and run local tests, show results and update PROGRESS.md. Continue through clearly requested local coding tasks independently; ask before cloud mutations, paid integrations, or consequential architectural/security changes.

## Engineering conventions

### Python (collector/reader/notifier)

- Python 3.12, Boto3/Botocore, standard library; use simple modular functions rather than unnecessary frameworks. Collector modules: `cost_explorer.py`, `forecast.py`, `handler.py`, `idempotency.py`, `persistence.py`. Keep these responsibilities separate.
- Use `Decimal` from API string amounts end-to-end. Never use binary float for money, never round each source row before reconciliation. Store Decimal as DynamoDB Number; serialize to decimal strings at JSON boundaries. Use integer counters and epoch seconds for leases, not floats.
- UTC billing dates, ISO YYYY-MM-DD; date ranges use exclusive end for Cost Explorer. Default target is yesterday UTC. Validate supplied dates and bounds; distinguish actuals, estimated data, unavailable forecasts and true zero. A historical collection date does not change the forecast's as-of date (current UTC day).
- Preserve independent SERVICE+team / SERVICE+owner / SERVICE+environment views and check each view against the account total within USD 0.01. Never add these three views together. Missing tags have explicit fallback categories. Cost Explorer uses `us-east-1`, regional infrastructure uses `ap-southeast-2`.
- Reuse clients on warm invocations where practical without changing testability. Use bounded SDK retries, connection/read timeouts, clear exceptions and structured JSON logs. Do not suppress authorization errors, throttling or unexpected failures as successful collections or forecast unavailability.
- Keep lease ownership/fencing and snapshot publication invariant. Acquire lease before incurring CE calls. A duplicate completed run must skip CE and writes; a busy lease must not be treated as a newly committed result. A lost response after final transaction may already have committed; verify strongly consistent metadata before retrying. Never delete the currently committed snapshot. Idempotency is per collection date, not per invocation ID.
- Prefer dependency injection, small pure functions, deterministic record identities, clear error messages and explicit contracts. Tests use `unittest` and mocks/stubs without contacting AWS by default. Live integration tests are deliberate and separate.
- Use repository-local `.venv` (ignored) and pinned/tested local dependencies where appropriate. Runtime Boto3 is currently supplied by Lambda; document that version-alignment tradeoff and pin/package all dependencies together if changing it.

### Terraform / IaC

- Use existing flat root module in `terraform/`, AWS provider ~> 6.0 (last lock 6.75.0), archive provider ~> 2.0. Terraform observed v1.17.3; native S3 locking requires a compatible Terraform version (do not downgrade below the feature's supported version). Preserve lockfile and review upgrades deliberately.
- Keep existing resource addresses, names, default tags and backend. Do not accidentally migrate to a new state key, region or account. Reuse the existing bucket, provider, IAM role, table and log group; no duplicate resources.
- `backend.dev.hcl` is a local ignored config; use the checked-in example. S3 state, versioning, SSE-S3, public access blocked, HTTPS-only and restricted principals; native `use_lockfile = true`, **no DynamoDB lock table**.
- Always use `terraform fmt -recursive`, `terraform validate`, inspect plan and changes to outputs; local plan only after confirming intended account/profile, as it may read remote state and AWS. Do not apply an old plan after switching branches or changing code. On approved apply, regenerate a reviewed saved plan from merged code, keep ZIP alongside the plan, and verify resulting state / drift. `terraform plan -detailed-exitcode`: 0 no changes, 1 error, 2 changes.
- Lambda Archive data source explicitly lists required source files (not tests, venv, credentials); use Base64 SHA-256 of package to detect updates. Extend archive when adding modules. Keep generated artifacts out of Git, commit `.terraform.lock.hcl`.
- No broad IAM policies, no AdministratorAccess in CI/workload roles, no wildcard trust, no unnecessary privilege escalation. Scope resources and condition keys as tightly as services support; CE API statements may need Resource "*". Reuse existing roles/policies and boundaries; transactions use underlying DynamoDB actions.
- All taggable resources should inherit `team=platform`, `service=finguard`, `environment=dev`, `cost-center=platform-engineering`, `owner=Aryan-Desai12`, `managed-by=terraform` unless deliberately configured for another environment. Enforce required tags in CI later.

### Git / CI / public repository

Apply this workflow in every phase.

1. Reuse the existing feature branch for ongoing work. For each new implementation task, create a descriptive feature branch from synchronized `main`. Never push directly to `main`.
2. Run relevant tests and validation before committing. Stage only explicit task-related files. Inspect `git diff --cached` and `git diff --cached --check` for scope, secrets and formatting. Use Conventional Commits such as `feat(collector): persist daily cost snapshots`.
3. Obtain Aryan's explicit approval before each of commit, push and merge. Approval for one action does not authorize another. Push only to the feature branch and open a pull request targeting `main`.
4. Respect branch protection, required reviews and CI/CD checks. Check the current PR revision and required results before merging. Never bypass protections. After an approved merge, fetch origin and synchronize local `main` with `origin/main` using a fast-forward only. Preserve local changes and report divergence.
5. Before deployment, verify the workload account and generate a fresh Terraform plan from the synchronized merged code. Never apply a feature-branch plan. Review the resource and output changes, costs and matching artifacts with Aryan and obtain explicit approval before applying. Replan and renew approval if the reviewed changes differ.
6. Verify deployment and record dated results, outstanding checks and the next step in PROGRESS.md. Follow the same branch and PR process for subsequent documentation commits.

- `main` should require PRs; status checks / reviewer rules must be progressively enabled only once the checks exist. A personal repo with one maintainer cannot truthfully claim independent multi-person approval; document this limitation, do not fake approvals or equate an AWS IAM group with GitHub identities.
- OIDC only for GitHub-to-AWS. Existing two roles have exact repository/environment subject restrictions and permission boundaries. Never change trust to a broad wildcard to make a workflow pass. Check current environment branch protection and effective subject format before new workflows.
- Treat public fork PRs and arbitrary contributed Terraform as untrusted code. Never make an AWS-credentialed plan, sensitive state, write-enabled token or Infracost secret available to untrusted PR code. Do not use `pull_request_target` to check out/run untrusted changes. Run safe offline checks for forks; require a separately approved trusted workflow/ref for privileged planning. Do not publish raw plan/state/output artifacts or detailed billing data to public PRs/logs. Pin/check actions and minimize job permissions.
- Deploy role may need explicitly reviewed, resource-scoped new permissions in later phases. Existing OIDC auth success is not proof of full infrastructure deploy permission. Plan role only reads state plus manages its lockfile, apply role additionally writes state; verify live policies and boundaries before changing.

## Security, cost and execution boundaries

- Never add AWS access keys, secret keys, session/SSO tokens, activation or OAuth authorization codes, sign-in URLs with parameters, passwords, Slack webhooks, Infracost keys, personal email or full credential dumps to source, logs, plans, docs, responses or commits. Do not read `~/.aws/credentials` to debug; inspect only redacted identity/profile status. Use `aws login --profile finops --remote --region ap-southeast-2` if the user's browser session expired, with user completing sign-in.
- Local work uses temporary AWS session credentials for Building Things, not the organization's management/identity delegated accounts. Require expected account comparison from trusted local configuration before applying or invoking; never set expected account blindly to whichever caller happens to be logged in. See PROGRESS.md for account suffixes. Never modify SCPs, root, IAM Identity Center or management account settings to work around denied permission.
- No cloud apply/destroy, IAM policy/role edits, budget actions, live invokes, external notifications or other costly/irreversible operations without user approval. Report the proposed resource delta and cost impact. Cost Explorer queries are billed per page; do not repeatedly invoke merely to test a minor refactor. No expensive test resources deployed just to demonstrate a cost gate. Use plan-only fixtures/synthetic data for expensive or guardrail scenarios.
- State files and saved plans may contain secrets. Keep backend config, tfstate, plans, generated ZIPs, .venv, __pycache__, node_modules, .env, local secret responses and private cost exports out of Git. Store webhook in SSM SecureString (or existing approved secret store) only; never frontend env variables for secrets.
- Real billing dashboard must be authenticated using Cognito + API Gateway authorizer; an API key or CORS is not authentication. Restrict CORS to known frontend origin, require HTTPS, private S3 + CloudFront OAC. Scope reader IAM and validate every request. Synthetic public demo may be explicitly labeled, never expose actual billing data.
- Budget explicit Deny is scoped to a dedicated provisioning role. Break-glass is not a way to bypass an explicit Deny; it is a separate MFA-controlled, region-limited role not targeted by that policy. Do not attach Deny to general admin/collector/CI or remove necessary safety controls.

## Testing and definition of done

From repo root (adjust if a venv already exists):
```bash
source .venv/bin/activate
(cd lambda/collector && python -m py_compile *.py && python -m unittest -v)
(cd terraform && terraform fmt -check -recursive && terraform validate)
git diff --check
```
Initialize Terraform if needed, but do not auto-upgrade dependencies or reconfigure/migrate backend. For offline-only lint, use a suitable isolated configuration without remote access; for real plan, follow AWS safety checks.

- Keep all prior tests green (last directly observed 10; then 16 reported done, 22 expected after persistence). Add tests for new logic, failure, concurrency/state ownership, reconciliation and duplicate scenarios. Mock tests verify requests/logic, not live service semantics. Review changes against acceptance criteria in IMPLEMENTATION_PLAN.md.
- Verify after any approved apply: resources active, one bounded live test, correct result AND no FunctionError, logs, database consistency, repeat idempotency test, drift exit code. Never claim verification without output.
- Record exact date (UTC for billing), test counts and evidence in PROGRESS.md. Record meaningful architecture changes in PROJECT_CONTEXT.md and remaining tasks in IMPLEMENTATION_PLAN.md. Clearly label verified / reported / planned / blocked.
- After each implementation substep, provide a short 4–5 sentence “What, how and why” summary (interview-friendly), concepts used, tests and expected output, changed files and known limitations. Aryan prefers precise steps and working explanations over merely generating code.

## Decision hierarchy

Honor the user's latest explicit requirements, this handoff and nearby repo instructions; preserve architecture established in PROJECT_CONTEXT.md. When evidence conflicts with old design notes, prefer newer verified implementation, explain the discrepancy and adjust the docs. Do not silently replace an intended component with a different stack or invent progress. Use official AWS/HashiCorp/GitHub/Infracost documentation to verify current service/API constraints when needed.
