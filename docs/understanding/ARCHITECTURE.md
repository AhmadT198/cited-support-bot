# Cited Support Bot: architecture map

**What it is.** A portfolio demo of a customer support bot for an invented home electronics shop, Demo Shop. It answers only from the shop's documents and shows the exact passage behind each answer. It looks up orders, and offers a person when it isn't sure. People use it on a website, in a chat bubble on other sites, and in Telegram.

**How a message flows, end to end.**
1. A website visitor passes a robot check and gets a private copy of the shop for 60 minutes. A Telegram chat uses the shop itself, or the visitor's copy if they came from the website.
2. The service checks who is asking and whether they are within the limits.
3. **Code** handles orders and small talk. Everything else is searched for in the documents.
4. An AI model writes an answer from the 8 closest passages, and code checks its citations.
5. The customer gets the answer with its sources, or an offer to pass the chat to a person.

**Where it runs:** the website and the service are on Vercel, the database is at Supabase, and GitHub calls the hourly clean-up. No AI model runs on your own computer.

**Diagrams** (open them in a browser):

| File | Shows |
|---|---|
| [overview.html](overview.html) | How one question becomes a cited answer |
| [system-design.html](system-design.html) | What runs where, and what each outside service gets to see |

Facts are read from code; anything not settled is marked **[AMBIGUOUS]**. Paths without a folder are in `api/src/bot/`. Behaviour in more detail: [how-it-works.md](../how-it-works.md).

---

## Subsystems

### 1. Conversation: one message in, one reply out
- **Purpose:** decide what kind of message it is, and answer it.
- **Key file:** `chat.py`. `Bot.reply` (`chat.py`) is the one function the website and Telegram both call.
- **Order of checks:** order (`_order`), then small talk (`_small_talk`), then the documents (`_counted`, and `_answer`).
- **Orders never reach a model.** Patterns find an order number and an email, and the database compares both. A wrong email and an unknown number give the same reply (`find_order`, `db.py`).
- **After the model:** `review` removes remarks about gaps nobody asked about. An answer that only lists source numbers is refused too. If nothing with a source is left, the second look starts.
- **Second look** (`_second`, helpers in `second_look.py`): search in other words, then read the best document whole, with the first model only. Every try passes `_checked`, and a late "No" is refused (`NO`), because the model guessed one from "never on wet floors". An answer cited from another language than the question makes it read the whole document too (`language`, a guess from small words). Any failure keeps the best reply so far. All tries share 45 seconds and cost the visitor one question. Suggested questions skip it.

### 2. Engine: search, prompt, models and the citation check
- **Purpose:** turn a question and passages into an answer whose sources are real.
- **Where:** the package `cited_engine`, a fixed copy in `api/vendor/`. Changes are made in its own repo and copied here.
- **What it does:** writes no answer if the best passage scores under the cut-off (`MIN_SCORE`, `demo.py`). It tries the models in order inside one 28-second limit. It rejects a draft with no citation or one that wasn't sent.
- **Shop-specific rules** are in the prompt (`demo.py`).
- **Sums are checked by code** (`numbers.py`, `Checked`). "40 days is over the 60-day limit" counts as a failed model, so the next one is asked.

### 3. Search vectors
- **Purpose:** turn text into 768 numbers that stand for its meaning.
- **Key file:** `vectors.py`. `Embedder` uses a saved vector if there is one, otherwise it asks Cloudflare (`Cloudflare.make`).
- **Saved vectors** for the demo's own texts are made at Cloudflare too (`demo/vectors.py`), so a fresh copy of the project works without keys.
- **Without keys** it knows only the saved texts and says so.

### 4. Documents
- **Purpose:** read a file or web page from a stranger and make it searchable.
- **Key files:**
  - `parsing.py`: PDF, Word and HTML. `read` opens the file in a separate process with limits on time and memory. PDF pages with columns are read column by column (`_cuts`, `_lines`);
  - `web_page.py`: refuses private addresses (`public_address`);
  - `library.py`: read, cut into passages, make vectors, store (`add`). `seed` makes the shop's documents and orders match `demo.py`, and leaves documents from Google Drive alone.
- **A new version replaces the old one in one transaction** (`save_version`, `db.py`). Old versions stay readable, because older answers link to them.

### 5. Google Drive
- **Purpose:** keep the shop's documents in step with one Drive folder.
- **Key file:** `drive.py`. `Drive` signs in as a service account with read-only access. `sync` compares each file's change stamp with the stored one and handles only what changed.
- **When Drive fails, nothing changes.** `files` returns the complete list or raises `DriveDown`. Documents are removed only after a complete list.
- **After a change,** `refresh` (`refresh.py`) asks the suggested questions again and saves the answers that pass the checks, in the table `saved_answers`.
- **Optional:** without `GOOGLE_DRIVE_KEY` and `GOOGLE_DRIVE_FOLDER` it does nothing. Setup: [google-drive.md](../google-drive.md).

### 6. Visitor copies
- **Purpose:** let every visitor change the shop without anyone else seeing it.
- **How:** `new_sandbox` (`db.py`) copies the shop's current documents. An expired copy counts as gone at once (`workspace`). Every search names one workspace (`WorkspaceStore`).
- **The copy's id is the key to it.** The shop's own workspace can't be opened from the web (`sandbox`, `app.py`).

### 7. Limits, AI budget and robot check
- **Key file:** `guard.py`. All numbers are in `Limits`.
- **Custom questions:** 3 a day per visitor and 10 per network. `Allowance` takes one just before a model is asked, and gives it back if no model could answer. Prepared questions have their own limit.
- **AI budget:** `BudgetedModel` refuses once a model has used its daily number, and the engine moves on to the next one.
- **Counting** happens in Postgres, in single steps, so two requests can't both take the last place (`spend` and `take`, `db.py`).
- **Who is asking:** only the website may say so, proved by a shared secret (`visitor`, `app.py`; `web/src/proxy.ts`).
- **Missing secrets stop the start** on Vercel (`check_settings`, `guard.py`).

### 8. Telegram and requests for a person
- **Key file:** `telegram.py`. The webhook and the local test script both call `Telegram.handle`.
- **One message, one answer:** each update is claimed in the database first (`claim_update`, `db.py`). A finished reply is saved before sending, so a retry doesn't ask the AI again.
- **Requests for a person** go to a support group. An agent replies there and the bot passes it on (`_agent`). `deliver` (`db.py`) keeps the row locked, so a request isn't sent twice.

### 9. Website
- **Where:** `web/`, Next.js. The browser only calls `/api/*`, which is passed on to the service (`web/next.config.ts`).
- **Key files:** `web/src/lib/session.tsx` (the visitor's copy, chat and retries), `web/src/components/ticket.tsx` (an answer and its sources), `viewer.tsx` (the document with the passage marked), `web/src/lib/robot.ts` (robot check).
- **The guided demo:** `web/src/lib/guide.ts` works out the next step from what really happened, `web/src/components/guide.tsx` shows it under the newest answer, and `web/src/lib/glide.ts` moves the page.
- **The bubble** (`web/public/bubble.js`, `/bubble`) is the only page other sites may show in a frame.

### 10. Tests and checks
- `api/tests/`: 229 tests with a real Postgres and stand-ins for the outside services.
- `web/e2e/`: browser tests on desktop and phone sizes, including the whole guided demo without scrolling once. The AI is a stand-in.
- `api/scripts/check_answers.py`: asks the real models the question sets in `demo/questions/`. Results are saved in `demo/results/`.
- `api/scripts/manuals_test.py`: the public test on real manuals. Its rules are in `demo/manuals/RULES.md`.

---

## Hub components (understand these first; change them carefully)

| Hub | Why everything flows through it | What breaks if it changes |
|---|---|---|
| `Bot.reply` (`chat.py`) | The website, Telegram and the answer checks all call it | The reply kinds are what the website and Telegram switch on |
| `Database` (`db.py`) | Every read and write, including limits | A search that forgets its workspace would show one visitor's files to another |
| `Engine.answer` (`cited_engine`) | Every AI-written answer | A looser citation check lets invented sources through |
| `PROMPT` and `MIN_SCORE` (`demo.py`) | Shape every answer | Each change fixed one answer and broke another. Rerun every question set |
| `Limits` (`guard.py`) | Every limit and the AI budget | Too high, and one visitor can use up the free quota for the day |

---

## Key flows

### A. A question on the website
1. `web/src/lib/session.tsx` opens a copy of the shop if there isn't one: `POST /sandboxes` → robot check → `new_sandbox` (`app.py`)
2. `POST /conversations/{id}/messages` → short limits → `Bot.reply` with an allowance (`app.py`)
3. Not an order, not small talk → any email address is replaced → vector → 8 closest passages
4. Best score under the cut-off → `not_sure`, no model asked, nothing counted
5. A suggested question whose rules and passages haven't changed gets its saved answer (`saved.py`). Otherwise one question is taken (`Counted`, `chat.py`) → Gemini, then Gemma, then Nemotron if needed, each answer's sums checked → citation check
6. The reply is saved with its sources, and the ticket shows it

### B. Uploading a newer policy
`POST /sandboxes/{id}/documents` → limit → read in a separate process → passages → vectors → one transaction switches the version (`app.py`, `library.py`, `db.py`). The next question finds only the new version.

### C. An order
"Where's my order #1042?" → the bot asks for the email, real number or not → both are compared → status card. After 5 failed tries in a conversation, lookups stop working in it (`MAX_FAILED_LOOKUPS`, `db.py`).

### D. A person is needed
Button → `POST /conversations/{id}/handoff` or a Telegram button → the request is saved → sent to the support group → an agent replies → a Telegram customer gets the reply. Website visitors can only be reached through the contact they left.

### E. Cleanup
Every hour GitHub calls `/upkeep` (`app.py`): expired copies, old counters and quiet Telegram chats are deleted, requests that got stuck are sent again, and the Google Drive folder is read. If Drive fails, the rest is still done.

---

## Data

Everything is in the Postgres schema `cited` (`api/sql/schema.sql`).

| Table | Holds |
|---|---|
| `workspaces` | The shop, and one row per visitor's copy with its end time |
| `documents`, `versions`, `passages` | Documents, their versions, and the searchable text with its vector |
| `orders` | Four invented orders |
| `conversations`, `messages` | Chats, with emails masked, and the sources of every answer |
| `handoffs` | Requests for a person, with the contact as typed |
| `telegram_updates` | Which Telegram messages were handled |
| `drive_sync` | When the Drive folder was last read, and what came of it |
| `saved_answers` | New answers to the suggested questions after a Drive edit |
| `usage` | Counters. Visitors appear only in scrambled form |

Outside the database: `demo/` has the shop's files, questions and results. The saved vectors are in `api/src/bot/saved-vectors/`. The service also keeps a small file of vectors it has already made (`cache_path`, `vectors.py`).

---

## External dependencies and what happens when each is down

These are read from the code. Database, search, AI and robot check failures are also covered by tests with stand-ins.

| Service | Used for | When it's down |
|---|---|---|
| Postgres | Everything | A clear 503 message. No limit is skipped |
| Cloudflare Workers AI | Vectors for new texts, and Gemma, the first backup for answers | New questions: "can't answer right now", and no custom question is used. Prepared questions still work, with Gemini or Nemotron |
| Gemini | Writing answers | Gemma answers |
| Nemotron | Second backup | With all three down, the bot says so. Orders still work |
| Cloudflare Turnstile | Opening a new copy | The visitor is asked to try again |
| Google Drive | Keeping documents up to date | The bot keeps the documents it has and tries again in an hour |
| Telegram | Chats and requests for a person | Telegram repeats messages. A request stays saved until it can be sent |

---

## Surprises and risks

1. **The citation check proves the source exists, not that it says so.** In the shop checks Nemotron cited a real passage that didn't support its answer. Only reading the answers catches that.
2. **All three models get simple sums wrong now and then**, such as "45 days is over the 60-day limit". `numbers.py` catches plain "A is over B" sentences only. A sum worded another way gets through: Nemotron said an order placed on Tuesday at 1 pm misses the 2 pm cut-off. If all three models fail the check, the customer reads that the AI service isn't responding.
3. **The Gemini key is shared** with another demo (Ask Your Data). The bot stops at 350 of the 500 free calls a day.
4. **The 3 custom questions can be reset** by clearing the browser. The network's 10 a day still hold. Telegram has no network limit.
5. **On Vercel the tables are not updated at start** (`lifespan`, `app.py`), so parallel starts can't collide. Run `make live-db` before deploying a change to `schema.sql` or the shop's documents. A local copy still does it at every start.
6. **The database is shared with other projects.** The bot's login `cited_bot` can only read and write the `cited` schema (checked: no table outside it is readable).
7. **A separate Python on Vercel may not know the installed packages**, so `read` in `parsing.py` hands it the list of places to look. PDF, Word and web page uploads were checked on the live service.
8. **The website never calls** `POST /sandboxes/{id}/conversations` (`app.py`).
9. **Uploaded text is sent to free AI services.** The upload page asks visitors not to add private documents.

---

## Open questions

- **[AMBIGUOUS] How many visitors at once can one service handle?** Not measured.

## Suggested next questions

1. "Follow one question from the browser to the cited answer, file by file."
2. "What would have to fail for a visitor to see someone else's document?"
3. "Why is a custom question counted inside the bot and not in the web route?"
4. "What happens if Telegram sends the same message three times?"
5. "What would I change to use this for a real client's documents?"

---

*Updated 2026-12-29 for the electronics shop, Google Drive, the guided demo and the new PDF reader. Not read line by line for this map: page styling, the Docs gaps and "Add to a website" pages, and most test bodies.*
