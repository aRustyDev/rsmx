"""Run the rsmx MCP App over STDIO."""

import asyncio

from resumx.mcp_app import main


if __name__ == "__main__":
    asyncio.run(main())
