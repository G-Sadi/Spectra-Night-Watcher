from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import NightWatchError
from app.api.validation import parse_raw_json, validate_event
from app.session.sequencer import sequencer_manager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("night_watch")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    await sequencer_manager.shutdown()


app = FastAPI(title="Night Watch", version="1.0.0", lifespan=lifespan)


@app.exception_handler(NightWatchError)
async def handle_domain_error(_request: Request, exc: NightWatchError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"error": exc.code})


@app.exception_handler(Exception)
async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error in /decide: %s", exc)
    return JSONResponse(status_code=500, content={"error": "INTERNAL_ERROR"})


@app.api_route("/health", methods=["GET", "HEAD"])
async def health() -> JSONResponse:
    return JSONResponse(status_code=200, content={"status": "ok"})


@app.post("/decide")
async def decide(request: Request) -> JSONResponse:
    raw_bytes = await request.body()
    payload = parse_raw_json(raw_bytes)
    meta = validate_event(payload)
    reply = await sequencer_manager.submit(payload, meta["ts_epoch"])
    return JSONResponse(status_code=200, content=reply)
