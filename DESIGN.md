# Design: Cited Answers

Chosen on 2026-12-23. Working sketch: `design/sketches/chosen.html`.

- **Idea:** every answer is a ticket. Its tear-off stub names the source and has a **View document** button that opens the page with the sentence highlighted.
- **Surfaces:** frosted glass over large ticket-stub shapes. Text always sits inside the glass or on the plain background, never on a shape's edge.
- **Font:** Bricolage Grotesque (SIL Open Font License). **Icons:** Lucide (ISC).

| Token | Coral sky (light) | Night (dark) |
|---|---|---|
| Background | `#ff9584` | `#13233f` |
| Shapes | `#96d3f6` `#ffc870` `#ffcac1` | `#c4581c` `#2b5cab` `#a33560` |
| Text | `#1a1f4a` | `#fff6e6` |
| Stub / text on it | `#cdeaff` / `#1a1f4a` | `#ffb95c` / `#13233f` |
| Glass | white, 62% | `#0e1a30`, 66% |
| Button / its text | `#1a1f4a` / white | `#ffb95c` / `#13233f` |
| Citation mark | same as button | same as button |

Built in `web/src/app/globals.css`, where glass is 72% (light) and 76% (dark) solid so text stays readable over the shapes. The question box sits after the newest answer. In the chat bubble it sticks to the bottom once the visitor scrolls; next to the guided demo it never does, because it would cover the next step.

Rules: stubs stay about 96% solid. A stub gets a button only when there is a document to open. Solid panels when the device asks for less transparency, no movement when it asks for less motion.

## The guided demo

- One plain sentence and one main button, always right under the newest answer. Six dots show the progress.
- One main button at a time: the ticket hides its own when the guide offers the same thing.
- Buttons name what they do ("Upload version 3"), and a step can be skipped only after it failed.
- On phones (up to 560 px) the page is a chat: the question on the right, the answer with its source on the left. The demo's next step is pinned to the bottom, so it never moves. The question box and suggestions replace it when the visitor presses "Ask my own question". Chosen from three sketches in `design/phone/`, because stacked panels made people lose their place.
- The page glides just far enough to show the result and the next button, then the result glows. It stops as soon as the visitor touches the page, and never moves on a reload.
