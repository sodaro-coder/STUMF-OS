"""The small AI's jobs, checks and limits, without a model: the test on GitHub (.github/workflows/model.yml) measures the models themselves."""
import json
import math
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from stumfos import hardware
from stumfos import smallai as S

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lab/smallai"))
import bench as B  # noqa: E402
from examples import all_examples  # noqa: E402


def reply(content, ps=None):
    toks = ps or [(c, .99) for c in content]
    return {"choices": [{"message": {"content": content}, "logprobs": {"content": [{"token": t, "logprob": math.log(p)} for t, p in toks]}}]}


class Checks(unittest.TestCase):
    def test_how_sure_counts_only_the_answer_itself(self):
        r = reply('{"pick": "bill"}', [('{"', .01), ('pick', .9), ('": "', .02), ('bill', .97), ('"}', .5)])
        self.assertAlmostEqual(S.judge("sort", r, "x")["score"], .97)
        self.assertTrue(S.judge("sort", r, "x", keep=.9)["sure"])
        self.assertFalse(S.judge("sort", r, "x", keep=.98)["sure"])

    def test_a_pick_is_weighed_against_the_other_labels_only(self):
        r = reply('{"pick": "bill"}', [('{"pick": "', .2), ('bill', .4), ('"}', .9)])
        top = lambda **k: [{"token": t, "logprob": math.log(p)} for t, p in k.items()]      # noqa: E731
        r["choices"][0]["logprobs"]["content"][1]["top_logprobs"] = top(bill=.4, The=.5, promo=.02, B=.05)
        self.assertAlmostEqual(S.judge("sort", r, "x")["score"], .4 / .42, 3)
        r["choices"][0]["logprobs"]["content"][1]["top_logprobs"] = top(bill=.4, promo=.4)
        self.assertFalse(S.judge("sort", r, "x")["sure"])

    def test_numbers_and_words_must_stand_in_the_text(self):
        t = "We'd take $1,250.00 or 310k. Call 555-0108, 14 Birchwood Ln."
        for ok in ("1250", "$1,250", "310,000", "310k", "555-0108", "14 birchwood ln"):
            self.assertTrue(S.stands_in(ok, t), ok)
        for bad in ("1251", "14 Birchwood Lane", "555-0109", ""):
            self.assertFalse(S.stands_in(bad, t), bad)

    def test_a_bigger_ai_is_held_to_the_same_rules(self):
        self.assertTrue(S.judge("sort", {"choices": [{"message": {"content": 'Sure! {"pick": "bill"}'}}]}, "x")["sure"])
        self.assertFalse(S.judge("sort", {"choices": [{"message": {"content": "bill"}}]}, "x")["valid"])

    def test_every_job_makes_a_request_the_server_takes(self):
        for job, more, _, text, _t in all_examples():
            b = json.loads(json.dumps(S.request(job, text, **more)))
            self.assertEqual(b["response_format"]["json_schema"]["schema"]["additionalProperties"], False)
        with self.assertRaises(ValueError):
            S.request("think", "x")


class Marks(unittest.TestCase):
    def rows(self, right, score=.99):
        return [{"job": "sort", "tune": n % 2 == 0, "right": right(n), "score": score, "valid": True} for n in range(40)]

    def test_the_examples_that_tune_dont_count(self):
        m = B.marks(self.rows(lambda n: n % 2 == 0), "sort")                      # perfect while tuning, wrong on the rest
        self.assertEqual((m["passed"], m["sure"], m["sure_right"]), (False, 20, 0))
        self.assertTrue(B.marks(self.rows(lambda n: n != 1), "sort")["passed"])

    def test_too_seldom_sure_is_no_pass(self):
        rows = self.rows(lambda n: True)
        for r in rows[:30]:
            r["score"] = .1
        self.assertFalse(B.marks(rows, "sort")["passed"])

    def test_right_answers(self):
        self.assertTrue(B.right("fields", {"a": "$310,000", "b": None}, {"a": "310,000", "b": None}))
        self.assertFalse(B.right("fields", {"a": "$310,000", "b": None}, {"a": "310,000", "b": "555"}))
        self.assertFalse(B.right("summary", [["12"]], "It was 120."))


class Report(unittest.TestCase):
    def test_the_hardware_report_tries_it_only_when_the_file_is_there(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(S.MODEL, {"file": "m.gguf", "name": "M", "needs_mb": 1}), \
                mock.patch.object(hardware.live, "is_live", return_value=True), mock.patch.object(hardware.live, "stick_files") as at:
            at.return_value.__enter__.return_value = Path(t)
            self.assertIsNone(hardware.small_ai())
            Path(t, "m.gguf").write_bytes(b"x")
            with mock.patch.object(S, "measure", return_value={"right": 3, "of": 3, "write_per_s": 4.2, "read_per_s": 21.0, "seconds": 9.0, "peak_mb": 1900, "temp_before": 48.0, "temp_after": 61.0}):
                r = hardware.small_ai()
            self.assertEqual(r[1], "ok")
            self.assertIn("4.2 and reads 21 tokens a second", r[2])
            with mock.patch.object(S, "measure", side_effect=RuntimeError("it stopped while starting")):
                self.assertEqual(hardware.small_ai()[1], "look")

    def test_measure_always_stops_the_server(self):
        r = types.SimpleNamespace(start=lambda stop_if: None, ask=mock.Mock(side_effect=OSError("gone")), stop=mock.Mock(), usage=dict)
        with self.assertRaises(OSError):
            S.measure(r, lambda: 50.0)
        r.stop.assert_called_once()


if __name__ == "__main__":
    unittest.main()
