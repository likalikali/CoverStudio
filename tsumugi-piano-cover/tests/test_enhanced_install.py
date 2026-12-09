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
