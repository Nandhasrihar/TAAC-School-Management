"""Data assistant: answers common fleet questions from the loaded model. Rule-based, no language model."""
import re

from . import metrics as M
from .anomaly_detection import ALERT_SCORE

HELP = ("Ask about a bus (for example **BUS044**), **top buses**, **spend**, **losses**, **zones**, "
        "**routes**, **drivers** or **mileage**.")


def answer(question, model, report):
    q = question.lower()
    if not len(model.fuel):
        return "No fuel records match the current filters."
    found = re.search(r"bus\s*-?\s*0*(\d+)", q)
    if found:
        bus_id = f"BUS{int(found.group(1)):03d}"
        row = report[report.bus_id == bus_id]
        if row.empty:
            return f"{bus_id} is not in the current view."
        r = row.iloc[0]
        lines = [f"**{bus_id}** ({r.registration_no}): score **{r.risk_score}/100, {r.risk_level}**."]
        lines.append(f"Signals: {r.anomaly_types}." if r.anomaly_types else "No suspicious evidence.")
        if r.recommended_steps:
            lines.append(f"Next: {r.recommended_steps}")
        return "\n\n".join(lines)
    if any(w in q for w in ("top", "worst", "investigate", "risk", "theft", "alert")):
        cases = report[report.risk_score >= ALERT_SCORE].head(5)
        if cases.empty:
            return "No bus is High or Critical in this view."
        return "Check these first:\n\n" + "\n".join(
            f"- **{r.bus_id}** ({r.risk_score}): {r.anomaly_types}" for r in cases.itertuples())
    k = M.kpis(model)
    if any(w in q for w in ("loss", "leak", "waste", "overcharge")):
        return (f"Suspected excess fuel: **₹{k['excess_value']:,.0f}**. Billed above contract: "
                f"**₹{k['overcharge']:,.0f}**. The first figure needs field checks.")
    if "zone" in q:
        spend = model.fuel.groupby("area").total_cost.sum().sort_values(ascending=False)
        return "Fuel spend by zone:\n\n" + "\n".join(f"- {zone}: ₹{v:,.0f}" for zone, v in spend.items())
    if any(w in q for w in ("route", "trip", "idle", "gps")):
        return (f"**{k['route_alerts']}** of {k['trips']:,} trips deviated beyond the limit. "
                f"Total idling: **{k['idle_hours']:,.0f} hours**.")
    if "driver" in q and len(model.trips):
        d = M.driver_scorecard(model).head(3)
        return "Lowest driver scores (also reflects the assigned bus):\n\n" + "\n".join(
            f"- {r.driver_name}: {r.score:.0f}" for r in d.itertuples())
    if any(w in q for w in ("mileage", "kmpl", "km/l")):
        return f"Fleet mileage is **{k['kmpl']:.2f} km/L**, about ₹{k['cost_per_km']:.2f} per km."
    if any(w in q for w in ("spend", "cost", "fuel", "litre")):
        return f"Fuel spend is **₹{k['spend']:,.0f}** for {k['litres']:,.0f} litres."
    return HELP
