# Conductor architect's cockpit — wire-up.
# `make dev` = seed (first run only) + FastAPI on :8788 + Vite on :5173.

PY := python3.13

.PHONY: setup seed api web dev selftest test

setup:
	$(PY) -m pip install pydantic pytest mypy fastapi "uvicorn[standard]" httpx --break-system-packages
	cd web && npm install

seed:
	$(PY) -m server.seed

api:
	$(PY) -m uvicorn server.main:app --port 8788 --reload

web:
	cd web && npm run dev

dev:
	@[ -n "$$(ls runs/ui 2>/dev/null)" ] || $(PY) -m server.seed
	@trap 'kill 0' EXIT INT TERM; \
	$(PY) -m uvicorn server.main:app --port 8788 & \
	( cd web && npm run dev ) & \
	wait

selftest:
	$(PY) selftest.py

test: selftest
	$(PY) -m pytest server/tests -q
	cd web && npm run test
