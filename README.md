# agentmute

**Turn off telemetry in your AI coding tools, then see proof.**

```bash
pipx install agentmute        # not on PyPI yet; for now: pip install .
agentmute plan                # dry run: shows what would change
agentmute apply               # backs up, then changes
agentmute undo                # puts everything back
```

![demo](docs/demo.gif)

> The demo above uses a stand-in script, not a real AI tool. See [Status](#status).

## Why

Most AI coding tools send usage data by default, and each one has its own opt-out in its own place. Other opt-out lists change settings and stop there. agentmute also **checks the network** so you can see whether a tool still talks to analytics servers.

- **Dry run first.** `plan` changes nothing.
- **Undo.** Every file is backed up. `undo` restores it, and will not overwrite a file you edited after us.
- **Proof.** `verify` runs any command through a local logger that records hostnames only, never decrypts, never uploads. `diff` compares before and after.
- **No dependencies.** Python 3.8+ standard library. agentmute sends no data anywhere.

## What it changes

| Tool | What agentmute does | Source |
|---|---|---|
| Claude Code | `env` block in `~/.claude/settings.json`: `DISABLE_TELEMETRY`, `DISABLE_ERROR_REPORTING`, `DISABLE_FEEDBACK_COMMAND`, `CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY` | [docs](https://code.claude.com/docs/en/data-usage) |
| Codex CLI | `[analytics] enabled = false` in `~/.codex/config.toml` | [docs](https://developers.openai.com/codex/config-advanced) |
| Gemini CLI | `privacy.usageStatisticsEnabled: false` in `~/.gemini/settings.json` | third-party audit, see registry |
| Cline (CLI) | `telemetryOptOut: true` in `~/.cline/data/settings/global-settings.json` | [docs](https://docs.cline.bot/more-info/telemetry) |
| Zed | `telemetry.diagnostics` and `metrics` false in settings (skipped if the file has comments) | [docs](https://zed.dev/docs/telemetry) |
| Aider, Copilot CLI, Cursor | Prints the manual step | see registry |

Full list with sources and status: [docs/registry.json](docs/registry.json).

## Verify

```bash
agentmute verify --label before -- claude -p "hello"
agentmute apply
agentmute verify --label after  -- claude -p "hello"
agentmute diff before after
```

`agentmute verify --block -- <command>` refuses connections to known telemetry hosts.

## Honest limits

- **Telemetry off is not privacy.** Your prompts still go to the model provider. This only stops the tool's own usage analytics. Cursor has no telemetry switch; GitHub Copilot still collects some data on its servers.
- **Some switches have side effects.** We do not set `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` because it also turns off auto-updates. `DISABLE_TELEMETRY` in Claude Code also disables feature flags.
- **verify only works for tools that honour proxy settings.** If a tool ignores them, agentmute says "NOT proof of silence". It sees hostnames only, not contents. One quiet run is evidence, not a guarantee, because tools can batch and send later. The list of known telemetry hosts is small.
- **Commented JSON** (some Zed and VS Code files) is skipped, not edited.

## Status

Alpha. Unit tests pass (`python -m unittest discover -s tests` with `PYTHONPATH=src`). Tested on Linux only. `verify` was demonstrated with a stand-in script, **not yet with the real tools**. Treat results on real tools as unconfirmed until you run it yourself, and please open an issue with what you see.

## Contributing

Adding a tool is one entry in `TOOLS` plus one entry in `docs/registry.json` with a link to the vendor's own docs. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Credits

Inspired by [toptout](https://github.com/beatcracker/toptout) (MIT, Copyright (c) 2019 beatcracker) and the [DO_NOT_TRACK](https://donottrack.sh/) convention. Audit used for cross-checking: getshadow.dev, Nov 2026.

MIT licensed.
