"""Joins the sheets into one analytical model used by every module."""
from dataclasses import dataclass, replace

import pandas as pd

from .config import Settings
from .anomaly_detection import (SENSOR_COLUMNS, apply_fuel_rules, detect_fuel_anomalies, detect_fuel_level_drops,
                                detect_trip_anomalies, engineer_fuel_features, score_trips)


@dataclass(frozen=True)
class Model:
    fuel: pd.DataFrame
    trips: pd.DataFrame
    gps: pd.DataFrame
    buses: pd.DataFrame
    drivers: pd.DataFrame
    routes: pd.DataFrame
    stations: pd.DataFrame
    settings: Settings
    sensor_events: pd.DataFrame


def build_model(tables, settings=Settings()):
    routes = tables["Route_Master"]
    buses = tables["Bus_Master"].merge(
        routes[["route_id", "route_name", "area"]], left_on="assigned_route_id", right_on="route_id", how="left"
    ).drop(columns="route_id")
    drivers = tables["Driver_Master"]
    stations = tables["Fuel_Stations"]
    dims = buses[["bus_id", "registration_no", "make_model", "tank_capacity_litres", "expected_mileage_kmpl",
                  "assigned_route_id", "route_name", "area"]]
    names = drivers[["driver_id", "driver_name"]]

    fuel = (tables["Fuel_Transactions"].drop(columns="fuel_company", errors="ignore")
            .merge(dims, on="bus_id", how="left")
            .merge(names, on="driver_id", how="left")
            .merge(stations[["station_id", "station_name", "fuel_company", "location", "contract_price_per_litre"]],
                   on="station_id", how="left"))
    fuel["date"] = fuel.transaction_datetime.dt.normalize()

    trips = (tables["Trip_Summary"]
             .merge(dims[["bus_id", "registration_no"]], on="bus_id", how="left")
             .merge(names, on="driver_id", how="left")
             .merge(routes[["route_id", "route_name", "area", "planned_duration_min"]], on="route_id", how="left"))
    trips["date"] = trips.trip_date.dt.normalize()
    trips["duration_min"] = (trips.trip_end - trips.trip_start).dt.total_seconds() / 60
    trips["extra_km"] = (trips.actual_distance_km - trips.planned_distance_km).clip(lower=0)

    # Features use the full history, so date filters never break fill-to-fill intervals.
    fuel = detect_fuel_anomalies(apply_fuel_rules(engineer_fuel_features(fuel, trips, settings), settings), settings)
    trips = detect_trip_anomalies(score_trips(trips, settings), settings)
    events = detect_fuel_level_drops(tables.get("Fuel_Sensor", pd.DataFrame(columns=SENSOR_COLUMNS)), settings)
    return Model(fuel, trips, tables["GPS_Pings"], buses, drivers, routes, stations, settings, events)


def apply_filters(model, start=None, end=None, areas=(), routes=(), buses=(), drivers=()):
    def cut(df, route_col):
        mask = pd.Series(True, index=df.index)
        if start is not None:
            mask &= df.date >= pd.Timestamp(start)
        if end is not None:
            mask &= df.date <= pd.Timestamp(end)
        for values, col in ((areas, "area"), (routes, route_col), (buses, "bus_id"), (drivers, "driver_id")):
            if values:
                mask &= df[col].isin(values)
        return df[mask]

    fuel = cut(model.fuel, "assigned_route_id")
    trips = cut(model.trips, "route_id")
    gps = model.gps[model.gps.trip_id.isin(trips.trip_id)]
    ids = set(fuel.bus_id) | set(trips.bus_id)
    events = model.sensor_events
    if len(events):
        day = events.detected_at.dt.normalize()
        keep = events.bus_id.isin(ids)
        if start is not None:
            keep &= day >= pd.Timestamp(start)
        if end is not None:
            keep &= day <= pd.Timestamp(end)
        events = events[keep]
    return replace(model, fuel=fuel, trips=trips, gps=gps, buses=model.buses[model.buses.bus_id.isin(ids)],
                   sensor_events=events)
