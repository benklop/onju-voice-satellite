"""Music goes on quietly under alarms, timers and replies."""

from pathlib import Path

YAML = (Path(__file__).resolve().parents[1] / "esphome" / "onju-voice.yaml").read_text(encoding="utf-8")


def script(name):
    return YAML[YAML.index(f"  - id: {name}\n    then:") :].split("\n  - id: ", 1)[0]


def test_tones_are_mixed_with_music_not_queued_behind_it():
    mixer = YAML[YAML.index("  - platform: mixer\n") :].split("\n  - platform:", 1)[0]
    assert "queue_mode" not in mixer


def test_every_change_sets_the_music_level():
    player = YAML[YAML.index("\nmedia_player:\n") :].split("\n# --- Alerts", 1)[0]
    for trigger in ("on_announcement", "on_play"):
        part = player.split(f"    {trigger}:\n", 1)[1].split("\n    on_", 1)[0]
        assert "script.execute: set_music_level" in part
    assert "script.execute: set_music_level" in script("music_stopped")
    # Outside both branches: when ringing starts and when it ends.
    assert "\n      - script.execute: set_music_level" in script("update_stop_word")


def test_ringing_wins_over_a_reply():
    level = script("set_music_level")
    assert level.index("id(alarm_active) || id(timer_alarm_active)") < level.index("ANNOUNCING")


def test_nothing_makes_the_speaker_leave_its_group():
    assert "MEDIA_PLAYER_COMMAND_STOP" not in YAML
    # drop_reply stops the reply only.
    assert YAML.count("media_player.stop") == 1
    assert "announcement: true" in YAML.split("media_player.stop", 1)[1][:120]
