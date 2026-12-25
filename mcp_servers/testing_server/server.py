"""Testing tools: approved profiles only, never arbitrary shell commands."""

from mcp.server import MCPServer

from mcp_servers.common import allowed_root
from mcp_servers.testing_server.sandbox import PROFILES, run_profile

mcp = MCPServer("critiqly-testing")


@mcp.tool()
def list_profiles() -> dict:
    """List the approved test profiles."""
    return {"profiles": sorted(PROFILES)}


@mcp.tool()
def run_tests(profile: str) -> dict:
    """Run one approved profile against the allowed workspace in a sandbox."""
    return run_profile(profile, allowed_root())


if __name__ == "__main__":
    mcp.run()
