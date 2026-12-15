Replace the paths with yours, or run `python install.py --mcp`.

```
# Claude Desktop: claude_desktop_config.json  /  Cursor: ~/.cursor/mcp.json  /  Windsurf, Cline, Kiro: same shape
{
  "mcpServers": {
    "og": {
      "command": "python",
      "args": [
        "/ABSOLUTE/PATH/TO/og/og_mcp.py"
      ]
    }
  }
}

# VS Code (Copilot agent mode): .vscode/mcp.json
{
  "servers": {
    "og": {
      "type": "stdio",
      "command": "python",
      "args": [
        "/ABSOLUTE/PATH/TO/og/og_mcp.py"
      ]
    }
  }
}

# Codex CLI: ~/.codex/config.toml
[mcp_servers.og]
command = "python"
args = ["/ABSOLUTE/PATH/TO/og/og_mcp.py"]

# Gemini CLI: ~/.gemini/settings.json
{
  "mcpServers": {
    "og": {
      "command": "python",
      "args": [
        "/ABSOLUTE/PATH/TO/og/og_mcp.py"
      ]
    }
  }
}
```
