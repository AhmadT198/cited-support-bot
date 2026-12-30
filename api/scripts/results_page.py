"""Count the saved answers and grades for the website's Results page. Writes no number by hand.

    uv run python scripts/results_page.py
"""

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SAVED = REPO / "demo/results"
SHOP = [("Questions the documents answer", ["covered"]),
        ("Questions with a limit in days, sizes or prices", ["limits-v2", "limits-v3"]),
        ("Questions they don't answer, where the bot must not invent anything", ["not-covered"])]
MODELS = {"": "main", "-gemma": "Gemma alone", "-backup": "Nemotron alone"}


def load(name: str) -> list[dict]:
    return json.loads((SAVED / f"{name}.json").read_text())


def manuals() -> dict | None:
    """None until all 210 questions are answered and graded."""
    path = SAVED / "manuals.json"
    rows = json.loads(path.read_text()) if path.exists() else []
    if len(rows) != 210 or not all("grade" in r[w] for r in rows for w in ("bot", "plain")):
        return None

    def grade(r: dict, who: str) -> str:
        return r[who].get("person", r[who]["grade"])

    out = {"people": sum("person" in r[w] for r in rows for w in ("bot", "plain")),
           "differed": sum(r[w].get("person", r[w]["grade"]) != r[w]["grade"]
                           for r in rows for w in ("bot", "plain")),
           "doubted": sum(r["bot"]["reference_doubted"] or r["plain"]["reference_doubted"]
                          for r in rows)}
    for who in ("bot", "plain"):
        yes = [grade(r, who) for r in rows if r["category"] != "Unanswerable"]
        no = [grade(r, who) for r in rows if r["category"] == "Unanswerable"]
        out[who] = {"answerable": len(yes), "unanswerable": len(no),
                    "correct": yes.count("correct"), "incomplete": yes.count("incomplete"),
                    "no_answer": yes.count("no_answer"), "refused": no.count("correct"),
                    "wrong": yes.count("wrong") + no.count("wrong")}
    return out


def main() -> None:
    shop = [{"name": name, "files": files, "right": sum(r["right"] for f in files for r in load(f)),
             "of": sum(len(load(f)) for f in files)} for name, files in SHOP]
    # From the backup models only what a customer would have read: no outages, no offers of a person
    misses = [{"question": r["question"], "note": r["note"], "who": who}
              for ending, who in MODELS.items() for _, files in SHOP for f in files
              for r in load(f + ending) if not r["right"] and (not ending or r["kind"] == "answer")]
    out = {"shop": shop, "misses": misses, "manuals": manuals()}
    (REPO / "web/src/data/results.json").write_text(
        json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
