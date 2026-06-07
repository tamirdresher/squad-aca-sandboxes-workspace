# Squad + Azure Container Apps Sandboxes workspace sample

Private runnable Part 3 sample for a Squad/LangGraph-ish control plane that uses **Azure Container Apps Sandboxes** as persistent isolated workspaces. This is not an ACA Dynamic Sessions sample.

The scenario is fictional and public-safe: a Squad reviews deterministic signals for "Northwind Field Copilot". The workflow never sends customer data and never lets a model choose shell commands.

## What the demo shows

```text
Part 1/2 app control plane (LangGraph/Squad)
  -> graph state: intake + workspace id
  -> SandboxGates: fail-closed safety switches
  -> ACA Sandbox workspace: create/resume isolated filesystem/process boundary
  -> COMMANDS catalog: fixed command ids, fixed shell, no model-written shell
  -> result artifact: /workspace/squad-part3-northwind/artifacts/review.md
  -> graph state: command_results + artifact + deterministic Squad review
```

The important integration point is that the app remains the control plane. It
does not hand a user prompt or arbitrary shell to the sandbox. It persists a
workspace id in graph state, chooses allowlisted command ids, executes those
commands in an ACA Sandbox workspace, then copies the resulting artifact back
into graph state for review/routing.

Azure mode calls the official Python package `azure-containerapps-sandbox`:

- `SandboxGroupClient(endpoint_for_region(...), DefaultAzureCredential(), ...)`
- `get_sandbox_client(...).resume()` for existing workspaces
- `begin_create_sandbox(...).result()` for new workspaces
- `sandbox.exec(...)` for deterministic commands
- `begin_create_snapshot(...).result()` when `ACA_SANDBOX_CREATE_SNAPSHOT=true` for non-authenticated runs
- `begin_stop().result()` when `ACA_SANDBOX_SUSPEND_AT_END=true` for non-authenticated runs

Local mode simulates the same control-plane flow in-process so the sample is runnable without Azure.

## How this extends the Part 1/2 architecture

Part 1/2 established two roles:

1. **Deterministic app control plane** — LangGraph/Squad owns intake, state,
   routing, review gates, and user-visible decisions.
2. **Dynamic execution sessions** — tools run outside the app process so the
   control plane can observe results without giving the model direct shell
   control.

Part 3 keeps the first role and swaps the execution substrate to **ACA
Sandboxes** when the app needs a persistent workspace filesystem:

| Part 1/2 concept | Part 3 sample location | What changes |
| --- | --- | --- |
| Graph state | `WorkflowState` in `src/squad_aca_sandboxes/models.py` | Adds `workspace_id`, `sandbox_log_id`, `command_results`, `artifact`, and optional `snapshot_log_id`. |
| Tool routing node | `run_workflow()` in `src/squad_aca_sandboxes/workflow.py` | Selects command ids from `command_plan()` before building the sandbox. |
| Tool execution session | `SandboxWorkspace` in `src/squad_aca_sandboxes/sandbox_client.py` | Local simulator or real ACA Sandbox adapter. |
| Tool allowlist | `COMMANDS` in `src/squad_aca_sandboxes/command_catalog.py` | Fixed shell scripts keyed by ids such as `prepare_workspace` and `analyze_workspace`. |
| Safety gates | `SandboxGates` in `src/squad_aca_sandboxes/sandbox_client.py` | Centralizes env-driven fail-closed decisions for proof commands, credentials, snapshots, resume, and suspend. |
| Tool output | `review.md` artifact | Copied into `WorkflowState.artifact`, then reviewed by deterministic app logic. |

The blog should describe ACA Sandboxes as the "workspace behind the tool node":
the graph still decides, records, and reviews; the sandbox only runs fixed
workspace commands and returns stdout/stderr/artifacts.

## Control-plane to sandbox mapping

1. `default_intake()` creates fictional input for the app.
2. `WorkflowState.workspace_id` is the app's durable handle for the workspace.
3. `command_plan()` evaluates `SandboxGates` and returns command ids only.
4. `build_workspace()` maps the mode to either `LocalSandboxWorkspace` or
   `AzureSandboxWorkspace`.
5. `AzureSandboxWorkspace` creates/resumes the ACA Sandbox and calls
   `sandbox.exec(COMMANDS[command_id].shell, working_directory="/")`.
6. `read_artifact` streams the generated Markdown artifact back into
   `WorkflowState.artifact`.
7. `review_artifact()` uses the artifact from graph state; it does not inspect
   the sandbox directly.

That is the code/config story: app state chooses a workspace and command ids;
ACA Sandboxes provide the isolated workspace; artifacts cross back into graph
state as the observable result.

## SandboxGates and command catalog

`SandboxGates` is intentionally small and explicit. It converts environment
variables into a value object before any Azure sandbox is created, so unsafe
settings fail closed before cloud state or token-bearing state can be touched.

| Gate/config | Default | Meaning |
| --- | --- | --- |
| `SQUAD_REAL_AGENT_PROOF` | `false` | Keeps the default run fully deterministic. When `true`, only extra proof commands selected by `SQUAD_REAL_AGENT_PROOF_LEVEL` may run. |
| `SQUAD_REAL_AGENT_PROOF_LEVEL` | `versions` | `versions` adds `inspect_toolchain` only. `prompt` is present for the future but currently fails closed. |
| `SQUAD_REAL_AGENT_PROOF_REQUIRED` | `false` | Makes the run fail if proof was expected but not enabled. Useful for validation pipelines. |
| `SQUAD_COPILOT_EGRESS_ACK` | `false` | Future prompt proof acknowledgement for Copilot/GitHub egress. Not enough by itself; prompt proof still fails closed. |
| `SQUAD_COPILOT_CREDENTIALS_ACK` | `false` | Future prompt proof acknowledgement for disposable credentials. Not enough by itself; prompt proof still fails closed. |
| `COPILOT_GITHUB_TOKEN` | empty | Only future token name accepted for prompt proof. `GH_TOKEN` and `GITHUB_TOKEN` are rejected for that path. |
| `ACA_SANDBOX_ID` | empty | Resume an existing sandbox. Requires `ACA_SANDBOX_EGRESS_PRECONFIGURED_ACK=true` and is rejected for prompt proof. |
| `ACA_SANDBOX_SNAPSHOT_ID` | empty | Restore workspace state from a snapshot. Requires `ACA_SANDBOX_EGRESS_PRECONFIGURED_ACK=true` and is rejected for prompt proof. |
| `ACA_SANDBOX_CREATE_IF_MISSING` | `false` | Allows new sandbox creation when no existing id is supplied. New deterministic sandboxes use default-deny egress. |
| `ACA_SANDBOX_CREATE_SNAPSHOT` | `false` | Captures non-authenticated workspace state after the run. Rejected for prompt proof. |
| `ACA_SANDBOX_SUSPEND_AT_END` | `true` | Stops/suspends non-authenticated workspace state when possible. Rejected for prompt proof because token-bearing proof would require delete-after-run. |

`COMMANDS` contains the only shell snippets the workflow can execute:

| Command id | Purpose | Result in graph state |
| --- | --- | --- |
| `prepare_workspace` | Writes fictional `signals.json` under `/workspace/squad-part3-northwind`. | Adds a successful command result. |
| `analyze_workspace` | Reads `signals.json`, computes a deterministic score, writes `artifacts/review.md`. | Adds a successful command result. |
| `read_artifact` | Prints `artifacts/review.md`. | Populates `WorkflowState.artifact`. |
| `inspect_toolchain` | Optional unauthenticated proof that `copilot`, `gh`, `node`, `npm`, and `squad` are or are not installed. | Adds a command result without needing a token. |
| `copilot_squad_proof` | Future fixed nonce prompt proof. | Currently unreachable because `SandboxGates` fail closed. |

Do not add commands that interpolate user text, model output, token values, or
raw Azure identifiers into shell. Add a new catalog entry, a gate if needed, and
tests showing how the result maps back to `WorkflowState`.

## Repository status

This repository is intended to remain private. Do not make it public and do not commit `.env` files, credentials, customer data, or raw Azure resource IDs in logs.

## Prerequisites

- Python 3.11+
- For Azure mode: `az login` or another `DefaultAzureCredential` source with RBAC for the target ACA Sandbox group.
- An existing ACA Sandbox group. This sample does not provision broad Azure resources.

## Local run

PowerShell:

```powershell
cd squad-aca-sandboxes-workspace
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -e .
.\.venv\Scripts\python -m unittest discover -s tests
.\.venv\Scripts\python -m compileall src tests
$env:SQUAD_SANDBOX_MODE = 'local'
.\.venv\Scripts\python -m squad_aca_sandboxes.demo
```

Expected local result includes:

- commands: `prepare_workspace`, `analyze_workspace`, `read_artifact`
- artifact title: `# Squad Sandbox Review Artifact`
- review: `REVIEW: approved for demo...`

## Azure run against ACA Sandboxes

Install Azure dependencies:

```powershell
cd squad-aca-sandboxes-workspace
.\.venv\Scripts\python -m pip install --pre -e .[azure]
```

Set environment variables. Use values from a scoped sandbox group you are allowed to use. Do not commit these values.

```powershell
$env:SQUAD_SANDBOX_MODE = 'azure'
$env:AZURE_SUBSCRIPTION_ID = '<subscription-guid>'
$env:AZURE_RESOURCE_GROUP = '<resource-group-with-sandbox-group>'
$env:AZURE_SANDBOX_GROUP = '<sandbox-group-name>'
$env:AZURE_REGION = '<azure-region>'

# Optional: resume an existing sandbox workspace.
$env:ACA_SANDBOX_ID = '<existing-sandbox-id>'

# Optional: restore a new workspace from an existing snapshot.
# Leave ACA_SANDBOX_ID empty when using this.
$env:ACA_SANDBOX_SNAPSHOT_ID = '<snapshot-id>'

# Optional state controls. Defaults are deliberately conservative.
$env:ACA_SANDBOX_AUTO_SUSPEND_SECONDS = '600'
$env:ACA_SANDBOX_CREATE_IF_MISSING = 'false'
$env:ACA_SANDBOX_CREATE_SNAPSHOT = 'false'
$env:ACA_SANDBOX_SUSPEND_AT_END = 'true'

# Required only when resuming an existing sandbox or restoring from a snapshot.
# Set this only after verifying default-deny egress was preconfigured outside this sample.
$env:ACA_SANDBOX_EGRESS_PRECONFIGURED_ACK = 'false'

# Optional gated real Copilot/Squad proof. Defaults are safe/off.
$env:SQUAD_REAL_AGENT_PROOF = 'false'
$env:SQUAD_REAL_AGENT_PROOF_LEVEL = 'versions'
$env:SQUAD_COPILOT_EGRESS_ACK = 'false'
$env:SQUAD_COPILOT_CREDENTIALS_ACK = 'false'
$env:SQUAD_REAL_AGENT_PROOF_REQUIRED = 'false'

.\.venv\Scripts\python -m squad_aca_sandboxes.demo
```

If `ACA_SANDBOX_ID` is set, the sample resumes that sandbox and runs commands there. If it is not set and `ACA_SANDBOX_CREATE_IF_MISSING=true`, the sample creates a new sandbox with `disk='ubuntu'`, `cpu='1000m'`, `memory='2048Mi'`, `auto_suspend_seconds` from the environment, and an SDK `EgressPolicy(default_action='Deny')`. If `ACA_SANDBOX_SNAPSHOT_ID` is set, the new sandbox is restored from that snapshot instead of using the public Ubuntu disk.

### Egress policy gate

The sample enforces default-deny egress for newly created Azure sandboxes by passing `egress_policy=EgressPolicy(default_action='Deny')` to `begin_create_sandbox(...)`.

ACA Sandbox snapshot restore replays captured state and the current SDK rejects `egress_policy` with `snapshot_id`. Existing sandboxes also cannot be retroactively proven default-deny from this sample. For those flows, preconfigure and verify default-deny egress on the sandbox group, sandbox, or source snapshot before running the demo, then set:

```powershell
$env:ACA_SANDBOX_EGRESS_PRECONFIGURED_ACK = 'true'
```

Do not set the acknowledgement for public-egress sandboxes. The sample fails closed when resuming or restoring without it.

### Gated real Copilot/Squad proof

The default workflow remains deterministic and does not invoke Copilot. The command catalog also contains two fixed proof commands:

- `inspect_toolchain` — checks `copilot`, `gh`, `node`, `npm`, and `squad` versions/help without authentication.
- `copilot_squad_proof` — builds a fixed nonce prompt through `squad status` plus `copilot -p`, but is currently fail-closed.

Authenticated prompt proof is disabled in this sample until both lifecycle controls and an egress allowlist are enforced and verified. Specifically, prompt proof must not be enabled until the run can create a fresh proof-only sandbox, reject resume/restore/snapshot/suspend paths, delete the sandbox in `finally` after success or failure, and prove default-deny plus the required Copilot/GitHub egress allowlist rather than accepting a manual acknowledgement. Until then, leave `SQUAD_REAL_AGENT_PROOF_LEVEL=versions`.

Proof levels:

```powershell
# Adds inspect_toolchain only. No token is needed.
$env:SQUAD_REAL_AGENT_PROOF = 'true'
$env:SQUAD_REAL_AGENT_PROOF_LEVEL = 'versions'

# Prompt-level proof is intentionally blocked until lifecycle deletion and
# egress allowlist enforcement/verification are implemented.
$env:SQUAD_REAL_AGENT_PROOF = 'true'
$env:SQUAD_REAL_AGENT_PROOF_LEVEL = 'prompt'
$env:SQUAD_COPILOT_EGRESS_ACK = 'true'
$env:SQUAD_COPILOT_CREDENTIALS_ACK = 'true'
$env:COPILOT_GITHUB_TOKEN = '<disposable-fine-grained-token>'
```

`COPILOT_GITHUB_TOKEN` is the only token name permitted for future authenticated prompt proof runs. Do not use `GH_TOKEN` or `GITHUB_TOKEN`. Do not commit real values. Do not capture this value in logs, screenshots, run summaries, or snapshots. The proof shell uses disposable `HOME`/`XDG_*` paths, disables shell history with `HISTFILE=/dev/null`, removes legacy GitHub token variables from child process environments, and cleans up the disposable directory before exit.

Sandbox proof artifacts must not include token-bearing command lines, auth headers, JWTs, cookies, or environment snapshots. All such values must be redacted before sharing or committing.

Custom ACA Sandbox image guidance for the live proof is in `docs/custom-sandbox-image.md`.

### Cleanup posture

Azure mode defaults to:

- `ACA_SANDBOX_CREATE_IF_MISSING=false` — avoids accidentally creating cloud state.
- `ACA_SANDBOX_SUSPEND_AT_END=true` — suspends the sandbox at the end when the SDK supports `begin_stop()` or `stop()`.
- `ACA_SANDBOX_AUTO_SUSPEND_SECONDS=600` — service-side auto-suspend remains enabled for newly created sandboxes.

For a create flow, explicitly set `ACA_SANDBOX_CREATE_IF_MISSING=true`, keep `ACA_SANDBOX_SUSPEND_AT_END=true`, and confirm the run ended with the sandbox suspended or manually stop/delete the sandbox after validation.

Do not run authenticated prompt proof with suspend/stop-at-end. Token-bearing proof runs must delete the fresh proof-only sandbox in a `finally` path after completion or failure. Because this sample does not yet guarantee SDK delete-after-run or egress allowlist verification, prompt-level proof fails closed and only the unauthenticated `versions`/toolchain proof is enabled.

## Safety model

- Commands are selected from a fixed allowlist in `src/squad_aca_sandboxes/command_catalog.py`.
- There is no arbitrary model-controlled shell.
- `copilot_squad_proof` uses a fixed prompt with a fresh nonce. The nonce is generated inside the sandbox command; the prompt is not user-controlled.
- The fictional input payload is embedded in the deterministic command catalog.
- Logs use opaque identifiers and redact Azure subscription/resource IDs, GitHub token formats, auth headers, token env assignments, and JWT-looking strings from command output, published demo JSON, artifact text, screenshots captions, and validation summaries before publication.
- Azure authentication uses `DefaultAzureCredential`; no secrets are required in files.
- The sample intentionally avoids provisioning resource groups, sandbox groups, RBAC assignments, or registries.

## Publishing and validation artifact rules

Do not publish local validation artifacts as-is. Before copying demo output into a blog post, README snippet, screenshot, issue, PR, or validation JSON:

1. Redact subscription IDs, resource IDs, GUIDs, sandbox IDs, endpoint hostnames, token-bearing command lines, auth headers, JWTs, cookies, environment snapshots, and any tenant-specific names.
2. Prefer the demo's redacted JSON output over raw SDK logs.
3. Re-check screenshots manually; screenshots can bypass stdout/stderr redaction.
4. Do not include raw `.env` values, Azure resource IDs, or unredacted validation JSON in commits.

## Project layout

```text
src/squad_aca_sandboxes/
  command_catalog.py   # fixed sandbox command allowlist
  sandbox_client.py    # local simulator and real ACA Sandboxes adapter
  workflow.py          # intake -> workspace -> commands -> artifact -> review
tests/
  test_workflow.py     # local flow and mocked Azure SDK behavior
```

## Notes for Part 3

This sample is deliberately separate from the Part 2 Dynamic Sessions sample. Dynamic Sessions use a session pool endpoint and request identifiers. ACA Sandboxes use `azure-containerapps-sandbox`, sandbox groups, sandbox clients, and sandbox `exec` calls. The architectural through-line is the same: the app owns orchestration and state; the external execution substrate returns bounded results.
