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
   them. If Gemini fails, Gemma answers instead, and if that fails, Nemotron. All three share one
   28-second limit.
5. **Check the citations.** Code checks that every `[1]` points to a passage that was really
   sent. An answer with no citation, or a made-up one, is thrown away and a person is offered.
   Before that, code checks sums like "40 days is over the 60-day limit". If one is wrong, the
   next model is asked instead.
6. **Reply.** The customer gets the answer and the source: document, version, section, page and
   the exact text to highlight.

With version 2 of the returns policy the answer is no: the limit is 14 days. Upload version 3 and
the same question gets a different answer: up to 30 days if it is unused, never if it has been lit.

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

**Code checks the models' sums.** Gemini and Gemma sometimes cite the right rule and still say that
40 days is over a 60-day limit, which refuses a customer something they may do. No prompt wording
stopped it. [`numbers.py`](../api/src/bot/numbers.py) checks every plain "A is over B" sentence. Over
the 712 answers saved while testing, it flagged 3, all of them wrong. It can't check a sum that is
worded another way.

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
| Prepared questions | Don't use up the 3. Saved answers aren't counted; live ones are, up to 30 a day per network |
| All messages | 10 a minute and 40 an hour per network, or per chat in Telegram |
| Uploads | 15 an hour per visitor. 8,000 passages of new text a day for everyone together, so search keeps working |
| Requests for a person | 6 an hour per visitor, 60 a day for everyone together |
| Demo spaces | 20 an hour per network, 200 at the same time |
| AI budget | 350 Gemini, 600 Gemma and 1,000 Nemotron calls a day |

**A custom question is counted only when an AI is asked.** Order lookups, thanks, and questions
that match nothing in the documents are free. If no AI can answer, the question is given back.
"Start over" doesn't reset the count. Clearing the browser does, but the network's 10 still hold.

**When Gemini's budget is spent, Gemma answers, then Nemotron.** When all three are spent, the bot says
so. Order questions still work, because they never use an AI. The day starts at midnight in California,
when Gemini's free requests do. Gemini gives 500 a day; the rest is left for another demo on the same
key.

**Gemma shares Cloudflare's 10,000 free units a day with the search model.** An answer about the shop
takes about 8 units, so 600 use about half. Long uploaded documents cost more per answer. Gemma's day
starts at midnight UTC, like Cloudflare's: otherwise two of the bot's days could fall into one of theirs.

**The service only believes the website.** The website tells it which address a visitor has, and
proves itself with a secret. Without that, anyone could call the service directly and make up a new
address for every question. Addresses are scrambled before they are counted, never stored as they are.

**If something can't be checked, the answer is not "yes".** With the database down, nothing is
allowed through. With Cloudflare down, the visitor is asked to try again, not called a robot.

**Every 6 hours** a scheduled job deletes expired demo spaces and Telegram chats that have been quiet
for 30 days, and passes on requests that couldn't reach the support group. It also keeps the free
database from being paused.

On Vercel the service won't start if one of these secrets is missing.

## Saved answers for the suggested questions

The four suggested questions normally get an answer that a model wrote earlier, for the old and the
new returns policy. They come at once, cost no AI budget and still work when the models are down.
The website says "Saved answer" under them.

- **They only fit an unchanged question.** Each is stored under a fingerprint of everything the model
  read: the rules, the passages and the question. If a visitor's upload changes the passages found,
  the bot asks a model live. An upload that doesn't touch them keeps the saved answer.
- **The words are the model's own**, not edited. Gemini wrote them, except the stove answer for the new
  policy: Gemini's was right but clumsy, so Gemma's was picked by hand. The citation and number checks run on them too.
- **They can't go stale unnoticed.** After a change to the prompt or a document, a test fails until
  `make answers` has asked the questions again.

## Putting the service on Vercel

`api/vercel.json` sends every path to `api/api/index.py`. The order is:

1. `make live-db ADMIN=file.env` makes the bot's own database login, its tables and the shop's
   documents. The file holds the administrator's `DATABASE_URL`. The database is shared with other
   projects, and this login can only use its own part.
2. `make packages`, if `pyproject.toml` changed.
3. `npx vercel@latest deploy` in `api/` makes a private copy that asks for a Vercel login.

A new Vercel project's first deployment is always public, even when a private one is asked for.

## How well it answers

These are **practice scores** from small sets of questions about the shop. An AI (Claude) wrote the
questions and read every answer; no person has graded them. The bigger, stricter test is the WixQA
case study.

The practice questions were used to improve the prompt. The 19 new ones were written before the last
prompt changes and run once, after the prompt was final. All of this is from 2026-12-24.

| Questions | The bot (Gemini first) | Gemma alone | Nemotron alone |
|---|---|---|---|
| **New: covered by the documents** | **14 of 16** | 14 of 16 | 15 of 16 |
| **New: not covered, nothing invented** | **3 of 3** | 3 of 3 | 2 of 3 |
| Practice: covered by the documents | 29 of 30 | 28 of 30 | 29 of 30 |
| Practice: apply a rule to the customer's numbers | 17 of 17 * | 15 of 17 | 16 of 17 |
| Practice: not covered, nothing invented | 24 of 24 | 24 of 24 | 22 of 24 |

\* Gemini got one of these wrong. The number check caught it and Gemma gave the right answer.

Each number is one run, and a repeat can differ. Part of Nemotron's practice set was run twice, because
the first time hit its limit per minute; the second run counts.

What went wrong:

- **"I opened a sleeping mat 33 days ago. Is it too late to return it?"** (new) Gemini wrote "33 days is
  over the 30-day limit. No." The reason is right, but the "No" contradicts it.
- **"The courier left my parcel at the pick-up point 9 days ago. Can I still collect it?"** (new) Gemini
  handed it to a person. The answer is no: it goes back after 7 days.
- **Broken tent pole on arrival:** the right passage ranks 11th and only 8 are sent. Gemini and Gemma
  hand it to a person, which is safe. **Nemotron said the warranty doesn't cover it and cited a real
  passage.** The citation check can't catch that: it proves the source exists, not that it says so.
- **Gemma** was too slow twice, gave no clear answer twice, and once said 45 days is over a 60-day limit,
  which the number check blocked. With version 2 of the policy it also adds a wrong line to the main
  demo question: that the documents don't cover used stoves.
- **Nemotron** said an order placed on Friday at 11 am misses the 2 pm cut-off. It also invented three
  things: that petrol voids the warranty, that a handwritten card is possible, and that the shop
  repairs tents. That is why it is asked last.

**Why 8 passages and not 12:** 12 lets Gemma answer the broken pole, but Gemini still can't, and Nemotron
makes more mistakes.

### Choosing the first backup

On 2026-12-24 five models at Cloudflare and Nemotron got the same 54 practice questions with the prompt
of that morning (it has changed since), and the 17 about limits twice. Claude read and graded every answer.

| Model | Covered (30) | Limits (34) | Invented, not covered (7) | Usual time | Units per answer |
|---|---|---|---|---|---|
| **Gemma 4 26B** | 29 right, 0 wrong | 33 right, 0 wrong | 0 | 1.5 s | 8.3 |
| gpt-oss-120b | 23 right, 2 wrong | 33 right, 0 wrong | 0 | 1.3 s | 34.6 |
| gpt-oss-20b | 22 right, 2 wrong | 30 right, 4 wrong | 0 | 0.7 s | 18.4 |
| GLM 4.7 Flash | 28 right, 2 wrong | 24 right, 10 wrong | 0 | 2.1 s | 5.5 |
| Granite 4.0 Micro | 27 right, 3 wrong | 20 right, 14 wrong | 3 | 1.8 s | 1.7 |
| Nemotron 30B | 29 right, 1 wrong | 32 right, 2 wrong | 1 | 1.2 s | not at Cloudflare |

The rest got no usable answer. Gemma then ran once more through the whole bot: 28 of 30 covered
questions right (1 handed to a person, 1 too slow), 17 of 17 limits right, nothing invented. In both
runs together, 3 of its 125 answers took over 10 seconds, so the bot stops waiting there and asks
Nemotron. `api/scripts/compare_models.py` repeats the test.

Answers are saved in [`demo/results/`](../demo/results): no ending for the bot, `-gemma` and `-backup`
(Nemotron) for one model alone. The `first-run` files are from before the shop was renamed.
`make check` repeats the tuning rows.

## What it can't do yet

- **Follow-up questions.** Each question is answered alone, so "what if it's been lit?" has no
  memory of the one before. Only the order steps are remembered.
- **New questions without Cloudflare's keys.** Turning a question into numbers needs the search
  model, which runs at Cloudflare and never on your own computer. Without the keys, a copy knows only
  the prepared questions and files.
- **Answer in the customer's language.** Asked in German, it finds the right rule but answers in English.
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
| `api/src/bot/numbers.py` | Catches wrong sums in answers |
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
