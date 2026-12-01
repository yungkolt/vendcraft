# vendcraft-cli

`vendcraft`, the command-line client for the Vendcraft API, plus `vendcraft_cli.client`,
a typed HTTP client the MCP server (Phase 7) will reuse so every client goes
through the same API and guardrails.

```bash
uv sync
uv run vendcraft --help
uv run vendcraft --user ops@contoso.example --roles Vendcraft.Operator orders list
```

| Setting | Option | Environment |
|---|---|---|
| API URL | `--api-url` | `VENDCRAFT_API_URL` (default `http://localhost:8000`) |
| Who you are (dev auth until Entra sign-in) | `--user` | `VENDCRAFT_USER` |
| Roles | `--roles` | `VENDCRAFT_ROLES` (comma-separated) |
| Client name | `--client` | `VENDCRAFT_CLIENT` (default `vendcraft-cli`) |
| JSON output | `--json` | |

Commands: `health`, `tenants list|add|show`, `products list|show`,
`findings list|show|accept-risk`, `orders list|show|propose|approve|reject|cancel|watch`.

Exit codes: 0 ok, 1 unexpected, 2 usage, 3 not allowed (401/403), 4 conflict /
wrong state (409), 5 not found, 6 invalid (422), 7 API unreachable.

Output falls back to ASCII on consoles that can't print Unicode (older Windows
code pages).
