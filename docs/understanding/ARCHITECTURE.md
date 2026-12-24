# Cited Support Bot: architecture map

**What it is.** A portfolio demo of a customer support bot for an invented camping shop, Demo Shop. It answers only from the shop's documents and shows the exact passage behind each answer. It looks up orders, and offers a person when it isn't sure. People use it on a website, in a chat bubble on other sites, and in Telegram. The search and prompt design come from a separate case study that measures answers on the WixQA questions.

**How a message flows, end to end.**
1. A website visitor passes a robot check and gets a private copy of the shop for 60 minutes. A Telegram chat uses the shop itself, or the visitor's copy if they came from the website.
2. The service checks who is asking and whether they are within the limits.
3. **Code** handles orders and small talk. Everything else is searched for in the documents.
4. An AI model writes an answer from the 8 closest passages, and code checks its citations.
5. The customer gets the answer with its sources, or an offer to pass the chat to a person.

**Status on 2026-12-24:** it runs on one laptop and isn't live. The plan is Vercel for the website and the service, and Supabase for the database. No AI model runs on the laptop.

**Diagrams** (open them in a browser):

| File | Shows |
|---|---|
| [overview.html](overview.html) | How one question becomes a cited answer |
| [system-design.html](system-design.html) | What runs where, and what each outside service gets to see |

**Confidence tags.** Facts are read from code unless marked. **[INFERRED]** means deduced, with the reason given; **[AMBIGUOUS]** means not settled. Paths without a folder are in `api/src/bot/`. Behaviour in more detail: [how-it-works.md](../how-it-works.md).

---

## Subsystems

### 1. Conversation: one message in, one reply out
- **Purpose:** decide what kind of message it is, and answer it.
- **Key file:** `chat.py`. `Bot.reply` (`chat.py:133`) is the one function the website and Telegram both call.
- **Order of checks:** order (`_order`, `:146`), then small talk (`_small_talk`, `:176`), then the documents (`_counted`, `:183`, and `_answer`, `:200`).
- **Orders never reach a model.** Patterns find an order number and an email, and the database compares both. A wrong email and an unknown number give the same reply (`find_order`, `db.py:311`).
- **After the model:** `review` (`:70`) removes remarks about gaps nobody asked about. If nothing with a source is left, the bot offers a person.

### 2. Engine: search, prompt, models and the citation check
- **Purpose:** turn a question and passages into an answer whose sources are real.
- **Where:** the package `cited_engine`, a fixed copy in `api/vendor/`. It is built from the case study repo, so changes belong there.
- **What it does:** stops before any model if the best passage scores under the cut-off (`MIN_SCORE`, `demo.py:41`). It tries the models in order inside one 28-second limit. It rejects a draft with no citation or one that wasn't sent.
- **Shop-specific rules** are in the prompt (`demo.py:13`).
- **Sums are checked by code** (`numbers.py`, `Checked`). "40 days is over the 60-day limit" counts as a failed model, so the next one is asked.

### 3. Search vectors
- **Purpose:** turn text into 768 numbers that stand for its meaning.
- **Key file:** `vectors.py`. `Embedder` (`:61`) uses a saved vector if there is one, otherwise it asks Cloudflare (`Cloudflare.make`, `:36`).
- **Saved vectors** for the demo's own texts were made on Colab. Compared on 121 texts, Cloudflare's were at least 0.9998 similar (`api/scripts/compare_vectors.py`, 2026-12-24).
- **Without keys** it knows only the saved texts and says so.

### 4. Documents
- **Purpose:** read a file or web page from a stranger and make it searchable.
- **Key files:**
  - `parsing.py`: PDF, Word and HTML. `read` (`:250`) opens the file in a separate process with limits on time and memory;
  - `web_page.py`: refuses private addresses (`public_address`, `:21`);
  - `library.py`: read, cut into passages, make vectors, store (`add`, `:11`), and the shop's own documents (`seed`, `:22`).
- **A new version replaces the old one in one transaction** (`save_version`, `db.py:208`). Old versions stay readable, because older answers link to them.

### 5. Visitor copies
- **Purpose:** let every visitor change the shop without anyone else seeing it.
- **How:** `new_sandbox` (`db.py:94`) copies the shop's current documents. An expired copy counts as gone at once (`workspace`, `:86`). Every search names one workspace (`WorkspaceStore`, `:423`).
- **The copy's id is the key to it.** The shop's own workspace can't be opened from the web (`sandbox`, `app.py:166`).

### 6. Limits, AI budget and robot check
- **Key file:** `guard.py`. All numbers are in `Limits` (`:22`).
- **Custom questions:** 3 a day per visitor and 10 per network. `Allowance` (`:85`) takes one just before a model is asked, and gives it back if no model could answer. Prepared questions have their own limit.
- **AI budget:** `BudgetedModel` (`:66`) refuses once a model has used its daily number, and the engine moves on to the next one.
- **Counting** happens in Postgres, in single steps, so two requests can't both take the last place (`spend` and `take`, `db.py:138` and `:156`).
- **Who is asking:** only the website may say so, proved by a shared secret (`visitor`, `app.py:75`; `web/src/proxy.ts`).
- **Missing secrets stop the start** on Vercel (`check_settings`, `guard.py:207`).

### 7. Telegram and requests for a person
- **Key file:** `telegram.py`. The webhook and the local test script both call `Telegram.handle` (`:120`).
- **One message, one answer:** each update is claimed in the database first (`claim_update`, `db.py:393`). A finished reply is saved before sending, so a retry doesn't ask the AI again.
- **Requests for a person** go to a support group. An agent replies there and the bot passes it on (`_agent`, `:275`). `deliver` (`db.py:344`) keeps the row locked, so a request isn't sent twice.

### 8. Website
- **Where:** `web/`, Next.js. The browser only calls `/api/*`, which is passed on to the service (`web/next.config.ts`).
- **Key files:** `web/src/lib/session.tsx` (the visitor's copy, chat and retries), `web/src/components/ticket.tsx` (an answer and its sources), `viewer.tsx` (the document with the passage marked), `web/src/lib/robot.ts` (robot check).
- **The bubble** (`web/public/bubble.js`, `/bubble`) is the only page other sites may show in a frame.

### 9. Tests and checks
- `api/tests/`: 149 tests with a real Postgres and stand-ins for the outside services.
- `web/e2e/`: 28 browser tests on desktop and phone sizes. The AI is a stand-in.
- `api/scripts/check_answers.py`: asks the real models the question sets in `demo/questions/`. Results are saved in `demo/results/`.

---

## Hub components (understand these first; change them carefully)

| Hub | Why everything flows through it | What breaks if it changes |
|---|---|---|
| `Bot.reply` (`chat.py:133`) | The website, Telegram and the answer checks all call it | The reply kinds are what the website and Telegram switch on |
| `Database` (`db.py:58`) | Every read and write, including limits | A search that forgets its workspace would show one visitor's files to another |
| `Engine.answer` (`cited_engine`) | Every AI-written answer | A looser citation check lets invented sources through |
| `PROMPT` and `MIN_SCORE` (`demo.py`) | Shape every answer | Each change fixed one answer and broke another. Rerun every question set |
| `Limits` (`guard.py:22`) | Every limit and the AI budget | Too high, and one visitor can use up the free quota for the day |

---

## Key flows

### A. A question on the website
1. `web/src/lib/session.tsx` opens a copy of the shop if there isn't one: `POST /sandboxes` → robot check → `new_sandbox` (`app.py:155`)
2. `POST /conversations/{id}/messages` → short limits → `Bot.reply` with an allowance (`app.py:220`)
3. Not an order, not small talk → any email address is replaced → vector → 8 closest passages
4. Best score under the cut-off → `not_sure`, no model asked, nothing counted
5. Otherwise one question is taken (`Counted`, `chat.py:100`) → Gemini, then Gemma, then Nemotron if needed, each answer's sums checked → citation check
6. The reply is saved with its sources, and the ticket shows it

### B. Uploading a newer policy
`POST /sandboxes/{id}/documents` → limit → read in a separate process → passages → vectors → one transaction switches the version (`app.py:191`, `library.py:11`, `db.py:208`). The next question finds only the new version.

### C. An order
"Where's my order #1042?" → the bot asks for the email, real number or not → both are compared → status card. After 5 failed tries in a conversation, lookups stop working in it (`MAX_FAILED_LOOKUPS`, `db.py:16`).

### D. A person is needed
Button → `POST /conversations/{id}/handoff` or a Telegram button → the request is saved → sent to the support group → an agent replies → a Telegram customer gets the reply. Website visitors can only be reached through the contact they left.

### E. Cleanup
Every 6 hours GitHub calls `/upkeep` (`app.py:257`): expired copies, old counters and quiet Telegram chats are deleted, and requests that got stuck are sent again. It isn't running yet, because there is no live service.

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
| `usage` | Counters. Visitors appear only in scrambled form |

Outside the database: `demo/` has the shop's files, questions, results and saved vectors. The service also keeps a small file of vectors it has already made (`cache_path`, `vectors.py:101`).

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
| Telegram | Chats and requests for a person | Telegram repeats messages. A request stays saved until it can be sent |

---

## Surprises and risks

1. **The citation check proves the source exists, not that it says so.** Nemotron once gave a wrong answer with a real source. Only reading the answers catches that.
2. **All three models get simple sums wrong now and then**, such as "45 days is over the 60-day limit". `numbers.py` catches plain "A is over B" sentences only. A sum worded another way gets through: Nemotron said Friday 11 am misses a 2 pm cut-off. If all three models fail the check, the customer reads that the AI service isn't responding.
3. **The Gemini key is shared** with another demo (Ask Your Data). The bot stops at 350 of the 500 free calls a day.
4. **The 3 custom questions can be reset** by clearing the browser. The network's 10 a day still hold. Telegram has no network limit.
5. **The database tables are created or updated at every start** (`lifespan`, `app.py:48`). That's harmless as long as every statement in `schema.sql` can run twice.
6. **The shop's files are outside `api/`** (`FILES`, `demo.py:11`). They have to be moved before the service can run on Vercel. **[INFERRED]** from how Vercel builds one folder per project; not tried.
7. **Reading PDFs in a separate process hasn't been tried on Vercel.**
8. **The website never calls** `POST /sandboxes/{id}/conversations` (`app.py:175`).
9. **Uploaded text is sent to free AI services.** The upload page asks visitors not to add private documents.

---

## Open questions

- **[AMBIGUOUS] Does the PDF reader work on Vercel?** A trial deployment settles it.
- **[AMBIGUOUS] How many visitors at once can one service handle?** Not measured.

## Suggested next questions

1. "Follow one question from the browser to the cited answer, file by file."
2. "What would have to fail for a visitor to see someone else's document?"
3. "Why is a custom question counted inside the bot and not in the web route?"
4. "What happens if Telegram sends the same message three times?"
5. "What would I change to use this for a real client's documents?"

---

*Mapped 2026-12-24 against commit `c13ed70` plus uncommitted work: the Cloudflare search and Vercel changes, the new prompt (`demo.py`), Gemma and the number check. Scope: `api/src`, `api/sql`, `web/src/lib`, the main website components and the engine package. Not read line by line for this map: page styling, the Results, Docs gaps and "Add to a website" pages, and most test bodies.*
