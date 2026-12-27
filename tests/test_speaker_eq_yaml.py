"""The equaliser is loaded and can be switched off."""

from pathlib import Path

YAML = (Path(__file__).resolve().parents[1] / "esphome" / "onju-voice.yaml").read_text()


def test_eq_has_a_switch_that_controls_the_stack():
    switch = YAML[YAML.index("name: Speaker EQ") :].split("\n  - platform", 1)[0]
    on, off = switch.split("on_turn_off:")
    assert "restore_mode: RESTORE_DEFAULT_ON" in on
    assert "set_speaker_eq_enabled(true)" in on
    assert "set_speaker_eq_enabled(false)" in off


def test_boosts_stay_modest():
    eq = YAML[YAML.index("  speaker_eq:\n") :].split("\nmicrophone:", 1)[0]
    gains = [float(l.split(":")[1].strip()[:-2]) for l in eq.splitlines() if "gain:" in l]
    assert gains and max(gains) <= 5
