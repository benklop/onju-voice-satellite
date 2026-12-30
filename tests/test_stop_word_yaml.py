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


def test_inference_yields_to_the_tone_only_while_ringing():
    update, tone = (
        YAML[YAML.index(f"  - id: {name}\n") :].split("\n  - id: ", 1)[0]
        for name in ("update_stop_word", "yield_to_tone")
    )
    assert "vTaskPrioritySet(task, 3)" in update.split("          else:\n")[1]
    assert "vTaskPrioritySet(task, 1)" in tone
    # Every play is directly followed by it. The wake word is off for the auto-answer tone.
    plays = [YAML[m.start() :].split("- script.execute: ", 1)[1] for m in re.finditer("- rtttl.play:(?! \"Auto:)", YAML)]
    assert len(plays) == 3 and all(p.startswith("yield_to_tone\n") for p in plays)


def test_tones_give_the_shared_volume_back():
    rtttl = YAML[YAML.index("\nrtttl:\n") :].split("\nmicro_wake_word:\n", 1)[0]
    after = rtttl.split("on_finished_playback:", 1)[1]
    assert "id(i2s_speaker).set_volume(id(onju_media_player).volume)" in after
