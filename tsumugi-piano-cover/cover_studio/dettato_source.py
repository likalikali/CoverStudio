"""Convert a Dettato performance into the standard Cover Studio source format."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from symusic import Score

from piano_cover.metadata import set_sheetsage_beats
from piano_cover.source import INSTRUMENTS, parse_chord, source_instrument_id

FORMAT_VERSION = 1


def _split_voice(track, sung):
    """Keep uncertain notes as lead. Split only simultaneous, supported backing parts."""
    if not sung or not track.notes:
        return None

    def overlap(a, b, c, d):
        return max(0, min(b, d) - max(a, c))

    # Anchor only the part of a Dettato note confirmed by SheetSage. A different
    # pitch alone is insufficient evidence of harmony (vibrato, octave errors).
    anchors = []
    for n in track.notes:
        for start, end, pitch in sung:
            if start >= n.end:
                break
            if pitch == n.pitch and overlap(start, end, n.time, n.end) >= min(0.08, n.duration * 0.5):
                anchors.append((max(start, n.time), min(end, n.end), pitch))
    if not anchors:
        return None
    harmony = track.copy()
    harmony.name = "vocal_harmony"
    harmony.notes.clear()
    lead = []
    for n in track.notes:
        backing = any(
            abs(n.pitch - pitch) >= 2 and overlap(start, end, n.time, n.end) >= max(0.05, n.duration * 0.5)
            for start, end, pitch in anchors
        )
        if backing:
            harmony.notes.append(n.copy())
        else:
            lead.append(n.copy())
    if not harmony.notes or not lead:
        return None
    track.notes.clear()
    track.notes.extend(lead)
    return harmony


def prepare_tracks(score, annotation: dict) -> None:
    sung = sorted(
        (n["start"], n["end"], n["pitch"]) for n in annotation.get("melody", []) if n["track"] == 0
    )
    extra = []
    for track in score.tracks:
        name = track.name.strip()
        track.name = INSTRUMENTS[source_instrument_id(name, track.program, track.is_drum, dettato=True)]
        if name == "voice" and track.name == "melody":
            harmony = _split_voice(track, sung)
            if harmony is not None:
                extra.append(harmony)
    score.tracks.extend(extra)


def _events(score):
    return Counter((t.is_drum, t.program, n.pitch, n.velocity) for t in score.tracks for n in t.notes)


def finish_source(raw: Path, annotation: dict, output: Path, predict_harmony, log) -> dict:
    """Build and verify in temporary storage before replacing the project's source."""
    score = Score(str(raw)).to("second")
    original = _events(score)
    if not original:
        raise RuntimeError("Dettato 未识别到音符，请检查音源或更换转录方式")
    prepare_tracks(score, annotation)
    log("Dettato · " + " / ".join(f"{t.name} {len(t.notes)}" for t in score.tracks))
    # The shared MIDI model uses track names. Read back just its predictions,
    # never its re-exported performance or tempo map.
    score.ticks_per_quarter = 960
    pitched = any(not t.is_drum and t.notes for t in score.tracks)
    if pitched and predict_harmony is not None:
        model_input = output.with_name("harmony-input.mid")
        score.dump_midi(str(model_input))
        predicted = Score(str(predict_harmony(model_input))).to("second")
        for block in ("markers", "key_signatures"):
            events = getattr(predicted, block)
            if events and not getattr(score, block):
                getattr(score, block).extend([event.copy() for event in events])
    elif pitched:
        log("未配置和弦模型，保留 Dettato 音符及 SheetSage 节拍，跳过和弦和调性预测")
    mapped = set_sheetsage_beats(score, annotation)
    score.dump_midi(str(output))
    saved = Score(str(output)).to("second")
    if _events(saved) != original:
        raise RuntimeError("Dettato 转换后音符、乐器或力度发生变化，未替换原曲 MIDI")
    chords = sum(parse_chord(m.text) is not None for m in saved.markers)
    keys = len(saved.key_signatures)
    log(f"Dettato · {sum(original.values())} 音符 · {chords} 和弦标记 · {keys} 调性标记")
    return {
        "dettato_version": FORMAT_VERSION,
        "harmony_pending": pitched and predict_harmony is None,
        "chords": chords,
        "keys": keys,
        "beat_mapped": mapped,
    }
