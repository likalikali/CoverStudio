from __future__ import annotations

from cover_studio.tsumugi_worker import default_window_batch_size
from cover_studio.tsumugi_worker import transcription_options, validate_profile_result
import pytest


def test_old_upstream_stable_works_but_enhanced_refuses():
    def old(audio, *, low_vram_mode=False):
        pass
    assert transcription_options(old, "stable") == {}
    with pytest.raises(RuntimeError, match="新版"):
        transcription_options(old, "vocals")
    with pytest.raises(RuntimeError, match="新版"):
        transcription_options(old, "vocals+defrag")


def test_new_upstream_defaults_are_explicitly_disabled_in_stable(monkeypatch):
    def new(audio, *, vocal_melody_source="sheetsage2", low_vram_mode=False,
            refine_with_render_compare=True, velocity_with_render_compare=True,
            quantize_with_render_compare=True, defragment_with_render_compare=True,
            render_compare_speed="balanced", soundfont_path=None, fluidsynth_executable=None):
        pass
    monkeypatch.delenv("TSUMUGI_SOUNDFONT_PATH", raising=False)
    monkeypatch.delenv("TSUMUGI_FLUIDSYNTH_PATH", raising=False)
    stable = transcription_options(new, "stable")
    assert stable["vocal_melody_source"] == "tsumugi"
    assert all(not value for key, value in stable.items() if key.endswith("render_compare"))
    enhanced = transcription_options(new, "vocals")
    assert enhanced["vocal_melody_source"] == "sheetsage2"
    assert enhanced["low_vram_mode"] is True
    assert enhanced["defragment_with_render_compare"] is False
    defrag = transcription_options(
        new,
        "vocals+defrag",
        soundfont_path="C:/gm.sf2",
        fluidsynth_executable="C:/fluidsynth.exe",
    )
    assert defrag["vocal_melody_source"] == "sheetsage2"
    assert defrag["low_vram_mode"] is True
    assert defrag["defragment_with_render_compare"] is True
    assert defrag["render_compare_speed"] == "balanced"
    assert defrag["refine_with_render_compare"] is False
    assert defrag["quantize_with_render_compare"] is False
    assert defrag["velocity_with_render_compare"] is False
    assert defrag["soundfont_path"] == "C:/gm.sf2"
    assert defrag["fluidsynth_executable"] == "C:/fluidsynth.exe"


def test_fusion_fallback_is_not_reported_as_enhanced_success():
    with pytest.raises(RuntimeError, match="未完成"):
        validate_profile_result({"vocal_melody_source": "tsumugi"}, "vocals")
    validate_profile_result({"vocal_melody_source": "sheetsage2"}, "vocals")
    with pytest.raises(RuntimeError, match="持续音合并"):
        validate_profile_result({"vocal_melody_source": "sheetsage2"}, "vocals+defrag")
    with pytest.raises(RuntimeError, match="人声融合"):
        validate_profile_result(
            {"vocal_melody_source": "tsumugi", "defragmented_with_render_compare": True},
            "vocals+defrag",
        )
    validate_profile_result(
        {"vocal_melody_source": "sheetsage2", "defragmented_with_render_compare": True},
        "vocals+defrag",
    )
    validate_profile_result({}, "stable")


def test_window_batch_size_defaults_to_two(monkeypatch):
    monkeypatch.delenv("COVERSTUDIO_TSUMUGI_WINDOW_BATCH_SIZE", raising=False)
    assert default_window_batch_size() == 2


def test_window_batch_size_accepts_launcher_profiles(monkeypatch):
    for value in ("1", "2", "3", "4"):
        monkeypatch.setenv("COVERSTUDIO_TSUMUGI_WINDOW_BATCH_SIZE", value)
        assert default_window_batch_size() == int(value)


def test_invalid_window_batch_size_falls_back_safely(monkeypatch):
    for value in ("", "0", "5", "invalid"):
        monkeypatch.setenv("COVERSTUDIO_TSUMUGI_WINDOW_BATCH_SIZE", value)
        assert default_window_batch_size() == 1
