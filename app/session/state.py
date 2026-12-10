from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.rules.models import CompiledRule


@dataclass(slots=True)
class OpenHold:
    seq: int
    account_id: str
    amount: int
    event_type: str
    rail: str | None = None
    counterparty_account_id: str | None = None


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    seq: int
    event: dict[str, Any]
    ts_epoch: int
    decision: str


@dataclass(slots=True)
class SessionState:
    session_id: str
    accounts: dict[str, int]
    reserved: dict[str, int]
    avg_monthly_out: dict[str, int]
    hold_capacity_per_hour: int
    night_start: int = 22
    night_end: int = 6
    gap_timeout_ms: int = 1500
    default_decision: str = "APPROVE"
    frozen: set[str] = field(default_factory=set)
    open_holds: dict[int, OpenHold] = field(default_factory=dict)
    processed_events: dict[int, HistoryEntry] = field(default_factory=dict)
    history: list[HistoryEntry] = field(default_factory=list)
    confirmed_fraud_payees: set[str] = field(default_factory=set)
    active_rules: list[CompiledRule] = field(default_factory=list)
    hold_counts_by_hour: dict[str, int] = field(default_factory=dict)

    def available_balance(self, account_id: str) -> int:
        return self.accounts[account_id] - self.reserved.get(account_id, 0)

    def has_account(self, account_id: str) -> bool:
        return account_id in self.accounts
