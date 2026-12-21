import asyncio
import getpass
import os
import sys
from urllib.parse import urlparse

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import httpx

from app.agent.mcp.client import READ_ONLY_TOOLS, build_headers


async def main():
    if len(sys.argv) != 2:
        raise SystemExit("Использование: python check_github_mcp.py https://github.com/owner/repository")
    parts = urlparse(sys.argv[1])
    segments = parts.path.strip("/").removesuffix(".git").split("/")
    if parts.hostname not in {"github.com", "www.github.com"} or len(segments) != 2:
        raise SystemExit("Укажите ссылку на репозиторий GitHub")
    token = os.environ.get("GITHUB_PAT") or getpass.getpass("GitHub PAT: ")
    from app.config import settings
    async with httpx.AsyncClient(headers=build_headers(token), timeout=httpx.Timeout(20.0, read=30.0)) as client:
        async with streamable_http_client(settings.GITHUB_MCP_URL, http_client=client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                response = await session.list_tools()
                available = {tool.name: tool for tool in response.tools}
                print(f"Инструментов сервера: {len(available)}")
                for name in sorted(READ_ONLY_TOOLS):
                    tool = available.get(name)
                    if not tool:
                        print(f"{name}: отсутствует")
                        continue
                    hint = getattr(getattr(tool, "annotations", None), "readOnlyHint", None)
                    methods = tool.inputSchema.get("properties", {}).get("method", {}).get("enum")
                    print(f"{name}: {hint}; аргументы={','.join(tool.inputSchema.get('properties', {}))}; methods={methods}")
                unsafe = [tool.name for tool in response.tools if getattr(getattr(tool, "annotations", None), "readOnlyHint", None) is not True]
                if unsafe:
                    print("Инструменты без readOnlyHint=true: " + ", ".join(unsafe))
                missing = READ_ONLY_TOOLS - available.keys()
                if missing:
                    raise SystemExit(1)
                result = await session.call_tool("list_branches", {"owner": segments[0], "repo": segments[1], "perPage": 1})
                print(f"Пробный вызов list_branches: ошибка={result.isError}")


if __name__ == "__main__":
    asyncio.run(main())
