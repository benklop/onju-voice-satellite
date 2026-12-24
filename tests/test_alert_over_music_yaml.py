"""Music is paused while an alarm or timer rings; the mixer would hide the tone behind it."""

from pathlib import Path

YAML = (Path(__file__).resolve().parents[1] / "esphome" / "onju-voice.yaml").read_text(encoding="utf-8")


def script(name):
    return YAML[YAML.index(f"  - id: {name}\n    then:") :].split("\n  - id: ", 1)[0]


def test_every_ringing_change_pauses_or_resumes_music():
    ringing, quiet = script("update_stop_word").split("          else:\n", 1)
    assert "script.execute: pause_for_alert" in ringing
    assert "script.execute: resume_after_alert" in quiet


def test_only_music_paused_for_the_alert_is_resumed():
    pause, resume = script("pause_for_alert"), script("resume_after_alert")
    assert "MEDIA_PLAYER_STATE_PLAYING" in pause
    assert pause.index("id(paused_for_alert) = true;") < pause.index("media_player.pause")
    assert "return id(paused_for_alert);" in resume
    assert resume.index("id(media_paused) = false;") < resume.index("media_player.play")
    assert resume.index("id(paused_for_alert) = false;") < resume.index("media_player.play")


def test_music_that_starts_while_ringing_is_paused_too():
    play = YAML.split("    on_play:\n", 1)[1].split("    on_pause:\n", 1)[0]
    assert "id(alarm_active) || id(timer_alarm_active)" in play
    assert "script.execute: pause_for_alert" in play


def test_ringing_never_stops_the_music_for_good():
    for name in ("alarm_ring", "timer_alarm"):
        ring = YAML[YAML.index(f"  - id: {name}\n") :].split("\n  - id: ", 1)[0]
        assert "MEDIA_PLAYER_COMMAND_STOP" not in ring and "media_player.stop" not in ring
