import unittest
from unittest.mock import patch

from calibration import read_status, reset_here, scan_and_reset, scan_candidates
from radio import CAT, lan_address


class Radio:
    replies = {"FA": "00014250000", "MD": "2", "NRS": "151", "TQ": "0"}

    def __init__(self, **replies):
        self.replies = self.replies | replies
        self.meter = iter(("-109", "-085", "-110"))
        self.writes = []

    def query(self, prefix, pattern):
        try:
            return next(self.meter) if prefix == "SMH" else self.replies[prefix]
        except StopIteration:
            raise TimeoutError from None

    def send(self, command):
        self.writes.append(command)


@patch("calibration.sleep")
class CalibrationTests(unittest.TestCase):
    def test_median_and_check_are_read_only(self, _sleep):
        radio = Radio()
        self.assertEqual(read_status(radio)["dbm"], -109)
        self.assertEqual(radio.writes, [])

    def test_reset_only_writes_documented_command(self, _sleep):
        radio = Radio()
        reset_here(radio, 14_250_000)
        self.assertEqual(radio.writes, ["NRS~;"])

    def test_guard_conditions(self, _sleep):
        for status in ({"TQ": "1"}, {"MD": "3"}, {"NRS": "152"}, {"FA": "00014255000"}):
            radio = Radio(**status)
            with self.assertRaises(ValueError):
                reset_here(radio, 14_250_000)
            self.assertEqual(radio.writes, [])

    def test_changed_frequency_during_sampling(self, _sleep):
        radio = Radio()
        query = radio.query
        frequencies = iter(("00014250000", "00014255000"))
        radio.query = lambda prefix, pattern: next(frequencies) if prefix == "FA" else query(prefix, pattern)
        with self.assertRaisesRegex(ValueError, "changed frequency"):
            reset_here(radio, 14_250_000)
        self.assertEqual(radio.writes, [])


class ScanRadio(Radio):
    def __init__(self, **replies):
        super().__init__(TS="1", LK="0")
        self.replies.update(replies)
        self.reset_at = None

    def query(self, prefix, pattern):
        if prefix == "SMH":
            return "-120" if int(self.replies["FA"]) == 14_253_000 else "-100"
        return super().query(prefix, pattern)

    def send(self, command):
        super().send(command)
        if command.startswith("FA"):
            self.replies["FA"] = command[2:-1]
        if command in ("TS0;", "TS1;"):
            self.replies["TS"] = command[2]
        if command == "NRS~;":
            self.reset_at = int(self.replies["FA"])


@patch("calibration.sleep")
class ScanTests(unittest.TestCase):
    def test_scans_and_restores_after_reset(self, _sleep):
        radio = ScanRadio()
        messages = []
        result = scan_and_reset(radio, 14_250_000, lambda: False, messages.append)
        self.assertEqual((result["scan_hz"], result["scan_dbm"], result["scan_count"]), (14_253_000, -120, 7))
        self.assertEqual(radio.reset_at, 14_253_000)
        self.assertEqual(radio.writes.count("NRS~;"), 1)
        self.assertEqual(radio.writes[-1], "FA00014250000;")
        self.assertEqual(radio.replies["TS"], "1")
        self.assertNotIn("TS1;", radio.writes)
        self.assertNotIn("TS0;", radio.writes)
        self.assertEqual(len(messages), 8)

    def test_cancellation_restores_without_reset(self, _sleep):
        radio = ScanRadio()
        result = scan_and_reset(radio, 14_250_000, lambda: bool(radio.writes), lambda _: None)
        self.assertEqual(result, {"cancelled": True})
        self.assertIsNone(radio.reset_at)
        self.assertEqual(radio.replies["FA"], "00014250000")

    def test_guard_conditions_prevent_writes(self, _sleep):
        for status in ({"LK": "1", "TS": "0"}, {"TQ": "1", "TS": "0"}):
            radio = ScanRadio(**status)
            with self.assertRaises(ValueError):
                scan_and_reset(radio, 14_250_000, lambda: False, lambda _: None)
            self.assertEqual(radio.writes, [])

    def test_enables_test_and_restores_it_after_vfo(self, _sleep):
        radio = ScanRadio(TS="0")
        scan_and_reset(radio, 14_250_000, lambda: False, lambda _: None)
        self.assertEqual(radio.writes[0], "TS1;")
        self.assertEqual(radio.writes[-2:], ["FA00014250000;", "TS0;"])
        self.assertEqual(radio.replies["TS"], "0")

    def test_cancellation_restores_test_after_returning_vfo(self, _sleep):
        radio = ScanRadio(TS="0")
        result = scan_and_reset(radio, 14_250_000,
                                lambda: any(cmd.startswith("FA") for cmd in radio.writes),
                                lambda _: None)
        self.assertEqual(result, {"cancelled": True})
        self.assertIsNone(radio.reset_at)
        self.assertEqual(radio.writes[-2:], ["FA00014250000;", "TS0;"])

    def test_unconfirmed_enable_never_moves_vfo(self, _sleep):
        radio = ScanRadio(TS="0")
        radio.send = radio.writes.append
        with self.assertRaisesRegex(ValueError, "Could not confirm TX TEST"):
            scan_and_reset(radio, 14_250_000, lambda: False, lambda _: None)
        self.assertEqual(radio.writes, ["TS1;"])

    def test_reports_test_restore_failure(self, _sleep):
        radio = ScanRadio(TS="0")
        send = radio.send

        def ignore_test_off(command):
            if command != "TS0;":
                send(command)

        radio.send = ignore_test_off
        with self.assertRaisesRegex(ValueError, "Could not restore TX TEST to off"):
            scan_and_reset(radio, 14_250_000, lambda: False, lambda _: None)
        self.assertEqual(radio.replies["FA"], "00014250000")
        self.assertEqual(radio.replies["TS"], "1")

    def test_leaves_test_on_if_radio_leaves_receive(self, _sleep):
        radio = ScanRadio(TS="0")

        def progress(text):
            if text.startswith("Sampling 2"):
                radio.replies["TQ"] = "1"

        with self.assertRaisesRegex(ValueError, "Check TX TEST on the K4"):
            scan_and_reset(radio, 14_250_000, lambda: False, progress)
        self.assertNotIn("TS0;", radio.writes)
        self.assertIsNone(radio.reset_at)

    def test_manual_retune_is_preserved(self, _sleep):
        radio = ScanRadio()

        def progress(text):
            if text.startswith("Sampling 2"):
                radio.replies["FA"] = "00014262000"

        with self.assertRaisesRegex(ValueError, "left in place"):
            scan_and_reset(radio, 14_250_000, lambda: False, progress)
        self.assertEqual(radio.replies["FA"], "00014262000")
        self.assertIsNone(radio.reset_at)

    def test_reports_unconfirmed_restore_after_connection_loss(self, _sleep):
        radio = ScanRadio()

        def progress(text):
            if text.startswith("Sampling 2"):
                def disconnect(prefix, pattern):
                    raise ConnectionError("K4 connection closed.")
                radio.query = disconnect

        with self.assertRaisesRegex(ValueError, "Could not restore 14.250000 MHz"):
            scan_and_reset(radio, 14_250_000, lambda: False, progress)
        self.assertIsNone(radio.reset_at)

    def test_candidates_stay_on_band(self, _sleep):
        self.assertEqual(scan_candidates(14_349_000), [14_340_000, 14_343_000, 14_346_000, 14_349_000])
        with self.assertRaisesRegex(ValueError, "supported amateur band"):
            scan_candidates(10_000_000)


class TransportTests(unittest.TestCase):
    def test_fragmented_cat_and_unsolicited_reply(self):
        messages = iter((b"FA00014250000;S", b"MH-109;"))
        commands = []
        cat = CAT(commands.append, lambda timeout: next(messages))
        self.assertEqual(cat.query("SMH", "[+-][0-9]{3}"), "-109")
        self.assertEqual(commands, ["SMH;"])

    def test_rejection_is_not_success(self):
        cat = CAT(lambda command: None, lambda timeout: b"?;")
        with self.assertRaisesRegex(ValueError, "rejected"):
            cat.query("TQ", "[01]")

    def test_lan_rejects_public_addresses(self):
        self.assertEqual(lan_address("192.168.0.16"), "192.168.0.16")
        with self.assertRaises(ValueError):
            lan_address("8.8.8.8")


if __name__ == "__main__":
    unittest.main()
