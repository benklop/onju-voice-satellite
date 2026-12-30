"""Calls: who can listen, what the pads do, and what the wake word does meanwhile."""

from pathlib import Path

YAML = (Path(__file__).resolve().parents[1] / "esphome" / "onju-voice.yaml").read_text(encoding="utf-8")


def script(name):
    return YAML[YAML.index(f"  - id: {name}\n") :].split("\n  - id: ", 1)[0]


def section(name):
    return YAML[YAML.index(f"\n{name}:\n") :].split("\n# --- ", 1)[0]


def test_nobody_can_listen_in_by_default():
    switch = YAML[YAML.index("    auto_answer:\n") :].split("    dnd:\n", 1)[0]
    assert "restore_mode: RESTORE_DEFAULT_OFF" in switch
    phone = section("voip_stack")
    assert "accept_direct_calls" not in phone and "paging_auto_answer" not in phone
    # An automatic answer is announced.
    assert "was_auto_answered()" in script("call_started") and "rtttl.play" in script("call_started")


def test_the_mute_switch_silences_calls():
    mute = script("mute_call")
    assert "binary_sensor.is_on: mute_switch" in mute
    assert mute.index("microphone.mute: onju_mic") < mute.index("microphone.unmute: onju_mic")
    switch = YAML[YAML.index("    id: mute_switch\n") :].split("\n# --- Switches", 1)[0]
    assert switch.count("script.execute: mute_call") == 2
    # Before audio flows: while ringing or calling, not only once connected.
    phone = section("voip_stack")
    for trigger in ("on_calling", "on_ringing", "on_in_call"):
        assert "script.execute: call_changed" in phone.split(f"  {trigger}:\n", 1)[1].split("\n  on_", 1)[0]
    assert "script.execute: mute_call" in script("call_changed")


def test_the_centre_pad_handles_alerts_then_calls_then_music():
    pad = YAML[YAML.index("    id: action\n") :].split("    id: mute_switch\n", 1)[0]
    order = ["alarm_snooze", "dismiss_alarm", "voip_stack.answer_call", "voip_stack.stop", "tap_without_alert"]
    assert [pad.index(o) for o in order] == sorted(pad.index(o) for o in order)
    assert pad.index("max_length: 5000ms") < pad.index("voip_stack.decline_call")


def test_the_wake_word_rests_during_a_call_and_returns_after_it():
    for name in ("start_wake_word", "restart_wake_word"):
        assert "voip_stack.is_in_call:" in script(name)
    assert "micro_wake_word.stop" in script("call_started")
    assert "script.execute: start_wake_word" in script("call_ended")
    phone = section("voip_stack")
    for trigger in ("on_hangup", "on_call_failed", "on_idle"):
        assert "script.execute: call_ended" in phone.split(f"  {trigger}:\n", 1)[1].split("\n  on_", 1)[0]


def test_an_alarm_is_not_stopped_or_covered_by_a_call():
    for name in ("ring", "stop_ringing", "call_started"):
        assert "!id(alarm_active) && !id(timer_alarm_active)" in script(name)


def test_the_watchdog_does_not_reboot_during_a_long_call():
    wanted = YAML[YAML.index("const bool wanted =") :].split(";", 1)[0]
    assert "!id(phone).is_in_call()" in wanted


def test_a_failed_second_call_leaves_the_first_alone():
    ended = script("call_ended")
    assert ended.index("script.stop: call_ended") < ended.index("script.execute: stop_ringing")
