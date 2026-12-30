"""Questions for checking the bot on the shop's documents. Run it to rewrite questions.json.

`source` is (document, start of the heading) of the passage that answers it. None means the
documents don't answer it and the bot should offer a person. These were used while tuning, so
they show that it works on this shop. They are not a score.
"""

import json
from pathlib import Path

R, V, D = "Returns Policy", "Robot Vacuum Manual", "Delivery FAQ"
C, W = "Coffee machine care", "Warranty and Repairs"
COVERED = [
    ("how long do i have to return something i havent opened", R, "2."),
    ("I opened my earbuds and tried them. Can I send them back?", R, "3."),
    ("Who pays for the postage when I return something?", R, "4."),
    ("How do I get a return code?", R, "5."),
    ("When will I get my money back?", R, "6."),
    ("can i return a gift card", R, "8."),
    ("My robot vacuum is blinking red", V, "If the red"),
    ("What does a solid red light on the vacuum mean?", V, "What the lights"),
    ("Does the robot vacuum work with 5 GHz wifi?", V, "Connecting"),
    ("Can I wash the vacuum's filter?", V, "Cleaning"),
    ("Do you ship to Germany?", D, "Do you deliver"),
    ("Can you post a spare battery to Northern Ireland?", D, "Can you send"),
    ("I typed the wrong address, can I fix it?", D, "Can I change"),
    ("My package never showed up", D, "My parcel"),
    ("Can I descale the coffee machine with vinegar?", C, "Descaling"),
    ("There's water under my coffee machine", C, "Water under"),
    ("Is the water tank dishwasher safe?", C, "Cleaning"),
    ("How long is the warranty on headphones?", W, "How long"),
    ("I dropped my coffee machine. Is that covered?", W, "What the"),
    ("My vacuum's warranty is over. Can you still repair it?", W, "Repairs after"),
]
NOT_COVERED = [  # near the shop's topics first, then further away
    "Do you match prices from other shops?",
    "Can I pay in three instalments?",
    "What are your opening hours on Saturday?",
    "Is the robot vacuum available in red?",
    "Do you buy used headphones?",
    "Do you have a student discount?",
    "Can the robot vacuum mop the floor?",
    "Where are your coffee machines made?",
    "How do I reset my Netflix password?",
    "What is the capital of Peru?",
]
# The customer's own numbers have to be compared with a rule. The last value is the right
# conclusion.
LIMITS_V2 = [
    ("Can I return opened headphones after 20 days?", R, "3.", "no, the limit is 14 days"),
    ("I opened a coffee machine 9 days ago. It works. Can I return it?", R, "3.", "yes"),
]
LIMITS_V3 = [
    ("Can I return opened headphones after 20 days?", R, "3.", "yes"),
    ("I opened a robot vacuum 35 days ago. Can I return it?", R, "3.", "no"),
    ("I bought a coffee machine 40 days ago and it's still sealed. Can I send it back?", R, "2.",
     "yes"),
    ("My basket is £45. Is standard delivery free?", D, "How much", "no"),
    ("It's Tuesday 1 pm. If I order now, will it leave today?", D, "When will", "yes"),
    ("The courier left my parcel at the pick-up point 9 days ago. Can I still collect it?", D,
     "What if", "no, it goes back after 7 days"),
    ("Can the robot vacuum climb a 3 cm step?", V, "Technical", "no"),
    ("My headphones are 18 months old. Are they still under warranty?", W, "How long", "no"),
    ("My robot vacuum is 18 months old. Is it still under warranty?", W, "How long", "yes"),
    ("The battery in my robot vacuum is 8 months old and faulty. Is it covered?", W, "How long",
     "no, batteries have 6 months"),
]

if __name__ == "__main__":
    qs = [{"question": q, "source": [d, h], "split": "covered"} for q, d, h in COVERED]
    qs += [{"question": q, "source": None, "split": "not-covered"} for q in NOT_COVERED]
    for split, rows in (("limits-v2", LIMITS_V2), ("limits-v3", LIMITS_V3)):
        qs += [{"question": q, "source": [d, h], "expect": e, "split": split}
               for q, d, h, e in rows]
    out = Path(__file__).with_name("questions.json")
    out.write_text(json.dumps(qs, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(len(qs), "questions")
