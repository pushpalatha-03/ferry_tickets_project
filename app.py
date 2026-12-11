"""Toronto Island Ferry - Ticket Sales & Redemption Analytics (Streamlit dashboard)
Run:  streamlit run app.py
"""
import io
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import ferry_utils as fu

S, R = fu.SALES, fu.REDEEM
st.set_page_config(page_title="Toronto Island Ferry Analytics", page_icon="⛴️", layout="wide")

# ----------------------------------------------------------------------------- data layer
DEFAULT_CSV = "Toronto_Island_Ferry_Tickets.csv"


@st.cache_data(show_spinner="Loading and cleaning ferry data...", ttl=60)  # ttl = re-read every 60 s for near-real-time feed
def get_data(source):
    df, report = fu.load_clean(source if isinstance(source, str) else io.BytesIO(source))
    return df, report


st.sidebar.title("Ferry Analytics")
upload = st.sidebar.file_uploader("Data source (optional - latest CSV export)", type="csv",
                                  help="Leave empty to use the bundled CSV. Upload a fresh export to refresh the dashboard.")
SRC = upload.getvalue() if upload else DEFAULT_CSV
try:
    full, report = get_data(SRC)
except FileNotFoundError:
    st.error(f"Could not find `{DEFAULT_CSV}` next to app.py. Upload the CSV in the sidebar.")
    st.stop()
except (ValueError, pd.errors.EmptyDataError, pd.errors.ParserError) as exc:
    st.error(f"Could not load ferry data: {exc}")
    st.stop()

# ----------------------------------------------------------------------------- sidebar: role + filters
ROLE_TABS = {
    "Operations team": ["Live monitor", "Time series", "Demand patterns", "Peak vs off-peak", "Data quality"],
    "Policy planners": ["Seasonality & trends", "Demand patterns", "Peak vs off-peak", "Time series", "Data quality"],
    "Management": ["Executive overview", "Seasonality & trends", "Peak vs off-peak"],
}
role = st.sidebar.radio("User role", list(ROLE_TABS), help="Changes which modules are shown.")
st.sidebar.markdown("---")
st.sidebar.subheader("Filters")

dmin, dmax = full.index.min().date(), full.index.max().date()
default_start = max(dmin, pd.Timestamp("2022-01-01").date())
dr = st.sidebar.date_input("Date range", (default_start, dmax), min_value=dmin, max_value=dmax)
if isinstance(dr, tuple) and len(dr) == 2:
    d0, d1 = min(dr[0], dr[1]), max(dr[0], dr[1])
elif isinstance(dr, tuple) and len(dr) == 1:
    d0 = d1 = dr[0]
else:
    d0, d1 = dmin, dmax
hr = st.sidebar.slider("Hour of day", 0, 23, (0, 23))
seasons = st.sidebar.multiselect("Season", ["Winter", "Spring", "Summer", "Fall"], default=["Winter", "Spring", "Summer", "Fall"])
daytypes = st.sidebar.multiselect("Day type", ["Weekday", "Weekend"], default=["Weekday", "Weekend"])
auto = st.sidebar.checkbox("Auto-refresh live monitor (60 s)", value=False,
                           help="Re-reads the data source every 60 seconds so a feed that updates every 15 min shows up near real time.")
excl_out = st.sidebar.checkbox("Exclude extreme outliers (>3,000 tickets / 15 min)", value=True,
                               help="13 intervals look like batch/system artefacts; they distort peak statistics.")

df = full.loc[str(d0): f"{d1} 23:59:59"]
df = df[df.hour.between(*hr) & df.season.isin(seasons) & df.day_type.isin(daytypes)]
if excl_out:
    df = df[~df.extreme_outlier]

st.title("Toronto Island Ferry - Ticket Sales & Redemption Analytics")
st.caption(f"Jack Layton Ferry Terminal → Centre Island / Hanlan's Point / Ward's Island · data {dmin} to {dmax} · "
           f"{len(df):,} intervals in current selection")
if df.empty:
    st.warning("No data for the selected filters.")
    st.stop()

# ----------------------------------------------------------------------------- KPI cards
k = fu.kpis(df)
_, windows = fu.peak_windows(df)
osi, _ = fu.off_season_index(full[~full.extreme_outlier])
c = st.columns(6)
c[0].metric("Tickets sold / hour", f"{k['sold_per_hour']:,.0f}")
c[1].metric("Tickets redeemed / hour", f"{k['redeemed_per_hour']:,.0f}")
c[2].metric("Net movement (sold − redeemed)", f"{k['net_total']:+,}", help="Positive = more tickets sold than redeemed in the selection (unredeemed / advance sales).")
c[3].metric("Redemption rate", f"{k['redemption_rate']:.1%}")
c[4].metric("Peak window", fu.fmt_windows(windows[:1]), help="Hours within 90% of the busiest average hour.")
c[5].metric("Off-season utilization", f"{osi:.1f}%", help="Nov-Mar daily average as % of Jun-Aug daily average (all years).")
st.markdown("")

COL = {S: "#1f77b4", R: "#e4572e"}


# ----------------------------------------------------------------------------- modules
@st.fragment(run_every=60 if auto else None)
def tab_live():
    live_full, _ = get_data(SRC)  # re-read inside the fragment so auto-refresh picks up new rows
    st.subheader("Live monitor (latest 24 h of data vs typical)")
    st.caption("The feed is updated every 15 minutes. 'Now' = the most recent timestamp in the data. "
               "Typical = same weekday-type and hour, same season, last 3 years.")
    now = live_full.index.max()
    last_start = now.floor("h") - pd.Timedelta("23h")
    last = live_full.loc[last_start: now]
    hist = live_full[(live_full.index < last_start) & (live_full.year >= now.year - 2) & ~live_full.extreme_outlier
                     & (live_full.season == fu.SEASON_MAP[now.month])]
    if hist.empty:
        hist = live_full[(live_full.index < last_start) & ~live_full.extreme_outlier]
    h_now = fu.hourly(last)
    if hist.empty:
        h_now = h_now.assign(typical=np.nan, p90=np.nan).reset_index()
    else:
        h_hist = fu.hourly(hist)
        hh = pd.DataFrame({"hod": h_hist.index.hour, "wk": h_hist.index.day_of_week >= 5, R: h_hist[R].values})
        typ = hh.groupby(["wk", "hod"])[R].agg(typical="mean", p90=lambda s: s.quantile(.9)).reset_index()
        h_now = h_now.assign(hod=h_now.index.hour, wk=h_now.index.day_of_week >= 5).reset_index().merge(typ, on=["wk", "hod"], how="left")
    cur = h_now.iloc[-1]
    n_iv = int((last.index >= now.floor("h")).sum())
    has_base = pd.notna(cur["typical"]) and pd.notna(cur["p90"])
    a, b, c3 = st.columns(3)
    a.metric("Latest interval", str(now), help=f"Latest clock hour includes {n_iv}/4 fifteen-minute intervals.")
    b.metric("Redeemed in latest hour", f"{int(cur[R]):,}",
             delta=f"{cur[R] - cur['typical']:+,.0f} vs typical" if has_base else None)
    if not has_base:
        status = "⚪ No baseline"
    elif cur[R] > cur["p90"]:
        status = "🔴 Surge"
    elif cur[R] >= 0.5 * cur["typical"]:
        status = "🟢 Normal"
    else:
        status = "🟡 Quiet"
    c3.metric("Status", status, help="Surge = above the 90th percentile for this hour.")
    fig = go.Figure()
    fig.add_bar(x=h_now["Timestamp"], y=h_now[R], name="Redeemed (actual)", marker_color=COL[R])
    fig.add_bar(x=h_now["Timestamp"], y=h_now[S], name="Sold (actual)", marker_color=COL[S])
    if has_base:
        fig.add_scatter(x=h_now["Timestamp"], y=h_now["typical"], name="Typical redemptions", line=dict(color="#222", dash="dot"))
        fig.add_scatter(x=h_now["Timestamp"], y=h_now["p90"], name="P90 surge threshold", line=dict(color="#c0392b", dash="dash"))
    fig.update_layout(barmode="group", height=380, legend=dict(orientation="h"), margin=dict(t=10))
    st.plotly_chart(fig, width="stretch", alt="Latest 24 hours of hourly ticket sales and redemptions compared with typical and 90th percentile baselines")
    st.markdown("**Staffing guide - expected hourly redemptions (selected filters' season & years)**")
    st.dataframe(fu.staffing_table(df).pivot(index="hour", columns="day_type", values=["mean", "p90"]).round(0),
                 width="stretch", alt="Expected mean and 90th percentile hourly redemptions by hour of day and weekday versus weekend")


ROLL_OPTIONS = {
    "15 min": {"None": None, "1-hour (4 intervals)": ("1h avg", 4), "4-hour (16 intervals)": ("4h avg", 16)},
    "1 hour": {"None": None, "4-hour (4 hours)": ("4h avg", 4), "24-hour (24 hours)": ("24h avg", 24)},
    "1 day": {"None": None, "7-day": ("7d avg", 7), "30-day": ("30d avg", 30)},
    "1 week": {"None": None, "4-week": ("4w avg", 4), "12-week": ("12w avg", 12)},
    "1 month": {"None": None, "3-month": ("3m avg", 3), "12-month": ("12m avg", 12)},
}


def tab_timeseries():
    st.subheader("Interactive time series")
    a, b, c3 = st.columns(3)
    gran = a.selectbox("Granularity", ["15 min", "1 hour", "1 day", "1 week", "1 month"], index=2, key="ts_gran")
    roll_map = ROLL_OPTIONS[gran]
    roll = b.selectbox("Rolling average", list(roll_map), key=f"ts_roll_{gran}")
    show_net = c3.checkbox("Show net movement", value=True)
    rule = {"15 min": "15min", "1 hour": "h", "1 day": "D", "1 week": "W", "1 month": "MS"}[gran]
    ts = df[[S, R, "net"]].resample(rule).sum()
    ts = ts[df[S].resample(rule).count() > 0]  # drop empty periods created by filters
    roll_spec = roll_map[roll]
    fig = go.Figure()
    for col in (S, R):
        fig.add_scatter(x=ts.index, y=ts[col], name=col, line=dict(color=COL[col], width=1.2), opacity=.55 if roll_spec else 1)
        if roll_spec:
            roll_label, n = roll_spec
            fig.add_scatter(x=ts.index, y=ts[col].rolling(n, min_periods=1).mean(), name=f"{col} ({roll_label})",
                            line=dict(color=COL[col], width=2.4))
    if show_net:
        fig.add_bar(x=ts.index, y=ts["net"], name="Net (sold − redeemed)", marker_color="#2a9d8f", opacity=.4)
    fig.update_layout(height=470, hovermode="x unified", legend=dict(orientation="h"), margin=dict(t=10),
                      xaxis=dict(rangeslider=dict(visible=True)), yaxis_title="Tickets")
    st.plotly_chart(fig, width="stretch", alt="Interactive time series of ferry ticket sales, redemptions, and net passenger movement")
    st.caption("Tip: drag on the range slider to zoom; for 15-min/1-hour views pick a short date range in the sidebar.")


def tab_patterns():
    st.subheader("Demand patterns: hourly, daily and sales vs redemption")
    a, b = st.columns(2)
    h = fu.hourly(df)
    hp = h.groupby(h.index.hour.rename("hour"))[[S, R]].mean().reset_index()
    f1 = px.line(hp, x="hour", y=[S, R], color_discrete_map=COL, labels=dict(value="Avg tickets / hour", variable="", hour="Hour of day"))
    f1.update_layout(height=320, margin=dict(t=30), title="Hourly demand profile", legend=dict(orientation="h"))
    a.plotly_chart(f1, width="stretch", alt="Average hourly ticket sales and redemptions across the 24-hour day")
    dd = df.groupby("day_name")[[S, R]].sum().reindex(fu.DAYS).dropna(how="all").reset_index()
    f2 = px.bar(dd, x="day_name", y=[S, R], barmode="group", color_discrete_map=COL, labels=dict(value="Tickets", variable="", day_name=""))
    f2.update_layout(height=320, margin=dict(t=30), title="Daily demand by day of week", legend=dict(orientation="h"))
    b.plotly_chart(f2, width="stretch", alt="Total ticket sales and redemptions by day of the week")
    c, d = st.columns(2)
    act = df[(df[S] > 0) | (df[R] > 0)]
    f3 = go.Figure()
    max_val = max(float(act[S].max()) if len(act) else 10.0, float(act[R].max()) if len(act) else 10.0, 10.0)
    bins = dict(start=0, end=max(3.3, float(np.ceil(np.log10(max_val) * 10) / 10)), size=0.08)  # log10 scale bins
    f3.add_histogram(x=np.log10(act[S].clip(lower=1)), name="Sold", marker_color=COL[S], opacity=.6, xbins=bins)
    f3.add_histogram(x=np.log10(act[R].clip(lower=1)), name="Redeemed", marker_color=COL[R], opacity=.6, xbins=bins)
    f3.update_layout(barmode="overlay", height=320, margin=dict(t=30), title="Distribution per 15-min interval",
                     xaxis=dict(title="Tickets per interval (log10 scale: 1 = 10, 2 = 100, 3 = 1,000)"), yaxis_title="Intervals", legend=dict(orientation="h"))
    c.plotly_chart(f3, width="stretch", alt="Log-scale distribution of ticket sales and redemptions per 15-minute interval")
    samp = df.sample(min(6000, len(df)), random_state=1)
    f4 = px.scatter(samp, x=S, y=R, opacity=.35, labels={S: "Sold", R: "Redeemed"})
    mx = float(max(samp[S].max(), samp[R].max(), 1))
    f4.add_shape(type="line", x0=0, y0=0, x1=mx, y1=mx, line=dict(color="#e4572e", dash="dash"))
    f4.update_layout(height=320, margin=dict(t=30), title="Sales vs redemptions (red line = equal)")
    d.plotly_chart(f4, width="stretch", alt="Scatter plot comparing ticket sales against redemptions per 15-minute interval")
    corr = df[[S, R]].corr().iloc[0, 1]
    corr_txt = f"{corr:.2f}" if pd.notna(corr) else "n/a"
    st.caption(f"Correlation between sales and redemptions per 15-min interval: **{corr_txt}** · "
               f"median sold {df[S].median():.0f}, median redeemed {df[R].median():.0f}, 99th percentile sold {df[S].quantile(.99):.0f}.")


def tab_peak():
    st.subheader("Peak vs off-peak demand")
    c1, c2 = st.columns([1.3, 1])
    q = c2.slider("Peak = top …% of hour-of-week cells", 10, 50, 25, 5)
    t, lab, (lo, hi) = fu.peak_classification(df, peak_q=1 - q / 100, off_q=q / 100)
    t_full = t.reindex(index=range(7), columns=range(24))  # filters may remove some days/hours
    fig = px.imshow(t_full.values, x=list(range(24)), y=fu.DAYS, aspect="auto", color_continuous_scale="YlOrRd",
                    labels=dict(x="Hour of day", y="", color="tickets/h"))
    fig.update_layout(height=340, margin=dict(t=10))
    c1.plotly_chart(fig, width="stretch", alt="Heatmap of mean hourly redemptions by day of week and hour of day")
    h = fu.hourly(df)
    cls = pd.Series([lab.loc[i.day_of_week, i.hour] if i.day_of_week in lab.index and i.hour in lab.columns else "n/a" for i in h.index], index=h.index)
    comp = h.groupby(cls)[[S, R]].mean().round(0)
    tot_r = h[R].sum()
    comp["share of volume"] = (h.groupby(cls)[R].sum() / tot_r).map("{:.1%}".format) if tot_r > 0 else "0.0%"
    comp["hours"] = cls.value_counts()
    hi_txt = f"{hi:,.0f}" if pd.notna(hi) else "n/a"
    lo_txt = f"{lo:,.0f}" if pd.notna(lo) else "n/a"
    c2.markdown(f"Peak ≥ **{hi_txt}** tickets/h · Off-peak ≤ **{lo_txt}** tickets/h")
    c2.dataframe(comp.reindex(["Peak", "Normal", "Off-peak"]), width="stretch",
                 alt="Comparison of mean hourly sales, redemptions, volume share, and hour count across peak, normal, and off-peak regimes")
    prof, w = fu.peak_windows(df)
    fig2 = px.bar(x=prof.index, y=prof.values, labels=dict(x="Hour of day", y="Avg redemptions / hour"))
    fig2.update_traces(marker_color=["#e4572e" if any(a <= x < b for a, b in w) else "#9aa5b1" for x in prof.index])
    fig2.update_layout(height=280, margin=dict(t=25), title=f"Peak windows (≥90% of busiest hour): {fu.fmt_windows(w)}")
    st.plotly_chart(fig2, width="stretch", alt="Hourly redemption profile highlighting peak demand windows within 90% of the busiest hour")
    net_h = df.groupby("hour").net.sum()
    fig3 = px.bar(x=net_h.index, y=net_h.values, labels=dict(x="Hour of day", y="Net tickets (sold − redeemed)"),
                  color=np.where(net_h.values > 0, "Advance sales build-up", "Backlog redeemed"),
                  color_discrete_map={"Advance sales build-up": "#2a9d8f", "Backlog redeemed": "#e4572e"})
    fig3.update_layout(height=260, margin=dict(t=25), title="Net passenger-ticket movement by hour", legend_title="")
    st.plotly_chart(fig3, width="stretch", alt="Net ticket movement by hour showing advance sales build-up versus redemption backlog")


def tab_season():
    st.subheader("Seasonality & long-term trends")
    base = full[~full.extreme_outlier]
    yr = base.groupby("year")[[S, R]].sum().reset_index()
    f1 = px.bar(yr, x="year", y=[S, R], barmode="group", color_discrete_map=COL, labels=dict(value="Tickets", variable=""))
    f1.update_layout(height=300, margin=dict(t=25), title="Annual volume (2015 and 2025 are partial years)")
    a, b = st.columns(2)
    a.plotly_chart(f1, width="stretch", alt="Annual ticket sales and redemptions from 2015 to 2025")
    mon = df.groupby(["year", "month"])[R].sum().groupby("month").mean()
    f2 = px.bar(x=mon.index, y=mon.values, labels=dict(x="Month", y="Avg monthly redemptions"))
    f2.update_traces(marker_color=["#e4572e" if m in fu.PEAK_MONTHS else "#9aa5b1" for m in mon.index])
    f2.update_layout(height=300, margin=dict(t=25), title="Average monthly redemptions in selection")
    b.plotly_chart(f2, width="stretch", alt="Average monthly ticket redemptions highlighting peak summer months")
    overall, by_year = fu.off_season_index(base)
    f3 = px.bar(x=by_year.index, y=by_year.values, labels=dict(x="Year", y="% of peak-season daily tickets"))
    f3.update_traces(marker_color="#6c8ebf")
    f3.update_layout(height=290, margin=dict(t=25), title=f"Off-Season Utilization Index by year (overall {overall:.1f}%)")
    st.plotly_chart(f3, width="stretch", alt="Off-season utilization index by year comparing November-March to June-August daily averages")
    ss = df.groupby("season")[R].sum()
    ss_tot = ss.sum()
    st.markdown("**Season share of redemptions:** " + " · ".join(
        f"{s} {v / ss_tot:.1%}" if ss_tot > 0 else f"{s} 0.0%" for s, v in ss.items()
    ))
    st.caption("2020 (COVID-19) and 2017 look unusual: the index is inflated because summer volume collapsed, not because winter grew.")


def tab_exec():
    st.subheader("Executive overview")
    prof, w = fu.peak_windows(df)
    tot_r = df[R].sum()
    wk = df[df.is_weekend][R].sum() / tot_r if tot_r > 0 else 0.0
    ss = df.groupby("season")[R].sum()
    top = ss.idxmax() if tot_r > 0 else "n/a"
    top_share = ss.max() / tot_r if tot_r > 0 else 0.0
    peak_max = prof.max() if not prof.empty else 0.0
    st.markdown(f"""
- **Volume:** {k['redeemed_total']:,} tickets redeemed vs {k['sold_total']:,} sold in the selection (redemption rate {k['redemption_rate']:.1%}).
- **Peak window:** {fu.fmt_windows(w)} (avg {peak_max:,.0f} redemptions/hour in the busiest hour).
- **Weekends** carry {wk:.0%} of redemptions with 2 of 7 days; **{top}** is the busiest season ({top_share:.0%} of volume).
- **Off-season utilization** is {osi:.1f}% of summer daily volume: winter service is a small fraction of peak demand.
""")
    daily = df[R].resample("D").sum()
    daily = daily[df[S].resample("D").count() > 0]
    top10 = daily.nlargest(10).rename("Redemptions").to_frame()
    top10["Day"] = top10.index.day_name()
    st.markdown("**10 busiest days in selection**")
    st.dataframe(top10, width="stretch", alt="Top 10 busiest days by ticket redemptions in the current filter selection")
    st.download_button("Download filtered 15-min data (CSV)",
                       lambda: df.reset_index().to_csv(index=False).encode("utf-8"),
                       "ferry_filtered.csv", "text/csv", icon=":material/download:")


def tab_quality():
    st.subheader("Data quality report")
    c = st.columns(4)
    c[0].metric("Raw rows", f"{report['raw_rows']:,}")
    c[1].metric("Expected 15-min intervals", f"{report['expected_intervals']:,}")
    c[2].metric("Missing intervals (filled with 0)", f"{report['missing_intervals']:,}")
    c[3].metric("Extreme outliers flagged", report["extreme_outliers"])
    st.markdown(f"Duplicates: **{report['duplicate_timestamps']}** · null timestamps: **{report['null_timestamps']}** · "
                f"negative values: **{report['negative_values']}** · statistical outliers (IQR rule): **{report['statistical_outliers']:,}** · "
                f"sales/redemption inconsistencies: **{report['inconsistent_intervals']}**")
    st.caption("Missing intervals are mostly overnight (no record = no activity). They are treated as zero.")
    st.markdown("**Extreme / inconsistent intervals**")
    st.dataframe(full[full.extreme_outlier | full.inconsistent][[S, R, "extreme_outlier", "inconsistent"]],
                 width="stretch", alt="Intervals flagged as extreme outliers or having large sales versus redemption discrepancies")
    st.markdown("**Descriptive statistics (selection)**")
    st.dataframe(df[[S, R, "net"]].describe(percentiles=[.5, .9, .99]).round(1),
                 width="stretch", alt="Summary descriptive statistics for sales, redemptions, and net movement in the current selection")


FUNCS = {"Live monitor": tab_live, "Time series": tab_timeseries, "Peak vs off-peak": tab_peak,
         "Demand patterns": tab_patterns, "Seasonality & trends": tab_season, "Executive overview": tab_exec, "Data quality": tab_quality}
names = ROLE_TABS[role]
for t, name in zip(st.tabs(names, on_change="rerun", key=f"tabs_{role}"), names):
    if t.open:
        with t:
            FUNCS[name]()

st.sidebar.markdown("---")
if st.sidebar.button("Refresh data", icon=":material/refresh:"):
    get_data.clear()
    st.rerun()