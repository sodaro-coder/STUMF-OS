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
        self.assertIn("PROBLEM  Microphone: heard only silence", t)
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

    def test_the_heat_test_has_a_name_and_runs(self):
        with mock.patch.object(h, "temperature", return_value=50.0), mock.patch.object(h.bench, "throttled", return_value=0):
            self.assertEqual(h.heat(1)[1], "ok")
        with mock.patch.object(h, "heat", side_effect=ConnectionResetError()), mock.patch.object(h, "wifi", return_value=None), mock.patch.object(h, "internet", return_value=None):
            r = h.auto(0)["rows"]
        self.assertIn(("Heat", "look", "couldn't be checked (ConnectionResetError)"), r)
        self.assertNotIn("lambda", str(r))

    def test_what_every_such_kernel_says_is_no_alarm(self):
        """The lines of the first start on the real PC, 2026-12-24."""
        err = ["virt/tdx: TDX not supported by the host platform", "ACPI BIOS Error (bug): Could not resolve symbol [\\_SB.UBTC.RUCC], AE_NOT_FOUND (20260408/psargs-365)",
               "ACPI Error: Aborting method \\_SB.PC00.XHCI.RHUB.HS03._PLD due to previous error (AE_NOT_FOUND) (20260408/psparse-543)"]
        log = [*err, "systemd-boot-clear-sysfail.service - Clear SysFail Entry If The Boot Is Successful skipped, unmet condition check ConditionPathExists=/sys/firmware/efi/efivars/LoaderEntrySysFail-4a67b082"]

        def fake(*a, **_k):
            self.assertIn("_TRANSPORT=kernel", a)
            return mock.Mock(stdout="\n".join(err if "-p" in a else log))
        with mock.patch.object(h, "run", fake):
            self.assertEqual([x[1] for x in h.kernel_words()], ["ok", "ok"])
            err += ["iwlwifi 0000:00:14.3: no suitable firmware found!", "ata1.00: failed command: READ FPDMA QUEUED 11", "ata1.00: failed command: READ FPDMA QUEUED 12"]
            log += ["iwlwifi 0000:00:14.3: Direct firmware load for iwlwifi-QuZ-a0-hr-b0-77.ucode failed with error -2"]
            d, k = h.kernel_words()
        self.assertEqual(d[:2], ("Drivers", "look"))
        self.assertIn("iwlwifi-QuZ", d[2])
        self.assertTrue(k[2].startswith("2 complaints"), k[2])

    def test_he_is_asked_about_every_way_out(self):
        ways = [{"id": "c|hdmi-output-0", "name": "HDMI", "there": True}, {"id": "c|hdmi-output-1", "name": "TV (HDMI)", "there": True}, {"id": "c|hp", "name": "Headphones", "there": False}]
        for said, sound, tried in ((["n", "y"], "yes", 2), (["n", "n", "n"], "no", 3), (["", "", ""], "skip", 3)):
            got, played = {}, []
            with mock.patch.object(h.pcsound, "sockets", return_value=ways), mock.patch.object(h.pcsound, "test", lambda _s, _k, i: played.append(i)), mock.patch("builtins.input", side_effect=said), mock.patch("builtins.print"):
                h.ask_sound(got)
            self.assertEqual((got["sound"], len(played)), (sound, tried))
        h.ANSWERS.write_text(json.dumps({"sound": "yes", "sound_on": "TV (HDMI)\r\nPROBLEM $(x)", "mic": "none"}))
        t = h.text(D)
        self.assertIn("OK       Sound from the speakers: works: TV (HDMI)PROBLEM (x)", t)
        self.assertIn("NOT HERE  Microphone: nothing to try", t)


if __name__ == "__main__":
    unittest.main()
