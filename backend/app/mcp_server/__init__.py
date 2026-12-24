"""Remote MCP server (Phase 7).

Built with the official Python MCP SDK, served over Streamable HTTP at exactly
/mcp, with per-user bearer authentication. Each tool only authenticates the
caller and calls a function from app.services.

- ``schemas.py``  the arguments each tool accepts (strict)
- ``tools.py``    the tools: name, description, schemas, and a short handler
- ``wording.py``  server instructions, and REST wording -> tool names
- ``auth.py``     bearer token -> user, for every single request
- ``server.py``   the SDK server, error results, and the /mcp HTTP endpoint
"""
