"""Repair missing sustain-pedal (CC64) stretches in a finished take's MIDI.

Autoregressive piano cover models track sustain-pedal state across bars. When a
bar ends with PEDAL_OFF and the next bar misses PEDAL_ON, the decoder can get
stuck in a dry no-pedal regime for 15-50 seconds even though the generated raw
key holds remain short (~130 ms) and rely on pedal sustain.

This post-processing module detects abnormal dry pedal-dropout intervals while
leaving all existing pedal sections and EVERY note event completely untouched.
Inside each detected dropout, it inserts musical re-pedaling (CC64 0 -> 127)
aligned to harmonic chord changes, bar downbeats, and left-hand bass root shifts,
releasing cleanly across true musical rests.

A one-level backup (``cover.mid.pre_pedal.bak``) is written next to the MIDI
before modification so the repair can be undone.
"""

from __future__ import annotations

import bisect
import json
import os
import shutil
from pathlib import Path

import mido

from .midi_repair import midi_duration_seconds
from .midi_trim import take_midi_stats

BACKUP_SUFFIX = ".pre_pedal.bak"
SUSTAIN_CC = 64
DRUM_CHANNEL = 9

DEFAULT_MIN_GAP_SECONDS = 2.0
DEFAULT_MIN_GAP_NOTES = 4
DEFAULT_MAX_MEDIAN_DURATION = 0.35
DEFAULT_SHORT_NOTE_THRESHOLD = 0.18
DEFAULT_SHORT_NOTE_RATIO = 0.30
REST_SPLIT_SECONDS = 0.55
MIN_REPEDAL_INTERVAL = 0.45
BASS_PITCH_MAX = 54


def _tempo_map(midi: mido.MidiFile) -> tuple[list[tuple[int, float, int]], int]:
    """Return ([(tick, seconds, us_per_beat), ...], ticks_per_beat)."""
    tpb = midi.ticks_per_beat
    segments: list[tuple[int, float, int]] = [(0, 0.0, 500_000)]
    tick = 0
    last_tick, last_sec, tempo = 0, 0.0, 500_000
    for msg in mido.merge_tracks(midi.tracks):
        tick += int(msg.time)
        if msg.type == "set_tempo":
            sec = last_sec + (tick - last_tick) * tempo / (tpb * 1_000_000)
            if tick == segments[-1][0]:
                segments[-1] = (tick, sec, int(msg.tempo))
            else:
                segments.append((tick, sec, int(msg.tempo)))
            last_tick, last_sec, tempo = tick, sec, int(msg.tempo)
    return segments, tpb


def _tick_to_seconds(segments: list[tuple[int, float, int]], tpb: int, tick: int) -> float:
    i = bisect.bisect_right(segments, tick, key=lambda s: s[0]) - 1
    t0, s0, tempo = segments[max(0, i)]
    return s0 + (tick - t0) * tempo / (tpb * 1_000_000)


def _seconds_to_tick(segments: list[tuple[int, float, int]], tpb: int, seconds: float) -> int:
    seconds = max(0.0, float(seconds))
    i = bisect.bisect_right(segments, seconds, key=lambda s: s[1]) - 1
    t0, s0, tempo = segments[max(0, i)]
    return max(0, t0 + round((seconds - s0) * tpb * 1_000_000 / tempo))


def _extract_chord_changes(midi: mido.MidiFile) -> list[float]:
    """Return timestamps (seconds) where non-empty chord markers change."""
    segments, tpb = _tempo_map(midi)
    raw: list[tuple[float, str]] = []
    for track in midi.tracks:
        tick = 0
        for msg in track:
            tick += int(msg.time)
            if msg.type == "marker":
                text = (msg.text or "").strip()
                if text and text != "N" and ":" in text:
                    raw.append((_tick_to_seconds(segments, tpb, tick), text))
    raw.sort(key=lambda item: item[0])
    changes: list[float] = []
    prev: str | None = None
    for sec, label in raw:
        if label != prev:
            changes.append(sec)
            prev = label
    return changes


def _load_bar_starts(sheetsage_path: Path | None) -> list[float]:
    if sheetsage_path is None or not sheetsage_path.is_file():
        return []
    try:
        data = json.loads(sheetsage_path.read_text(encoding="utf-8"))
        bars = data.get("bars") or []
        return sorted(float(b["start"]) for b in bars if isinstance(b, dict) and "start" in b)
    except Exception:
        return []


def _extract_piano_track_data(
    midi: mido.MidiFile,
    segments: list[tuple[int, float, int]],
    tpb: int,
) -> tuple[int, int, list[tuple[float, float, int, int]], list[tuple[float, int]]]:
    """Find the primary piano track & channel, returning (track_idx, channel, notes, cc64_events)."""
    best_track = 0
    best_channel = 0
    best_count = -1
    for idx, track in enumerate(midi.tracks):
        counts: dict[int, int] = {}
        for msg in track:
            if msg.type == "note_on" and msg.velocity > 0 and msg.channel != DRUM_CHANNEL:
                counts[msg.channel] = counts.get(msg.channel, 0) + 1
        for ch, cnt in counts.items():
            if cnt > best_count:
                best_count = cnt
                best_track = idx
                best_channel = ch

    notes: list[tuple[float, float, int, int]] = []
    cc64: list[tuple[float, int]] = []
    active: dict[int, list[tuple[int, int]]] = {}
    tick = 0
    for msg in midi.tracks[best_track]:
        tick += int(msg.time)
        if msg.type == "control_change" and msg.control == SUSTAIN_CC and msg.channel == best_channel:
            cc64.append((_tick_to_seconds(segments, tpb, tick), int(msg.value)))
        elif msg.type == "note_on" and msg.velocity > 0 and msg.channel == best_channel:
            active.setdefault(int(msg.note), []).append((tick, int(msg.velocity)))
        elif (msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0)) and msg.channel == best_channel:
            stack = active.get(int(msg.note))
            if stack:
                on_tick, vel = stack.pop(0)
                s = _tick_to_seconds(segments, tpb, on_tick)
                e = max(s + 0.005, _tick_to_seconds(segments, tpb, tick))
                notes.append((s, e, int(msg.note), vel))
    notes.sort(key=lambda item: (item[0], item[2]))
    cc64.sort(key=lambda item: item[0])
    return best_track, best_channel, notes, cc64


def _pedal_coverage(cc64: list[tuple[float, int]], duration: float) -> float:
    if duration <= 0:
        return 0.0
    down_t: float | None = None
    total = 0.0
    for t, val in sorted(cc64, key=lambda x: x[0]):
        if val >= 64 and down_t is None:
            down_t = t
        elif val < 64 and down_t is not None:
            total += max(0.0, t - down_t)
            down_t = None
    if down_t is not None:
        total += max(0.0, duration - down_t)
    return min(100.0, 100.0 * total / duration)


def _find_pedal_up_intervals(
    cc64: list[tuple[float, int]],
    start_sec: float,
    end_sec: float,
) -> list[tuple[float, float, bool]]:
    """Return [(gap_start, gap_end, followed_by_existing_pedal_on), ...] across [start_sec, end_sec]."""
    intervals: list[tuple[float, float, bool]] = []
    down = False
    up_since = start_sec
    for t, val in cc64:
        if t < start_sec:
            down = val >= 64
            continue
        if t > end_sec:
            break
        if val >= 64 and not down:
            if t > up_since:
                intervals.append((up_since, t, True))
            down = True
        elif val < 64 and down:
            up_since = t
            down = False
    if not down and end_sec > up_since:
        intervals.append((up_since, end_sec, False))
    return intervals


def _is_dry_dropout(
    gap_notes: list[tuple[float, float, int, int]],
    *,
    min_gap_notes: int,
    max_median_duration: float,
) -> bool:
    if len(gap_notes) < min_gap_notes:
        return False
    durations = sorted(e - s for s, e, _p, _v in gap_notes)
    median_dur = durations[len(durations) // 2]
    short_ratio = sum(1 for d in durations if d < DEFAULT_SHORT_NOTE_THRESHOLD) / len(durations)
    return median_dur < max_median_duration or short_ratio >= DEFAULT_SHORT_NOTE_RATIO


def _split_into_phrases(
    gap_notes: list[tuple[float, float, int, int]],
) -> list[list[tuple[float, float, int, int]]]:
    if not gap_notes:
        return []
    phrases: list[list[tuple[float, float, int, int]]] = [[gap_notes[0]]]
    max_end = gap_notes[0][1]
    for note in gap_notes[1:]:
        if note[0] - max_end >= REST_SPLIT_SECONDS:
            phrases.append([note])
            max_end = note[1]
        else:
            phrases[-1].append(note)
            if note[1] > max_end:
                max_end = note[1]
    return phrases


def _snap_to_onset(target: float, onsets: list[float], tolerance: float = 0.08) -> float:
    if not onsets:
        return target
    idx = bisect.bisect_left(onsets, target)
    best = target
    best_dist = tolerance + 1e-9
    for candidate_idx in (idx - 1, idx):
        if 0 <= candidate_idx < len(onsets):
            dist = abs(onsets[candidate_idx] - target)
            if dist <= best_dist:
                best_dist = dist
                best = onsets[candidate_idx]
    return best


def _plan_phrase_pedal_events(
    phrase: list[tuple[float, float, int, int]],
    *,
    gap_start: float,
    gap_end: float,
    followed_by_pedal: bool,
    chord_changes: list[float],
    bar_starts: list[float],
) -> list[tuple[float, int]]:
    """Build clean syncopated CC64 (0/127) events for one continuous dry phrase."""
    if len(phrase) < 2:
        return []
    ph_start = phrase[0][0]
    ph_end = max(n[1] for n in phrase)
    if ph_end - ph_start < 0.35:
        return []

    onsets = sorted({n[0] for n in phrase})
    lo_bound = ph_start + 0.35
    hi_bound = min(ph_end - 0.15, gap_end - 0.12)

    # 1. Gather harmonic (chord) and metric (bar) change boundaries inside the phrase.
    raw_bounds: list[float] = []
    for t in chord_changes:
        if lo_bound <= t <= hi_bound:
            raw_bounds.append(t)
    for t in bar_starts:
        if lo_bound <= t <= hi_bound:
            raw_bounds.append(t)

    # Fallback when neither chords nor bars are available: gentle ~2.0s grid.
    if not raw_bounds and (ph_end - ph_start) > 2.2:
        t = ph_start + 2.0
        while t <= hi_bound:
            raw_bounds.append(t)
            t += 2.0

    # Snap boundaries to actual note attacks and enforce minimum re-pedal spacing.
    raw_bounds.sort()
    boundaries: list[float] = []
    for t in raw_bounds:
        snapped = _snap_to_onset(t, onsets)
        if not (lo_bound <= snapped <= hi_bound):
            continue
        if boundaries and snapped - boundaries[-1] < MIN_REPEDAL_INTERVAL:
            continue
        boundaries.append(snapped)

    # 2. Split any long span (>= 1.6s) where the left-hand bass pitch class clearly changes.
    spans = [ph_start, *boundaries, ph_end]
    extra_bounds: list[float] = []
    for a, b in zip(spans, spans[1:]):
        if b - a < 1.6:
            continue
        bass_notes = [(s, p % 12) for s, _e, p, _v in phrase if a <= s < b and p <= BASS_PITCH_MAX]
        if len(bass_notes) < 2:
            continue
        first_pc = bass_notes[0][1]
        mid_lo = a + 0.30 * (b - a)
        mid_hi = a + 0.78 * (b - a)
        for s, pc in bass_notes[1:]:
            if mid_lo <= s <= mid_hi and pc != first_pc:
                extra_bounds.append(s)
                break

    if extra_bounds:
        merged = sorted(boundaries + extra_bounds)
        boundaries = []
        for t in merged:
            if boundaries and t - boundaries[-1] < MIN_REPEDAL_INTERVAL:
                continue
            boundaries.append(t)

    # 3. Emit syncopated legato pedal events:
    #    - press right after the first attack of the phrase
    #    - lift slightly before/at each boundary, re-press 35ms after the new attack
    #    - lift cleanly at phrase end (or right before existing pedal resumes at gap_end)
    events: list[tuple[float, int]] = []
    first_down = max(gap_start + 0.015, ph_start + 0.025)
    release_limit = (gap_end - 0.03) if followed_by_pedal else min(gap_end, ph_end + 0.14)
    if first_down >= release_limit - 0.08:
        return []

    events.append((first_down, 127))
    last_down = first_down

    for b_time in boundaries:
        lift_t = max(last_down + 0.08, b_time - 0.015)
        press_t = b_time + 0.035
        if press_t >= release_limit - 0.06:
            break
        events.append((lift_t, 0))
        events.append((press_t, 127))
        last_down = press_t

    final_lift = max(last_down + 0.06, min(release_limit, ph_end + 0.12))
    events.append((final_lift, 0))
    return events


def repair_missing_pedal(
    midi_path: str | Path,
    *,
    source_path: str | Path | None = None,
    sheetsage_path: str | Path | None = None,
    min_gap_seconds: float = DEFAULT_MIN_GAP_SECONDS,
    min_gap_notes: int = DEFAULT_MIN_GAP_NOTES,
    max_median_duration: float = DEFAULT_MAX_MEDIAN_DURATION,
) -> dict:
    """Insert musical sustain-pedal (CC64) events into abnormal dry pedal-dropout intervals.

    Existing notes and existing pedal regions are preserved untouched. Writes a
    single-level backup next to ``midi_path`` for undo.
    """
    path = Path(midi_path)
    midi = mido.MidiFile(str(path))
    segments, tpb = _tempo_map(midi)
    duration = max(midi_duration_seconds(path), float(midi.length))
    track_idx, channel, notes, cc64 = _extract_piano_track_data(midi, segments, tpb)
    if not notes:
        raise ValueError("MIDI 中没有可处理的钢琴音符")

    first_note_t = notes[0][0]
    last_note_end = max(n[1] for n in notes)
    coverage_before = _pedal_coverage(cc64, duration)

    chord_changes = _extract_chord_changes(midi)
    if not chord_changes and source_path is not None and Path(source_path).is_file():
        chord_changes = _extract_chord_changes(mido.MidiFile(str(source_path)))
    bar_starts = _load_bar_starts(Path(sheetsage_path) if sheetsage_path is not None else None)

    up_intervals = _find_pedal_up_intervals(cc64, first_note_t, min(duration, last_note_end + 0.2))
    planned_events: list[tuple[float, int]] = []
    gaps_fixed = 0

    for gap_start, gap_end, followed_by_pedal in up_intervals:
        if gap_end - gap_start < min_gap_seconds:
            continue
        gap_notes = [n for n in notes if gap_start - 0.02 <= n[0] < gap_end - 0.02]
        if not _is_dry_dropout(
            gap_notes,
            min_gap_notes=min_gap_notes,
            max_median_duration=max_median_duration,
        ):
            continue
        gap_events: list[tuple[float, int]] = []
        for phrase in _split_into_phrases(gap_notes):
            gap_events.extend(
                _plan_phrase_pedal_events(
                    phrase,
                    gap_start=gap_start,
                    gap_end=gap_end,
                    followed_by_pedal=followed_by_pedal,
                    chord_changes=chord_changes,
                    bar_starts=bar_starts,
                )
            )
        if gap_events:
            planned_events.extend(gap_events)
            gaps_fixed += 1

    if not planned_events:
        raise ValueError("当前 Take 未检测到明显的漏踩踏板干碎段落，无需补齐")

    # Merge new CC64 events into the primary piano track without altering any existing events.
    orig_track = midi.tracks[track_idx]
    abs_events: list[tuple[int, int, int, object]] = []  # (tick, priority, order, msg)
    tick = 0
    end_of_track_msg = None
    for order, msg in enumerate(orig_track):
        tick += int(msg.time)
        if msg.type == "end_of_track":
            end_of_track_msg = msg
            continue
        # Keep existing events at priority 1; newly inserted CC64 at priority 0 (lift) / 2 (press)
        abs_events.append((tick, 1, order, msg.copy(time=0)))

    next_order = len(orig_track) + 1
    for sec, val in planned_events:
        ev_tick = _seconds_to_tick(segments, tpb, sec)
        prio = 0 if val == 0 else 2
        msg = mido.Message("control_change", channel=channel, control=SUSTAIN_CC, value=int(val), time=0)
        abs_events.append((ev_tick, prio, next_order, msg))
        next_order += 1

    abs_events.sort(key=lambda item: (item[0], item[1], item[2]))

    rebuilt = mido.MidiTrack()
    prev_tick = 0
    for ev_tick, _prio, _order, msg in abs_events:
        rebuilt.append(msg.copy(time=max(0, ev_tick - prev_tick)))
        prev_tick = ev_tick
    if end_of_track_msg is not None:
        rebuilt.append(end_of_track_msg.copy(time=0))
    else:
        rebuilt.append(mido.MetaMessage("end_of_track", time=0))

    midi.tracks[track_idx] = rebuilt

    backup = path.with_name(path.name + BACKUP_SUFFIX)
    tmp_backup = path.with_name(path.name + BACKUP_SUFFIX + ".tmp")
    shutil.copy2(path, tmp_backup)
    os.replace(tmp_backup, backup)

    tmp_midi = path.with_suffix(".pedal.tmp.mid")
    try:
        midi.save(str(tmp_midi))
        os.replace(tmp_midi, path)
    except Exception:
        tmp_midi.unlink(missing_ok=True)
        raise

    combined_cc64 = sorted(cc64 + planned_events, key=lambda x: x[0])
    coverage_after = _pedal_coverage(combined_cc64, duration)
    stats = take_midi_stats(path)
    return {
        "duration": stats["duration"],
        "notes": stats["notes"],
        "gaps_fixed": gaps_fixed,
        "added_events": len(planned_events),
        "coverage_before": round(coverage_before, 1),
        "coverage_after": round(coverage_after, 1),
    }


def undo_pedal_repair(midi_path: str | Path) -> dict:
    """Restore ``midi_path`` from its single-level pre-pedal backup."""
    path = Path(midi_path)
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    if not backup.is_file():
        raise FileNotFoundError("没有可撤销的踏板补齐备份")
    os.replace(backup, path)
    return take_midi_stats(path)
