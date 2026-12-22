"""Remote MCP server (Phase 6).

Built with the official Python MCP SDK, served over Streamable HTTP at exactly
/mcp, with per-user bearer authentication. Each tool only authenticates the
caller and calls a function from app.services.
"""
