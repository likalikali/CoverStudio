import json
from pathlib import Path

import mido
import pytest

from cover_studio.engine import Engine, TsumugiSetup
from cover_studio.project import Project


def test_switch_transcriber(tmp_path, monkeypatch):
    audio = tmp_path / "测试 audio.1.wav"
    audio.touch()
    project = Project.create(tmp_path, "song", audio)
    monkeypatch.setenv("DETTATO_DIR", str(tmp_path))
    engine = Engine([], tsumugi=TsumugiSetup(tmp_path, tmp_path / "python", device="cpu"))
    monkeypatch.setattr(engine, "unload", lambda: None)
    annotation = project.dir / "sheetsage.json"
    annotation.write_text(json.dumps({"audio_sha1": project.data["audio_sha1"], "melody": []}))
    monkeypatch.setattr(engine, "_sheetsage", lambda *_: annotation)
    beats = []
    monkeypatch.setattr(engine, "_source_beats", lambda p, *_: beats.append(p.data["source"]["origin"]))

    def transcribe(**kwargs):
        engine.transcribe(project, lambda *_: None, lambda: False, lambda _: None, **kwargs)

    with pytest.raises(RuntimeError, match="Dettato"):
        transcribe(backend="dettato")
    engine.dettato_python.parent.mkdir(parents=True)
    engine.dettato_python.touch()
    for stage in ("dettato", "dettato-drums", "dettato-evidence", "dettato-grouper"):
        folder = tmp_path / "weights" / stage
        folder.mkdir(parents=True)
        (folder / "config.json").touch()
        (folder / "model.safetensors").touch()

    def run(command, cwd, env, out, name, *_):
        if name == "Dettato":
            assert command[0] == str(engine.dettato_python)
            assert command[command.index("-m") + 1] == "dettato"
            assert Path(env["DETTATO_WEIGHTS"]) == tmp_path / "weights"
            assert command[-2:] == ["--device", "cpu"]
            assert out == Path(command[command.index("-o") + 1]) / "测试 audio.1.mid"
        if name == "和弦与调性分析":
            assert project.data["source"]["origin"] == "tsumugi"
            beats.append("dettato")
            midi = mido.MidiFile()
            track = midi.add_track()
            track.append(mido.MetaMessage("marker", text="C:m7"))
            track.append(mido.MetaMessage("key_signature", key="Cm"))
            midi.save(out)
            return
        midi = mido.MidiFile()
        track = midi.add_track()
        if len(beats) < 2:
            track.append(mido.Message("note_on", note=60))
            track.append(mido.Message("note_off", note=60, time=480))
        midi.save(out)

    monkeypatch.setattr(engine, "_run_transcriber", run)
    transcribe()
    assert project.data["source"]["transcription_profile"] == "stable"
    transcribe(backend="dettato")
    assert beats == ["tsumugi", "dettato"]
    assert "transcription_profile" not in project.data["source"]
    assert project.data["source"]["chords"] == project.data["source"]["keys"] == 1
    engine.upgrade_dettato(project, lambda *_: None, lambda: False, print)
    assert beats == ["tsumugi", "dettato"]
    original = project.source_path.read_bytes()
    with pytest.raises(RuntimeError, match="Dettato"):
        transcribe(backend="dettato")
    assert project.source_path.read_bytes() == original


def test_legacy_source_upgrade_and_cancellation(tmp_path, monkeypatch):
    from cover_studio.engine import Cancelled
    from piano_cover.source import INSTRUMENT_ID, load_source

    audio = tmp_path / "song.wav"
    audio.touch()
    project = Project.create(tmp_path, "old", audio)
    midi = mido.MidiFile()
    voice = midi.add_track("voice")
    voice.extend([
        mido.Message("program_change", program=52),
        mido.Message("note_on", note=60, velocity=80),
        mido.Message("note_on", note=64, velocity=75),
        mido.Message("note_off", note=60, time=480),
        mido.Message("note_off", note=64),
        mido.Message("note_on", note=67, velocity=77),
        mido.Message("note_off", note=67, time=480),
    ])
    raw = tmp_path / "raw.mid"
    midi.save(raw)
    project.set_source(raw, "dettato")
    annotation = project.dir / "sheetsage.json"
    annotation.write_text(json.dumps({
        "audio_sha1": project.data["audio_sha1"],
        "beats": [0, .5, 1, 1.5], "bars": [{"start": 0, "beats": 4, "unit": 4}],
        "melody": [{"track": 0, "pitch": 60, "start": 0, "end": .5},
                   {"track": 1, "pitch": 66, "start": .5, "end": 1}],
    }))
    engine = Engine([])
    monkeypatch.setattr(engine, "_sheetsage", lambda *_: annotation)
    engine.upgrade_dettato(project, print, lambda: False, print)
    assert project.data["source"]["harmony_pending"]
    assert (project.dir / "source.before_dettato_upgrade.mid").read_bytes() == raw.read_bytes()
    rows, _ = load_source(project.source_path, 100)
    assert {r[2]: r[5] for r in rows if r[1] == 0} == {
        60: INSTRUMENT_ID["melody"], 64: INSTRUMENT_ID["vocal_harmony"], 67: INSTRUMENT_ID["melody"],
    }
    assert project.data["source"]["beats"] == "sheetsage"
    engine.tsumugi = TsumugiSetup(tmp_path, tmp_path / "python")
    before = project.source_path.read_bytes()
    def stop(*args):
        raise Cancelled()

    monkeypatch.setattr(engine, "_run_transcriber", stop)
    with pytest.raises(Cancelled):
        engine.upgrade_dettato(project, print, lambda: False, print)
    assert project.source_path.read_bytes() == before
    assert project.data["source"]["harmony_pending"]
