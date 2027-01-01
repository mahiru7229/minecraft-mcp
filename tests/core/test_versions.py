"""Unit tests for centralized Minecraft 26.2-26.4.1 version profile registry."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from mcbuilder_core.versions import (
    DEFAULT_MC_VERSION,
    SUPPORTED_MC_VERSIONS,
    detect_version_from_jar,
    get_version_profile,
    list_supported_versions,
    resolve_client_jar_path,
)


def test_supported_mc_versions_profiles():
    assert DEFAULT_MC_VERSION == "26.4.1"
    assert list_supported_versions() == ["26.2", "26.3", "26.4", "26.4.1"]
    assert set(SUPPORTED_MC_VERSIONS.keys()) == {"26.2", "26.3", "26.4", "26.4.1"}

    p262 = get_version_profile("26.2")
    assert p262.data_version == 4903
    assert p262.pack_format == "107.1"
    assert p262.pack_format_tuple == (107, 1)
    assert p262.fabric_api == "0.161.2+26.2"
    assert p262.nbt_palette_lowercase is False
    assert "loader/26.2/0.20.1/2.0.1/server/jar" in p262.fabric_server_jar_url
    assert "fabric-api-0.161.2+26.2.jar" in p262.fabric_api_jar_url

    p263 = get_version_profile("26.3")
    assert p263.data_version == 5023
    assert p263.pack_format == "121.0"
    assert p263.fabric_api == "0.170.0+26.3"
    assert p263.nbt_palette_lowercase is True

    p264 = get_version_profile("26.4")
    assert p264.data_version == 5136
    assert p264.pack_format == "129.0"
    assert p264.fabric_api == "0.169.4+26.4"
    assert p264.nbt_palette_lowercase is True

    p2641 = get_version_profile("26.4.1")
    assert p2641.data_version == 5141
    assert p2641.pack_format == "129.0"
    assert p2641.pack_format_tuple == (129, 0)
    assert p2641.fabric_api == "0.170.1+26.4.1"
    assert p2641.nbt_palette_lowercase is True
    assert "loader/26.4.1/0.20.1/2.0.1/server/jar" in p2641.fabric_server_jar_url
    assert "fabric-api-0.170.1+26.4.1.jar" in p2641.fabric_api_jar_url

    assert get_version_profile(None) == p2641


def test_unsupported_version_raises_clear_error():
    with pytest.raises(ValueError, match="26.2.*26.4.1"):
        get_version_profile("1.20.1")


def test_resolve_client_jar_path_and_detect_version(tmp_path: Path):
    ver_dir = tmp_path / "26.4.1"
    ver_dir.mkdir()
    jar = ver_dir / "26.4.1.jar"
    with zipfile.ZipFile(jar, "w") as zf:
        zf.writestr("version.json", json.dumps({"id": "26.4.1", "world_version": 5141}))

    assert resolve_client_jar_path(jar) == jar.resolve()
    assert resolve_client_jar_path(ver_dir) == jar.resolve()
    assert detect_version_from_jar(jar) == "26.4.1"

    # Directory with single differently-named jar
    alt_dir = tmp_path / "alt"
    alt_dir.mkdir()
    alt_jar = alt_dir / "custom.jar"
    with zipfile.ZipFile(alt_jar, "w") as zf:
        zf.writestr("dummy.txt", "ok")
    assert resolve_client_jar_path(alt_dir) == alt_jar.resolve()
    assert detect_version_from_jar(alt_jar) is None

    # Missing path or empty dir
    with pytest.raises(FileNotFoundError):
        resolve_client_jar_path(tmp_path / "missing.jar")
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    with pytest.raises(FileNotFoundError):
        resolve_client_jar_path(empty_dir)
