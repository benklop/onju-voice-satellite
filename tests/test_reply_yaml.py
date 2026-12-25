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
    assert play.index("request_drop") < play.index("id(media_active) = true;")
    assert stopped.index("request_drop") < stopped.index("id(media_active) = false;")
    assert YAML.count("script.execute: request_drop") == 3


def test_pausing_sendspin_music_counts_as_stopping():
    player = block("\nmedia_player:\n", "\n# --- Alerts")
    pause, idle = player.split("    on_pause:\n", 1)[1].split("    on_idle:\n", 1)
    assert "script.execute: music_stopped" in pause and "script.execute: music_stopped" in idle


def test_the_command_window_opens_and_closes():
    assistant = block("\nvoice_assistant:\n", "\n# --- LEDs")
    # Before on_stt_end: Home Assistant can change the volume before that runs.
    vad_end = assistant.split("  on_stt_vad_end:\n", 1)[1].split("  on_tts_end:\n", 1)[0]
    assert "id(voice_command_open) = true;" in vad_end
    listening = assistant.split("  on_listening:\n", 1)[1].split("  on_stt_end:\n", 1)[0]
    for reset in ("script.stop: close_voice_command", "id(voice_command_open) = false;", "id(reply_started) = false;"):
        assert reset in listening
    assert "script.execute: close_voice_command" in assistant.split("  on_end:\n", 1)[1].split("  on_error:\n", 1)[0]
    lost = assistant.split("  on_client_disconnected:\n", 1)[1].split("  on_listening:\n", 1)[0]
    assert "id(voice_command_open) = false;" in lost and "script.stop: drop_reply" in lost
    assert "id(voice_command_open) = false;" in assistant.split("  on_error:\n", 1)[1].split("\n\n", 1)[0]


def test_a_new_command_does_not_let_the_previous_reply_through():
    assistant = block("\nvoice_assistant:\n", "\n# --- LEDs")
    heard = assistant.split("  on_listening:\n", 1)[1].split("  on_end:\n", 1)[0]
    assert "script.stop: drop_reply" not in heard
    assert "script.stop: drop_reply" not in block("  - id: close_voice_command\n", "\n  # LED priority")


def test_the_assistant_is_free_before_the_dropped_reply_arrives():
    drop = block("  - id: drop_reply\n", "\n  - id: ")
    shown = drop.index("player->state = media_player::MediaPlayerState::MEDIA_PLAYER_STATE_ANNOUNCING;")
    restored = drop.index("player->state = state;")
    assert drop.index("delay: 1ms") < shown < restored < drop.index("media_player.stop:")
    assert drop.count("player->publish_state();") == 2
    # The assistant only follows a reply it has handed to the player.
    assistant = block("\nvoice_assistant:\n", "\n# --- LEDs")
    assert "id(reply_requested) = true;" in assistant.split("  on_tts_end:\n", 1)[1].split("  on_end:\n", 1)[0]
    assert "id(voice_command_open) && id(reply_requested) && !id(reply_started)" in drop


def test_a_new_reply_ends_the_wait_for_a_late_one():
    assistant = block("\nvoice_assistant:\n", "\n# --- LEDs")
    done = assistant.split("  on_tts_end:\n", 1)[1].split("  on_end:\n", 1)[0]
    # Both ways a reply reaches the player.
    assert done.count("script.execute: new_reply") == 2 and "return !x.empty();" in done
    assert done.index("id(reply_requested) = true;") < done.index("script.execute: new_reply")
    new = block("  - id: new_reply\n", "\n  # Home Assistant")
    assert new.index("return id(awaiting_late_reply);") < new.index("script.stop: drop_reply")
    # A second change while the first reply is awaited is dropped too.
    assert new.index("script.stop: drop_reply") < new.index("return id(drop_requested);")
    assert new.index("return id(drop_requested);") < new.index("script.execute: drop_reply")
    request = block("  - id: request_drop\n", "\n  # A new reply")
    assert request.index("id(drop_requested) = id(awaiting_late_reply);") < request.index("script.execute: drop_reply")


def test_the_reply_is_stopped_only_once_it_is_announcing():
    drop = block("  - id: drop_reply\n", "\n  - id: ")
    last_wait = drop[drop.rindex("wait_until:") :]
    assert last_wait.count("MEDIA_PLAYER_STATE_ANNOUNCING") == 2
    assert last_wait.index("MEDIA_PLAYER_STATE_ANNOUNCING") < last_wait.index("media_player.stop:")
    assert "announcement: true" in last_wait
