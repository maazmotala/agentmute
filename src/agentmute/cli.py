"""agentmute: turn off telemetry in AI coding tools, with dry-run, undo and network proof.
Python 3.8+, standard library only. Never sends any data anywhere."""
import argparse, hashlib, json, os, select, shutil, socket, subprocess, sys, threading, time
from pathlib import Path

VERSION = "0.1.0"
HOME = Path(os.environ.get("HOME", "~")).expanduser()
STATE = Path(os.environ.get("AGENTMUTE_STATE_DIR", HOME / ".config" / "agentmute"))
MANIFEST = STATE / "manifest.json"

# Each tool: how to detect it, what we can change automatically, what is manual.
# status mirrors registry.json (verified_primary / verified_secondary / needs_check).
TOOLS = [
 {"id": "claude-code", "name": "Claude Code", "detect": [".claude"], "bins": ["claude"],
  "file": ".claude/settings.json", "kind": "json",
  "set": {"env": {"DISABLE_TELEMETRY": "1", "DISABLE_ERROR_REPORTING": "1",
                  "DISABLE_FEEDBACK_COMMAND": "1", "CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY": "1"}},
  "status": "verified_primary (env block in ~/.claude/settings.json: code.claude.com/docs/en/env-vars)",
  "notes": ["Does not set CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC (it also turns off auto-updates).",
            "DISABLE_TELEMETRY also disables feature-flag evaluation (Remote Control may be unavailable)."]},
 {"id": "codex-cli", "name": "OpenAI Codex CLI", "detect": [".codex"], "bins": ["codex"],
  "file": ".codex/config.toml", "kind": "toml_analytics", "status": "verified_primary",
  "notes": ["Adds [analytics] enabled = false."]},
 {"id": "gemini-cli", "name": "Gemini CLI", "detect": [".gemini"], "bins": ["gemini"],
  "file": ".gemini/settings.json", "kind": "json",
  "set": {"privacy": {"usageStatisticsEnabled": False}}, "status": "verified_secondary",
  "notes": ["OpenTelemetry export is already off by default."]},
 {"id": "cline-cli", "name": "Cline (CLI)", "detect": [".cline"], "bins": ["cline"],
  "file": ".cline/data/settings/global-settings.json", "kind": "json",
  "set": {"telemetryOptOut": True}, "status": "verified_primary",
  "notes": ["VS Code/JetBrains/Desktop: use Settings > General > untick 'Allow error and usage reporting'."]},
 {"id": "zed", "name": "Zed", "detect": [".config/zed"], "bins": ["zed"],
  "file": ".config/zed/settings.json", "kind": "json",
  "set": {"telemetry": {"diagnostics": False, "metrics": False}}, "status": "verified_primary",
  "notes": ["Zed settings may contain comments; if the file is not plain JSON, agentmute will not touch it."]},
 {"id": "aider", "name": "Aider", "detect": [".aider"], "bins": ["aider"], "kind": "manual",
  "manual": "Run once: aider --analytics-disable", "status": "verified_primary",
  "notes": ["Aider analytics are opt-in; nothing is sent unless you agreed."]},
 {"id": "copilot-cli", "name": "GitHub Copilot CLI", "detect": [".copilot"], "bins": ["copilot"], "kind": "manual",
  "manual": "Start with: copilot --disable-client-telemetry (per run only, not saved)", "status": "verified_primary",
  "notes": ["GitHub server-side collection is NOT disabled by this flag."]},
 {"id": "cursor", "name": "Cursor", "detect": [".cursor"], "bins": ["cursor"], "kind": "manual",
  "manual": "Turn on Privacy Mode in Cursor settings (covers training and retention)", "status": "verified_secondary",
  "notes": ["Cursor documents no telemetry switch. agentmute cannot turn telemetry off here."]},
]

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None

def found(t):
    hits = [str(HOME / d) for d in t["detect"] if (HOME / d).exists()]
    hits += [shutil.which(b) for b in t["bins"] if shutil.which(b)]
    return hits

def merge(base, add):
    out = dict(base)
    for k, v in add.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge(out[k], v)
        else:
            out[k] = v
    return out

def plan_tool(t):
    """Return dict(action, detail, new_text|None). Never writes."""
    if t["kind"] == "manual":
        return {"action": "manual", "detail": t["manual"], "new": None}
    path = HOME / t["file"]
    if t["kind"] == "json":
        cur = {}
        if path.exists():
            try:
                cur = json.loads(path.read_text() or "{}")
            except Exception:
                return {"action": "skip", "detail": f"{path} is not plain JSON, left untouched", "new": None}
            if not isinstance(cur, dict):
                return {"action": "skip", "detail": f"{path} unexpected shape, left untouched", "new": None}
        new = merge(cur, t["set"])
        if new == cur:
            return {"action": "already", "detail": "already set", "new": None}
        return {"action": "change", "detail": f"edit {path}", "new": json.dumps(new, indent=2) + "\n"}
    if t["kind"] == "toml_analytics":
        text = path.read_text() if path.exists() else ""
        if "[analytics]" in text and "enabled = false" in text:
            return {"action": "already", "detail": "already set", "new": None}
        if "[analytics]" in text:
            return {"action": "skip", "detail": f"{path} already has an [analytics] section, check it by hand", "new": None}
        sep = "" if (not text or text.endswith("\n")) else "\n"
        return {"action": "change", "detail": f"edit {path}", "new": text + sep + "\n[analytics]\nenabled = false\n"}

def cmd_detect(a):
    n = 0
    for t in TOOLS:
        h = found(t)
        n += bool(h)
        print(f"{'FOUND ' if h else 'absent'}  {t['name']:<20} {', '.join(h[:2])}")
    print(f"\n{n} of {len(TOOLS)} supported tools found. Run 'agentmute plan' to see what would change.")

def selected(a):
    ts = [t for t in TOOLS if found(t)] if not a.all else TOOLS
    if a.tool:
        ts = [t for t in TOOLS if t["id"] in a.tool]
    return ts

def cmd_plan(a, quiet=False):
    ts = selected(a); plans = []
    for t in ts:
        p = plan_tool(t); plans.append((t, p))
        tag = {"change": "WILL CHANGE", "already": "ALREADY OK ", "skip": "SKIPPED    ", "manual": "MANUAL     "}[p["action"]]
        if not quiet:
            print(f"[{tag}] {t['name']}: {p['detail']}")
            for n in t["notes"]:
                print(f"              note: {n}")
            print(f"              source status: {t['status']}")
    if not quiet:
        print("\nNothing was changed (dry run)." if ts else "No supported tools found.")
    return plans

def cmd_apply(a):
    plans = cmd_plan(a, quiet=True)
    todo = [(t, p) for t, p in plans if p["action"] == "change"]
    if not todo:
        cmd_plan(a); print("\nNothing to apply."); return
    for t, p in plans:
        print(f"{p['action'].upper():<8} {t['name']}: {p['detail']}")
    if not a.yes and input("\nApply these changes? [y/N] ").strip().lower() != "y":
        print("Cancelled. Nothing changed."); return
    stamp = time.strftime("%Y%m%d-%H%M%S")
    bdir = STATE / "backups" / stamp; bdir.mkdir(parents=True, exist_ok=True)
    entries = []
    for t, p in todo:
        path = HOME / t["file"]
        existed = path.exists()
        bak = None
        if existed:
            bak = bdir / (t["id"] + ".bak"); shutil.copy2(path, bak)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(p["new"])
        entries.append({"tool": t["id"], "path": str(path), "existed": existed,
                        "backup": str(bak) if bak else None, "sha_after": sha(path)})
        print(f"done     {t['name']}: wrote {path}")
    STATE.mkdir(parents=True, exist_ok=True)
    hist = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else []
    hist.append({"stamp": stamp, "entries": entries}); MANIFEST.write_text(json.dumps(hist, indent=2))
    print(f"\nBackups saved in {bdir}. Undo any time with: agentmute undo")
    for t, p in plans:
        if p["action"] == "manual":
            print(f"manual step for {t['name']}: {p['detail']}")

def cmd_undo(a):
    if not MANIFEST.exists():
        print("Nothing to undo."); return
    hist = json.loads(MANIFEST.read_text())
    if not hist:
        print("Nothing to undo."); return
    run = hist[-1]
    for e in reversed(run["entries"]):
        path = Path(e["path"])
        if sha(path) != e["sha_after"] and not a.force:
            print(f"skipped  {path}: changed since agentmute edited it (use --force to overwrite)"); continue
        if e["existed"]:
            shutil.copy2(e["backup"], path); print(f"restored {path}")
        else:
            path.exists() and path.unlink()
            print(f"removed  {path} (agentmute had created it)")
    hist.pop(); MANIFEST.write_text(json.dumps(hist, indent=2))
    print("Undo finished.")

# ---- verify: log which hosts a command talks to (no decryption, no root) ----
# Hosts documented as telemetry/analytics endpoints (see registry.json / audit sources).
KNOWN_TELEMETRY = {
    "ab.chatgpt.com": "Codex analytics (Statsig metrics)",
    "play.googleapis.com": "Gemini CLI usage statistics (Clearcut)",
    "data.cline.bot": "Cline telemetry (PostHog)",
    "us.i.posthog.com": "PostHog analytics (Aider, others)",
    "app.posthog.com": "PostHog analytics",
}
KNOWN_SUFFIX = {".sentry.io": "Sentry error reporting"}

def classify(host):
    h = host.lower()
    if h in KNOWN_TELEMETRY: return KNOWN_TELEMETRY[h]
    for suf, why in KNOWN_SUFFIX.items():
        if h.endswith(suf): return why
    return None

class LogProxy(threading.Thread):
    """Tiny CONNECT proxy. Sees hostnames only, never decrypts. Forwards traffic so the tool still works."""
    def __init__(self, block=False):
        super().__init__(daemon=True)
        self.srv = socket.socket(); self.srv.bind(("127.0.0.1", 0)); self.srv.listen(50)
        self.port = self.srv.getsockname()[1]; self.hosts = {}; self.block = block
        self.lock = threading.Lock(); self.stop = False
    def note(self, host, blocked=False):
        with self.lock:
            r = self.hosts.setdefault(host, {"n": 0, "blocked": False}); r["n"] += 1; r["blocked"] |= blocked
    def run(self):
        self.srv.settimeout(0.3)
        while not self.stop:
            try: c, _ = self.srv.accept()
            except socket.timeout: continue
            except OSError: break
            threading.Thread(target=self.handle, args=(c,), daemon=True).start()
    def handle(self, c):
        try:
            c.settimeout(10); data = b""
            while b"\r\n\r\n" not in data and len(data) < 65536:
                chunk = c.recv(4096)
                if not chunk: return
                data += chunk
            line = data.split(b"\r\n")[0].decode("latin1").split()
            if len(line) < 2: return
            if line[0].upper() == "CONNECT":
                host, _, port = line[1].rpartition(":"); port = int(port or 443)
                if self.block and classify(host):
                    self.note(host, True); c.sendall(b"HTTP/1.1 403 Blocked by agentmute\r\n\r\n"); return
                self.note(host)
                u = socket.create_connection((host, port), timeout=10)
                c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                c.settimeout(None); u.settimeout(None)
                socks = [c, u]
                while True:
                    r, _, _ = select.select(socks, [], [], 60)
                    if not r: break
                    for s in r:
                        d = s.recv(65536)
                        if not d: return
                        (u if s is c else c).sendall(d)
            else:
                c.sendall(b"HTTP/1.1 501 agentmute logs HTTPS (CONNECT) only\r\n\r\n")
        except Exception:
            pass
        finally:
            try: c.close()
            except Exception: pass

def cmd_verify(a):
    if not a.command:
        print("Usage: agentmute verify [--label before] -- <command to run, e.g. claude -p hi>"); return
    px = LogProxy(block=a.block); px.start()
    url = f"http://127.0.0.1:{px.port}"
    env = dict(os.environ)
    for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY"):
        env[k] = url
    env["NODE_USE_ENV_PROXY"] = "1"  # newer Node honours proxy variables only with this
    env.pop("NO_PROXY", None); env.pop("no_proxy", None)
    print(f"Running with a local logging proxy on {url} ... (hostnames only, nothing decrypted, nothing uploaded)")
    try:
        rc = subprocess.call(a.command, env=env)
    except FileNotFoundError:
        print(f"Command not found: {a.command[0]}"); px.stop = True; return
    time.sleep(0.3); px.stop = True
    rows = sorted(px.hosts.items(), key=lambda kv: -kv[1]["n"])
    print(f"\nCommand exited with code {rc}. Hosts contacted:")
    flagged = 0
    for h, r in rows:
        why = classify(h)
        flagged += bool(why)
        tag = ("KNOWN TELEMETRY" + (" (BLOCKED)" if r["blocked"] else "") + f": {why}") if why else "other"
        print(f"  {r['n']:>3}x  {h:<34} {tag}")
    if not rows:
        print("  none seen. The tool may ignore proxy settings, so this is NOT proof of silence.")
    print(f"\n{flagged} known telemetry host(s) contacted or attempted." if flagged else
          "\nNo known telemetry hosts seen in this run. 'Other' hosts are not classified; read them yourself.")
    STATE.mkdir(parents=True, exist_ok=True)
    out = STATE / f"verify-{a.label}.json"
    out.write_text(json.dumps({"label": a.label, "command": a.command, "time": time.strftime("%F %T"),
                               "hosts": px.hosts}, indent=2))
    print(f"Saved {out}. Compare runs with: agentmute diff before after")

def cmd_diff(a):
    def load(l):
        p = STATE / f"verify-{l}.json"
        if not p.exists(): sys.exit(f"No saved run '{l}'. Use: agentmute verify --label {l} -- <command>")
        return json.loads(p.read_text())["hosts"]
    b, n = load(a.before), load(a.after)
    gone = sorted(set(b) - set(n)); new = sorted(set(n) - set(b)); same = sorted(set(b) & set(n))
    print(f"Before '{a.before}' vs after '{a.after}':")
    for h in gone: print(f"  STOPPED  {h}" + (f"   <- known telemetry: {classify(h)}" if classify(h) else ""))
    for h in new: print(f"  NEW      {h}" + (f"   <- known telemetry: {classify(h)}" if classify(h) else ""))
    for h in same: print(f"  SAME     {h}" + (f"   <- STILL known telemetry: {classify(h)}" if classify(h) else ""))
    tel_left = [h for h in n if classify(h)]
    print("\nResult: " + ("known telemetry still contacted: " + ", ".join(tel_left) if tel_left else "no known telemetry host contacted after."))
    print("Caveat: one run each; a quiet run is evidence, not a guarantee. Telemetry can be batched and sent later.")

def main():
    ap = argparse.ArgumentParser(prog="agentmute", description="Turn off telemetry in AI coding tools. Dry-run first, undo any time.")
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in [("detect", cmd_detect), ("plan", cmd_plan), ("apply", cmd_apply), ("undo", cmd_undo), ("verify", cmd_verify), ("diff", cmd_diff)]:
        s = sub.add_parser(name); s.set_defaults(fn=fn)
        if name in ("plan", "apply"):
            s.add_argument("--tool", action="append", help="limit to a tool id (repeatable)")
            s.add_argument("--all", action="store_true", help="include tools not detected")
        if name == "apply": s.add_argument("-y", "--yes", action="store_true")
        if name == "undo": s.add_argument("--force", action="store_true")
        if name == "verify":
            s.add_argument("--label", default="run"); s.add_argument("--block", action="store_true", help="refuse connections to known telemetry hosts")
            s.add_argument("command", nargs=argparse.REMAINDER)
        if name == "diff": s.add_argument("before"); s.add_argument("after")
    a = ap.parse_args()
    if getattr(a, "command", None) and a.command[:1] == ["--"]: a.command = a.command[1:]
    a.fn(a)

if __name__ == "__main__":
    main()
