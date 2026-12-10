# Night Watch

**Deterministic event processing and fraud decisions** for the RUET CSE Fest 2K27 Night Watch challenge.

| Team | Institution |
|---|---|
| **ASL_SPECTRA** | Mymensingh Engineering College |

## Team ASL_SPECTRA

- Monjir Sadi
- Tachin Mahabub Tonoy
- Fahmida Ahmed Alvee
- Abdullah Bin Rakib

## Features

- FastAPI endpoints: `GET /health` and `POST /decide`
- Event validation, sequence handling, and duplicate-response replay
- Deterministic rule compilation and evaluation
- Historical feature processing
- SQLite ledger for balances, holds, and freezes

## Technology

Python 3.12+ · FastAPI · Pydantic · SQLAlchemy · SQLite · Pytest · Docker

## Run locally

Create a virtual environment:

```bash
python -m venv .venv
```

Activate it:

```bash
# macOS/Linux
source .venv/bin/activate
```

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
```

Install dependencies and start the API:

```bash
python -m pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

The API will be available at `http://127.0.0.1:8000`.

## API

### Health check

`GET /health`

```json
{"status":"ok"}
```

### Submit an event

Send challenge event JSON to `POST /decide`.

## Tests

```bash
pytest
```

The test suite passes **30 tests**. The Night 0 fixture replay matches all **7 expected response bodies**.

## Docker

```bash
docker build -t night-watch .
docker run --rm -p 8000:8000 -v night-watch-data:/data night-watch
```

The container stores SQLite data in `/data`.

