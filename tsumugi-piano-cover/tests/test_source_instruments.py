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


def test_dettato_labels_use_gm_and_vocal_role_only_for_dettato(tmp_path):
    from cover_studio.midi_view import source_view

    midi = mido.MidiFile()
    parts = [
        ("voice", 52, "melody"), ("electric bass", 33, "electric_bass"),
        ("electric guitar", 26, "electric_guitar_clean"), ("flute", 73, "flute_pipe"),
        ("trumpet", 56, "brass"), ("string ensemble", 44, "strings"),
        ("synth voice", 54, "choir"), ("Drums", 0, "drums"),
    ]
    for i, (name, program, _) in enumerate(parts):
        channel = 9 if name == "Drums" else i
        track = midi.add_track(name)
        track.extend([
            mido.Message("program_change", channel=channel, program=program),
            mido.Message("note_on", channel=channel, note=60+i, velocity=85),
            mido.Message("note_off", channel=channel, note=60+i, time=480),
        ])
    path = tmp_path / "source.mid"
    midi.save(path)
    before, _ = load_source(path, 100)
    after, _ = load_source(path, 100, dettato=True)
    assert sorted(before[:, :5].tolist()) == sorted(after[:, :5].tolist())
    assert {row[2]: row[5] for row in after} == {
        60+i: INSTRUMENT_ID[role] for i, (_, _, role) in enumerate(parts)
    }
    assert source_instrument_id("voice", 52, False) == INSTRUMENT_ID["other"]
    view = source_view(path, dettato=True)
    assert {n[2]: view["groups"][n[4]] for n in view["notes"] if n[2] <= 62} == {
        60: "melody", 61: "bass", 62: "guitar",
    }
