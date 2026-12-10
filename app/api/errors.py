from __future__ import annotations


class NightWatchError(Exception):
    """Base domain error mapped directly to an HTTP status and {"error": code} body."""

    def __init__(self, status_code: int, code: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.status_code = status_code
        self.code = code
        self.detail = detail


class MalformedJsonError(NightWatchError):
    def __init__(self, detail: str = "Malformed JSON payload") -> None:
        super().__init__(400, "MALFORMED_JSON", detail)


class MissingFieldError(NightWatchError):
    def __init__(self, field: str) -> None:
        super().__init__(400, "MISSING_FIELD", f"Missing required field: {field}")


class InvalidFieldError(NightWatchError):
    def __init__(self, field: str, reason: str = "invalid value") -> None:
        super().__init__(400, "INVALID_FIELD", f"Invalid field '{field}': {reason}")


class UnknownTypeError(NightWatchError):
    def __init__(self, event_type: str) -> None:
        super().__init__(400, "UNKNOWN_TYPE", f"Unknown event type: {event_type}")


class UnknownSessionError(NightWatchError):
    def __init__(self, session_id: str) -> None:
        super().__init__(400, "UNKNOWN_SESSION", f"Unknown session: {session_id}")


class UnknownAccountError(NightWatchError):
    def __init__(self, account_id: str) -> None:
        super().__init__(400, "UNKNOWN_ACCOUNT", f"Unknown account: {account_id}")


class PayloadMismatchError(NightWatchError):
    def __init__(self, seq: int) -> None:
        super().__init__(409, "PAYLOAD_MISMATCH", f"Payload mismatch for seq={seq}")


class StaleSeqError(NightWatchError):
    def __init__(self, seq: int, next_seq: int) -> None:
        super().__init__(409, "STALE_SEQ", f"Stale seq={seq} < next_seq={next_seq}")


class CompilationFailedError(NightWatchError):
    def __init__(self, detail: str = "Rule compilation failed") -> None:
        super().__init__(422, "COMPILATION_FAILED", detail)
