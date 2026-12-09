"""Install an isolated, pinned Tsumugi runtime without changing the stable one."""
from collections.abc import Sequence
from pathlib import Path
import subprocess
import sys
import shutil
import os
import tempfile

TSUMUGI_REV = "f97690a37ee22d6bad0074bd0723cf6587758002"
SHEETSAGE_REV = "edb9e7562be134aac92d1eadf5bfe868453d9386"
BASE = Path(__file__).resolve().parent
MIN_GM_SOUNDFONT_BYTES = 1_000_000
_GM_SOUNDFONT_PRIORITY = (
    "musescore_general",
    "generaluser",
    "fluidr3",
    "timbres of heaven",
    "xgm",
    "general midi",
)
_NON_GM_HINT_WORDS = ("piano", "marimba", "harp", "mallets", "musicbox")


def runtime_paths():
    root = BASE / "tsumugi-piano-cover" / ".tsumugi" / f"enhanced-{TSUMUGI_REV[:7]}"
    return root, root / ".venv" / "Scripts" / "python.exe"


def find_fluidsynth_executable(search_roots: Sequence[Path] | None = None) -> Path | None:
    """Locate fluidsynth CLI without modifying system PATH."""
    candidates: list[Path] = []
    explicit = os.environ.get("TSUMUGI_FLUIDSYNTH_PATH", "").strip()
    if explicit:
        candidates.append(Path(explicit).expanduser())
    env_dir = os.environ.get("COVERSTUDIO_FLUIDSYNTH_DIR", "").strip()
    if env_dir:
        candidates.append(Path(env_dir).expanduser() / "fluidsynth.exe")
        candidates.append(Path(env_dir).expanduser() / "fluidsynth")
    on_path = shutil.which("fluidsynth")
    if on_path:
        candidates.append(Path(on_path))
    roots = tuple(search_roots) if search_roots is not None else (BASE, BASE.parent)
    for root in roots:
        candidates.extend(
            (
                root / "fluidsynth" / "bin" / "fluidsynth.exe",
                root / "fluidsynth" / "fluidsynth.exe",
            )
        )
    if search_roots is None:
        candidates.extend(
            (
                Path(r"C:\fluidsynth\bin\fluidsynth.exe"),
                Path(r"C:\Program Files\FluidSynth\bin\fluidsynth.exe"),
            )
        )
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def _gm_soundfont_rank(path: Path) -> int | None:
    name = path.name.lower()
    if not name.endswith((".sf2", ".sf3")):
        return None
    for index, token in enumerate(_GM_SOUNDFONT_PRIORITY):
        if token in name:
            return index
    if any(marker in name for marker in ("_gm", "-gm", " gm", "(gm)", "general")):
        if not any(word in name for word in _NON_GM_HINT_WORDS):
            return len(_GM_SOUNDFONT_PRIORITY)
    return None


def find_gm_soundfont(
    enhanced_dir: Path | None = None,
    search_dirs: Sequence[Path] | None = None,
) -> Path | None:
    """Locate a local full General MIDI SoundFont for Render & Compare defragmentation."""
    explicit = os.environ.get("TSUMUGI_SOUNDFONT_PATH", "").strip()
    if explicit:
        candidate = Path(explicit).expanduser()
        if candidate.is_file() and candidate.stat().st_size >= MIN_GM_SOUNDFONT_BYTES:
            return candidate.resolve()
        return None

    if enhanced_dir is not None:
        cached = Path(enhanced_dir) / "checkpoints" / "soundfonts" / "MuseScore_General.sf2"
        if cached.is_file() and cached.stat().st_size >= MIN_GM_SOUNDFONT_BYTES:
            return cached.resolve()

    folders: list[Path] = []
    if search_dirs is not None:
        folders.extend(Path(d) for d in search_dirs)
    else:
        env_dirs = os.environ.get("COVERSTUDIO_SOUNDFONT_DIR", "").strip()
        if env_dirs:
            folders.extend(Path(part.strip()).expanduser() for part in env_dirs.split(os.pathsep) if part.strip())
        for base in (BASE, BASE.parent):
            for name in ("SoundFonts", "soundfonts", "sf2"):
                folders.append(base / name)

    ranked: list[tuple[int, int, Path]] = []
    seen: set[str] = set()
    for folder in folders:
        if not folder.is_dir():
            continue
        for item in sorted(folder.iterdir()):
            if not item.is_file():
                continue
            key = str(item.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            size = item.stat().st_size
            if size < MIN_GM_SOUNDFONT_BYTES:
                continue
            rank = _gm_soundfont_rank(item)
            if rank is not None:
                ranked.append((rank, size, item.resolve()))
    if not ranked:
        return None
    ranked.sort(key=lambda entry: (entry[0], entry[1]))
    return ranked[0][2]


def seed_checkpoints(stable: Path, enhanced: Path) -> int:
    """Copy unchanged upstream weights atomically; never modify stable weights."""
    copied = 0
    for folder in ("checkpoints", "beat_chord_checkpoints"):
        for source in (stable / folder).glob("**/*.pth"):
            if not source.is_file() or source.stat().st_size == 0:
                continue
            destination = enhanced / source.relative_to(stable)
            if destination.is_file() and destination.stat().st_size > 0:
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(dir=destination.parent, suffix=".tmp")
            os.close(fd)
            try:
                shutil.copy2(source, temporary)
                os.replace(temporary, destination)
            finally:
                Path(temporary).unlink(missing_ok=True)
            copied += 1
    return copied


def install_enhanced():
    from windows_cover_studio import get_uv, check_pytorch

    root, python = runtime_paths()
    root.mkdir(parents=True, exist_ok=True)

    def run(*args):
        subprocess.run([str(arg) for arg in args], cwd=root, check=True)

    if not (root / ".git").exists():
        run("git", "init")
        run("git", "remote", "add", "origin", "https://github.com/anime-song/tsumugi.git")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True)
    if head.returncode == 0 and head.stdout.strip() != TSUMUGI_REV:
        raise RuntimeError(f"增强目录已有不同版本，请检查：{root}")
    if head.returncode != 0:
        run("git", "fetch", "--depth", "1", "origin", TSUMUGI_REV)
        run("git", "checkout", "--detach", "FETCH_HEAD")

    # Match the existing Windows CUDA adaptations, but pin SheetSage and resolve
    # a separate lock/environment. Never run sync in the stable checkout.
    stable = BASE / "tsumugi-piano-cover" / ".tsumugi" / "tsumugi"
    print(f"复用本地模型：{seed_checkpoints(stable, root)} 个文件", flush=True)
    project = (stable / "pyproject.toml").read_text(encoding="utf-8")
    import re
    project, count = re.subn(
        r'(?m)^sheetsage2-refined\s*=\s*\{[^\n]*\}',
        'sheetsage2-refined = { git = "https://github.com/anime-song/SheetSage2-Refined", rev = "' + SHEETSAGE_REV + '" }',
        project,
    )
    if count != 1:
        raise RuntimeError("无法识别本地 SheetSage 依赖配置，未修改稳定环境。")
    project = re.sub(r'(?m)^requires-python\s*=.*$', 'requires-python = ">=3.12,<3.13"', project)
    project = project.replace('[tool.uv]\n', '[tool.uv]\nenvironments = ["sys_platform == \'win32\'"]\n')
    (root / "pyproject.toml").write_text(project, encoding="utf-8")
    ready = root / ".coverstudio-ready"
    ready.unlink(missing_ok=True)
    run(get_uv(), "sync", "--default-index", "https://pypi.org/simple", "--extra", "stem", "--extra", "sheetsage", "--python", sys.executable)
    run(python, "-c", "from instrument_agnostic_amt.cli import infer_stem; "
        "from sheetsage2_refined.melody import HeadMelody; "
        "import inspect; assert 'vocal_melody_source' in inspect.signature(infer_stem.run_stem_separated_transcription).parameters")
    if not check_pytorch(python, "增强转录"):
        raise RuntimeError("增强环境 CUDA 自检失败；稳定环境未改变。")
    ready.write_text(f"tsumugi={TSUMUGI_REV}\nsheetsage={SHEETSAGE_REV}\n", encoding="utf-8")
    print("增强环境安装完成，使用 10_start_enhanced.bat；普通启动仍使用稳定环境。")


if __name__ == "__main__":
    install_enhanced()
