from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from cover_studio import dettato_runtime as runtime


def populate(root):
    python = runtime.interpreter(root)
    python.parent.mkdir(parents=True)
    python.touch()
    for stage in runtime.SHA256:
        for filename in runtime.FILES:
            path = root / "weights" / stage / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"test")


def test_discovery_and_external_install(tmp_path, monkeypatch):
    monkeypatch.delenv("DETTATO_DIR", raising=False)
    base = tmp_path / "CoverStudio"
    sibling = tmp_path / "Dettato"
    managed = base / ".dettato"
    populate(managed)
    assert runtime.locate(base) == managed
    populate(sibling)
    assert runtime.locate(base) == sibling
    checked = []
    monkeypatch.setattr(runtime, "verify", checked.append)
    runtime.install(base, lambda: pytest.fail("unexpected package install"))
    assert checked == [sibling]
    override = tmp_path / "external"
    monkeypatch.setenv("DETTATO_DIR", str(override))
    assert runtime.locate(base) == override
    with pytest.raises(RuntimeError, match="DETTATO_DIR"):
        runtime.install(base, lambda: pytest.fail("unexpected package install"))
    assert not override.exists()


def test_bad_download_does_not_replace_file(tmp_path, monkeypatch):
    assert runtime.SHA256.keys() == runtime.REVISIONS.keys()
    populate(tmp_path)
    path = tmp_path / "weights" / "dettato" / "config.json"
    bad = tmp_path / "bad"
    bad.write_bytes(b"corrupt")
    def download(repo, name, revision):
        assert revision == runtime.REVISIONS["dettato"]
        return bad

    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(hf_hub_download=download))
    with pytest.raises(RuntimeError, match="Checksum mismatch"):
        runtime.fetch_weights(tmp_path)
    assert path.read_bytes() == b"test"
