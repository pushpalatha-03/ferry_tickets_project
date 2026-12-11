"""Shared data pipeline + KPI functions for the Toronto Island Ferry analytics project.

Used by both the Streamlit dashboard (app.py) and the offline analysis (run_analysis.py).
"""
import numpy as np
import pandas as pd

SALES, REDEEM = "Sales Count", "Redemption Count"
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
SEASON_MAP = {12: "Winter", 1: "Winter", 2: "Winter", 3: "Spring", 4: "Spring", 5: "Spring",
              6: "Summer", 7: "Summer", 8: "Summer", 9: "Fall", 10: "Fall", 11: "Fall"}
# Operational season used for the Off-Season Utilization Index
PEAK_MONTHS = [6, 7, 8]
OFF_MONTHS = [11, 12, 1, 2, 3]


def load_raw(path):
    """Step 1 - Ingestion: load CSV, parse timestamps, sort chronologically."""
    df = pd.read_csv(path)
    df.columns = df.columns.str.strip()
    required = {"Timestamp", SALES, REDEEM}
    missing_cols = required - set(df.columns)
    if missing_cols:
        raise ValueError(f"CSV is missing required column(s): {', '.join(sorted(missing_cols))}")
    df["Timestamp"] = pd.to_datetime(df["Timestamp"], errors="coerce")
    df = df.sort_values("Timestamp").reset_index(drop=True)
    return df


def clean(df):
    """Step 2 - Cleaning. Returns (clean_df, report dict).

    * drops null / duplicate timestamps
    * re-indexes to a complete 15-minute grid; intervals absent from the source are
      treated as zero activity (the feed only logs intervals that have a record) and flagged
    * flags (does not delete) outliers so users can include/exclude them
    """
    report = {"raw_rows": len(df)}
    df = df.dropna(subset=["Timestamp"])
    report["null_timestamps"] = report["raw_rows"] - len(df)
    if df.empty:
        raise ValueError("CSV contains no valid timestamps.")
    report["duplicate_timestamps"] = int(df["Timestamp"].duplicated().sum())
    df = df.drop_duplicates("Timestamp").set_index("Timestamp").sort_index()

    counts = df[[SALES, REDEEM]].apply(pd.to_numeric, errors="coerce").fillna(0)
    report["negative_values"] = int(((counts[SALES] < 0) | (counts[REDEEM] < 0)).sum())
    df = counts.clip(lower=0)

    existing_ts = df.index
    grid = pd.date_range(df.index.min(), df.index.max(), freq="15min")
    report["expected_intervals"] = len(grid)
    df = df.reindex(grid)
    df.index.name = "Timestamp"
    df["was_missing"] = ~df.index.isin(existing_ts)
    report["missing_intervals"] = int(df["was_missing"].sum())
    df[[SALES, REDEEM]] = df[[SALES, REDEEM]].fillna(0).astype(int)

    # --- outlier detection -------------------------------------------------
    # (a) statistical: > Q3 + 3*IQR inside the same (month, hour, weekend) peer group
    key = [df.index.month, df.index.hour, df.index.day_of_week >= 5]
    for col, flag in [(SALES, "_o_s"), (REDEEM, "_o_r")]:
        q1 = df.groupby(key)[col].transform(lambda s: s.quantile(.25))
        q3 = df.groupby(key)[col].transform(lambda s: s.quantile(.75))
        df[flag] = df[col] > (q3 + 3 * (q3 - q1)).clip(lower=50)
    df["stat_outlier"] = df["_o_s"] | df["_o_r"]
    # (b) extreme: >3,000 tickets in 15 min (the 99.9th percentile is ~700)
    # (c) inconsistent: sales and redemptions wildly different in one extreme interval
    big = (df[SALES] > 3000) | (df[REDEEM] > 3000)
    mismatch = (df[SALES] - df[REDEEM]).abs() > 1000
    df["extreme_outlier"] = big
    df["inconsistent"] = mismatch
    df = df.drop(columns=["_o_s", "_o_r"])
    report["statistical_outliers"] = int(df["stat_outlier"].sum())
    report["extreme_outliers"] = int(df["extreme_outlier"].sum())
    report["inconsistent_intervals"] = int(df["inconsistent"].sum())
    return df, report


def add_features(df):
    """Step 3 - Feature engineering."""
    d = df.copy()
    d["date"] = d.index.normalize()
    d["year"] = d.index.year
    d["month"] = d.index.month
    d["hour"] = d.index.hour
    d["dow"] = d.index.day_of_week
    d["day_name"] = d["dow"].map(dict(enumerate(DAYS)))
    d["is_weekend"] = d["dow"] >= 5
    d["day_type"] = np.where(d["is_weekend"], "Weekend", "Weekday")
    d["season"] = d["month"].map(SEASON_MAP)
    d["net"] = d[SALES] - d[REDEEM]
    d["total_activity"] = d[SALES] + d[REDEEM]
    return d


def load_clean(path):
    raw = load_raw(path)
    c, rep = clean(raw)
    return add_features(c), rep


# ----------------------------------------------------------------------------
# Rolling averages (EDA)
# ----------------------------------------------------------------------------
def add_rolling(df, cols=(SALES, REDEEM)):
    d = df.copy()
    for c in cols:
        d[f"{c} (1h avg)"] = d[c].rolling(4, min_periods=1).mean()
        d[f"{c} (4h avg)"] = d[c].rolling(16, min_periods=1).mean()
    return d


# ----------------------------------------------------------------------------
# KPIs
# ----------------------------------------------------------------------------
def hourly(df):
    """Hourly totals. Groups by the hour floor (not resample) so filtered frames - e.g. weekends
    only - do not get artificial zero-hours inserted between the days that remain."""
    return df[[SALES, REDEEM, "net"]].groupby(df.index.floor("h")).sum()


def kpis(df):
    """Headline KPIs for any (filtered) frame."""
    if df.empty:
        return dict(sold_total=0, redeemed_total=0, net_total=0, sold_per_hour=0, redeemed_per_hour=0,
                    peak_hour=None, peak_hour_redeem=0, redemption_rate=0)
    h = hourly(df)
    hod = df.groupby("hour")[REDEEM].mean()
    return dict(
        sold_total=int(df[SALES].sum()),
        redeemed_total=int(df[REDEEM].sum()),
        net_total=int(df["net"].sum()),
        sold_per_hour=float(h[SALES].mean()),
        redeemed_per_hour=float(h[REDEEM].mean()),
        peak_hour=int(hod.idxmax()) if not hod.empty and hod.notna().any() else None,
        peak_hour_redeem=float(h[REDEEM].max()),
        redemption_rate=float(df[REDEEM].sum() / max(df[SALES].sum(), 1)),
    )


def peak_windows(df, share=0.90, col=REDEEM):
    """Hours of day whose mean hourly volume is >= `share` of the busiest hour.
    Returns (profile Series by hour (tickets/hour), list of (start, end) windows)."""
    h = hourly(df)
    prof = h.groupby(h.index.hour)[col].mean()
    if prof.empty or prof.max() <= 0:
        return prof, []
    thresh = prof.max() * share
    hrs = [x for x in prof.index if prof[x] >= thresh]
    windows, start = [], None
    for x in range(24):
        if x in hrs and start is None:
            start = x
        if x not in hrs and start is not None:
            windows.append((start, x)); start = None
    if start is not None:
        windows.append((start, 24))
    return prof, windows


def fmt_windows(windows):
    return ", ".join(f"{a:02d}:00-{b:02d}:00" for a, b in windows) or "n/a"


def peak_classification(df, peak_q=0.75, off_q=0.25, col=REDEEM):
    """Label each hour-of-week cell as Peak / Normal / Off-peak by quantiles of mean hourly volume."""
    h = hourly(df)
    t = h.groupby([h.index.day_of_week, h.index.hour])[col].mean().unstack()
    flat = t.values.astype(float).flatten()
    vals = flat[~np.isnan(flat)]
    if vals.size == 0:
        return t, t.copy(), (float("nan"), float("nan"))
    hi, lo = float(np.quantile(vals, peak_q)), float(np.quantile(vals, off_q))

    def _label(v):
        if pd.isna(v):
            return np.nan
        if hi > 0 and v >= hi:
            return "Peak"
        if v <= lo:
            return "Off-peak"
        return "Normal"

    mapper = t.map if hasattr(t, "map") else t.applymap
    lab = mapper(_label)
    return t, lab, (lo, hi)


def off_season_index(df, col=REDEEM):
    """Off-Season Utilization Index = mean DAILY tickets in off-season (Nov-Mar)
    as a % of mean DAILY tickets in peak season (Jun-Aug). Computed on calendar days that
    exist in the data, per year, and overall."""
    daily = df[col].resample("D").sum().to_frame("v")
    daily["month"] = daily.index.month
    daily["year"] = daily.index.year
    peak = daily[daily.month.isin(PEAK_MONTHS)].groupby("year").v.mean()
    off = daily[daily.month.isin(OFF_MONTHS)].groupby("year").v.mean()
    by_year = (off / peak * 100).dropna().round(1)
    overall = float(daily[daily.month.isin(OFF_MONTHS)].v.mean() / daily[daily.month.isin(PEAK_MONTHS)].v.mean() * 100) \
        if daily.month.isin(PEAK_MONTHS).any() and daily.month.isin(OFF_MONTHS).any() else float("nan")
    return overall, by_year


def staffing_table(df, col=REDEEM, capacity_per_hour=None):
    """Mean + 90th percentile hourly redemptions by day-type x hour (for staffing / scheduling)."""
    h = hourly(df)
    t = pd.DataFrame({"hour": h.index.hour,
                      "day_type": np.where(h.index.day_of_week >= 5, "Weekend", "Weekday"),
                      "v": h[col].values})
    out = t.groupby(["day_type", "hour"]).v.agg(mean="mean", p90=lambda s: s.quantile(.9), p99=lambda s: s.quantile(.99)).round(1)
    return out.reset_index()
