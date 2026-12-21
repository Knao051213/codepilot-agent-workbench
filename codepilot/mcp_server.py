"""Optional read-only MCP server, scoped to one in-memory Python snapshot."""

from .repository import Index, read_repo


def server(root):
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("CodePilot")
    files = read_repo(root)
    index = Index(files)

    @mcp.tool()
    def list_files() -> list[str]:
        """List available Python files in this snapshot."""
        return list(files)

    @mcp.tool()
    def search_code(query: str, k: int = 5) -> list[dict]:
        """Look up functions and code fragments by symbol or keywords."""
        return index.find(query, k)

    @mcp.tool()
    def read_lines(path: str, start: int = 1, end: int = 100) -> str:
        """Read at most 120 lines from a listed Python file (1-based)."""
        if path not in files or start < 1 or end < start:
            raise ValueError("Unknown path or invalid range")
        return "\n".join(files[path].splitlines()[start - 1 : min(start + 119, end)])[
            :12000
        ]

    return mcp
