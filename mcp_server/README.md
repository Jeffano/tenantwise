# tenantwise-mcp

An MCP server that lets Claude Desktop and other MCP clients search Ontario residential tenancy law with section level citations. It calls the public TenantWise search API, holds no secrets, and makes no LLM calls of its own.

## Install from source

Requires [`uv`](https://docs.astral.sh/uv/). Clone the repository, then add this to your Claude Desktop config (Settings, Developer, Edit Config), using the absolute path to the `mcp_server` folder:

```json
{
  "mcpServers": {
    "tenantwise": {
      "command": "uv",
      "args": ["--directory", "/ABSOLUTE/PATH/TO/tenantwise/mcp_server", "run", "tenantwise-mcp"]
    }
  }
}
```

Restart Claude Desktop, then ask: "Using TenantWise, how much notice does an Ontario landlord need for a rent increase?"

The server uses the live API by default. To point it at a local API, add `"env": { "TENANTWISE_API_URL": "http://localhost:8080" }` to the entry above. Run with `--http` to serve streamable HTTP instead of stdio.

## Tools

| Tool | Returns |
|---|---|
| `search_tenancy_law(query, k)` | The most relevant passages, each with a section reference, heading path, official URL and text |
| `get_section(section_ref)` | The full text of one section, for example `RTA s. 48.1` |

Both tools are read only.

General legal information only, not legal advice.