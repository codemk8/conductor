"""FastAPI backend for the Conductor "architect's cockpit" UI.

Thin wrapper over `conductor/` (untouched). See server/API.md for the
exact contract. Persistence is one JSON file per run under
runs/ui/ (override with env CONDUCTOR_UI_RUNS). No DB.
"""
