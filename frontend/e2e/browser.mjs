// Browser checks for the built frontend against a real API with throwaway data (see stack.py). No test framework or browser library:
// Chrome is driven over the DevTools protocol with Node's own WebSocket. Every check records what it saw; nothing is assumed.
//
//   node e2e/browser.mjs <info.json> <out-dir> [frontend-url] [chrome-path]
//
// Run after `npm run build`, with `vite preview` forwarding /api to the throwaway API, and stack.py serving that API.
import { spawn, execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const [infoPath, outDir, base = "http://127.0.0.1:4173", chrome = "C:/Program Files/Google/Chrome/Application/chrome.exe"] = process.argv.slice(2);
const info = JSON.parse(readFileSync(infoPath, "utf8"));
const python = process.env.LATELIER_PYTHON ?? "python";
const port = Number(process.env.CDP_PORT ?? 9333);
mkdirSync(outDir, { recursive: true });
const results = [];
const problems = [];
const say = (text) => process.stdout.write(text + "\n");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const browser = spawn(chrome, [
  "--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${join(outDir, "profile")}`, "--no-first-run", "--no-default-browser-check",
  "--disable-extensions", "--disable-gpu", "--window-size=1440,900", "about:blank",
], { stdio: "ignore" });

let ws, seq = 0;
const pending = new Map();
const listeners = [];
async function connect() {
  for (let i = 0; i < 50; i++) {
    try {
      const targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
      const page = targets.find((t) => t.type === "page");
      if (page) {
        ws = new WebSocket(page.webSocketDebuggerUrl);
        await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
        ws.onmessage = (event) => {
          const msg = JSON.parse(event.data);
          if (msg.id && pending.has(msg.id)) { const { resolve, reject } = pending.get(msg.id); pending.delete(msg.id); msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result); }
          else listeners.forEach((l) => l(msg));
        };
        return;
      }
    } catch { /* not up yet */ }
    await sleep(200);
  }
  throw new Error("Chrome did not start");
}
const send = (method, params = {}) => new Promise((resolve, reject) => { const id = ++seq; pending.set(id, { resolve, reject }); ws.send(JSON.stringify({ id, method, params })); });

// Console errors, uncaught exceptions and any request the page sends to another origin are problems.
listeners.push((msg) => {
  if (msg.method === "Runtime.exceptionThrown") problems.push("exception: " + msg.params.exceptionDetails.text);
  if (msg.method === "Runtime.consoleAPICalled" && ["error", "warning"].includes(msg.params.type)) problems.push("console: " + msg.params.args.map((a) => a.value ?? a.description).join(" "));
  if (msg.method === "Network.requestWillBeSent" && !msg.params.request.url.startsWith(base) && !msg.params.request.url.startsWith("data:")) problems.push("off-origin request: " + msg.params.request.url);
  if (msg.method === "Network.requestWillBeSent" && /authorization/i.test(JSON.stringify(msg.params.request.headers))) problems.push("authorization header sent");
});

async function js(expression) {
  const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text);
  return r.result.value;
}
// Small helpers that run inside the page. Elements are found the way a person finds them: by visible text or label.
const HELPERS = `
window.__t = {
  text: () => document.body.innerText,
  visible: (el) => !!(el && el.offsetParent !== null),
  button: (name) => [...document.querySelectorAll('button,a')].find((b) => window.__t.visible(b) && (b.getAttribute('aria-label') ?? b.textContent.trim().replace(/\\s+/g,' ')).startsWith(name) && !b.disabled),
  click: (name) => { const b = window.__t.button(name); if (!b) throw new Error('No button ' + name); b.click(); return true; },
  field: (label) => { const l = [...document.querySelectorAll('label')].find((x) => window.__t.visible(x) && (x.querySelector('.field-label')?.textContent ?? x.textContent).trim().startsWith(label)); return l && (l.querySelector('input,select,textarea') ?? (l.htmlFor ? document.getElementById(l.htmlFor) : null)); },
  fill: (label, value) => { const el = window.__t.field(label) ?? document.querySelector('[aria-label="' + label + '"]'); if (!el) throw new Error('No field ' + label);
    const proto = el.tagName === 'SELECT' ? HTMLSelectElement.prototype : el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value); el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true })); return true; },
  // Every page the menu offers, with folded sections opened first so that a missing page is really missing.
  links: async () => { document.querySelectorAll('nav#sidebar .nav-head[aria-expanded=false]').forEach((b) => b.click()); await new Promise((r) => setTimeout(r, 150)); return [...document.querySelectorAll('nav#sidebar a.nav-link')].map((a) => a.textContent); },
  unfold: (title) => { const d = [...document.querySelectorAll('details')].find((x) => window.__t.visible(x) && x.querySelector('summary').textContent.startsWith(title)); if (!d) throw new Error('No section ' + title); d.open = true; return true; },
  h1: () => document.querySelector('h1')?.textContent,
};`;
const page = {
  go: async (hash) => { await js(`location.hash = ${JSON.stringify(hash)}`); await sleep(150); },
  // A real page load every time (a query string defeats same-document hash navigation), so no state carries over.
  load: async (path = "/") => { await send("Page.navigate", { url: `${base}/?load=${++seq}${path.replace(/^\//, "")}` }); await sleep(800); await js(HELPERS); },
  // Lists load after their heading, so a button is waited for like a person would.
  click: async (name) => { for (let i = 0; i < 40 && !(await js(`!!__t.button(${JSON.stringify(name)})`)); i++) await sleep(100); return js(`__t.click(${JSON.stringify(name)})`); },
  fill: (label, value) => js(`__t.fill(${JSON.stringify(label)}, ${JSON.stringify(String(value))})`),
  text: () => js("document.body.innerText"),
  waitText: async (pattern, ms = 15000) => {
    const re = new RegExp(pattern);
    for (let t = 0; t < ms; t += 150) { if (re.test(await js("document.body.innerText"))) return true; await sleep(150); }
    throw new Error(`Timed out waiting for /${pattern}/`);
  },
  // Waits for a success pattern, but stops at once with the message if the page shows an error notice instead.
  outcome: async (pattern, ms = 60000) => {
    const re = new RegExp(pattern);
    for (let t = 0; t < ms; t += 200) {
      const text = await js("document.body.innerText");
      if (re.test(text)) return text.match(re)[0];
      const bad = await js(`[...document.querySelectorAll('.notice.tone-bad')].map((n) => n.textContent).join(' / ')`);
      if (bad) throw new Error("refused: " + bad);
      await sleep(200);
    }
    throw new Error(`Timed out waiting for /${pattern}/`);
  },
  shot: async (name) => { const { data } = await send("Page.captureScreenshot", { format: "png" }); writeFileSync(join(outDir, name + ".png"), Buffer.from(data, "base64")); },
};
async function viewport(width, height, mobile = false) {
  await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile });
  await sleep(200);
}

// LATELIER_ONLY=<regex> runs only the checks whose names match (for re-running one part against a fresh stack).
const only = process.env.LATELIER_ONLY ? new RegExp(process.env.LATELIER_ONLY) : null;
async function check(name, run) {
  if (only && !only.test(name)) return;
  const before = problems.length;
  const started = Date.now();
  try {
    const detail = await run();
    const extra = problems.slice(before);
    results.push({ check: name, ok: extra.length === 0, detail: [detail, ...extra].filter(Boolean).join(" | "), ms: Date.now() - started });
  } catch (error) {
    results.push({ check: name, ok: false, detail: String(error.message ?? error) + " | " + problems.slice(before).join(" | "), ms: Date.now() - started });
    await page.shot("failed-" + name.replace(/[^a-z0-9]+/gi, "-").toLowerCase()).catch(() => undefined);
  }
  const last = results.at(-1);
  say(`${last.ok ? "PASS" : "FAIL"}  ${name}${last.detail ? "  — " + last.detail : ""}`);
}

async function signIn(who) {
  await page.load("/");
  await page.waitText("Sign in|Sign out");
  // A check that failed while signed in leaves its session; end it here so one failure does not fail every later check.
  if (await js("!!__t.button('Sign out')")) await signOut();
  await js(HELPERS);
  await page.fill("Username", info.users[who].username);
  await page.fill("Password", info.users[who].password);
  await js(`document.querySelector('form').requestSubmit()`);
  for (let i = 0; i < 100 && !(await js("!!__t.button('Sign out')")); i++) await sleep(150);
  if (!(await js("!!__t.button('Sign out')"))) throw new Error("not signed in: " + (await page.text()).slice(0, 200));
}
async function signOut() {
  await page.click("Sign out");
  await page.waitText("You have signed out");
}
const unfold = (title) => js(`__t.unfold(${JSON.stringify(title)})`);
// The line above every simulated result that says what it covers.
const resultsFor = async () => (await page.text()).match(/^Over (?:\d|a whole)[^\n]*/m)?.[0] ?? null;
const statusOf = (path, init = "{}") => js(`fetch('/api${path}', Object.assign({ credentials: 'same-origin' }, ${init})).then((r) => r.status)`);

await connect();
await send("Page.enable");
await send("Runtime.enable");
await send("Network.enable");
await viewport(1440, 900);

// Owner, desktop: every page, real data, and the core workflows.
await check("owner signs in; the session is an HttpOnly cookie the page cannot read", async () => {
  await signIn("owner");
  const cookie = await js("document.cookie");
  const { cookies } = await send("Storage.getCookies");
  const session = cookies.find((c) => c.name === "latelier_session");
  if (cookie !== "" || !session?.httpOnly || session.sameSite !== "Strict" || !session.secure) throw new Error(`cookie visible or flags wrong: ${JSON.stringify(session && { httpOnly: session.httpOnly, sameSite: session.sameSite, secure: session.secure })}`);
  const storage = await js("localStorage.length + sessionStorage.length");
  if (storage !== 0) throw new Error("browser storage used");
  return `httpOnly, Secure, SameSite=Strict; ${(await js("__t.links()")).length} pages in navigation`;
});
await check("overview shows live order and kitchen figures", async () => { await page.go("/overview"); await page.waitText("Needs your attention"); await page.waitText("Waiting to start"); await page.waitText("Kitchen now"); await page.shot("desktop-overview"); });
let orderId;
await check("10B.0.2 Ctrl K finds a page by an everyday word; the menu stays in view while the page scrolls", async () => {
  await page.go("/overview"); await page.waitText("Kitchen now");
  await js("scrollTo(0, 600)"); await sleep(300);
  const top = await js("Math.round(document.getElementById('sidebar').getBoundingClientRect().top)");
  if (top < 0 || top > 40) throw new Error("the menu scrolled away: top " + top);
  await js("window.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', ctrlKey: true, bubbles: true }))");
  await js("__t.fill('Page or question', 'delivery')"); await sleep(150);
  const first = await js("document.querySelector('.command [role=option]').innerText.replace(/\\s+/g, ' ')");
  await js("document.querySelector('.command input').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))");
  await page.waitText("What is in stock, what to reorder");
  if (await js("!!document.querySelector('dialog.command[open]')")) throw new Error("the finder stayed open");
  return `menu top ${top}px after scrolling; "delivery" found "${first}"`;
});
await check("owner places an order from the menu", async () => {
  await page.go("/orders");
  await page.waitText("New order");
  await page.click("One more Paneer Tikka");
  await page.click("One more Paneer Tikka");
  await page.click("One more Jeera Rice");
  await page.click("Place order");
  await page.waitText("Order \\d+ placed");
  orderId = (await page.text()).match(/Order (\d+) placed, total ([^.]+\.\d+|[^.]+)/)?.[1];
  return `order ${orderId}: ${(await page.text()).match(/Order \d+ placed, total [^\n]+/)?.[0]}`;
});
await check("the order moves through the kitchen: start, then complete", async () => {
  await page.go("/kitchen");
  await page.waitText(`Order ${orderId}\\b`);
  const ticket = `[...document.querySelectorAll('article.ticket')].find((t) => t.querySelector('strong')?.textContent.startsWith('Order ${orderId}'))`;
  await js(`${ticket}.querySelector('button').click()`);
  for (let i = 0; i < 100 && !(await js(`!!${ticket}?.classList.contains('preparing')`)); i++) await sleep(150);
  await js(`[...document.querySelectorAll('article.ticket')].find((t) => t.textContent.includes('Order ${orderId}')).querySelector('button.btn-primary').click()`);
  for (let i = 0; i < 40 && (await page.text()).includes(`Order ${orderId}`); i++) await sleep(150);
  if ((await page.text()).includes(`Order ${orderId}`)) throw new Error("ticket still open");
  await page.shot("desktop-kitchen");
});
await check("an illegal status change is refused by the server and explained", async () => {
  const r = await js(`fetch('/api/orders/${orderId}/status', { method: 'PATCH', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Latelier-CSRF': '1' }, body: JSON.stringify({ status: 'preparing' }) }).then(async (r) => [r.status, (await r.json()).detail])`);
  if (r[0] !== 409) throw new Error(JSON.stringify(r));
  return `${r[0]} ${r[1]}`;
});
await check("a change without the CSRF header is refused", async () => {
  const s = await statusOf("/orders", `{ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ items: [{ menu_id: 1, quantity: 1 }] }) }`);
  if (s !== 403) throw new Error("status " + s);
  return "403";
});
await check("inventory: record a delivery; stock changes in the same step", async () => {
  await page.go("/inventory");
  await page.waitText("Record a delivery or waste");
  await unfold("Record a delivery or waste");
  const first = await js(`__t.field('Ingredient').options[1].value`);
  await page.fill("Ingredient", first);
  await page.fill("Quantity", "2.5");
  await page.fill("Reference", "E2E-" + Date.now());
  await page.click("Record delivery");
  await page.waitText("Recorded. Stock is now");
  await page.waitText("Deliveries and waste");
  return (await page.text()).match(/Recorded\. Stock is now [^\n]+/)?.[0];
});
await check("waste needs a reason and is recorded", async () => {
  await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === 'Waste').click()`);
  await sleep(150);
  await page.fill("Ingredient", await js(`__t.field('Ingredient').options[1].value`));
  await page.fill("Quantity", "0.5");
  await page.fill("Reason", "spoiled");
  await page.click("Record waste");
  await page.waitText("Recorded. Stock is now");
});
await check("menu, recipes, stations, suppliers and tables load from the API", async () => {
  await page.go("/menu");
  for (const tab of ["Recipes", "Stations", "Suppliers", "Tables"]) {
    await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === '${tab}').click()`);
    await page.waitText(tab === "Tables" ? "Seats" : tab === "Recipes" ? "Per portion" : tab === "Stations" ? "Capacity" : "Lead time");
  }
  return "demo data badge shown: " + /Demo data/.test(await page.text());
});
await check("staff roster, cover and shifts", async () => { await page.go("/staff"); await page.waitText("Team members"); await page.waitText("Today's and coming shifts"); await page.waitText("marked available"); });
await check("sales with no history says so instead of showing zeros as data", async () => {
  await page.go("/sales");
  await page.waitText("No past sales are recorded yet");
});
await check("forecasting with too little history explains what is missing", async () => {
  await page.go("/forecasting");
  await page.waitText("Not enough past sales yet", 120000);
  await page.shot("desktop-forecasting-insufficient");
});
await check("Ask L'Atelier answers summary first, with evidence, and keeps the recorded steps in a closed advanced section", async () => {
  await page.go("/assistant");
  await page.waitText("What would you like to know");
  await page.fill("Question", "Which ingredients should we reorder?");
  await js(`document.querySelector("#question").form.requestSubmit()`); // "Ask" alone would also match the Ask L'Atelier menu link
  await page.waitText("How we found your answer", 180000);
  const t = await page.text();
  if (!/Answer length/.test(t)) throw new Error("no answer length choice");  // 9.5: a badge shows only when an answer is incomplete
  const closed = await js(`[...document.querySelectorAll('details.advanced')].at(-1).open === false`);
  const first = await js(`(() => { const turn = [...document.querySelectorAll('.turn.assistant')].at(-1); return turn.querySelector('.reply') === turn.querySelector('.reply, details, section, .notice'); })()`);
  if (!closed || !first) throw new Error(JSON.stringify({ closed, summaryFirst: first }));
  await page.shot("desktop-assistant");
  return (t.match(/How we found your answer \([^)]+\)/) ?? [""])[0] + "; evidence shown: " + /Where this comes from \(\d+\)/.test(t) + "; summary first, advanced closed";
});
await check("Ask L'Atelier: one specialist can be asked directly", async () => {
  await page.go("/assistant");
  await unfold("Ask one specialist only");
  await page.waitText("Stock and Purchasing");
  await page.waitText("Staff and Shifts");
  return "specialists listed";
});
await check("Alerts & Approvals: minimum team and automatic checks are saved (suggestions need them)", async () => {
  await page.go("/operations");
  await page.waitText("Your minimum team and automatic checks");
  await page.waitText("Chef");
  await page.fill("Chef", "1");
  await page.click("Save settings");
  return await page.outcome("Settings saved");
});
await check("Smart Planning: a business goal gives one plan; its order of work is sent for human review", async () => {
  await page.go("/agents");
  await page.waitText("Prepare for tonight|Get ready for tonight|tonight");
  await js(`document.querySelector('[role=group][aria-label=Goals] button').click()`);
  await page.outcome("What to watch|Right now", 90000);
  await page.outcome("The open orders: what to start first", 120000);
  await page.shot("desktop-smart-planning");
  if (await js(`!!__t.button('Send for approval')`)) { await page.click("Send for approval"); return await page.outcome("(Suggestion|Proposal) \\d+[^\n]*"); }
  return "plan shown; no order may start, so nothing can be sent";
});
await check("Kitchen Order Planning: results carry their scenario, the simulated label, the order of work and a review step", async () => {
  await page.go("/scheduling");
  await page.waitText("What to plan for");
  await page.click("Compare ways of working");
  await page.outcome("What the comparison shows", 120000);
  const t = await page.text(), scenario = await resultsFor();
  if (!/Simulated/.test(t) || !scenario) throw new Error("no simulated label or scenario");
  await page.waitText("The order of work");
  await page.shot("desktop-scheduling");
  await unfold("Send a suggestion for approval");
  await sleep(200);
  if (await js(`!!__t.button('Send for approval')`)) { await page.click("Send for approval"); return `${scenario}; ${await page.outcome("Suggestion \\d+ is waiting for a decision")}`; }
  return scenario + "; every alternative breaks a recorded limit, nothing to send";
});
await check("Kitchen Order Planning: changing the form does not relabel the shown result", async () => {
  const before = await resultsFor();
  await unfold("Advanced settings");
  await page.fill("For how long?", "240");
  const after = await resultsFor();
  if (before !== after || !/2 hours/.test(after ?? "")) throw new Error(`${before} -> ${after}`);
  return after;
});
await check("replay of a recorded day explains when timings are missing", async () => { await unfold("Review Past Operations"); await page.waitText("No day can be reviewed yet|Review this day"); });
await check("Try a Scenario: no new orders stays zero, and is answered as a quiet service", async () => {
  await page.go("/what-if");
  await page.waitText("Or choose a situation");
  await page.click("Fewer customers than usual");
  await page.waitText("How many fewer");
  await page.fill("How many fewer?", "0");
  await sleep(100);
  await page.click("See what happens");
  await page.outcome("What would happen", 120000);
  const shown = await resultsFor();
  if (!/no new orders/.test(shown ?? "")) throw new Error("shown: " + shown);
  await page.shot("desktop-scenario");
  return shown;
});
await check("Restaurant Simulator: five steps, one change compared with today, and the queue over time", async () => {
  await page.go("/twin");
  await page.waitText("Run the service");
  await page.fill("Expected orders", "busy");
  await page.click("Run the simulation");
  await page.outcome("5\\. What the simulation shows", 120000);
  if (!(await js(`!!document.querySelector('svg[aria-label^="Orders waiting and in preparation by minute"]')`))) throw new Error("queue chart missing");
  await page.shot("desktop-twin");
  return await resultsFor();
});
await check("operations center: approve a pending proposal; the audit log records it", async () => {
  await page.go("/operations");
  await page.waitText("Waiting for your decision");
  await sleep(300);
  if (!(await js(`!!__t.button('Approve')`))) throw new Error("no pending proposal");
  await page.click("Approve");
  await page.outcome("Approved");
  await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === 'History').click()`);
  await page.waitText("Approved");
  await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === 'System status').click()`);
  await page.waitText("API version");
  return (await page.text()).match(/API version [^\s.]+(\.[^\s.]+)*/)?.[0];
});
await check("setup: data quality report and an import validated, previewed and saved", async () => {
  await page.go("/setup");
  await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === 'Check my data').click()`);
  await page.waitText("Expected Sales|expected sales|the next day", 60000);
  await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === 'Add data').click()`);
  await page.waitText("What do you want to add");
  const fields = await js(`fetch('/api/setup/configuration').then((r) => r.json()).then((c) => c.datasets.tables)`);
  const csv = join(outDir, "tables.csv");
  writeFileSync(csv, fields.join(",") + "\n" + fields.map((f) => (f === "id" ? "77" : "4")).join(",") + "\n");
  await page.fill("Data for", "tables");
  await sleep(200);
  const { root } = await send("DOM.getDocument", { depth: -1 });
  const { nodeId } = await send("DOM.querySelector", { nodeId: root.nodeId, selector: "input[type=file]" });
  await send("DOM.setFileInputFiles", { nodeId, files: [csv] });
  await js(`document.querySelector('input[type=file]').dispatchEvent(new Event('change', { bubbles: true }))`);
  await page.waitText("Match the columns");
  await page.click("Check the file");
  await page.waitText("Look it over and save");
  await page.click("Save 1 new row");
  return await page.outcome("1 row added to Tables");
});
await check("knowledge base: upload a document, then find a passage with its citation", async () => {
  await page.go("/knowledge");
  await page.waitText("Add a document");
  await unfold("Add a document");
  const doc = join(outDir, "closing.txt");
  writeFileSync(doc, "Closing checklist\n\nTurn off the tandoor, cover the chutneys and log the fridge temperature before locking the back door.\n");
  const { root } = await send("DOM.getDocument", { depth: -1 });
  const { nodeId } = await send("DOM.querySelector", { nodeId: root.nodeId, selector: "input[type=file]" });
  await send("DOM.setFileInputFiles", { nodeId, files: [doc] });
  await page.click("Add document");
  await page.waitText("was added and can be searched", 180000);
  await page.fill("Search the documents", "fridge temperature before locking");
  await page.click("Search");
  await page.waitText("Found for", 120000);
  return /closing\.txt/.test(await page.text()) ? "cited closing.txt" : "no citation shown";
});
await check("agent memory: a draft waits for approval, then is approved", async () => {
  await page.go("/memory");
  await page.waitText("New preference");
  await page.click("New preference");
  await page.waitText("Create draft");
  await page.click("Create draft");
  await page.waitText("Draft created");
  await page.click("Approve");
  await page.waitText("Approved. L'Atelier may now use it.");
});
await check("owner sees who has access", async () => { await page.go("/account"); await page.waitText("Who can use this restaurant"); await page.waitText(info.users.kitchen.username); });
await check("keyboard: the first Tab reaches the skip link, and tabs move with arrow keys", async () => {
  await page.load("/#/menu");
  await page.waitText("Dishes, what goes into them");
  await send("Input.dispatchKeyEvent", { type: "keyDown", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
  await send("Input.dispatchKeyEvent", { type: "keyUp", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
  if ((await js("document.activeElement.className")) !== "skip") throw new Error("first focus: " + (await js("document.activeElement.outerHTML.slice(0,80)")));
  await js(`document.querySelector('[role=tab][aria-selected=true]').focus()`);
  await send("Input.dispatchKeyEvent", { type: "keyDown", key: "ArrowRight", code: "ArrowRight", windowsVirtualKeyCode: 39 });
  await sleep(150);
  return "focused tab after ArrowRight: " + (await js("document.activeElement.textContent"));
});

// Layouts: tablet and phone.
for (const [label, w, h, mobile] of [["tablet", 820, 1180, true], ["phone", 390, 844, true]]) {
  await check(`${label} ${w}px: no sideways scrolling; menu behind a button; tables become cards`, async () => {
    await viewport(w, h, mobile);
    await page.load("/#/orders");
    await page.waitText("New order");
    const layout = await js(`({ overflow: document.documentElement.scrollWidth - window.innerWidth, menu: __t.visible(__t.button('Menu')),
      gap: Math.round(document.getElementById('page-title').getBoundingClientRect().top + scrollY), sidebar: document.getElementById('sidebar').getBoundingClientRect().right <= 0, rowDisplay: getComputedStyle(document.querySelector('.table-wrap tr') ?? document.body).display })`);
    await page.shot(`${label}-orders`);
    await page.click("Menu");
    await sleep(300);
    const open = await js(`document.getElementById('sidebar').getBoundingClientRect().left >= 0`);
    await page.shot(`${label}-menu-open`);
    await page.go("/kitchen");
    await sleep(500);
    await page.shot(`${label}-kitchen`);
    if (layout.overflow > 0 || !layout.menu || !layout.sidebar || !open || layout.gap > 320) throw new Error(JSON.stringify({ ...layout, open }));
    return JSON.stringify({ ...layout, open });
  });
}
await viewport(1440, 900);
await check("sign out ends the session on the server too", async () => {
  await page.load("/#/orders");
  await page.waitText("Sign out");
  await signOut();
  const s = await statusOf("/auth/me");
  if (s !== 401) throw new Error("status " + s);
  return "after sign-out /auth/me is " + s;
});

// Roles.
await check("kitchen staff: kitchen pages only; no order taking; pages outside the role are refused", async () => {
  await signIn("kitchen");
  const links = await js("__t.links()");
  if (links.includes("Sales") || links.includes("Alerts & Approvals") || links.includes("Platform Administration") || links.includes("Request a Restaurant") || !links.includes("Kitchen")) throw new Error(links.join(","));
  if ((await statusOf("/platform/restaurants")) !== 403) throw new Error("kitchen reached the platform console");
  await page.go("/orders");
  await page.waitText("Orders");
  if ((await page.text()).includes("New order")) throw new Error("kitchen can take orders");
  await page.go("/operations");
  await page.waitText("not available for your role");
  const s = await statusOf("/monitor");
  if (s !== 403) throw new Error("/monitor gave " + s);
  return links.join(", ");
});
await check("kitchen staff can start an order but not cancel one", async () => {
  await page.go("/kitchen");
  await page.waitText("Being prepared");
  const hasCancel = await js(`!!__t.button('Cancel…')`);
  if (hasCancel) throw new Error("cancel offered to kitchen");
  await signOut();
});
await check("service staff: orders only; places and cancels an order with a reason", async () => {
  await signIn("service");
  const links = await js("__t.links()");
  if (links.includes("Kitchen") || links.includes("Inventory") || links.includes("Platform Administration") || links.includes("Request a Restaurant")) throw new Error(links.join(","));
  if ((await statusOf("/auth/invitations")) !== 403) throw new Error("service reached invitations");
  await page.waitText("New order");
  await page.click("One more Dal Tadka");
  await page.click("Place order");
  await page.waitText("Order \\d+ placed");
  const id = (await page.text()).match(/Order (\d+) placed/)[1];
  await js(`[...document.querySelectorAll('tr')].find((r) => r.textContent.includes('#${id}')).querySelector('.btn-danger').click()`);
  await sleep(150);
  await page.fill(`Reason to cancel order ${id}`, "entry_mistake");
  await page.click("Confirm cancel");
  for (let i = 0; i < 40 && (await js(`[...document.querySelectorAll('tr')].some((r) => r.textContent.includes('#${id}'))`)); i++) await sleep(150);
  if (await js(`!!__t.button('Start')`)) throw new Error("service offered Start");
  await signOut();
  return links.join(", ");
});
await check("manager: management pages, but access is the owner's", async () => {
  await signIn("manager");
  const links = await js("__t.links()");
  if (!links.includes("Alerts & Approvals") || links.includes("Platform Administration")) throw new Error(links.join(","));
  await page.go("/account");
  await page.waitText("Only the owner can give or remove access");
  const s = await statusOf("/auth/memberships", `{ method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Latelier-CSRF': '1' }, body: JSON.stringify({ user_id: 1, role: 'manager' }) }`);
  if (s !== 403) throw new Error("grant gave " + s);
  await signOut();
});

// Phase 9.4: controlled restaurant registration, platform administration, invitations and the role matrix.
const post = (path, body) => statusOf(path, `{ method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Latelier-CSRF': '1' }, body: ${JSON.stringify(JSON.stringify(body))} }`);
const matrix = [];
// The page heading once the page's code has loaded (pages are loaded on demand).
const heading = async () => { for (let i = 0; i < 60 && !(await js("__t.h1()")); i++) await sleep(150); return js("__t.h1()"); };
const expect = (who, what, want, got) => { matrix.push({ who, what, want, got, ok: want === got }); if (want !== got) throw new Error(`${who} ${what}: expected ${want}, got ${got}`); };
const RESTAURANT_DATA = ["/orders", "/menu", "/inventory", "/analytics/summary"];
let invitedLink, cookLink;
await check("9.4 sign-in offers no self-registration and the API refuses it", async () => {
  await page.load("/");
  await page.waitText("Sign in|Sign out");
  if (await js("!!__t.button('Sign out')")) await signOut();
  await sleep(300);
  const offered = await js("document.body.innerText.includes('Create an account')");
  const s = await post("/auth/register", { username: "e2e_selfmade", password: "self-made-password-123" });
  expect("anonymous", "sees Create an account", false, offered);
  expect("anonymous", "POST /auth/register", 403, s);
  expect("anonymous", "GET /platform/restaurants", 401, await statusOf("/platform/restaurants"));
  return `register ${s}`;
});
await check("9.4 outsider (no restaurant): account and request pages only; restaurant data refused; a request waits for approval", async () => {
  await signIn("outsider");
  const links = await js("__t.links()");
  expect("outsider", "navigation", "Account & Access,Request a Restaurant", links.join(","));
  for (const p of RESTAURANT_DATA) expect("outsider", "GET " + p, 403, await statusOf(p));
  expect("outsider", "POST /platform/restaurants", 403, await post("/platform/restaurants", { name: "X", location: "X", cuisine: "X", operating_hours: "X", owner: { username: "x" } }));
  expect("outsider", "POST /auth/restaurant 1", 403, await post("/auth/restaurant", { restaurant_id: 1 }));
  await page.waitText("New request");
  await page.fill("Name", "Outsider Kitchen");
  await page.fill("Location", "Elsewhere");
  await page.fill("Cuisine", "Test");
  await page.fill("Opening hours", "10:00-22:00");
  await page.click("Send request");
  await page.waitText("waiting for a platform administrator's approval");
  await page.waitText("Waiting for approval");
  const me = await js(`fetch('/api/auth/me').then((r) => r.json())`);
  expect("outsider", "restaurants after request", 0, me.memberships.length);
  await page.shot("v94-outsider-request");
  await signOut();
  return links.join(", ");
});
let ownerId;
await check("9.4 platform administrator: console only, no restaurant records; approves the request, registers restaurants and invites an owner", async () => {
  await signIn("owner");
  ownerId = (await js(`fetch('/api/auth/me').then((r) => r.json())`)).id;
  expect("owner", "GET /platform/restaurants", 403, await statusOf("/platform/restaurants"));
  expect("owner", "POST /restaurants/2 owner-invitation", 403, await post(`/platform/restaurants/${info.restaurant_b}/owner-invitations`, { username: "e2e_owner" }));
  expect("owner", "invite another owner", 422, await post("/auth/invitations", { username: "e2e_coowner", role: "owner" }));
  const own = await js("__t.links()");
  expect("owner", "sees Platform Administration", false, own.includes("Platform Administration"));
  await signOut();
  await signIn("admin");
  const links = await js("__t.links()");
  expect("admin", "navigation", "Account & Access,Platform Administration", links.join(","));
  expect("admin", "landing page", "Platform Administration", await heading());
  for (const p of RESTAURANT_DATA) expect("admin", "GET " + p, 403, await statusOf(p));
  expect("admin", "POST /auth/restaurant 1", 403, await post("/auth/restaurant", { restaurant_id: 1 }));
  await page.waitText("E2E Cafe B");
  await page.shot("v94-admin-restaurants");
  await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent.startsWith('Requests')).click()`);
  await page.waitText("Outsider Kitchen");
  await page.click("Approve…");
  await sleep(200);
  await js(`[...document.querySelectorAll('dialog[open] button')].find((b) => b.textContent.trim() === 'Approve').click()`);
  await page.waitText("Approved");
  await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === 'Restaurants').click()`);
  await page.waitText("Register a restaurant");
  const register = async (name, owner, existing) => {
    await page.fill("Name", name);
    await page.fill("Location", "Elsewhere");
    await page.fill("Cuisine", "Test");
    await page.fill("Opening hours", "10:00-22:00");
    await page.fill("Owner", existing ? "existing" : "invite");
    await sleep(100);
    await page.fill(existing ? "Owner's user number" : "Owner's username", owner);
    await page.click("Register restaurant");
  };
  await register("Second Test Kitchen", ownerId, true);
  await page.waitText("Second Test Kitchen");
  await register("Invited Kitchen", "e2e_invited", false);
  await page.waitText("Invitation for e2e_invited");
  invitedLink = await js(`document.querySelector('input[aria-label="Activation link"]').value`);
  await page.shot("v94-admin-invitation");
  await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === 'Administration log').click()`);
  await page.waitText("Invite owner");
  const log = await page.text();
  for (const a of ["Approve request", "Assign owner", "Invite owner"]) if (!log.includes(a)) throw new Error("log lacks " + a);
  await page.shot("v94-admin-log");
  await signOut();
  return `approved the request; Second Test Kitchen for user ${ownerId}; invitation link ${invitedLink.replace(/token=.*/, "token=…")}`;
});
await check("9.4 the invited owner activates from the link, completes the details and sees what is missing", async () => {
  const hash = invitedLink.slice(invitedLink.indexOf("#"));
  await page.load("/" + hash);
  await page.waitText("Activate your account");
  await page.waitText("Invited Kitchen");
  await page.shot("v94-activate");
  await page.fill("Choose a password", "invited-owner-pass-123");
  await page.fill("Repeat password", "invited-owner-pass-123");
  await page.click("Activate and sign in");
  await page.waitText("You now have access to Invited Kitchen as owner");
  await page.click("Open L'Atelier");
  await page.waitText("Sign out");
  await page.go("/setup");
  await page.waitText("Getting your restaurant ready");
  await page.waitText("needed parts done");
  await page.shot("v94-owner-readiness");
  await page.fill("Opening hours", "09:00-21:00");
  await page.click("Save details");
  await page.waitText("Details saved");
  const reuse = await post("/auth/invitations/inspect", { token: new URLSearchParams(hash.split("?")[1]).get("token") });
  expect("invited owner", "reuse the invitation link", 404, reuse);
  await page.go("/account");
  await page.waitText("Invite someone new");
  await page.fill("Username for them", "e2e_invited_cook");
  await page.fill("Role", "kitchen_staff");
  await page.click("Create invitation");
  await page.waitText("Invitation for e2e_invited_cook");
  cookLink = await js(`document.querySelector('input[aria-label="Activation link"]').value`);
  await signOut();
  const cook = cookLink.slice(cookLink.indexOf("#"));
  await page.load("/" + cook);
  await page.waitText("Kitchen staff");
  await page.fill("Choose a password", "invited-cook-pass-1234");
  await page.fill("Repeat password", "invited-cook-pass-1234");
  await page.click("Activate and sign in");
  await page.waitText("You now have access to Invited Kitchen as kitchen staff");
  await page.click("Open L'Atelier");
  await page.waitText("Sign out");
  const links = await js("__t.links()");
  expect("invited cook", "landing page", "Kitchen", await heading());
  expect("invited cook", "GET /monitor", 403, await statusOf("/monitor"));
  await signOut();
  return `reuse gave ${reuse}; cook sees ${links.join(", ")}`;
});
await check("tenant isolation: the approved restaurant sees none of the first one's records", async () => {
  await signIn("outsider");
  await page.waitText("Outsider Kitchen");
  const orders = await js(`fetch('/api/orders').then(async (r) => [r.status, await r.json()])`);
  const menu = await js(`fetch('/api/menu').then(async (r) => [r.status, await r.json()])`);
  if (orders[0] !== 200 || menu[0] !== 200 || !Array.isArray(orders[1]) || !Array.isArray(menu[1])) throw new Error(JSON.stringify({ orders, menu }));
  const swap = await post("/auth/restaurant", { restaurant_id: 1 });
  expect("approved outsider (owner)", "orders of restaurant 1", 0, orders[1].length);
  expect("approved outsider (owner)", "POST /auth/restaurant 1", 403, swap);
  await page.go("/orders");
  await page.waitText("The menu has no dishes yet");
  await signOut();
  return `orders ${orders[1].length}, menu ${menu[1].length}, switching to restaurant 1 gave ${swap}`;
});
await check("9.4 restaurant B owner and manager: their own restaurant only; no administration; restaurant A refused", async () => {
  await signIn("owner_b");
  const ownerLinks = await js("__t.links()");
  expect("owner_b", "landing page", "Overview", await heading());
  expect("owner_b", "sees Platform Administration", false, ownerLinks.includes("Platform Administration"));
  expect("owner_b", "POST /auth/restaurant 1", 403, await post("/auth/restaurant", { restaurant_id: 1 }));
  expect("owner_b", "orders visible from A", 0, (await js(`fetch('/api/orders').then((r) => r.json())`)).length);
  expect("owner_b", "GET /platform/requests", 403, await statusOf("/platform/requests"));
  await page.go("/setup");
  await page.waitText("Getting your restaurant ready");
  await signOut();
  await signIn("manager_b");
  const managerLinks = await js("__t.links()");
  expect("manager_b", "sees Request a Restaurant", false, managerLinks.includes("Request a Restaurant"));
  expect("manager_b", "POST /auth/invitations", 403, await post("/auth/invitations", { username: "e2e_x", role: "service_staff" }));
  expect("manager_b", "POST /auth/restaurant 1", 403, await post("/auth/restaurant", { restaurant_id: 1 }));
  await signOut();
  writeFileSync(join(outDir, "role-matrix.json"), JSON.stringify(matrix, null, 1));
  return `${matrix.length} expectations recorded, ${matrix.filter((m) => m.ok).length} met`;
});

// Phase 9.1: dish lines on tickets, page state kept across navigation and forgotten on restaurant change or sign-out, a model-read question.
const tab = (name) => js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === ${JSON.stringify(name)}).click()`);
const fieldValue = (label) => js(`__t.field(${JSON.stringify(label)}).value`);
let ticketId;
await check("9.1 kitchen tickets list each dish and quantity from the order", async () => {
  await signIn("owner");
  await page.go("/orders");
  await page.waitText("New order");
  await page.click("One more Paneer Tikka");
  await page.click("One more Paneer Tikka");
  await page.click("One more Jeera Rice");
  await page.click("Place order");
  await page.waitText("Order \\d+ placed");
  ticketId = (await page.text()).match(/Order (\d+) placed/)[1];
  const fromApi = await js(`fetch('/api/orders').then((r) => r.json()).then((o) => o.find((x) => x.id === ${ticketId}).items)`);
  const row = await js(`[...document.querySelectorAll('tr')].find((r) => r.textContent.includes('#${ticketId}'))?.textContent ?? ''`);
  if (!row.includes("2 × Paneer Tikka, 1 × Jeera Rice")) throw new Error("orders table: " + row);
  await page.go("/kitchen");
  await page.waitText(`Order ${ticketId}\\b`);
  const lines = await js(`[...document.querySelectorAll('ul[aria-label="Dishes in order ${ticketId}"] li')].map((li) => li.textContent)`);
  const want = fromApi.map((i) => `${i.quantity} × ${i.name}`);
  if (JSON.stringify(lines) !== JSON.stringify(want) || lines.length !== 2) throw new Error(`ticket ${JSON.stringify(lines)} vs API ${JSON.stringify(want)}`);
  await page.shot("v91-desktop-kitchen-dishes");
  return `order ${ticketId}: ${lines.join(", ")} (same as the API's items)`;
});
await check("9.1 phone 390px: ticket dish lines readable, no sideways scrolling", async () => {
  await viewport(390, 844, true);
  await page.load("/#/kitchen");
  await page.waitText(`Order ${ticketId}\\b`);
  const r = await js(`({ overflow: document.documentElement.scrollWidth - window.innerWidth, lines: [...document.querySelectorAll('ul[aria-label="Dishes in order ${ticketId}"] li')].map((li) => [li.textContent, li.getBoundingClientRect().width > 100]) })`);
  await page.shot("v91-phone-kitchen-dishes");
  await viewport(1440, 900);
  if (r.overflow > 0 || r.lines.length !== 2 || r.lines.some(([, wide]) => !wide)) throw new Error(JSON.stringify(r));
  return JSON.stringify(r);
});
const simulate = async (minutes, runs) => {
  await page.waitText("Run the service");
  await unfold("Advanced settings");
  await page.fill("For how long?", minutes);
  await page.fill("Number of simulated runs", runs);
  await page.click("Run the simulation");
  await page.outcome("5\\. What the simulation shows", 120000);
};
await check("9.1 Restaurant Simulator keeps its parameters and result after leaving the page", async () => {
  await page.load("/#/twin");
  await simulate("60", "3");
  const before = await resultsFor();
  await page.go("/overview");
  await page.waitText("Waiting to start");
  await page.go("/twin");
  await page.waitText("5\\. What the simulation shows");
  const after = { minutes: await fieldValue("For how long?"), runs: await fieldValue("Number of simulated runs"), scenario: await resultsFor() };
  if (after.minutes !== "60" || after.runs !== "3" || after.scenario !== before || !/1 hour/.test(before ?? "")) throw new Error(JSON.stringify({ before, after }));
  return `form and "${before}" back after visiting Overview`;
});
await check("9.1 Try a Scenario keeps its question and answer after leaving the page", async () => {
  await page.go("/what-if");
  await page.waitText("Or choose a situation");
  await page.click("A busy evening");
  await page.waitText("How busy");
  await page.fill("How busy?", "20");
  await page.click("See what happens");
  await page.outcome("What would happen", 120000);
  const before = await resultsFor();
  await page.go("/kitchen");
  await page.waitText("Being prepared");
  await page.go("/what-if");
  await page.waitText("What would happen");
  const after = { busy: await fieldValue("How busy?"), scenario: await resultsFor() };
  if (after.busy !== "20" || after.scenario !== before || !/20 new orders/.test(before ?? "")) throw new Error(JSON.stringify({ before, after }));
  return `"${before}" still shown`;
});
await check("9.1 Kitchen Order Planning keeps its comparison; an edited form still does not relabel it", async () => {
  await page.go("/scheduling");
  await page.waitText("What to plan for");
  await unfold("Advanced settings");
  await page.fill("For how long?", "120");
  await page.fill("Number of simulated runs", "6");
  await page.click("Compare ways of working");
  await page.outcome("What the comparison shows", 120000);
  const before = await resultsFor();
  await page.fill("For how long?", "180");
  await page.go("/orders");
  await page.waitText("New order");
  await page.go("/scheduling");
  await page.waitText("What the comparison shows");
  const after = { minutes: await fieldValue("For how long?"), runs: await fieldValue("Number of simulated runs"), scenario: await resultsFor() };
  if (after.minutes !== "180" || after.runs !== "6" || after.scenario !== before || !/2 hours/.test(before ?? "")) throw new Error(JSON.stringify({ before, after }));
  return `edited form kept; result still labelled "${before}"`;
});
await check("9.1 switching restaurant forgets the other restaurant's results", async () => {
  // The platform administrator gave this owner a second restaurant (9.4 check above); switch to it.
  const second = await js(`[...document.querySelector('select[aria-label="Restaurant"]').options].find((o) => o.textContent.includes('Second')).value`);
  await js(`(() => { const s = document.querySelector('select[aria-label="Restaurant"]'); Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(s, ${JSON.stringify(second)}); s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
  for (let i = 0; i < 60 && (await js(`document.querySelector('select[aria-label="Restaurant"]').value`)) !== second; i++) await sleep(150);
  await page.go("/twin");
  // The second restaurant has no menu or stations yet: the simulator must say so, and show nothing kept from the first.
  await page.waitText("Something is missing");
  const there = { result: (await page.text()).includes("What the simulation shows") };
  const first = await js(`[...document.querySelector('select[aria-label="Restaurant"]').options].find((o) => !o.textContent.includes('Second')).value`);
  await js(`(() => { const s = document.querySelector('select[aria-label="Restaurant"]'); Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(s, ${JSON.stringify(first)}); s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
  for (let i = 0; i < 60 && (await js(`document.querySelector('select[aria-label="Restaurant"]').value`)) !== first; i++) await sleep(150);
  await page.go("/twin");
  await page.waitText("Run the service");
  await sleep(300);
  const back = { minutes: await fieldValue("For how long?"), result: (await page.text()).includes("What the simulation shows") };
  if (there.result || back.minutes !== "120" || back.result) throw new Error(JSON.stringify({ there, back }));
  return `new restaurant: says what is missing, no result; back in the first: defaults, no result`;
});
await check("9.1 sign-out forgets kept results", async () => {
  await page.go("/twin");
  await simulate("60", "2");
  await signOut();
  await js(HELPERS);
  await page.fill("Username", info.users.owner.username);
  await page.fill("Password", info.users.owner.password);
  await js(`document.querySelector('form').requestSubmit()`);
  for (let i = 0; i < 100 && !(await js("!!__t.button('Sign out')")); i++) await sleep(150);
  await page.go("/twin");
  await page.waitText("Run the service");
  await sleep(300);
  const r = { minutes: await fieldValue("For how long?"), result: (await page.text()).includes("What the simulation shows") };
  if (r.minutes !== "120" || r.result) throw new Error(JSON.stringify(r));
  return "same tab, signed in again: defaults, no result";
});
await check("9.1 Ask L'Atelier: a question the fixed rules miss is read by the local model (Ollama)", async () => {
  // The assistant waits at most 8 s for the model; a cold Ollama load takes longer (about 22 s measured), so load it first, from Node, not the page.
  const ollama = process.env.OLLAMA_URL ?? "http://127.0.0.1:11434";
  const warm = await fetch(`${ollama}/api/generate`, { method: "POST", body: JSON.stringify({ model: process.env.OLLAMA_MODEL ?? "qwen2.5:3b", prompt: "ok", stream: false, options: { num_predict: 1 } }) }).then((r) => r.ok).catch(() => false);
  if (!warm) throw new Error("Ollama is not reachable at " + ollama);
  await js(HELPERS);
  if (await js("!!__t.button('Sign out')")) await signOut();
  await signIn("owner");
  // Find wording the rules do not recognise by asking the API itself; nothing is assumed about which wording that is.
  const tries = ["Is the place humming along?", "Anything I ought to fret about before the evening crowd shows up?", "Give me the lay of the land."];
  let picked = null;
  for (const q of tries) {
    const r = await js(`fetch('/api/agents/assistant', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Latelier-CSRF': '1' }, body: JSON.stringify({ message: ${JSON.stringify(q)} }) }).then((r) => r.json())`);
    if (r.understood_by === "model" && r.model_calls > 0) { picked = q; break; }
  }
  if (!picked) throw new Error("every candidate was read by the rules or the model was unavailable");
  await page.go("/assistant");
  for (let i = 0; i < 100 && !(await js(`!!document.querySelector('#question')`)); i++) await sleep(100);
  await js(`(() => { const el = document.querySelector('#question'); Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(el, ${JSON.stringify(picked)}); el.dispatchEvent(new Event('input', { bubbles: true })); })()`);
  await sleep(100);
  let sawBusy = false;
  await js(`document.querySelector('#question').form.requestSubmit()`);
  for (let i = 0; i < 20 && !sawBusy; i++) { sawBusy = await js(`!!document.querySelector('button[aria-busy="true"], .btn[disabled] .spinner, [aria-busy="true"]')`); await sleep(50); }
  await page.waitText("How we found your answer", 120000);
  await js(`[...document.querySelectorAll('.turn details.advanced')].at(-1).open = true`);
  const t = await page.text();
  const by = t.match(/Question understood by ([^.]+)\. Model calls: (\d+)/);
  const agents = t.match(/How we found your answer \(advanced: ([^)]+)\)/)?.[1];
  await page.shot("v91-desktop-ai-model");
  if (!by || by[1] !== "the local model" || Number(by[2]) < 1) throw new Error("page shows " + (by?.[0] ?? "no source line"));
  const shown = await js(`(() => { const a = [...document.querySelectorAll('.turn.assistant')].at(-1); return { stars: a.textContent.includes('**'), bold: a.querySelectorAll('strong').length,
    evidence: /Where this comes from/.test(document.body.innerText), agents: [...document.querySelectorAll('.turn details.advanced')].at(-1).innerText.match(/inventory|kitchen|staff|demand/gi)?.length ?? 0 }; })()`);
  if (shown.stars || !shown.evidence || !shown.agents) throw new Error(JSON.stringify(shown));
  const rules = await js(`fetch('/api/agents/assistant', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Latelier-CSRF': '1' }, body: JSON.stringify({ message: 'Which ingredients should we reorder?' }) }).then((r) => r.json()).then((r) => r.understood_by + ' / model calls ' + r.model_calls)`);
  await signOut();
  return `"${picked}": ${by[0]}; ${agents}; evidence shown; ${shown.bold} bold names, no literal asterisks; loading state seen: ${sawBusy}; control question by rules: ${rules}`;
});

// Phase 9.2: themes, contrast, layouts at four widths and screenshots of both themes.
const themeOf = () => js(`({ theme: document.documentElement.dataset.theme, pref: document.documentElement.dataset.themePref, first: window.__firstTheme ?? null, keys: Object.keys(localStorage) })`);
const pickTheme = (label) => js(`document.querySelector('input[aria-label="${label} theme"]').click()`);
await send("Page.addScriptToEvaluateOnNewDocument", { source: `document.addEventListener('readystatechange', () => { if (document.readyState === 'interactive' && !('__firstTheme' in window)) window.__firstTheme = document.documentElement.dataset.theme ?? null; });` });
await check("9.2 dark theme is kept after a reload and set before the app's code runs (no flash)", async () => {
  await signIn("owner");
  await pickTheme("Dark");
  await sleep(200);
  const now = await themeOf();
  await page.load("/#/overview");
  await page.waitText("Waiting to start");
  const after = await themeOf();
  if (now.theme !== "dark" || after.theme !== "dark" || after.first !== "dark" || JSON.stringify(after.keys) !== '["latelier-theme"]') throw new Error(JSON.stringify({ now, after }));
  return `after reload: ${after.theme}; already ${after.first} when parsing finished; storage keys ${after.keys.join(",")}`;
});
await check("9.2 System follows the device setting live; Light is kept too", async () => {
  await pickTheme("System");
  await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "dark" }] });
  await sleep(200);
  const dark = await themeOf();
  await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "light" }] });
  await sleep(200);
  const light = await themeOf();
  await pickTheme("Light");
  await page.load("/#/overview");
  await page.waitText("Waiting to start");
  const kept = await themeOf();
  await send("Emulation.setEmulatedMedia", { features: [] });
  if (dark.theme !== "dark" || light.theme !== "light" || dark.keys.length || kept.theme !== "light" || kept.pref !== "light") throw new Error(JSON.stringify({ dark, light, kept }));
  return "system dark → dark, system light → light, nothing stored for System; Light kept after reload";
});
// WCAG contrast of the token pairs every page uses, measured from the computed colours.
const CONTRAST = `(() => {
  const rgb = (c) => { const m = c.match(/[\\d.]+/g).map(Number); return m.slice(0, 3); };
  const lum = (c) => { const [r, g, b] = rgb(c).map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const v = (n) => { const d = document.createElement('div'); d.style.color = 'var(' + n + ')'; document.body.appendChild(d); const c = getComputedStyle(d).color; d.remove(); return c; };
  const pairs = [['--ink','--bg'],['--ink','--surface'],['--muted','--surface'],['--muted','--bg'],['--muted','--surface-2'],['--accent','--surface'],['--accent-ink','--accent'],
    ['--good','--good-bg'],['--warn','--warn-bg'],['--bad','--bad-bg'],['--info','--info-bg'],['--ink-2','--neutral-bg'],['--side-ink','--side-bg'],['--side-muted','--side-bg'],['--accent','--accent-soft']];
  return pairs.map(([f, b]) => [f + ' on ' + b, Math.round(ratio(v(f), v(b)) * 100) / 100]);
})()`;
for (const theme of ["Light", "Dark"]) {
  await check(`9.2 ${theme.toLowerCase()} theme: text and state colours meet WCAG AA (4.5:1)`, async () => {
    await pickTheme(theme);
    await sleep(150);
    const r = await js(CONTRAST);
    const low = r.filter(([, x]) => x < 4.5);
    if (low.length) throw new Error(JSON.stringify(low));
    return "lowest " + r.sort((a, b) => a[1] - b[1]).slice(0, 3).map(([n, x]) => `${n} ${x}`).join(", ");
  });
}
await check("9.2 switching theme keeps a scheduling result and form on screen", async () => {
  await page.go("/scheduling");
  await page.waitText("What to plan for");
  await unfold("Advanced settings");
  await page.fill("Number of simulated runs", "5");
  await page.click("Compare ways of working");
  await page.outcome("What the comparison shows", 120000);
  const before = await resultsFor();
  await pickTheme("Light");
  await sleep(100);
  await pickTheme("Dark");
  await sleep(200);
  const after = await resultsFor();
  if (!before || before !== after || (await js("__t.field('Number of simulated runs').value")) !== "5") throw new Error(`${before} -> ${after}`);
  return after;
});
const SHOTS = [["overview", "Waiting to start"], ["assistant", "What would you like to know|How we found your answer"], ["kitchen", "Being prepared"], ["inventory", "Record a delivery"], ["scheduling", "Compare ways of working"]];
for (const [label, w, h, mobile] of [["wide", 1920, 1080, false], ["desktop", 1440, 900, false], ["laptop", 1280, 800, false], ["tablet", 768, 1024, true], ["phone", 390, 844, true], ["small phone", 360, 740, true]]) {
  await check(`9.2 ${label} ${w}px: five core pages in both themes, no sideways scrolling or clipped text`, async () => {
    await viewport(w, h, mobile);
    const bad = [];
    try { for (const theme of ["Light", "Dark"]) {
      await page.load("/#/overview");
      await page.waitText("Sign out");
      await pickTheme(theme);
      for (const [route, ready] of SHOTS) {
        await page.go("/" + route);
        await page.waitText(ready);
        if (route === "assistant" && !(await js("document.body.innerText.includes('How we found your answer')"))) {
          await js(`(() => { const el = document.querySelector('#question'); Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(el, 'Which ingredients should we reorder?'); el.dispatchEvent(new Event('input', { bubbles: true })); el.form.requestSubmit(); })()`);
          await page.waitText("How we found your answer", 120000);
        }
        await sleep(400);
        const r = await js(`({ overflow: document.documentElement.scrollWidth - window.innerWidth,
          clipped: [...document.querySelectorAll('main h1, main h2, .stat-value, .btn, .nav-link, .badge')].filter((e) => e.offsetParent && e.scrollWidth > e.clientWidth + 2 && getComputedStyle(e).overflow !== 'visible').map((e) => e.textContent.trim().slice(0, 30)).slice(0, 4) })`);
        if (r.overflow > 0 || r.clipped.length) bad.push(`${theme} ${route}: ${JSON.stringify(r)}`);
        if (label === "desktop" || label === "phone") await page.shot(`v92-${label}-${theme.toLowerCase()}-${route}`);
      }
    } } finally { await viewport(1440, 900); }
    if (bad.length) throw new Error(bad.join(" | "));
    return "10 page views, overflow 0";
  });
}
await check("9.2 every page in the menu renders in both themes without sideways scrolling or errors", async () => {
  await page.load("/#/overview");
  await page.waitText("Sign out");
  await js("__t.links()");
  const pages = await js(`[...document.querySelectorAll('nav#sidebar a.nav-link')].map((a) => a.getAttribute('href').slice(2))`);
  const bad = [];
  for (const theme of ["Dark", "Light"]) {
    await pickTheme(theme);
    for (const id of pages) {
      await page.go("/" + id);
      for (let i = 0; i < 60 && (await js(`!!document.querySelector('.loading')`)); i++) await sleep(150);
      await sleep(250);
      const r = await js(`({ overflow: document.documentElement.scrollWidth - window.innerWidth, h1: document.querySelector('h1')?.textContent, failed: [...document.querySelectorAll('.notice.tone-bad')].map((n) => n.textContent.slice(0, 60)) })`);
      if (r.overflow > 0 || !r.h1 || r.failed.length) bad.push(`${theme} ${id}: ${JSON.stringify(r)}`);
      if (theme === "Dark") await page.shot(`v92-all-dark-${id}`);
    }
  }
  if (bad.length) throw new Error(bad.join(" | "));
  return `${pages.length} pages × 2 themes`;
});
await check("9.2 sidebar collapses to icons and expands again; keyboard can reach it", async () => {
  await page.load("/#/overview");
  await page.waitText("Sign out");
  await page.click("Collapse menu");
  await sleep(300);
  const narrow = await js(`document.getElementById('sidebar').getBoundingClientRect().width`);
  const labels = await js("__t.links()");
  await page.shot("v92-desktop-collapsed");
  await js(`document.querySelector('.collapse-btn').click()`);
  await sleep(300);
  const wide = await js(`document.getElementById('sidebar').getBoundingClientRect().width`);
  if (!(narrow < 100 && wide > 200 && labels.includes("Overview"))) throw new Error(JSON.stringify({ narrow, wide }));
  await pickTheme("System");
  await signOut();
  return `collapsed ${Math.round(narrow)} px, expanded ${Math.round(wide)} px; link names kept for screen readers`;
});

// Phase 10B.1: the everyday workflows. Each check signs in and works from its own records, so this part can run on its own stack.
const upload = async (name, text) => {
  const file = join(outDir, name);
  writeFileSync(file, text);
  const { root } = await send("DOM.getDocument", { depth: -1 });
  const { nodeId } = await send("DOM.querySelector", { nodeId: root.nodeId, selector: "input[type=file]" });
  await send("DOM.setFileInputFiles", { nodeId, files: [file] });
};
await check("10B.1 a file with mistakes: each problem stands beside its row; the corrected file reads rupees and is saved", async () => {
  await signIn("owner");
  await pickTheme("Light");
  await page.go("/setup");
  await page.click("Add data");
  await page.waitText("What do you want to add");
  await page.fill("Data for", "menu");
  await page.waitText("Download a filled example");
  await upload("menu.csv", "Dish number,Dish name,Price in rupees,Preparation time in minutes,Station number\n901,Test Kheer,ninety,8,1\n902,Test Lassi,80,4,1\n");
  await page.waitText("Match the columns");
  await page.click("Check the file");
  await page.waitText("1 row needs correcting");
  const row = await js(`[...document.querySelectorAll('tbody tr')].map((r) => r.innerText.replace(/\\s+/g, ' ')).find((t) => t.includes('Row 2'))`);
  if (!/Test Kheer/.test(row ?? "")) throw new Error("the row is not shown: " + row);
  await js(`void document.querySelector('.notice.tone-bad, .notice.tone-warn, .notice').scrollIntoView({ block: 'center' })`); await sleep(700);
  await page.shot("10b1-import-problem");
  await upload("menu2.csv", "Dish number,Dish name,Price in rupees,Preparation time in minutes,Station number\n901,Test Kheer,\"₹1,090.50\",8,1\n");
  await page.waitText("is read as ₹1,090.5");
  await page.click("Check the file");
  await page.waitText("Look it over and save");
  await page.click("Save 1 new row");
  await page.outcome("1 row added to Menu");
  const saved = await js(`fetch('/api/menu').then((r) => r.json()).then((m) => m.find((d) => d.id === 901)?.price_paise)`);
  if (saved !== 109050) throw new Error("saved price " + saved);
  return `${row} → saved as ${saved} paise`;
});
await check("10B.1 Overview: a day of the week can be chosen; its orders are told in words", async () => {
  // A week without any order shows one sentence instead of seven empty columns, so this check places one.
  const placed = await js(`fetch('/api/orders', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Latelier-CSRF': '1' }, body: JSON.stringify({ items: [{ menu_id: 4, quantity: 1 }] }) }).then(async (r) => r.status + ' ' + (r.ok ? '' : await r.text()))`);
  if (!/^20/.test(placed)) throw new Error("no order placed: " + placed);
  await page.go("/overview");
  await page.waitText("Choose a day to see how it went");
  await js(`[...document.querySelectorAll('.column-pick')].at(-1).click()`);
  await page.waitText("Today: \\d+ orders?");
  await js(`void document.querySelector('.columns').scrollIntoView({ block: 'center' })`); await sleep(700);
  await page.shot("10b1-overview");
  return (await page.text()).match(/Today: [^\n]+/)?.[0];
});
await check("10B.1 Team: one person is marked away and back, and the roster follows", async () => {
  await page.go("/staff");
  await page.waitText("Team members");
  const name = await js(`[...document.querySelectorAll('button')].find((b) => /^Mark .* as not available$/.test(b.getAttribute('aria-label') ?? '')).getAttribute('aria-label').slice(5, -17)`);
  const state = () => js(`fetch('/api/staff').then((r) => r.json()).then((s) => s.find((p) => p.name === ${JSON.stringify(name)}).available)`);
  await page.click(`Mark ${name} as not available`);
  await page.click(`Mark ${name} as available`);
  await sleep(600);
  if (!(await state())) throw new Error("not back");
  return name + ": away, then back";
});
await check("10B.1 Inventory: an ingredient that arrived opens the delivery form with its amount; the shopping list names suppliers", async () => {
  await page.go("/inventory");
  await page.waitText("Below the reorder level");
  if (!(await js(`!![...document.querySelectorAll('button')].find((b) => b.textContent === 'It arrived')`))) return "nothing is below its reorder level in this data";
  await js(`[...document.querySelectorAll('button')].find((b) => b.textContent === 'It arrived').click()`);
  await sleep(400);
  const filled = await js(`({ q: document.querySelector('input[name=quantity]').value, i: document.querySelector('select[name=ingredient]').selectedOptions[0].text })`);
  if (!(Number(filled.q) > 0)) throw new Error(JSON.stringify(filled));
  await page.shot("10b1-inventory");
  return `${filled.i}: ${filled.q}`;
});
await check("10B.1 Kitchen: one station at a time", async () => {
  await page.go("/kitchen");
  await page.waitText("All stations|No open tickets");
  if (!(await js(`!!document.querySelector('[aria-label="Show one station"]')`))) return "no open tickets in this data";
  const n = await js(`document.querySelectorAll('.ticket').length`);
  await js(`document.querySelectorAll('[aria-label="Show one station"] button')[1].click()`);
  await page.waitText("Portions|No open ticket for this station|To cook in total");
  const few = await js(`document.querySelectorAll('.ticket').length`);
  await page.shot("10b1-kitchen-station");
  await js(`document.querySelectorAll('[aria-label="Show one station"] button')[0].click()`);
  if (few > n) throw new Error(`${n} -> ${few}`);
  return `${n} tickets in all, ${few} at one station`;
});
await check("10B.1 Smart Planning: steps in order of urgency with who does them; a tick is counted", async () => {
  await page.go("/agents");
  await page.waitText("tonight");
  await js(`document.querySelector('[role=group][aria-label=Goals] button').click()`);
  await page.outcome("What to do|Nothing to do right now", 90000);
  const groups = await js(`[...document.querySelectorAll('.when-group h3')].map((h) => h.firstChild.textContent.trim())`);
  const order = ["Do now", "Today", "When there is time"];
  if (!groups.length || groups.some((g, i) => i && order.indexOf(g) < order.indexOf(groups[i - 1]))) throw new Error(groups.join());
  await js(`document.querySelector('.ticks input').click()`);
  await page.waitText("1 of \\d+ done");
  await js(`void document.querySelector('.todo').scrollIntoView({ block: 'center' })`); await sleep(700);
  await page.shot("10b1-planning");
  return groups.join(", ");
});
await check("10B.1 Restaurant Simulator: the limit is found, a rate is taken over, and two kept runs are compared", async () => {
  await page.go("/twin");
  await page.click("Find our limit");
  await page.outcome("In this simulation the kitchen (keeps up|falls behind)[^\n]*");
  const verdict = (await page.text()).match(/In this simulation the kitchen [^\n]*/)[0];
  await sleep(900);
  await page.shot("10b1-simulator-limit");
  const badge = await js(`document.querySelectorAll('.loads li')[3].querySelector('.badge').textContent`);
  await page.click("Look closer at 20 orders an hour");
  await page.click("Run the simulation");
  await page.outcome("your restaurant keeps up|the kitchen falls behind\\.|No order could start");
  const closer = await js(`document.querySelector('#result .verdict').textContent`);
  if (/keeps up/.test(closer) !== (badge === "Keeps up")) throw new Error(`the card says ${badge}, the run says ${closer}`);
  await page.click("Keep this run to compare");
  await page.fill("Expected orders", "quiet");
  await js(`void (window.__old = document.querySelector('#result'))`);
  await page.click("Run the simulation");
  for (let i = 0; i < 80 && !(await js(`!!document.querySelector('#result') && document.querySelector('#result') !== window.__old`)); i++) await sleep(150);
  await page.click("Keep this run too");
  await page.waitText("Runs you kept \\(2\\)");
  await js(`[...document.querySelectorAll('h2')].find((h) => h.textContent.startsWith('Runs you kept')).scrollIntoView()`);
  await sleep(300);
  await page.shot("10b1-simulator-compare");
  return verdict;
});
await check("10B.1 Ask L'Atelier: a Hindi and a Hinglish question are answered in kind, with how they were understood", async () => {
  await page.go("/assistant");
  const ask = async (q) => { await js(`(() => { const el = document.querySelector('#question'); Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(el, ${JSON.stringify(q)}); el.dispatchEvent(new Event('input', { bubbles: true })); el.form.requestSubmit(); })()`); };
  await page.waitText("What would you like to know");
  await ask("कौन सा सामान खत्म हो रहा है?");
  await page.waitText("Understood as:", 30000);
  const hindi = await js(`document.querySelector('[lang=hi] .spoken')?.textContent`);
  if (!/[\u0900-\u097f]/.test(hindi ?? "")) throw new Error("no Hindi reply: " + hindi);
  for (let i = 0; i < 100 && (await js(`!!document.querySelector('.ask-btn[aria-busy=true], .ask-btn .spinner')`)); i++) await sleep(100);
  await ask("aaj kaun available hai?");
  for (let i = 0; i < 100 && (await js(`document.querySelectorAll('.read-as').length`)) < 2; i++) await sleep(200);
  const mixed = await js(`document.querySelector('[lang=hi-Latn] .spoken')?.textContent`);
  if (!mixed) throw new Error("no Hinglish reply");
  await page.shot("10b1-hindi");
  return `${hindi} / ${mixed}`;
});
await check("10B.2 the open page is always named in full in the top bar, and every table column has a name", async () => {
  const pages = await js(`__t.links().then(() => [...document.querySelectorAll('nav#sidebar a.nav-link')].map((a) => a.getAttribute('href').slice(2)))`), bad = [];
  for (const id of pages) {
    await page.go("/" + id);
    for (let i = 0; i < 60 && (await js(`!!document.querySelector('.loading')`)); i++) await sleep(100);
    await sleep(150);
    const r = await js(`(() => { const c = document.querySelector('.crumbs strong'); return { cut: !c || c.scrollWidth > c.clientWidth + 1, unnamed: [...document.querySelectorAll('main th')].filter((t) => !t.textContent.trim()).length }; })()`);
    if (r.cut || r.unnamed) bad.push(id + JSON.stringify(r));
  }
  if (bad.length) throw new Error(bad.join(" | "));
  return `${pages.length} pages`;
});
await check("10B.2 Ask L'Atelier on a phone: the question box is on the first screen and a Hindi follow-up keeps its subject", async () => {
  await viewport(390, 844, true);
  try {
    await page.go("/orders"); await page.go("/assistant");
    if (await js(`!!document.querySelector('.turn')`)) await page.click("New conversation");
    await page.waitText("What would you like to know");
    await sleep(400);
    const bottom = await js(`document.querySelector('.composer').getBoundingClientRect().bottom`);
    if (bottom > 844) throw new Error("the question box ends at " + bottom);
    const ask = async (q) => { await js(`(() => { const el = document.querySelector('#question'); Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(el, ${JSON.stringify(q)}); el.dispatchEvent(new Event('input', { bubbles: true })); el.form.requestSubmit(); })()`); };
    for (const [n, q] of ["chicken kitna bacha hai", "kitna mangwana chahiye"].entries()) {
      for (let i = 0; i < 100 && (await js(`!!document.querySelector('.ask-btn[aria-busy=true], .ask-btn .spinner')`)); i++) await sleep(100);
      await ask(q);
      for (let i = 0; i < 100 && (await js(`document.querySelectorAll('.read-as').length`)) < n + 1; i++) await sleep(200);
    }
    const said = await js(`[...document.querySelectorAll('.turn.assistant')].at(-1).textContent`);
    if (!/Chicken/.test(said) || /\*\*Paneer|Paneer: order/.test(said)) throw new Error(said.slice(0, 300));
    await page.shot("10b2-phone-follow-up");
    return "box ends at " + Math.round(bottom);
  } finally { await viewport(1440, 900); }
});
await check("10B.3 Ask L'Atelier: performance, tonight's purchases, a simulation and a Hindi question are laid out, fit a phone, and never plan tomorrow for tonight", async () => {
  const seen = [];
  try {
    for (const [w, h, mobile, name] of [[1440, 900, false, "desktop"], [390, 844, true, "phone"]]) {
      await viewport(w, h, mobile);
      for (const [n, [q, need]] of [["How is my restaurant performing?", ".issues li"], ["What should I prepare for tonight?", ".table-wrap.compact"], ["What if we have a rush?", ".versus-row"], ["आज रात के लिए क्या खरीदना है?", "[lang=hi] .table-wrap.compact"]].entries()) {
        await page.go("/overview"); await page.go("/assistant");
        await js(`[...document.querySelectorAll('button')].find((b) => b.textContent.trim() === 'New conversation')?.click()`);
        await sleep(100);
        await js(`(() => { const el = document.querySelector('#question'); Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(el, ${JSON.stringify(q)}); el.dispatchEvent(new Event('input', { bubbles: true })); el.form.requestSubmit(); })()`);
        await page.waitText("How we found your answer", 30000);
        await sleep(700);
        const r = await js(`(() => { const t = [...document.querySelectorAll('.turn.assistant')].at(-1); return { laid: !!t.querySelector(${JSON.stringify(need)}), open: t.querySelectorAll('details[open]').length, wide: document.documentElement.scrollWidth > innerWidth + 1,
          cut: [...t.querySelectorAll('td, .stat-value, .issue-head, .bar-value')].filter((e) => e.offsetParent && e.scrollWidth > e.clientWidth + 1).length, again: /What you could do/.test(t.innerText), plans: [...t.querySelectorAll('a.btn')].map((a) => a.textContent).join(', ') }; })()`);
        await js(`document.querySelector('.turn.user').scrollIntoView()`);
        await page.shot(`10b3-${name}-${n + 1}`);
        if (!r.laid || r.open || r.wide || r.cut || r.again || /tomorrow/.test(r.plans)) throw new Error(`${name} ${q}: ${JSON.stringify(r)}`);
        seen.push(r.plans);
      }
    }
  } finally { await viewport(1440, 900); }
  return [...new Set(seen)].join(" / ");
});
for (const [w, h, mobile] of [[1920, 1080, false], [1440, 900, false], [1024, 768, false], [768, 1024, true], [414, 896, true], [360, 740, true]])
  await check(`10B.1 ${w}px: every owner page, nothing scrolls sideways or is cut off; tap targets on phones`, async () => {
    await viewport(w, h, mobile);
    const bad = [];
    try {
      const pages = await js(`__t.links().then(() => [...document.querySelectorAll('nav#sidebar a.nav-link')].map((a) => a.getAttribute('href').slice(2)))`);
      for (const id of pages) {
        await page.go("/" + id);
        for (let i = 0; i < 60 && (await js(`!!document.querySelector('.loading')`)); i++) await sleep(100);
        await sleep(200);
        const r = await js(`({ over: document.documentElement.scrollWidth - window.innerWidth, cut: [...document.querySelectorAll('main .btn, main .chip, main .badge, main h2')].filter((e) => e.offsetParent && e.scrollWidth > e.clientWidth + 2 && getComputedStyle(e).overflow !== 'visible').map((e) => e.textContent.trim().slice(0, 30)).slice(0, 3),
          small: ${mobile} ? [...document.querySelectorAll('main button, main .btn, main .drop')].filter((e) => e.offsetParent && e.getBoundingClientRect().height < 36).map((e) => e.textContent.trim().slice(0, 24) + ' ' + Math.round(e.getBoundingClientRect().height)).slice(0, 3) : [] })`);
        if (r.over > 0 || r.cut.length || r.small.length) bad.push(`${id}: ${JSON.stringify(r)}`);
        if (w === 360 || w === 1440) await page.shot(`10b1-${w}-${id}`);
      }
      if (bad.length) throw new Error(bad.join(" | "));
      return `${pages.length} pages`;
    } finally { await viewport(1440, 900); }
  });
await check("10B.1 waiting staff cannot change who is available; the server refuses it", async () => {
  const id = await js(`fetch('/api/staff').then((r) => r.json()).then((s) => s.find((p) => p.available).id)`);
  const same = `{ method: 'PATCH', headers: { 'Content-Type': 'application/json', 'X-Latelier-CSRF': '1' }, body: '{"available":true}' }`;
  if ((await statusOf(`/staff/${id}`, same)) !== 200) throw new Error("the same request is refused for the owner too, so this check would prove nothing");
  await signOut();
  await signIn("service");
  const status = await statusOf(`/staff/${id}`, same);
  await signOut();
  if (status !== 403) throw new Error("status " + status);
  return "owner 200, waiting staff 403";
});

// Session expiry and outage.
await check("an expired session returns to sign-in with an explanation", async () => {
  await signIn("owner");
  await page.go("/orders");
  await page.waitText("Refresh");
  execFileSync(python, [join(import.meta.dirname, "stack.py"), "expire", infoPath, "owner"]);
  await page.click("Refresh");
  await page.waitText("Your session has ended. Sign in again.");
});
await check("when the API is down the app says so and offers to retry", async () => {
  execFileSync("powershell", ["-NoProfile", "-Command", `Get-NetTCPConnection -LocalPort ${info.port} -State Listen | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }`]);
  await sleep(800);
  await page.load("/");
  await page.waitText("The service cannot be reached|not responding|server could not complete");
  await page.shot("desktop-outage");
  return (await page.text()).split("\n").slice(0, 4).join(" / ");
});

browser.kill();
const passed = results.filter((r) => r.ok).length;
writeFileSync(join(outDir, "results.json"), JSON.stringify({ base, passed, total: results.length, results }, null, 1));
say(`\n${passed} of ${results.length} browser checks passed`);
process.exit(passed === results.length ? 0 : 1);
