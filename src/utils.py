"""Shared helpers for the EKG demo."""

from __future__ import annotations

import pandas as pd


REQUIRED_COLUMNS = ["case_id", "activity", "timestamp"]


def load_event_log(path: str) -> pd.DataFrame:
    """Load and lightly validate an event log CSV.

    The file must have at least: case_id, activity, timestamp.
    Any additional columns are kept and become candidate entity dimensions.
    """
    df = pd.read_csv(path)
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Event log is missing required column(s): {missing}")

    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values(["case_id", "timestamp"]).reset_index(drop=True)
    df["event_id"] = ["e" + str(i) for i in range(len(df))]
    return df


def detect_entity_columns(df: pd.DataFrame) -> list[str]:
    """Pick columns that look like they identify an entity Type.

    Heuristic: any non-required column that is not numeric and is not 'timestamp'
    is treated as an entity dimension. The case_id is always an entity.
    """
    skip = {"timestamp", "event_id", "activity"}
    candidates = []
    for col in df.columns:
        if col in skip:
            continue
        if col == "case_id":
            candidates.append(col)
            continue
        if pd.api.types.is_numeric_dtype(df[col]):
            continue
        if df[col].isna().all():
            continue
        candidates.append(col)
    return candidates


def case_outcome(df: pd.DataFrame, target_activity: str) -> pd.Series:
    """For each case_id, True if the target activity ever occurs in it."""
    hit = df.groupby("case_id")["activity"].apply(lambda s: target_activity in set(s))
    return hit
