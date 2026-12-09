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


def test_new_upstream_defaults_are_explicitly_disabled_in_stable():
    def new(audio, *, vocal_melody_source="sheetsage2", low_vram_mode=False,
            refine_with_render_compare=True, velocity_with_render_compare=True,
            quantize_with_render_compare=True, defragment_with_render_compare=True):
        pass
    stable = transcription_options(new, "stable")
    assert stable["vocal_melody_source"] == "tsumugi"
    assert all(not value for key, value in stable.items() if key.endswith("render_compare"))
    enhanced = transcription_options(new, "vocals")
    assert enhanced["vocal_melody_source"] == "sheetsage2"
    assert enhanced["low_vram_mode"] is True


def test_fusion_fallback_is_not_reported_as_enhanced_success():
    with pytest.raises(RuntimeError, match="未完成"):
        validate_profile_result({"vocal_melody_source": "tsumugi"}, "vocals")
    validate_profile_result({"vocal_melody_source": "sheetsage2"}, "vocals")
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
