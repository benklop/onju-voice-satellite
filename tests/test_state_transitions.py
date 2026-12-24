"""
Onju Voice State Transition Tests

Models valid state transitions and verifies:
- Media player state machine (idle/playing/announcing)
- Voice assistant state machine (idle/listening/processing/responding)
- Wake word control (when MWW starts/stops)
- Duplex I2S (mic stays up during playback)
- Center touch behavior per state

Run with: pytest tests/
"""

from dataclasses import dataclass
from enum import Enum, auto
from typing import Optional, List
import pytest


# --- State enums ---

class MediaPlayerState(Enum):
    IDLE = auto()
    PLAYING = auto()
    PAUSED = auto()
    ANNOUNCING = auto()


class VoiceAssistantState(Enum):
    IDLE = auto()
    LISTENING = auto()
    PROCESSING = auto()
    RESPONDING = auto()


class MWWState(Enum):
    RUNNING = auto()
    STOPPED = auto()


class I2SUser(Enum):
    NONE = auto()
    MICROPHONE = auto()
    SPEAKER = auto()


# --- Device model ---

@dataclass
class Device:
    media_player: MediaPlayerState = MediaPlayerState.IDLE
    voice_assistant: VoiceAssistantState = VoiceAssistantState.IDLE
    mww: MWWState = MWWState.STOPPED
    i2s_user: I2SUser = I2SUser.NONE
    mute_switch: bool = False
    use_wake_word: bool = True
    mic_capturing: bool = False
    log: List[str] = None
    timer_alarm_active: bool = False
    active_timer_count: int = 0
    va_active: bool = False
    alarm_active: bool = False
    alarm_snoozed: bool = False
    alarm_enabled: bool = False
    alarm_dismiss_mode: str = "Touch = snooze, voice = stop"

    def __post_init__(self):
        if self.log is None:
            self.log = []

    def _log(self, msg: str):
        self.log.append(msg)

    # --- Scripts (match firmware) ---

    def start_wake_word(self):
        if not self.mute_switch and self.use_wake_word:
            # Firmware skips micro_wake_word.start while the mic is already up
            # (duplex playback or VA/PTT) to avoid overflowing the ring buffer.
            if self.mic_capturing:
                return
            self.mww = MWWState.RUNNING
            self.mic_capturing = True
            self._log("mww.start")

    @property
    def stop_word_enabled(self):
        """update_stop_word: the "stop" model only runs while something rings"""
        return self.alarm_active or self.timer_alarm_active

    def restart_wake_word(self):
        self.stop_wake_word()
        self.start_wake_word()

    def stop_wake_word(self):
        self.mww = MWWState.STOPPED
        # Firmware only calls micro_wake_word.stop; VA/PTT may still own the mic.
        if self.voice_assistant != VoiceAssistantState.LISTENING:
            self.mic_capturing = False
        self._log("mww.stop")

    # --- Triggers ---

    def on_client_connected(self):
        """HA API connected"""
        self._log("on_client_connected")
        self.start_wake_word()

    def on_wake_word_detected(self):
        """MWW detects a wake word, or "stop" while something rings"""
        self._log("on_wake_word_detected")
        if self.alarm_active or self.timer_alarm_active:
            if self.alarm_active:
                self.alarm_clock_dismiss()
            if self.timer_alarm_active:
                self.dismiss_alarm()
            self.restart_wake_word()
            return
        self.voice_assistant = VoiceAssistantState.LISTENING
        self.mww = MWWState.STOPPED
        self.i2s_user = I2SUser.MICROPHONE
        self.mic_capturing = True

    def on_listening(self):
        """VA enters listening state"""
        self._log("on_listening")
        self.va_active = True
        self.voice_assistant = VoiceAssistantState.LISTENING

    def on_stt_vad_end(self):
        """Speech detected, processing begins"""
        self._log("on_stt_vad_end")
        self.voice_assistant = VoiceAssistantState.PROCESSING
        self.mic_capturing = False
        self.i2s_user = I2SUser.NONE

    def on_tts_response(self):
        """TTS announcement starts playing"""
        self._log("on_announcement")
        self.va_active = False
        self.voice_assistant = VoiceAssistantState.RESPONDING
        self.media_player = MediaPlayerState.ANNOUNCING
        self.i2s_user = I2SUser.SPEAKER
        # Duplex: playback does not steal the mic / stop MWW

    def on_va_end(self):
        """Voice assistant finished all tasks (mic released)."""
        self._log("on_end")
        self.va_active = False
        self.voice_assistant = VoiceAssistantState.IDLE
        self.mic_capturing = False
        self.start_wake_word()

    def on_media_pause(self):
        """Media player entered PAUSED (Assist pause; not idle)."""
        self._log("on_pause")
        self.media_player = MediaPlayerState.PAUSED
        self.start_wake_word()

    def on_va_error(self):
        """Voice assistant error"""
        self._log("on_error")
        self.va_active = False
        self.voice_assistant = VoiceAssistantState.IDLE
        # VA releases the mic before on_error runs start_wake_word.
        self.mic_capturing = False
        self.start_wake_word()

    def on_media_idle(self):
        """Media player finishes playback (speaker done)"""
        self._log("on_idle")
        self.va_active = False
        self.media_player = MediaPlayerState.IDLE
        self.i2s_user = I2SUser.NONE
        self.voice_assistant = VoiceAssistantState.IDLE
        self.start_wake_word()

    def on_play_media(self):
        """External media playback starts"""
        self._log("on_play")
        self.media_player = MediaPlayerState.PLAYING
        self.i2s_user = I2SUser.SPEAKER
        # Duplex: MWW keeps the mic during music

    def on_media_stop(self):
        """Media playback stopped (center touch or HA service)"""
        self._log("on_media_stop")
        self.media_player = MediaPlayerState.IDLE
        self.i2s_user = I2SUser.NONE
        self.start_wake_word()

    def center_touch_short(self):
        """Short press (<1s) on center touch"""
        self._log("center_touch_short")
        if self.alarm_active:
            if self.alarm_dismiss_mode == "Touch = stop":
                self.alarm_clock_dismiss()
            else:
                self.alarm_snooze()
        elif self.timer_alarm_active:
            self.dismiss_alarm()
        elif self.media_player == MediaPlayerState.PLAYING:
            self.on_media_stop()
        elif self.voice_assistant != VoiceAssistantState.IDLE:
            self.voice_assistant = VoiceAssistantState.IDLE
            self.mic_capturing = False
        else:
            self.on_listening()

    def center_touch_long(self):
        """Long press (>1s) on center touch"""
        self._log("center_touch_long")
        if (self.alarm_active or self.alarm_snoozed) and self.alarm_dismiss_mode == "Touch = snooze, hold = stop":
            self.alarm_clock_dismiss()

    def alarm_enable(self):
        """Enable the alarm clock"""
        self._log("alarm_enable")
        self.alarm_enabled = True

    def alarm_disable(self):
        """Disable the alarm clock — full cleanup"""
        self._log("alarm_disable")
        self.alarm_enabled = False
        self.alarm_active = False
        self.alarm_snoozed = False
        self.start_wake_word()

    def alarm_ring(self):
        """Alarm clock triggers"""
        self._log("alarm_ring")
        self.alarm_active = True
        self.alarm_snoozed = False
        if self.voice_assistant != VoiceAssistantState.IDLE:
            self.on_va_end()
        if self.timer_alarm_active:
            self.dismiss_alarm()
        self.start_wake_word()

    def alarm_snooze(self):
        """Snooze the alarm clock"""
        self._log("alarm_snooze")
        self.alarm_active = False
        self.alarm_snoozed = True
        self.start_wake_word()

    def alarm_clock_dismiss(self):
        """Dismiss the alarm clock"""
        self._log("alarm_clock_dismiss")
        self.alarm_active = False
        self.alarm_snoozed = False
        self.start_wake_word()

    def center_touch(self):
        """Center touch button pressed (legacy — delegates to short press)"""
        self._log("center_touch")
        if self.alarm_active:
            self.alarm_clock_dismiss()
        elif self.timer_alarm_active:
            self.dismiss_alarm()
        elif self.media_player == MediaPlayerState.PLAYING:
            self.on_media_stop()
        elif self.voice_assistant != VoiceAssistantState.IDLE:
            self.voice_assistant = VoiceAssistantState.IDLE
            self.mic_capturing = False
        else:
            # Push-to-talk
            self.voice_assistant = VoiceAssistantState.LISTENING
            self.i2s_user = I2SUser.MICROPHONE
            self.mic_capturing = True

    def ptt_timeout(self):
        """Push-to-talk 15s timeout"""
        self._log("ptt_timeout")
        self.voice_assistant = VoiceAssistantState.IDLE
        self.i2s_user = I2SUser.NONE
        self.mic_capturing = False
        self.start_wake_word()

    def toggle_mute(self, muted: bool):
        """Hardware mute switch toggled"""
        self._log(f"mute={'on' if muted else 'off'}")
        self.mute_switch = muted
        if muted:
            self.stop_wake_word()
        else:
            self.start_wake_word()

    def on_timer_started(self):
        """Voice assistant timer started"""
        self._log("on_timer_started")
        self.active_timer_count += 1

    def on_timer_finished(self):
        """Voice assistant timer finished"""
        self._log("on_timer_finished")
        self.active_timer_count = max(0, self.active_timer_count - 1)
        self.timer_alarm_active = True
        self.start_wake_word()

    def on_timer_cancelled(self):
        """Voice assistant timer cancelled"""
        self._log("on_timer_cancelled")
        self.active_timer_count = max(0, self.active_timer_count - 1)

    def dismiss_alarm(self):
        """Center touch or HA dismisses alarm"""
        self._log("dismiss_alarm")
        self.timer_alarm_active = False
        self.start_wake_word()


# --- State transition tests ---

class TestVoicePipelineTransitions:
    """Verify valid state transitions through voice assistant flow"""

    def test_full_wake_word_flow(self):
        d = Device()
        d.on_client_connected()
        assert d.mww == MWWState.RUNNING

        d.on_wake_word_detected()
        assert d.voice_assistant == VoiceAssistantState.LISTENING
        assert d.mww == MWWState.STOPPED
        assert d.i2s_user == I2SUser.MICROPHONE

        d.on_listening()
        assert d.voice_assistant == VoiceAssistantState.LISTENING

        d.on_stt_vad_end()
        assert d.voice_assistant == VoiceAssistantState.PROCESSING
        assert d.i2s_user == I2SUser.NONE

        d.on_tts_response()
        assert d.voice_assistant == VoiceAssistantState.RESPONDING
        assert d.media_player == MediaPlayerState.ANNOUNCING
        assert d.i2s_user == I2SUser.SPEAKER

        d.on_va_end()
        assert d.voice_assistant == VoiceAssistantState.IDLE
        assert d.mww == MWWState.RUNNING
        assert d.media_player == MediaPlayerState.ANNOUNCING

        d.on_media_idle()
        assert d.voice_assistant == VoiceAssistantState.IDLE
        assert d.media_player == MediaPlayerState.IDLE
        assert d.mww == MWWState.RUNNING
        assert d.i2s_user == I2SUser.NONE

    def test_error_recovery(self):
        d = Device()
        d.on_client_connected()
        d.on_wake_word_detected()
        d.on_listening()
        assert d.mww == MWWState.STOPPED

        d.on_va_error()
        assert d.voice_assistant == VoiceAssistantState.IDLE
        assert d.mww == MWWState.RUNNING

    def test_ptt_timeout_recovery(self):
        d = Device()
        d.on_client_connected()
        d.center_touch()  # start PTT
        assert d.voice_assistant == VoiceAssistantState.LISTENING
        # MWW still "running" in model — in firmware, voice_assistant.start
        # takes over the mic and MWW stops implicitly. The model doesn't
        # simulate this low-level I2S arbitration, but on_listening will
        # fire and the mic is captured.
        assert d.mic_capturing is True

        d.ptt_timeout()
        assert d.voice_assistant == VoiceAssistantState.IDLE
        assert d.mww == MWWState.RUNNING


class TestMediaPlaybackTransitions:

    def test_play_and_stop(self):
        d = Device()
        d.on_client_connected()
        assert d.mww == MWWState.RUNNING

        d.on_play_media()
        assert d.media_player == MediaPlayerState.PLAYING
        assert d.i2s_user == I2SUser.SPEAKER
        assert d.mww == MWWState.RUNNING
        assert d.mic_capturing is True

        d.on_media_stop()
        assert d.media_player == MediaPlayerState.IDLE
        assert d.mww == MWWState.RUNNING

    def test_center_touch_stops_music(self):
        d = Device()
        d.on_client_connected()
        d.on_play_media()
        assert d.media_player == MediaPlayerState.PLAYING

        d.center_touch()
        assert d.media_player == MediaPlayerState.IDLE
        assert d.mww == MWWState.RUNNING

    def test_center_touch_during_idle_starts_ptt(self):
        d = Device()
        d.on_client_connected()
        d.center_touch()
        assert d.voice_assistant == VoiceAssistantState.LISTENING
        assert d.i2s_user == I2SUser.MICROPHONE


class TestMusicInterruptedByVoice:

    def test_wake_word_during_music(self):
        """Music playing → wake word (mic still up) → voice pipeline → music resumes"""
        d = Device()
        d.on_client_connected()
        d.on_play_media()
        assert d.media_player == MediaPlayerState.PLAYING
        assert d.mww == MWWState.RUNNING
        assert d.mic_capturing is True

        d.on_wake_word_detected()
        assert d.voice_assistant == VoiceAssistantState.LISTENING
        assert d.i2s_user == I2SUser.MICROPHONE

        d.on_stt_vad_end()
        assert d.voice_assistant == VoiceAssistantState.PROCESSING

        # TTS response plays
        d.on_tts_response()
        assert d.media_player == MediaPlayerState.ANNOUNCING

        # TTS done → idle
        d.on_media_idle()
        assert d.voice_assistant == VoiceAssistantState.IDLE
        assert d.mww == MWWState.RUNNING

        # Music resumes (HA re-sends play_media)
        d.on_play_media()
        assert d.media_player == MediaPlayerState.PLAYING


class TestDuplexConcurrency:
    """Mic and speaker may run together; playback must not stop MWW."""

    def test_play_keeps_wake_word(self):
        d = Device()
        d.on_client_connected()
        assert d.mww == MWWState.RUNNING
        assert d.mic_capturing is True

        d.on_play_media()
        assert d.mww == MWWState.RUNNING
        assert d.mic_capturing is True
        assert d.i2s_user == I2SUser.SPEAKER

    def test_announcement_keeps_wake_word(self):
        d = Device()
        d.on_client_connected()
        d.on_tts_response()
        assert d.mww == MWWState.RUNNING
        assert d.mic_capturing is True
        assert d.i2s_user == I2SUser.SPEAKER

    def test_voice_pipeline_still_stops_mww_on_wake(self):
        """VA start still takes the wake-word engine; duplex does not change that."""
        d = Device()
        d.on_client_connected()
        d.on_play_media()
        d.on_wake_word_detected()
        assert d.mww == MWWState.STOPPED
        assert d.mic_capturing is True
        assert d.i2s_user == I2SUser.MICROPHONE


class TestWakeWordControl:
    """Verify MWW starts and stops at correct times"""

    def test_starts_on_client_connect(self):
        d = Device()
        d.on_client_connected()
        assert d.mww == MWWState.RUNNING

    def test_stops_on_wake_word(self):
        d = Device()
        d.on_client_connected()
        d.on_wake_word_detected()
        assert d.mww == MWWState.STOPPED

    def test_restarts_after_pipeline(self):
        d = Device()
        d.on_client_connected()
        d.on_wake_word_detected()
        d.on_stt_vad_end()
        d.on_tts_response()
        d.on_va_end()
        d.on_media_idle()
        assert d.mww == MWWState.RUNNING
        assert d.log.count("mww.start") == 2  # connect + after VA; idle is a no-op

    def test_restarts_after_end_without_idle(self):
        """No TTS / player stays PLAYING — on_end must restart MWW."""
        d = Device()
        d.on_client_connected()
        d.on_play_media()
        d.on_wake_word_detected()
        d.on_stt_vad_end()
        d.on_va_end()
        assert d.media_player == MediaPlayerState.PLAYING
        assert d.mww == MWWState.RUNNING

    def test_restarts_after_pause_chime(self):
        """Pause + announcement never reaches IDLE; on_pause still restarts MWW."""
        d = Device()
        d.on_client_connected()
        d.on_play_media()
        d.on_wake_word_detected()
        d.on_stt_vad_end()
        d.on_tts_response()
        d.on_va_end()
        d.on_media_pause()
        assert d.media_player == MediaPlayerState.PAUSED
        assert d.mww == MWWState.RUNNING

    def test_restarts_after_error(self):
        d = Device()
        d.on_client_connected()
        d.on_wake_word_detected()
        d.on_va_error()
        assert d.mww == MWWState.RUNNING

    def test_restarts_after_music_stop(self):
        d = Device()
        d.on_client_connected()
        d.on_play_media()
        d.on_media_stop()
        assert d.mww == MWWState.RUNNING

    def test_no_start_when_muted(self):
        d = Device(mute_switch=True)
        d.on_client_connected()
        assert d.mww == MWWState.STOPPED

    def test_mute_stops_mww(self):
        d = Device()
        d.on_client_connected()
        assert d.mww == MWWState.RUNNING

        d.toggle_mute(True)
        assert d.mww == MWWState.STOPPED

    def test_unmute_starts_mww(self):
        d = Device(mute_switch=True)
        d.toggle_mute(False)
        assert d.mww == MWWState.RUNNING

    def test_no_start_when_ww_disabled(self):
        d = Device(use_wake_word=False)
        d.on_client_connected()
        assert d.mww == MWWState.STOPPED

    def test_start_skips_when_mic_already_capturing(self):
        """Firmware does not re-start MWW while the mic is already up."""
        d = Device()
        d.on_client_connected()
        assert d.log.count("mww.start") == 1
        d.on_play_media()
        d.start_wake_word()
        assert d.log.count("mww.start") == 1
        assert d.mww == MWWState.RUNNING

    def test_start_does_not_restart_while_va_holds_mic(self):
        d = Device()
        d.on_client_connected()
        d.on_wake_word_detected()
        assert d.mww == MWWState.STOPPED
        assert d.mic_capturing is True
        d.start_wake_word()
        assert d.mww == MWWState.STOPPED
        assert d.log.count("mww.start") == 1

    def test_stop_keeps_mic_when_va_listening(self):
        """Mute/disconnect must not claim the VA mic stopped."""
        d = Device()
        d.on_client_connected()
        d.center_touch()
        assert d.voice_assistant == VoiceAssistantState.LISTENING
        assert d.mic_capturing is True
        d.toggle_mute(True)
        assert d.mww == MWWState.STOPPED
        assert d.mic_capturing is True

    def test_stop_clears_mic_when_idle(self):
        d = Device()
        d.on_client_connected()
        d.stop_wake_word()
        assert d.mww == MWWState.STOPPED
        assert d.mic_capturing is False


class TestCenterTouchBehavior:
    """Center touch does different things depending on state"""

    def test_idle_starts_ptt(self):
        d = Device()
        d.center_touch()
        assert d.voice_assistant == VoiceAssistantState.LISTENING

    def test_listening_stops_va(self):
        d = Device(voice_assistant=VoiceAssistantState.LISTENING, mic_capturing=True)
        d.center_touch()
        assert d.voice_assistant == VoiceAssistantState.IDLE
        assert d.mic_capturing is False

    def test_playing_stops_music(self):
        d = Device(media_player=MediaPlayerState.PLAYING)
        d.center_touch()
        assert d.media_player == MediaPlayerState.IDLE

    def test_playing_takes_priority_over_va(self):
        """If music is playing AND VA is somehow running, stop music"""
        d = Device(
            media_player=MediaPlayerState.PLAYING,
            voice_assistant=VoiceAssistantState.LISTENING,
        )
        d.center_touch()
        assert d.media_player == MediaPlayerState.IDLE
        # VA state unchanged by music stop
        assert d.voice_assistant == VoiceAssistantState.LISTENING


class TestTimerTransitions:
    """Timer lifecycle state transitions"""

    def test_timer_start_increments_count(self):
        d = Device()
        d.on_timer_started()
        assert d.active_timer_count == 1

    def test_multiple_timers(self):
        d = Device()
        d.on_timer_started()
        d.on_timer_started()
        assert d.active_timer_count == 2

    def test_timer_finished_activates_alarm(self):
        d = Device()
        d.on_timer_started()
        d.on_timer_finished()
        assert d.timer_alarm_active is True
        assert d.active_timer_count == 0

    def test_timer_cancel_decrements(self):
        d = Device()
        d.on_timer_started()
        d.on_timer_started()
        d.on_timer_cancelled()
        assert d.active_timer_count == 1
        assert d.timer_alarm_active is False

    def test_dismiss_alarm_clears_state(self):
        d = Device()
        d.on_timer_started()
        d.on_timer_finished()
        d.dismiss_alarm()
        assert d.timer_alarm_active is False

    def test_center_touch_dismisses_alarm(self):
        d = Device()
        d.on_timer_started()
        d.on_timer_finished()
        assert d.timer_alarm_active is True
        d.center_touch()
        assert d.timer_alarm_active is False

    def test_center_touch_alarm_priority_over_music(self):
        """Alarm dismiss beats music stop"""
        d = Device()
        d.on_play_media()
        d.on_timer_started()
        d.on_timer_finished()
        d.center_touch()
        assert d.timer_alarm_active is False
        # Music still playing
        assert d.media_player == MediaPlayerState.PLAYING

    def test_full_timer_lifecycle(self):
        d = Device()
        d.on_client_connected()
        d.on_timer_started()
        assert d.active_timer_count == 1
        d.on_timer_finished()
        assert d.timer_alarm_active is True
        d.center_touch()
        assert d.timer_alarm_active is False
        assert d.mww == MWWState.RUNNING


class TestAlarmClockTouch:
    """Center touch behavior when alarm clock is ringing."""

    def test_short_press_snooze_voice_off_mode(self):
        d = Device(alarm_active=True, alarm_dismiss_mode="Touch = snooze, voice = stop")
        d.center_touch_short()
        assert d.alarm_active is False
        assert d.alarm_snoozed is True
        assert "alarm_snooze" in d.log

    def test_short_press_snooze_long_press_mode(self):
        d = Device(alarm_active=True, alarm_dismiss_mode="Touch = snooze, hold = stop")
        d.center_touch_short()
        assert d.alarm_active is False
        assert d.alarm_snoozed is True
        assert "alarm_snooze" in d.log

    def test_long_press_dismiss_in_long_press_mode(self):
        d = Device(alarm_active=True, alarm_dismiss_mode="Touch = snooze, hold = stop")
        d.center_touch_long()
        assert d.alarm_active is False
        assert d.alarm_snoozed is False
        assert "alarm_clock_dismiss" in d.log

    def test_long_press_no_action_in_voice_off_mode(self):
        d = Device(alarm_active=True, alarm_dismiss_mode="Touch = snooze, voice = stop")
        d.center_touch_long()
        assert d.alarm_active is True  # Not dismissed

    def test_short_press_off_only_mode(self):
        d = Device(alarm_active=True, alarm_dismiss_mode="Touch = stop")
        d.center_touch_short()
        assert d.alarm_active is False
        assert d.alarm_snoozed is False
        assert "alarm_clock_dismiss" in d.log

    def test_alarm_beats_timer_alarm(self):
        d = Device(alarm_active=True, timer_alarm_active=True, alarm_dismiss_mode="Touch = stop")
        d.center_touch_short()
        assert "alarm_clock_dismiss" in d.log
        assert "dismiss_alarm" not in d.log

    def test_no_alarm_falls_through_to_timer(self):
        d = Device(alarm_active=False, timer_alarm_active=True)
        d.center_touch_short()
        assert "dismiss_alarm" in d.log

    def test_long_press_dismiss_while_snoozed(self):
        """Long press dismisses alarm even during snooze (not just ringing)"""
        d = Device(alarm_snoozed=True, alarm_dismiss_mode="Touch = snooze, hold = stop")
        d.center_touch_long()
        assert d.alarm_snoozed is False
        assert "alarm_clock_dismiss" in d.log

    def test_long_press_no_action_when_not_snoozed_or_ringing(self):
        d = Device(alarm_active=False, alarm_snoozed=False, alarm_dismiss_mode="Touch = snooze, hold = stop")
        d.center_touch_long()
        assert "alarm_clock_dismiss" not in d.log


class TestAlarmClockLifecycle:
    """Full alarm clock state machine lifecycle tests."""

    def test_set_ring_dismiss(self):
        """Basic: enable → ring → dismiss → back to enabled"""
        d = Device(use_wake_word=True)
        d.on_client_connected()
        assert d.mww == MWWState.RUNNING

        d.alarm_enable()
        assert d.alarm_enabled is True

        d.alarm_ring()
        assert d.alarm_active is True
        assert d.mww == MWWState.RUNNING

        d.alarm_clock_dismiss()
        assert d.alarm_active is False
        assert d.alarm_snoozed is False
        assert d.alarm_enabled is True  # Still enabled for next day
        assert d.mww == MWWState.RUNNING

    def test_set_ring_snooze_rering_dismiss(self):
        """Full snooze cycle: ring → snooze → re-ring → dismiss"""
        d = Device(use_wake_word=True)
        d.on_client_connected()
        d.alarm_enable()

        d.alarm_ring()
        assert d.alarm_active is True
        assert d.mww == MWWState.RUNNING

        d.alarm_snooze()
        assert d.alarm_active is False
        assert d.alarm_snoozed is True
        assert d.mww == MWWState.RUNNING

        # Snooze target reached — re-ring
        d.alarm_ring()
        assert d.alarm_active is True
        assert d.alarm_snoozed is False
        assert d.mww == MWWState.RUNNING

        d.alarm_clock_dismiss()
        assert d.alarm_active is False
        assert d.alarm_snoozed is False
        assert d.mww == MWWState.RUNNING

    def test_disable_while_ringing(self):
        """Toggling alarm_enabled off while ringing clears all state"""
        d = Device(use_wake_word=True)
        d.on_client_connected()
        d.alarm_enable()
        d.alarm_ring()
        assert d.alarm_active is True

        d.alarm_disable()
        assert d.alarm_active is False
        assert d.alarm_snoozed is False
        assert d.alarm_enabled is False
        assert d.mww == MWWState.RUNNING

    def test_disable_while_snoozed(self):
        """Toggling alarm_enabled off while snoozed clears snooze state"""
        d = Device(use_wake_word=True)
        d.on_client_connected()
        d.alarm_enable()
        d.alarm_ring()
        d.alarm_snooze()
        assert d.alarm_snoozed is True

        d.alarm_disable()
        assert d.alarm_active is False
        assert d.alarm_snoozed is False
        assert d.alarm_enabled is False
        assert d.mww == MWWState.RUNNING

    def test_multiple_snoozes(self):
        """Multiple snooze cycles before dismiss"""
        d = Device(use_wake_word=True)
        d.on_client_connected()
        d.alarm_enable()

        for _ in range(3):
            d.alarm_ring()
            assert d.alarm_active is True
            d.alarm_snooze()
            assert d.alarm_snoozed is True

        d.alarm_ring()
        d.alarm_clock_dismiss()
        assert d.alarm_active is False
        assert d.alarm_snoozed is False
        assert d.alarm_enabled is True

    def test_voice_silences_alarm(self):
        """Any wake word or "stop" ends a ringing alarm without starting a turn"""
        d = Device(use_wake_word=True)
        d.on_client_connected()
        assert d.stop_word_enabled is False
        d.alarm_ring()
        assert d.stop_word_enabled is True
        d.on_wake_word_detected()
        assert d.alarm_active is False
        assert d.stop_word_enabled is False
        assert d.voice_assistant == VoiceAssistantState.IDLE
        assert d.mww == MWWState.RUNNING

    def test_voice_silences_timer(self):
        d = Device(use_wake_word=True, active_timer_count=1)
        d.on_client_connected()
        d.on_timer_finished()
        assert d.mww == MWWState.RUNNING
        d.on_wake_word_detected()
        assert d.timer_alarm_active is False
        assert d.voice_assistant == VoiceAssistantState.IDLE
        assert d.mww == MWWState.RUNNING

    def test_alarm_during_voice_turn_listens_again(self):
        d = Device(use_wake_word=True)
        d.on_client_connected()
        d.on_wake_word_detected()
        d.alarm_ring()
        assert d.voice_assistant == VoiceAssistantState.IDLE
        assert d.mww == MWWState.RUNNING

    def test_alarm_ring_keeps_wake_word(self):
        """MWW keeps running so the alarm can be stopped by voice"""
        d = Device(use_wake_word=True)
        d.on_client_connected()
        assert d.mww == MWWState.RUNNING

        d.alarm_ring()
        assert d.mww == MWWState.RUNNING

    def test_alarm_dismiss_restarts_wake_word(self):
        """After dismiss, MWW restarts if conditions are met"""
        d = Device(use_wake_word=True)
        d.on_client_connected()
        d.alarm_ring()
        d.alarm_clock_dismiss()
        assert d.mww == MWWState.RUNNING

    def test_alarm_dismiss_no_mww_when_muted(self):
        """After dismiss with mute on, MWW stays stopped"""
        d = Device(use_wake_word=True, mute_switch=True)
        d.alarm_ring()
        d.alarm_clock_dismiss()
        assert d.mww == MWWState.STOPPED
