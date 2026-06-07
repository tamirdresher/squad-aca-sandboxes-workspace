from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Intake:
    case_id: str
    product: str
    region: str
    reported_issue: str


@dataclass(frozen=True)
class ExecResult:
    command_id: str
    stdout: str
    stderr: str
    exit_code: int


@dataclass
class WorkflowState:
    intake: Intake
    workspace_id: str
    mode: str
    sandbox_log_id: str | None = None
    command_results: list[ExecResult] = field(default_factory=list)
    artifact: str | None = None
    snapshot_log_id: str | None = None
    squad_review: str | None = None
