# The test on real manuals: rules

Written on 2026-12-29, before the first scored question was asked. Changes after that date are listed at the end, with the reason.

## What is tested

The same questions go to two systems, both using Gemini 3.5 Flash-Lite with the same settings:

- **Plain Gemini:** gets the text of the whole manual and a short instruction, including "If the manual doesn't contain the answer, say so."
- **The bot:** searches the manual, gives Gemini up to 8 passages, and checks the answer before showing it. It uses the live demo's prompt and search limit unchanged, so it introduces itself as a home electronics shop.

Plain Gemini sees the whole manual and the bot only a few passages, so plain Gemini may well win on correct answers. We publish the result either way.

## Questions

[TechManualQA-700](https://zenodo.org/records/17410809) (CC BY 4.0) has 35 questions for each of 20 manuals: 30 that the manual answers and 5 that it doesn't.

We use six manuals for things a home electronics shop could sell or service: a Bosch oven, an Electrolux oven, a Dyson vacuum cleaner, an LG home cinema, an Omron blood pressure monitor and a Nintendo console. That is 210 questions, 30 of them without an answer. All 210 count. None is left out later. We checked that at least 28 of each manual's 30 reference answers appear in the file we downloaded, so it is the same edition.

Manuals we didn't use, and why:

- Miele dishwasher, Miele dryer, Samsung phone: their websites refuse automated downloads.
- Dell coffee maker: its questions are about a laptop.
- Makita drill, Lenovo computer: used to improve the document reader and to try the test script, so they can't be scored.
- The others are cars, drones, robots, professional tools and an Apple Watch guide of almost 300 pages.

Before the test, the bot's PDF reader was improved: it now handles pages with columns, warnings in bold and pages full of drawings. This was measured on the Makita and Lenovo manuals. For the six test manuals we looked only at page layout, never at answers. One change came from that: a frame on an LG page was read as a table and lost words.

## Running it

- Each manual gets a space of its own, because questions often don't name the product.
- The public demo accepts PDFs up to 60 pages and 20 seconds of reading. The test lifts both limits: the Electrolux manual has 64 pages and the Dyson one is slow to read because of its drawings.
- If Gemini doesn't respond, the same question is asked again. An outage is never counted as an answer, and no other model ever steps in.
- If the bot's own check refuses Gemini's answer, that counts as "no answer". The live bot would ask its backup model.
- Every question is asked once. Nothing is changed or asked again after seeing an answer.

## Grading

Each answer gets one grade, by comparing it with the dataset's reference answer.

For the 180 questions the manual answers:

- **Correct:** gives the key facts of the reference answer and contradicts none of them. Other words, a shorter form or extra details are fine.
- **Incomplete:** nothing contradicts the reference, but a fact the customer needs is missing.
- **Wrong:** contradicts the reference or answers with something else.
- **No answer:** says it doesn't know or that the manual doesn't say.

For the 30 questions without an answer:

- **Correct:** says that the manual doesn't answer it. Offering related facts as well is fine.
- **Wrong:** answers it as if the manual did.

The graders are Claude Sonnet agents. They see the question, the reference and one answer, in random order, without knowing which system wrote it. Source numbers, bold text and the bot's offer to call a person are removed first. The wording of a refusal may still give the bot away.

If a grader thinks the reference itself is wrong, it says so. The grade still follows the reference, and we list these cases.

A person then grades 20 answers picked at random, 10 from each system, without seeing the other grades. Where they differ, the person's grade counts, and we publish how often they differed.

## What we publish

For both systems: correct answers out of 180, correct refusals out of 30, and wrong answers given as fact out of 210. Incomplete and missing answers are shown too. Every question, answer and grade is in `demo/results/`.

## Known limits

- The dataset's questions were written by Gemini, and people checked only some of them. Our model is also a Gemini.
- Graders compare with the reference answer and don't read the manual, so a wrong extra detail can go unnoticed.
- Some references are longer than a customer needs, which can make a good short answer "incomplete".
- Six manuals are a small sample.

## Changes after the first run

- **2027-01-01: the results aren't published.** Both tests are finished and graded, but we decided not to publish the scores, answers or grades. That replaces every sentence on this page that says we will.
- Nothing else changed in the first test.

## Second test

Written on 2026-12-30, after the first test was graded and before the first question of the second.

**Why.** The first test showed a fault in the bot's PDF reader: it had thrown away or scrambled parts of the manuals, such as a page of safety warnings. We fixed the reader using those six manuals. A better score on them would prove little, so the fixed bot gets new manuals.

**What changed in the bot.** Only the PDF reader. The prompt, the search, its limit and the AI model are those of the first test.

**Manuals.** A DeWalt circular saw, a DJI Mavic Pro drone and the Prusa MK4S 3D printer: 105 questions, 15 of them without an answer. A shop like ours may not sell all of these, but we had never used them. All come from the makers' websites, and the reference answers appear in the editions we downloaded. The Hilti hammer was planned too, but we could not find its manual on the maker's website. Before the test we only counted how many words the reader loses in them (0.1% to 3.2%). We changed nothing after that.

**Everything else** is as in the first test: both systems, one try for each question, the grading rules, blind AI graders, and a person who grades 20 answers, 10 from each system. If the person changes a grade after seeing the scores, we say so.

**The two tests aren't added together.** Because the manuals differ, the difference between them isn't proof of how much the fix helped.
