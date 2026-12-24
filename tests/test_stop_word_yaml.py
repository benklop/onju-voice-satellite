"""The "stop" model must follow every change of what is ringing in the real YAML."""

from pathlib import Path
import re

YAML = (Path(__file__).resolve().parents[1] / "esphome" / "onju-voice.yaml").read_text(encoding="utf-8")
RINGING_CHANGE = re.compile(r"id\((?:alarm_active|timer_alarm_active)\) = (?:true|false);")


def test_every_ringing_change_updates_the_stop_word():
    changes = list(RINGING_CHANGE.finditer(YAML))
    assert len(changes) == 6
    for change in changes:
        rest = YAML[change.end() :]
        # Up to the next script or component entry, at a shallower indent.
        block = re.split(r"\n  - |\n\S", rest, maxsplit=1)[0]
        line = YAML.count("\n", 0, change.start()) + 1
        assert "script.execute: update_stop_word" in block, f"onju-voice.yaml:{line}"


def test_stop_word_stays_internal():
    model = YAML[YAML.index("id: stop_word") :].split("on_wake_word_detected", 1)[0]
    assert "internal: true" in model
