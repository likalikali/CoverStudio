"""本地 SoundFont (.sf2 / .sf3) 管理与 FluidSynth 离线渲染服务。

通过 ctypes 直接调用系统中的 libfluidsynth 动态库，将当前激活的 SoundFont 常驻在内存中
（避免切换 take 时重复加载数 GB 的大型音色库），并把 MIDI 渲染为立体声 WAV 缓存到磁盘。
"""

from __future__ import annotations

import ctypes
import ctypes.util
import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path

import mido
import numpy as np
import soundfile as sf

log = logging.getLogger(__name__)

SOUNDFONT_EXTS = (".sf2", ".sf3")
SAMPLE_RATE = 44100
RENDER_VERSION = 1
MAX_CACHE_FILES = 32
MAX_CACHE_BYTES = 1_500_000_000  # ~1.5 GB
MAX_WRITE_FRAMES = 65536
TAIL_SECONDS = 2.5

_DLL_HANDLES: list[object] = []


def _find_fluidsynth_lib() -> tuple[ctypes.CDLL | None, str | None, str | None]:
    """Locate and load libfluidsynth. Returns (cdll, lib_path, error_message)."""
    candidates: list[Path] = []
    if os.name == "nt":
        dll_names = ("libfluidsynth-3.dll", "libfluidsynth-2.dll", "libfluidsynth.dll")
        env_dir = os.environ.get("COVERSTUDIO_FLUIDSYNTH_DIR")
        if env_dir:
            for name in dll_names:
                candidates.append(Path(env_dir) / name)
        exe = shutil.which("fluidsynth")
        if exe:
            exe_dir = Path(exe).resolve().parent
            for name in dll_names:
                candidates.append(exe_dir / name)
        # Walk up from this package to catch sibling folders like ../fluidsynth/bin
        here = Path(__file__).resolve()
        for parent in here.parents[:5]:
            for sub in ("fluidsynth/bin", "fluidsynth"):
                for name in dll_names:
                    candidates.append(parent / sub / name)
        for part in os.environ.get("PATH", "").split(os.pathsep):
            if part:
                for name in dll_names:
                    candidates.append(Path(part) / name)

        seen: set[str] = set()
        for cand in candidates:
            key = str(cand).lower()
            if key in seen:
                continue
            seen.add(key)
            if cand.is_file():
                try:
                    if hasattr(os, "add_dll_directory"):
                        _DLL_HANDLES.append(os.add_dll_directory(str(cand.parent)))
                    lib = ctypes.CDLL(str(cand))
                    _configure_lib(lib)
                    return lib, str(cand), None
                except OSError as exc:
                    log.warning("无法加载 FluidSynth (%s): %s", cand, exc)
        return (
            None,
            None,
            "未检测到 FluidSynth（libfluidsynth-3.dll）。请将 FluidSynth 的 bin 目录加入 PATH 或设置 COVERSTUDIO_FLUIDSYNTH_DIR。",
        )

    # POSIX (Linux / macOS)
    found = ctypes.util.find_library("fluidsynth")
    names = [found] if found else []
    names.extend(["libfluidsynth.so.3", "libfluidsynth.so.2", "libfluidsynth.so", "libfluidsynth.dylib"])
    for name in names:
        if not name:
            continue
        try:
            lib = ctypes.CDLL(name)
            _configure_lib(lib)
            return lib, name, None
        except OSError:
            continue
    return None, None, "FluidSynth (libfluidsynth) is not installed."


def _configure_lib(lib: ctypes.CDLL) -> None:
    lib.new_fluid_settings.restype = ctypes.c_void_p
    lib.delete_fluid_settings.argtypes = [ctypes.c_void_p]
    lib.fluid_settings_setint.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    lib.fluid_settings_setnum.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_double]
    lib.fluid_settings_setstr.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]

    lib.new_fluid_synth.argtypes = [ctypes.c_void_p]
    lib.new_fluid_synth.restype = ctypes.c_void_p
    lib.delete_fluid_synth.argtypes = [ctypes.c_void_p]

    lib.fluid_synth_sfload.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    lib.fluid_synth_sfload.restype = ctypes.c_int
    lib.fluid_synth_sfunload.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    lib.fluid_synth_sfunload.restype = ctypes.c_int

    lib.fluid_synth_get_sfont_by_id.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.fluid_synth_get_sfont_by_id.restype = ctypes.c_void_p
    lib.fluid_sfont_iteration_start.argtypes = [ctypes.c_void_p]
    lib.fluid_sfont_iteration_next.argtypes = [ctypes.c_void_p]
    lib.fluid_sfont_iteration_next.restype = ctypes.c_void_p
    lib.fluid_preset_get_banknum.argtypes = [ctypes.c_void_p]
    lib.fluid_preset_get_banknum.restype = ctypes.c_int
    lib.fluid_preset_get_num.argtypes = [ctypes.c_void_p]
    lib.fluid_preset_get_num.restype = ctypes.c_int
    lib.fluid_preset_get_name.argtypes = [ctypes.c_void_p]
    lib.fluid_preset_get_name.restype = ctypes.c_char_p

    lib.fluid_synth_program_select.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
    ]
    lib.fluid_synth_program_select.restype = ctypes.c_int
    lib.fluid_synth_system_reset.argtypes = [ctypes.c_void_p]
    lib.fluid_synth_noteon.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    lib.fluid_synth_noteoff.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    lib.fluid_synth_cc.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    lib.fluid_synth_pitch_bend.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    lib.fluid_synth_all_notes_off.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.fluid_synth_set_gain.argtypes = [ctypes.c_void_p, ctypes.c_float]
    if hasattr(lib, "fluid_synth_reverb_on"):
        lib.fluid_synth_reverb_on.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    if hasattr(lib, "fluid_synth_chorus_on"):
        lib.fluid_synth_chorus_on.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    lib.fluid_synth_write_float.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
    ]
    lib.fluid_synth_write_float.restype = ctypes.c_int

    # Quiet noisy FluidSynth warnings (e.g. SDL3 audio driver warning during offline rendering)
    if hasattr(lib, "fluid_set_log_function"):
        lib.fluid_set_log_function.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
        lib.fluid_set_log_function.restype = ctypes.c_void_p
        # FLUID_WARN = 2, FLUID_INFO = 3, FLUID_DBG = 4
        for level in (2, 3, 4):
            lib.fluid_set_log_function(level, None, None)


def _discover_default_folders(root: Path) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()

    def add(p: Path) -> None:
        try:
            resolved = p.resolve()
        except OSError:
            return
        if not resolved.is_dir():
            return
        key = str(resolved).lower() if os.name == "nt" else str(resolved)
        if key not in seen:
            seen.add(key)
            found.append(str(resolved))

    env_dir = os.environ.get("COVERSTUDIO_SOUNDFONT_DIR")
    if env_dir:
        for part in env_dir.split(os.pathsep):
            if part.strip():
                add(Path(part.strip()))

    # Walk up from root and package dir to find sibling SoundFonts directories
    for base in (root.resolve(), Path(__file__).resolve().parent):
        for parent in (base, *base.parents[:4]):
            for name in ("SoundFonts", "soundfonts", "sf2"):
                add(parent / name)
    return found


def _norm_path_key(path: str) -> str:
    return path.lower() if os.name == "nt" else path


def find_ffmpeg_executable() -> str | None:
    """Locate an ffmpeg binary (preferring explicit env, PATH, or local .tsumugi bundled ffmpeg)."""
    candidates: list[Path] = []
    for env_name in ("COVERSTUDIO_FFMPEG_PATH", "FFMPEG_BIN"):
        raw = os.environ.get(env_name, "").strip().strip('"').strip("'")
        if not raw:
            continue
        p = Path(raw)
        if p.is_dir():
            candidates.append(p / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg"))
        else:
            candidates.append(p)

    which_exe = shutil.which("ffmpeg")
    if which_exe:
        candidates.append(Path(which_exe))

    exe_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    here = Path(__file__).resolve()
    for parent in here.parents[:5]:
        for sub in (".tsumugi/ffmpeg-shared/bin", "ffmpeg-shared/bin", "ffmpeg/bin"):
            candidates.append(parent / sub / exe_name)

    seen: set[str] = set()
    for cand in candidates:
        key = _norm_path_key(str(cand))
        if key in seen:
            continue
        seen.add(key)
        if cand.is_file():
            return str(cand.resolve())
    return None


def transcode_wav_to_mp3(wav_path: Path, mp3_path: Path, *, bitrate: str = "320k") -> Path:
    """Transcode a WAV file to high-quality MP3 atomically via ffmpeg (libmp3lame)."""
    ffmpeg = find_ffmpeg_executable()
    if not ffmpeg:
        raise ValueError("未检测到 FFmpeg，无法导出 MP3（请先安装 FFmpeg 或改用 WAV 导出）")
    wav_path = Path(wav_path).resolve()
    mp3_path = Path(mp3_path).resolve()
    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = mp3_path.with_name(f".{mp3_path.stem}.{uuid.uuid4().hex}.mp3")
    try:
        proc = subprocess.run(
            [
                ffmpeg,
                "-y",
                "-v",
                "error",
                "-i",
                str(wav_path),
                "-vn",
                "-codec:a",
                "libmp3lame",
                "-b:a",
                bitrate,
                str(tmp_path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            check=False,
        )
        if proc.returncode != 0 or not tmp_path.is_file() or tmp_path.stat().st_size == 0:
            err = (proc.stderr or "").strip() or f"ffmpeg exited with code {proc.returncode}"
            raise RuntimeError(f"FFmpeg 转码 MP3 失败: {err}")
        os.replace(tmp_path, mp3_path)
    finally:
        tmp_path.unlink(missing_ok=True)
    return mp3_path


def convert_wav_bytes_to_mp3(wav_bytes: bytes, *, bitrate: str = "320k") -> bytes:
    """Convert raw WAV bytes (e.g. from built-in browser synth) to MP3 bytes."""
    if not wav_bytes or len(wav_bytes) < 44 or wav_bytes[:4] != b"RIFF":
        raise ValueError("无效的 WAV 音频数据")
    with tempfile.TemporaryDirectory(prefix="coverstudio_mp3_") as td:
        td_path = Path(td)
        wav_path = td_path / "input.wav"
        mp3_path = td_path / "output.mp3"
        wav_path.write_bytes(wav_bytes)
        transcode_wav_to_mp3(wav_path, mp3_path, bitrate=bitrate)
        return mp3_path.read_bytes()


def _validate_sf_path(raw_path: str) -> Path:
    text = raw_path.strip().strip('"').strip("'")
    if not text:
        raise ValueError("音色库路径不能为空")
    path = Path(text).expanduser()
    if not path.is_file():
        raise ValueError(f"找不到音色库文件: {path}")
    if path.suffix.lower() not in SOUNDFONT_EXTS:
        raise ValueError(f"仅支持 {' / '.join(SOUNDFONT_EXTS)} 格式的音色库文件: {path.name}")
    return path.resolve()


@dataclass
class _LoadedSynth:
    settings: int
    synth: int
    sfid: int
    path: str
    mtime_ns: int
    size: int
    presets: list[dict]


class SoundFontService:
    """Manages local SoundFont configuration, FluidSynth lifecycle, and cached MIDI-to-WAV rendering."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.config_path = self.root / ".soundfont.json"
        self.cache_dir = self.root / ".soundfont_cache"
        self._config_lock = threading.Lock()
        self._synth_lock = threading.Lock()
        self._mp3_lock = threading.Lock()
        self._lib, self._lib_path, self._lib_error = _find_fluidsynth_lib()
        self._loaded: _LoadedSynth | None = None
        self._config = self._load_config()

    @property
    def available(self) -> bool:
        return self._lib is not None

    def close(self) -> None:
        with self._synth_lock:
            self._unload_locked()

    # ------------------------------------------------------------ Config
    def _default_config(self) -> dict:
        return {
            "mode": "builtin",
            "path": None,
            "bank": 0,
            "preset": 0,
            "gain": 0.6,
            "reverb": True,
            "folders": _discover_default_folders(self.root),
            "recent": [],
            "preset_cache": {},
        }

    def _load_config(self) -> dict:
        cfg = self._default_config()
        if self.config_path.is_file():
            try:
                saved = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    for key in ("mode", "path", "bank", "preset", "gain", "reverb", "folders", "recent", "preset_cache"):
                        if key in saved:
                            cfg[key] = saved[key]
            except Exception:
                log.warning("无法读取 SoundFont 配置，使用默认值: %s", self.config_path, exc_info=True)
        # Ensure discovered folders exist if user hasn't configured any
        if not isinstance(cfg.get("folders"), list):
            cfg["folders"] = _discover_default_folders(self.root)
        if not isinstance(cfg.get("recent"), list):
            cfg["recent"] = []
        if not isinstance(cfg.get("preset_cache"), dict):
            cfg["preset_cache"] = {}
        if cfg.get("mode") not in ("builtin", "soundfont"):
            cfg["mode"] = "builtin"
        if cfg["mode"] == "soundfont":
            if not self.available or not cfg.get("path") or not Path(cfg["path"]).is_file():
                cfg["mode"] = "builtin"
        try:
            cfg["gain"] = float(min(2.0, max(0.1, float(cfg.get("gain", 0.6)))))
        except (TypeError, ValueError):
            cfg["gain"] = 0.6
        cfg["reverb"] = bool(cfg.get("reverb", True))
        return cfg

    def _save_config_locked(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.root / f".soundfont.{uuid.uuid4().hex}.tmp"
        tmp.write_text(json.dumps(self._config, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.config_path)

    def _cached_presets_for(self, path: str | None) -> list[dict]:
        if not path:
            return []
        p = Path(path)
        if not p.is_file():
            return []
        st = p.stat()
        entry = self._config.get("preset_cache", {}).get(_norm_path_key(path))
        if entry and entry.get("mtime_ns") == st.st_mtime_ns and entry.get("size") == st.st_size:
            return list(entry.get("presets") or [])
        return []

    def _version_locked(self) -> str:
        if self._config["mode"] != "soundfont" or not self._config.get("path"):
            return "builtin"
        path = self._config["path"]
        p = Path(path)
        try:
            st = p.stat()
            sig = f"{path}|{st.st_mtime_ns}|{st.st_size}|{self._config['bank']}|{self._config['preset']}|{self._config['gain']:.3f}|{int(self._config['reverb'])}|{RENDER_VERSION}"
        except OSError:
            sig = f"{path}|{self._config['bank']}|{self._config['preset']}"
        return hashlib.sha1(sig.encode("utf-8")).hexdigest()[:12]

    def _scan_soundfonts_locked(self) -> list[dict]:
        items: list[dict] = []
        seen: set[str] = set()

        def add_file(fp: Path, folder: str) -> None:
            try:
                resolved = fp.resolve()
                st = resolved.stat()
            except OSError:
                return
            key = _norm_path_key(str(resolved))
            if key in seen:
                return
            seen.add(key)
            items.append(
                {
                    "path": str(resolved),
                    "name": resolved.name,
                    "size": st.st_size,
                    "folder": folder,
                }
            )

        for folder in list(self._config.get("folders") or []):
            d = Path(folder)
            if not d.is_dir():
                continue
            try:
                entries = sorted(d.iterdir(), key=lambda x: x.name.lower())
            except OSError:
                continue
            for entry in entries:
                if entry.is_file() and entry.suffix.lower() in SOUNDFONT_EXTS:
                    add_file(entry, str(d))

        # Include active path and recent files even if outside configured folders
        extras = [self._config.get("path"), *(self._config.get("recent") or [])]
        for raw in extras:
            if not raw:
                continue
            fp = Path(raw)
            if fp.is_file() and fp.suffix.lower() in SOUNDFONT_EXTS:
                add_file(fp, str(fp.parent))

        items.sort(key=lambda x: x["name"].lower())
        return items

    def describe(self) -> dict:
        with self._config_lock:
            mode = self._config["mode"]
            path = self._config.get("path")
            bank = int(self._config.get("bank", 0))
            preset = int(self._config.get("preset", 0))
            gain = float(self._config.get("gain", 0.6))
            reverb = bool(self._config.get("reverb", True))
            folders = list(self._config.get("folders") or [])
            loaded_ref = self._loaded
            loaded = bool(
                mode == "soundfont"
                and loaded_ref is not None
                and path is not None
                and _norm_path_key(loaded_ref.path) == _norm_path_key(path)
            )
            presets = list(loaded_ref.presets) if loaded else self._cached_presets_for(path)
            preset_name = next(
                (p["name"] for p in presets if p["bank"] == bank and p["preset"] == preset),
                None,
            )
            return {
                "available": self.available,
                "error": self._lib_error,
                "mode": mode,
                "path": path,
                "name": Path(path).name if path else None,
                "bank": bank,
                "preset": preset,
                "preset_name": preset_name,
                "gain": gain,
                "reverb": reverb,
                "loaded": loaded,
                "presets": presets,
                "folders": folders,
                "soundfonts": self._scan_soundfonts_locked(),
                "version": self._version_locked(),
            }

    # ------------------------------------------------------------ FluidSynth Engine
    def _unload_locked(self) -> None:
        if self._loaded is not None and self._lib is not None:
            try:
                self._lib.delete_fluid_synth(self._loaded.synth)
                self._lib.delete_fluid_settings(self._loaded.settings)
            except Exception:
                log.debug("释放 FluidSynth 实例时出错", exc_info=True)
            self._loaded = None

    def _ensure_loaded_locked(self, path: Path) -> _LoadedSynth:
        if self._lib is None:
            raise ValueError(self._lib_error or "FluidSynth 不可用")
        st = path.stat()
        resolved = str(path.resolve())
        if (
            self._loaded is not None
            and _norm_path_key(self._loaded.path) == _norm_path_key(resolved)
            and self._loaded.mtime_ns == st.st_mtime_ns
            and self._loaded.size == st.st_size
        ):
            return self._loaded

        self._unload_locked()
        lib = self._lib
        settings = lib.new_fluid_settings()
        if not settings:
            raise RuntimeError("无法创建 FluidSynth 设置")
        cores = min(max(os.cpu_count() or 4, 1), 8)
        lib.fluid_settings_setnum(settings, b"synth.sample-rate", float(SAMPLE_RATE))
        lib.fluid_settings_setint(settings, b"synth.polyphony", 256)
        lib.fluid_settings_setint(settings, b"synth.cpu-cores", cores)
        lib.fluid_settings_setint(settings, b"synth.dynamic-sample-loading", 1)
        lib.fluid_settings_setnum(settings, b"synth.gain", 0.6)

        synth = lib.new_fluid_synth(settings)
        if not synth:
            lib.delete_fluid_settings(settings)
            raise RuntimeError("无法创建 FluidSynth 合成器")

        log.info("正在加载 SoundFont: %s (%.1f MB)...", resolved, st.st_size / (1024 * 1024))
        sfid = lib.fluid_synth_sfload(synth, resolved.encode("utf-8"), 1)
        if sfid < 0:
            lib.delete_fluid_synth(synth)
            lib.delete_fluid_settings(settings)
            raise ValueError(f"FluidSynth 无法加载此音色库: {path.name}")

        presets = self._enumerate_presets_locked(synth, sfid)
        if not presets:
            lib.delete_fluid_synth(synth)
            lib.delete_fluid_settings(settings)
            raise ValueError(f"此音色库中没有可用音色 (preset): {path.name}")

        self._loaded = _LoadedSynth(
            settings=settings,
            synth=synth,
            sfid=sfid,
            path=resolved,
            mtime_ns=st.st_mtime_ns,
            size=st.st_size,
            presets=presets,
        )
        log.info("SoundFont 加载完成: %s (%d 个音色)", path.name, len(presets))
        return self._loaded

    def _enumerate_presets_locked(self, synth: int, sfid: int) -> list[dict]:
        assert self._lib is not None
        lib = self._lib
        sfont = lib.fluid_synth_get_sfont_by_id(synth, sfid)
        if not sfont:
            return []
        lib.fluid_sfont_iteration_start(sfont)
        presets: list[dict] = []
        while True:
            preset_ptr = lib.fluid_sfont_iteration_next(sfont)
            if not preset_ptr:
                break
            bank = int(lib.fluid_preset_get_banknum(preset_ptr))
            num = int(lib.fluid_preset_get_num(preset_ptr))
            raw_name = lib.fluid_preset_get_name(preset_ptr)
            name = raw_name.decode("utf-8", errors="replace").strip() if raw_name else f"Preset {num}"
            presets.append({"bank": bank, "preset": num, "name": name})
        presets.sort(key=lambda item: (item["bank"], item["preset"]))
        return presets

    def _pick_preset(self, presets: list[dict], req_bank: int | None, req_preset: int | None) -> tuple[int, int]:
        if req_bank is not None and req_preset is not None:
            if any(p["bank"] == req_bank and p["preset"] == req_preset for p in presets):
                return req_bank, req_preset
        for p in presets:
            if p["bank"] == 0 and p["preset"] == 0:
                return 0, 0
        # Fallback to the first melodic preset (bank < 128), else first overall
        for p in presets:
            if p["bank"] < 128:
                return p["bank"], p["preset"]
        return presets[0]["bank"], presets[0]["preset"]

    # ------------------------------------------------------------ Mutations
    def select(
        self,
        *,
        mode: str,
        path: str | None = None,
        bank: int | None = None,
        preset: int | None = None,
        gain: float | None = None,
        reverb: bool | None = None,
    ) -> dict:
        if mode not in ("builtin", "soundfont"):
            raise ValueError(f"不支持的模式: {mode}")

        if mode == "builtin":
            with self._synth_lock:
                self._unload_locked()
            with self._config_lock:
                self._config["mode"] = "builtin"
                if gain is not None:
                    self._config["gain"] = float(min(2.0, max(0.1, gain)))
                if reverb is not None:
                    self._config["reverb"] = bool(reverb)
                self._save_config_locked()
            return self.describe()

        if not self.available:
            raise ValueError(self._lib_error or "FluidSynth 不可用")

        with self._config_lock:
            target_raw = path if path is not None else self._config.get("path")
            prev_path = self._config.get("path")
            prev_bank = self._config.get("bank")
            prev_preset = self._config.get("preset")
        if not target_raw:
            raise ValueError("请指定一个 .sf2 / .sf3 音色库文件")
        resolved = _validate_sf_path(target_raw)

        # If switching to a different file and caller didn't explicitly choose bank/preset,
        # auto-select (0, 0) or first available preset instead of keeping another SF2's preset.
        same_file = prev_path is not None and _norm_path_key(prev_path) == _norm_path_key(str(resolved))
        req_bank = bank if bank is not None else (prev_bank if same_file else None)
        req_preset = preset if preset is not None else (prev_preset if same_file else None)

        with self._synth_lock:
            loaded = self._ensure_loaded_locked(resolved)
            chosen_bank, chosen_preset = self._pick_preset(loaded.presets, req_bank, req_preset)
            presets_copy = list(loaded.presets)
            mtime_ns = loaded.mtime_ns
            size = loaded.size

        with self._config_lock:
            self._config["mode"] = "soundfont"
            self._config["path"] = str(resolved)
            self._config["bank"] = chosen_bank
            self._config["preset"] = chosen_preset
            if gain is not None:
                self._config["gain"] = float(min(2.0, max(0.1, gain)))
            if reverb is not None:
                self._config["reverb"] = bool(reverb)
            # Update recent list (keep latest 12)
            recent = [r for r in (self._config.get("recent") or []) if _norm_path_key(r) != _norm_path_key(str(resolved))]
            recent.insert(0, str(resolved))
            self._config["recent"] = recent[:12]
            # Cache presets so next restart can display them immediately
            preset_cache = dict(self._config.get("preset_cache") or {})
            preset_cache[_norm_path_key(str(resolved))] = {
                "mtime_ns": mtime_ns,
                "size": size,
                "presets": presets_copy,
            }
            self._config["preset_cache"] = preset_cache
            self._save_config_locked()

        return self.describe()

    def add_folder(self, raw_folder: str) -> dict:
        text = raw_folder.strip().strip('"').strip("'")
        if not text:
            raise ValueError("文件夹路径不能为空")
        folder = Path(text).expanduser()
        if not folder.is_dir():
            raise ValueError(f"找不到文件夹: {folder}")
        resolved = str(folder.resolve())
        with self._config_lock:
            folders = list(self._config.get("folders") or [])
            if not any(_norm_path_key(f) == _norm_path_key(resolved) for f in folders):
                folders.append(resolved)
                self._config["folders"] = folders
                self._save_config_locked()
        return self.describe()

    def remove_folder(self, raw_folder: str) -> dict:
        key = _norm_path_key(raw_folder.strip())
        with self._config_lock:
            folders = [f for f in (self._config.get("folders") or []) if _norm_path_key(f) != key]
            self._config["folders"] = folders
            self._save_config_locked()
        return self.describe()

    def browse_local(self, kind: str = "file") -> str | None:
        """Open a native OS file/folder dialog in an isolated Python subprocess (Tk-safe on Windows)."""
        if kind not in ("file", "folder"):
            raise ValueError(f"无效的浏览类型: {kind}")
        with self._config_lock:
            initial = None
            if self._config.get("path") and Path(self._config["path"]).parent.is_dir():
                initial = str(Path(self._config["path"]).parent)
            else:
                for f in self._config.get("folders") or []:
                    if Path(f).is_dir():
                        initial = f
                        break

        if kind == "file":
            script = (
                "import sys, tkinter as tk\n"
                "from tkinter import filedialog\n"
                "root = tk.Tk()\n"
                "root.withdraw()\n"
                "root.attributes('-topmost', True)\n"
                "init = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else None\n"
                "path = filedialog.askopenfilename("
                "title='选择 SoundFont 音色库',"
                "initialdir=init,"
                "filetypes=[('SoundFont', '*.sf2 *.sf3'), ('All files', '*.*')])\n"
                "root.destroy()\n"
                "print(path or '', end='')\n"
            )
        else:
            script = (
                "import sys, tkinter as tk\n"
                "from tkinter import filedialog\n"
                "root = tk.Tk()\n"
                "root.withdraw()\n"
                "root.attributes('-topmost', True)\n"
                "init = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else None\n"
                "path = filedialog.askdirectory(title='选择 SoundFont 文件夹', initialdir=init)\n"
                "root.destroy()\n"
                "print(path or '', end='')\n"
            )

        try:
            proc = subprocess.run(
                [sys.executable, "-c", script, initial or ""],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return None
        if proc.returncode != 0:
            raise ValueError(f"无法打开系统文件选择器: {(proc.stderr or '').strip() or '未知错误'}")
        picked = proc.stdout.strip()
        return picked or None

    # ------------------------------------------------------------ Rendering
    def render_midi_to_wav(self, midi_path: Path, *, is_source: bool = False) -> Path:
        """Render a MIDI file with the active SoundFont and return the cached WAV path."""
        midi_path = Path(midi_path).resolve()
        if not midi_path.is_file():
            raise FileNotFoundError(f"MIDI 文件不存在: {midi_path}")

        with self._config_lock:
            if self._config["mode"] != "soundfont" or not self._config.get("path"):
                raise ValueError("当前未启用本地 SoundFont 音色库")
            sf_path = Path(self._config["path"]).resolve()
            bank = int(self._config.get("bank", 0))
            preset = int(self._config.get("preset", 0))
            gain = float(self._config.get("gain", 0.6))
            reverb = bool(self._config.get("reverb", True))

        if not sf_path.is_file():
            raise ValueError(f"找不到音色库文件: {sf_path}")

        midi_st = midi_path.stat()
        sf_st = sf_path.stat()
        key_src = (
            f"{midi_path}|{midi_st.st_mtime_ns}|{midi_st.st_size}|"
            f"{sf_path}|{sf_st.st_mtime_ns}|{sf_st.st_size}|"
            f"{bank}|{preset}|{gain:.4f}|{int(reverb)}|{int(is_source)}|{RENDER_VERSION}"
        )
        cache_key = hashlib.sha256(key_src.encode("utf-8")).hexdigest()[:24]
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        out_path = self.cache_dir / f"{cache_key}.wav"

        if out_path.is_file():
            try:
                os.utime(out_path, None)
            except OSError:
                pass
            return out_path

        with self._synth_lock:
            # Double-check after acquiring lock in case another request just finished rendering it
            if out_path.is_file():
                return out_path
            loaded = self._ensure_loaded_locked(sf_path)
            chosen_bank, chosen_preset = self._pick_preset(loaded.presets, bank, preset)
            audio = self._render_locked(
                loaded,
                midi_path,
                bank=chosen_bank,
                preset=chosen_preset,
                gain=gain,
                reverb=reverb,
                is_source=is_source,
            )

        tmp_path = self.cache_dir / f".{cache_key}.{uuid.uuid4().hex}.wav"
        try:
            sf.write(str(tmp_path), audio, SAMPLE_RATE, subtype="PCM_16", format="WAV")
            os.replace(tmp_path, out_path)
        finally:
            tmp_path.unlink(missing_ok=True)
        self._prune_cache()
        return out_path

    def render_midi_to_mp3(
        self, midi_path: Path, *, is_source: bool = False, bitrate: str = "320k"
    ) -> Path:
        """Render a MIDI file with the active SoundFont and return the cached MP3 path."""
        wav_path = self.render_midi_to_wav(midi_path, is_source=is_source)
        mp3_path = wav_path.with_suffix(".mp3")
        if mp3_path.is_file():
            try:
                if mp3_path.stat().st_mtime_ns >= wav_path.stat().st_mtime_ns:
                    os.utime(mp3_path, None)
                    return mp3_path
            except OSError:
                pass
        with self._mp3_lock:
            if mp3_path.is_file():
                try:
                    if mp3_path.stat().st_mtime_ns >= wav_path.stat().st_mtime_ns:
                        return mp3_path
                except OSError:
                    pass
            transcode_wav_to_mp3(wav_path, mp3_path, bitrate=bitrate)
        self._prune_cache()
        return mp3_path

    def _render_locked(
        self,
        loaded: _LoadedSynth,
        midi_path: Path,
        *,
        bank: int,
        preset: int,
        gain: float,
        reverb: bool,
        is_source: bool,
    ) -> np.ndarray:
        assert self._lib is not None
        lib = self._lib
        synth = loaded.synth

        lib.fluid_synth_system_reset(synth)
        lib.fluid_synth_set_gain(synth, ctypes.c_float(gain))
        if hasattr(lib, "fluid_synth_reverb_on"):
            lib.fluid_synth_reverb_on(synth, -1, 1 if reverb else 0)
        if hasattr(lib, "fluid_synth_chorus_on"):
            lib.fluid_synth_chorus_on(synth, -1, 0)
        lib.fluid_synth_program_select(synth, 0, loaded.sfid, bank, preset)

        mid = mido.MidiFile(str(midi_path))
        chunks: list[np.ndarray] = []

        def render_frames(count: int) -> None:
            remaining = count
            while remaining > 0:
                step = min(remaining, MAX_WRITE_FRAMES)
                buf = np.empty((step, 2), dtype=np.float32)
                ptr = buf.ctypes.data
                lib.fluid_synth_write_float(synth, step, ptr, 0, 2, ptr, 1, 2)
                chunks.append(buf)
                remaining -= step

        pos_sec = 0.0
        rendered_samples = 0
        # For source MIDI auditioning (multi-track -> single piano channel), only forward pedal CCs
        # so per-track volume/pan/program messages don't clobber each other on channel 0.
        allowed_ccs = {64, 66, 67} if is_source else {1, 7, 11, 64, 66, 67}

        for msg in mid:
            if msg.time > 0:
                pos_sec += msg.time
                target_samples = int(round(pos_sec * SAMPLE_RATE))
                delta = target_samples - rendered_samples
                if delta > 0:
                    render_frames(delta)
                    rendered_samples += delta
            if msg.is_meta:
                continue
            if is_source and getattr(msg, "channel", None) == 9:
                continue
            mtype = msg.type
            if mtype == "note_on":
                if msg.velocity > 0:
                    lib.fluid_synth_noteon(synth, 0, int(msg.note), int(msg.velocity))
                else:
                    lib.fluid_synth_noteoff(synth, 0, int(msg.note))
            elif mtype == "note_off":
                lib.fluid_synth_noteoff(synth, 0, int(msg.note))
            elif mtype == "control_change":
                if msg.control in allowed_ccs:
                    lib.fluid_synth_cc(synth, 0, int(msg.control), int(msg.value))
            elif mtype == "pitchwheel" and not is_source:
                lib.fluid_synth_pitch_bend(synth, 0, int(msg.pitch) + 8192)

        # Release sustain & notes cleanly and let resonance/reverb ring out
        lib.fluid_synth_cc(synth, 0, 64, 0)
        lib.fluid_synth_all_notes_off(synth, 0)
        render_frames(int(round(TAIL_SECONDS * SAMPLE_RATE)))

        if not chunks:
            return np.zeros((SAMPLE_RATE // 10, 2), dtype=np.float32)

        audio = np.concatenate(chunks, axis=0)
        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        if peak > 0.95:
            audio *= 0.92 / peak
        return audio

    def _prune_cache(self) -> None:
        try:
            files = sorted(
                (p for p in self.cache_dir.iterdir() if p.is_file() and p.suffix.lower() in (".wav", ".mp3")),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
        except OSError:
            return
        total = 0
        for idx, fp in enumerate(files):
            try:
                size = fp.stat().st_size
            except OSError:
                continue
            total += size
            if idx >= MAX_CACHE_FILES or total > MAX_CACHE_BYTES:
                fp.unlink(missing_ok=True)
