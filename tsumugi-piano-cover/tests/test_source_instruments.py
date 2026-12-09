from piano_cover.source import INSTRUMENT_ID, _GM_CLASSES, load_source, source_instrument_id
import mido


def test_gm_program_names_keep_categories():
    for program, entry in _GM_CLASSES.items():
        assert source_instrument_id(entry["name"], int(program), False) == INSTRUMENT_ID[entry["class"]]


def test_roles_drums_and_ambiguous_tracks_are_preserved():
    for name in ("melody", "vocal_harmony", "piano", "other"):
        assert source_instrument_id(name, 65, False) == INSTRUMENT_ID[name]
    assert source_instrument_id("Acoustic Grand Piano", 0, True) == INSTRUMENT_ID["drums"]
    assert source_instrument_id("Other / Merged", 0, False) == INSTRUMENT_ID["other"]
    assert source_instrument_id("custom", 0, False) == INSTRUMENT_ID["other"]


def test_real_midi_gm_track_reaches_source_encoder(tmp_path):
    midi = mido.MidiFile()
    track = mido.MidiTrack()
    midi.tracks.append(track)
    track.extend([mido.MetaMessage("track_name", name=_GM_CLASSES["0"]["name"]),
                  mido.Message("program_change", program=0),
                  mido.Message("note_on", note=60, velocity=85),
                  mido.Message("note_off", note=60, time=480)])
    path = tmp_path / "gm.mid"
    midi.save(path)
    rows, _ = load_source(path, 100)
    assert rows[0].tolist() == [0, 0, 60, 50, 85, INSTRUMENT_ID["piano"]]
