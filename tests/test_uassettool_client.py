"""Tests for the UAssetTool NDJSON serve client."""

import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from uassettool_client import UAssetToolServer, get_server  # noqa: E402


def fake_process(responses):
    proc = MagicMock()
    proc.stdout = io.StringIO("".join(line + "\n" for line in responses))
    proc.stdin = MagicMock()
    proc.stderr = io.StringIO("")
    proc.wait.return_value = 0
    return proc


class TestUAssetToolServer(unittest.TestCase):
    def setUp(self):
        self.dll = Path("/tmp/fake/UAssetTool.dll")
        self.patcher_exists = patch("uassettool_client.Path.exists", return_value=True)
        self.patcher_find = patch("uassettool_client.find_dotnet", return_value="dotnet")
        self.patcher_exists.start()
        self.patcher_find.start()
        self.addCleanup(self.patcher_exists.stop)
        self.addCleanup(self.patcher_find.stop)

    def test_serve_protocol(self):
        response = json.dumps({"ok": True, "stdout": "Set Foo.StaticMesh", "error": None})
        proc = fake_process(["READY", response])
        with patch("uassettool_client.subprocess.Popen", return_value=proc):
            server = UAssetToolServer(self.dll)
            out = server.run(["--set-static-mesh", "A.uasset", "Foo", "P", "M"])
        self.assertTrue(server.supports_serve)
        self.assertEqual(out, "Set Foo.StaticMesh")
        written = proc.stdin.write.call_args[0][0]
        self.assertEqual(json.loads(written),
                         ["--set-static-mesh", "A.uasset", "Foo", "P", "M"])
        proc.stdin.flush.assert_called_once()
        server.close()

    def test_ok_false_raises(self):
        response = json.dumps({"ok": False, "stdout": "", "error": "ArgumentException: bad"})
        proc = fake_process(["READY", response])
        with patch("uassettool_client.subprocess.Popen", return_value=proc):
            server = UAssetToolServer(self.dll)
            with self.assertRaisesRegex(RuntimeError, "ArgumentException: bad"):
                server.run(["--bogus"])
        server.close()

    def test_error_line_in_stdout_raises(self):
        response = json.dumps({"ok": True, "stdout": "Loading template\nError: missing", "error": None})
        proc = fake_process(["READY", response])
        with patch("uassettool_client.subprocess.Popen", return_value=proc):
            server = UAssetToolServer(self.dll)
            with self.assertRaisesRegex(RuntimeError, "Error: missing"):
                server.run(["--add-rows", "cfg.json"])
        server.close()

    def test_fallback_for_old_dll(self):
        proc = fake_process([])
        proc.terminate.assert_not_called()
        result = MagicMock(returncode=0, stdout="legacy output", stderr="")
        with patch("uassettool_client.subprocess.Popen", return_value=proc), \
             patch("uassettool_client.subprocess.run", return_value=result) as mock_run:
            server = UAssetToolServer(self.dll)
            out = server.run(["--dump", "A.uasset"])
        self.assertFalse(server.supports_serve)
        self.assertEqual(out, "legacy output")
        self.assertIn("--dump", mock_run.call_args[0][0])
        proc.terminate.assert_called_once()

    def test_get_server_caches_per_dll(self):
        with patch("uassettool_client.UAssetToolServer") as ctor:
            ctor.return_value.closed = False
            a = get_server(self.dll)
            b = get_server(str(self.dll))
        self.assertIs(a, b)
        ctor.assert_called_once()


if __name__ == "__main__":
    unittest.main()
