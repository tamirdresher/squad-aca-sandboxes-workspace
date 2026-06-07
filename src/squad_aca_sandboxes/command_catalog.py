from __future__ import annotations

from dataclasses import dataclass


WORKSPACE = "/workspace/squad-part3-northwind"
ARTIFACT_PATH = f"{WORKSPACE}/artifacts/review.md"


@dataclass(frozen=True)
class SandboxCommand:
    command_id: str
    description: str
    shell: str


COMMANDS: dict[str, SandboxCommand] = {
    "prepare_workspace": SandboxCommand(
        command_id="prepare_workspace",
        description="Create the deterministic fictional workspace input files.",
        shell=f"""set -eu
mkdir -p {WORKSPACE}/artifacts
cat > {WORKSPACE}/signals.json <<'JSON'
{{
  "caseId": "northwind-demo-042",
  "product": "Northwind Field Copilot",
  "region": "public-demo-region",
  "signals": [
    {{"name": "failedSyncs", "value": 3, "severity": "medium"}},
    {{"name": "staleDeviceCount", "value": 7, "severity": "low"}},
    {{"name": "operatorEscalations", "value": 1, "severity": "medium"}}
  ]
}}
JSON
printf 'prepared %s\\n' {WORKSPACE}
""",
    ),
    "analyze_workspace": SandboxCommand(
        command_id="analyze_workspace",
        description="Run a deterministic analysis script and write the review artifact.",
        shell=f"""set -eu
python3 - <<'PY'
import json
from pathlib import Path
workspace = Path('{WORKSPACE}')
data = json.loads((workspace / 'signals.json').read_text(encoding='utf-8'))
score = sum(item['value'] for item in data['signals'])
medium = [item['name'] for item in data['signals'] if item['severity'] == 'medium']
artifact = workspace / 'artifacts' / 'review.md'
artifact.write_text('\n'.join([
    '# Squad Sandbox Review Artifact',
    '',
    f"Case: {{data['caseId']}}",
    f"Product: {{data['product']}}",
    f"Region: {{data['region']}}",
    f"Deterministic risk score: {{score}}",
    f"Medium signals: {{', '.join(medium)}}",
    '',
    'Recommendation: schedule a controlled sync retry and inspect stale device inventory.',
]) + '\n', encoding='utf-8')
print(f'wrote {{artifact}}')
PY
""",
    ),
    "read_artifact": SandboxCommand(
        command_id="read_artifact",
        description="Read the generated review artifact.",
        shell=f"set -eu\ncat {ARTIFACT_PATH}\n",
    ),
}


def get_command(command_id: str) -> SandboxCommand:
    try:
        return COMMANDS[command_id]
    except KeyError as exc:
        allowed = ", ".join(sorted(COMMANDS))
        raise ValueError(f"Unsupported sandbox command '{command_id}'. Allowed: {allowed}") from exc
