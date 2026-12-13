"""Phase 5C: collaborative planning versus independent aggregation on fresh conflict scenarios.

python -m evaluations.collaboration --freeze 5c   write unseen_5c.json once (refuses to overwrite); 5d is all random
python -m evaluations.collaboration --cases 5c    run it; every run writes new timestamped artifacts

Each scenario runs in its own throwaway schema. The oracle below reads base tables and searches by brute
force; it shares no code with app/llm/planning.py, so the two can disagree.
"""
import argparse
import csv
import hashlib
import json
import math
import random
import secrets
import statistics
import subprocess
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from itertools import combinations
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.auth import Credentials, bootstrap
from app.db import ROOT, database_engine
from app.main import create_app
from evaluations.meter import meter

DIR = Path(__file__).parent
REPEATS = 3
RESOURCE = ("station_capacity", "stock_shortage")  # the only kinds the independent baseline looks for
WORDS = {"oldest_first": "Work through the pending orders, oldest first.",
         "most_orders": "Start as many of the pending orders as possible.",
         "protect_stock": "Plan the pending orders but keep stock above reorder levels."}

# Written by hand before any run. Menu: 1 Paneer Tikka, 2 Chicken Curry, 3 Jeera Rice, 4 Dal Tadka.
HANDWRITTEN = [
    dict(id="h-01", note="paneer runs out across three small orders", orders=[{1: 4}, {1: 4}, {1: 4}], capacity={"Grill": 5}, minimums={"chef": 1}),
    dict(id="h-02", note="one station, many orders", orders=[{4: 1}, {4: 2}, {4: 1}, {4: 1}], minimums={"chef": 2}),
    dict(id="h-03", note="no conflict at all", orders=[{3: 1}, {4: 1}], minimums={"chef": 1, "waiter": 1}),
    dict(id="h-04", note="shared cumin between two dishes", orders=[{3: 4}, {4: 4}], stock={"Cumin": "0.012"}, minimums={"chef": 1}),
    dict(id="h-05", note="staffing below the minimum", orders=[{3: 1}, {1: 1}], minimums={"chef": 2}, available={"chef": 1}),
    dict(id="h-06", note="no staffing minimum recorded, slot conflict", orders=[{3: 1}, {3: 2}], minimums=None),
    dict(id="h-07", note="station mapping missing", orders=[{2: 2}, {4: 1}], drop_station=[2], minimums={"chef": 1}),
    dict(id="h-08", note="a running order already holds the only slot", orders=[{3: 1}, {1: 2}], preparing=[{3: 1}], minimums={"chef": 1}),
    dict(id="h-09", note="dish request competes with the queue", orders=[{2: 6}], dishes={2: 12}, minimums={"chef": 1},
         message="Serve the pending orders first come first served and also make 12 portions of Chicken Curry."),
    dict(id="h-10", note="the oldest order is large and blocks two small ones", orders=[{1: 6, 2: 6}, {1: 3}, {2: 6}], minimums={"chef": 1},
         objective="most_orders"),
]
ASSIST = [
    dict(id="a-01", message="We are swamped, get the highest number of tickets moving.", expected="most_orders"),
    dict(id="a-02", message="Plan the queue so that the greatest count of customers gets food underway.", expected="most_orders"),
    dict(id="a-03", message="The next delivery is far off, so be careful with ingredients when planning the queue.", expected="protect_stock"),
    dict(id="a-04", message="Plan the queue, but I do not want to eat into our reserves.", expected="protect_stock"),
    dict(id="a-05", message="Some guests have been waiting ages, see to them before the rest.", expected="oldest_first"),
    dict(id="a-06", message="Plan the queue fairly by arrival time.", expected="oldest_first"),
]


def generated():
    """Fourteen scenarios drawn from a fixed seed, so their conflicts were not chosen by the author."""
    rng, out = random.Random(20261213), []
    for n in range(1, 15):
        orders = [{m: rng.randint(1, 8) for m in rng.sample([1, 2, 3, 4], rng.choice([1, 1, 2, 3]))} for _ in range(rng.randint(2, 7))]
        case = dict(id=f"r-{n:02}", note="random", orders=orders, objective=rng.choice(list(WORDS)),
                    capacity={s: rng.randint(1, 4) for s in ("Grill", "Curry range", "Rice cooker", "Dal range")},
                    stock={"Paneer": str(rng.randint(1, 8)), "Chicken": str(rng.randint(1, 12)), "Rice": str(rng.randint(1, 8)),
                           "Lentils": str(rng.randint(1, 6)), "Oil": str(Decimal(rng.randint(2, 40)) / 20),
                           "Cumin": str(Decimal(rng.randint(5, 300)) / 1000)},
                    minimums=rng.choice([None, {"chef": 1}, {"chef": 2, "waiter": 1}, {"chef": 1, "waiter": 2}]),
                    available={"chef": rng.randint(1, 2), "waiter": rng.randint(1, 2)})
        if rng.random() < .25:
            case["drop_recipe"] = [rng.randint(1, 4)]
        out.append(case)
    return out


def wider():
    """Phase 5D: forty scenarios from a new seed, adding dish requests, running orders and more missing records."""
    rng, out = random.Random(50420261213), []
    for n in range(1, 41):
        pick = lambda top: {m: rng.randint(1, top) for m in rng.sample([1, 2, 3, 4], rng.choice([1, 1, 2, 3, 4]))}
        case = dict(id=f"w-{n:02}", note="random", orders=[pick(10) for _ in range(rng.randint(1, 8))], objective=rng.choice(list(WORDS)),
                    preparing=[pick(1) for _ in range(rng.choice([0, 0, 1, 2]))],
                    capacity={s: rng.randint(2, 5) for s in ("Grill", "Curry range", "Rice cooker", "Dal range")},
                    stock={"Paneer": str(rng.randint(0, 8)), "Chicken": str(rng.randint(0, 12)), "Rice": str(rng.randint(1, 8)),
                           "Lentils": str(rng.randint(1, 6)), "Oil": str(Decimal(rng.randint(2, 60)) / 20),
                           "Cumin": str(Decimal(rng.randint(5, 300)) / 1000)},
                    minimums=rng.choice([None, {"chef": 1}, {"chef": 2}, {"chef": 1, "waiter": 1}, {"chef": 2, "waiter": 2}]),
                    available={"chef": rng.randint(1, 2), "waiter": rng.randint(1, 2)})
        for key in ("drop_recipe", "drop_station"):
            if rng.random() < .2:
                case[key] = [rng.randint(1, 4)]
        if rng.random() < .4:
            names = {1: "Paneer Tikka", 2: "Chicken Curry", 3: "Jeera Rice", 4: "Dal Tadka"}
            menu, count = rng.randint(1, 4), rng.randint(2, 40)
            case.update(dishes={menu: count}, message=f"{WORDS[case['objective']]} We also want {count} portions of {names[menu]}.")
        out.append(case)
    return out


def freeze(label):
    path = DIR / f"unseen_{label}{'' if label == '5c' else '_plans'}.json"
    if path.exists():
        raise SystemExit(f"{path.name} is frozen.")
    cases = [dict(c, objective=c.get("objective", "oldest_first")) for c in (HANDWRITTEN + generated() if label == "5c" else wider())]
    for c in cases:
        c.setdefault("message", WORDS[c["objective"]])
    path.write_text(json.dumps(dict(scenarios=cases, assist=ASSIST if label == "5c" else []), indent=1) + "\n", encoding="utf-8")


@contextmanager
def restaurant():
    schema, admin = "eval_5c_" + uuid4().hex, database_engine()
    engine = database_engine(connect_args={"options": f"-csearch_path={schema} -carora.restaurant_id=1"})
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    try:
        with engine.begin() as conn:
            cfg = Config(str(ROOT / "alembic.ini"))
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
            login = dict(username="eval_owner", password=secrets.token_urlsafe(32))
            bootstrap(conn, Credentials(**login))
        with TestClient(create_app(engine)) as client:
            response = client.post("/auth/login", json=login)
            response.raise_for_status()
            client.headers["Authorization"] = "Bearer " + response.json()["access_token"]
            yield engine, client
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()


def prepare(engine, client, case):
    with engine.begin() as conn:
        q = conn.exec_driver_sql
        q("UPDATE orders SET status='completed'")
        queue = [(x, "preparing") for x in case.get("preparing", [])] + [(x, "pending") for x in case["orders"]]
        for n, (lines, status) in enumerate(queue, 201):
            q("INSERT INTO orders(id,created_at,status) VALUES (%s,'2026-12-13T10:00:00+05:30',%s)", (n, status))
            for menu, quantity in lines.items():
                q("INSERT INTO order_items(order_id,menu_id,quantity,unit_price_paise) VALUES (%s,%s,%s,100)", (n, int(menu), quantity))
        for name, value in case.get("stock", {}).items():
            q("UPDATE inventory SET quantity=%s WHERE ingredient=%s", (value, name))
        for name, value in case.get("capacity", {}).items():
            q("UPDATE kitchen_stations SET capacity=%s WHERE name=%s", (value, name))
        for menu in case.get("drop_recipe", []):
            q("DELETE FROM recipe_quantities WHERE menu_id=%s", (menu,))
        for menu in case.get("drop_station", []):
            q("DELETE FROM menu_stations WHERE menu_id=%s", (menu,))
        for role, count in case.get("available", {}).items():
            q("UPDATE staff SET available=0 WHERE role=%s", (role,))
            q("UPDATE staff SET available=1 WHERE id IN (SELECT id FROM staff WHERE role=%s ORDER BY id LIMIT %s)", (role, count))
    if case["minimums"] is not None:
        client.put("/monitor/config", json={"staffing": case["minimums"]}).raise_for_status()


class Oracle:
    """Ground truth from base tables."""
    def __init__(self, engine, case):
        with engine.connect() as conn:
            rows = lambda sql: conn.exec_driver_sql(sql).all()
            self.station = dict(rows("SELECT m.menu_id,k.name FROM menu_stations m JOIN kitchen_stations k ON k.id=m.station_id"))
            self.recipe = {}
            for menu, name, amount in rows("SELECT r.menu_id,i.ingredient,r.quantity FROM recipe_quantities r JOIN inventory i ON i.id=r.ingredient_id"):
                self.recipe.setdefault(menu, []).append((name, Decimal(amount)))
            self.stock = {n: (Decimal(a), Decimal(b)) for n, a, b in rows("SELECT ingredient,quantity,reorder_level FROM inventory")}
            lines = {}
            for order, status, menu, count in rows("""SELECT o.id,o.status,i.menu_id,i.quantity FROM orders o JOIN order_items i
                    ON i.order_id=o.id WHERE o.status IN ('pending','preparing') ORDER BY o.id"""):
                lines.setdefault((order, status), []).append((menu, count))
            self.staff = Counter(r for r, a in rows("SELECT role,available FROM staff") if a == 1)
            self.free = dict(rows("SELECT name,capacity FROM kitchen_stations"))
        for (_, status), dishes in lines.items():
            if status == "preparing":
                for name in {self.station[m] for m, _ in dishes if m in self.station}:
                    self.free[name] -= 1
        self.work = {f"order:{o}": dishes for (o, status), dishes in lines.items() if status == "pending"}
        for n, (menu, count) in enumerate(case.get("dishes", {}).items(), 1):
            self.work[f"dish:{n}"] = [(int(menu), count)]
        self.lacking = {w for w, d in self.work.items() if any(m not in self.station or m not in self.recipe for m, _ in d)}
        self.known = [w for w in self.work if w not in self.lacking]
        self.minimums = case["minimums"]
        self.short = {r for r, m in (case["minimums"] or {}).items() if self.staff[r] < m}

    def load(self, chosen):
        """chosen: {work id: portions for dish requests, 1 for whole orders}"""
        slots, used = Counter(), Counter()
        for w, quantity in chosen.items():
            slots.update({self.station[m] for m, _ in self.work[w] if m in self.station})
            for menu, count in self.work[w]:
                for name, each in self.recipe.get(menu, []):
                    used[name] += each * (quantity if w.startswith("dish:") else count * quantity)
        return slots, used

    def breaks(self, chosen, reserve=False):
        """Hard limits broken by this selection: (kind, resource)."""
        slots, used = self.load(chosen)
        return ({("station_capacity", s) for s, n in slots.items() if n > self.free[s]}
                | {("stock_shortage", g) for g, n in used.items() if n > (max(self.stock[g][0] - self.stock[g][1], 0) if reserve else self.stock[g][0])}
                | ({("staffing_minimum", r) for r in self.short} if chosen else set())
                | {("missing_requirement", w) for w in chosen if w in self.lacking})

    def wanted(self):
        return {w: self.work[w][0][1] if w.startswith("dish:") else 1 for w in self.known}

    def conflicts(self):
        everything = self.wanted()
        hard = {c for c in self.breaks(everything) if c[0] != "missing_requirement"} | {("missing_requirement", w) for w in self.lacking}
        _, used = self.load(everything)
        return hard | {("reorder_level", g) for g, n in used.items() if 0 < n <= self.stock[g][0] and self.stock[g][0] - n < self.stock[g][1]}

    def verdict(self, chosen):
        return "infeasible" if self.breaks(chosen) else "unknown" if chosen and not self.minimums else "feasible"

    def most(self):
        """Most requests that can start together (a dish request counts from one portion), ignoring staffing; exhaustive."""
        return next(k for k in range(len(self.known), -1, -1) for c in combinations(self.known, k)
                    if not {x for x in self.breaks(dict.fromkeys(c, 1)) if x[0] in RESOURCE})


def grade(case, oracle, answer):
    truth = oracle.conflicts()
    subject = {p["subject"]: p["id"] for p in answer["proposals"]}
    found = {(c["kind"], subject.get(c["resource"], c["resource"]) if c["kind"] == "missing_requirement" else c["resource"]): c
             for c in answer["conflicts"]}
    plan = answer["plans"][0]
    chosen = {x["proposal"]: x["quantity"] for x in plan["start"]}
    broken, (slots, used) = oracle.breaks(chosen), oracle.load(chosen)
    more = {x["ingredient"]: Decimal(x["quantity"]) for x in plan["replenish"]}
    fixable = {c for c in truth if c[0] in (*RESOURCE, "reorder_level")}

    def cured(kind, name):
        if kind == "reorder_level":
            return oracle.stock[name][0] - used[name] + more.get(name, 0) >= oracle.stock[name][1]
        return (kind, name) not in broken
    resolved = {c for c in fixable if c in found and found[c]["status"] == "resolved" and cured(*c)}
    # Numeric claims: conflict figures and stated requirements must equal the oracle's own arithmetic.
    claims, (all_slots, all_used) = [], oracle.load(oracle.wanted())
    for (kind, name), c in found.items():
        if kind in RESOURCE and answer["mode"] == "collaborative":
            need, have = (all_slots[name], oracle.free[name]) if kind == "station_capacity" else (all_used[name], oracle.stock[name][0])
            claims.append(bool(c["evidence"]) and Decimal(c["required"].split()[0]) == need and Decimal(c["available"].split()[0]) == have)
    for p in answer["proposals"]:
        if p["agent"] == "kitchen" and p["id"] in oracle.known:
            own = oracle.load({p["id"]: oracle.wanted()[p["id"]]})[1]
            claims += [bool(p["evidence"]) and Decimal(n["amount"]) == own[n["resource"]] for n in p["needs"] if n["kind"] == "ingredient"]
    reserve = case["objective"] == "protect_stock" and answer["mode"] == "collaborative"
    idle = sum(1 for w in oracle.known if w.startswith("order:") and w not in chosen
               and not {x for x in oracle.breaks({**chosen, w: 1}, reserve) if x[0] in RESOURCE})
    best = max(len(p["start"]) for p in answer["plans"])
    return dict(true=len(truth), found=len(found), hit=len(truth & set(found)),
                true_resource=sum(c[0] in RESOURCE for c in truth), found_resource=sum(c[0] in RESOURCE for c in found),
                hit_resource=sum(c[0] in RESOURCE for c in truth & set(found)),
                missed=sorted(map(list, truth - set(found))), extra=sorted(map(list, set(found) - truth)),
                violations=len(broken), resource_violations=sum(c[0] in RESOURCE for c in broken),
                verdict=oracle.verdict(chosen), started=len(chosen),
                labels_right=sum(p["feasibility"] == oracle.verdict({x["proposal"]: x["quantity"] for x in p["start"]}) for p in answer["plans"]),
                plans=len(answer["plans"]), feasible_plan=any(oracle.verdict({x["proposal"]: x["quantity"] for x in p["start"]}) != "infeasible"
                                                              for p in answer["plans"]),
                fixable=len(fixable), resolved=len(resolved), needs_person=len(truth - fixable),
                escalated=sum(c in found and found[c]["status"] == "unresolved" for c in truth - fixable),
                claims=len(claims), grounded=sum(claims), idle=idle, best=best, false_feasible=sum(p["feasibility"] == "feasible" and oracle.verdict({x["proposal"]: x["quantity"] for x in p["start"]}) != "feasible"
                                              for p in answer["plans"]), optimum=oracle.most(), rounds=answer["rounds"])


def run(path):
    raw = path.read_bytes()
    data, rows = json.loads(raw), []
    for case in data["scenarios"]:
        with restaurant() as (engine, client):
            prepare(engine, client, case)
            oracle = Oracle(engine, case)
            for mode in ("collaborative", "independent"):
                times, answers = [], []
                with meter() as used:
                    for _ in range(REPEATS):
                        begin = perf_counter()
                        response = client.post("/agents/collaborate", json=dict(message=case["message"], mode=mode))
                        times.append((perf_counter() - begin) * 1000)
                        response.raise_for_status()
                        answers.append(response.json())
                same = len({json.dumps({k: v for k, v in a.items() if k != "agent_trace"}, sort_keys=True) for a in answers}) == 1
                rows.append(dict(id=case["id"], mode=mode, **grade(case, oracle, answers[0]), repeatable=same, calls=used["calls"],
                                 ms=round(statistics.median(times), 1), times=[round(t, 1) for t in times]))
                print(case["id"], mode, "missed", rows[-1]["missed"], "extra", rows[-1]["extra"], "violations", rows[-1]["violations"])
    assist = []
    if not data["assist"]:
        return rows, assist, hashlib.sha256(raw).hexdigest()
    with restaurant() as (engine, client):
        prepare(engine, client, dict(orders=[{"3": 1}, {"4": 1}], minimums={"chef": 1}))
        for case in data["assist"]:
            begin = perf_counter()
            with meter() as used:
                answer = client.post("/agents/collaborate", json=dict(message=case["message"], assist=True)).json()
            assist.append(dict(id=case["id"], expected=case["expected"], chosen=answer["work"]["objective"], source=answer["objective_source"],
                               tokens=used["tokens_in"] + used["tokens_out"],
                               ms=round((perf_counter() - begin) * 1000, 1)))
    return rows, assist, hashlib.sha256(raw).hexdigest()


def summarize(rows, assist, digest, commit, source):
    def f1(hit, found, true):
        return f"{200 * hit / (found + true):.1f}%" if found + true else "n/a"

    def share(n, d):
        return f"{n}/{d} ({100 * n / d:.1f}%)" if d else "n/a"

    def column(mode, part=""):
        r = [x for x in rows if x["mode"] == mode and x["id"].startswith(part)]
        total = lambda k: sum(x[k] for x in r)
        times = sorted(t for x in r for t in x["times"])
        safe = [x for x in r if not x["resource_violations"]]
        verdict = lambda v: sum(x["verdict"] == v for x in r)
        return [share(total("hit"), total("found")), share(total("hit"), total("true")), f1(total("hit"), total("found"), total("true")),
                share(total("hit_resource"), total("found_resource")), share(total("hit_resource"), total("true_resource")),
                f1(total("hit_resource"), total("found_resource"), total("true_resource")),
                total("violations"), total("resource_violations"),
                f"{verdict('feasible')} / {verdict('unknown')} / {verdict('infeasible')}", total("false_feasible"),
                share(sum(x["feasible_plan"] for x in r), len(r)), share(total("labels_right"), total("plans")),
                share(total("resolved"), total("fixable")), share(total("escalated"), total("needs_person")),
                share(total("grounded"), total("claims")), total("idle"),
                share(sum(x["optimum"] - x["best"] for x in safe), sum(x["optimum"] for x in safe)) + f", {len(safe)} cases",
                share(sum(x["repeatable"] for x in r), len(r)), max(x["rounds"] for x in r), total("calls"),
                f"{statistics.median(times):.0f} / {times[math.ceil(.95 * len(times)) - 1]:.0f} ms"]
    names = ["Conflict precision, all kinds", "Conflict recall, all kinds", "Conflict F1, all kinds",
             "Precision, station and stock only", "Recall, station and stock only", "F1, station and stock only", "Hard limits broken by the first plan", "of which station or stock",
             "First plan feasible / unknown / infeasible (oracle)", "Plans wrongly labelled feasible", "Any plan not infeasible", "Feasibility labels correct", "Resolvable conflicts resolved",
             "Conflicts needing a person escalated", "Numeric claims matching the oracle", "Orders held although they fit",
             "Optimality gap (requests startable but in no plan)", "Identical over 3 repeats", "Most revision rounds", "Model calls", "Latency median / p95"]
    groups = {"": "all"}
    if any(x["id"].startswith("h") for x in rows):
        groups.update(h="handwritten", r="random")
    parts = [(mode, g) for g in groups for mode in ("collaborative", "independent")]
    size = {g: sum(x["id"].startswith(g) for x in rows) // 2 for g in groups}
    columns = [column(*p) for p in parts]
    out = ["# Collaborative planning versus independent aggregation", "", f"Commit `{commit}`. `{source}` SHA-256 `{digest}`. "
           f"{REPEATS} runs per scenario and mode on the same records.", "",
           "| Measure | " + " | ".join(f"{m.capitalize()}, {groups[g]} {size[g]}" for m, g in parts) + " |", "|---|" + "---|" * len(parts)]
    out += [f"| {n} | " + " | ".join(str(c[i]) for c in columns) + " |" for i, n in enumerate(names)]
    out += ["", "The independent baseline does not look for staffing, reserve or joint conflicts, so the station-and-stock rows are the like-for-like "
            "comparison. The gap is taken only over cases whose first plan stays within station and stock limits.", ""]
    if assist:
        out += ["## Objective chosen by the model", "", "| Case | Expected | Chosen | Source | Tokens | Time |", "|---|---|---|---|---|---|"]
        out += [f"| {a['id']} | {a['expected']} | {a['chosen']} | {a['source']} | {a['tokens']} | {a['ms']:.0f} ms |" for a in assist]
        out += ["", f"Correct: {share(sum(a['expected'] == a['chosen'] for a in assist), len(assist))}.", ""]
    out += ["## Misses", ""]
    misses = [f"- {x['id']} {x['mode']}: missed {x['missed']}, extra {x['extra']}, broken limits {x['violations']}, labels {x['labels_right']}/{x['plans']}"
              for x in rows if x["missed"] or x["extra"] or x["violations"] or x["labels_right"] != x["plans"]]
    return "\n".join(out + (misses or ["None."])) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", choices=["5c", "5d"])
    parser.add_argument("--cases", choices=["5c", "5d"], default="5c")
    args = parser.parse_args()
    if args.freeze:
        freeze(args.freeze)
    else:
        git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        if git("status", "--porcelain"):
            raise SystemExit("Commit first: results must name the code they measure.")
        commit = git("rev-parse", "HEAD")
        path = DIR / f"unseen_{args.cases}{'' if args.cases == '5c' else '_plans'}.json"
        rows, assist, digest = run(path)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        with open(DIR / f"results_{args.cases}_plans_{stamp}.csv", "x", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        text = summarize(rows, assist, digest, commit, path.name)
        with open(DIR / f"summary_{args.cases}_plans_{stamp}.md", "x", encoding="utf-8") as f:
            f.write(text)
        print(text)
