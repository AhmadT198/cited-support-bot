# How the bot works

The demo business is an invented camping shop called Demo Shop. The bot answers from the shop's
documents, shows where each answer comes from, looks up orders, and offers a person when it
isn't sure.

## One question, start to finish

A customer asks: **"Can I return an opened stove after 20 days?"**

1. **Is it about an order?** [`chat.py`](../api/src/bot/chat.py) checks this first, with plain
   code. It isn't, so the question goes to the documents.
2. **Search.** The question becomes a list of 768 numbers (a vector) that stands for its meaning.
   The search model (Qwen3 Embedding 0.6B) runs at Cloudflare; texts seen before are reused.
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
| `used_up` | The visitor has no custom questions left today |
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
limits on size (4 MB), pages (60), time (20 seconds) and memory. When a web page is added, the bot
refuses addresses inside its own network.

**Search compares every passage.** There is no vector index, on purpose. A workspace holds at most
400 passages, so checking them all is fast and misses nothing.

**Emails are masked before a message is saved** (`s***@example.com`) and removed from questions
before they go to an AI provider. The contact a customer leaves for a person is kept as typed.

## The website

| Page | What a visitor does there |
|---|---|
| Chat | Asks questions. Each answer is a ticket, and its stub opens the document with the passage marked |
| Documents | Uploads a newer policy and sees "Version 3 replaces version 2" |
| Docs gaps | Sees the questions the documents couldn't answer |
| Results | Reads what each fix did to the scores, including the ones that didn't help |
| Add to a website | Copies one line that puts the chat button on any site |

**Answers appear whole, not word by word.** The citations are checked before anything is shown.
Streaming would show text that might then be rejected.

**The chat button opens a frame,** so the bot and the website around it can't read each other.
Only that one page may be framed by other sites.

**If the hour runs out,** the visitor gets a fresh copy of the shop, their question is asked again
there, and a note explains it. The chat is kept in the visitor's browser, with typed emails masked.

`make e2e` clicks through all of this in a real browser, on a desktop and a phone size, in light
and dark. The AI is replaced by a stand-in there; search, file reading and citation checks are real.

## Telegram

Customers ask in a private chat with the bot. Requests for a person go to a support group, from
Telegram and from the website.

1. **A question arrives.** Telegram calls `/telegram` on the service. The call must carry a secret
   that only Telegram and the service know, or it is refused.
2. **It is written down first.** Telegram repeats a message until it gets a clear "done". The bot
   notes each message's number, so a repeat doesn't get a second answer. If the answer was written
   but couldn't be sent, the retry sends the saved one and doesn't ask the AI again.
3. **The reply** is the same as on the website: the answer, then each source with its version and
   page. The exact passage is in a quote that opens on tap.
4. **"Talk to a person"** sends the conversation to the group, with emails masked. The customer is
   told it arrived only if it did. If not, the request stays saved and the button stays.
5. **An agent replies** to the request in the group, and the bot passes the reply to the customer.
   Website visitors can't be answered this way, so the agent sees the contact they left.

**"Open in Telegram"** on the website takes the visitor's own copy of the shop along. A policy
uploaded there counts in Telegram too, until the hour ends. After that the chat uses the normal shop.

Starting again with `/start` doesn't give more tries at guessing an order: the count carries over
for a day. In rare cases a message can arrive twice, when Telegram accepts it but its confirmation
gets lost.

`make telegram` answers from this machine, for testing. While it runs, anyone who finds the bot can
use it. `api/scripts/telegram.py webhook https://...` connects the live service instead.

## What keeps the public demo safe

| Protection | How |
|---|---|
| Robot check | Cloudflare Turnstile, once per visit. It usually passes unseen |
| Custom questions | 3 a day per visitor, and 10 a day per network on the website |
| Prepared questions | Don't use up the 3. At most 30 a day per network |
| All messages | 10 a minute and 40 an hour per network, or per chat in Telegram |
| Uploads | 15 an hour per visitor |
| Requests for a person | 6 an hour per visitor, 60 a day for everyone together |
| Demo spaces | 20 an hour per network, 200 at the same time |
| AI budget | 350 Gemini and 1,000 Nemotron calls a day |

**A custom question is counted only when an AI is asked.** Order lookups, thanks, and questions
that match nothing in the documents are free. If no AI can answer, the question is given back.
"Start over" doesn't reset the count. Clearing the browser does, but the network's 10 still hold.

**When Gemini's budget is spent, Nemotron answers.** When both are spent, the bot says so. Order
questions still work, because they never use an AI. The day starts at midnight in California, when
Gemini's free requests do. Gemini gives 500 a day; the rest is left for another demo on the same key.

**The service only believes the website.** The website tells it which address a visitor has, and
proves itself with a secret. Without that, anyone could call the service directly and make up a new
address for every question. Addresses are scrambled before they are counted, never stored as they are.

**If something can't be checked, the answer is not "yes".** With the database down, nothing is
allowed through. With Cloudflare down, the visitor is asked to try again, not called a robot.

**Every 6 hours** a scheduled job deletes expired demo spaces and Telegram chats that have been quiet
for 30 days, and passes on requests that couldn't reach the support group. It also keeps the free
database from being paused.

On Vercel the service won't start if one of these secrets is missing.

## How well it answers

Two small sets of questions about the shop. "Tuning" questions were used to improve the prompt.
The others were kept apart from tuning. An AI (Claude) wrote the questions and read the answers; no
person has graded them. The bigger, stricter test is the WixQA case study.

| Questions | Gemini (main) | Nemotron (backup) |
|---|---|---|
| Unseen, first run: apply a rule to the customer's numbers | 10 of 10 | 9 of 10 |
| The same questions, second run | 9 of 10 * | 8 of 10 |
| Kept apart: covered by the documents | 15 of 15 | 15 of 15 |
| Kept apart: not covered, nothing invented | 12 of 12 | 11 of 12 |
| Tuning: covered by the documents | 13 of 15 * | 14 of 15 |
| Tuning: not covered, nothing invented | 12 of 12 | 12 of 12 |
| Tuning: apply a rule to the customer's numbers | 6 of 7 | 7 of 7 |

\* Gemini failed on one of these and Nemotron answered it.

Each row is one run, and a repeat can differ. The first row was run once, when the shop still had
another name. The shop was then renamed, which changed 6 of the 102 saved texts and the name in the
prompt. That changed which 8 passages are sent for 24 of the 70 questions, so everything was run
again. The other rows are from after the rename.

The mistakes after the rename:

- **"I opened a rucksack 35 days ago. Can I return it?"** (limit: 30 days) Nemotron said 35 days is
  within the 30-day limit. Gemini said it is over the limit, then explained how to send it back
  anyway. Both were right in the first run.
- **Broken tent pole on arrival:** the right passage ranks 11th and only 8 are sent. Gemini handed
  it to a person, which is safe. **Nemotron said the warranty doesn't cover it and cited a real
  passage.** The citation check can't catch that: it proves the source exists, not that it says so.
- **"When will I get my money back?"** Gemini said a lost parcel is refunded within 5 working days.
  The FAQ gives the courier 5 working days to search, and the refund or replacement comes after.
- **"Can I cook with a 20 cm pot?"** Nemotron said no, although the limit is 22 cm.
- **"Can you deliver to Australia by Friday, with a handwritten card?"** Nemotron was right that the
  shop doesn't deliver there, but also said no to the card, which the documents never mention.
- **Sealed sleeping bag after 40 days:** Gemini handed it to a person. The answer is yes.

Some answers counted as right also say too much. The main demo question is one: with version 2,
Gemini correctly says 20 days is over the 14-day limit, then usually adds that the documents don't
cover an unlit stove after that time. They do: the same limit applies.

Answers are saved in [`demo/results/`](../demo/results); the first row is in the `first-run` files.
`make check` repeats the tuning rows.

## What it can't do yet

- **Follow-up questions.** Each question is answered alone, so "what if it's been lit?" has no
  memory of the one before. Only the order steps are remembered.
- **New questions without Cloudflare's keys.** Turning a question into numbers needs the search
  model, which runs at Cloudflare and never on your own computer. Without the keys, a copy knows only
  the prepared questions and files.
- **Stay on Telegram without this laptop.** It has been tried on the real Telegram from here, with
  `make telegram`. The webhook, which the live service will use, is tested only against a pretend
  Telegram.

## Run it

1. `make setup` installs everything and creates `.env`.
2. Put your free Gemini and NVIDIA keys in `.env`.
3. `make run` starts Postgres and the service on http://127.0.0.1:8010.
4. `make site`, in a second terminal, starts the website on http://localhost:3010.

It needs [uv](https://docs.astral.sh/uv/), Docker, Node 22 and pnpm. The vectors for the demo's files and
questions come with the project, so no model has to run on your machine.

## Where things are

| Path | What it does |
|---|---|
| `api/src/bot/app.py` | The web addresses the site calls |
| `api/src/bot/chat.py` | One message in, one reply out |
| `api/src/bot/guard.py` | Limits, the AI budget and the robot check |
| `.github/workflows/upkeep.yml` | The scheduled cleanup |
| `api/src/bot/telegram.py` | Telegram chats, the support group and repeated messages |
| `api/src/bot/db.py` | Everything that touches the database |
| `api/src/bot/parsing.py`, `web_page.py` | Read files and web pages safely |
| `api/src/bot/library.py` | Adds a document or a new version |
| `api/src/bot/demo.py` | The shop: prompt rules, score limit, documents, orders |
| `web/` | The website and the chat button (`web/public/bubble.js`) |
| `api/vendor/` | The search and answer engine, built from the case study |
| `api/scripts/telegram.py` | Connects the bot to Telegram |
| `api/scripts/check_answers.py` | Asks the test questions for real |
| `demo/` | The shop's files, questions, vectors and saved answers |

`make` lists the commands.
