from __future__ import annotations

import io
from pathlib import Path

import mido
import numpy as np
import pytest

sf = pytest.importorskip("soundfile")
TestClient = pytest.importorskip("fastapi.testclient").TestClient

from cover_studio.app import create_app
from cover_studio.engine import Engine
from cover_studio.project import Project
from cover_studio.soundfont import SAMPLE_RATE, SoundFontService, convert_wav_bytes_to_mp3, find_ffmpeg_executable

SOUNDFONTS_DIR = Path(r"D:\030200_MuiscProject\SoundFonts")
SMALL_SF2 = SOUNDFONTS_DIR / "Marimba_only_FromTimbres.sf2"
HARP_SF2 = SOUNDFONTS_DIR / "ShuQin_Harp.sf2"
BEST_PIANO_SF2 = SOUNDFONTS_DIR / "BestPiano.sf2"


def _make_midi(path: Path, *, with_drums: bool = False) -> Path:
    mid = mido.MidiFile(ticks_per_beat=480)
    track = mido.MidiTrack()
    mid.tracks.append(track)
    track.append(mido.MetaMessage("set_tempo", tempo=500000, time=0))
    track.append(mido.Message("control_change", channel=0, control=64, value=127, time=0))
    for note in (60, 64, 67):
        track.append(mido.Message("note_on", channel=0, note=note, velocity=96, time=0))
    track.append(mido.Message("note_off", channel=0, note=60, velocity=0, time=480))
    track.append(mido.Message("note_off", channel=0, note=64, velocity=0, time=0))
    track.append(mido.Message("note_off", channel=0, note=67, velocity=0, time=0))
    track.append(mido.Message("control_change", channel=0, control=64, value=0, time=120))
    if with_drums:
        drum_track = mido.MidiTrack()
        mid.tracks.append(drum_track)
        drum_track.append(mido.Message("note_on", channel=9, note=36, velocity=110, time=0))
        drum_track.append(mido.Message("note_off", channel=9, note=36, velocity=0, time=240))
    mid.save(str(path))
    return path


def _make_client(tmp_path: Path) -> TestClient:
    engine = Engine(models=[], device="cpu")
    app = create_app(tmp_path, engine)
    return TestClient(app)


def test_soundfont_validation_and_folders(tmp_path: Path):
    svc = SoundFontService(tmp_path)
    try:
        desc = svc.describe()
        assert desc["mode"] == "builtin"
        assert desc["version"] == "builtin"

        # Invalid file path and extension
        with pytest.raises(ValueError):
            svc.select(mode="soundfont", path=str(tmp_path / "missing.sf2"))
        bad_file = tmp_path / "not_sf.txt"
        bad_file.write_text("hi", encoding="utf-8")
        with pytest.raises(ValueError):
            svc.select(mode="soundfont", path=str(bad_file))

        # Folder management
        folder = tmp_path / "my_sf"
        folder.mkdir()
        after_add = svc.add_folder(str(folder))
        assert str(folder.resolve()) in after_add["folders"]
        after_rm = svc.remove_folder(str(folder))
        assert str(folder.resolve()) not in after_rm["folders"]
    finally:
        svc.close()


@pytest.mark.skipif(not SMALL_SF2.is_file(), reason="Local sample SoundFont not present")
def test_soundfont_select_render_cache_and_api(tmp_path: Path):
    src_mid = _make_midi(tmp_path / "src.mid", with_drums=True)
    p = Project.create(tmp_path, "Test Song", midi=src_mid)
    takes = p.new_takes(
        1,
        {
            "params": {},
            "model": {"id": "test", "label": "Test"},
            "seed": 1,
            "count": 1,
            "continue_from": None,
        },
    )
    tid = takes[0]["id"]
    _make_midi(p.take_midi(tid))
    p.update_take(tid, state="done", duration=1.5, notes=3)

    with _make_client(tmp_path) as client:
        r = client.get("/api/soundfonts")
        assert r.status_code == 200
        info = r.json()
        assert info["available"] is True
        assert info["mode"] == "builtin"

        # Render while builtin -> 400
        r = client.get(f"/api/projects/{p.id}/takes/{tid}/render.wav")
        assert r.status_code == 400

        # Select small SF2
        r = client.post("/api/soundfonts/select", json={"mode": "soundfont", "path": str(SMALL_SF2)})
        assert r.status_code == 200
        selected = r.json()
        assert selected["mode"] == "soundfont"
        assert selected["loaded"] is True
        assert selected["name"] == SMALL_SF2.name
        assert len(selected["presets"]) >= 1

        # Render cover take WAV
        r = client.get(f"/api/projects/{p.id}/takes/{tid}/render.wav")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("audio/wav")
        data, sr = sf.read(io.BytesIO(r.content))
        assert sr == SAMPLE_RATE
        assert data.ndim == 2 and data.shape[1] == 2
        assert float(np.max(np.abs(data))) > 0.01

        # Download mode adds attachment header
        r_dl = client.get(f"/api/projects/{p.id}/takes/{tid}/render.wav?download=1")
        assert r_dl.status_code == 200
        assert "attachment;" in r_dl.headers.get("content-disposition", "")

        # Render cover take MP3 (when ffmpeg is available)
        if find_ffmpeg_executable():
            r_mp3 = client.get(f"/api/projects/{p.id}/takes/{tid}/render.mp3?download=1")
            assert r_mp3.status_code == 200
            assert r_mp3.headers["content-type"].startswith("audio/mpeg")
            assert "attachment;" in r_mp3.headers.get("content-disposition", "")
            assert r_mp3.content[:3] == b"ID3" or (len(r_mp3.content) > 1000 and r_mp3.content[0] == 0xFF)

            # Built-in synth WAV -> MP3 endpoint
            r_conv = client.post("/api/audio/mp3", content=r.content, headers={"Content-Type": "audio/wav"})
            assert r_conv.status_code == 200
            assert r_conv.headers["content-type"].startswith("audio/mpeg")
            assert len(r_conv.content) > 1000

            # Invalid WAV body -> 400
            r_bad = client.post("/api/audio/mp3", content=b"not a wav file", headers={"Content-Type": "audio/wav"})
            assert r_bad.status_code == 400

        # Render source MIDI (filters drums safely)
        r_src = client.get(f"/api/projects/{p.id}/source/render.wav")
        assert r_src.status_code == 200
        src_data, src_sr = sf.read(io.BytesIO(r_src.content))
        assert src_sr == SAMPLE_RATE
        assert float(np.max(np.abs(src_data))) > 0.01

        # Non-(0,0) SF2 automatically falls back to its available preset (e.g. 0:46 for Harp)
        if HARP_SF2.is_file():
            r_harp = client.post("/api/soundfonts/select", json={"mode": "soundfont", "path": str(HARP_SF2)})
            assert r_harp.status_code == 200
            harp = r_harp.json()
            assert harp["preset"] == 46
            r_harp_wav = client.get(f"/api/projects/{p.id}/takes/{tid}/render.wav")
            assert r_harp_wav.status_code == 200
            harp_data, _ = sf.read(io.BytesIO(r_harp_wav.content))
            assert float(np.max(np.abs(harp_data))) > 0.01

        # Switch back to builtin unloads FluidSynth
        r_back = client.post("/api/soundfonts/select", json={"mode": "builtin"})
        assert r_back.status_code == 200
        assert r_back.json()["mode"] == "builtin"
        assert r_back.json()["loaded"] is False


@pytest.mark.skipif(not BEST_PIANO_SF2.is_file(), reason="BestPiano.sf2 not present")
def test_best_piano_sf2_render(tmp_path: Path):
    midi = _make_midi(tmp_path / "chord.mid")
    svc = SoundFontService(tmp_path)
    try:
        state = svc.select(mode="soundfont", path=str(BEST_PIANO_SF2))
        assert state["mode"] == "soundfont"
        assert state["name"] == "BestPiano.sf2"
        assert state["loaded"] is True
        wav = svc.render_midi_to_wav(midi)
        assert wav.is_file()
        data, sr = sf.read(str(wav))
        assert sr == SAMPLE_RATE
        assert data.shape[1] == 2
        assert float(np.max(np.abs(data))) > 0.02
    finally:
        svc.close()


@pytest.mark.skipif(not find_ffmpeg_executable(), reason="FFmpeg not present")
def test_convert_wav_bytes_to_mp3_roundtrip():
    t = np.linspace(0, 0.5, SAMPLE_RATE // 2, endpoint=False, dtype=np.float32)
    tone = 0.25 * np.sin(2.0 * np.pi * 440.0 * t)
    stereo = np.stack([tone, tone], axis=1)
    buf = io.BytesIO()
    sf.write(buf, stereo, SAMPLE_RATE, subtype="PCM_16", format="WAV")
    mp3_bytes = convert_wav_bytes_to_mp3(buf.getvalue())
    assert len(mp3_bytes) > 1000
    assert mp3_bytes[:3] == b"ID3" or mp3_bytes[0] == 0xFF
    with pytest.raises(ValueError):
        convert_wav_bytes_to_mp3(b"invalid")
