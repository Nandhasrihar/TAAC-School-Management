"""Aggregations shared by all modules, so figures always reconcile."""
import pandas as pd

from .anomaly_detection import ALERT_SCORE


def safe_div(a, b):
    return a / b if b else 0.0


def alerts(fuel):
    return fuel[fuel.risk_score >= ALERT_SCORE].sort_values(["risk_score", "transaction_datetime"], ascending=False)


def kpis(m):
    f, t = m.fuel, m.trips
    spend, litres, km = f.total_cost.sum(), f.litres_filled.sum(), t.actual_distance_km.sum()
    measured = f.dropna(subset=["kmpl"])
    return {
        "buses": len(m.buses), "spend": spend, "litres": litres, "km": km, "trips": len(t),
        "kmpl": safe_div(measured.km_since_fill.sum(), measured.litres_filled.sum()),
        # Fill-to-fill basis: the first fill of each bus has no distance, so it is excluded from both sides.
        "cost_per_km": safe_div(measured.total_cost.sum(), measured.km_since_fill.sum()),
        "alerts": len(alerts(f)), "alert_buses": alerts(f).bus_id.nunique(),
        "overcharge": f.overcharge.sum(), "excess_value": f.excess_value.sum(),
        "route_alerts": int(t.route_alert.sum()), "idle_hours": t.idle_minutes.sum() / 60,
    }


def bus_summary(m):
    fg = m.fuel.groupby("bus_id").agg(
        fills=("transaction_id", "size"), litres=("litres_filled", "sum"), fuel_cost=("total_cost", "sum"),
        km_fuel=("km_since_fill", "sum"), excess_value=("excess_value", "sum"), overcharge=("overcharge", "sum"),
        max_risk=("risk_score", "max"), ml_flags=("ml_flag", "sum"))
    litres_measured = m.fuel.dropna(subset=["kmpl"]).groupby("bus_id").litres_filled.sum()
    fg["actual_kmpl"] = fg.km_fuel / litres_measured
    fg["alerts"] = m.fuel[m.fuel.risk_score >= ALERT_SCORE].groupby("bus_id").size()
    tg = m.trips.groupby("bus_id").agg(
        trips=("trip_id", "size"), trip_km=("actual_distance_km", "sum"), idle_min=("idle_minutes", "sum"),
        route_alerts=("route_alert", "sum"))
    out = m.buses.set_index("bus_id")[["registration_no", "make_model", "area", "route_name",
                                       "expected_mileage_kmpl"]].join(fg).join(tg)
    count_cols = ["fills", "alerts", "ml_flags", "trips", "route_alerts", "litres", "fuel_cost",
                  "excess_value", "overcharge", "trip_km", "idle_min", "max_risk"]
    out[count_cols] = out[count_cols].fillna(0)
    out["spec_gap_pct"] = (out.actual_kmpl / out.expected_mileage_kmpl - 1) * 100
    out["leakage"] = out.excess_value + out.overcharge
    return out.reset_index()


def driver_scorecard(m):
    """0-100. Penalties are rates, so drivers with different activity stay comparable."""
    t = m.trips.groupby(["driver_id", "driver_name"]).agg(
        trips=("trip_id", "size"), km=("actual_distance_km", "sum"), avg_idle=("idle_minutes", "mean"),
        avg_deviation=("distance_deviation_pct", "mean"), route_alerts=("route_alert", "sum"),
        idle_alerts=("idle_alert", "sum"))
    f = m.fuel.assign(alert=m.fuel.risk_score >= ALERT_SCORE).groupby(["driver_id", "driver_name"]).agg(
        fills=("transaction_id", "size"), fuel_alerts=("alert", "sum"),
        mismatch=("mismatch_litres", lambda v: v.abs().mean()))
    d = t.join(f, how="outer").fillna(0)
    trips, fills = d.trips.replace(0, 1), d.fills.replace(0, 1)
    d["score"] = (100
                  - (d.avg_idle - 10).clip(lower=0) * 1.5
                  - d.avg_deviation * 1.5
                  - d.route_alerts / trips * 200
                  - d.idle_alerts / trips * 100
                  - d.fuel_alerts / fills * 100
                  - d.mismatch * 3).clip(0, 100).round(1)
    d["grade"] = pd.cut(d.score, [-1, 60, 75, 90, 101], labels=["D", "C", "B", "A"], right=False).astype(str)
    return d.reset_index().sort_values("score")


def loss_breakdown(m):
    f, t, s = m.fuel, m.trips, m.settings
    price = f.price_per_litre.mean() if len(f) else 0.0
    baseline = m.fuel.groupby("bus_id").baseline_kmpl.first()
    flagged = t[t.route_alert]
    detour_litres = (flagged.extra_km / flagged.bus_id.map(baseline)).sum()
    idle_excess_h = (t.idle_minutes - s.idle_minutes).clip(lower=0).sum() / 60
    return pd.DataFrame([
        ("Price overcharge", f.overcharge.sum(), "Billing variance", "Billed price above contract x litres"),
        ("Excess fuel vs baseline", f.excess_value.sum(), "Suspected", "Litres above own-bus baseline on flagged fills"),
        ("Route detours", detour_litres * price, "Estimated", "Extra km on flagged trips / baseline km/L"),
        ("Excess idling", idle_excess_h * s.idle_litres_per_hour * price, "Assumption",
         f"Idle above {s.idle_minutes:.0f} min x {s.idle_litres_per_hour} L/h"),
    ], columns=["category", "amount", "confidence", "basis"])

