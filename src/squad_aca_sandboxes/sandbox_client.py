from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Protocol

from .command_catalog import ARTIFACT_PATH, get_command
from .models import ExecResult
from .redaction import opaque_id, redact_text

CREATED_SANDBOX_ID_UNAVAILABLE = "created-sandbox-id-unavailable-from-sdk"
CREATED_SNAPSHOT_ID_UNAVAILABLE = "created-snapshot-id-unavailable-from-sdk"


class SandboxWorkspace(Protocol):
    log_id: str

    def exec_command(self, command_id: str) -> ExecResult:
        ...

    def capture_snapshot(self) -> str | None:
        ...

    def suspend(self) -> None:
        ...


class LocalSandboxWorkspace:
    """In-process deterministic simulation for local demos and tests."""

    def __init__(self, workspace_id: str) -> None:
        self.workspace_id = workspace_id
        self.log_id = opaque_id(workspace_id, prefix="local-workspace")
        self._files: dict[str, str] = {}
        self._prepared = False

    def exec_command(self, command_id: str) -> ExecResult:
        get_command(command_id)
        if command_id == "prepare_workspace":
            self._prepared = True
            self._files["signals"] = "northwind-demo-042"
            return ExecResult(command_id, "prepared local workspace\n", "", 0)
        if command_id == "analyze_workspace":
            if not self._prepared:
                return ExecResult(command_id, "", "workspace not prepared", 2)
            self._files[ARTIFACT_PATH] = LOCAL_ARTIFACT
            return ExecResult(command_id, f"wrote {ARTIFACT_PATH}\n", "", 0)
        if command_id == "read_artifact":
            artifact = self._files.get(ARTIFACT_PATH)
            if artifact is None:
                return ExecResult(command_id, "", "artifact missing", 3)
            return ExecResult(command_id, artifact, "", 0)
        if command_id == "inspect_toolchain":
            return ExecResult(command_id, "local toolchain inspection simulated\n", "", 0)
        if command_id == "copilot_squad_proof":
            return ExecResult(command_id, "", "copilot_squad_proof requires azure sandbox mode", 9)
        raise AssertionError("get_command should reject unsupported commands")

    def capture_snapshot(self) -> str | None:
        return opaque_id(f"local-snapshot-{self.workspace_id}", prefix="snapshot")

    def suspend(self) -> None:
        return None


LOCAL_ARTIFACT = """# Squad Sandbox Review Artifact

Case: northwind-demo-042
Product: Northwind Field Copilot
Region: public-demo-region
Deterministic risk score: 11
Medium signals: failedSyncs, operatorEscalations

Recommendation: schedule a controlled sync retry and inspect stale device inventory.
"""


@dataclass(frozen=True)
class AzureSandboxConfig:
    subscription_id: str
    resource_group: str
    sandbox_group: str
    region: str
    sandbox_id: str | None = None
    snapshot_id: str | None = None
    create_if_missing: bool = False
    auto_suspend_seconds: int = 600
    create_snapshot: bool = False
    suspend_at_end: bool = True
    egress_preconfigured_ack: bool = False

    @classmethod
    def from_env(cls) -> "AzureSandboxConfig":
        missing = [
            name
            for name in ("AZURE_SUBSCRIPTION_ID", "AZURE_RESOURCE_GROUP", "AZURE_SANDBOX_GROUP", "AZURE_REGION")
            if not os.getenv(name)
        ]
        if missing:
            raise RuntimeError(f"Missing Azure configuration: {', '.join(missing)}")
        return cls(
            subscription_id=os.environ["AZURE_SUBSCRIPTION_ID"],
            resource_group=os.environ["AZURE_RESOURCE_GROUP"],
            sandbox_group=os.environ["AZURE_SANDBOX_GROUP"],
            region=os.environ["AZURE_REGION"],
            sandbox_id=os.getenv("ACA_SANDBOX_ID") or None,
            snapshot_id=os.getenv("ACA_SANDBOX_SNAPSHOT_ID") or None,
            create_if_missing=_env_bool("ACA_SANDBOX_CREATE_IF_MISSING", False),
            auto_suspend_seconds=int(os.getenv("ACA_SANDBOX_AUTO_SUSPEND_SECONDS", "600")),
            create_snapshot=_env_bool("ACA_SANDBOX_CREATE_SNAPSHOT", False),
            suspend_at_end=_env_bool("ACA_SANDBOX_SUSPEND_AT_END", True),
            egress_preconfigured_ack=_env_bool("ACA_SANDBOX_EGRESS_PRECONFIGURED_ACK", False),
        )


@dataclass(frozen=True)
class SandboxGates:
    """Environment-derived safety switches for the sandbox workflow.

    Part 1/2's app/control-plane code decides *which catalog entry* should run.
    These gates decide whether the control plane is allowed to attach extra
    proof commands or reuse/snapshot/suspend Azure sandbox state. Keeping them
    in one value object makes the fail-closed policy visible and testable.
    """

    real_agent_proof: bool = False
    real_agent_proof_required: bool = False
    real_agent_proof_level: str = "versions"
    copilot_egress_ack: bool = False
    copilot_credentials_ack: bool = False
    copilot_github_token_present: bool = False
    legacy_token_names_present: tuple[str, ...] = ()
    sandbox_id_present: bool = False
    snapshot_id_present: bool = False
    create_if_missing: bool = False
    create_snapshot: bool = False
    suspend_at_end: bool = True

    @classmethod
    def from_env(cls) -> "SandboxGates":
        legacy_token_names = tuple(
            name for name in ("GH" + "_TOKEN", "GITHUB" + "_TOKEN") if os.getenv(name)
        )
        return cls(
            real_agent_proof=_env_bool("SQUAD_REAL_AGENT_PROOF", False),
            real_agent_proof_required=_env_bool("SQUAD_REAL_AGENT_PROOF_REQUIRED", False),
            real_agent_proof_level=os.getenv("SQUAD_REAL_AGENT_PROOF_LEVEL", "versions").strip().lower(),
            copilot_egress_ack=_env_bool("SQUAD_COPILOT_EGRESS_ACK", False),
            copilot_credentials_ack=_env_bool("SQUAD_COPILOT_CREDENTIALS_ACK", False),
            copilot_github_token_present=bool(os.getenv("COPILOT_GITHUB_TOKEN")),
            legacy_token_names_present=legacy_token_names,
            sandbox_id_present=bool(os.getenv("ACA_SANDBOX_ID")),
            snapshot_id_present=bool(os.getenv("ACA_SANDBOX_SNAPSHOT_ID")),
            create_if_missing=_env_bool("ACA_SANDBOX_CREATE_IF_MISSING", False),
            create_snapshot=_env_bool("ACA_SANDBOX_CREATE_SNAPSHOT", False),
            suspend_at_end=_env_bool("ACA_SANDBOX_SUSPEND_AT_END", True),
        )

    def command_plan(self) -> list[str]:
        """Return the only sandbox commands the graph is allowed to execute."""

        commands = ["prepare_workspace", "analyze_workspace", "read_artifact"]
        if self.real_agent_proof_required and not self.real_agent_proof:
            raise RuntimeError("SQUAD_REAL_AGENT_PROOF=true is required when SQUAD_REAL_AGENT_PROOF_REQUIRED=true")
        if not self.real_agent_proof:
            return commands

        if self.real_agent_proof_level not in {"versions", "prompt"}:
            raise RuntimeError("SQUAD_REAL_AGENT_PROOF_LEVEL must be 'versions' or 'prompt'")

        commands.append("inspect_toolchain")
        if self.real_agent_proof_level == "prompt":
            self.require_prompt_proof_is_safe()
            commands.append("copilot_squad_proof")
        return commands

    def require_prompt_proof_is_safe(self) -> None:
        """Fail closed until Worf/B'Elanna-approved credential and egress controls exist."""

        if not self.copilot_egress_ack:
            raise RuntimeError("SQUAD_COPILOT_EGRESS_ACK=true is required for prompt-level proof")
        if not self.copilot_credentials_ack:
            raise RuntimeError("SQUAD_COPILOT_CREDENTIALS_ACK=true is required for prompt-level proof")
        if not self.copilot_github_token_present:
            raise RuntimeError("COPILOT_GITHUB_TOKEN is required for prompt-level proof")
        for forbidden in self.legacy_token_names_present:
            raise RuntimeError(f"{forbidden} must not be set for prompt-level proof; use COPILOT_GITHUB_TOKEN only")
        if self.sandbox_id_present:
            raise RuntimeError("Prompt-level proof requires a fresh proof-only sandbox; ACA_SANDBOX_ID is not allowed")
        if self.snapshot_id_present:
            raise RuntimeError("Prompt-level proof cannot restore token-bearing state; ACA_SANDBOX_SNAPSHOT_ID is not allowed")
        if self.create_snapshot:
            raise RuntimeError("Prompt-level proof cannot create snapshots; ACA_SANDBOX_CREATE_SNAPSHOT=true is not allowed")
        if not self.create_if_missing:
            raise RuntimeError("Prompt-level proof requires ACA_SANDBOX_CREATE_IF_MISSING=true for a fresh proof-only sandbox")
        if self.suspend_at_end:
            raise RuntimeError("Prompt-level proof cannot suspend/stop token-bearing state; delete-after-run is required instead")
        raise RuntimeError(
            "Prompt-level proof is not enabled yet: this sample does not guarantee SDK delete-after-run "
            "lifecycle controls or enforce and verify an egress allowlist. Use "
            "SQUAD_REAL_AGENT_PROOF_LEVEL=versions until those controls are implemented."
        )


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _real_agent_proof_level() -> str:
    return os.getenv("SQUAD_REAL_AGENT_PROOF_LEVEL", "versions").strip().lower()


def _require_real_agent_proof_gate() -> None:
    SandboxGates.from_env().require_prompt_proof_is_safe()


class AzureSandboxWorkspace:
    """Thin adapter over the real azure-containerapps-sandbox SDK."""

    def __init__(self, config: AzureSandboxConfig, *, group_client: object | None = None) -> None:
        if _env_bool("SQUAD_REAL_AGENT_PROOF", False) and _real_agent_proof_level() == "prompt":
            _require_real_agent_proof_gate()
        self.config = config
        self._group_client = group_client or self._build_group_client(config)
        self._sandbox = self._resolve_sandbox()
        self.log_id = _sandbox_log_id(self._sandbox, config)

    @staticmethod
    def _build_group_client(config: AzureSandboxConfig) -> object:
        try:
            from azure.containerapps.sandbox import SandboxGroupClient, endpoint_for_region
            from azure.identity import DefaultAzureCredential
        except ImportError as exc:
            raise RuntimeError(
                "Azure mode requires optional dependencies. Run: python -m pip install -e .[azure]"
            ) from exc
        return SandboxGroupClient(
            endpoint_for_region(config.region),
            DefaultAzureCredential(),
            subscription_id=config.subscription_id,
            resource_group=config.resource_group,
            sandbox_group=config.sandbox_group,
        )

    def _resolve_sandbox(self) -> object:
        if self.config.sandbox_id:
            self._require_preconfigured_egress("resuming an existing sandbox")
            sandbox = self._group_client.get_sandbox_client(self.config.sandbox_id)
            _resume_if_supported(sandbox)
            return sandbox
        if not self.config.create_if_missing:
            raise RuntimeError("ACA_SANDBOX_ID is required when ACA_SANDBOX_CREATE_IF_MISSING=false")
        if self.config.snapshot_id:
            self._require_preconfigured_egress("restoring from a snapshot")
            # The ACA Sandboxes SDK restores snapshot state as-is and rejects labels,
            # env, volumes, ports, egress policy, and lifecycle options with snapshot_id.
            return self._group_client.begin_create_sandbox(snapshot_id=self.config.snapshot_id).result()
        return self._group_client.begin_create_sandbox(
            disk="ubuntu",
            cpu="1000m",
            memory="2048Mi",
            auto_suspend_seconds=self.config.auto_suspend_seconds,
            labels={"sample": "squad-part3", "data": "fictional"},
            egress_policy=_default_deny_egress_policy(),
        ).result()

    def _require_preconfigured_egress(self, action: str) -> None:
        if not self.config.egress_preconfigured_ack:
            raise RuntimeError(
                "Default-deny egress must be preconfigured on the ACA sandbox group/sandbox before "
                f"{action}. Set ACA_SANDBOX_EGRESS_PRECONFIGURED_ACK=true only after verifying that posture."
            )

    def exec_command(self, command_id: str) -> ExecResult:
        command = get_command(command_id)
        result = self._sandbox.exec(command.shell, working_directory="/")
        return ExecResult(
            command_id=command_id,
            stdout=redact_text(getattr(result, "stdout", "")),
            stderr=redact_text(getattr(result, "stderr", "")),
            exit_code=int(getattr(result, "exit_code", 0)),
        )

    def capture_snapshot(self) -> str | None:
        if not self.config.create_snapshot:
            return None
        snapshot = self._sandbox.begin_create_snapshot(name="squad-part3-workspace").result()
        return opaque_id(
            getattr(snapshot, "id", None),
            prefix="snapshot",
            unavailable=CREATED_SNAPSHOT_ID_UNAVAILABLE,
        )

    def suspend(self) -> None:
        if self.config.suspend_at_end:
            if hasattr(self._sandbox, "begin_stop"):
                self._sandbox.begin_stop().result()
            elif hasattr(self._sandbox, "stop"):
                self._sandbox.stop()


def _resume_if_supported(sandbox: object) -> None:
    if hasattr(sandbox, "resume"):
        sandbox.resume()


def _sandbox_log_id(sandbox: object, config: AzureSandboxConfig) -> str:
    sdk_id = getattr(sandbox, "id", None)
    if sdk_id:
        return opaque_id(sdk_id, prefix="aca-sandbox")
    if config.sandbox_id:
        return opaque_id(config.sandbox_id, prefix="aca-sandbox")
    return opaque_id(
        None,
        prefix="aca-sandbox",
        unavailable=CREATED_SANDBOX_ID_UNAVAILABLE,
    )


def _default_deny_egress_policy() -> object:
    try:
        from azure.containerapps.sandbox import EgressPolicy
    except ImportError as exc:
        raise RuntimeError(
            "Azure mode requires optional dependencies. Run: python -m pip install -e .[azure]"
        ) from exc
    return EgressPolicy(default_action="Deny")


def build_workspace(mode: str, workspace_id: str) -> SandboxWorkspace:
    if mode == "local":
        return LocalSandboxWorkspace(workspace_id)
    if mode == "azure":
        return AzureSandboxWorkspace(AzureSandboxConfig.from_env())
    raise ValueError("SQUAD_SANDBOX_MODE must be 'local' or 'azure'")


def command_plan(gates: SandboxGates | None = None) -> list[str]:
    return (gates or SandboxGates.from_env()).command_plan()
