from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True, slots=True)
class Settings:
    gemini_api_key: str
    gemini_model: str
    compile_timeout_s: float
    compile_retries: int
    gap_timeout_ms: int
    default_hold_capacity_per_hour: int

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            gemini_api_key=os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "",
            gemini_model=os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite",
            compile_timeout_s=float(os.getenv("COMPILE_TIMEOUT_S", "5.0")),
            compile_retries=int(os.getenv("COMPILE_RETRIES", "1")),
            gap_timeout_ms=int(os.getenv("GAP_TIMEOUT_MS", "1500")),
            default_hold_capacity_per_hour=int(os.getenv("HOLD_CAPACITY_PER_HOUR", "3")),
        )


settings = Settings.from_env()
