"""The backlog the Engineering Center reads keeps its shape."""
import json
import unittest
from pathlib import Path


class Backlog(unittest.TestCase):
    def test_shape(self):
        L = json.loads((Path(__file__).resolve().parents[1] / "engineering/backlog.json").read_text())["items"]
        self.assertEqual(len({x["id"] for x in L}), len(L))
        for x in L:
            self.assertIn(x["kind"], ("work", "bug", "improve"))
            self.assertIn(x["state"], ("open", "doing", "done"))
            self.assertTrue(x["title"] and x["why"])
            self.assertEqual(x["rank"], round(x["impact"] * 2 - x["risk"] - x["effort"] * .5, 1), x["id"])


if __name__ == "__main__":
    unittest.main()
