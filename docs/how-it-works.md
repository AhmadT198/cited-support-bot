# How the bot works

The demo business is an invented shop, Pinefold Camping. The bot answers from the shop's
documents, shows where each answer comes from, looks up orders, and offers a person when it
isn't sure.

## One question, start to finish

A customer asks: **"Can I return an opened stove after 20 days?"**

1. **Is it about an order?** [`chat.py`](../api/src/bot/chat.py) checks this first, with plain
   code. It isn't, so the question goes to the documents.
2. **Search.** The question becomes a list of 768 numbers (a vector) that stands for its meaning.
   The database compares it with every passage in this visitor's documents and returns the 8
   closest.
3. **Is anything close enough?** If the best match scores under 0.45, the bot stops here and
   offers a person. No AI model is called.
4. **Write the answer.** Gemini gets the question and the 8 passages, numbered, and must cite
   them. If Gemini fails, Nemotron answers instead. Both share one 28-second limit.
5. **Check the citations.** Code checks that every `[1]` points to a passage that was really
   sent. An answer with no citation, or a made-up one, is thrown away and a person is offered.
6. **Reply.** The customer gets the answer and the source: document, version, section, page and
   the exact text to highlight.

With version 2 of the returns policy the answer is no: the limit is 14 days. Upload version 3 and
the same question gets "within the 30-day limit", unless the stove has been lit.

## What the bot can reply

| Kind | When |
|---|---|
| `answer` | The documents cover it. Always has at least one source |
| `not_sure` | Nothing close enough was found, or the draft failed the citation check |
| `question` | It needs an order number or an email address, or the two don't match an order |
| `order` | The order was found and the email matches |
| `chat` | Hello, thanks, or a request for a person |
| `unavailable` | The AI services are down. Never counted as a gap in the documents |

## The decisions that matter

**The model never sees orders.** Code asks for the order number and the email, then checks both.
No prompt can talk the model into revealing an order, because it doesn't have any. A wrong email
and an order that doesn't exist get the same reply, so nobody can find out which numbers are
real. After 5 failed tries in a conversation, lookups stop working in it.

**A new version replaces the old one in one step.** Passages are cut and their vectors made
first. Then one database transaction saves them and switches the active version. A question sees
the old policy or the new one, never a mix. Old versions stay readable, because earlier answers
link to them.

**Every visitor gets a private copy of the shop** for 60 minutes. Every search names the
visitor's workspace, so one visitor can't see another's files.

**Uploaded files are not trusted.** They are opened in a separate process that has no keys, with
limits on size (5 MB), pages (60), time (20 seconds) and memory. When a web page is added, the bot
refuses addresses inside its own network.

**Search compares every passage.** There is no vector index, on purpose. A workspace holds at most
400 passages, so checking them all is fast and misses nothing.

**Emails are masked before a message is saved** (`s***@example.com`) and removed from questions
before they go to an AI provider. The contact a customer leaves for a person is kept as typed.

## How well it answers

Two small sets of questions about the shop. "Tuning" questions were used to improve the prompt.
"Unseen" ones were run once, after the settings were fixed. An AI (Claude) wrote the questions and
read the answers; no person has graded them. The bigger, stricter test is the WixQA case study.

| Questions | Gemini (main) | Nemotron (backup) |
|---|---|---|
| Unseen: apply a rule to the customer's numbers | 10 of 10 | 9 of 10 |
| Seen before: covered by the documents | 15 of 15 * | 15 of 15 |
| Seen before: not covered, nothing invented | 12 of 12 | 11 of 12 |
| Tuning: covered by the documents | 13 of 15 | 14 of 15 |
| Tuning: not covered, nothing invented | 12 of 12 | 12 of 12 |
| Tuning: apply a rule to the customer's numbers | 6 of 7 | 7 of 7 |

Each row is one run, and a repeat can differ: Nemotron got the sleeping bag question below wrong in
an earlier run and right in this one.

"Seen before" means the questions were kept apart from tuning, but an earlier version of the
prompt had already been run on them. \* Gemini was down for one of these and Nemotron answered it.

The mistakes:

- **Broken tent pole on arrival:** the right passage ranks 11th and only 8 are sent. Gemini handed
  it to a person, which is safe. **Nemotron made up a return rule and cited a real passage.** The
  citation check can't catch that: it proves the source exists, not that it says so.
- **"When will I get my money back?"** Gemini said a lost parcel is refunded within 5 working days.
  The FAQ gives the courier 5 working days to search, and the refund or replacement comes after.
- **"Can I cook with a 20 cm pot?"** Nemotron said no, although the limit is 22 cm.
- **"Can you deliver to Australia by Friday, with a handwritten card?"** Nemotron was right that the
  shop doesn't deliver there, but also said no to the card, which the documents never mention.
- **Sealed sleeping bag after 40 days:** Gemini handed it to a person. The answer is yes.

Some answers counted as right also say a little too much. Nemotron twice added a detail with no
source ("the igniter may have failed"). Gemini sometimes ends with a needless "our documents don't
cover the rest of the return process".

Answers are saved in [`demo/results/`](../demo/results). `make check` repeats the tuning rows.

## What it can't do yet

- **Follow-up questions.** Each question is answered alone, so "what if it's been lit?" has no
  memory of the one before. Only the order steps are remembered.
- **New questions on a laptop.** Turning a question into numbers needs a model of over 1 GB, which
  is switched off locally. A local copy knows only the prepared questions and files.
- **Send requests to a person.** They are saved, but the Telegram support group isn't connected.
- **Protect itself from heavy use.** Visitor limits, the robot check and the daily AI budget are
  not built, so it must not go online yet.

## Run it

1. `make setup` installs everything and creates `.env`.
2. Put your free Gemini and NVIDIA keys in `.env`.
3. `make run` starts Postgres and the service on http://127.0.0.1:8010.

It needs [uv](https://docs.astral.sh/uv/) and Docker. The vectors for the demo's files and
questions come with the project, so no model has to run on your machine.

## Where things are

| Path | What it does |
|---|---|
| `api/src/bot/app.py` | The web addresses the site calls |
| `api/src/bot/chat.py` | One message in, one reply out |
| `api/src/bot/db.py` | Everything that touches the database |
| `api/src/bot/parsing.py`, `web_page.py` | Read files and web pages safely |
| `api/src/bot/library.py` | Adds a document or a new version |
| `api/src/bot/demo.py` | The shop: prompt rules, score limit, documents, orders |
| `api/vendor/` | The search and answer engine, built from the case study |
| `api/scripts/check_answers.py` | Asks the test questions for real |
| `demo/` | The shop's files, questions, vectors and saved answers |

`make` lists the commands.
