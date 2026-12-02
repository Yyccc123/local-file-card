from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import server  # noqa: E402


def _is_error(res: object) -> bool:
    return bool(getattr(res, "is_error", getattr(res, "isError", False)))


def _structured(res: object) -> dict:
    return getattr(res, "structured_content", getattr(res, "structuredContent", {})) or {}


class LocalFileCardTests(unittest.TestCase):
    def test_manifests_are_valid_json(self) -> None:
        plugin = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))
        mcp_cfg = json.loads((ROOT / "mcp_config.json").read_text(encoding="utf-8"))
        claude_plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        claude_mcp = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))
        self.assertEqual(plugin["name"], "local-file-card")
        self.assertEqual(claude_plugin["name"], "local-file-card")
        self.assertEqual(plugin["version"], claude_plugin["version"])
        self.assertIn("files", mcp_cfg["mcpServers"])
        self.assertIn("local-file-card", claude_mcp["mcpServers"])
        self.assertTrue((ROOT / "ui" / "card.html").is_file())
        for cfg_file in (ROOT / "configs").glob("*.json"):
            data = json.loads(cfg_file.read_text(encoding="utf-8"))
            self.assertTrue("mcpServers" in data or "servers" in data, f"Invalid MCP config: {cfg_file.name}")
        self.assertTrue((ROOT / "configs" / "codex_config.toml").is_file())

    def test_show_files_with_existing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "report.pdf"
            sample.write_bytes(b"%PDF-1.4 sample")
            res = server.show_files([str(sample)], title="交付测试")
            self.assertFalse(_is_error(res))
            files = _structured(res)["files"]
            self.assertEqual(len(files), 1)
            self.assertTrue(files[0]["exists"])
            self.assertEqual(files[0]["ext"], "pdf")
            self.assertEqual(files[0]["name"], "report.pdf")

    def test_rejects_unc_and_network_paths(self) -> None:
        for bad in (
            r"\\attacker.example\share\payload.pdf",
            "//attacker.example/share/payload.pdf",
            r"\\?\UNC\attacker.example\share\payload.pdf",
            "file://attacker.example/share/payload.pdf",
            "https://example.com/file.pdf",
            "ms-msdt:/id PCWDiagnostic",
            "C:\\temp\\bad\x00name.pdf",
            "C:\\temp\\bad\nname.pdf",
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(server.SecurityError):
                    server._normalize_path(bad)

    def test_blocks_executable_extensions_in_open_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("evil.exe", "run.bat", "script.ps1", "run.sh", "launch.command"):
                target = Path(tmp) / name
                target.write_text("echo test", encoding="utf-8")
                res = server.open_default(str(target))
                self.assertTrue(_is_error(res), f"{name} should be blocked from open_default")
                self.assertIn("禁止直接执行", _structured(res)["error"])

    def test_allowed_roots_enforced(self) -> None:
        with tempfile.TemporaryDirectory() as allowed_dir, tempfile.TemporaryDirectory() as other_dir:
            inside = Path(allowed_dir) / "ok.txt"
            outside = Path(other_dir) / "nope.txt"
            inside.write_text("ok", encoding="utf-8")
            outside.write_text("nope", encoding="utf-8")
            with mock.patch.dict(os.environ, {"LOCAL_FILE_CARD_ALLOWED_ROOTS": allowed_dir}):
                self.assertEqual(server._normalize_path(str(inside)), os.path.abspath(str(inside)))
                with self.assertRaises(server.SecurityError):
                    server._normalize_path(str(outside))

    def test_batch_limit_enforced(self) -> None:
        many = [f"file_{i}.pdf" for i in range(server.MAX_BATCH_FILES + 1)]
        res_show = server.show_files(many)
        res_copy = server.copy_files(many)
        self.assertTrue(_is_error(res_show))
        self.assertTrue(_is_error(res_copy))

    def test_macos_dispatch_uses_safe_argv(self) -> None:
        with mock.patch.object(server.subprocess, "run") as m_run:
            server._open_default_macos("/tmp/test -flag.pdf")
            m_run.assert_called_once_with(["open", "--", "/tmp/test -flag.pdf"], check=True)

        with mock.patch.object(server.subprocess, "run") as m_run:
            server._reveal_in_finder_macos("/tmp/test -flag.pdf")
            self.assertEqual(m_run.call_args_list[0].args[0], ["open", "-R", "--", "/tmp/test -flag.pdf"])
            self.assertEqual(
                m_run.call_args_list[1].args[0],
                ["osascript", "-e", 'tell application "Finder" to activate'],
            )

        with mock.patch.object(server.subprocess, "run") as m_run:
            server._clipboard_set_files_macos(["/tmp/a.pdf", "/tmp/b \"quote\".pdf"])
            cmd = m_run.call_args.args[0]
            self.assertEqual(cmd[:5], ["osascript", "-l", "JavaScript", "-e", server._MACOS_COPY_FILES_JXA])
            self.assertEqual(cmd[5:], ["--", "/tmp/a.pdf", "/tmp/b \"quote\".pdf"])


if __name__ == "__main__":
    unittest.main()
