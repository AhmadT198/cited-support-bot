# Cited Support Bot

A support bot that answers from a shop's own documents, shows the exact passage behind every answer, and offers a
person when the documents don't cover the question. It works on a website and on Telegram.

This is a portfolio project. The camping shop in it is invented, and so are its documents, orders and customers.

## The business case

**The problem.** Support teams answer the same questions about returns, delivery and products all day. The answers
are already written down, in policies and manuals that customers don't read.

**The constraint.** An AI that answers customers can invent a policy, quote one that was replaced last month, or
reveal someone else's order. A prompt that says "please don't" isn't protection.

**The decision.** Let the AI write the sentence, and let ordinary code decide whether a customer may see it:

- **No source, no answer.** Code checks that every answer cites a passage that was really found. Otherwise the bot
  says it couldn't find it and offers a person.
- **Only the current version counts.** Upload a new returns policy and the old one stops being used at once.
- **Wrong sums are caught.** Two of the three AI models wrote that 40 or 45 days is over a 60-day limit, which refuses
  a return the customer is allowed. Code now checks sentences like that and asks another model.
- **The AI never sees an order.** Code looks orders up, and only with the right email address. A wrong email and an
  unknown order number get the same reply.
- **An outage doesn't stop it.** If one AI service is down or out of free requests, the next one answers.
- **Every gap is listed.** Questions the documents couldn't answer are collected, so the shop knows what to write next.

## How well it answers

These are **practice scores**. An AI (Claude) wrote the questions and graded the answers by reading them; no person has
checked them. Each question was asked once.

| Questions about the shop | Right |
|---|---|
| New questions the documents cover | 14 of 16 |
| New questions they don't cover, where the bot must not invent anything | 3 of 3 |
| Practice questions the documents cover | 29 of 30 |
| Practice questions with a limit in days, sizes or prices | 17 of 17 |
| Practice questions they don't cover | 24 of 24 |

The practice questions were used to improve the bot, so the 19 new ones are the fairer test. Of the two it missed, one
was handed to a person and one gave the right reason followed by a confusing "No."
[Every mistake is listed here](docs/how-it-works.md#how-well-it-answers).

The search and answering part was measured separately on 50 real questions from Wix customers, where it went
from 54% to 80% correct after four fixes. Those are practice questions too. The larger test hasn't been run yet.

**What it doesn't solve.** The check proves that a source exists, not that the source says so: one of the backup models
once gave a wrong answer with a real source. The number check only understands plain sentences such as "A is over B".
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
- [Architecture](docs/understanding/ARCHITECTURE.md): the parts of the code and the known risks

**Built with** FastAPI, Postgres with pgvector, Next.js, Gemini, Cloudflare Workers AI and NVIDIA NIM.

## Run it

You need [uv](https://docs.astral.sh/uv/), Docker, Node 22 and pnpm.

```
make setup     # installs everything and creates .env
make run       # the service, on http://127.0.0.1:8010
make site      # the website, on http://localhost:3010 (in a second terminal)
make test      # the tests; they use no AI
```

Without any keys it answers the four suggested questions and looks up orders. For your own questions, add the
free keys listed in `.env.example`. No AI model runs on your machine.

## Credits

[Lucide](https://lucide.dev) icons (ISC) and the [Bricolage Grotesque](https://github.com/ateliertriay/bricolage) font
(SIL Open Font License). Their licences are in [web/public/licences.txt](web/public/licences.txt). The 50 Wix questions
come from the [WixQA](https://huggingface.co/datasets/Wix/WixQA) dataset (MIT).
