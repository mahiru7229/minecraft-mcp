"""Centralized Minecraft Java 26.2-26.4.1 version profile registry and client JAR helpers."""

from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass
from pathlib import Path

FABRIC_LOADER_VERSION = "0.20.1"
FABRIC_INSTALLER_VERSION = "2.0.1"
DEFAULT_MC_VERSION = "26.4.1"


@dataclass(frozen=True, slots=True)
class MinecraftVersionProfile:
    """Authoritative version metadata for a supported Minecraft Java Edition release."""

    mc_version: str
    data_version: int
    pack_format: str
    pack_format_tuple: tuple[int, int]
    java_min: int
    fabric_loader: str
    fabric_installer: str
    fabric_api: str
    nbt_palette_lowercase: bool = False

    @property
    def fabric_server_jar_url(self) -> str:
        return (
            f"https://meta.fabricmc.net/v2/versions/loader/"
            f"{self.mc_version}/{self.fabric_loader}/{self.fabric_installer}/server/jar"
        )

    @property
    def fabric_api_jar_url(self) -> str:
        return (
            f"https://maven.fabricmc.net/net/fabricmc/fabric-api/fabric-api/"
            f"{self.fabric_api}/fabric-api-{self.fabric_api}.jar"
        )


SUPPORTED_MC_VERSIONS: dict[str, MinecraftVersionProfile] = {
    "26.2": MinecraftVersionProfile(
        mc_version="26.2",
        data_version=4903,
        pack_format="107.1",
        pack_format_tuple=(107, 1),
        java_min=25,
        fabric_loader=FABRIC_LOADER_VERSION,
        fabric_installer=FABRIC_INSTALLER_VERSION,
        fabric_api="0.161.2+26.2",
        nbt_palette_lowercase=False,
    ),
    "26.3": MinecraftVersionProfile(
        mc_version="26.3",
        data_version=5023,
        pack_format="121.0",
        pack_format_tuple=(121, 0),
        java_min=25,
        fabric_loader=FABRIC_LOADER_VERSION,
        fabric_installer=FABRIC_INSTALLER_VERSION,
        fabric_api="0.170.0+26.3",
        nbt_palette_lowercase=True,
    ),
    "26.4": MinecraftVersionProfile(
        mc_version="26.4",
        data_version=5136,
        pack_format="129.0",
        pack_format_tuple=(129, 0),
        java_min=25,
        fabric_loader=FABRIC_LOADER_VERSION,
        fabric_installer=FABRIC_INSTALLER_VERSION,
        fabric_api="0.169.4+26.4",
        nbt_palette_lowercase=True,
    ),
    "26.4.1": MinecraftVersionProfile(
        mc_version="26.4.1",
        data_version=5141,
        pack_format="129.0",
        pack_format_tuple=(129, 0),
        java_min=25,
        fabric_loader=FABRIC_LOADER_VERSION,
        fabric_installer=FABRIC_INSTALLER_VERSION,
        fabric_api="0.170.1+26.4.1",
        nbt_palette_lowercase=True,
    ),
}


def list_supported_versions() -> list[str]:
    """Return supported Minecraft version IDs in ascending release order."""
    return list(SUPPORTED_MC_VERSIONS.keys())


def get_version_profile(mc_version: str | None = None) -> MinecraftVersionProfile:
    """Resolve a MinecraftVersionProfile or raise ValueError for unsupported versions."""
    ver = DEFAULT_MC_VERSION if mc_version is None or not str(mc_version).strip() else str(mc_version).strip()
    if ver not in SUPPORTED_MC_VERSIONS:
        supported = ", ".join(list_supported_versions())
        raise ValueError(f"Unsupported Minecraft version {ver!r}. Supported versions: {supported}")
    return SUPPORTED_MC_VERSIONS[ver]


def resolve_client_jar_path(path: Path) -> Path:
    """Resolve either a .jar file path or a version directory to a concrete client JAR file."""
    resolved = path.expanduser().resolve()
    if resolved.is_file():
        return resolved
    if resolved.is_dir():
        exact = resolved / f"{resolved.name}.jar"
        if exact.is_file():
            return exact.resolve()
        jars = sorted(p for p in resolved.iterdir() if p.is_file() and p.suffix.lower() == ".jar")
        if len(jars) == 1:
            return jars[0].resolve()
        if len(jars) > 1:
            raise FileNotFoundError(f"Multiple JAR files found in {resolved}; pass the exact .jar path")
    raise FileNotFoundError(f"Minecraft client JAR not found at {resolved}")


def detect_version_from_jar(jar_path: Path) -> str | None:
    """Read version.json inside a Minecraft client JAR and return its id, or None if missing."""
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            if "version.json" not in zf.namelist():
                return None
            meta = json.loads(zf.read("version.json").decode("utf-8"))
            vid = meta.get("id")
            return str(vid).strip() if vid else None
    except Exception:
        return None
