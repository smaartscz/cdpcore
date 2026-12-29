"""Unit and API tests for dual-scope repeat mode (repeat_disc & repeat_track)."""
from contextlib import ExitStack
import unittest
from unittest import mock

import state as state_mod
from test_player_raw import fake_player


class RepeatStateTests(unittest.TestCase):
    def test_defaults_status_dict_and_reset(self):
        s = state_mod.CDPlayerState()
        self.assertEqual(s.repeat_disc, "off")
        self.assertEqual(s.repeat_track, "off")

        s.repeat_disc = "all"
        s.repeat_track = "once"
        status = s.to_status_dict()
        self.assertEqual(status["repeat_disc"], "all")
        self.assertEqual(status["repeat_track"], "once")

        s.reset()
        self.assertEqual(s.repeat_disc, "off")
        self.assertEqual(s.repeat_track, "off")


class RepeatPlayerCallbackGuardTests(unittest.TestCase):
    def test_accept_position_stops_callbacks_if_stopped_during_callback(self):
        with ExitStack() as stack:
            p, _, _, _ = fake_player(stack)
            p.play(1, 12)
            called = []

            def on_end(track_num):
                called.append(track_num)
                p.stop()

            p.set_on_track_end(on_end)
            # Jump from track 1 directly to track 4 (queues callbacks for 1, 2, 3)
            p._accept_position(p._mpv_generation, 30.0)
            self.assertEqual(called, [1])


class RepeatMainLogicTests(unittest.TestCase):
    def setUp(self):
        import main
        self.main = main
        self.state = state_mod.get_state()
        self._saved = self.state.__dict__.copy()
        self.addCleanup(lambda: self.state.__dict__.update(self._saved))
        self.state.state = state_mod.CDState.PLAYING
        self.state.disc_id = "test-disc"
        self.state.tracks = [
            state_mod.TrackInfo(1, "One", 120),
            state_mod.TrackInfo(2, "Two", 150),
            state_mod.TrackInfo(3, "Three", 180),
        ]
        self.state.track_number = 2
        self.state.track_title = "Two"
        self.state.elapsed = 149
        self.state.repeat_disc = "off"
        self.state.repeat_track = "off"

    def test_end_of_disc_repeat_off_triggers_autoeject(self):
        with mock.patch.object(self.main.player, "get_player_status", return_value={"state": "stop"}), \
             mock.patch.object(self.main, "_call_local_api") as call_api, \
             mock.patch.object(self.main, "_schedule_broadcast"):
            self.main._on_track_end(3)
        self.assertEqual(self.state.state, state_mod.CDState.LOADED)
        self.assertEqual(self.state.track_number, 0)
        self.assertIsNone(self.state.track_title)
        call_api.assert_called_once()
        self.assertEqual(call_api.call_args[0][0], "/eject")

    def test_end_of_disc_repeat_disc_all_restarts_without_eject(self):
        self.state.repeat_disc = "all"
        with mock.patch.object(self.main.player, "get_player_status", return_value={"state": "stop"}), \
             mock.patch.object(self.main, "_call_local_api") as call_api, \
             mock.patch.object(self.main, "_schedule_broadcast"):
            self.main._on_track_end(3)
        self.assertEqual(self.state.repeat_disc, "all")
        self.assertEqual(self.state.track_number, 1)
        self.assertEqual(self.state.track_title, "One")
        self.assertEqual(self.state.elapsed, 0)
        call_api.assert_called_once()
        self.assertEqual(call_api.call_args[0][0], "/play")

    def test_end_of_disc_repeat_disc_once_restarts_then_ejects(self):
        self.state.repeat_disc = "once"
        with mock.patch.object(self.main.player, "get_player_status", return_value={"state": "stop"}), \
             mock.patch.object(self.main, "_call_local_api") as call_api, \
             mock.patch.object(self.main, "_schedule_broadcast"):
            self.main._on_track_end(3)
            self.assertEqual(self.state.repeat_disc, "off")
            self.assertEqual(self.state.track_number, 1)
            self.assertEqual(call_api.call_args[0][0], "/play")

            self.main._on_track_end(3)
            self.assertEqual(self.state.state, state_mod.CDState.LOADED)
            self.assertEqual(call_api.call_args[0][0], "/eject")

    def test_mid_disc_repeat_track_all_stops_and_replays_track(self):
        self.state.repeat_track = "all"
        with mock.patch.object(self.main.player, "stop") as stop_mock, \
             mock.patch.object(self.main.player, "get_player_status", return_value={"state": "play", "song": "2"}), \
             mock.patch.object(self.main, "_call_local_api") as call_api, \
             mock.patch.object(self.main, "_schedule_broadcast"):
            self.main._on_track_end(2)
        stop_mock.assert_called_once()
        self.assertEqual(self.state.repeat_track, "all")
        self.assertEqual(self.state.track_number, 2)
        self.assertEqual(self.state.track_title, "Two")
        self.assertEqual(self.state.elapsed, 0)
        call_api.assert_called_once()
        self.assertEqual(call_api.call_args[0][0], "/play/2")

    def test_mid_disc_repeat_track_once_replays_then_advances(self):
        self.state.repeat_track = "once"
        with mock.patch.object(self.main.player, "stop") as stop_mock, \
             mock.patch.object(self.main.player, "get_player_status", return_value={"state": "play", "song": "2"}), \
             mock.patch.object(self.main, "_call_local_api") as call_api, \
             mock.patch.object(self.main, "_schedule_broadcast"):
            self.main._on_track_end(2)
            stop_mock.assert_called_once()
            self.assertEqual(self.state.repeat_track, "off")
            self.assertEqual(self.state.track_number, 2)
            self.assertEqual(call_api.call_args[0][0], "/play/2")

            call_api.reset_mock()
            self.main._on_track_end(2)
            self.assertEqual(self.state.track_number, 3)
            self.assertEqual(self.state.track_title, "Three")
            call_api.assert_not_called()

    def test_repeat_track_once_takes_precedence_over_repeat_disc_once(self):
        self.state.repeat_track = "once"
        self.state.repeat_disc = "once"
        self.state.track_number = 3
        self.state.track_title = "Three"
        with mock.patch.object(self.main.player, "stop") as stop_mock, \
             mock.patch.object(self.main.player, "get_player_status", return_value={"state": "stop"}), \
             mock.patch.object(self.main, "_call_local_api") as call_api, \
             mock.patch.object(self.main, "_schedule_broadcast"):
            self.main._on_track_end(3)
            stop_mock.assert_called_once()
            self.assertEqual(self.state.repeat_track, "off")
            self.assertEqual(self.state.repeat_disc, "once")
            self.assertEqual(call_api.call_args[0][0], "/play/3")

            self.main._on_track_end(3)
            self.assertEqual(self.state.repeat_disc, "off")
            self.assertEqual(call_api.call_args[0][0], "/play")

            self.main._on_track_end(3)
            self.assertEqual(self.state.state, state_mod.CDState.LOADED)
            self.assertEqual(call_api.call_args[0][0], "/eject")


class RepeatApiTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        import main
        self.main = main
        self.state = state_mod.get_state()
        self._saved = self.state.__dict__.copy()
        self.addCleanup(lambda: self.state.__dict__.update(self._saved))
        self.state.repeat_disc = "off"
        self.state.repeat_track = "off"
        self.state.state = state_mod.CDState.LOADED
        self.state.disc_id = "api-disc"
        self.state.tracks = [
            state_mod.TrackInfo(1, "First", 100),
            state_mod.TrackInfo(3, "Third", 120),
        ]
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def test_get_and_post_repeat_and_status(self):
        r = self.client.get("/repeat")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"repeat_disc": "off", "repeat_track": "off"})

        r = self.client.post("/repeat", json={"repeat_disc": "all"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["repeat_disc"], "all")
        self.assertEqual(r.json()["repeat_track"], "off")

        r = self.client.post("/repeat", json={"repeat_track": "once"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["repeat_disc"], "off")
        self.assertEqual(r.json()["repeat_track"], "once")

        status = self.client.get("/status").json()
        self.assertEqual(status["repeat_disc"], "off")
        self.assertEqual(status["repeat_track"], "once")

        r = self.client.post("/repeat", json={"repeat_disc": "once", "repeat_track": "off"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get("/repeat").json(), {"repeat_disc": "once", "repeat_track": "off"})

    def test_post_repeat_validation_errors(self):
        for payload in ({}, {"repeat_disc": "invalid"}, {"repeat_track": 123}, {"unknown": "all"}, {"repeat_disc": True}):
            r = self.client.post("/repeat", json=payload)
            self.assertEqual(r.status_code, 422, f"Expected 422 for {payload}, got {r.status_code}")

        r = self.client.post("/repeat", content="not-json", headers={"Content-Type": "application/json"})
        self.assertEqual(r.status_code, 422)

    def test_repeat_disc_and_track_mutually_exclusive(self):
        for disc_mode in ("all", "once"):
            for track_mode in ("all", "once"):
                r = self.client.post("/repeat", json={"repeat_disc": disc_mode, "repeat_track": track_mode})
                self.assertEqual(r.status_code, 422, f"Expected 422 for {(disc_mode, track_mode)}")

        for disc_mode in ("all", "once"):
            for track_mode in ("all", "once"):
                r = self.client.post("/repeat", json={"repeat_disc": disc_mode})
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.json()["repeat_disc"], disc_mode)
                self.assertEqual(r.json()["repeat_track"], "off")

                r = self.client.post("/repeat", json={"repeat_track": track_mode})
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.json()["repeat_disc"], "off")
                self.assertEqual(r.json()["repeat_track"], track_mode)

                r = self.client.post("/repeat", json={"repeat_disc": disc_mode})
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.json()["repeat_disc"], disc_mode)
                self.assertEqual(r.json()["repeat_track"], "off")

    def test_eject_resets_repeat_modes(self):
        self.state.repeat_disc = "all"
        self.state.repeat_track = "once"
        with mock.patch.object(self.main.player, "eject"), \
             mock.patch.object(self.main, "_schedule_broadcast"):
            r = self.client.post("/eject")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get("/repeat").json(), {"repeat_disc": "off", "repeat_track": "off"})

    def test_play_track_supports_physical_track_numbers(self):
        with mock.patch.object(self.main, "_refresh_audio_devices"), \
             mock.patch.object(self.main, "_playback_device_ready", return_value=(True, "")), \
             mock.patch.object(self.main.player, "play") as play_mock, \
             mock.patch.object(self.main, "_schedule_broadcast"):
            r_bad = self.client.post("/play/2")
            self.assertEqual(r_bad.status_code, 400)

            r_ok = self.client.post("/play/3")
            self.assertEqual(r_ok.status_code, 200)
            self.assertEqual(self.state.track_number, 3)
            self.assertEqual(self.state.track_title, "Third")
            play_mock.assert_called_once_with(3, 2, alsa_device=self.state.alsa_device)


class RepeatEndOfDiscRaceTests(unittest.TestCase):
    def test_status_poll_during_mpv_exit_does_not_suppress_end_of_disc(self):
        import main
        import player

        state = state_mod.get_state()
        saved = state.__dict__.copy()
        self.addCleanup(lambda: state.__dict__.update(saved))
        state.state = state_mod.CDState.PLAYING
        state.disc_id = "race-disc"
        state.tracks = [state_mod.TrackInfo(i, f"Track {i}", 10) for i in range(1, 13)]
        state.track_number = 12
        state.track_title = "Track 12"
        state.repeat_disc = "all"
        state.repeat_track = "off"

        with ExitStack() as stack:
            p, procs, readers, _ = fake_player(stack)
            stack.enter_context(mock.patch.object(player, "_player", p))
            p.play(12, 12)
            readers[-1].finished.set()
            p._writer.frames_written = 750
            # Simulate mpv exiting before _monitor_mpv wakes up
            procs[0].terminated = True

            # Concurrent GET /status poll runs _sync_player_status and may move state to LOADED
            main._sync_player_status(state)
            self.assertEqual(state.state, state_mod.CDState.LOADED)

            # _monitor_mpv detects EOF and invokes _finish_segment -> _on_track_end,
            # which must still trigger repeat even though the poll already moved state to LOADED.
            p.set_on_track_end(main._on_track_end)
            with mock.patch.object(main, "_call_local_api") as call_api, \
                 mock.patch.object(main, "_schedule_broadcast"):
                player.CDPlayer._monitor_mpv(p, p._mpv_generation)

            call_api.assert_called_once()
            self.assertEqual(call_api.call_args[0][0], "/play")


if __name__ == "__main__":
    unittest.main()
