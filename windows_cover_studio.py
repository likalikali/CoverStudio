# -*- coding: utf-8 -*-
"""Windows 10/11 (CUDA 12.6 / >=6GB VRAM): unified CoverStudio installer and launcher.

Usage:
  start.bat                                         (auto best profile on GPU)
  start.bat install                                 (install environment + FFmpeg Shared)
  start.bat install-dettato                         (optional isolated Dettato backend)
  start.bat install-enhanced                        (install isolated enhanced transcription runtime)
  start.bat check                                   (diagnose GPU / CUDA / FFmpeg / SoundFont)
  start.bat --profile stable|vocals|vocals+defrag   (override transcription profile)
  start.bat --mode gpu|transcribe-cpu --batch 1..4  (override device or window batch size)

This is a thin installer/launcher. Model inference is performed by the upstream
anime-song/tsumugi-piano-cover and anime-song/tsumugi projects, not by this file.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import socket
import subprocess
import sys
import sysconfig
import tempfile
import time
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
COVER = BASE / "tsumugi-piano-cover"
TSUMUGI = COVER / ".tsumugi" / "tsumugi"
COVER_PY = COVER / ".venv" / "Scripts" / "python.exe"
TSUMUGI_PY = TSUMUGI / ".venv" / "Scripts" / "python.exe"
FFMPEG_LOCAL_BIN = COVER / ".tsumugi" / "ffmpeg-shared" / "bin"
DATA = BASE / "data" / "projects"
LOGS = BASE / "logs"
PORT = 8100

FFMPEG_SHARED_URL = (
    "https://github.com/GyanD/codexffmpeg/releases/download/7.1.1/"
    "ffmpeg-7.1.1-full_build-shared.zip"
)
FFMPEG_SHARED_SHA256 = "9f28727e8b472a04c1d2e520aaa425dca82721b995139b35710091130ea6e699"


def say(message: str) -> None:
    print(message, flush=True)


def check_system() -> None:
    if os.name != "nt":
        raise RuntimeError("此启动包只支持原生 Windows 10/11，不能直接在 Colab、Linux、WSL 里运行。")
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError("请安装 Python 3.12 (64 位)，用 'py -3.12 windows_cover_studio.py ...' 运行。")
    if sys.maxsize <= 2**32:
        raise RuntimeError("需要 64 位 Python 3.12。")


def call(cmd: list[str | os.PathLike[str]], *, cwd: Path | None = None) -> None:
    pretty = subprocess.list2cmdline([str(x) for x in cmd])
    say(f"\n▶ {pretty}")
    proc = subprocess.run([str(x) for x in cmd], cwd=cwd, check=False)
    if proc.returncode:
        raise RuntimeError(f"命令失败 (退出码 {proc.returncode}): {pretty}")


def capture(cmd: list[str | os.PathLike[str]], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(x) for x in cmd], cwd=cwd, text=True, encoding="utf-8",
                          errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          check=False)


def nvidia_report() -> bool:
    exe = shutil.which("nvidia-smi")
    if not exe:
        say("⚠ 没找到 nvidia-smi：请检查 NVIDIA 显卡驱动和 PATH。")
        return False
    result = capture([exe, "--query-gpu=name,driver_version,memory.total,memory.free",
                      "--format=csv,noheader,nounits"])
    if result.returncode:
        say("⚠ nvidia-smi 无法读取显卡信息：" + result.stdout[-800:])
        return False
    say("检测到 NVIDIA GPU (名称, 驱动版本, 显存总量MiB, 剩余MiB)：\n" + result.stdout.strip())
    line = result.stdout.strip().splitlines()[0]
    fields = [x.strip() for x in line.split(",")]
    if len(fields) > 1:
        try:
            version = tuple(int(part) for part in fields[1].split(".")[:2])
            if version < (560, 76):
                say("⚠ 该驱动较旧：本安装包采用 CUDA 12.6 PyTorch，Windows 建议 NVIDIA 560.76 或更新。")
            else:
                say("✓ 驱动满足 CUDA 12.6 版 PyTorch 的常规版本要求；无需单独安装 CUDA Toolkit。")
        except ValueError:
            pass
    return True


def find_uv() -> Path | None:
    candidates = [shutil.which("uv"),
                  str(Path(sysconfig.get_path("scripts")) / "uv.exe"),
                  str(Path(sys.executable).parent / "Scripts" / "uv.exe")]
    for value in candidates:
        if value and Path(value).is_file():
            return Path(value)
    return None


def get_uv() -> Path:
    uv = find_uv()
    if uv:
        return uv
    say("安装 uv 包管理器……")
    call([sys.executable, "-m", "pip", "install", "--upgrade", "uv"])
    uv = find_uv()
    if uv is None:
        raise RuntimeError("已尝试安装 uv，但找不到 uv.exe。请用 'py -3.12 -m pip install uv' 后重试。")
    return uv


def ensure_clone(url: str, folder: Path) -> None:
    if (folder / ".git").is_dir() or (folder / "pyproject.toml").is_file():
        say(f"✓ 已有仓库：{folder}（为避免破坏本地文件，本脚本不会自动 git pull）")
        return
    if folder.exists():
        raise RuntimeError(f"路径已存在但不是 Git 仓库：{folder}。请检查目录后重试。")
    folder.parent.mkdir(parents=True, exist_ok=True)
    call(["git", "clone", "--depth", "1", url, str(folder)])


def patch_cuda_126_sources() -> None:
    """Make both upstream projects use official PyTorch CUDA 12.6 wheels.

    nvidia-smi's 'CUDA Version: 12.9' is the driver's supported runtime API;
    it does not require a wheel with the same minor number.
    """
    requirements = COVER / "requirements.txt"
    project = TSUMUGI / "pyproject.toml"
    if not requirements.is_file() or not project.is_file():
        raise RuntimeError("缺少上游依赖配置，无法应用 CUDA 12.6 兼容补丁。")

    source = requirements.read_text(encoding="utf-8")
    if "torch==2.13.0+cu130" in source and "https://download.pytorch.org/whl/cu130" in source:
        fixed = source.replace("torch==2.13.0+cu130", "torch==2.13.0+cu126")
        fixed = fixed.replace("https://download.pytorch.org/whl/cu130", "https://download.pytorch.org/whl/cu126")
        requirements.write_text(fixed, encoding="utf-8")
        say("✓ Cover Studio requirements.txt：torch 2.13.0+cu126")
    elif "torch==2.13.0+cu126" in source and "https://download.pytorch.org/whl/cu126" in source:
        say("✓ Cover Studio 已设置 CUDA 12.6")
    else:
        raise RuntimeError("Cover Studio 上游依赖发生变化，无法安全替换 CUDA 版本，请查看 requirements.txt。")

    source = project.read_text(encoding="utf-8")
    if "pytorch-cu130" in source and "https://download.pytorch.org/whl/cu130" in source:
        fixed = source.replace("pytorch-cu130", "pytorch-cu126")
        fixed = fixed.replace("https://download.pytorch.org/whl/cu130", "https://download.pytorch.org/whl/cu126")
        project.write_text(fixed, encoding="utf-8")
        say("✓ tsumugi pyproject.toml：torch / torchaudio 使用 cu126 索引")
    elif "pytorch-cu126" in source and "https://download.pytorch.org/whl/cu126" in source:
        say("✓ tsumugi 已设置 CUDA 12.6")
    else:
        raise RuntimeError("tsumugi 上游依赖发生变化，无法安全替换 CUDA 版本，请查看 pyproject.toml。")

    say("注意：tsumugi 的 uv.lock 原来锁定 cu130；下一步 uv sync 会重新解析并更新本地锁文件。")


def get_window_batch_size() -> int:
    """Read the local performance profile; default safely to batch=1."""
    config = BASE / ".cover_batch_size"
    if not config.exists():
        return 1
    try:
        value = int(config.read_text(encoding="ascii").strip())
        if value not in (1, 2, 3, 4):
            raise ValueError(f"unsupported batch size: {value}")
        return value
    except (ValueError, OSError) as e:
        say(f"⚠ 性能配置无效（{e}），为安全起见使用 batch=1。")
        return 1


def is_shared_ffmpeg(path: Path) -> bool:
    """Require a complete FFmpeg shared installation, not scrcpy's partial DLLs."""
    try:
        return (path.is_dir()
                and (path / "ffmpeg.exe").is_file()
                and (path / "ffprobe.exe").is_file()
                and all(any(path.glob(pattern)) for pattern in
                        ("avcodec-*.dll", "avformat-*.dll", "avutil-*.dll",
                         "swresample-*.dll", "swscale-*.dll")))
    except OSError:
        return False


def ffmpeg_shared_bin() -> Path | None:
    candidates: list[Path] = []
    # The project-local tested FFmpeg must take priority over PATH (scrcpy, etc.).
    candidates.append(COVER / ".tsumugi" / "ffmpeg-shared" / "bin")
    override = os.environ.get("FFMPEG_SHARED_BIN")
    if override:
        candidates.append(Path(override))
    for part in os.environ.get("PATH", "").split(os.pathsep):
        if part:
            candidates.append(Path(part))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        pkgroot = Path(local) / "Microsoft" / "WinGet" / "Packages"
        if pkgroot.is_dir():
            for pkg in pkgroot.glob("Gyan.FFmpeg.Shared_*"):
                # Installed winget packages usually contain a versioned folder with bin/.
                for folder in pkg.glob("*/bin"):
                    candidates.append(folder)
                for folder in pkg.glob("*/*/bin"):
                    candidates.append(folder)
                for folder in pkg.glob("bin"):
                    candidates.append(folder)
    programdata = os.environ.get("PROGRAMDATA")
    if programdata:
        for folder in (Path(programdata) / "chocolatey" / "lib" / "ffmpeg-shared" / "tools").glob("*/bin"):
            candidates.append(folder)
    for p in candidates:
        if is_shared_ffmpeg(p):
            return p.resolve()
    return None


def ensure_ffmpeg_shared() -> Path | None:
    """Ensure a complete FFmpeg Shared DLL set exists, downloading verified 7.1.1 if absent."""
    existing = ffmpeg_shared_bin()
    if existing is not None:
        return existing
    say("未检测到本地 FFmpeg Shared DLL，正在下载官方验证版 FFmpeg 7.1.1 Shared……")
    FFMPEG_LOCAL_BIN.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ffmpeg_dl_", dir=str(FFMPEG_LOCAL_BIN.parent)) as tmp_dir:
        tmp = Path(tmp_dir)
        archive = tmp / "ffmpeg-7.1.1-full_build-shared.zip"
        req = urllib.request.Request(
            FFMPEG_SHARED_URL,
            headers={"User-Agent": "CoverStudio-Windows-Installer/1.0"},
        )
        h = hashlib.sha256()
        with urllib.request.urlopen(req, timeout=120) as resp, archive.open("wb") as out:
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                h.update(chunk)
        actual = h.hexdigest().lower()
        if actual != FFMPEG_SHARED_SHA256:
            raise RuntimeError(
                f"FFmpeg 压缩包 SHA256 校验失败：期望 {FFMPEG_SHARED_SHA256}，实际 {actual}"
            )
        stage = tmp / "bin"
        stage.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive, "r") as zf:
            for member in zf.infolist():
                parts = member.filename.replace("\\", "/").split("/")
                if (
                    member.is_dir()
                    or len(parts) != 3
                    or parts[0] != "ffmpeg-7.1.1-full_build-shared"
                    or parts[1] != "bin"
                ):
                    continue
                if not parts[-1].lower().endswith((".dll", ".exe")):
                    continue
                with zf.open(member) as src, (stage / parts[-1]).open("wb") as dst:
                    shutil.copyfileobj(src, dst)
        if not is_shared_ffmpeg(stage):
            raise RuntimeError("解压后的 FFmpeg Shared 缺少必要 DLL。")
        if FFMPEG_LOCAL_BIN.exists():
            shutil.rmtree(FFMPEG_LOCAL_BIN, ignore_errors=True)
        shutil.move(str(stage), str(FFMPEG_LOCAL_BIN))
    return FFMPEG_LOCAL_BIN.resolve() if is_shared_ffmpeg(FFMPEG_LOCAL_BIN) else None


def check_pytorch(py: Path, label: str) -> bool:
    """Verify CUDA using ASCII markers, independent of Windows code pages.

    Earlier releases checked Chinese strings in captured child process output,
    but Windows Python can print them in GBK while capture() decodes UTF-8.
    CUDA ran successfully yet the string check reported a false failure.
    """
    if not py.is_file():
        say(f"⚠ {label} 环境不存在：{py}")
        return False
    # Use ASCII-only status keys in the child process. This makes the
    # machine-readable checks work with UTF-8, GBK, CP936, CP1252, etc.
    code = ("import torch\n"
            "print('TORCH_VERSION=' + str(torch.__version__), flush=True)\n"
            "print('TORCH_CUDA=' + str(torch.version.cuda), flush=True)\n"
            "available = torch.cuda.is_available()\n"
            "print('CUDA_AVAILABLE=' + str(available), flush=True)\n"
            "if available:\n"
            "    print('GPU_NAME=' + torch.cuda.get_device_name(0), flush=True)\n"
            "    value = torch.ones((8,), device='cuda').sum().item()\n"
            "    print('CUDA_TENSOR_SUM=' + str(value), flush=True)\n")
    r = capture([str(py), "-c", code])
    say(f"{label}:\n{r.stdout.strip()}")
    markers = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            if k in {"TORCH_VERSION", "TORCH_CUDA", "CUDA_AVAILABLE", "CUDA_TENSOR_SUM"}:
                markers[k] = v.strip()
    try:
        value_ok = float(markers.get("CUDA_TENSOR_SUM", "nan")) == 8.0
    except ValueError:
        value_ok = False
    valid = (r.returncode == 0
             and markers.get("TORCH_CUDA") == "12.6"
             and markers.get("CUDA_AVAILABLE") == "True"
             and value_ok)
    if valid:
        say(f"✓ {label} CUDA 12.6 实际 GPU 张量运算成功，检测通过。")
    else:
        say(f"⚠ {label} GPU 检测失败（子进程退出码：{r.returncode}）。请查看上面的完整输出。")
    return valid


def install() -> None:
    check_system()
    DATA.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    say("Cover Studio · Win10 / RTX 3060 Laptop 6GB 本地安装")
    say(f"安装目录：{BASE}")
    free_gb = shutil.disk_usage(BASE).free / (1024**3)
    say(f"该盘剩余空间：{free_gb:.1f} GiB；推荐预留约 30 GiB 或更多空间。")
    if free_gb < 15:
        say("⚠ 可用空间较小。依赖和模型权重下载可能耗尽磁盘，请先腾出空间。")
    nvidia_report()
    if not shutil.which("git"):
        raise RuntimeError("需要 Git for Windows，请先安装 https://git-scm.com/downloads/win ，再重开终端。")
    uv = get_uv()
    say("\n[1/5] 拉取上游源代码")
    ensure_clone("https://github.com/anime-song/tsumugi-piano-cover.git", COVER)
    ensure_clone("https://github.com/anime-song/tsumugi.git", TSUMUGI)
    say("\n[2/5] 将两套依赖改成 CUDA 12.6（兼容驱动显示 CUDA 12.9）")
    patch_cuda_126_sources()
    say("\n[3/5] 安装 Cover Studio 依赖（torch 2.13 + cu126 / SheetSage2）")
    if not COVER_PY.is_file():
        call([str(uv), "venv", "--python", sys.executable, str(COVER / ".venv")])
    req = COVER / "requirements.txt"
    if not req.is_file():
        raise RuntimeError(f"上游缺少依赖文件：{req}")
    call([str(uv), "pip", "install", "--python", str(COVER_PY), "-r", str(req)], cwd=COVER)
    say("\n[4/5] 安装 tsumugi 转录依赖（重新解析 cu126 锁文件）")
    # Do NOT use --locked here: upstream uv.lock is pinned to cu130.
    # uv sync updates the local lock file to use the patched cu126 index.
    call([str(uv), "sync", "--extra", "stem", "--python", sys.executable], cwd=TSUMUGI)
    if not TSUMUGI_PY.is_file():
        raise RuntimeError(f"tsumugi 没有生成预期的 Windows Python：{TSUMUGI_PY}")
    say("\n[5/5] 配置 FFmpeg Shared 并执行环境自检")
    try:
        ffmpeg = ensure_ffmpeg_shared()
    except Exception as exc:
        say(f"⚠ 自动下载 FFmpeg Shared 失败（{exc}）；可手动将其 bin 目录配置到环境变量 FFMPEG_SHARED_BIN。")
        ffmpeg = ffmpeg_shared_bin()
    cuda_cover = check_pytorch(COVER_PY, "Cover Studio")
    cuda_tsumugi = check_pytorch(TSUMUGI_PY, "tsumugi")
    if not cuda_cover or not cuda_tsumugi:
        say("⚠ 有环境未通过 cu126 CUDA 自测，请查看上面的错误，别直接开始长时间转录。")
    if ffmpeg:
        say(f"✓ 找到 FFmpeg Shared DLL：{ffmpeg}")
    else:
        say("⚠ 未找到 FFmpeg Shared DLL：MIDI 模式可正常使用，但音频转录与 MP3 导出需要 FFmpeg Shared。")
    say("\n✓ 安装完成。直接运行 start.bat 即可启动网页（可选运行 start.bat install-enhanced 启用增强转录）。")


def is_port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def resolve_profile(requested: str = "auto") -> tuple[str, Path, Path, dict[str, str]]:
    """Resolve transcription profile -> (effective_profile, runtime_dir, runtime_python, extra_env)."""
    from enhanced_transcription import (
        find_fluidsynth_executable,
        find_gm_soundfont,
        runtime_paths,
        seed_checkpoints,
    )

    if requested == "stable":
        return "stable", TSUMUGI, TSUMUGI_PY, {}

    runtime_dir, runtime_python = runtime_paths()
    enhanced_ready = (runtime_dir / ".coverstudio-ready").is_file() and runtime_python.is_file()

    if requested == "auto":
        if not enhanced_ready:
            return "stable", TSUMUGI, TSUMUGI_PY, {}
        seed_checkpoints(TSUMUGI, runtime_dir)
        fs_exe = find_fluidsynth_executable()
        gm_sf2 = find_gm_soundfont(runtime_dir)
        if fs_exe is not None and gm_sf2 is not None:
            return (
                "vocals+defrag",
                runtime_dir,
                runtime_python,
                {
                    "TSUMUGI_FLUIDSYNTH_PATH": str(fs_exe),
                    "TSUMUGI_SOUNDFONT_PATH": str(gm_sf2),
                },
            )
        return "vocals", runtime_dir, runtime_python, {}

    # Explicit vocals / vocals+defrag
    if not enhanced_ready:
        raise RuntimeError("尚未安装独立增强转录环境，请先运行: start.bat install-enhanced")
    seed_checkpoints(TSUMUGI, runtime_dir)
    if requested == "vocals":
        return "vocals", runtime_dir, runtime_python, {}
    if requested == "vocals+defrag":
        fs_exe = find_fluidsynth_executable()
        if fs_exe is None:
            raise RuntimeError(
                "未找到 FluidSynth 可执行文件（fluidsynth.exe）。"
                "请安装 FluidSynth 并加入 PATH，或设置环境变量 TSUMUGI_FLUIDSYNTH_PATH。"
            )
        gm_sf2 = find_gm_soundfont(runtime_dir)
        if gm_sf2 is None:
            raise RuntimeError(
                "未找到本地全乐器 GM SoundFont（如 MuseScore_General.sf2 或 Timbres of Heaven）。"
                "请将其放入 SoundFonts 目录，或设置环境变量 TSUMUGI_SOUNDFONT_PATH。"
            )
        return (
            "vocals+defrag",
            runtime_dir,
            runtime_python,
            {
                "TSUMUGI_FLUIDSYNTH_PATH": str(fs_exe),
                "TSUMUGI_SOUNDFONT_PATH": str(gm_sf2),
            },
        )
    raise ValueError(f"不支持的转录模式: {requested}")


def start(mode: str = "gpu", profile: str = "auto", batch: int | None = None) -> None:
    check_system()
    if not COVER_PY.is_file():
        raise RuntimeError("尚未安装环境：请先运行 start.bat install")
    effective_profile, runtime_dir, runtime_python, extra_env = resolve_profile(profile)
    if is_port_open(PORT):
        raise RuntimeError(f"端口 {PORT} 已被占用。若 Cover Studio 已启动，打开 http://127.0.0.1:{PORT} 。")
    if batch is not None:
        (BASE / ".cover_batch_size").write_text(f"{batch}\n", encoding="ascii")
    else:
        batch = get_window_batch_size()
    has_gpu = nvidia_report()
    if not has_gpu:
        raise RuntimeError("未检测到 NVIDIA GPU。请先修复驱动，或自行使用官方 --device cpu 模式。")
    if not check_pytorch(COVER_PY, "Cover Studio"):
        raise RuntimeError("Cover Studio 的 cu126 GPU PyTorch 未通过自测，请运行 start.bat check 排查。")
    tsumugi_device = "cpu" if mode == "transcribe-cpu" else "cuda"
    if not runtime_python.is_file():
        say("⚠ Tsumugi 环境缺失，可使用 Dettato 或上传 MIDI。共享和弦模型暂不可用。")
    elif mode == "gpu" and not check_pytorch(runtime_python, "tsumugi"):
        say("⚠ Tsumugi GPU 不可用，Tsumugi 和共享和弦模型改用 CPU。")
        tsumugi_device = "cpu"
    ffmpeg = ffmpeg_shared_bin()
    if not ffmpeg:
        say("⚠ 未发现完整 FFmpeg Shared DLL，可运行 start.bat install 自动配置；MIDI 模式仍可试用。")
    DATA.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    cmd = [str(COVER_PY), "-m", "cover_studio", "--host", "127.0.0.1",
           "--port", str(PORT), "--root", str(DATA),
           "--tsumugi-dir", str(runtime_dir), "--tsumugi-python", str(runtime_python),
           "--tsumugi-profile", effective_profile,
           "--pretrained-dir", "", "--checkpoints-dir", "",
           "--device", "cuda", "--tsumugi-device", tsumugi_device,
           "--dettato-device", ("auto" if mode == "gpu" else "cpu")]
    if ffmpeg:
        cmd.extend(["--ffmpeg-dir", str(ffmpeg)])
    env = os.environ.copy()
    env.update(extra_env)
    env["COVERSTUDIO_TSUMUGI_WINDOW_BATCH_SIZE"] = str(batch)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["HF_HOME"] = str(BASE / "cache" / "huggingface")
    # Disable GPU compilation (default upstream) to favor stable 6GB inference.
    log_path = LOGS / "cover_studio.log"
    say(f"\n▶ 启动地址：http://127.0.0.1:{PORT}")
    say(f"▶ Dettato 设备：{'自动选择' if mode == 'gpu' else 'CPU'}")
    if runtime_python.is_file():
        say(f"▶ Tsumugi 模式：{effective_profile} ({tsumugi_device}, batch={batch})")
    say(f"▶ 项目目录：{DATA}")
    if effective_profile == "vocals+defrag":
        say(f"▶ 持续音合并音色库：{extra_env['TSUMUGI_SOUNDFONT_PATH']}")
        say(f"▶ FluidSynth：{extra_env['TSUMUGI_FLUIDSYNTH_PATH']}")
    say("▶ 关闭本窗口或按 Ctrl+C 停止服务。")
    creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    proc = subprocess.Popen(cmd, cwd=COVER, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                            errors="replace", bufsize=1, creationflags=creationflags)
    try:
        with log_path.open("a", encoding="utf-8") as log:
            log.write("\n" + "=" * 60 + f"\n{datetime.now().isoformat()}\n")
            if proc.stdout is not None:
                for line in proc.stdout:
                    print(line, end="", flush=True)
                    log.write(line)
                    log.flush()
        if proc.wait() != 0:
            raise RuntimeError(f"服务意外退出 (退出码 {proc.returncode})；日志：{log_path}")
    except KeyboardInterrupt:
        say("\n正在停止 Cover Studio……")
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        say("服务已停止。")


def check() -> None:
    check_system()
    say(f"Python: {sys.version.split()[0]} ({sys.executable})")
    say(f"路径: {BASE}")
    say(f"Git: {shutil.which('git') or '未找到'}")
    say(f"uv: {find_uv() or '未找到'}")
    nvidia_report()
    check_pytorch(COVER_PY, "Cover Studio")
    check_pytorch(TSUMUGI_PY, "tsumugi")
    sys.path.insert(0, str(COVER))
    from cover_studio.dettato_runtime import locate, ready
    dettato = locate(BASE)
    say(f"Dettato: {dettato}" if ready(dettato) else "Dettato 未就绪（可选：start.bat install-dettato）")
    ffmpeg = ffmpeg_shared_bin()
    say(f"FFmpeg Shared DLL: {ffmpeg or '未找到（请运行 start.bat install）'}")
    effective_profile, runtime_dir, _runtime_py, extra_env = resolve_profile("auto")
    say(f"默认转录模式 (auto): {effective_profile} ({runtime_dir})")
    if "TSUMUGI_FLUIDSYNTH_PATH" in extra_env:
        say(f"FluidSynth: {extra_env['TSUMUGI_FLUIDSYNTH_PATH']}")
    if "TSUMUGI_SOUNDFONT_PATH" in extra_env:
        say(f"GM SoundFont (defrag): {extra_env['TSUMUGI_SOUNDFONT_PATH']}")
    say(f"转录 Batch Size: {get_window_batch_size()}")
    say(f"数据目录：{DATA}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action")
    sub.add_parser("install", help="clone and install CoverStudio + CUDA 12.6 + FFmpeg Shared")
    sub.add_parser("check", help="diagnose NVIDIA / CUDA / FFmpeg / transcription profile")
    sub.add_parser("install-dettato", help="install or verify Dettato and its four local models")
    sub.add_parser("install-enhanced", help="install isolated enhanced vocal transcription runtime")
    p = sub.add_parser("start", help="start CoverStudio locally (default action)")
    p.add_argument("--mode", choices=("gpu", "transcribe-cpu"), default="gpu")
    p.add_argument("--profile", choices=("auto", "stable", "vocals", "vocals+defrag"), default="auto")
    p.add_argument("--batch", type=int, choices=(1, 2, 3, 4), default=None, help="transcription window batch size")
    args = parser.parse_args()
    action = args.action or "start"
    try:
        if action == "install":
            install()
        elif action == "start":
            start(
                mode=getattr(args, "mode", "gpu"),
                profile=getattr(args, "profile", "auto"),
                batch=getattr(args, "batch", None),
            )
        elif action == "install-dettato":
            check_system()
            sys.path.insert(0, str(COVER))
            from cover_studio.dettato_runtime import install as install_dettato
            install_dettato(BASE, get_uv)
            say("✓ Dettato 模型加载成功。重启后可在转录方式中选择 Dettato。")
        elif action == "install-enhanced":
            from enhanced_transcription import install_enhanced
            install_enhanced()
        else:
            check()
    except Exception as e:
        say(f"\n❌ {e}")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
