"""Discovery and installation of the optional, isolated Dettato backend."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# kobimusic/dettato v2.0.1. No upstream files or model weights are bundled.
COMMIT = "097b0bd3061ff367e36d4f9a1b9970aa0a62ae1a"
FILES = ("config.json", "model.safetensors")
REVISIONS = {
    "dettato": "a0d1e354d282c4ed458b83b287065587979b053e",
    "dettato-evidence": "5633f28ee330a48bc31bdd3f9f98bb1a71206141",
    "dettato-grouper": "5a94cea2329f53228d7bcf1fd6a9f8d9778cc75b",
    "dettato-drums": "97801f2328e32e4c87b12586aa81121f62cacacb",
}
SHA256 = {
    "dettato": (
        "d56621d0485d9372c96a5a49279217bed7848b3a6c0290af44caf9f63facb0ff",
        "696d22c5341c6e3df1bdb5670cb7945b65aa36f06811dfa5dfe73dc06cd53be5",
    ),
    "dettato-drums": (
        "99e1e546a015c9527cde1e58d52e0a6f00ba41f375c685604abd54dd4a0b61e2",
        "fbdf6243f721dc2e445270671a9361104028d331b6b9d4641ce24102cdef9613",
    ),
    "dettato-evidence": (
        "5052292c6442556ffc86a849842b227f8a78a31580caa69b63057b2462c769cd",
        "25f06767a6ad72a9d409701b11ae500bd54622b3d7ddde8dd51152a148a3833a",
    ),
    "dettato-grouper": (
        "025e37426753b3b6b648d905d004bad94d4bce49f81511d7125fc37dd468e667",
        "4d46f18dc59201d4392b5ee31a3e0640ea89268cf1fa7b8b087dcd910193e07c",
    ),
}


def interpreter(root: Path) -> Path:
    return root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ready(root: Path) -> bool:
    return interpreter(root).is_file() and all(
        (root / "weights" / stage / name).is_file() for stage in SHA256 for name in FILES
    )


def locate(base: Path) -> Path:
    override = os.getenv("DETTATO_DIR")
    if override:
        return Path(override).expanduser().resolve()
    sibling = base.parent / "Dettato"
    return sibling if ready(sibling) else base / ".dettato"


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch_weights(root: Path) -> None:
    from huggingface_hub import hf_hub_download

    for stage, hashes in SHA256.items():
        directory = root / "weights" / stage
        directory.mkdir(parents=True, exist_ok=True)
        for name, expected in zip(FILES, hashes):
            dest = directory / name
            if dest.is_file() and digest(dest) == expected:
                continue
            print(f"Downloading {stage}/{name}", flush=True)
            cached = hf_hub_download("kobimusic/" + stage, name, revision=REVISIONS[stage])
            with tempfile.TemporaryDirectory(dir=directory) as tmp:
                candidate = Path(tmp) / name
                shutil.copyfile(cached, candidate)
                if digest(candidate) != expected:
                    raise RuntimeError(f"Checksum mismatch: {stage}/{name}")
                candidate.replace(dest)


def verify(root: Path) -> None:
    env = {**os.environ, "DETTATO_WEIGHTS": str(root / "weights")}
    env.pop("PYTHONPATH", None)
    subprocess.run([
        str(interpreter(root)), "-X", "utf8", "-c",
        "import dettato; dettato.Dettato.from_pretrained('cpu'); print('Dettato', dettato.__version__)",
    ], cwd=root, env=env, check=True)


def install(base: Path, get_uv) -> None:
    root = locate(base)
    print(f"Dettato: {root}", flush=True)
    if root != base / ".dettato":
        if not ready(root):
            raise RuntimeError("DETTATO_DIR 下缺少 .venv 或 weights。取消该变量后可自动安装到 .dettato。")
        verify(root)
        return
    root.mkdir(exist_ok=True)
    python = interpreter(root)
    uv = str(get_uv())
    if not python.is_file():
        subprocess.run([uv, "venv", "--python", sys.executable, str(root / ".venv")], check=True)
    subprocess.run([
        uv, "pip", "install", "--python", str(python),
        "--default-index", "https://pypi.org/simple", "--index", "https://download.pytorch.org/whl/cu126",
        "torch==2.11.0+cu126", f"dettato @ git+https://github.com/kobimusic/dettato.git@{COMMIT}",
    ], check=True)
    subprocess.run([str(python), "-X", "utf8", str(Path(__file__).resolve()), str(root)], check=True)
    verify(root)


if __name__ == "__main__":
    fetch_weights(Path(sys.argv[1]))
