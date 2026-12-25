# Design system

For anyone changing the web app. Everything lives in [`styles.css`](../frontend/src/styles.css), [`components/ui.tsx`](../frontend/src/components/ui.tsx), [`components/charts.tsx`](../frontend/src/components/charts.tsx) and [`lib/format.ts`](../frontend/src/lib/format.ts). There is no UI kit and no chart library.

## Look

- Warm ivory surfaces and a charcoal menu in light mode; charcoal and graphite in dark mode; terracotta for the main action and the current page.
- Serif for headings and key figures, the system sans for everything else.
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
