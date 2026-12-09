from __future__ import annotations

import json
from pathlib import Path

import mido
import pytest
import torch

from cover_studio.midi_pedal import (
    BACKUP_SUFFIX,
    SUSTAIN_CC,
    repair_missing_pedal,
    undo_pedal_repair,
)


def _make_take_midi(
    path: Path,
    *,
    notes: list[tuple[float, float, int, int]],
    cc64: list[tuple[float, int]] | None = None,
    chords: list[tuple[float, str]] | None = None,
) -> Path:
    mid = mido.MidiFile(ticks_per_beat=480)
    track = mido.MidiTrack()
    mid.tracks.append(track)

    events: list[tuple[int, int, object]] = [(0, 0, mido.MetaMessage("set_tempo", tempo=500_000, time=0))]
    for sec, label in chords or []:
        tick = round(sec * 960)
        events.append((tick, 1, mido.MetaMessage("marker", text=label, time=0)))
    for sec, val in cc64 or []:
        tick = round(sec * 960)
        events.append((tick, 2, mido.Message("control_change", channel=0, control=SUSTAIN_CC, value=val, time=0)))
    for start, end, pitch, vel in notes:
        events.append((round(start * 960), 3, mido.Message("note_on", channel=0, note=pitch, velocity=vel, time=0)))
        events.append((round(end * 960), 4, mido.Message("note_off", channel=0, note=pitch, velocity=0, time=0)))
    events.sort(key=lambda item: (item[0], item[1]))
    prev = 0
    for tick, _prio, msg in events:
        track.append(msg.copy(time=tick - prev))
        prev = tick
    track.append(mido.MetaMessage("end_of_track", time=0))
    mid.save(str(path))
    return path


def _extract_notes_and_cc64(path: Path) -> tuple[list[tuple[int, int, int]], list[tuple[float, int]]]:
    mid = mido.MidiFile(str(path))
    notes = []
    cc64 = []
    tick = 0
    for msg in mid.tracks[0]:
        tick += int(msg.time)
        if msg.type == "note_on" and msg.velocity > 0:
            notes.append((tick, msg.note, msg.velocity))
        elif msg.type == "control_change" and msg.control == SUSTAIN_CC:
            cc64.append((round(tick / 960.0, 3), msg.value))
    return notes, cc64


def test_repair_missing_pedal_fixes_dry_dropout_and_preserves_existing(tmp_path):
    # 0-4s has normal pedal; 4-12s is a dry dropout with short 100ms notes and chord changes at 6s, 8s, 10s.
    notes = []
    for i in range(48):
        t = 0.25 * i
        bass = 45 if t < 6.0 else (47 if t < 8.0 else (48 if t < 10.0 else 43))
        notes.append((t, t + 0.10, bass, 85))
        notes.append((t, t + 0.10, 69, 90))
    existing_cc64 = [(0.05, 127), (2.0, 0), (2.04, 127), (4.0, 0)]
    chords = [(0.0, "A:min"), (4.0, "F:maj"), (6.0, "G:maj"), (8.0, "C:maj"), (10.0, "G:maj")]
    sheetsage = tmp_path / "sheetsage.json"
    sheetsage.write_text(json.dumps({"bars": [{"start": float(k * 2)} for k in range(7)]}), encoding="utf-8")

    midi_path = _make_take_midi(tmp_path / "cover.mid", notes=notes, cc64=existing_cc64, chords=chords)
    orig_bytes = midi_path.read_bytes()
    orig_notes, _ = _extract_notes_and_cc64(midi_path)

    result = repair_missing_pedal(midi_path, sheetsage_path=sheetsage)
    assert result["gaps_fixed"] == 1
    assert result["added_events"] >= 6
    assert result["coverage_before"] < 40.0
    assert result["coverage_after"] > 80.0
    assert (tmp_path / ("cover.mid" + BACKUP_SUFFIX)).is_file()

    new_notes, new_cc64 = _extract_notes_and_cc64(midi_path)
    # Every single note event is preserved identically.
    assert new_notes == orig_notes
    # Original pedal events in 0-4s remain untouched.
    early_cc = [(t, v) for t, v in new_cc64 if t <= 4.01]
    assert early_cc == [(0.05, 127), (2.0, 0), (2.04, 127), (4.0, 0)]
    # Newly inserted events re-pedal cleanly after 4s and end with pedal up (0).
    assert new_cc64[-1][1] == 0

    # Undo restores original file byte-for-byte.
    undo_stats = undo_pedal_repair(midi_path)
    assert undo_stats["notes"] == len(orig_notes)
    assert midi_path.read_bytes() == orig_bytes
    assert not (tmp_path / ("cover.mid" + BACKUP_SUFFIX)).exists()


def test_repair_missing_pedal_skips_intentional_long_finger_legato(tmp_path):
    # Long 0.9s finger-held notes with no pedal should NOT be flagged as a dry staccato dropout.
    notes = [(float(i), float(i) + 0.9, 60 + (i % 5), 80) for i in range(10)]
    midi_path = _make_take_midi(tmp_path / "cover.mid", notes=notes, cc64=[])
    with pytest.raises(ValueError, match="未检测到"):
        repair_missing_pedal(midi_path)


def test_repair_missing_pedal_releases_across_true_rests(tmp_path):
    # Phrase 1: 0.0-3.0s; Rest: 3.1-4.5s (1.4s silence); Phrase 2: 4.5-8.0s
    notes = []
    for i in range(12):
        t = 0.25 * i
        notes.append((t, t + 0.10, 60, 80))
    for i in range(14):
        t = 4.5 + 0.25 * i
        notes.append((t, t + 0.10, 64, 80))
    midi_path = _make_take_midi(tmp_path / "cover.mid", notes=notes, cc64=[])
    result = repair_missing_pedal(midi_path)
    assert result["gaps_fixed"] == 1
    _, cc64 = _extract_notes_and_cc64(midi_path)
    # Pedal must be OFF during the middle of the rest (at 3.8s).
    state_at_rest = 0
    for t, val in cc64:
        if t <= 3.8:
            state_at_rest = val
    assert state_at_rest == 0


def test_local_sampler_pedal_on_bias_respects_grammar():
    from piano_ar.config import ModelConfig
    from piano_ar.model import LocalSampler, PianoARModel
    from piano_ar.tokenizer import PEDAL_ON, PianoTokenizer

    tok = PianoTokenizer()
    cfg = ModelConfig(dim=32, heads=2, summary_layers=1, global_layers=1, local_layers=1, num_channels=2)
    model = PianoARModel(cfg, tok).eval()
    sampler = LocalSampler(model, tok, graph=False)

    context = torch.zeros(1, cfg.dim)
    # Pedal already DOWN: even with huge pedal_on_bias, grammar must forbid PEDAL_ON.
    seq_down, _, _ = sampler.sample_patch(
        context,
        {},
        torch.tensor([True]),
        guide=lambda x: x,
        temperature=1.0,
        top_p=0.95,
        allow_eos=False,
        pedal_on_bias=torch.tensor([50.0]),
    )
    assert PEDAL_ON not in seq_down[0].tolist()

    # Pedal OFF with strong positive pedal_on_bias: model should sample PEDAL_ON cleanly.
    seq_up, _, _ = sampler.sample_patch(
        context,
        {},
        torch.tensor([False]),
        guide=lambda x: x,
        temperature=0.0,
        top_p=1.0,
        allow_eos=False,
        pedal_on_bias=torch.tensor([50.0]),
    )
    assert PEDAL_ON in seq_up[0].tolist()
