"""Tunable business assumptions. Change here or in the sidebar, never inside views."""
from dataclasses import dataclass
from pathlib import Path

DEFAULT_DATASET = Path(__file__).resolve().parents[1] / "data" / "TAAC_Demo_Dataset.xlsx"


@dataclass(frozen=True)
class Settings:
    excess_pct: float = 20.0        # fill above own-baseline need, percent
    excess_litres: float = 8.0      # ...and at least this many litres
    mismatch_litres: float = 3.0    # driver log vs provider slip
    repeat_hours: float = 12.0      # refuelled again within N hours
    identical_fills: int = 3        # same litres value repeated N times
    max_fills_7d: int = 4           # more than this in 7 days is unusual
    baseline_mode: str = "retrospective"   # or "historical": earlier fills only
    drop_litres: float = 8.0        # sensor: unexplained stationary loss
    route_deviation_pct: float = 20.0
    idle_minutes: float = 30.0
    idle_litres_per_hour: float = 1.5   # assumption, not measured
    contamination: float = 0.02         # Isolation Forest expected outlier share, fuel fills
    trip_contamination: float = 0.005   # trips are far more numerous; keeps the review queue workable
