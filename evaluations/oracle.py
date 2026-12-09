"""Independent SQL oracle for the pinned 0002 seed and historical sales file."""
from collections import defaultdict

DEMO = "Synthetic demo"
SALES = "Historical Balaji sales (all dates)"


def build(conn):
    facts = defaultdict(set)
    links = {}

    def add(key, sentence, entity=None, source=DEMO):
        claim = (source, sentence)
        facts[key].add(claim)
        if entity:
            facts[f"{key}:{entity.lower()}"].add(claim)
        return claim

    query = conn.exec_driver_sql
    revenue, units, count, average = query("""
        SELECT sum(transaction_amount),sum(quantity),count(*),round(avg(transaction_amount),2) FROM balaji_sales
    """).one()
    for key, detail in [
        ("revenue", f"Total revenue was INR {revenue}."),
        ("units", f"Total units sold: {units}."),
        ("transactions", f"Recorded transactions: {count}."),
        ("average", f"Average revenue per transaction was INR {average}."),
    ]:
        add(key, detail, source=SALES)
    for name, qty in query("""SELECT item_name,sum(quantity) FROM balaji_sales GROUP BY item_name
                              ORDER BY sum(quantity) DESC FETCH FIRST 1 ROW WITH TIES"""):
        add("popular", f"{name} leads by quantity sold at {qty} units.", source=SALES)

    gaps = {}
    for name, unit, qty, level in query("SELECT ingredient,unit,quantity,reorder_level FROM inventory WHERE quantity<reorder_level"):
        gap = level - qty
        assert unit == "kg"  # All shortages in this version of the snapshot use kilograms.
        gaps[name] = gap
        balance = add("stock", f"{name} has {qty} {unit} on hand against a reorder level of {level} {unit}.", name)
        rec = add("buy", f"Replenish {name} by {gap} {unit} to reach its reorder level.", name)
        links[rec] = balance
    add("short_count", f"{len(gaps)} ingredients are below reorder level.")
    add("gap_total", f"The total shortfall is {sum(gaps.values())} kg.")
    assert gaps["Paneer"] == gaps["Chicken"]
    add("gap_compare", f"Paneer and Chicken are tied at {gaps['Paneer']} kg below threshold each.")

    free = occupied = capacity = full = 0
    for name, cap, busy in query("""SELECT k.name,k.capacity,(SELECT count(DISTINCT o.id) FROM orders o
        JOIN order_items i ON i.order_id=o.id JOIN menu_stations m ON m.menu_id=i.menu_id
        WHERE o.status='preparing' AND m.station_id=k.id) FROM kitchen_stations k"""):
        remaining = max(0, cap-busy)
        load = add("station", f"{name} is using {busy} of {cap} slots, with {remaining} free.", name)
        if not remaining:
            full += 1
            facts["full"].add(load)
            rec = add("advice", f"Wait for capacity at {name} before starting another order there.")
            links[rec] = load
        occupied += busy
        capacity += cap
        free += remaining
    add("free_total", f"There are {free} free kitchen slots.")
    add("load_pct", f"The kitchen is {100*occupied/capacity:.1f}% occupied.")
    # Verify the fixed fixture's sole pending dish has stock, a recipe and station capacity.
    pending = query("""SELECT o.id,i.quantity,r.quantity,v.quantity,k.name FROM orders o JOIN order_items i
        ON o.id=i.order_id LEFT JOIN recipe_quantities r USING(menu_id) LEFT JOIN inventory v ON v.id=r.ingredient_id
        LEFT JOIN menu_stations m USING(menu_id) LEFT JOIN kitchen_stations k ON k.id=m.station_id
        WHERE o.status='pending'""").all()
    assert pending and all(order == 3 and qty*needed <= stock and station == "Grill"
                           for order, qty, needed, stock, station in pending)
    assert facts["station:grill"].isdisjoint(facts["full"])
    add("blocked", "No pending orders are currently flagged as blocked.")
    statuses = dict(query("SELECT status,count(*) FROM orders GROUP BY status").all())
    add("orders", "Order counts by status are " + ", ".join(f"{statuses.get(s,0)} {s}" for s in
        ("pending","preparing","completed","cancelled")) + ".")
    for role, start, end, n, avail in query("""SELECT role,starts_at,ends_at,count(*),count(*) FILTER(WHERE available=1)
        FROM staff LEFT JOIN staff_shifts ON staff.id=staff_shifts.staff_id GROUP BY role,starts_at,ends_at"""):
        add("shift", f"For the {role} role ({start} to {end}), {avail} of {n} staff are marked available.", role)
    roster, available = query("SELECT count(*),sum(available) FROM staff").one()
    add("available", f"{available} staff are available in total.")
    add("roster", f"There are {roster} rostered staff.")
    add("staff_pct", f"{100*available/roster:g}% of rostered staff are available.")
    comparison = "more" if available > free else "as many" if available == free else "fewer"
    add("people_slots", f"There are {available} available people and {free} free slots ({comparison} people).")
    comparison = "more" if len(gaps) > full else "as many" if len(gaps) == full else "fewer"
    add("short_full", f"There are {len(gaps)} short ingredients and {full} full stations ({comparison} short ingredients).")
    return dict(facts), links
