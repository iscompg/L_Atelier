# Design system

For anyone changing the web app. Everything lives in [`styles.css`](../frontend/src/styles.css), [`components/ui.tsx`](../frontend/src/components/ui.tsx), [`components/charts.tsx`](../frontend/src/components/charts.tsx) and [`lib/format.ts`](../frontend/src/lib/format.ts). There is no UI kit and no chart library.

## Look

- Soft grey page, white cards and near-black text in light mode; near black with graphite cards in dark mode. The main action and the current page are ink (cream in dark mode). Copper is for links and the brand mark.
- Three cards on Overview have their own colour: `--night` (orders right now), `--sky` (kitchen) and `--butter` (this week). The dish tiles use the same calm colours; a colour there has no meaning.
- One sans family from the device for text, headings and figures; the serif is only for the name L'Atelier. Nothing is downloaded.
- Round shapes: cards 22 px, tiles 14 to 20 px, buttons and tabs fully round.
- Pages use only the CSS variables (`--bg`, `--surface`, `--ink`, `--accent`, `--good` …), never a fixed colour. Both themes then follow.
- Green, amber and red mean good, take care and problem. They always come with words. A figure that cannot be judged stays neutral: "2 of 5 available" is not green when the minimum is 3.

## Building blocks

| Block | Use |
|---|---|
| `Page` | Title, one or two sentences on what the page is for, main action on the right |
| `Card`, `Grid`, `Stat` | Content, side-by-side content, one figure with its label |
| `Choice` | A large option with icon, name and question |
| `Related` | Two or three links to where the subject continues. Only pages the role may open |
| `Advanced` | Folded detail that most people do not need |
| `Kind` | Recorded, Estimate, Simulated, Suggestion, Demo data |
| `Notice` | Something happened or is missing. Says what to do next |
| `Async` | Loading, failure with Try again, and the content |
| `ConfirmButton` | Asks before something that cannot be undone |
| `DataTable` | Search, sorting, pages. Becomes cards on phones; the first column is the card's title |
| `Bars`, `Versus`, `Lines` | Amounts, two situations, a course over time |
| `Dial`, `Arc`, `Columns`, `Count` (`gauge.tsx`) | A share of a whole, places in use, seven days, a figure that counts to its value |
| `.drop` | A field for a file: choose it or drop it there |
| `.chip` with `aria-pressed` | One choice out of a few that changes what the page shows: station, period, area |
| `CommandBar` | Ctrl K or the button in the header: any page the role may open, or a question for Ask L'Atelier |

## Movement

- `lib/motion.ts` holds all of it: one highlight that slides between menu items and tabs (`useGlide`), a soft fade between pages (`glideTo`), light that follows the pointer on cards (`usePointerLight`) and figures that count (`useCount`).
- Only `transform` and `opacity` move during hover and page changes, so nothing around them shifts. 0.2 s for colour, 0.45 s for position.
- Movement never carries information on its own, and never delays a click. A device set to reduce motion gets no movement.
- Hover effects exist only on devices with a pointer; everything is reachable by touch and keyboard.

## Writing

- Answer first, reasons after, technical detail folded.
- Restaurant words: portions, waiting, team. Not units, queue length, seeds.
- Buttons name their result: "See what happens", "Send for approval".
- Money, dates and durations go through `lib/format.ts`: ₹1,234.50, 3 Dec 2026, 2 h 5 min. `tidy` does this for text from the server and never changes a figure.
- An empty list says why it is empty and links to where it can be filled.

## Charts

- Zero-based axes with round steps, one axis per chart, and a legend only for two or more series.
- Blue (`--series-a`) is what is recorded or how it is today; terracotta (`--series-b`) is the estimate or the change. Both pass the colour-blindness and contrast checks on both themes.
- A day without records is a gap, not a zero. Weeks or months at the edges can be incomplete, and the page says so.
- Values appear under the pointer or finger, and a table shows the same figures where they matter.

## Sizes

- Buttons, fields and menu items are at least 44 px high on phones. Links inside a sentence are exempt.
- Menu behind a button below 900 px. Table cards and two-column choices below 640 px.
- A new result scrolls into view, because on a phone it starts below the form.
- Checked at 360, 390, 768, 1280, 1440 and 1920 px.

## Before finishing a change

`npm run typecheck`, `npm run lint`, `npm test`, `npm run build`, then the browser suite (`frontend/e2e`, [frontend.md](frontend.md)). It measures contrast, sideways scrolling and clipped text in both themes. Look at the page as well, on a phone width and in dark mode.
