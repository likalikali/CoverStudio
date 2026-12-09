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
