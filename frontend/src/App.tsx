import { Fragment, lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { api, message, onUnauthorized } from "./api/client";
import { clearMemo, setMemoScope } from "./lib/memo";
import type { Me } from "./api/types";
import { CommandBar } from "./components/command";
import { Icon } from "./components/icons";
import { ThemeSwitch } from "./components/theme";
import { Button, Field, Loading, Notice } from "./components/ui";
import { useRoute } from "./lib/hooks";
import { useGlide, usePointerLight } from "./lib/motion";
import { words } from "./lib/format";
import { allowed, home } from "./nav";
import { SessionContext, type Session } from "./session";

const Overview = lazy(() => import("./pages/overview"));
const Operations = lazy(() => import("./pages/operations"));
const Insight = lazy(() => import("./pages/insight"));
const Assistant = lazy(() => import("./pages/assistant"));
const Plan = lazy(() => import("./pages/plan"));
const Knowledge = lazy(() => import("./pages/knowledge"));
const Scenario = lazy(() => import("./pages/scenario"));
const Simulator = lazy(() => import("./pages/simulator"));
const Schedule = lazy(() => import("./pages/schedule"));
const Admin = lazy(() => import("./pages/admin"));
const Platform = lazy(() => import("./pages/platform"));
const Activate = lazy(() => import("./pages/platform").then((m) => ({ default: m.Activate })));

const MODULE: Record<string, React.ComponentType<{ route: string }>> = {
  overview: Overview, orders: Operations, kitchen: Operations, inventory: Operations, menu: Operations, staff: Operations,
  sales: Insight, forecasting: Insight,
  assistant: Assistant, agents: Plan,
  knowledge: Knowledge, memory: Knowledge,
  scheduling: Schedule, "what-if": Scenario, twin: Simulator,
  operations: Admin, setup: Admin, account: Admin, "new-restaurant": Admin, platform: Platform,
};

type State = { phase: "loading" } | { phase: "signed-out"; notice?: string } | { phase: "signed-in"; me: Me } | { phase: "offline"; error: string };

/** Who is signed in, if anyone. The session itself is an HttpOnly cookie, so the only way to know is to ask the API. */
async function whoAmI(): Promise<State> {
  try {
    return { phase: "signed-in", me: await api<Me>("/auth/me") };
  } catch (e) {
    return (e as { status?: number }).status === 401 ? { phase: "signed-out" } : { phase: "offline", error: message(e) };
  }
}

export function App() {
  const [state, setState] = useState<State>({ phase: "loading" });
  const [route] = useRoute();
  const load = useCallback(async () => setState(await whoAmI()), []);
  useEffect(() => {
    onUnauthorized(() => { clearMemo(); setState((s) => (s.phase === "signed-in" ? { phase: "signed-out", notice: "Your session has ended. Sign in again." } : s)); });
    let live = true;
    void whoAmI().then((next) => live && setState(next));
    return () => {
      live = false;
    };
  }, []);

  // An invitation link opens the activation page, signed in or not: the token, not a session, says which restaurant and role.
  if (route.startsWith("activate")) {
    const token = new URLSearchParams(route.split("?")[1] ?? "").get("token") ?? "";
    return (
      <div className="auth">
        <div className="auth-tools"><ThemeSwitch /></div>
        <Suspense fallback={<Loading />}><Activate token={token} done={() => void load()} /></Suspense>
      </div>
    );
  }
  if (state.phase === "loading") return <div className="auth"><Loading label="Opening L'Atelier" /></div>;
  if (state.phase === "offline")
    return (
      <div className="auth">
        <div className="card">
          <Brand />
          <Notice tone="bad" title="The service cannot be reached">{state.error}</Notice>
          <Button variant="primary" onClick={() => void load()}>Try again</Button>
        </div>
      </div>
    );
  if (state.phase === "signed-out") return <SignIn notice={state.notice} done={load} />;
  return <Shell me={state.me} refresh={load} signedOut={() => { clearMemo(); setState({ phase: "signed-out", notice: "You have signed out." }); }} />;
}

function Brand() {
  return (
    <div className="brand">
      <span className="brand-mark" aria-hidden="true">L</span>
      <span className="brand-text">L'Atelier <small>Restaurant operations</small></span>
    </div>
  );
}

function SignIn({ notice, done }: { notice?: string; done: () => Promise<void> }) {
  const [mode, setMode] = useState<"in" | "register">("in");
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | undefined>(notice);
  useEffect(() => {
    api<{ registration: boolean }>("/auth/options").then((o) => setOpen(o.registration), () => setOpen(false));
  }, []);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = { username: String(form.get("username") ?? "").trim(), password: String(form.get("password") ?? "") };
    setBusy(true);
    setError(null);
    try {
      if (mode === "register") {
        if (body.password !== form.get("confirm")) throw new Error("The two passwords differ.");
        await api("/auth/register", { method: "POST", body });
      }
      await api("/auth/browser-login", { method: "POST", body });
      await done();
    } catch (e) {
      setError(e instanceof Error && !("status" in e) ? e.message : message(e));
      setBusy(false);
    }
  }
  return (
    <div className="auth">
      <div className="auth-tools"><ThemeSwitch /></div>
      <form className="card" onSubmit={submit} aria-labelledby="auth-title">
        <Brand />
        <h1 id="auth-title">{mode === "in" ? "Sign in" : "Create an account"}</h1>
        {mode === "in" && !notice && <p className="muted" style={{ margin: 0 }}>Orders, kitchen, stock, team and planning in one place.</p>}
        {info && <Notice tone="info">{info}</Notice>}
        {error && <Notice tone="bad">{error}</Notice>}
        <Field label="Username"><input name="username" autoComplete="username" required maxLength={100} pattern="[a-zA-Z0-9_.@\-]+" autoFocus /></Field>
        <Field label="Password" hint={mode === "register" ? "At least 12 characters." : undefined}>
          <input name="password" type="password" autoComplete={mode === "in" ? "current-password" : "new-password"} required minLength={mode === "register" ? 12 : 1} maxLength={256} />
        </Field>
        {mode === "register" && <Field label="Repeat password"><input name="confirm" type="password" autoComplete="new-password" required minLength={12} maxLength={256} /></Field>}
        <Button variant="primary" type="submit" busy={busy}>{mode === "in" ? "Sign in" : "Create account and sign in"}</Button>
        {open && (
          <Button type="button" variant="ghost" onClick={() => { setMode(mode === "in" ? "register" : "in"); setError(null); setInfo(undefined); }}>
            {mode === "in" ? "New here? Create an account" : "I already have an account"}
          </Button>
        )}
        <p className="muted" style={{ margin: 0, fontSize: ".82rem" }}>You stay signed in for up to 8 hours. Sign out on a shared device.</p>
      </form>
    </div>
  );
}

function Shell({ me, refresh, signedOut }: { me: Me; refresh: () => Promise<void>; signedOut: () => void }) {
  const current = me.memberships.find((m) => m.id === me.restaurant_id) ?? null;
  const role = current?.role ?? null;
  // Kept page state belongs to one restaurant; switching restaurant forgets it.
  setMemoScope(current?.id ?? null);
  const admin = me.platform_admin === true;
  const items = useMemo(() => allowed(role, admin), [role, admin]);
  const [address, go] = useRoute();
  const [route, query = ""] = address.split("?");
  const [folded, setFolded] = useState<Record<string, boolean>>({});
  const [drawer, setDrawer] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [switching, setSwitching] = useState<string | null>(null);
  const page = items.some((i) => i.id === route) ? route : home(role, admin);
  const title = useRef<string>("");
  const session: Session = { me, current, role, refresh };
  const known = items.find((i) => i.id === route);
  const menu = useGlide<HTMLElement>("[aria-current=page]", page, folded, collapsed, drawer, items);
  usePointerLight();

  useEffect(() => {
    const label = items.find((i) => i.id === page)?.label ?? "";
    document.title = `${label} · L'Atelier`;
    if (title.current && title.current !== page) document.getElementById("page-title")?.focus();
    title.current = page;
  }, [page, items]);

  async function choose(id: number) {
    setSwitching(null);
    try {
      await api("/auth/restaurant", { method: "POST", body: { restaurant_id: id } });
      await refresh();
    } catch (e) {
      setSwitching(message(e));
    }
  }
  async function logout() {
    try {
      await api("/auth/logout", { method: "POST" });
    } finally {
      signedOut();
    }
  }
  const groups = [...new Set(items.map((i) => i.group))];
  const Module = MODULE[page];
  const here = items.find((i) => i.id === page);
  // A long menu folds the sections used least; the section of the open page always stays open.
  const foldable = groups.length > 2 && items.length > 10;
  const isOpen = (group: string) => !foldable || group === here?.group || !(folded[group] ?? (group === "Business Insights" || group === "Settings"));
  useEffect(() => {
    if (!drawer) return;
    const close = (e: KeyboardEvent) => { if (e.key === "Escape") setDrawer(false); };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [drawer]);
  return (
    <SessionContext.Provider value={session}>
      <a className="skip" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById("page-title")?.focus(); }}>Skip to content</a>
      <header className="topbar">
        <Brand />
        <Button aria-expanded={drawer} aria-controls="sidebar" onClick={() => setDrawer(!drawer)}><Icon name="menuIcon" />Menu</Button>
      </header>
      <div className={"shell" + (collapsed ? " collapsed" : "")}>
        {drawer && <div className="scrim" aria-hidden="true" onClick={() => setDrawer(false)} />}
        <nav ref={menu} id="sidebar" className={"sidebar glide" + (drawer ? " open" : "")} aria-label="Main">
          <Brand />
          {me.memberships.length > 0 && (
            <label className="restaurant-pick">
              <span className="label" aria-hidden="true">Restaurant</span>
              <select value={current?.id ?? ""} onChange={(e) => void choose(Number(e.target.value))} aria-label="Restaurant">
                {!current && <option value="">Choose a restaurant</option>}
                {me.memberships.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
              </select>
            </label>
          )}
          {switching && <Notice tone="bad">{switching}</Notice>}
          {groups.map((group) => {
            const pages = items.filter((i) => i.group === group);
            // A section with one page of the same name is a single link; the others list their pages under the section's name.
            const single = pages.length === 1 && pages[0].label === group;
            return (
              <div className={"nav-group" + (single ? " single" : "")} key={group} role={single ? undefined : "group"} aria-label={single ? undefined : group}>
                {!single && (foldable
                  ? <button type="button" className="nav-head" aria-expanded={isOpen(group)} disabled={group === here?.group} onClick={() => setFolded({ ...folded, [group]: isOpen(group) })}>{group}<Icon name="expand" /></button>
                  : <span className="nav-head">{group}</span>)}
                {(isOpen(group) || collapsed) && pages.map((i) => (
                  <a key={i.id} className="nav-link" href={"#/" + i.id} title={collapsed ? `${i.label}: ${i.why}` : i.why} aria-current={i.id === page ? "page" : undefined}
                    onClick={() => { go(i.id); setDrawer(false); }}><Icon name={i.id} /><span className="nav-label">{i.label}</span></a>
                ))}
              </div>
            );
          })}
          <div className="bottom">
            <Button className="collapse-btn" aria-pressed={collapsed} onClick={() => setCollapsed(!collapsed)} title={collapsed ? "Expand the menu" : undefined}>
              <Icon name={collapsed ? "expand" : "collapse"} /><span className="collapse-text">Collapse menu</span>{collapsed && <span className="sr-only">Expand menu</span>}
            </Button>
          </div>
        </nav>
        <main id="main">
          <header className="appbar">
            <div className="crumbs">{[current?.name, here && here.group !== here.label ? here.group : null].filter(Boolean).map((c) => <Fragment key={c}><span className="crumb" title={c!}>{c}</span><span aria-hidden="true" className="crumb-sep">/</span></Fragment>)}{here && <strong>{here.label}</strong>}</div>
            <div className="appbar-tools">
              <CommandBar items={items} go={go} />
              {role && role !== "kitchen_staff" && page !== "orders" && <a className="btn btn-primary take-order" href="#/orders"><Icon name="new-restaurant" /><span>Take an order</span></a>}
              <ThemeSwitch />
              <div className="profile">
                <span className="avatar" aria-hidden="true">{me.username.slice(0, 1).toUpperCase()}</span>
                <span className="profile-text"><strong>{me.username}</strong><span>{role ? words(role) : admin ? "Platform administrator" : "No restaurant"}</span></span>
              </div>
              <Button variant="ghost" onClick={() => void logout()} title="Sign out"><Icon name="signout" /><span>Sign out</span></Button>
            </div>
          </header>
          <div className="content">
            {route && !known && route !== page && <Notice tone="warn">That page is not available for your role. Showing your start page instead.</Notice>}
            {!current && me.memberships.length > 0 && <Notice tone="info">Choose a restaurant in the menu to see its records.</Notice>}
            <Suspense fallback={<Loading />}>
              {/* Remount every page when the restaurant changes, so nothing from the previous restaurant stays on screen. */}
              <Module key={`${current?.id ?? 0}:${page}:${query}`} route={page} />
            </Suspense>
          </div>
        </main>
      </div>
    </SessionContext.Provider>
  );
}
