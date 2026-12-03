# Contributing

## Add a tool
1. Find the vendor's **own** documentation for turning telemetry off. Blog posts and forum answers are not enough on their own.
2. Add an entry to `TOOLS` in `src/agentmute/cli.py`: how to detect it, which file to edit, what to set, notes about side effects.
3. Add the same tool to `docs/registry.json` with the doc URL and a `status`: `verified_primary` (read on the vendor's docs), `verified_secondary` (a third party quotes the docs) or `needs_check`.
4. Add a test in `tests/test_cli.py`.

## Rules
- Never edit a file we cannot parse safely. Skip it and say so.
- Always back up before writing, and make `undo` work.
- Say plainly what a setting does not do.
- Standard library only. No telemetry of our own, ever.

## Run tests
`PYTHONPATH=src python -m unittest discover -s tests -v`
