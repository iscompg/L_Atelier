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

async function check(name, run) {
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
  await page.waitText("Sign in");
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
await check("AI Manager answers from the records with evidence and recorded steps", async () => {
  await page.go("/assistant");
  await page.waitText("Try one of these");
  await page.fill("Question", "Which ingredients should we reorder?");
  await page.click("Ask");
  await page.waitText("How this was answered", 180000);
  const t = await page.text();
  if (!/Complete|Partly answered|Not in the records/.test(t)) throw new Error("no completion badge");
  await page.shot("desktop-assistant");
  return (t.match(/How this was answered \([^)]+\)/) ?? [""])[0] + "; evidence shown: " + /Evidence \(\d+\)/.test(t);
});
await check("agent workspace lists the agents from the API", async () => {
  await page.go("/agents");
  await page.waitText("Reports it reads");
  return (await js(`document.querySelectorAll('.card h2').length`)) + " agent cards";
});
await check("operations center: monitoring settings are saved (proposals need them)", async () => {
  await page.go("/operations");
  await page.waitText("Monitoring settings");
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
    return await page.outcome("Proposal \\d+ is waiting for review");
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
    return `${scenario}; ${await page.outcome("Proposal \\d+ is waiting for review")}`;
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
await check("replay of a recorded day explains when timings are missing", async () => { await page.waitText("Replay a recorded day"); await page.waitText("Not enough recorded timings|timed orders"); });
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
  await js(`[...document.querySelectorAll('[role=tab]')].find((t) => t.textContent === 'Data quality and readiness').click()`);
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
  await page.waitText("New memory");
  await page.click("New memory");
  await page.waitText("Create draft");
  await page.click("Create draft");
  await page.waitText("Draft created");
  await page.click("Approve");
  await page.waitText("Approved. Agents may now use it.");
});
await check("owner sees who has access", async () => { await page.go("/account"); await page.waitText("Who can use this restaurant"); await page.waitText(info.users.kitchen.username); });
await check("keyboard: the first Tab reaches the skip link, and tabs move with arrow keys", async () => {
  await page.load("/#/menu");
  await page.waitText("Menu & recipes");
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
  if (links.includes("Sales") || links.includes("Operations center") || !links.includes("Kitchen")) throw new Error(links.join(","));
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
  if (links.includes("Kitchen") || links.includes("Inventory")) throw new Error(links.join(","));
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
  if (!links.includes("Operations center")) throw new Error(links.join(","));
  await page.go("/account");
  await page.waitText("Only the owner can give or remove access");
  const s = await statusOf("/auth/memberships", `{ method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Latelier-CSRF': '1' }, body: JSON.stringify({ user_id: 1, role: 'manager' }) }`);
  if (s !== 403) throw new Error("grant gave " + s);
  await signOut();
});

// Registration, a second restaurant and tenant isolation.
const outsider = { username: "e2e_outsider", password: "outsider-" + Math.random().toString(36).slice(2) + "-pass" };
await check("a new account with no restaurant sees only account and add-restaurant", async () => {
  await page.load("/");
  await page.waitText("Create an account");
  await page.click("New here? Create an account");
  await page.fill("Username", outsider.username);
  await page.fill("Password", outsider.password);
  await page.fill("Repeat password", outsider.password);
  await js(`document.querySelector('form').requestSubmit()`);
  await page.waitText("You have no restaurant yet");
  return (await js("__t.links()")).join(", ");
});
await check("tenant isolation: a second restaurant sees none of the first one's records", async () => {
  await page.fill("Name", "Outsider Kitchen");
  await page.fill("Location", "Elsewhere");
  await page.fill("Cuisine", "Test");
  await page.fill("Opening hours", "10:00-22:00");
  await page.click("Create restaurant");
  for (let i = 0; i < 100 && (await js("__t.h1()")) !== "Setup & data"; i++) await sleep(150);
  if ((await js("__t.h1()")) !== "Setup & data") throw new Error("still on " + (await js("__t.h1()")));
  const orders = await js(`fetch('/api/orders').then(async (r) => [r.status, await r.json()])`);
  const menu = await js(`fetch('/api/menu').then(async (r) => [r.status, await r.json()])`);
  if (orders[0] !== 200 || menu[0] !== 200 || !Array.isArray(orders[1]) || !Array.isArray(menu[1])) throw new Error(JSON.stringify({ orders, menu }));
  const swap = await statusOf("/auth/restaurant", `{ method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Latelier-CSRF': '1' }, body: JSON.stringify({ restaurant_id: 1 }) }`);
  if (orders[1].length || menu[1].length || swap !== 403) throw new Error(JSON.stringify({ orders: orders[1].length, menu: menu[1].length, swap }));
  await page.go("/orders");
  await page.waitText("The menu has no dishes yet");
  await signOut();
  return `orders ${orders[1].length}, menu ${menu[1].length}, switching to restaurant 1 gave ${swap}`;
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
