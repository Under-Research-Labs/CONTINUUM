# Repository Counts

This page documents the commands used to calculate repository counts and the documentation files that must be updated when those counts change.

## 1. Test Files

- Count: 281
- Command: (Get-ChildItem tests -Recurse -File -Filter "test_*.py").Count
- Documentation files to update: `README.md`, `docs/architecture.html`

## 2. Collected Pytest Tests

- Count: 5632
- Command: `python -m pytest --collect-only -p no:cacheprovider`
- Documentation files to update: `README.md`, `README.es.md`, `README.ja.md`, `README.ko.md`

## 3. CLI Commands

- Count: 58
- Command: `python -c "from continuum.cli.main import build_parser; p=build_parser(); print(sum(len(g.choices) for g in p._subparsers._group_actions if hasattr(g, 'choices')))" `
- Documentation files to update: `docs/architecture.html`, `docs/diagrams/architecture.md`, `docs/index.html`, `references/architecture-data.md`

## 4. MCP Tools

- Count: 20
- Command: `python -c "import asyncio; from continuum.mcp.server import build_server; from continuum.storage import SQLiteStorage; s=SQLiteStorage(':memory:'); server,_=build_server(storage=s); print(asyncio.run(server.list_tools()).__len__()); s.close()"`
- Documentation files to update: `README.md`, `docs/TESTING_MCP.md`, `docs/UPGRADE_SPEC.md`, `docs/api/mcp.md`, `docs/assets/architecture.svg`