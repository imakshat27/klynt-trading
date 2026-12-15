from fastmcp import FastMCP

server = FastMCP("Klynt")


@server.tool
def status() -> dict[str, str]:
    """Report whether the Klynt MCP server is responding."""
    return {"status": "ok"}


if __name__ == "__main__":
    server.run()
