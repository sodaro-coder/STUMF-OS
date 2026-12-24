"""The hardware report: private things stay out, his answers go in, a virtual machine never passes for a PC."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from stumfos import hardware as h

D = {"t": 1798099200, "virtual": "", "rows": [["Wi-Fi", "ok", "iwlwifi, sees 7 networks"]], "memory": "700 MB in use of 3900", "version": "f44-20261224-0809"}


class Report(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        p = mock.patch.object(h, "ANSWERS", self.d / "answers.json")
        p.start()
        self.addCleanup(p.stop)

    def test_private_things_stay_out(self):
        t = h.scrub("usb 1-2: SerialNumber: 4C530001230911118273 at aa:bb:cc:dd:ee:ff from 192.168.1.20 ssid=MyHome")
        for x in ("4C53", "aa:bb", "192.168", "MyHome"):
            self.assertNotIn(x, t)

    def test_answers_count_only_when_known(self):
        h.ANSWERS.write_text(json.dumps({"sound": "yes", "mic": "quiet", "screen": "rm -rf", "evil": "x"}))
        t = h.text(D)
        self.assertIn("OK       Sound from the speakers: works", t)
        self.assertIn("PROBLEM  Microphone: records only silence", t)
        self.assertIn("1 problem found", t)
        self.assertNotIn("rm -rf", t)

    def test_answers_that_arent_a_list_of_words(self):
        for x in ("[]", "nonsense", '{"sound": {"a": 1}}'):
            h.ANSWERS.write_text(x)
            self.assertIn("not tried yet", h.text(D))

    def test_a_virtual_machine_says_so(self):
        self.assertNotIn("virtual", h.text(D))
        self.assertIn("proves nothing about a real PC", h.text({**D, "virtual": "kvm"}).splitlines()[2])

    def test_one_odd_part_never_costs_the_report(self):
        with mock.patch.object(h, "wifi", side_effect=ValueError("odd")), mock.patch.object(h, "heat", return_value=("Heat", "ok", "")), mock.patch.object(h, "internet", return_value=("Internet", "ok", "")):
            r = h.auto(0)["rows"]
        self.assertTrue([x for x in r if "couldn't be checked (ValueError)" in x[2]])

    def test_answer_times_are_read_and_judged(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t, "aj/.stumf/memory/answer_times.json")
            f.parent.mkdir(parents=True)
            real = Path.glob
            with mock.patch.object(Path, "glob", lambda self, pat: real(Path(t), pat) if str(self) == "/home" else real(self, pat)):
                self.assertIsNone(h.answer_times())
                f.write_text(json.dumps([{"t": 1, "words_ms": 1800, "voice_ms": 2600, "done_ms": 4000}] * 19 + [{"t": 2, "told_ms": 900, "words_ms": 9000, "done_ms": 9900}, {"t": 3}, 7]))
                self.assertEqual(h.answer_times()[1:], ("ok", "the last 20: first words after 1.8 s, slowest 1.8 s, first sound after 2.6 s"))
                f.write_text(json.dumps([{"t": 1, "words_ms": 31000, "done_ms": 40000}]))
                self.assertEqual(h.answer_times()[1], "look")
                f.write_text("[{")
                self.assertIsNone(h.answer_times())

    def test_tone_and_loudness(self):
        h.tone(self.d / "a.wav")
        self.assertGreater(h.loudness(self.d / "a.wav"), 1000)


if __name__ == "__main__":
    unittest.main()
