"""The processing light must go out after a command without a spoken reply."""

from pathlib import Path

YAML = (Path(__file__).resolve().parents[1] / "esphome" / "onju-voice.yaml").read_text(encoding="utf-8")


def test_the_light_resets_once_the_whole_conversation_is_over():
    va = YAML[YAML.index("\nvoice_assistant:\n") :]
    on_end = va.split("\n  on_end:\n", 1)[1].split("\n  on_", 1)[0]
    # Before the wait, a follow-up question would lose its listening light.
    steps = [
        "wait_until:\n        not:\n          voice_assistant.is_running\n",
        "id(va_active) = false;",
        "script.execute: reset_led",
        "script.execute: start_wake_word",
    ]
    found = [on_end.index(step) for step in steps]
    assert found == sorted(found)
    assert on_end.count("va_active") == on_end.count("reset_led") == 1
