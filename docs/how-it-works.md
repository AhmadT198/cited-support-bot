# How the bot works

The demo business is an invented home electronics shop called Demo Shop. The bot answers from the shop's
documents, shows where each answer comes from, looks up orders, and offers a person when it
isn't sure.

## One question, start to finish

A customer asks: **"Can I return opened headphones after 20 days?"**

1. **Is it about an order?** [`chat.py`](../api/src/bot/chat.py) checks this first, with plain
   code. It isn't, so the question goes to the documents.
2. **Search.** The question becomes a list of 768 numbers (a vector) that stands for its meaning.
   The search model (Qwen3 Embedding 0.6B) runs at Cloudflare; texts seen before are reused.
   The database compares it with every passage in this visitor's documents and returns the 8
   closest.
3. **Is anything close enough?** If the best match scores under 0.38, no answer is written yet, and
   the bot goes straight to the second look below.
4. **Write the answer.** Gemini gets the question and the 8 passages, numbered, and must cite
   them. If Gemini fails, Gemma answers instead, and if that fails, Nemotron. All three share one
   28-second limit.
5. **Check the citations.** Code checks that every `[1]` points to a passage that was really
   sent. An answer with no citation, or a made-up one, is thrown away.
   Before that, code checks sums like "40 days is over the 60-day limit". If one is wrong, the
   next model is asked instead.
6. **Reply.** The customer gets the answer and the source: document, version, section, page and
   the exact text to highlight.

### The second look

If the first try gives no answer with a source, the bot tries twice more before it offers a person
([`second_look.py`](../api/src/bot/second_look.py)):

1. **Other words.** An AI model writes up to 3 other searches for the same question. Each is searched,
   and a model reads the best 12 passages. If these searches find nothing close enough either, the bot
   stops here.
2. **The whole document.** Gemini reads the document that fits best from start to end, up to 200,000
   characters.

If the other words lead to an answer from a passage in another language than the question, the bot still
reads the whole document when that has passages in the customer's language. A manual in three languages
showed why: the search found only its Spanish parts list. If reading on finds nothing better, the first
answer stays.

Each try goes through the same checks, and one more: a late "No" isn't accepted. With more text in front
of it, the model turned "never on wet floors" into "No, the robot vacuum cannot mop", which the manual
doesn't say. A person answers those. If both tries fail, or a service is down, the customer gets the normal
"I couldn't find this" and the offer of a person. Everything together may take 45 seconds. It counts as
one question for the visitor, also when nothing in the documents matches. The suggested questions get no
second look, because their answers were checked before.

If a customer asks **on which page** something is, the model is also told the page of each passage. It
gives the page of the PDF file, which can differ from the number printed on the paper.

With version 2 of the returns policy the answer is no: the limit for opened items is 14 days. Upload
version 3 and the same question gets a different answer: yes, up to 30 days if the item still works and
everything from the box is included.

## What the bot can reply

| Kind | When |
|---|---|
| `answer` | The documents cover it. Always has at least one source |
| `not_sure` | The second look found no answer with a source either |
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

**Code checks the models' sums.** A model can cite the right rule and still say that
40 days is over a 60-day limit, which refuses a customer something they may do.
[`numbers.py`](../api/src/bot/numbers.py) checks every plain "A is over B" sentence. It can't check a sum
that is worded another way.

**A new version replaces the old one in one step.** Passages are cut and their vectors made
first. Then one database transaction saves them and switches the active version. A question sees
the old policy or the new one, never a mix. Old versions stay readable, because earlier answers
link to them.

**Every visitor gets a private copy of the shop** for 60 minutes. Every search names the
visitor's workspace, so one visitor can't see another's files.

**Uploaded files are not trusted.** They are opened in a separate process that has no keys, with
limits on size (4 MB), pages (60), time (20 seconds) and memory. When a web page is added, the bot
refuses addresses inside its own network.

**PDFs are read the way people read them.** Pages with columns are read one column at a time, and a
warning in bold isn't taken for a heading. A numbered list of parts, like "1 Trigger switch", is kept
apart from the text beside it and gets the name of its drawing. Pages with thousands of drawing strokes can still take
longer than the 20 seconds, and then the bot says the file is too complex.

**Search compares every passage.** There is no vector index, on purpose. A workspace holds at most
400 passages, so checking them all is fast and misses nothing.

**Emails are masked before a message is saved** (`s***@example.com`) and removed from questions
before they go to an AI provider. The contact a customer leaves for a person is kept as typed.

## The website

| Page | What a visitor does there |
|---|---|
| Chat | Follows a guided demo of six steps, or asks anything. Each answer is a ticket, and its stub opens the document with the passage marked |
| Documents | Sees what the bot answers from, and adds or replaces documents |
| Docs gaps | Sees the questions the documents couldn't answer |
| Add to a website | Copies one line that puts the chat button on any site |

**The guided demo follows what really happened.** The six steps are: ask, see the source, upload a newer
policy, ask again, track an order, reach a person. [`guide.ts`](../web/src/lib/guide.ts) works out the
current step from the conversation, so a reload, a failed upload or a question of the visitor's own
doesn't break it. A step can be skipped only after it failed.

**The page moves just far enough** to show the result and the next button.
[`glide.ts`](../web/src/lib/glide.ts) makes every move with one loop, so a new answer never causes a
jump. It stops as soon as the visitor scrolls, taps or types. With reduced motion switched on in the
system settings, the page moves without gliding.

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

## Documents from Google Drive

The bot can read one Google Drive folder. Once an hour it compares the folder with what it has, and
only downloads files that changed. An edit becomes a new version, like an upload.
[`drive.py`](../api/src/bot/drive.py) signs in as a robot user that can only read, and only sees the
folder shared with it. [Setup in Google](google-drive.md).

- **No answer never means "empty".** If the folder can't be read completely, nothing changes. A document
  is removed only after a complete list that no longer has it.
- **A file can't overwrite another document** by having the same title. It is left out and reported.
- **Only one sync runs at a time**, and a crashed one frees its place by itself.
- **The demo keeps working after an edit.** [`refresh.py`](../api/src/bot/refresh.py) asks the suggested
  questions again and saves the new answers if they pass the usual checks. Until then they are asked live.
- Visitors keep the documents their copy started with.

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

**Every hour** a scheduled job reads the Google Drive folder, deletes expired demo spaces and Telegram chats that have been quiet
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
- **The words are the model's own**, not edited. The citation and number checks run on them too.
- **They can't go stale unnoticed.** After a change to the prompt or a document, a test fails until
  `make answers` has asked the questions again. After a change in Google Drive the service does it by itself.

## Putting the service on Vercel

`api/vercel.json` sends every path to `api/api/index.py`. The order is:

1. `make live-db ADMIN=file.env` makes the bot's own database login, its tables and the shop's
   documents. The file holds the administrator's `DATABASE_URL`. The database is shared with other
   projects, and this login can only use its own part.
2. `make packages`, if `pyproject.toml` changed.
3. `npx vercel@latest deploy` in `api/` makes a private copy that asks for a Vercel login.

A new Vercel project's first deployment is always public, even when a private one is asked for.

## How well it answers

42 questions about the shop, asked on 2026-12-29. They were used to improve the prompt and to set the search
limit, so they are checks, not a score. An AI (Claude) wrote them and read every answer.

| Questions | The bot (Gemini first) | Gemma alone | Nemotron alone |
|---|---|---|---|
| The documents answer them | 19 of 20 | 19 of 20 | 17 of 20 |
| Apply a limit to the customer's numbers | 12 of 12 | 12 of 12 | 11 of 12 |
| Not in the documents, nothing invented | 10 of 10 | 8 of 10 | 10 of 10 |

In the first column Gemini gave 33 of the 42 replies. Gemma gave 5, when Gemini had no usable answer. For
the other 4 nothing in the documents was close enough, so no AI was asked.

What went wrong:

- **"I dropped my coffee machine. Is that covered?"** The answer is no, but the search doesn't bring up the
  warranty passage. The bot and Gemma offer a person. **Nemotron said no, correctly, but showed a source that
  says nothing about it.** The citation check can't catch that: it proves the source exists, not that it
  supports the answer.
- **"It's Tuesday 1 pm. If I order now, will it leave today?"** Nemotron said no, although 1 pm is before the 2 pm
  cut-off. That is one reason why it is asked last.
- **No answer in time:** Gemma twice, Nemotron twice.

### The saved answers

Every answer and grade is in [`demo/results/`](../demo/results): no ending for the bot, `-gemma` and `-backup`
(Nemotron) for one model alone. `make check` asks the questions with limits again.

## What it can't do yet

- **Follow-up questions.** Each question is answered alone, so "what if it's broken?" has no
  memory of the one before. Only the order steps are remembered.
- **New questions without Cloudflare's keys.** Turning a question into numbers needs the search
  model, which runs at Cloudflare and never on your own computer. Without the keys, a copy knows only
  the prepared questions and files.
- **Answer in the customer's language.** Asked in German, it finds the right rule but answers in English.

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
| `api/src/bot/drive.py`, `refresh.py` | Read the Google Drive folder, then renew the saved answers |
| `api/src/bot/demo.py` | The shop: prompt rules, score limit, documents, orders |
| `web/` | The website and the chat button (`web/public/bubble.js`) |
| `api/vendor/` | The search and answer engine |
| `api/scripts/telegram.py` | Connects the bot to Telegram |
| `api/scripts/check_answers.py` | Asks the test questions for real |
| `api/scripts/manuals_test.py` | Runs the test on real manuals |
| `demo/` | The shop's files, the test questions and rules, and every saved answer |

`make` lists the commands.
