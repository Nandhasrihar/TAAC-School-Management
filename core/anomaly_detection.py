"""TAAC diesel anomaly detection engine.

Reusable without Streamlit:

    from core.anomaly_detection import analyze
    result = analyze("data/TAAC_Demo_Dataset.xlsx")
    result.bus_report

Principles
* Outputs are investigation leads about events and buses, never a finding about a person.
* Data-quality problems are reported separately and add nothing to the risk score.
* Bus and driver IDs are join keys only, never model features.
* planted_case_label / route_anomaly_planted are read only by the validation functions.
"""
from types import SimpleNamespace

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from .config import Settings

RISK_ORDER = ["Critical", "High", "Watch", "Clear"]
ALERT_SCORE = 35
SUSPICIOUS, CONTRACT, DATA = "Suspicious activity", "Contract violation", "Data quality"

# name -> (category, points, recommended step)
RULES = {
    "Excess fuel for distance": (SUSPICIOUS, 35, "Verify the pump slip and odometer; do a controlled full-tank mileage test; inspect tank and fuel lines."),
    "Same volume repeated": (SUSPICIOUS, 35, "Request pump-level logs to confirm each dispensed volume."),
    "Rapid repeat refuel": (SUSPICIOUS, 35, "Confirm why a second fill was needed; check station CCTV."),
    "Unusually frequent refuelling": (SUSPICIOUS, 20, "Reconcile each fill with the trip schedule."),
    "Unusually large fill for this bus": (SUSPICIOUS, 15, "Check the slip against the tank level before filling."),
    "Driver/provider mismatch": (SUSPICIOUS, 15, "Compare the driver log with the provider's digital record."),
    "Fuel-level drop while stationary": (SUSPICIOUS, 60, "Inspect the tank, drain plug and sensor calibration; check parking CCTV for that time."),
    "Price above contract": (CONTRACT, 40, "Reconcile with the provider agreement and request a credit note."),
    "Billed total does not match litres x price": (CONTRACT, 35, "Request a corrected invoice from the provider."),
    "Exceeds tank capacity": (DATA, 0, "Verify tank capacity in Bus_Master and whether extra containers are filled."),
    "Odometer not increasing": (DATA, 0, "Read the odometer physically and correct the entry."),
    "Odometer and GPS distance disagree": (DATA, 0, "Calibrate the odometer and GPS; check for trips missing from GPS."),
    "Odometer/GPS gap changed": (DATA, 0, "Check for untracked trips, GPS outage or an odometer entry error."),
    "Mileage far from specification": (DATA, 0, "Re-measure rated mileage with a full-tank test and update Bus_Master."),
}
ACTIONS = {name: rule[2] for name, rule in RULES.items()}
CLOSING_STEP = "Record the driver's explanation before drawing any conclusion."

FUEL_FEATURES = ["excess_pct", "excess_litres", "price_variance", "mismatch_litres", "tank_fill_ratio",
                 "litres_vs_typical", "mileage_vs_spec", "hours_since_fill", "fills_7d",
                 "idle_min_per_trip", "route_dev_pct", "odo_gps_change"]
TRIP_FEATURES = ["distance_deviation_pct", "idle_minutes", "duration_ratio"]


def risk_level(score):
    return np.select([score >= 60, score >= ALERT_SCORE, score >= 15], RISK_ORDER[:3], default="Clear")


# --------------------------------------------------------------------------- features
def _baseline(kmpl, mode):
    """Bus-wise km/L baseline that never includes the fill being judged."""
    values = kmpl.to_numpy(dtype=float)
    out = np.full(len(values), np.nan)
    for i in range(len(values)):
        others = values[:i] if mode == "historical" else np.delete(values, i)
        others = others[~np.isnan(others)]
        if len(others) >= 3:
            out[i] = np.median(others)
    return pd.Series(out, index=kmpl.index)


def _interval_trips(fuel, trips):
    """Trip distance, idling and deviation between the previous fill and each fill."""
    cols = ["trip_km", "trip_count", "idle_minutes_interval", "route_dev_pct"]
    out = pd.DataFrame(np.nan, index=fuel.index, columns=cols)
    by_bus = {b: g.sort_values("trip_end") for b, g in trips.groupby("bus_id")}
    for bus, fills in fuel.groupby("bus_id"):
        if bus not in by_bus:
            continue
        t = by_bus[bus]
        ends = t.trip_end.to_numpy()
        pos = np.searchsorted(ends, fills.transaction_datetime.to_numpy(), side="right")
        for k in range(1, len(fills)):
            window = t.iloc[pos[k - 1]:pos[k]]
            if len(window):
                out.loc[fills.index[k]] = [window.actual_distance_km.sum(), len(window),
                                           window.idle_minutes.sum(), window.distance_deviation_pct.mean()]
    return out


def engineer_fuel_features(fuel, trips, s=Settings()):
    """`fuel` needs the transaction columns plus tank capacity, expected mileage and contract price."""
    f = fuel.sort_values(["bus_id", "transaction_datetime"]).copy()
    by_bus = f.groupby("bus_id")
    f["km_since_fill"] = by_bus.odometer_km.diff()
    f["hours_since_fill"] = by_bus.transaction_datetime.diff().dt.total_seconds() / 3600
    f["kmpl"] = (f.km_since_fill / f.litres_filled).where(f.km_since_fill > 0)
    f["baseline_kmpl"] = pd.concat([_baseline(g, s.baseline_mode) for _, g in f.groupby("bus_id").kmpl])
    f["needed_litres"] = f.km_since_fill.where(f.km_since_fill > 0) / f.baseline_kmpl
    f["excess_litres"] = f.litres_filled - f.needed_litres
    f["excess_pct"] = f.excess_litres / f.needed_litres * 100
    f["mismatch_litres"] = f.driver_reported_litres - f.litres_filled
    f["price_variance"] = f.price_per_litre - f.contract_price_per_litre
    f["billing_gap"] = f.total_cost - f.litres_filled * f.price_per_litre
    f["tank_fill_ratio"] = f.litres_filled / f.tank_capacity_litres
    f["mileage_vs_spec"] = f.kmpl / f.expected_mileage_kmpl

    median = by_bus.litres_filled.transform("median")
    mad = (f.litres_filled - median).abs().groupby(f.bus_id).transform("median") * 1.4826
    f["litres_vs_typical"] = f.litres_filled / median
    f["litres_robust_z"] = (f.litres_filled - median) / mad.clip(lower=2.0)
    f["same_volume_count"] = f.groupby(["bus_id", f.litres_filled.round(2)]).transaction_id.transform("size")
    f["fills_7d"] = pd.concat([
        pd.Series(1.0, index=g.transaction_datetime).rolling("7D").sum().set_axis(g.index)
        for _, g in f.groupby("bus_id")])

    f = f.join(_interval_trips(f, trips))
    f["idle_min_per_trip"] = f.idle_minutes_interval / f.trip_count
    f["odo_gps_ratio"] = f.km_since_fill / f.trip_km
    f["bus_odo_gps_ratio"] = f.groupby("bus_id").odo_gps_ratio.transform("median")
    f["odo_gps_change"] = f.odo_gps_ratio / f.bus_odo_gps_ratio - 1
    litres_known = f.litres_filled.where(f.kmpl.notna())
    f["bus_spec_gap"] = (f.km_since_fill.where(f.kmpl.notna()).groupby(f.bus_id).transform("sum")
                         / litres_known.groupby(f.bus_id).transform("sum") / f.expected_mileage_kmpl - 1)
    return f


# --------------------------------------------------------------------------- rules
def _evidence(name, r):
    return {
        "Excess fuel for distance": f"{r.litres_filled:.1f} L filled, about {r.needed_litres:.1f} L expected for {r.km_since_fill:.0f} km (+{r.excess_pct:.0f}%)",
        "Same volume repeated": f"exactly {r.litres_filled:.2f} L recorded {r.same_volume_count:.0f} times",
        "Rapid repeat refuel": f"{r.hours_since_fill:.1f} h after the previous fill",
        "Unusually frequent refuelling": f"{r.fills_7d:.0f} fills in 7 days",
        "Unusually large fill for this bus": f"{r.litres_filled:.1f} L, {r.litres_vs_typical:.1f}x this bus's typical fill",
        "Driver/provider mismatch": f"driver {r.driver_reported_litres:.2f} L vs provider {r.litres_filled:.2f} L ({r.mismatch_litres:+.2f} L)",
        "Price above contract": f"₹{r.price_per_litre:.2f}/L billed vs ₹{r.contract_price_per_litre:.2f} contract",
        "Billed total does not match litres x price": f"total differs by ₹{r.billing_gap:+.2f}",
        "Exceeds tank capacity": f"{r.litres_filled:.1f} L into a {r.tank_capacity_litres:.0f} L tank",
        "Odometer not increasing": f"change of {r.km_since_fill:.0f} km",
        "Odometer and GPS distance disagree": f"odometer is typically {r.bus_odo_gps_ratio:.2f}x GPS trip distance",
        "Odometer/GPS gap changed": f"this interval differs {r.odo_gps_change * 100:+.0f}% from the bus's usual ratio",
        "Mileage far from specification": f"measured mileage is {r.bus_spec_gap * 100:+.0f}% vs rated",
    }[name]


def apply_fuel_rules(features, s=Settings()):
    """Statistical thresholds and contract rules. Returns scores, reasons, evidence and actions."""
    f = features.copy()
    excess = (f.excess_pct > s.excess_pct) & (f.excess_litres > s.excess_litres)
    same = f.same_volume_count >= s.identical_fills
    masks = {
        "Excess fuel for distance": excess,
        "Same volume repeated": same,
        "Rapid repeat refuel": f.hours_since_fill < s.repeat_hours,
        "Unusually frequent refuelling": f.fills_7d >= s.max_fills_7d + 1,
        "Unusually large fill for this bus": (f.litres_robust_z > 3.5) & (f.litres_vs_typical > 1.3),
        "Driver/provider mismatch": f.mismatch_litres.abs() > s.mismatch_litres,
        "Price above contract": f.price_variance > 0.01,
        "Billed total does not match litres x price": f.billing_gap.abs() > 1.0,
        "Exceeds tank capacity": f.litres_filled > f.tank_capacity_litres,
        "Odometer not increasing": f.km_since_fill <= 0,
        "Odometer and GPS distance disagree": (f.bus_odo_gps_ratio - 1).abs() > 0.25,
        "Odometer/GPS gap changed": f.odo_gps_change.abs() > 0.20,
        "Mileage far from specification": f.bus_spec_gap.abs() > 0.25,
    }
    score = np.zeros(len(f))
    hits = [[] for _ in range(len(f))]
    for name, mask in masks.items():
        mask = mask.fillna(False).to_numpy(dtype=bool)
        points = np.full(len(f), RULES[name][1])
        if name == "Excess fuel for distance":
            points = np.where(f.excess_pct > 35, 50, points)
        score += np.where(mask, points, 0)
        for i in np.flatnonzero(mask):
            hits[i].append(name)

    records = list(f.itertuples())
    f["risk_score"] = np.minimum(score, 100).astype(int)
    f["risk_level"] = risk_level(f.risk_score)
    f["reasons"] = ["; ".join(n for n in h if RULES[n][0] != DATA) for h in hits]
    f["dq_issues"] = ["; ".join(n for n in h if RULES[n][0] == DATA) for h in hits]
    f["evidence"] = ["; ".join(f"{n}: {_evidence(n, r)}" for n in h if RULES[n][0] != DATA)
                     for h, r in zip(hits, records)]
    f["dq_evidence"] = ["; ".join(f"{n}: {_evidence(n, r)}" for n in h if RULES[n][0] == DATA)
                        for h, r in zip(hits, records)]
    f["action"] = [" ".join(ACTIONS[n] for n in h if RULES[n][0] != DATA) for h in hits]
    f["overcharge"] = f.price_variance.clip(lower=0) * f.litres_filled
    f["excess_value"] = np.where(excess.fillna(False), f.excess_litres * f.price_per_litre, 0.0)
    return f


def score_trips(trips, s=Settings()):
    t = trips.copy()
    t["route_alert"] = t.distance_deviation_pct > s.route_deviation_pct
    t["idle_alert"] = t.idle_minutes > s.idle_minutes
    t["trip_flag"] = np.select([t.route_alert & t.idle_alert, t.route_alert, t.idle_alert],
                               ["Deviation + idling", "Route deviation", "Excess idling"], default="Normal")
    return t


# --------------------------------------------------------------------------- Isolation Forest
def isolation_forest(features, contamination, seed=42):
    """Returns (flags, percentile score, top deviating features). Incomplete rows are not judged."""
    x = features.replace([np.inf, -np.inf], np.nan)
    ok = x.notna().all(axis=1).to_numpy()
    flags, score, why = np.zeros(len(x), bool), np.zeros(len(x)), np.array([""] * len(x), dtype=object)
    if ok.sum() < 20:  # too little to learn what is normal
        return flags, score, why
    used = x[ok]
    forest = IsolationForest(n_estimators=200, contamination=contamination, random_state=seed)
    flags[ok] = forest.fit_predict(used) == -1
    score[ok] = pd.Series(-forest.score_samples(used)).rank(pct=True).to_numpy() * 100
    z = ((used - used.median()) / used.std().replace(0, 1)).abs()
    cols = np.array(used.columns)
    for i, row in zip(np.flatnonzero(ok), z.to_numpy()):
        if flags[i]:
            why[i] = ", ".join(cols[np.argsort(-row)[:2]]).replace("_", " ")
    return flags, score, why


def detect_fuel_anomalies(fuel, s=Settings(), seed=42):
    f = fuel.copy()
    f["ml_flag"], f["ml_score"], f["ml_drivers"] = isolation_forest(f[FUEL_FEATURES], s.contamination, seed)
    return f


def detect_trip_anomalies(trips, s=Settings(), seed=42):
    t = trips.copy()
    t["duration_ratio"] = t.duration_min / t.planned_duration_min
    t["ml_flag"], t["ml_score"], t["ml_drivers"] = isolation_forest(t[TRIP_FEATURES], s.trip_contamination, seed)
    return t


# --------------------------------------------------------------------------- fuel-level sensor
SENSOR_COLUMNS = ["bus_id", "reading_time", "fuel_level_litres", "speed_kmph", "ignition_on"]
EVENT_COLUMNS = ["bus_id", "detected_at", "drop_litres", "evidence"]


def detect_fuel_level_drops(sensor, s=Settings(), max_gap_hours=2.0):
    """Unexplained drops while the bus is stationary.

    A rolling median suppresses single-reading slosh; idle burn is subtracted when the engine runs.
    Drops while moving are not judged (that needs CAN-bus consumption data).
    """
    events = []
    if sensor is None or len(sensor) == 0:
        return pd.DataFrame(columns=EVENT_COLUMNS)
    for bus, g in sensor.sort_values("reading_time").groupby("bus_id"):
        g = g.reset_index(drop=True)
        hours = g.reading_time.diff().dt.total_seconds().div(3600)
        still = g.speed_kmph <= 2
        run = ((still != still.shift()) | (hours > max_gap_hours)).cumsum()
        for _, seg in g[still].groupby(run[still]):
            if len(seg) < 3:
                continue
            level = seg.fuel_level_litres.rolling(3, center=True, min_periods=3).median().bfill().ffill()
            idle_h = seg.reading_time.diff().dt.total_seconds().div(3600).fillna(0) * seg.ignition_on
            drop = level.cummax() - level - (idle_h * s.idle_litres_per_hour).cumsum()
            if drop.max() >= s.drop_litres:
                at = seg.reading_time[drop >= s.drop_litres].iloc[0]
                events.append((bus, at, round(float(drop.max()), 1),
                               f"{drop.max():.1f} L lost while stationary, first seen {at:%d %b %H:%M}"))
    return pd.DataFrame(events, columns=EVENT_COLUMNS)


# --------------------------------------------------------------------------- per-bus report
def bus_risk_report(fuel, trips, buses, sensor_events=None, s=Settings()):
    """One row per bus. Score = peak fill score + repeats + corroboration (capped at 100)."""
    events = sensor_events if sensor_events is not None else pd.DataFrame(columns=EVENT_COLUMNS)
    fuel_by = dict(tuple(fuel.groupby("bus_id")))
    trips_by = dict(tuple(trips.groupby("bus_id")))
    events_by = dict(tuple(events.groupby("bus_id"))) if len(events) else {}
    rows = []
    for bus in buses.itertuples():
        f = fuel_by.get(bus.bus_id, fuel.iloc[:0])
        t = trips_by.get(bus.bus_id, trips.iloc[:0])
        e = events_by.get(bus.bus_id, events.iloc[:0])
        hit = f[f.risk_score > 0].sort_values(["risk_score", "transaction_datetime"], ascending=False)
        alerting = int((f.risk_score >= ALERT_SCORE).sum())
        ml_rows = f[f.ml_flag]
        routes = t[t.route_alert]

        parts = {}
        if len(hit):
            parts["peak fill"] = int(hit.risk_score.iloc[0])
        if len(e):
            parts["sensor drop"] = RULES["Fuel-level drop while stationary"][1]
        if alerting > 1:
            parts["repeat alerts"] = min(20, 10 * (alerting - 1))
        if len(routes):
            parts["route deviations"] = min(15, 8 * len(routes))
        if (ml_rows.risk_score >= ALERT_SCORE).any():
            parts["ML agrees"] = 5
        elif len(ml_rows) and sum(parts.values()) < 15:
            parts["ML only"] = 15 - sum(parts.values())  # ML alone can never exceed "Watch"
        score = min(100, sum(parts.values()))

        types = [n for r in hit.reasons for n in r.split("; ") if n]
        if len(e):
            types.append("Fuel-level drop while stationary")
        if len(routes):
            types.append("Route deviation")
        if not types and len(ml_rows):
            types.append("Statistical outlier (ML only)")
        types = list(dict.fromkeys(types))

        times = list(hit.transaction_datetime) + list(e.detected_at) + list(routes.trip_start)
        if not times and len(ml_rows):
            times = list(ml_rows.transaction_datetime)
        evidence = [f"{r.transaction_datetime:%d %b} {r.transaction_id}: {r.evidence}" for r in hit.head(3).itertuples()]
        evidence += list(e.evidence)
        if len(routes):
            evidence.append(f"{len(routes)} trip(s) more than {s.route_deviation_pct:.0f}% over planned distance")
        if not evidence and len(ml_rows):
            top = ml_rows.sort_values("ml_score", ascending=False).iloc[0]
            evidence.append(f"{top.transaction_id}: unusual combination of {top.ml_drivers}")

        dq = list(dict.fromkeys(n for r in f.dq_issues for n in r.split("; ") if n))
        steps = [ACTIONS[n] for n in types if n in ACTIONS]
        if "Route deviation" in types:
            steps.append("Check diversion, traffic and trip-sheet records for the deviating trips.")
        if "Statistical outlier (ML only)" in types:
            steps.append("Review the fill manually; no business rule was broken.")
        if steps:
            steps.append(CLOSING_STEP)

        independent = len(types) + ("ML agrees" in parts)
        confidence = ("None" if not types else "ML only" if types == ["Statistical outlier (ML only)"]
                      else "Corroborated" if independent > 1 else "Single signal")
        assessed = int(f.needed_litres.notna().sum())
        if not types and assessed == 0:
            confidence = "Not assessable"
        rows.append(dict(
            bus_id=bus.bus_id, registration_no=bus.registration_no, risk_score=score,
            risk_level=str(risk_level(score)), confidence=confidence,
            anomaly_types="; ".join(types), alert_fills=alerting,
            first_detected=min(times) if times else pd.NaT, latest_detected=max(times) if times else pd.NaT,
            evidence=" | ".join(evidence), recommended_steps=" ".join(dict.fromkeys(steps)),
            score_breakdown=", ".join(f"{k} {v}" for k, v in parts.items()),
            data_quality_issues="; ".join(dq),
            data_quality_steps=" ".join(ACTIONS[n] for n in dq),
            fills=len(f), fills_assessed=assessed))
    report = pd.DataFrame(rows)
    if report.empty:
        return report
    return report.sort_values(["risk_score", "alert_fills", "bus_id"], ascending=[False, False, True],
                              ignore_index=True)


# --------------------------------------------------------------------------- validation (labels live here only)
def _metrics(name, pred, truth):
    caught = int((pred & truth).sum())
    precision = caught / pred.sum() if pred.sum() else 0.0
    recall = caught / truth.sum() if truth.sum() else 0.0
    f1 = 2 * precision * recall / (precision + recall) if caught else 0.0
    return {"detector": name, "flagged": int(pred.sum()), "planted cases": int(truth.sum()), "caught": caught,
            "false alarms": int(pred.sum()) - caught, "precision %": round(100 * precision, 1),
            "recall %": round(100 * recall, 1), "F1": round(f1, 2)}


def validate(fuel, trips, report=None):
    """Precision and recall against the demo labels, when the workbook has them."""
    rows = []
    fuel_truth = None
    if "planted_case_label" in fuel:
        fuel_truth = fuel.planted_case_label != "Normal"
        rules = fuel.risk_score >= ALERT_SCORE
        rows += [_metrics("Fuel: rules", rules, fuel_truth), _metrics("Fuel: Isolation Forest", fuel.ml_flag, fuel_truth),
                 _metrics("Fuel: both agree", rules & fuel.ml_flag, fuel_truth),
                 _metrics("Fuel: either", rules | fuel.ml_flag, fuel_truth)]
    if "route_anomaly_planted" in trips:
        truth = trips.route_anomaly_planted == 1
        rows += [_metrics("Trips: route rule", trips.route_alert, truth),
                 _metrics("Trips: Isolation Forest", trips.ml_flag, truth)]
    if report is not None and len(report) and fuel_truth is not None:
        planted = set(fuel[fuel_truth].bus_id)
        if "route_anomaly_planted" in trips:
            planted |= set(trips[trips.route_anomaly_planted == 1].bus_id)
        rows.append(_metrics("Buses: High or Critical", report.risk_score >= ALERT_SCORE, report.bus_id.isin(planted)))
    return pd.DataFrame(rows)


def recall_by_case(fuel):
    if "planted_case_label" not in fuel:
        return pd.DataFrame()
    planted = fuel[fuel.planted_case_label != "Normal"]
    return pd.DataFrame([{"planted case": name, "cases": len(g), "rules": int((g.risk_score >= ALERT_SCORE).sum()),
                          "Isolation Forest": int(g.ml_flag.sum())}
                         for name, g in planted.groupby("planted_case_label")])


def seed_stability(fuel, s=Settings(), seeds=(1, 7, 21, 99, 123)):
    """Share of the default run's ML flags that other random seeds also raise."""
    base = set(np.flatnonzero(fuel.ml_flag))
    overlap = []
    for seed in seeds:
        other = set(np.flatnonzero(isolation_forest(fuel[FUEL_FEATURES], s.contamination, seed)[0]))
        overlap.append(len(base & other) / len(base | other) if base | other else 1.0)
    return float(np.mean(overlap))


def injection_test(fuel, trips, s=Settings(), n=50, seed=0):
    """Label-free stress test: plant known changes in unflagged records and measure how many are found."""
    raw_cols = ["transaction_id", "transaction_datetime", "bus_id", "litres_filled", "price_per_litre", "total_cost",
                "odometer_km", "driver_reported_litres", "tank_capacity_litres", "expected_mileage_kmpl",
                "contract_price_per_litre"]
    clean = fuel[(fuel.risk_score == 0) & fuel.needed_litres.notna()]
    rng = np.random.default_rng(seed)
    one_per_bus = clean.sample(frac=1, random_state=seed).drop_duplicates("bus_id")
    targets = one_per_bus.sample(min(n, len(one_per_bus)), random_state=seed).index
    chronic_buses = rng.choice(clean.bus_id.unique(), min(10, clean.bus_id.nunique()), replace=False)
    chronic = fuel.index[fuel.bus_id.isin(chronic_buses)]

    def scale_litres(df, idx, factor):
        for col in ("litres_filled", "driver_reported_litres", "total_cost"):
            df.loc[idx, col] *= factor

    def price(df, idx):
        df.loc[idx, "price_per_litre"] += 2
        df.loc[idx, "total_cost"] = df.loc[idx, "litres_filled"] * df.loc[idx, "price_per_litre"]

    scenarios = [(f"One fill inflated by {int(p * 100)}%", targets, lambda d, i, p=p: scale_litres(d, i, 1 + p))
                 for p in (0.15, 0.30, 0.50, 0.75)]
    scenarios += [
        ("Price ₹2 above contract", targets, price),
        ("Driver log 5 L above provider", targets,
         lambda d, i: d.__setitem__("driver_reported_litres", d.driver_reported_litres.where(~d.index.isin(i), d.litres_filled + 5))),
        ("Every fill of a bus inflated 30% (chronic)", chronic, lambda d, i: scale_litres(d, i, 1.3)),
    ]
    rows = []
    for name, idx, change in scenarios:
        data = fuel[raw_cols].copy()
        change(data, idx, )
        out = detect_fuel_anomalies(apply_fuel_rules(engineer_fuel_features(data, trips, s), s), s)
        hit = out.loc[idx]
        rows.append({"scenario": name, "injected fills": len(idx),
                     "rules detect %": round(100 * (hit.risk_score >= ALERT_SCORE).mean(), 1),
                     "any rule signal %": round(100 * (hit.risk_score > 0).mean(), 1),
                     "Isolation Forest %": round(100 * hit.ml_flag.mean(), 1)})
    return pd.DataFrame(rows)


def analyze(source, settings=Settings()):
    """Run the whole engine on a workbook path or file object."""
    from .loader import load_workbook
    from .model import build_model

    tables, issues = load_workbook(source)
    m = build_model(tables, settings)
    report = bus_risk_report(m.fuel, m.trips, m.buses, m.sensor_events, settings)
    return SimpleNamespace(model=m, bus_report=report, issues=issues,
                           validation=validate(m.fuel, m.trips, report))
