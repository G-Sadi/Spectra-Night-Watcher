from __future__ import annotations

from app.session.state import SessionState


class SessionRegistry:
    """In-memory per-session state store isolated by session_id."""

    def __init__(self) -> None:
        self._sessions: dict[str, SessionState] = {}

    def get(self, session_id: str) -> SessionState | None:
        return self._sessions.get(session_id)

    def put(self, state: SessionState) -> None:
        self._sessions[state.session_id] = state

    def clear(self) -> None:
        self._sessions.clear()


session_registry = SessionRegistry()
