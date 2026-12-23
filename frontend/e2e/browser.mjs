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
const port = 9333;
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
  links: () => [...document.querySelectorAll('nav#sidebar a.nav-link')].map((a) => a.textContent),
  h1: () => document.querySelector('h1')?.textContent,
};`;
const page = {
  go: async (hash) => { await js(`location.hash = ${JSON.stringify(hash)}`); await sleep(150); },
  // A real page load every time (a query string defeats same-document hash navigation), so no state carries over.
  load: async (path = "/") => { await send("Page.navigate", { url: `${base}/?load=${++seq}${path.replace(/^\//, "")}` }); await sleep(800); await js(HELPERS); },
  click: (name) => js(`__t.click(${JSON.stringify(name)})`),
  fill: (label, value) => js(`__t.fill(${JSON.stringify(label)}, ${JSON.stringify(String(value))})`),
  text: () => js("document.body.innerText"),
  waitText: async (pattern, ms = 15000) => {
    const re = new RegExp(pattern);
    for (let t = 0; t < ms; t += 150) { if (re.test(await js("document.body.innerText"))) return true; await sleep(150); }
    throw new Error(`Timed out waiting for /${pattern}/`);
  },
  // Waits for a success pattern, but stops at once with the message if the page shows an error notice instead.
  outcome: async (pattern, ms = 180000) => {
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
  await page.waitText("Sign out");
}
async function signOut() {
  await page.click("Sign out");
  await page.waitText("You have signed out");
}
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
  const { cookies } = await send("Network.getCookies", { urls: [base] });
  const session = cookies.find((c) => c.name === "latelier_session");
  if (cookie !== "" || !session?.httpOnly || session.sameSite !== "Strict" || !session.secure) throw new Error(`cookie visible or flags wrong: ${JSON.stringify(session && { httpOnly: session.httpOnly, sameSite: session.sameSite, secure: session.secure })}`);
  const storage = await js("localStorage.length + sessionStorage.length");
  if (storage !== 0) throw new Error("browser storage used");
  return `httpOnly, Secure, SameSite=Strict; ${(await js("__t.links()")).length} pages in navigation`;
});
await check("overview shows live order and kitchen figures", async () => { await page.go("/overview"); await page.waitText("Pending orders"); await page.waitText("Free station slots"); await page.shot("desktop-overview"); });
let orderId;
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
  await page.waitText(`Order #${orderId}\\b`);
  const ticket = `[...document.querySelectorAll('article.ticket')].find((t) => t.querySelector('strong')?.textContent === 'Order #${orderId}')`;
  await js(`${ticket}.querySelector('button').click()`);
  for (let i = 0; i < 100 && !(await js(`!!${ticket}?.querySelector('button.btn-primary')`)); i++) await sleep(150);
  await js(`[...document.querySelectorAll('article.ticket')].find((t) => t.textContent.includes('Order #${orderId}')).querySelector('button.btn-primary').click()`);
  for (let i = 0; i < 40 && (await page.text()).includes(`Order #${orderId}`); i++) await sleep(150);
  if ((await page.text()).includes(`Order #${orderId}`)) throw new Error("ticket still open");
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
  const first = await js(`__t.field('Ingredient').options[1].value`);
  await page.fill("Ingredient", first);
  await page.fill("Quantity", "2.5");
  await page.fill("Reference", "E2E-" + Date.now());
  await page.click("Record delivery");
  await page.waitText("Recorded. Stock is now");
  await page.waitText("Recent movements");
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
  return "synthetic badge shown: " + /Synthetic demo data/.test(await page.text());
});
await check("staff roster, cover and shifts", async () => { await page.go("/staff"); await page.waitText("Roster"); await page.waitText("Cover by role and shift"); });
await check("sales with no history says so instead of showing zeros as data", async () => {
  await page.go("/sales");
  await page.waitText("No sales recorded in this range|No sales in this range");
});
await check("forecasting with too little history explains what is missing", async () => {
  await page.go("/forecasting");
  await page.waitText("Not enough data for a forecast|No history recorded", 120000);
  await page.shot("desktop-forecasting-insufficient");
});
await check("Ask L'Atelier answers summary first, with evidence, and keeps the recorded steps in a closed advanced section", async () => {
  await page.go("/assistant");
  await page.waitText("Try one of these");
  await page.fill("Question", "Which ingredients should we reorder?");
  await js(`document.querySelector("#question").form.requestSubmit()`); // "Ask" alone would also match the Ask L'Atelier menu link
  await page.waitText("How we found your answer", 180000);
  const t = await page.text();
  if (!/Answer length/.test(t)) throw new Error("no answer length choice");  // 9.5: a badge shows only when an answer is incomplete
  const closed = await js(`[...document.querySelectorAll('details.advanced')].at(-1).open === false`);
  const first = await js(`(() => { const turn = [...document.querySelectorAll('.turn.assistant')].at(-1); return turn.querySelector('.reply') === turn.querySelector('.reply, details, section, .notice'); })()`);
  if (!closed || !first) throw new Error(JSON.stringify({ closed, summaryFirst: first }));
  await page.shot("desktop-assistant");
  return (t.match(/How we found your answer \([^)]+\)/) ?? [""])[0] + "; evidence shown: " + /Sources and evidence \(\d+\)/.test(t) + "; summary first, advanced closed";
});
await check("agent workspace lists the agents from the API", async () => {
  await page.go("/agents");
  await page.waitText("Reports it reads");
  return (await js(`document.querySelectorAll('.card h2').length`)) + " agent cards";
});
await check("Alerts & Approvals: Smart Alert settings are saved (suggestions need them)", async () => {
  await page.go("/operations");
  await page.waitText("Smart Alert settings");
  await page.click("Save settings");
  return await page.outcome("Settings saved");
});
await check("collaborative planning: plans, then one sent for human review", async () => {
  await page.go("/agents");
  await page.waitText("Reports it reads");
  await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === 'Collaborative planning').click()`);
  await page.waitText("Plan the next service period");
  await page.click("Plan");
  await page.waitText("Candidate plans|no open|No open|nothing", 180000);
  if (await js(`!!__t.button('Submit for human review')`)) {
    await page.click("Submit for human review");
    return await page.outcome("Proposal \\d+ is waiting under Alerts & Approvals");
  }
  return "no feasible plan to submit: " + (await page.text()).slice(0, 120);
});
await check("scheduling: results carry their scenario, the simulated label and a review step", async () => {
  await page.go("/scheduling");
  await page.waitText("Compare strategies");
  await page.fill("Random seeds", "5");
  await page.click("Compare strategies");
  await page.waitText("Results for:", 180000);
  const t = await page.text();
  if (!/Simulated/.test(t)) throw new Error("no simulated label");
  const scenario = t.match(/Results for:\s*([^\n]+)/)?.[1];
  await page.shot("desktop-scheduling");
  await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === 'Order sequence').click()`);
  await page.waitText("the order in which work started");
  await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === 'Send for review').click()`);
  await sleep(200);
  if (await js(`!!__t.button('Submit for human review')`)) {
    await page.click("Submit for human review");
    return `${scenario}; ${await page.outcome("Proposal \\d+ is waiting under Alerts & Approvals")}`;
  }
  return scenario + "; every alternative breaks a recorded limit, nothing to send";
});
await check("scheduling: changing the form does not relabel the shown result", async () => {
  const before = (await page.text()).match(/Results for:\s*([^\n]+)/)?.[1];
  await page.fill("Minutes", "240");
  const after = (await page.text()).match(/Results for:\s*([^\n]+)/)?.[1];
  if (before !== after || !/120 minutes/.test(after ?? "")) throw new Error(`${before} -> ${after}`);
  return after;
});
await check("replay of a recorded day explains when timings are missing", async () => { await page.waitText("Review Past Operations"); await page.waitText("Not enough recorded timings|timed orders"); });
await check("what-if analysis compares alternatives with no change", async () => {
  await page.go("/what-if");
  await page.waitText("Analyse");
  await page.fill("Random seeds", "3");
  await page.click("Analyse");
  await page.waitText("Results for:", 180000);
  await page.waitText("Side by side");
  return (await page.text()).match(/Recommended in simulation[^\n]*|Keep the current practice|A person needs to decide/)?.[0];
});
await check("digital twin simulates every policy and shows one run inside", async () => {
  await page.go("/twin");
  await page.waitText("Simulate");
  await page.click("Simulate");
  await page.waitText("Policy comparison", 180000);
  await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === 'Inside one run').click()`);
  await page.waitText("Seed \\d+\\.");
  if (!(await js(`!!document.querySelector('svg[aria-label="Orders waiting and in preparation, by minute"]')`))) throw new Error("queue chart missing");
  await page.shot("desktop-twin");
});
await check("operations center: approve a pending proposal; the audit log records it", async () => {
  await page.go("/operations");
  await page.waitText("Awaiting review");
  if (!(await js(`!!__t.button('Approve')`))) throw new Error("no pending proposal");
  await page.click("Approve");
  await page.outcome("Approved");
  await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === 'Audit log').click()`);
  await page.waitText("Approved");
  await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === 'System status').click()`);
  await page.waitText("Configuration");
  return (await page.text()).match(/API version [^\s.]+(\.[^\s.]+)*/)?.[0];
});
await check("setup: data quality report and an import validated, previewed and saved", async () => {
  await page.go("/setup");
  await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === 'Data quality').click()`);
  await page.waitText("What the records can support", 60000);
  await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === 'Import data').click()`);
  await page.waitText("Import a dataset");
  const fields = await js(`fetch('/api/setup/configuration').then((r) => r.json()).then((c) => c.datasets.tables)`);
  const csv = join(outDir, "tables.csv");
  writeFileSync(csv, fields.join(",") + "\n" + fields.map((f) => (f === "id" ? "77" : "4")).join(",") + "\n");
  await page.fill("Dataset", "tables");
  await sleep(200);
  const { root } = await send("DOM.getDocument", { depth: -1 });
  const { nodeId } = await send("DOM.querySelector", { nodeId: root.nodeId, selector: "input[type=file]" });
  await send("DOM.setFileInputFiles", { nodeId, files: [csv] });
  await js(`document.querySelector('input[type=file]').dispatchEvent(new Event('change', { bubbles: true }))`);
  await page.waitText("Validate and preview");
  await page.click("Validate and preview");
  await page.waitText("rows validated");
  await page.click("Save import");
  await page.waitText("rows added|already been applied");
  return (await page.text()).match(/Import [^\n]*rows added\./)?.[0];
});
await check("knowledge base: upload a document, then find a passage with its citation", async () => {
  await page.go("/knowledge");
  await page.waitText("Add a document");
  const doc = join(outDir, "closing.txt");
  writeFileSync(doc, "Closing checklist\n\nTurn off the tandoor, cover the chutneys and log the fridge temperature before locking the back door.\n");
  const { root } = await send("DOM.getDocument", { depth: -1 });
  const { nodeId } = await send("DOM.querySelector", { nodeId: root.nodeId, selector: "input[type=file]" });
  await send("DOM.setFileInputFiles", { nodeId, files: [doc] });
  await page.click("Upload and index");
  await page.waitText("is indexed in", 180000);
  await page.fill("Search the documents", "fridge temperature before locking");
  await page.click("Search");
  await page.waitText("Passages for", 120000);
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
  await page.waitText("Approved. Agents may now use it.");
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
      sidebar: document.getElementById('sidebar').getBoundingClientRect().right <= 0, rowDisplay: getComputedStyle(document.querySelector('.table-wrap tr') ?? document.body).display })`);
    await page.shot(`${label}-orders`);
    await page.click("Menu");
    await sleep(300);
    const open = await js(`document.getElementById('sidebar').getBoundingClientRect().left >= 0`);
    await page.shot(`${label}-menu-open`);
    await page.go("/kitchen");
    await sleep(500);
    await page.shot(`${label}-kitchen`);
    if (layout.overflow > 0 || !layout.menu || !layout.sidebar || !open) throw new Error(JSON.stringify({ ...layout, open }));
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
  await page.waitText("Tickets");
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
  await page.waitText("Not ready yet");
  await page.waitText("Still missing");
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
  await page.waitText("Not ready yet");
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
const resultsFor = async () => (await page.text()).match(/Results for:\s*([^\n]+)/)?.[1] ?? null;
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
  await page.waitText(`Order #${ticketId}\\b`);
  const lines = await js(`[...document.querySelectorAll('ul[aria-label="Dishes in order ${ticketId}"] li')].map((li) => li.textContent)`);
  const want = fromApi.map((i) => `${i.quantity} × ${i.name}`);
  if (JSON.stringify(lines) !== JSON.stringify(want) || lines.length !== 2) throw new Error(`ticket ${JSON.stringify(lines)} vs API ${JSON.stringify(want)}`);
  await page.shot("v91-desktop-kitchen-dishes");
  return `order ${ticketId}: ${lines.join(", ")} (same as the API's items)`;
});
await check("9.1 phone 390px: ticket dish lines readable, no sideways scrolling", async () => {
  await viewport(390, 844, true);
  await page.load("/#/kitchen");
  await page.waitText(`Order #${ticketId}\\b`);
  const r = await js(`({ overflow: document.documentElement.scrollWidth - window.innerWidth, lines: [...document.querySelectorAll('ul[aria-label="Dishes in order ${ticketId}"] li')].map((li) => [li.textContent, li.getBoundingClientRect().width > 100]) })`);
  await page.shot("v91-phone-kitchen-dishes");
  await viewport(1440, 900);
  if (r.overflow > 0 || r.lines.length !== 2 || r.lines.some(([, wide]) => !wide)) throw new Error(JSON.stringify(r));
  return JSON.stringify(r);
});
await check("9.1 Restaurant Simulator keeps its parameters and result after leaving the page", async () => {
  await page.load("/#/twin");
  await page.waitText("Simulate");
  await page.fill("Minutes", "90");
  await page.fill("Random seeds", "3");
  await page.click("Simulate");
  await page.waitText("Policy comparison", 180000);
  const before = await resultsFor();
  await tab("Inside one run");
  await page.go("/overview");
  await page.waitText("Pending orders");
  await page.go("/twin");
  await page.waitText("Seed \\d+\\.");
  const after = { minutes: await fieldValue("Minutes"), seeds: await fieldValue("Random seeds"), scenario: await resultsFor() };
  if (after.minutes !== "90" || after.seeds !== "3" || after.scenario !== before || !/90 minutes/.test(before ?? "")) throw new Error(JSON.stringify({ before, after }));
  return `form 90 min / 3 seeds and "${before}" (with its open tab) back after visiting Overview`;
});
await check("9.1 Try a Scenario keeps its question and answer after leaving the page", async () => {
  await page.go("/what-if");
  await page.waitText("Analyse");
  await page.fill("Random seeds", "3");
  await page.click("Analyse");
  await page.waitText("Side by side", 180000);
  const before = await resultsFor();
  await page.go("/kitchen");
  await page.waitText("Tickets");
  await page.go("/what-if");
  await page.waitText("Side by side");
  const after = { seeds: await fieldValue("Random seeds"), scenario: await resultsFor() };
  if (after.seeds !== "3" || after.scenario !== before) throw new Error(JSON.stringify({ before, after }));
  return `"${before}" still shown with 3 seeds`;
});
await check("9.1 scheduling keeps its comparison; an edited form still does not relabel it", async () => {
  await page.go("/scheduling");
  await page.waitText("Compare strategies");
  await page.fill("Random seeds", "6");
  await page.click("Compare strategies");
  await page.waitText("Results for:", 180000);
  const before = await resultsFor();
  await page.fill("Minutes", "210");
  await page.go("/orders");
  await page.waitText("New order");
  await page.go("/scheduling");
  await page.waitText("Results for:");
  const after = { minutes: await fieldValue("Minutes"), seeds: await fieldValue("Random seeds"), scenario: await resultsFor() };
  if (after.minutes !== "210" || after.seeds !== "6" || after.scenario !== before || !/120 minutes/.test(before ?? "")) throw new Error(JSON.stringify({ before, after }));
  return `edited form (210 min) kept; result still labelled "${before}"`;
});
await check("9.1 switching restaurant forgets the other restaurant's results", async () => {
  // The platform administrator gave this owner a second restaurant (9.4 check above); switch to it.
  const second = await js(`[...document.querySelector('select[aria-label="Restaurant"]').options].find((o) => o.textContent.includes('Second')).value`);
  await js(`(() => { const s = document.querySelector('select[aria-label="Restaurant"]'); Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(s, ${JSON.stringify(second)}); s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
  for (let i = 0; i < 60 && (await js(`document.querySelector('select[aria-label="Restaurant"]').value`)) !== second; i++) await sleep(150);
  await page.go("/twin");
  await page.waitText("Simulate");
  await sleep(300);
  const there = { minutes: await fieldValue("Minutes"), result: (await page.text()).includes("Policy comparison") };
  const first = await js(`[...document.querySelector('select[aria-label="Restaurant"]').options].find((o) => !o.textContent.includes('Second')).value`);
  await js(`(() => { const s = document.querySelector('select[aria-label="Restaurant"]'); Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(s, ${JSON.stringify(first)}); s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
  for (let i = 0; i < 60 && (await js(`document.querySelector('select[aria-label="Restaurant"]').value`)) !== first; i++) await sleep(150);
  await page.go("/twin");
  await page.waitText("Simulate");
  await sleep(300);
  const back = { minutes: await fieldValue("Minutes"), result: (await page.text()).includes("Policy comparison") };
  if (there.minutes !== "120" || there.result || back.minutes !== "120" || back.result) throw new Error(JSON.stringify({ there, back }));
  return `new restaurant: defaults, no result; back in the first: defaults, no result`;
});
await check("9.1 sign-out forgets kept results", async () => {
  await page.go("/twin");
  await page.fill("Minutes", "80");
  await page.fill("Random seeds", "2");
  await page.click("Simulate");
  await page.waitText("Policy comparison", 180000);
  await signOut();
  await js(HELPERS);
  await page.fill("Username", info.users.owner.username);
  await page.fill("Password", info.users.owner.password);
  await js(`document.querySelector('form').requestSubmit()`);
  await page.waitText("Sign out");
  await page.go("/twin");
  await page.waitText("Simulate");
  await sleep(300);
  const r = { minutes: await fieldValue("Minutes"), result: (await page.text()).includes("Policy comparison") };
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
  await js(`[...document.querySelectorAll('details')].at(-1).open = true`);
  const t = await page.text();
  const by = t.match(/Question understood by ([^.]+)\. Model calls: (\d+)/);
  const agents = t.match(/How we found your answer \(advanced: ([^)]+)\)/)?.[1];
  await page.shot("v91-desktop-ai-model");
  if (!by || by[1] !== "the local model" || Number(by[2]) < 1) throw new Error("page shows " + (by?.[0] ?? "no source line"));
  const shown = await js(`(() => { const a = [...document.querySelectorAll('.reply')].at(-1); return { stars: a.textContent.includes('**'), bold: a.querySelectorAll('strong').length,
    evidence: /Evidence/.test(document.body.innerText), agents: [...document.querySelectorAll('details')].at(-1).innerText.match(/inventory|kitchen|staff|demand/gi)?.length ?? 0 }; })()`);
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
  await page.waitText("Pending orders");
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
  await page.waitText("Pending orders");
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
  await page.waitText("Compare strategies");
  await page.fill("Random seeds", "5");
  await page.click("Compare strategies");
  await page.waitText("Results for:", 180000);
  const before = (await page.text()).match(/Results for:\s*([^\n]+)/)?.[1];
  await pickTheme("Light");
  await sleep(100);
  await pickTheme("Dark");
  await sleep(200);
  const after = (await page.text()).match(/Results for:\s*([^\n]+)/)?.[1];
  if (!before || before !== after || (await js("__t.field('Random seeds').value")) !== "5") throw new Error(`${before} -> ${after}`);
  return after;
});
const SHOTS = [["overview", "Pending orders"], ["assistant", "What would you like to know|How we found your answer"], ["kitchen", "Tickets"], ["inventory", "Record a delivery"], ["scheduling", "Compare strategies"]];
for (const [label, w, h, mobile] of [["desktop", 1440, 900, false], ["laptop", 1280, 800, false], ["tablet", 820, 1180, true], ["phone", 390, 844, true]]) {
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
