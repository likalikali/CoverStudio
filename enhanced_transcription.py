"""Install an isolated, pinned Tsumugi runtime without changing the stable one."""
from pathlib import Path
import subprocess
import sys
import shutil
import os
import tempfile

TSUMUGI_REV = "f97690a37ee22d6bad0074bd0723cf6587758002"
SHEETSAGE_REV = "edb9e7562be134aac92d1eadf5bfe868453d9386"
BASE = Path(__file__).resolve().parent


def runtime_paths():
    root = BASE / "tsumugi-piano-cover" / ".tsumugi" / f"enhanced-{TSUMUGI_REV[:7]}"
    return root, root / ".venv" / "Scripts" / "python.exe"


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
