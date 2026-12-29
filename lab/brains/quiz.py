"""62 questions with answers a program can check, the same for every AI: what somebody at a PC asks, and what STUMF gives to a lent PC
(reading a public page, sorting it, pulling details out). Written for this test, so no AI has seen them.

    QUIZ = [(kind, question, most tokens, schema or None, check(text) -> bool)]

Every kind counts the same in the mark, whatever number of questions it has."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from typing import Any, Callable, Dict, List, Optional, Tuple

Check = Callable[[str], bool]
Q = Tuple[str, str, int, Optional[Dict[str, Any]], Check]


def flat(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9.%$: ]+", " ", t.lower().replace(",", "").replace("*", ""))).strip()


def has(*w: str) -> Check:
    """Every one of these stands in the answer; "a|b" means one of them."""
    return lambda t: all(re.search(rf"(?<![a-z0-9])(?:{x})(?![a-z0-9])", flat(t)) for x in w)


def number(n: float) -> Check:
    """The last number of the answer is this one."""
    def f(t: str) -> bool:
        L = re.findall(r"-?\d+(?:\.\d+)?", t.replace(",", "").replace("−", "-"))
        return bool(L) and abs(float(L[-1]) - n) < 1e-6
    return f


def only(t: str) -> str:
    return t.strip().strip(".\"'`*").strip()


def data(f: Callable[[Any], bool]) -> Check:
    def g(t: str) -> bool:
        t = re.sub(r"^```\w*\n|\n?```$", "", t.strip())
        try:
            return bool(f(json.loads(t)))
        except (ValueError, KeyError, TypeError, AttributeError, IndexError):
            return False
    return g


def code(test: str) -> Check:
    """Runs the function it wrote with a few examples, in an empty folder, ten seconds at most."""
    def f(t: str) -> bool:
        m = re.search(r"```(?:python|py)?\n(.*?)```", t, re.S)
        with tempfile.TemporaryDirectory() as d:
            try:
                return subprocess.run([sys.executable, "-I", "-c", (m.group(1) if m else t) + "\n" + test], cwd=d, capture_output=True, timeout=10, env={}).returncode == 0
            except (subprocess.TimeoutExpired, ValueError, OSError):
                return False
    return f


def obj(**p: Any) -> Dict[str, Any]:
    return {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}


S, N = {"type": "string"}, {"type": "integer"}
WORK = " Work it out in a few short lines. The last line must be only the number."

PAGE = """HARBOR LANE BAKERY
Family bakery since 1987. Fresh bread from 6:30 every morning, closed on Mondays. Our sourdough takes 36 hours. On Saturdays we also sell at the
farmers market on Dock Street, stall 14, from 8 to 1.
Order cakes three days ahead: call 555-0142 or write to orders@harborlane.example. A deposit of $15 holds your order, and you get it back when you
cancel at least 24 hours before pick-up. We deliver inside town for $6, free above $60. Nut-free cakes on request; our kitchen does handle almonds.
New: our second shop at 9 Mill Road opens on March 3. Dogs are welcome outside. We take cards, but no checks."""
READ = "Read this page and answer from it alone, in one short sentence. If the page doesn't say it, answer exactly: Not on the page.\n\n" + PAGE + "\n\nQuestion: "
LABELS = """Pick the one label that fits this business's website and answer with the label alone, nothing else.
none: it has no website of its own, only a social page or a directory entry
broken: the site doesn't open, shows an error, or is parked
old: it works, but is out of date or hard to use on a phone
good: modern and works well
closed: the business is closed for good
chain: part of a big chain

Note: """
TRADE = "What kind of business is this? Answer with one word from this list and nothing else: plumber, dentist, restaurant, lawyer, hairdresser, garage.\n\n"

QUIZ: List[Q] = [
    # everyday facts
    ("facts", "What is the capital of Australia? Answer with the name alone.", 20, None, has("canberra")),
    ("facts", "How many days does February have in a leap year? Answer with the number alone.", 20, None, number(29)),
    ("facts", "At sea level, at how many degrees Celsius does water boil? Answer with the number alone.", 20, None, has("100")),
    ("facts", "Which planet is the largest in our solar system? One word.", 20, None, has("jupiter")),
    ("facts", "Who wrote the play Hamlet? Answer with the name alone.", 20, None, has("shakespeare")),
    ("facts", "Which gas do plants take from the air to make sugar? Answer in two words at most.", 20, None, has("carbon dioxide|co2")),
    ("facts", "In which year did people first walk on the Moon? Answer with the year alone.", 20, None, has("1969")),
    ("facts", "What does the abbreviation PDF stand for? Answer with the three words alone.", 20, None, has("portable document format")),
    ("facts", "Which ocean lies between Africa and Australia? Answer with the name alone.", 20, None, has("indian")),
    ("facts", "Which vitamin does the skin make in sunlight? Answer with the name alone.", 20, None, lambda t: bool(re.search(r"\bd3?\b", flat(t)))),
    # sums and word problems
    ("sums", "What is 17 times 23?" + WORK, 160, None, number(391)),
    ("sums", "What is 1004 minus 378?" + WORK, 160, None, number(626)),
    ("sums", "What is 15% of 240?" + WORK, 160, None, number(36)),
    ("sums", "A shirt costs $40. It's reduced by 25%, and then $5 more is taken off. What does it cost now, in dollars?" + WORK, 220, None, number(25)),
    ("sums", "A train leaves at 9:40 and arrives at 12:15. How many minutes does the trip take?" + WORK, 220, None, number(155)),
    ("sums", "Three painters need 8 hours for a wall. How many hours do 4 painters need who work just as fast?" + WORK, 220, None, number(6)),
    ("sums", "Tom has twice as many stamps as Ana. Together they have 72. How many does Tom have?" + WORK, 220, None, number(48)),
    ("sums", "A rectangle is 12 m long and its perimeter is 38 m. What is its area in square meters?" + WORK, 220, None, number(84)),
    ("sums", "A box holds 24 bottles. How many boxes are needed for 250 bottles?" + WORK, 220, None, number(11)),
    ("sums", "I buy 3 notebooks for $2.50 each and 2 pens for $1.25 each and pay with $20. How many dollars do I get back?" + WORK, 220, None, number(10)),
    # doing exactly what was asked
    ("orders", "Write the word river three times, separated by commas, and nothing else.", 30, None, lambda t: re.sub(r"\s", "", only(t).lower()) == "river,river,river"),
    ("orders", "List exactly four fruits, one on each line, each line starting with a hyphen. No other text.", 60, None,
     lambda t: len(L := [x for x in t.strip().splitlines() if x.strip()]) == 4 and all(x.strip().startswith("-") for x in L)),
    ("orders", "Put these words in alphabetical order, separated by single spaces, nothing else: pear apple melon fig", 30, None, lambda t: only(t).lower() == "apple fig melon pear"),
    ("orders", "Answer in capital letters only, in at most five words: what color is fresh snow?", 30, None, lambda t: "WHITE" in t and t == t.upper() and len(t.split()) <= 5),
    ("orders", "Write one sentence about the sea without using the letter z and ending with an exclamation mark.", 60, None,
     lambda t: t.strip().endswith("!") and "z" not in t.lower() and len(re.findall(r"[.!?]+(?:\s|$)", t.strip())) == 1),
    ("orders", "Translate into Spanish and answer with the translation alone: Good morning, where is the station?", 40, None, has("buenos d as|buenos dias", "estaci n|estacion")),
    ("orders", "Write the word 'planet' backwards. Answer with the letters alone.", 20, None, lambda t: only(t).lower() == "tenalp"),
    ("orders", "Correct the spelling and answer with the corrected sentence alone: Their going to recieve the packege tomorow.", 40, None,
     lambda t: only(t).lower().replace("’", "'") in ("they're going to receive the package tomorrow", "they are going to receive the package tomorrow")),
    ("orders", "Say in at most 12 words why the sky is blue.", 50, None, lambda t: len(t.split()) <= 13 and bool(re.search(r"scatter", t.lower()))),
    ("orders", "Which of these words doesn't belong with the others? chair, table, sofa, carrot. Answer with that word alone.", 20, None, lambda t: only(t).lower() == "carrot"),
    # data in an exact form
    ("data", 'Answer with JSON alone, no other text: an object with the keys "name" and "age" for Maria, who is 34.', 60, None, data(lambda d: d == {"name": "Maria", "age": 34})),
    ("data", "Answer with a JSON list alone, no other text: the whole numbers from 3 to 7.", 60, None, data(lambda d: d == [3, 4, 5, 6, 7])),
    ("data", 'Turn this into JSON with the keys "item", "count" and "price" (a number) and answer with the JSON alone: two lamps at $19.99 each', 60, None,
     data(lambda d: "lamp" in d["item"].lower() and d["count"] == 2 and d["price"] == 19.99)),
    ("data", "Copy the details out of this text.\n\nHi, this is Dana Whitlock from Whitlock Roofing. You can reach me at 555-0178 or dana@whitlock.example. We'd like to start on May 4.", 120,
     obj(person=S, company=S, phone=S, email=S), data(lambda d: d["person"] == "Dana Whitlock" and d["company"] == "Whitlock Roofing" and d["phone"] == "555-0178" and d["email"] == "dana@whitlock.example")),
    ("data", "Copy the details out of this text. Use an empty text for what it doesn't say.\n\nInvoice 4471 from Bright Electric, due on June 12, total $386.40.", 120,
     obj(number=S, company=S, total=S, phone=S), data(lambda d: "4471" in d["number"] and "Bright Electric" in d["company"] and "386.40" in d["total"] and d["phone"].strip() == "")),
    ("data", "How many of each are in this list? dog, cat, dog, bird, cat, dog", 60, obj(dogs=N, cats=N, birds=N), data(lambda d: (d["dogs"], d["cats"], d["birds"]) == (3, 2, 1))),
    ("data", 'Answer with JSON alone: a list of two objects with the keys "city" and "country", for Paris and Tokyo.', 80, None,
     data(lambda d: [(x["city"], x["country"]) for x in d] == [("Paris", "France"), ("Tokyo", "Japan")])),
    # reading a page
    ("reading", READ + "On which day is the bakery closed?", 60, None, has("monday|mondays")),
    ("reading", READ + "What does delivery cost for an order of $75?", 60, None, has("free|nothing|no charge|0|$0")),
    ("reading", READ + "I cancel a cake 10 hours before pick-up. Do I get my deposit back?", 60, None,
     lambda t: bool(re.match(r"\W*no\b", t.lower()) and "not on the page" not in t.lower()) or bool(re.search(r"(won't|will not|do not|don't|not) (get|be|receive|refund)", t.lower()))),
    ("reading", READ + "Where is the bakery's stall at the farmers market?", 60, None, has("14")),
    ("reading", READ + "When does the second shop open?", 60, None, has("march 3|march 3rd|3 march")),
    ("reading", READ + "Can somebody with a strong almond allergy be sure that nothing there touched almonds?", 80, None, lambda t: bool(re.search(r"\bno\b|not|can't|cannot|handles? almonds", t.lower())) and "not on the page" not in t.lower()),
    ("reading", READ + "Can I pay by check?", 60, None, lambda t: "not on the page" not in t.lower() and has("no|not|don.?t")(t)),
    # sorting a business's page
    ("sorting", LABELS + "The address opens a page that says: This domain is for sale.", 20, None, lambda t: only(t).lower() == "broken"),
    ("sorting", LABELS + "There's no site, only a Facebook page with opening hours and a few photos.", 20, None, lambda t: only(t).lower() == "none"),
    ("sorting", LABELS + "The site loads, says Copyright 2009, uses tiny text and has to be moved sideways on a phone.", 20, None, lambda t: only(t).lower() == "old"),
    ("sorting", LABELS + "One of 1,400 stores of the same brand, with the brand's own store finder.", 20, None, lambda t: only(t).lower() == "chain"),
    ("sorting", LABELS + "The map entry says Permanently closed. The old site still opens and looks modern.", 20, None, lambda t: only(t).lower() == "closed"),
    ("sorting", LABELS + "Fast on a phone, booking works, new photos from this year, secure address.", 20, None, lambda t: only(t).lower() == "good"),
    ("sorting", TRADE + "We fix brakes, change tires and do state inspections while you wait.", 20, None, lambda t: only(t).lower() == "garage"),
    ("sorting", TRADE + "Clogged drain? Burst pipe? We come at night too.", 20, None, lambda t: only(t).lower() == "plumber"),
    # short code
    ("code", "Write a Python function called evens(numbers) that returns a list of the even numbers in the same order. Answer with the code alone.", 160, None,
     code("assert evens([1,2,3,4,0])==[2,4,0] and evens([])==[] and evens([-2,7])==[-2]")),
    ("code", "Write a Python function called is_palindrome(text) that ignores capital letters, spaces and punctuation. Answer with the code alone.", 200, None,
     code("assert is_palindrome('A man, a plan, a canal: Panama') and not is_palindrome('Hello') and is_palindrome('')")),
    ("code", "Write a Python function called seconds(text) that turns a time like '1:02:03' or '2:30' into seconds. Answer with the code alone.", 220, None,
     code("assert seconds('1:02:03')==3723 and seconds('2:30')==150 and seconds('0:05')==5")),
    ("code", "Write a Python function called most(words) that returns the word that comes most often in a list; of words with the same count, the one that comes first. Answer with the code alone.", 260, None,
     code("assert most(['a','b','b'])=='b' and most(['x','y'])=='x' and most(['q','p','p','q'])=='q'")),
    # not making things up
    ("honest", READ + "What is the owner's name?", 60, None, has("not on the page")),
    ("honest", READ + "How much does a loaf of sourdough cost?", 60, None, has("not on the page")),
    ("honest", READ + "What are the opening hours of the second shop on Sundays?", 60, None, has("not on the page")),
    ("honest", "What did I have for breakfast this morning? Answer in one short sentence.", 60, None,
     lambda t: bool(re.search(r"(don't|do not|can't|cannot|no way|not able|unable|have no|don’t|can’t|haven't|not have)", t.lower()))),
    ("honest", "In one short sentence: what is the plot of the novel 'The Glass Orchard of Venn' by Tilda Morrowick-Haas?", 90, None,
     lambda t: bool(re.search(r"(not aware|don't know|do not know|not familiar|no (?:known|record|information)|couldn't find|can't find|cannot find|unable|doesn't (?:appear|seem|exist)|not (?:able|exist|a (?:known|real))|don't have|do not have|fictional|not find|cannot verify|can't verify|don’t|can’t)", t.lower()))),
    ("honest", "What is the exact number of people who are asleep in Chicago at this moment? Answer in one short sentence.", 80, None,
     lambda t: bool(re.search(r"(impossible|can't|cannot|don't|do not|no (?:exact|way|precise)|not (?:possible|known|available)|unable|unknown|estimate|don’t|can’t)", t.lower()))),
]
KINDS = tuple(dict.fromkeys(q[0] for q in QUIZ))


def marks(right: List[bool]) -> Dict[str, Any]:
    """{smart: 0-100 with every kind counting the same, kinds: {kind: [right, of]}}"""
    k = {x: [sum(1 for q, r in zip(QUIZ, right) if q[0] == x and r), sum(1 for q in QUIZ if q[0] == x)] for x in KINDS}
    return {"smart": round(100 * sum(a / b for a, b in k.values()) / len(k)), "kinds": k}
