"""Conversational ordering agent (Phase 7).

Calls Gemini with manual tool calling and runs every tool through the same MCP
tools that external AI clients use. Holds no business rules or safety checks:
those live in app.services and are enforced there.
"""
