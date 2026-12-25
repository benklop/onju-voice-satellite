"""Sendspin is offered in mono: the mixer would drop the right half of a stereo stream."""

from pathlib import Path

YAML = (Path(__file__).resolve().parents[1] / "esphome" / "onju-voice.yaml").read_text(encoding="utf-8")


def test_only_mono_is_offered_before_the_component_starts():
    boot = YAML[YAML.index("  on_boot:\n") :].split("light.turn_on", 1)[0]
    assert "priority:" not in boot  # the default runs before the sendspin component
    assert "format.channels = 1;" in boot and "channels = 2" not in boot
    assert "id(sendspin_hub).set_player_config(config);" in boot


def test_music_can_come_from_sendspin_or_a_url():
    player = YAML[YAML.index("\nmedia_player:\n") :]
    media = player.split("    media_pipeline:\n", 1)[1].split("    on_announcement:", 1)[0]
    assert "- http_media_source" in media and "- sendspin_media_source" in media
