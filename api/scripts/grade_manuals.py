"""Blind grading for the test on real manuals. The rules are in demo/manuals/RULES.md.

    uv run python scripts/grade_manuals.py prepare     writes shuffled batches for the graders
    uv run python scripts/grade_manuals.py collect     checks the grades and saves them
    uv run python scripts/grade_manuals.py sample      writes 20 answers for a person to grade
    uv run python scripts/grade_manuals.py person      takes in the person's grades

Add --second for the second test. Batches and the list of who wrote what stay outside the project
until everything is graded.
"""

import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

SECOND = "--second" in sys.argv
RESULTS = (Path(__file__).resolve().parents[2] / "demo/results"
           / f"manuals{'-2' if SECOND else ''}.json")
PRIVATE = Path.home() / f".cache/cited-bot/manuals/grading{'-2' if SECOND else ''}"
QUESTIONS = 105 if SECOND else 210
GRADES = {True: {"correct", "incomplete", "wrong", "no_answer"}, False: {"correct", "wrong"}}
SIZE = 35


def blind(text: str) -> str:
    """Without what gives the bot away: source numbers, bold, and its offer to call a person."""
    text = re.sub(r"\s*\[\d+\]|\*\*", "", text)
    return text.replace("Want me to pass this to a person?", "").strip()


def item(row: dict, who: str, number: str) -> dict:
    answerable = row["category"] != "Unanswerable"
    return {"n": number, "question": row["question"], "answer": blind(row[who]["answer"]),
            "reference": row["reference"] if answerable else "NOT IN THE MANUAL"}


def prepare() -> None:
    rows = json.loads(RESULTS.read_text())
    if len(rows) != QUESTIONS:
        sys.exit(f"Only {len(rows)} of {QUESTIONS} questions are answered. Finish the run first.")
    todo = [(r, who) for r in rows for who in ("bot", "plain")]
    random.Random(20261229).shuffle(todo)
    PRIVATE.mkdir(exist_ok=True)
    key = {}
    for b in range(0, len(todo), SIZE):
        batch = []
        for i, (r, who) in enumerate(todo[b:b + SIZE]):
            number = f"{b + i + 1:03}"
            key[number] = [r["id"], who]
            batch.append(item(r, who, number))
        name = f"batch-{b // SIZE + 1:02}.json"
        (PRIVATE / name).write_text(json.dumps(batch, indent=1, ensure_ascii=False))
    (PRIVATE / "key.json").write_text(json.dumps(key))
    print(f"{len(todo)} answers in {len(list(PRIVATE.glob('batch-??.json')))} batches")


def collect() -> None:
    rows = {r["id"]: r for r in json.loads(RESULTS.read_text())}
    key, seen = json.loads((PRIVATE / "key.json").read_text()), set()
    for f in sorted(PRIVATE.glob("batch-??.grades.json")):
        for g in json.loads(f.read_text()):
            row_id, who = key[g["n"]]
            row = rows[row_id]
            if g["grade"] not in GRADES[row["category"] != "Unanswerable"] or g["n"] in seen:
                sys.exit(f"{f.name}, {g['n']}: grade {g['grade']!r} isn't allowed, or is double")
            seen.add(g["n"])
            row[who] |= {"grade": g["grade"], "why": g["why"],
                         "reference_doubted": bool(g.get("reference_doubted"))}
    if missing := set(key) - seen:
        sys.exit(f"{len(missing)} grades are missing: {sorted(missing)[:10]}")
    save(list(rows.values()))


def save(rows: list[dict]) -> None:
    RESULTS.write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
    for who in ("bot", "plain"):
        for answerable in (True, False):
            some = [r[who] for r in rows if (r["category"] != "Unanswerable") == answerable]
            print(who, "answerable" if answerable else "not in the manual", len(some),
                  dict(Counter(a.get("person", a["grade"]) for a in some)))


def sample() -> None:
    rows = json.loads(RESULTS.read_text())
    pick = random.Random(20)
    chosen = [(r, who) for who in ("bot", "plain") for r in pick.sample(rows, 10)]
    pick.shuffle(chosen)
    (PRIVATE / "person-key.json").write_text(json.dumps([[r["id"], who] for r, who in chosen]))
    items = [item(r, who, str(i)) for i, (r, who) in enumerate(chosen, 1)]
    (PRIVATE / "person.json").write_text(json.dumps(items, indent=1, ensure_ascii=False))
    print(PRIVATE / "person.json")


def person() -> None:
    """Reads person-grades.json: a list of 20 grades, in the order they were shown."""
    rows = {r["id"]: r for r in json.loads(RESULTS.read_text())}
    key = json.loads((PRIVATE / "person-key.json").read_text())
    grades, differ = json.loads((PRIVATE / "person-grades.json").read_text()), 0
    for (row_id, who), grade in zip(key, grades, strict=True):
        row = rows[row_id]
        if grade not in GRADES[row["category"] != "Unanswerable"]:
            sys.exit(f"{row_id}: grade {grade!r} isn't allowed")
        row[who]["person"] = grade
        differ += grade != row[who]["grade"]
    save(list(rows.values()))
    print(f"The person differed from the AI grader in {differ} of {len(key)}")


if __name__ == "__main__":
    {f.__name__: f for f in (prepare, collect, sample, person)}[sys.argv[1]]()
