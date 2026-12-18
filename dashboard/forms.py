"""Form settings that survive a visit to another page, and a plain summary of what a simulated result rests on."""
import streamlit as st


def restore(name, defaults, options=None):
    """Streamlit forgets a form when another page opens, but the result stays. Refill the form from the settings of that run."""
    state = st.session_state
    for key, value in {**defaults, **state.get(name, {})}.items():
        state.setdefault(key, value)
    for key, allowed in (options or {}).items():
        if state[key] not in allowed:
            state[key] = defaults[key]


def keep(name, defaults):
    st.session_state[name] = {key: st.session_state[key] for key in defaults}


def preset_name(preset):
    return preset.replace("_", " ").capitalize()


def evaluated(question, strategies):
    """The exact scenario behind a result, from the result itself and not from the form."""
    s = question["scenario"]
    rate = f", {s['arrivals_per_hour']:g} orders an hour" if s["arrivals_per_hour"] else ""
    return (f"{preset_name(question['preset'])}{rate}, {s['minutes']} minutes, {len(question['seeds'])} random seeds, "
            f"current strategy {strategies[question['current_policy']]}")


def explain(result, titles, strategies):
    """Current and recommended strategy, benefit, drawbacks, limits and basis."""
    question, advice = result["question"], result["recommendation"]
    # On "human_review" the candidate did best, but a limit or a missing record means that nothing is recommended.
    chosen = next((c for c in result["candidates"] if c["key"] == advice["candidate"]), None) if advice["status"] in ("recommended", "human_review") else None
    title = (titles.get(chosen["key"]) or chosen["title"]) if chosen else ""
    recommended = (title if advice["status"] == "recommended" else f"None. {title} did best in simulation, but a person needs to decide; the figures below are for it."
                   if chosen else "None. Keep the current strategy or ask a person to decide.")
    st.caption(f"Results for: {evaluated(question, strategies)}. Submit the form again to apply any change made above.")
    gains = [d for d in (advice["confirmation"] or (chosen or {}).get("differences", [])) if d["effect"] == "better"]
    limits = [f"{show['mean']:g} {text}" for key, text in (("blocked_at_end", "orders blocked at the end"), ("shortage_ingredients", "ingredients ran short"))
              if (show := (chosen or result["candidates"][0])["summary"].get(key)) and show["mean"]]
    rows = [("Current strategy", strategies[question["current_policy"]] + ". Assumed: how the kitchen chooses today is not recorded."),
            ("Recommended strategy", recommended),
            ("Expected benefit", "; ".join(f"{d['label']} {d['change']:+g} ({d['low']:+g} to {d['high']:+g})" for d in gains if chosen) or "None that is clear in simulation."),
            ("Drawbacks", "; ".join(advice["trade_offs"]) or ("None measured in simulation." if chosen else "Not applicable.")),
            ("Resource limits", "; ".join(limits) + ", on average." if limits else "No stock or staffing limit stopped an order."),
            ("Basis", "Simulated from today's records" + (" with assumed orders or resources" if result["synthetic"] else "") + ". Not observed in the restaurant."),
            ("Preparation times", "The menu's recorded minutes, not measured times. See Restaurant Setup, Data quality and readiness.")]
    st.table({"Answer": dict(rows)})  # unlike st.dataframe, this wraps long text
