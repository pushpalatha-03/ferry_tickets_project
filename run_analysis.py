"""Offline analysis: cleans data, produces report charts (PNG) and results.json.
Run:  python run_analysis.py
"""
import json, os, warnings
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import ferry_utils as fu

warnings.filterwarnings("ignore")
OUT = "charts"; os.makedirs(OUT, exist_ok=True)
S, R = fu.SALES, fu.REDEEM
C_S, C_R, C_N = "#1f77b4", "#e4572e", "#2a9d8f"
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 150})

df, rep = fu.load_clean("Toronto_Island_Ferry_Tickets.csv")
res = {"cleaning": rep}

# missing intervals: are they overnight?
miss = df[df.was_missing]
res["missing_share_overnight_0_6"] = round(float((miss.hour < 6).mean() * 100), 1)
res["missing_share_by_year"] = (df.groupby("year").was_missing.mean() * 100).round(1).to_dict()

# analysis frame: exclude flagged extreme outliers (kept in the raw data, excluded from averages)
clean_df = df[~df.extreme_outlier]
recent = clean_df[clean_df.year.between(2022, 2025)]
res["period"] = [str(df.index.min()), str(df.index.max())]
res["totals"] = {"sold": int(df[S].sum()), "redeemed": int(df[R].sum()), "net": int(df.net.sum())}
res["extreme_outliers"] = [{"ts": str(i), "sales": int(r[S]), "redeem": int(r[R])} for i, r in df[df.extreme_outlier].iterrows()]

# ---- yearly
yr = df.groupby("year")[[S, R, "net"]].sum()
res["yearly"] = yr.to_dict("index")
fig, ax = plt.subplots(figsize=(8, 3.6)); w = .38; x = np.arange(len(yr))
ax.bar(x - w/2, yr[S] / 1e6, w, label="Sold", color=C_S); ax.bar(x + w/2, yr[R] / 1e6, w, label="Redeemed", color=C_R)
ax.set_xticks(x); ax.set_xticklabels(yr.index, rotation=0); ax.set_ylabel("Tickets (millions)")
ax.set_title("Annual ticket sales and redemptions (2015 and 2025 are partial years)"); ax.legend(frameon=False)
fig.tight_layout(); fig.savefig(f"{OUT}/01_yearly.png"); plt.close()

# ---- monthly seasonality (full years 2016-2019 + 2022-2024, excluding disrupted 2017/2020/2021)
base = clean_df[clean_df.year.isin([2016, 2018, 2019, 2022, 2023, 2024])]
mon = base.groupby(["year", "month"])[R].sum().groupby("month").mean()
res["monthly_avg_redemptions"] = mon.round(0).astype(int).to_dict()
fig, ax = plt.subplots(figsize=(8, 3.4))
ax.bar(mon.index, mon / 1e3, color=[C_R if m in fu.PEAK_MONTHS else "#9aa5b1" for m in mon.index])
ax.set_xticks(range(1, 13)); ax.set_xticklabels(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])
ax.set_ylabel("Redemptions (thousands)"); ax.set_title("Seasonality: average monthly redemptions (2016, 2018-19, 2022-24)")
fig.tight_layout(); fig.savefig(f"{OUT}/02_monthly.png"); plt.close()

# ---- hourly profile weekday vs weekend, summer 2022-25
summer = recent[recent.season == "Summer"]
fig, axs = plt.subplots(1, 2, figsize=(9, 3.4), sharey=True)
prof = {}
for a, (nm, g) in zip(axs, summer.groupby("day_type")):
    h = fu.hourly(g); hp = h.groupby(h.index.hour)[[S, R]].mean()
    a.plot(hp.index, hp[S], color=C_S, label="Sold"); a.plot(hp.index, hp[R], color=C_R, label="Redeemed")
    a.set_title(f"Summer {nm}s (2022-25)"); a.set_xlabel("Hour of day"); a.set_xticks(range(0, 24, 3))
    prof[nm] = hp.round(1).to_dict("index")
axs[0].set_ylabel("Avg tickets per hour"); axs[0].legend(frameon=False)
fig.tight_layout(); fig.savefig(f"{OUT}/03_hourly_profile.png"); plt.close()
res["summer_hourly_profile"] = prof

# peak windows
pw = {}
for nm, g in [("All years", clean_df), ("Summer 2022-25", summer), ("Summer weekday", summer[~summer.is_weekend]),
              ("Summer weekend", summer[summer.is_weekend]), ("Winter 2022-25", recent[recent.season == "Winter"])]:
    p, w_ = fu.peak_windows(g)
    pw[nm] = {"window": fu.fmt_windows(w_), "peak_mean_per_hour": round(float(p.max()), 1)}
res["peak_windows"] = pw

# ---- heatmap
h = fu.hourly(summer)
t = h.groupby([h.index.day_of_week, h.index.hour])[R].mean().unstack()
fig, ax = plt.subplots(figsize=(9, 3.2)); im = ax.imshow(t.values, aspect="auto", cmap="YlOrRd")
ax.set_yticks(range(7)); ax.set_yticklabels(fu.DAYS); ax.set_xticks(range(0, 24, 2)); ax.set_xlabel("Hour of day")
ax.set_title("Mean hourly redemptions by day-of-week x hour (summer 2022-25)"); plt.colorbar(im, ax=ax, label="tickets/hour")
fig.tight_layout(); fig.savefig(f"{OUT}/04_heatmap.png"); plt.close()
res["summer_dow_mean_hourly_peak"] = {fu.DAYS[i]: round(float(t.loc[i].max()), 1) for i in t.index}

# ---- rolling averages on busiest summer Saturday
day = summer[summer.dow == 5].groupby("date")[R].sum().idxmax()
res["busiest_summer_saturday"] = {"date": str(day.date()), "redemptions": int(summer.loc[summer.date == day, R].sum())}
d = fu.add_rolling(clean_df[clean_df.date == day])
fig, ax = plt.subplots(figsize=(8, 3.4))
ax.plot(d.index, d[R], color="#c9ced6", lw=1, label="15-min redemptions")
ax.plot(d.index, d[f"{R} (1h avg)"], color=C_R, lw=1.6, label="1-hour rolling avg")
ax.plot(d.index, d[f"{R} (4h avg)"], color="#222", lw=1.8, label="4-hour rolling avg")
ax.set_title(f"Rolling averages: redemptions on {day.date()} (busiest summer Saturday)"); ax.legend(frameon=False); ax.set_ylabel("Tickets / 15 min")
fig.autofmt_xdate(); fig.tight_layout(); fig.savefig(f"{OUT}/05_rolling.png"); plt.close()

# ---- distribution
fig, axs = plt.subplots(1, 2, figsize=(9, 3.3))
act = clean_df[(clean_df[S] > 0) | (clean_df[R] > 0)]
bins = np.logspace(0, np.log10(1500), 40)
axs[0].hist(act[S].clip(lower=1), bins=bins, alpha=.6, color=C_S, label="Sold"); axs[0].hist(act[R].clip(lower=1), bins=bins, alpha=.6, color=C_R, label="Redeemed")
axs[0].set_xscale("log"); axs[0].set_xlabel("Tickets per 15-min interval (log)"); axs[0].set_ylabel("Intervals"); axs[0].legend(frameon=False)
axs[0].set_title("Right-skewed distributions")
samp = clean_df.sample(min(8000, len(clean_df)), random_state=1)
axs[1].scatter(samp[S], samp[R], s=4, alpha=.3, color="#555")
lim = 1000; axs[1].plot([0, lim], [0, lim], color=C_R, lw=1); axs[1].set_xlim(0, lim); axs[1].set_ylim(0, lim)
axs[1].set_xlabel("Sold"); axs[1].set_ylabel("Redeemed"); axs[1].set_title("Sales vs redemptions (per interval)")
fig.tight_layout(); fig.savefig(f"{OUT}/06_distribution.png"); plt.close()
res["correlation_sales_redeem_15min"] = round(float(clean_df[[S, R]].corr().iloc[0, 1]), 3)
res["describe"] = clean_df[[S, R]].describe(percentiles=[.5, .9, .99]).round(1).to_dict()
res["redemption_to_sales_ratio"] = round(float(df[R].sum() / df[S].sum()), 4)

# ---- net movement by hour
nh = recent.groupby("hour").net.sum() / recent.groupby("hour").size() * 4  # mean net tickets per hour
nh_sum = recent.groupby("hour").net.sum()
res["net_by_hour_total_2022_25"] = nh_sum.astype(int).to_dict()
fig, ax = plt.subplots(figsize=(8, 3.3))
ax.bar(nh_sum.index, nh_sum / 1e3, color=[C_N if v > 0 else C_R for v in nh_sum])
ax.axhline(0, color="#444", lw=.8); ax.set_xticks(range(0, 24, 2)); ax.set_xlabel("Hour of day"); ax.set_ylabel("Net tickets (thousands)")
ax.set_title("Net movement (sold - redeemed) by hour, 2022-25: green = advance sales building, red = backlog being redeemed")
ax.title.set_fontsize(9); fig.tight_layout(); fig.savefig(f"{OUT}/07_net_by_hour.png"); plt.close()

# ---- off-season index
overall, by_year = fu.off_season_index(clean_df)
res["off_season_index_overall"] = round(overall, 1); res["off_season_index_by_year"] = by_year.to_dict()
fig, ax = plt.subplots(figsize=(7.5, 3.2)); ax.bar(by_year.index, by_year.values, color="#6c8ebf")
ax.set_ylabel("Off-season as % of peak-season daily tickets"); ax.set_title("Off-Season Utilization Index (Nov-Mar daily avg vs Jun-Aug daily avg)")
ax.title.set_fontsize(9); ax.set_xticks(by_year.index); fig.tight_layout(); fig.savefig(f"{OUT}/08_off_season.png"); plt.close()

# ---- day-of-week and season shares
dow = clean_df.groupby("day_name")[R].sum().reindex(fu.DAYS); res["dow_share_pct"] = (dow / dow.sum() * 100).round(1).to_dict()
se = clean_df.groupby("season")[R].sum(); res["season_share_pct"] = (se / se.sum() * 100).round(1).to_dict()
res["weekend_share_pct"] = round(float(clean_df.loc[clean_df.is_weekend, R].sum() / clean_df[R].sum() * 100), 1)
sd = recent[recent.season == "Summer"].groupby("date")[R].sum()
res["summer_daily_redemptions_2022_25"] = {"mean": round(float(sd.mean())), "p90": round(float(sd.quantile(.9))), "max": int(sd.max())}
sw = recent[(recent.season == "Summer")]
res["summer_mean_daily_by_daytype"] = sw.groupby(["date", "day_type"])[R].sum().groupby("day_type").mean().round(0).to_dict()
res["staffing_summer"] = fu.staffing_table(summer).query("hour in [9,10,11,12,13,14,15,16,17,18]").to_dict("records")

# lead-lag: does sales lead redemption? (cross-correlation at 15-min lags, summer)
s_, r_ = summer[S], summer[R]
res["xcorr_lag0"] = round(float(s_.corr(r_)), 3)
res["xcorr_best"] = max(((k, round(float(s_.corr(r_.shift(-k))), 3)) for k in range(-8, 9)), key=lambda z: z[1])

with open("results.json", "w") as f:
    json.dump(res, f, indent=1, default=str)
print("done"); print(json.dumps({k: res[k] for k in ["cleaning", "missing_share_overnight_0_6", "peak_windows", "off_season_index_overall", "off_season_index_by_year", "weekend_share_pct", "dow_share_pct", "season_share_pct", "summer_daily_redemptions_2022_25", "summer_mean_daily_by_daytype", "busiest_summer_saturday", "xcorr_lag0", "xcorr_best", "correlation_sales_redeem_15min", "redemption_to_sales_ratio"]}, indent=1, default=str))
