# Cited Support Bot

A support bot that answers from your documents and order data, shows its source, and hands over to your team when it
isn't sure. It works on a website and on Telegram.

**Connected in this demo:** PDF and Word files, web pages, a Google Drive folder and an orders table. Other systems can
be added.

This is a portfolio project. The home electronics shop in it is invented, and so are its documents, orders and customers.

## The business case

**The problem.** Support teams answer the same questions about returns, delivery and products all day. The answers
are already written down, in policies and manuals that customers don't read.

**The constraint.** An AI that answers customers can invent a policy, quote one that was replaced last month, or
reveal someone else's order. A prompt that says "please don't" isn't protection.

**The decision.** Let the AI write the sentence, and let ordinary code decide whether a customer may see it:

- **No source, no answer.** Code checks that every answer cites a passage that was really found. Otherwise the bot
  says it couldn't find it and offers a person.
- **Only the current version counts.** Upload a new returns policy, or edit it in Google Drive, and the old one stops
  being used.
- **Wrong sums are caught.** An AI can write that 40 days is over a 60-day limit, which refuses a return the customer is
  allowed. Code checks sentences like that and asks another model.
- **The AI never sees an order.** Code looks orders up, and only with the right email address. A wrong email and an
  unknown order number get the same reply.
- **An outage doesn't stop it.** If one AI service is down or out of free requests, the next one answers.
- **Every gap is listed.** Questions the documents couldn't answer are collected, so the shop knows what to write next.

## How well it answers

### On six real manuals

<!-- manuals: start -->
**This test isn't finished, so there is no score yet.** 210 questions about six household manuals, from the
public dataset [TechManualQA-700](https://zenodo.org/records/17410809) (October 2025), go to this bot and to
plain Gemini with the whole manual. The [rules](demo/manuals/RULES.md) were written before the first question.
<!-- manuals: end -->

### On the demo shop

| Questions | Right |
|---|---|
| Questions the documents answer | 19 of 20 |
| Questions with a limit in days, sizes or prices | 12 of 12 |
| Questions they don't answer, where the bot must not invent anything | 10 of 10 |

These 42 questions were used to improve the bot, so they show that it works as intended, not how it does on new
questions. An AI (Claude) wrote them and read every answer.
[Every mistake is listed here](docs/how-it-works.md#how-well-it-answers).

**What it doesn't solve.** The check proves that a source exists, not that the source says so: one of the backup models
once showed a real source that didn't support its answer. The number check only understands plain sentences such as "A is over B".
And each question is answered alone, so the bot doesn't remember the one before.

## What it costs

This demo runs on free tiers, so it costs $0 and has daily limits. For scale, 100 answers from the first backup model
(Gemma 4 26B) use about 830 Cloudflare units, or roughly 1 cent at its list price. A real shop should use paid models:
free ones have small limits and may keep what they receive. The model list is one line in `api/src/bot/demo.py`.

## How it works

1. The question is turned into numbers and compared with every passage of the shop's documents.
2. If nothing is close enough, no AI is asked and the bot offers a person.
3. An AI model writes an answer from the 8 closest passages.
4. Code checks the citations and the sums, then shows the answer with its source.

The four suggested questions normally get an answer that a model wrote earlier, and the website says so.

- [How it works](docs/how-it-works.md): one question from start to finish, the limits, all scores
- [Connect a Google Drive folder](docs/google-drive.md)
- [Architecture](docs/understanding/ARCHITECTURE.md): the parts of the code and the known risks

**Built with** FastAPI, Postgres with pgvector, Next.js, Gemini, Cloudflare Workers AI and NVIDIA NIM.

## Run it

You need [uv](https://docs.astral.sh/uv/), Docker, Node 22 and pnpm.

```
make setup     # installs everything and creates .env
make run       # the service, on http://127.0.0.1:8010
make site      # the website, on http://localhost:3010 (in a second terminal)
make test      # the tests; they use no AI
make sync      # reads your Google Drive folder, if you connected one
```

Without any keys it answers the four suggested questions and looks up orders. For your own questions, add the
free keys listed in `.env.example`. No AI model runs on your machine.

## Credits

[Lucide](https://lucide.dev) icons (ISC) and the [Bricolage Grotesque](https://github.com/ateliertriay/bricolage) font
(SIL Open Font License). Their licences are in [web/public/licences.txt](web/public/licences.txt).
