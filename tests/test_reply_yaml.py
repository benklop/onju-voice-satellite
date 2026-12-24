"""Replies to voice commands that change this speaker's own sound are not played."""

from pathlib import Path

YAML = (Path(__file__).resolve().parents[1] / "esphome" / "onju-voice.yaml").read_text(encoding="utf-8")


def block(start, end):
    return YAML[YAML.index(start) :].split(end, 1)[0]


def test_only_changes_made_by_a_voice_command_drop_the_reply():
    player = block("\nmedia_player:\n", "\n# --- Alerts")
    volume = player.split("    on_volume:\n", 1)[1].split("    on_announcement:\n", 1)[0]
    play = player.split("    on_play:\n", 1)[1].split("    on_pause:\n", 1)[0]
    stopped = block("  - id: music_stopped\n", "\n  # Music goes on")
    assert "id(voice_command_open) && !id(showing_volume)" in volume
    assert "id(voice_command_open) && !id(reply_started) && !id(media_active)" in play
    assert "id(voice_command_open) && !id(reply_started) && id(media_active)" in stopped
    assert play.index("drop_reply") < play.index("id(media_active) = true;")
    assert stopped.index("drop_reply") < stopped.index("id(media_active) = false;")
    assert YAML.count("script.execute: drop_reply") == 3


def test_pausing_sendspin_music_counts_as_stopping():
    player = block("\nmedia_player:\n", "\n# --- Alerts")
    pause, idle = player.split("    on_pause:\n", 1)[1].split("    on_idle:\n", 1)
    assert "script.execute: music_stopped" in pause and "script.execute: music_stopped" in idle


def test_the_command_window_opens_and_closes():
    assistant = block("\nvoice_assistant:\n", "\n# --- LEDs")
    assert assistant.count("id(voice_command_open) = true;") == 1
    assert "script.execute: close_voice_command" in assistant.split("  on_end:\n", 1)[1].split("  on_error:\n", 1)[0]
    lost = assistant.split("  on_client_disconnected:\n", 1)[1].split("  on_listening:\n", 1)[0]
    assert "id(voice_command_open) = false;" in lost and "script.stop: drop_reply" in lost
    assert "id(voice_command_open) = false;" in assistant.split("  on_error:\n", 1)[1].split("\n\n", 1)[0]


def test_a_waiting_drop_ends_with_the_command():
    close = block("  - id: close_voice_command\n", "\n  # LED priority")
    assert "script.stop: drop_reply" in close


def test_the_reply_is_stopped_only_once_it_is_announcing():
    drop = block("  - id: drop_reply\n", "\n  - id: ")
    assert drop.index("wait_until:") < drop.index("media_player.stop:")
    assert drop.count("MEDIA_PLAYER_STATE_ANNOUNCING") == 2
    assert "announcement: true" in drop
