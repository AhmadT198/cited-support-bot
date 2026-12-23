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

Rules: stubs stay about 96% solid. A stub gets a button only when there is a document to open. Solid panels when the device asks for less transparency, no movement when it asks for less motion.
