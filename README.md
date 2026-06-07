# Squad + Azure Container Apps Sandboxes workspace sample

Private runnable Part 3 sample for a Squad/LangGraph-ish control plane that uses **Azure Container Apps Sandboxes** as persistent isolated workspaces. This is not an ACA Dynamic Sessions sample.

The scenario is fictional and public-safe: a Squad reviews deterministic signals for "Northwind Field Copilot". The workflow never sends customer data and never lets a model choose shell commands.

## What the demo shows

```text
intake
  -> create/resume sandbox workspace
  -> run allowlisted deterministic workspace commands inside the sandbox
  -> capture review artifact
  -> optionally snapshot or suspend the stateful workspace when supported/configured
  -> Squad review
  -> result
```

Azure mode calls the official Python package `azure-containerapps-sandbox`:

- `SandboxGroupClient(endpoint_for_region(...), DefaultAzureCredential(), ...)`
- `get_sandbox_client(...).resume()` for existing workspaces
- `begin_create_sandbox(...).result()` for new workspaces
- `sandbox.exec(...)` for deterministic commands
- `begin_create_snapshot(...).result()` when `ACA_SANDBOX_CREATE_SNAPSHOT=true`
- `begin_stop().result()` when `ACA_SANDBOX_SUSPEND_AT_END=true`

Local mode simulates the same control-plane flow in-process so the sample is runnable without Azure.

## Repository status

This repository is intended to remain private. Do not make it public and do not commit `.env` files, credentials, customer data, or raw Azure resource IDs in logs.

## Prerequisites

- Python 3.11+
- For Azure mode: `az login` or another `DefaultAzureCredential` source with RBAC for the target ACA Sandbox group.
- An existing ACA Sandbox group. This sample does not provision broad Azure resources.

## Local run

PowerShell:

```powershell
cd C:\temp\squad-aca-sandboxes-workspace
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
cd C:\temp\squad-aca-sandboxes-workspace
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

# Optional state controls.
$env:ACA_SANDBOX_AUTO_SUSPEND_SECONDS = '600'
$env:ACA_SANDBOX_CREATE_IF_MISSING = 'true'
$env:ACA_SANDBOX_CREATE_SNAPSHOT = 'false'
$env:ACA_SANDBOX_SUSPEND_AT_END = 'false'

.\.venv\Scripts\python -m squad_aca_sandboxes.demo
```

If `ACA_SANDBOX_ID` is set, the sample resumes that sandbox and runs commands there. If it is not set and `ACA_SANDBOX_CREATE_IF_MISSING=true`, the sample creates a new sandbox with `disk='ubuntu'`, `cpu='1000m'`, `memory='2048Mi'`, and `auto_suspend_seconds` from the environment. If `ACA_SANDBOX_SNAPSHOT_ID` is set, the new sandbox is restored from that snapshot instead of using the public Ubuntu disk.

## Safety model

- Commands are selected from a fixed allowlist in `src/squad_aca_sandboxes/command_catalog.py`.
- There is no arbitrary model-controlled shell.
- The fictional input payload is embedded in the deterministic command catalog.
- Logs use opaque identifiers and redact Azure subscription/resource IDs from command output.
- Azure authentication uses `DefaultAzureCredential`; no secrets are required in files.
- The sample intentionally avoids provisioning resource groups, sandbox groups, RBAC assignments, or registries.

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

This sample is deliberately separate from the Part 2 Dynamic Sessions sample. Dynamic Sessions use a session pool endpoint and request identifiers. ACA Sandboxes use `azure-containerapps-sandbox`, sandbox groups, sandbox clients, and sandbox `exec` calls.
