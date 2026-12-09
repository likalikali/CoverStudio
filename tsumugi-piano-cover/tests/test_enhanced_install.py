import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "enhanced_install", Path(__file__).resolve().parents[2] / "enhanced_transcription.py"
)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


def test_seed_copies_nested_weights_without_overwriting_existing(tmp_path):
    stable, enhanced = tmp_path / "stable", tmp_path / "enhanced"
    for name, payload in (("checkpoints/best_model.pth", b"weights"),
                          ("beat_chord_checkpoints/midi_frame/beat.pth", b"beat"),
                          ("checkpoints/empty.pth", b"")):
        source = stable / name
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes(payload)
    assert installer.seed_checkpoints(stable, enhanced) == 2
    copied = enhanced / "checkpoints/best_model.pth"
    assert copied.read_bytes() == b"weights"
    copied.write_bytes(b"custom")
    assert installer.seed_checkpoints(stable, enhanced) == 0
    assert copied.read_bytes() == b"custom"
    assert (stable / "checkpoints/best_model.pth").read_bytes() == b"weights"
    assert not list(enhanced.rglob("*.tmp"))


def test_find_gm_soundfont_prefers_gm_and_skips_piano_only(tmp_path, monkeypatch):
    monkeypatch.delenv("TSUMUGI_SOUNDFONT_PATH", raising=False)
    monkeypatch.delenv("COVERSTUDIO_SOUNDFONT_DIR", raising=False)
    sf_dir = tmp_path / "SoundFonts"
    sf_dir.mkdir()
    piano = sf_dir / "BestPiano.sf2"
    piano.write_bytes(b"0" * (installer.MIN_GM_SOUNDFONT_BYTES + 10))
    assert installer.find_gm_soundfont(enhanced_dir=tmp_path / "enhanced", search_dirs=[sf_dir]) is None

    gm = sf_dir / "Timbres of Heaven (XGM) 4.00(G).sf2"
    gm.write_bytes(b"0" * (installer.MIN_GM_SOUNDFONT_BYTES + 10))
    assert installer.find_gm_soundfont(enhanced_dir=tmp_path / "enhanced", search_dirs=[sf_dir]) == gm.resolve()

    cached = tmp_path / "enhanced" / "checkpoints" / "soundfonts" / "MuseScore_General.sf2"
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(b"0" * (installer.MIN_GM_SOUNDFONT_BYTES + 10))
    assert installer.find_gm_soundfont(enhanced_dir=tmp_path / "enhanced", search_dirs=[sf_dir]) == cached.resolve()


def test_find_gm_soundfont_honors_env_override(tmp_path, monkeypatch):
    custom = tmp_path / "custom.sf2"
    custom.write_bytes(b"0" * (installer.MIN_GM_SOUNDFONT_BYTES + 10))
    monkeypatch.setenv("TSUMUGI_SOUNDFONT_PATH", str(custom))
    assert installer.find_gm_soundfont(search_dirs=[]) == custom.resolve()


def test_find_fluidsynth_executable_honors_env_override(tmp_path, monkeypatch):
    exe = tmp_path / "fluidsynth.exe"
    exe.write_bytes(b"stub")
    monkeypatch.setenv("TSUMUGI_FLUIDSYNTH_PATH", str(exe))
    assert installer.find_fluidsynth_executable(search_roots=[]) == exe.resolve()


def test_resolve_profile_auto_priority(tmp_path, monkeypatch):
    import sys

    repo_root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(repo_root))
    spec_win = importlib.util.spec_from_file_location("windows_cover_studio_test", repo_root / "windows_cover_studio.py")
    win = importlib.util.module_from_spec(spec_win)
    spec_win.loader.exec_module(win)

    import enhanced_transcription as et

    stable_dir = tmp_path / "stable"
    enhanced_dir = tmp_path / "enhanced"
    enhanced_py = enhanced_dir / ".venv" / "Scripts" / "python.exe"
    monkeypatch.setattr(win, "TSUMUGI", stable_dir)
    monkeypatch.setattr(win, "TSUMUGI_PY", stable_dir / "python.exe")
    monkeypatch.setattr(et, "runtime_paths", lambda: (enhanced_dir, enhanced_py))
    monkeypatch.setattr(et, "seed_checkpoints", lambda _s, _e: 0)

    # 1. No enhanced runtime -> auto falls back to stable
    prof, rdir, _rpy, env = win.resolve_profile("auto")
    assert prof == "stable"
    assert rdir == stable_dir
    assert env == {}

    # 2. Enhanced runtime ready, no FluidSynth/GM SF2 -> auto selects vocals
    enhanced_py.parent.mkdir(parents=True, exist_ok=True)
    enhanced_py.write_bytes(b"py")
    (enhanced_dir / ".coverstudio-ready").write_text("ok", encoding="utf-8")
    monkeypatch.setattr(et, "find_fluidsynth_executable", lambda: None)
    monkeypatch.setattr(et, "find_gm_soundfont", lambda _d=None: None)
    prof, rdir, _rpy, env = win.resolve_profile("auto")
    assert prof == "vocals"
    assert rdir == enhanced_dir
    assert env == {}

    # 3. Enhanced runtime + FluidSynth + GM SF2 -> auto selects vocals+defrag
    fs = tmp_path / "fluidsynth.exe"
    gm = tmp_path / "MuseScore_General.sf2"
    fs.write_bytes(b"fs")
    gm.write_bytes(b"gm")
    monkeypatch.setattr(et, "find_fluidsynth_executable", lambda: fs)
    monkeypatch.setattr(et, "find_gm_soundfont", lambda _d=None: gm)
    prof, rdir, _rpy, env = win.resolve_profile("auto")
    assert prof == "vocals+defrag"
    assert env["TSUMUGI_FLUIDSYNTH_PATH"] == str(fs)
    assert env["TSUMUGI_SOUNDFONT_PATH"] == str(gm)

    # 4. Explicit stable still overrides auto
    prof, rdir, _rpy, env = win.resolve_profile("stable")
    assert prof == "stable"
    assert rdir == stable_dir
