from __future__ import annotations

from enum import Enum
from typing import Dict, Set


class AgentExecutionState(str, Enum):
    CREATED = "CREATED"
    PLANNING = "PLANNING"
    READY = "READY"
    RUNNING = "RUNNING"
    WAITING_FOR_APPROVAL = "WAITING_FOR_APPROVAL"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    TIMED_OUT = "TIMED_OUT"
    PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED"


class StepExecutionStatus(str, Enum):
    PENDING = "PENDING"
    READY = "READY"
    RUNNING = "RUNNING"
    WAITING_FOR_APPROVAL = "WAITING_FOR_APPROVAL"
    BLOCKED = "BLOCKED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    TIMED_OUT = "TIMED_OUT"
    SKIPPED = "SKIPPED"


TERMINAL_AGENT_STATES: Set[AgentExecutionState] = {
    AgentExecutionState.COMPLETED,
    AgentExecutionState.FAILED,
    AgentExecutionState.CANCELLED,
    AgentExecutionState.TIMED_OUT,
    AgentExecutionState.PARTIALLY_COMPLETED,
}


ALLOWED_STATE_TRANSITIONS: Dict[AgentExecutionState, Set[AgentExecutionState]] = {
    AgentExecutionState.CREATED: {
        AgentExecutionState.PLANNING,
        AgentExecutionState.CANCELLED,
        AgentExecutionState.FAILED,
    },
    AgentExecutionState.PLANNING: {
        AgentExecutionState.READY,
        AgentExecutionState.FAILED,
        AgentExecutionState.CANCELLED,
        AgentExecutionState.TIMED_OUT,
    },
    AgentExecutionState.READY: {
        AgentExecutionState.RUNNING,
        AgentExecutionState.WAITING_FOR_APPROVAL,
        AgentExecutionState.CANCELLED,
        AgentExecutionState.FAILED,
    },
    AgentExecutionState.RUNNING: {
        AgentExecutionState.RUNNING,
        AgentExecutionState.WAITING_FOR_APPROVAL,
        AgentExecutionState.COMPLETED,
        AgentExecutionState.PARTIALLY_COMPLETED,
        AgentExecutionState.FAILED,
        AgentExecutionState.CANCELLED,
        AgentExecutionState.TIMED_OUT,
    },
    AgentExecutionState.WAITING_FOR_APPROVAL: {
        AgentExecutionState.RUNNING,
        AgentExecutionState.COMPLETED,
        AgentExecutionState.CANCELLED,
        AgentExecutionState.FAILED,
    },
    AgentExecutionState.COMPLETED: set(),
    AgentExecutionState.FAILED: set(),
    AgentExecutionState.CANCELLED: set(),
    AgentExecutionState.TIMED_OUT: set(),
    AgentExecutionState.PARTIALLY_COMPLETED: set(),
}


class InvalidStateTransitionError(ValueError):
    def __init__(self, current_state: AgentExecutionState, next_state: AgentExecutionState) -> None:
        self.current_state = current_state
        self.next_state = next_state
        super().__init__(
            f"Invalid agent state transition: {current_state.value} -> {next_state.value}"
        )


def can_transition(
    current_state: AgentExecutionState | str,
    next_state: AgentExecutionState | str,
) -> bool:
    curr = AgentExecutionState(current_state)
    nxt = AgentExecutionState(next_state)
    return nxt in ALLOWED_STATE_TRANSITIONS.get(curr, set())


def validate_state_transition(
    current_state: AgentExecutionState | str,
    next_state: AgentExecutionState | str,
) -> AgentExecutionState:
    curr = AgentExecutionState(current_state)
    nxt = AgentExecutionState(next_state)
    if not can_transition(curr, nxt):
        raise InvalidStateTransitionError(curr, nxt)
    return nxt