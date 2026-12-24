"""`sudo` as STUMF sees it: with nobody at a keyboard it goes to the admin helper, in a terminal it's the real one."""
import unittest
from unittest import mock

from stumfos import daemon, sudo_shim


class Real(Exception):
    pass


class Shim(unittest.TestCase):
    def go(self, a, tty, answer=None):
        with mock.patch.object(sudo_shim.os, "execv", side_effect=Real), mock.patch.object(sudo_shim.sys, "stdin", mock.Mock(isatty=lambda: tty)), \
                mock.patch.object(daemon, "ask", return_value=answer or {"code": 0}) as ask:
            return sudo_shim.main(a), ask

    def test_the_helper_answers_when_nobody_can_type(self):
        for a, tty in ((["-n", "systemctl", "restart", "x"], True), (["-n", "systemctl", "restart", "x"], False), (["systemctl", "restart", "x"], False)):
            code, ask = self.go(a, tty)
            self.assertEqual((code, ask.call_args.kwargs["argv"]), (0, ["systemctl", "restart", "x"]), a)

    def test_the_real_one_when_he_sits_there_or_a_password_is_given(self):
        for a, tty in ((["dnf", "upgrade"], True), (["-S", "dnf", "upgrade"], False), (["-u", "root", "id"], False), (["A=1", "id"], False)):
            with self.assertRaises(Real, msg=str(a)):
                self.go(a, tty)

    def test_what_needs_him_says_so(self):
        self.assertEqual(self.go(["passwd", "root"], False, {"ask": "it changes a password"})[0], 1)


if __name__ == "__main__":
    unittest.main()
