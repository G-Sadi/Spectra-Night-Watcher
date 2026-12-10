from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from app.api.errors import (
    CompilationFailedError,
    NightWatchError,
    PayloadMismatchError,
    StaleSeqError,
    UnknownSessionError,
)
from app.config import settings
from app.domain.pipeline import process_event
from app.rules.compiler import compile_ruleset
from app.rules.models import CompiledRule
from app.session.registry import session_registry


def compute_payload_digest(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(slots=True)
class PendingEntry:
    seq: int
    digest: str
    payload: dict[str, Any]
    ts_epoch: int
    future: asyncio.Future[dict[str, Any]]
    compile_task: asyncio.Task[list[CompiledRule]] | None = None


@dataclass(slots=True)
class DoneEntry:
    digest: str
    status_code: int
    body: dict[str, Any] | None = None


@dataclass(slots=True)
class SessionSequencer:
    session_id: str
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    next_seq: int | None = None
    session_started: bool = False
    pending: dict[int, PendingEntry] = field(default_factory=dict)
    done: dict[int, DoneEntry] = field(default_factory=dict)
    gap_timer: asyncio.TimerHandle | None = None
    gap_timer_seq: int | None = None
    draining: bool = False

    def cancel_gap_timer(self) -> None:
        if self.gap_timer is not None:
            self.gap_timer.cancel()
            self.gap_timer = None
            self.gap_timer_seq = None


class SequencerManager:
    def __init__(self, gap_timeout_ms: int | None = None) -> None:
        self._sequencers: dict[str, SessionSequencer] = {}
        self._gap_timeout_ms = gap_timeout_ms

    @property
    def gap_timeout_s(self) -> float:
        ms = self._gap_timeout_ms if self._gap_timeout_ms is not None else settings.gap_timeout_ms
        return ms / 1000.0

    def _get_or_create(self, session_id: str) -> SessionSequencer:
        seq = self._sequencers.get(session_id)
        if seq is None:
            seq = SessionSequencer(session_id=session_id)
            self._sequencers[session_id] = seq
        return seq

    async def submit(self, payload: dict[str, Any], ts_epoch: int) -> dict[str, Any]:
        session_id: str = payload["session_id"]
        seq: int = payload["seq"]
        event_type: str = payload["type"]
        digest = compute_payload_digest(payload)

        if session_id not in self._sequencers and event_type != "SESSION_START":
            raise UnknownSessionError(session_id)

        state = self._get_or_create(session_id)
        fut_to_await: asyncio.Future[dict[str, Any]]

        async with state.lock:
            if not state.session_started and event_type != "SESSION_START":
                raise UnknownSessionError(session_id)

            if seq in state.done:
                done_entry = state.done[seq]
                if done_entry.digest != digest:
                    raise PayloadMismatchError(seq)
                if done_entry.status_code == 422:
                    raise CompilationFailedError()
                assert done_entry.body is not None
                return done_entry.body

            if state.next_seq is not None and seq < state.next_seq:
                raise StaleSeqError(seq, state.next_seq)

            if seq in state.pending:
                pending_entry = state.pending[seq]
                if pending_entry.digest != digest:
                    raise PayloadMismatchError(seq)
                fut_to_await = pending_entry.future
            else:
                if state.next_seq is None:
                    state.next_seq = seq
                if event_type == "SESSION_START":
                    state.session_started = True

                loop = asyncio.get_running_loop()
                fut = loop.create_future()
                fut.add_done_callback(_consume_unretrieved_exception)

                compile_task: asyncio.Task[list[CompiledRule]] | None = None
                if "rules" in payload:
                    compile_task = asyncio.create_task(compile_ruleset(payload["rules"]))

                state.pending[seq] = PendingEntry(
                    seq=seq,
                    digest=digest,
                    payload=payload,
                    ts_epoch=ts_epoch,
                    future=fut,
                    compile_task=compile_task,
                )
                fut_to_await = fut

                if seq == state.next_seq:
                    state.cancel_gap_timer()
                    if not state.draining:
                        asyncio.create_task(self._drain(state))
                else:
                    self._arm_gap_timer(state)

        return await asyncio.shield(fut_to_await)

    def _arm_gap_timer(self, state: SessionSequencer) -> None:
        if state.next_seq is None or not state.pending or state.next_seq in state.pending:
            return
        if state.gap_timer is not None and state.gap_timer_seq == state.next_seq:
            return
        state.cancel_gap_timer()
        target_seq = state.next_seq
        loop = asyncio.get_running_loop()
        state.gap_timer_seq = target_seq
        state.gap_timer = loop.call_later(
            self.gap_timeout_s,
            lambda: asyncio.create_task(self._on_gap_timeout(state, target_seq)),
        )

    async def _on_gap_timeout(self, state: SessionSequencer, target_seq: int) -> None:
        async with state.lock:
            if (
                state.gap_timer_seq != target_seq
                or state.next_seq != target_seq
                or not state.pending
                or state.next_seq in state.pending
            ):
                return
            state.gap_timer = None
            state.gap_timer_seq = None
            state.next_seq = min(state.pending)
            if not state.draining:
                asyncio.create_task(self._drain(state))

    async def _drain(self, state: SessionSequencer) -> None:
        async with state.lock:
            if state.draining:
                return
            state.draining = True

        try:
            while True:
                async with state.lock:
                    if state.next_seq is None or state.next_seq not in state.pending:
                        state.draining = False
                        self._arm_gap_timer(state)
                        return
                    entry = state.pending[state.next_seq]
                    compile_task = entry.compile_task

                compiled_rules: list[CompiledRule] | None = None
                compile_exc: Exception | None = None
                if compile_task is not None:
                    try:
                        compiled_rules = await compile_task
                    except Exception as exc:
                        compile_exc = exc

                async with state.lock:
                    if state.next_seq != entry.seq or entry.seq not in state.pending:
                        continue

                    if compile_exc is not None:
                        err = (
                            compile_exc
                            if isinstance(compile_exc, CompilationFailedError)
                            else CompilationFailedError(str(compile_exc))
                        )
                        state.done[entry.seq] = DoneEntry(digest=entry.digest, status_code=422)
                        state.pending.pop(entry.seq, None)
                        state.next_seq += 1
                        if not entry.future.done():
                            entry.future.set_exception(err)
                        continue

                    try:
                        reply = process_event(
                            entry.payload,
                            entry.ts_epoch,
                            compiled_rules=compiled_rules,
                        )
                    except NightWatchError as exc:
                        if exc.status_code == 400:
                            state.pending.pop(entry.seq, None)
                        else:
                            state.done[entry.seq] = DoneEntry(
                                digest=entry.digest, status_code=exc.status_code
                            )
                            state.pending.pop(entry.seq, None)
                            state.next_seq += 1
                        if not entry.future.done():
                            entry.future.set_exception(exc)
                    else:
                        state.done[entry.seq] = DoneEntry(
                            digest=entry.digest, status_code=200, body=reply
                        )
                        state.pending.pop(entry.seq, None)
                        state.next_seq += 1
                        if not entry.future.done():
                            entry.future.set_result(reply)
        except Exception:
            async with state.lock:
                state.draining = False
            raise

    async def shutdown(self) -> None:
        for state in self._sequencers.values():
            state.cancel_gap_timer()
            for entry in state.pending.values():
                if entry.compile_task is not None and not entry.compile_task.done():
                    entry.compile_task.cancel()
                if not entry.future.done():
                    entry.future.cancel()
        self._sequencers.clear()
        session_registry.clear()

    def clear(self) -> None:
        for state in self._sequencers.values():
            state.cancel_gap_timer()
            for entry in state.pending.values():
                if entry.compile_task is not None and not entry.compile_task.done():
                    entry.compile_task.cancel()
        self._sequencers.clear()
        session_registry.clear()


def _consume_unretrieved_exception(fut: asyncio.Future[Any]) -> None:
    if not fut.cancelled():
        _ = fut.exception()


sequencer_manager = SequencerManager()
