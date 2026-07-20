"""Servidor MCP stdio que expone fetch_url como herramienta ADK."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from google.adk.tools import FunctionTool
from google.adk.tools.mcp_tool import adk_to_mcp_tool_type
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent

from blogger.url_tools import fetch_url


server = Server(
    name="blogger-adk-mcp",
    version="1.0.0",
    instructions="Herramientas MCP auxiliares para Blogger ADK.",
)

fetch_url_function_tool = FunctionTool(fetch_url)


@server.list_tools()
async def list_tools():
    """Publica las herramientas ADK disponibles mediante MCP."""
    return [
        adk_to_mcp_tool_type(fetch_url_function_tool),
    ]


@server.call_tool()
async def call_tool(
    name: str,
    arguments: dict[str, Any] | None,
):
    """Ejecuta una FunctionTool de ADK y devuelve JSON como TextContent."""
    if name != fetch_url_function_tool.name:
        result = {
            "status": "error",
            "reason": f"Herramienta desconocida: {name}",
        }
    else:
        result = await fetch_url_function_tool.run_async(
            args=arguments or {},
            # fetch_url no usa ToolContext, por lo que no necesita contexto ADK.
            tool_context=None,
        )

    return [
        TextContent(
            type="text",
            text=json.dumps(
                result,
                ensure_ascii=False,
                default=str,
            ),
        )
    ]


async def main() -> None:
    """Inicia el servidor MCP usando stdin/stdout."""
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


if __name__ == "__main__":
    asyncio.run(main())
