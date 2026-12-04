#!/usr/bin/env python3
"""Persistent NDJSON client for ``UAssetTool --serve``.

The C# tool can keep Mappings.usmap and its patched schemas loaded once and
serve many commands over stdin/stdout. One ``UAssetToolServer`` per DLL is
reused by the PAK builders; every command is a single JSON array line on
stdin and a single compact JSON line on stdout::

    {"ok": true, "stdout": "...", "error": null}

Anything the tool prints (banner, "Loading mappings...", command output) is
captured in ``stdout``. ``ok=False``, an ``Error:`` line, or a nonzero exit in
fallback mode raise ``RuntimeError`` — the same error-detection semantics the
builders had with one subprocess per command.

Older DLLs without --serve are supported through a subprocess fallback, so a
stale prebuilt binary cannot silently change build behaviour.
"""

import atexit
import glob
import json
import os
import shutil
import subprocess
from pathlib import Path


_SERVERS: dict[str, "UAssetToolServer"] = {}


def find_dotnet() -> str:
    """Locate a dotnet host, preferring PATH, then the local SDK install."""
    found = shutil.which("dotnet")
    if found:
        return found
    hits = sorted(glob.glob("/nix/store/*-dotnet-sdk-wrapped-*/bin/dotnet"))
    if hits:
        return hits[0]
    local = "/opt/data/dotnet10/dotnet"
    if os.path.isfile(local):
        return local
    raise RuntimeError("dotnet binary not found")


def _tool_env() -> dict[str, str]:
    env = os.environ.copy()
    # Nix glibc paths break the dotnet host (ICU), as in the original builders.
    env.pop("LD_LIBRARY_PATH", None)
    return env


class UAssetToolServer:
    """Long-lived UAssetTool process speaking one JSON line per command."""

    def __init__(self, dll: str | Path, dotnet: str | None = None):
        self.dll = Path(dll).resolve()
        if not self.dll.exists():
            raise FileNotFoundError(f"UAssetTool DLL not found: {self.dll}")
        self.cwd = self.dll.parent.parent.parent.parent
        self.dotnet = dotnet or find_dotnet()
        self.cmd = [self.dotnet, "--roll-forward", "Major", str(self.dll)]
        self.proc: subprocess.Popen | None = None
        self.supports_serve = False
        self.closed = False
        try:
            self.proc = subprocess.Popen(
                self.cmd + ["--serve"],
                cwd=str(self.cwd),
                env=_tool_env(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
            ready = self.proc.stdout.readline().strip()
            if ready == "READY":
                self.supports_serve = True
            else:
                # Old binary: banner on stdout instead of the READY handshake.
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                self.proc = None
        except (OSError, ValueError):
            self.proc = None
        atexit.register(self.close)

    def run(self, args: list[str], label: str = "UAssetTool") -> str:
        """Execute one command; return captured stdout or raise RuntimeError."""
        if self.closed:
            raise RuntimeError("UAssetToolServer is closed")
        if self.supports_serve and self.proc is not None:
            assert self.proc.stdin is not None and self.proc.stdout is not None
            try:
                self.proc.stdin.write(json.dumps(args) + "\n")
                self.proc.stdin.flush()
                line = self.proc.stdout.readline()
            except (BrokenPipeError, OSError) as exc:
                raise RuntimeError(f"{label} server died: {exc}") from exc
            if not line:
                raise RuntimeError(f"{label} server closed stdout (stderr: {self._stderr_tail()})")
            try:
                response = json.loads(line)
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"{label} returned invalid NDJSON: {line!r}") from exc
            stdout = response.get("stdout") or ""
            if not response.get("ok") or "\nError:" in ("\n" + stdout):
                detail = response.get("error") or stdout
                raise RuntimeError(
                    f"{label} reported an error (serve): {' '.join(args)}\n{detail}"
                )
            return stdout

        # Fallback for DLLs built before --serve existed.
        result = subprocess.run(
            self.cmd + list(args),
            cwd=str(self.cwd),
            env=_tool_env(),
            capture_output=True,
            text=True,
        )
        stdout = result.stdout or ""
        if result.returncode == 0 and "\nError:" in ("\n" + stdout):
            raise RuntimeError(
                f"{label} reported an error (exit 0): {' '.join(args)}\nSTDOUT:\n{stdout}"
            )
        if result.returncode != 0:
            raise RuntimeError(
                f"{label} failed ({result.returncode}): {' '.join(args)}\n"
                f"STDOUT:\n{stdout}\nSTDERR:\n{result.stderr}"
            )
        return stdout

    def _stderr_tail(self) -> str:
        if self.proc is None or self.proc.stderr is None:
            return ""
        try:
            return self.proc.stderr.read()[-500:]
        except (OSError, ValueError):
            return ""

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        if self.proc is not None:
            try:
                if self.proc.stdin:
                    self.proc.stdin.close()
                self.proc.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.kill()
            self.proc = None


def get_server(dll: str | Path) -> UAssetToolServer:
    """Return the one persistent server for a given DLL path."""
    key = str(Path(dll).resolve())
    server = _SERVERS.get(key)
    if server is None or server.closed:
        server = UAssetToolServer(key)
        _SERVERS[key] = server
    return server


def run_uassettool(dll: str | Path, args: list[str]) -> str:
    """Convenience wrapper used by the PAK build scripts."""
    return get_server(dll).run(args)


def close_all() -> None:
    for server in list(_SERVERS.values()):
        server.close()
    _SERVERS.clear()


atexit.register(close_all)
