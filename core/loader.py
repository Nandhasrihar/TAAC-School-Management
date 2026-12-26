"""Workbook loading and validation."""
import pandas as pd

from .anomaly_detection import SENSOR_COLUMNS

# sheet -> (required columns, primary key)
SCHEMA = {
    "Bus_Master": ("bus_id registration_no make_model fuel_type tank_capacity_litres expected_mileage_kmpl "
                   "assigned_route_id odometer_start_km status", "bus_id"),
    "Driver_Master": ("driver_id driver_name license_status assigned_bus_id employment_status", "driver_id"),
    "Route_Master": ("route_id route_name area planned_distance_km planned_duration_min", "route_id"),
    "Fuel_Stations": ("station_id fuel_company station_name location contract_price_per_litre", "station_id"),
    "Fuel_Transactions": ("transaction_id transaction_datetime bus_id driver_id station_id litres_filled "
                          "price_per_litre total_cost odometer_km driver_reported_litres", "transaction_id"),
    "Trip_Summary": ("trip_id trip_date bus_id driver_id route_id shift planned_distance_km actual_distance_km "
                     "distance_deviation_pct idle_minutes trip_start trip_end", "trip_id"),
    "GPS_Pings": ("gps_ping_id trip_id bus_id ping_time latitude longitude speed_kmph ignition_on", "gps_ping_id"),
}
OPTIONAL = ["Data_Dictionary", "PowerBI_Guide"]
DATE_COLS = {"Fuel_Transactions": ["transaction_datetime"], "Trip_Summary": ["trip_date", "trip_start", "trip_end"],
             "GPS_Pings": ["ping_time"]}
NUMERIC = {
    "Bus_Master": ["tank_capacity_litres", "expected_mileage_kmpl"],
    "Route_Master": ["planned_distance_km", "planned_duration_min"],
    "Fuel_Stations": ["contract_price_per_litre"],
    "Fuel_Transactions": ["litres_filled", "price_per_litre", "total_cost", "odometer_km", "driver_reported_litres"],
    "Trip_Summary": ["planned_distance_km", "actual_distance_km", "distance_deviation_pct", "idle_minutes"],
    "GPS_Pings": ["latitude", "longitude", "speed_kmph", "ignition_on"],
}
FOREIGN_KEYS = [
    ("Fuel_Transactions", "bus_id", "Bus_Master"), ("Fuel_Transactions", "driver_id", "Driver_Master"),
    ("Fuel_Transactions", "station_id", "Fuel_Stations"), ("Trip_Summary", "bus_id", "Bus_Master"),
    ("Trip_Summary", "driver_id", "Driver_Master"), ("Trip_Summary", "route_id", "Route_Master"),
    ("GPS_Pings", "trip_id", "Trip_Summary"), ("Bus_Master", "assigned_route_id", "Route_Master"),
]


class DataError(Exception):
    """A problem with the workbook that the user can fix."""


def load_workbook(source):
    """Return (tables, issues). Raises DataError when the file cannot be used."""
    try:
        raw = pd.read_excel(source, sheet_name=None, engine="openpyxl")
    except Exception as exc:
        raise DataError(f"Could not open the workbook: {exc}") from exc

    missing = [s for s in SCHEMA if s not in raw]
    if missing:
        raise DataError("Missing worksheet(s): " + ", ".join(missing))

    tables, issues = {}, []
    for sheet, (cols, key) in SCHEMA.items():
        df = raw[sheet].copy()
        absent = [c for c in cols.split() if c not in df.columns]
        if absent:
            raise DataError(f"{sheet}: missing column(s) {', '.join(absent)}")
        for col in DATE_COLS.get(sheet, []):
            df[col] = pd.to_datetime(df[col], errors="coerce")
        for col in NUMERIC.get(sheet, []):
            df[col] = pd.to_numeric(df[col], errors="coerce")
        checked = DATE_COLS.get(sheet, []) + NUMERIC.get(sheet, []) + [key]
        bad = df[checked].isna().any(axis=1)
        if bad.any():
            issues.append(f"{sheet}: dropped {int(bad.sum())} row(s) with blank or invalid values")
            df = df[~bad]
        dup = df[key].duplicated()
        if dup.any():
            issues.append(f"{sheet}: dropped {int(dup.sum())} duplicate {key}(s)")
            df = df[~dup]
        if df.empty:
            raise DataError(f"{sheet}: no usable rows")
        tables[sheet] = df.reset_index(drop=True)

    for child, col, parent in FOREIGN_KEYS:
        key = SCHEMA[parent][1]
        orphan = ~tables[child][col].isin(tables[parent][key])
        if orphan.any():
            issues.append(f"{child}: dropped {int(orphan.sum())} row(s) with unknown {col}")
            tables[child] = tables[child][~orphan].reset_index(drop=True)
            if tables[child].empty:
                raise DataError(f"{child}: no rows match {parent}")

    if "Fuel_Sensor" in raw:
        df = raw["Fuel_Sensor"].copy()
        absent = [c for c in SENSOR_COLUMNS if c not in df.columns]
        if absent:
            raise DataError(f"Fuel_Sensor: missing column(s) {', '.join(absent)}")
        df["reading_time"] = pd.to_datetime(df.reading_time, errors="coerce")
        for col in ("fuel_level_litres", "speed_kmph", "ignition_on"):
            df[col] = pd.to_numeric(df[col], errors="coerce")
        bad = df[SENSOR_COLUMNS].isna().any(axis=1)
        if bad.any():
            issues.append(f"Fuel_Sensor: dropped {int(bad.sum())} row(s) with blank or invalid values")
        tables["Fuel_Sensor"] = df[~bad].reset_index(drop=True)

    for sheet in OPTIONAL:
        if sheet in raw:
            tables[sheet] = raw[sheet]
    return tables, issues
