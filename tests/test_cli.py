import json, socket, tempfile, threading, unittest
from argparse import Namespace
from pathlib import Path
from agentmute import cli


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        cli.HOME = self.home
        cli.STATE = self.home / ".config" / "agentmute"
        cli.MANIFEST = cli.STATE / "manifest.json"
        self.args = Namespace(all=False, tool=None, yes=True, force=False)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        p = self.home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p


class TestApplyUndo(Base):
    def test_claude_roundtrip_keeps_user_keys(self):
        orig = '{"theme":"dark","env":{"FOO":"bar"}}'
        p = self.write(".claude/settings.json", orig)
        cli.cmd_apply(self.args)
        d = json.loads(p.read_text())
        self.assertEqual(d["theme"], "dark")
        self.assertEqual(d["env"]["FOO"], "bar")
        self.assertEqual(d["env"]["DISABLE_TELEMETRY"], "1")
        cli.cmd_undo(self.args)
        self.assertEqual(p.read_text(), orig)

    def test_codex_toml_append_and_idempotent(self):
        p = self.write(".codex/config.toml", 'model = "x"\n')
        cli.cmd_apply(self.args)
        self.assertIn("[analytics]\nenabled = false", p.read_text())
        plan = cli.plan_tool([t for t in cli.TOOLS if t["id"] == "codex-cli"][0])
        self.assertEqual(plan["action"], "already")
        cli.cmd_undo(self.args)
        self.assertEqual(p.read_text(), 'model = "x"\n')

    def test_commented_json_is_left_alone(self):
        text = '// c\n{"theme":"One"}\n'
        p = self.write(".config/zed/settings.json", text)
        cli.cmd_apply(self.args)
        self.assertEqual(p.read_text(), text)

    def test_created_file_removed_on_undo(self):
        (self.home / ".cline").mkdir()
        cli.cmd_apply(self.args)
        f = self.home / ".cline/data/settings/global-settings.json"
        self.assertTrue(json.loads(f.read_text())["telemetryOptOut"])
        cli.cmd_undo(self.args)
        self.assertFalse(f.exists())

    def test_undo_skips_file_changed_after_apply(self):
        p = self.write(".gemini/settings.json", '{"a":1}')
        cli.cmd_apply(self.args)
        p.write_text('{"user":"edited later"}')
        cli.cmd_undo(self.args)
        self.assertIn("edited later", p.read_text())

    def test_plan_changes_nothing(self):
        p = self.write(".claude/settings.json", "{}")
        cli.cmd_plan(self.args)
        self.assertEqual(p.read_text(), "{}")


class TestVerify(unittest.TestCase):
    def test_classify(self):
        self.assertIsNotNone(cli.classify("us.i.posthog.com"))
        self.assertIsNotNone(cli.classify("o123.ingest.sentry.io"))
        self.assertIsNone(cli.classify("example.com"))

    def _connect(self, proxy, host, port):
        c = socket.create_connection(("127.0.0.1", proxy.port), timeout=5)
        c.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n\r\n".encode())
        first = c.recv(100)
        c.close()
        return first

    def test_proxy_logs_and_blocks(self):
        srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(5)
        port = srv.getsockname()[1]
        threading.Thread(target=lambda: srv.accept(), daemon=True).start()
        px = cli.LogProxy(block=True); px.start()
        try:
            self.assertIn(b"200", self._connect(px, "127.0.0.1", port))
            self.assertIn(b"403", self._connect(px, "us.i.posthog.com", 443))
        finally:
            px.stop = True
        self.assertIn("127.0.0.1", px.hosts)
        self.assertTrue(px.hosts["us.i.posthog.com"]["blocked"])


if __name__ == "__main__":
    unittest.main()
