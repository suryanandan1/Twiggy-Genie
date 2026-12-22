"""Collects every router so main.py only has to include one."""

from fastapi import APIRouter

from app.api.routes import health

root_router = APIRouter()

# Operational endpoints live at the root: GET /health and GET /ready.
root_router.include_router(health.router)

# Feature endpoints (auth, restaurants, cart, orders, ...) will be added under
# the /api prefix in later phases.
