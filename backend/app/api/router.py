"""Collects every router so main.py only has to include one."""

from fastapi import APIRouter

from app.api.routes import agent, auth, cart, catalog, eval, health, orders, profile

root_router = APIRouter()

# Operational endpoints live at the root: GET /health and GET /ready.
root_router.include_router(health.router)

# Feature endpoints live under /api (each router sets its own prefix).
root_router.include_router(auth.router)  # /api/auth/*
root_router.include_router(profile.router)  # /api/profile
root_router.include_router(eval.router)  # /api/eval/token
root_router.include_router(catalog.router)  # /api/cities, /api/restaurants, /api/dishes...
root_router.include_router(cart.router)  # /api/cart
root_router.include_router(orders.router)  # /api/orders
root_router.include_router(agent.router)  # /api/agent/*
