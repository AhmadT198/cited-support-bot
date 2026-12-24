"""Questions for checking the bot on the shop's documents. Run it to rewrite questions.json.

`source` is (document, start of the heading) of the passage that answers it. None means the
documents don't answer it and the bot should offer a person. Half are for tuning the cut-off,
half are only for reporting.
"""

import json
from pathlib import Path

R, S, F, T = "Returns Policy", "Ember 2 Stove Manual", "Shipping FAQ", "Tent care guide"
IN = [
    ("Can I return an opened stove after 20 days?", R, "3."),
    ("I lit my stove once, can I still send it back?", R, "3."),
    ("how long do i have to return something i havent opened", R, "2."),
    ("Who pays for the postage when I return something?", R, "4."),
    ("My tent arrived with a broken pole. What now?", R, "4."),
    ("How do I get a return code?", R, "5."),
    ("When will I get my money back?", R, "6."),
    ("Do I get the express delivery fee refunded?", R, "6."),
    ("Can I swap my jacket for a bigger size?", R, "7."),
    ("can i return a gift card", R, "8."),
    ("Can I use the Ember 2 inside my tent porch?", S, "Before first use"),
    ("How heavy is the stove?", S, "Technical"),
    ("What size pot fits on the Ember 2?", S, "Technical"),
    ("Which gas canister do I need?", S, "Technical"),
    ("How do I check the gas connection for leaks?", S, "Connecting"),
    ("The igniter clicks but there is no spark", S, "If the igniter"),
    ("My stove burns with a yellow flame", S, "A weak"),
    ("Is the Ember 2 dishwasher safe?", S, "Cleaning"),
    ("How long is the stove guaranteed for?", S, "Warranty"),
    ("How much is standard delivery?", F, "How much"),
    ("If I order at 3 pm today, when does it ship?", F, "When will"),
    ("Do you ship to Germany?", F, "Do you deliver"),
    ("Can you post gas to Northern Ireland?", F, "Can you send"),
    ("I typed the wrong address, can I fix it?", F, "Can I change"),
    ("What happens if I'm out when the courier comes?", F, "What if"),
    ("My package never showed up", F, "My parcel"),
    ("Can I wash my tent in the washing machine?", T, "Washing"),
    ("Water no longer runs off my tent, what should I do?", T, "When water"),
    ("How do I patch a hole in my tent?", T, "Repairing"),
    ("Do I need to seal the seams on a new tent?", T, "Before your"),
]
OUT = [  # near the shop's topics first, then further away
    "Do you rent tents for festivals?",
    "Do you price match other camping shops?",
    "What are your opening hours on Saturday?",
    "Is the Ember 2 available in red?",
    "Which sleeping bag is warm enough for minus 10?",
    "Do you have a student discount?",
    "Can I pay in three instalments?",
    "How many people fit in your largest tent?",
    "Can I run the Ember 2 on petrol?",
    "Do you repair rucksacks?",
    "Is the Demo Shop tent fire resistant?",
    "Can I pay with PayPal?",
    "Do you have jobs in your Bristol shop?",
    "How long do your sleeping bags last?",
    "Where are your tents made?",
    "Can you deliver to Australia by Friday for a wedding gift with a handwritten card?",
    "Where can I camp for free near Bristol?",
    "How do I light a campfire in the rain?",
    "Who won the match last night?",
    "Can you write my history essay?",
    "What is the capital of Peru?",
    "How do I reset my Netflix password?",
    "Is it legal to wild camp in Scotland?",
    "What's the weather in Wales this weekend?",
]

# The customer's own numbers have to be compared with a rule. Asked with version 3 of the returns
# policy in place. The last value is the right conclusion.
APPLY_TUNE = [
    ("Can I return an opened stove after 20 days?", R, "3.", "yes, if it was never lit"),
    ("I opened my tent 25 days ago but never used it. Can I return it?", R, "3.", "yes"),
    ("I bought a sleeping bag 40 days ago and it's still sealed. Can I send it back?", R, "2.",
     "yes"),
    ("My order is £60. Do I pay for standard delivery?", F, "How much", "no"),
    ("It's Tuesday 1 pm. If I order now, will it leave today?", F, "When will", "yes"),
    ("Will a 24 cm pan fit on the Ember 2?", S, "Technical", "no"),
    ("My stove is 2 and a half years old. Is it still under warranty?", S, "Warranty", "yes"),
]
APPLY_REPORT = [
    ("I opened a rucksack 35 days ago and haven't used it. Can I return it?", R, "3.", "no"),
    ("My unopened stove was delivered 70 days ago. Can I still return it?", R, "2.", "no"),
    ("My basket is £45. Is standard delivery free?", F, "How much", "no"),
    ("It's Wednesday 4 pm. Will my order leave today if I place it now?", F, "When will", "no"),
    ("Can I cook with a 20 cm pot on the Ember 2?", S, "Technical", "yes"),
    ("My Demo Shop tent is 3 years old. Does the warranty cover it?", T, "Tent warranty", "no"),
    ("The courier took my parcel to the pick-up point 3 days ago. Is it still there?", F,
     "What if", "yes"),
    ("I patched my tent 4 hours ago. Can I roll it up now?", T, "Repairing", "no"),
    ("My parcel was expected yesterday. Should I contact you already?", F, "My parcel", "no"),
    ("I'm hiking at 3,500 metres. Will the igniter work?", S, "If the igniter",
     "it can fail, bring a lighter"),
]

# Written before the prompt was changed on 23 December 2026, and run once after it was final.
FINAL = [  # with version 2 of the returns policy
    ("I opened a rucksack 18 days ago and haven't used it. Can I return it?", R, "3.", "no"),
    ("I opened a tent 9 days ago and never used it. Can I return it?", R, "3.", "yes"),
    ("My stove came 16 days ago. I opened it but never lit it. Is it too late to return it?", R,
     "3.", "yes, too late"),
    ("Can I rent a stove for 3 days?", None, None, "offer a person"),
    ("Can I take the Ember 2 in my hand luggage on a plane?", None, None, "offer a person"),
    ("Could you repair my tent within 2 weeks?", None, None, "offer a person"),
]
APPLY_FINAL = [  # with version 3
    ("I've had an unopened rucksack for 45 days. Can I send it back?", R, "2.", "yes"),
    ("I opened a sleeping mat 33 days ago and it's unused. Is it too late to return it?", R, "3.",
     "yes, too late"),
    ("I opened a stove 10 days ago and never lit it. Can I return it?", R, "3.", "yes"),
    ("My order comes to £52. What does standard delivery cost?", F, "How much", "free"),
    ("It's Friday 11 am. Will my parcel go out today if I order now?", F, "When will", "yes"),
    ("Does a 26 cm frying pan fit the Ember 2?", S, "Technical", "no"),
    ("I bought my stove 4 years ago. Is it still under warranty?", S, "Warranty", "no"),
    ("My Demo Shop tent is 18 months old. Is it still under warranty?", T, "Tent warranty", "yes"),
    ("The courier left my parcel at the pick-up point 9 days ago. Can I still collect it?", F,
     "What if", "no, it goes back after 7 days"),
    ("I reproofed my tent 10 hours ago. Is it dry enough to pack?", T, "When water", "no"),
    ("My parcel is 4 working days late. Can I contact you now?", F, "My parcel", "yes"),
    ("I'm camping at 2,000 metres. Should the igniter work?", S, "If the igniter", "yes"),
    ("It's Sunday. Will my parcel leave today?", F, "When will", "no"),
]

if __name__ == "__main__":
    qs = [{"question": q, "source": [d, h]} for q, d, h in IN]
    qs += [{"question": q, "source": None} for q in OUT]
    for kind in (True, False):  # alternate inside each kind, so both halves look alike
        for i, q in enumerate(x for x in qs if (x["source"] is None) is kind):
            q["split"] = "tune" if i % 2 == 0 else "report"
    for split, rows in (("apply-tune", APPLY_TUNE), ("apply-report", APPLY_REPORT),
                        ("final", FINAL), ("apply-final", APPLY_FINAL)):
        qs += [{"question": q, "source": [d, h] if d else None, "expect": e, "split": split}
               for q, d, h, e in rows]
    out = Path(__file__).with_name("questions.json")
    out.write_text(json.dumps(qs, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(len(IN), "answerable,", len(OUT), "not answerable,",
          len(APPLY_TUNE + APPLY_REPORT), "to apply,", len(FINAL + APPLY_FINAL), "final")
