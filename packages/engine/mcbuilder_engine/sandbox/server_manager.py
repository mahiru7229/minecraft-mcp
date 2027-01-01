"""Self-managed headless Fabric 26.2-26.4.1 Dedicated Server lifecycle manager.

Downloads Fabric server launcher + Fabric API strictly at runtime into gitignored
.runtime/sandbox/mc-<version>/ so zero Mojang/Fabric JARs are ever committed to the repository.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Any, TextIO

import httpx

_LOAD_ERR_MARKERS = (
    "couldn't parse",
    "failed to parse",
    "parsing error loading",
    "parsing error",
    "error loading",
    "unable to load",
    "failed to load function",
    "failed to load datapacks",
    "unknown registry",
    "not a json",
    "malformedjsonexception",
    "jsonsyntaxexception",
    "jsonparseexception",
    "missed input",
    "no key ",
)
_LOG_LINE_RE = re.compile(r"^\[[^\]]+\]\s+\[[^/]+/(ERROR|WARN)\]:\s*(.*)$")
_RESOURCE_RE = re.compile(r"([a-z0-9_.\-]+:[a-z0-9_./\-]+|data/[a-z0-9_./\-]+\.json|file/[a-z0-9_./\-]+)")
_REG_HEADER_RE = re.compile(r"^>\s*Errors in registry\s+([a-z0-9_.\-:]+):")
_ELEM_HEADER_RE = re.compile(r"^>>\s*Errors in element\s+([a-z0-9_.\-:]+):")
_PACK_RE = re.compile(r"\bfrom pack\s+(file/[a-z0-9_./\-]+|[a-z0-9_./\-]+)")


def parse_datapack_load_errors(log_text: str) -> list[dict[str, Any]]:
    """Extract structured JSON/codec/function errors and resource paths from MC 26.2-26.4.1 server logs."""
    lines = log_text.splitlines()
    errors: list[dict[str, Any]] = []
    i = 0
    while i < len(lines):
        raw = lines[i]
        m = _LOG_LINE_RE.match(raw)
        if m:
            severity, body = m.group(1), m.group(2).strip()
            low = body.lower()
            if "registry loading errors" in low:
                current_registry: str | None = None
                current_element: str | None = None
                current_pack: str | None = None
                current_details: list[str] = []
                elem_line = i + 1

                def _flush_elem() -> None:
                    nonlocal current_element, current_pack, current_details
                    if current_element is not None or current_details:
                        msg = " | ".join(current_details) if current_details else body
                        entry: dict[str, Any] = {
                            "severity": severity,
                            "file": current_element or current_registry,
                            "message": msg,
                            "line": elem_line,
                        }
                        if current_registry:
                            entry["registry"] = current_registry
                        if current_pack:
                            entry["pack"] = current_pack
                        errors.append(entry)
                    current_element = None
                    current_pack = None
                    current_details = []

                j = i + 1
                while j < len(lines) and not lines[j].startswith("["):
                    sub = lines[j].strip()
                    if not sub or sub.startswith("at ") or sub.startswith("... "):
                        j += 1
                        continue
                    reg_m = _REG_HEADER_RE.match(sub)
                    if reg_m:
                        _flush_elem()
                        current_registry = reg_m.group(1)
                        j += 1
                        continue
                    elem_m = _ELEM_HEADER_RE.match(sub)
                    if elem_m:
                        _flush_elem()
                        current_element = elem_m.group(1)
                        elem_line = j + 1
                        j += 1
                        continue
                    pm = _PACK_RE.search(sub)
                    if pm and current_pack is None:
                        current_pack = pm.group(1)
                    if len(current_details) < 4:
                        current_details.append(sub)
                    j += 1
                _flush_elem()
                i = j
                continue

            if any(marker in low for marker in _LOAD_ERR_MARKERS):
                detail_lines = [body]
                j = i + 1
                while j < len(lines) and not lines[j].startswith("["):
                    sub = lines[j].strip()
                    if not sub or sub.startswith("at ") or sub.startswith("... "):
                        j += 1
                        continue
                    detail_lines.append(sub)
                    j += 1
                    if len(detail_lines) >= 4:
                        break
                full_msg = " | ".join(detail_lines)
                rm = _RESOURCE_RE.search(full_msg)
                errors.append(
                    {
                        "severity": severity,
                        "file": rm.group(1) if rm else None,
                        "message": full_msg,
                        "line": i + 1,
                    }
                )
                i = j
                continue
        i += 1
    return errors

from mcbuilder_core.versions import (
    DEFAULT_MC_VERSION,
    FABRIC_INSTALLER_VERSION,
    FABRIC_LOADER_VERSION,
    get_version_profile,
)
from mcbuilder_engine.sandbox.fabric_adapter import FabricWorldAdapter


def _pick_free_port(preferred: int) -> int:
    """Return preferred loopback port if free, otherwise ask the OS for an ephemeral port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])

MC_VERSION = DEFAULT_MC_VERSION
FABRIC_API_VERSION = get_version_profile(DEFAULT_MC_VERSION).fabric_api
FABRIC_SERVER_JAR_URL = get_version_profile(DEFAULT_MC_VERSION).fabric_server_jar_url
FABRIC_API_JAR_URL = get_version_profile(DEFAULT_MC_VERSION).fabric_api_jar_url


class SandboxServerManager:
    """Manages a single sequential headless Fabric 26.2-26.4.1 test server JVM."""

    def __init__(
        self,
        runtime_dir: Path,
        bridge_jar: Path,
        port: int = 18765,
        mc_port: int = 25575,
        memory: str = "2G",
        seed: int = 4209,
        level_type: str = "minecraft:normal",
        java_bin: str = "java",
        mc_version: str = DEFAULT_MC_VERSION,
    ) -> None:
        self.profile = get_version_profile(mc_version)
        self.mc_version = self.profile.mc_version
        self.runtime_dir = runtime_dir.resolve()
        self.server_dir = (self.runtime_dir / f"mc-{self.mc_version}").resolve()
        self.bridge_jar = bridge_jar.resolve()
        self.port = _pick_free_port(port)
        self.mc_port = _pick_free_port(mc_port)
        self.memory = memory
        self.seed = seed
        self.level_type = level_type
        self.java_bin = java_bin or "java"
        self.token = secrets.token_hex(24)
        self._proc: subprocess.Popen[str] | None = None
        self._log_file: TextIO | None = None
        self.adapter = FabricWorldAdapter(host="127.0.0.1", port=self.port, token=self.token)

    @property
    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def bootstrap(self, force_download: bool = False) -> None:
        """Prepare .runtime/sandbox/mc-<version>/ with Fabric launcher, Fabric API, and bridge mod."""
        self.server_dir.mkdir(parents=True, exist_ok=True)
        mods_dir = self.server_dir / "mods"
        mods_dir.mkdir(exist_ok=True)

        launcher_jar = self.server_dir / "fabric-server-launch.jar"
        if force_download or not launcher_jar.is_file():
            self._download(self.profile.fabric_server_jar_url, launcher_jar)

        expected_api_name = f"fabric-api-{self.profile.fabric_api}.jar"
        for old_api in mods_dir.glob("fabric-api-*.jar"):
            if old_api.name != expected_api_name:
                old_api.unlink()

        api_jar = mods_dir / expected_api_name
        if force_download or not api_jar.is_file():
            self._download(self.profile.fabric_api_jar_url, api_jar)

        if not self.bridge_jar.is_file():
            raise FileNotFoundError(f"Built bridge mod jar not found: {self.bridge_jar}")
        dest_bridge = mods_dir / self.bridge_jar.name
        if self.bridge_jar.resolve() != dest_bridge.resolve():
            shutil.copy2(self.bridge_jar, dest_bridge)

        (self.server_dir / "eula.txt").write_text("eula=true\n", encoding="utf-8")
        self._write_server_properties()

    def _write_server_properties(self) -> None:
        props = "\n".join(
            [
                f"server-port={self.mc_port}",
                "server-ip=127.0.0.1",
                "online-mode=false",
                "enable-command-block=true",
                "allow-flight=true",
                "max-players=2",
                "view-distance=6",
                "simulation-distance=4",
                "spawn-protection=0",
                "sync-chunk-writes=false",
                "level-name=world",
                f"level-seed={self.seed}",
                f"level-type={self.level_type}",
                "gamemode=creative",
                "difficulty=normal",
            ]
        ) + "\n"
        (self.server_dir / "server.properties").write_text(props, encoding="utf-8")

    def install_datapack(self, pack_dir: Path, world_name: str = "world") -> Path:
        dest_root = self.server_dir / world_name / "datapacks"
        dest_root.mkdir(parents=True, exist_ok=True)
        dest = dest_root / pack_dir.name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(pack_dir, dest)
        return dest

    def start(self, wait_seconds: int = 180) -> None:
        if self.is_running:
            return
        self.bootstrap()
        env = os.environ.copy()
        env["MCBUILDER_BRIDGE_PORT"] = str(self.port)
        env["MCBUILDER_BRIDGE_TOKEN"] = self.token
        env["MCBUILDER_ALLOW_CHUNK_GEN"] = "true"

        log_path = self.server_dir / "server-stdout.log"
        if self._log_file is not None:
            try:
                self._log_file.close()
            except Exception:
                pass
        self._log_file = open(log_path, "w", encoding="utf-8")
        self._proc = subprocess.Popen(
            [self.java_bin, f"-Xmx{self.memory}", "-jar", "fabric-server-launch.jar", "nogui"],
            cwd=str(self.server_dir),
            env=env,
            stdin=subprocess.PIPE,
            stdout=self._log_file,
            stderr=subprocess.STDOUT,
            text=True,
        )

        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            if not self.is_running:
                load_errors = self.extract_datapack_load_errors()
                err_summary = ""
                if load_errors:
                    formatted = "\n".join(
                        f"- [{e.get('registry') or 'datapack'}] {e.get('file')}: {e.get('message')}"
                        for e in load_errors[:20]
                    )
                    err_summary = f"\nParsed datapack load errors:\n{formatted}\n"
                log_tail = log_path.read_text(encoding="utf-8", errors="replace")[-3000:]
                raise RuntimeError(f"Fabric {self.mc_version} server exited prematurely:{err_summary}\n{log_tail}")
            try:
                res = self.adapter.health()
                if res.get("ok"):
                    return
            except Exception:
                time.sleep(1.5)
        self.stop()
        log_tail = log_path.read_text(encoding="utf-8", errors="replace")[-3000:]
        raise TimeoutError(f"Fabric {self.mc_version} bridge did not become healthy within {wait_seconds}s:\n{log_tail}")

    def extract_datapack_load_errors(self) -> list[dict[str, Any]]:
        """Read server-stdout.log and extract structured JSON/codec/function load errors."""
        log_path = self.server_dir / "server-stdout.log"
        if not log_path.is_file():
            return []
        return parse_datapack_load_errors(log_path.read_text(encoding="utf-8", errors="replace"))

    def stop(self, timeout: int = 30) -> None:
        if self._proc is not None:
            if self._proc.poll() is None:
                try:
                    if self._proc.stdin:
                        self._proc.stdin.write("stop\n")
                        self._proc.stdin.flush()
                    self._proc.wait(timeout=timeout)
                except Exception:
                    self._proc.kill()
                    self._proc.wait(timeout=10)
            self._proc = None
        if self._log_file is not None:
            try:
                self._log_file.close()
            except Exception:
                pass
            self._log_file = None

    def restart(
        self,
        new_seed: int | None = None,
        level_type: str | None = None,
        wipe_world: bool = False,
        datapack_paths: list[Path] | None = None,
    ) -> None:
        self.stop()
        if new_seed is not None:
            self.seed = new_seed
        if level_type is not None:
            self.level_type = level_type
        if wipe_world:
            wdir = self.server_dir / "world"
            if wdir.exists():
                shutil.rmtree(wdir)
        for dp in datapack_paths or []:
            self.install_datapack(dp)
        self._write_server_properties()
        self.start()

    @staticmethod
    def _download(url: str, dest: Path) -> None:
        with httpx.Client(follow_redirects=True, timeout=180.0) as client:
            with client.stream("GET", url) as resp:
                resp.raise_for_status()
                with open(dest, "wb") as f:
                    for chunk in resp.iter_bytes(chunk_size=65536):
                        f.write(chunk)
