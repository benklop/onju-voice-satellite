"""Wake words must silence whatever is ringing, with no extra model running."""

from pathlib import Path

YAML = (Path(__file__).resolve().parents[1] / "esphome" / "onju-voice.yaml").read_text(encoding="utf-8")
MWW = YAML[YAML.index("\nmicro_wake_word:\n") :].split("\n# --- Voice Assistant ---", 1)[0]


def test_any_wake_word_silences_alarms_and_timers():
    ringing, idle = MWW.split("on_wake_word_detected:", 1)[1].split("\n        else:\n")
    assert "id(alarm_active) || id(timer_alarm_active)" in ringing
    assert "script.execute: alarm_clock_dismiss" in ringing
    assert "script.execute: dismiss_alarm" in ringing
    assert "voice_assistant.start" in idle


def test_no_hidden_or_stop_model():
    assert "stop_word" not in YAML
    assert "internal:" not in MWW
