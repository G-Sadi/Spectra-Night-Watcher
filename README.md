# Night Watch — Real-Time Banking Fraud Rule Engine

Production Python 3.11+ & FastAPI service for real-time banking fraud decisioning.

## Quick Start

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

## Endpoints

- `GET /health` → `200 {"status": "ok"}`
- `POST /decide` → Raw JSON event decisioning (`ACK`, `APPROVE`, `HOLD`, `DECLINE`)

## Testing

```bash
pytest -v
python tests/replay_night0.py
python scripts/load_test.py
```
