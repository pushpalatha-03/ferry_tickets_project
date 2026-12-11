# ⛴️ Toronto Island Ferry: Ticket Sales & Redemption Analytics

Near real-time analytics for ferry ticket sales and redemptions between the Jack Layton Ferry Terminal and Centre Island, Hanlan's Point and Ward's Island. The project turns 15-minute ticket records (May 2015 to December 2025) into peak-demand windows, net passenger movement and planning insights, delivered as a Streamlit dashboard and a research paper.

![Python](https://img.shields.io/badge/python-3.10%2B-blue) ![Streamlit](https://img.shields.io/badge/built%20with-Streamlit-ff4b4b) ![Plotly](https://img.shields.io/badge/charts-Plotly-3f4f75)

## Contents
- [Key findings](#key-findings)
- [Features](#features)
- [Architecture](#architecture)
- [Project structure](#project-structure)
- [Getting started](#getting-started)
- [Data processing decisions](#data-processing-decisions)
- [KPI definitions](#kpi-definitions)
- [Dashboard modules by role](#dashboard-modules-by-role)
- [Deliverables](#deliverables)
- [Limitations](#limitations)
- [Deploying](#deploying)

## Key findings
Based on 261,538 interval records (13.0 million tickets sold, 12.8 million redeemed). Averages for 2022-25 exclude 13 flagged extreme intervals.

| Question | Answer |
|---|---|
| When is demand highest? | Summer weekdays 10:00-13:00, summer weekends 12:00-15:00 |
| How much busier are weekends? | Weekends carry 43% of redemptions; a summer weekend day averages 14,570 redemptions vs 7,568 on a weekday (1.9x) |
| How seasonal is it? | June-August = 62.6% of volume; December-February = 4.0% |
| Off-Season Utilization Index | 8.4% (Nov-Mar daily average as % of Jun-Aug) |
| Net movement pattern | Tickets are sold ahead (19:00-05:59 and 07:00-09:59) and redeemed from 10:00 to 18:59 |
| Busiest day since 2022 | Saturday 12 July 2025, 24,341 redemptions |

<p align="center">
  <img src="charts/04_heatmap.png" width="48%" alt="Heatmap of summer redemptions by day and hour">
  <img src="charts/07_net_by_hour.png" width="48%" alt="Net movement by hour">
</p>

## Features
- **KPI cards:** tickets sold per hour, tickets redeemed per hour, net movement, redemption rate, peak window, Off-Season Utilization Index
- **Interactive time series:** 15-minute to monthly granularity, 1-hour and 4-hour rolling averages, range slider
- **Filters:** date range, hour of day, season, day type, outlier toggle
- **Peak vs off-peak comparison:** hour-of-week heatmap, peak and off-peak classification, peak windows
- **Live monitor:** latest 24 hours against the typical level for that hour, surge flag above the 90th percentile, optional 60-second auto-refresh
- **Demand patterns:** hourly and daily demand, sales vs redemption distribution
- **Role-based views** for operations, policy planners and management
- **Data quality report** and CSV export of the filtered data

## Architecture
```mermaid
flowchart TD
    A[Toronto_Island_Ferry_Tickets.csv] --> B[ferry_utils.py<br/>ingest, clean, features, KPIs]
    B --> C[app.py<br/>Streamlit dashboard]
    B --> D[run_analysis.py<br/>charts and results.json]
    C --> E[Operations team]
    C --> F[Policy planners]
    C --> G[Management]
    D --> H[Research paper]
    D --> I[Executive summary]
```
A single shared module (`ferry_utils.py`) holds every calculation, so the dashboard and the report always use identical numbers.

## Project structure
```
ferry_project/
├── app.py                          # Streamlit dashboard
├── ferry_utils.py                  # shared cleaning, features and KPI functions
├── run_analysis.py                 # offline EDA: writes charts/ and results.json
├── Toronto_Island_Ferry_Tickets.csv
├── Ferry_Research_Paper.docx       # research paper
├── charts/                         # figures used in the paper
├── results.json                    # computed statistics
├── requirements.txt
└── README.md
```

## Getting started
Requires Python 3.10 or newer.

```bash
# 1. create and activate a virtual environment
python -m venv venv
venv\Scripts\activate          # Windows (PowerShell: venv\Scripts\Activate.ps1)
source venv/bin/activate       # macOS / Linux

# 2. install dependencies
pip install -r requirements.txt

# 3. (optional) regenerate charts and results.json
python run_analysis.py

# 4. launch the dashboard
streamlit run app.py
```
The app opens at `http://localhost:8501`. Keep the CSV next to `app.py`, or upload a newer export from the sidebar.

## Data processing decisions
| Step | Treatment |
|---|---|
| Ingestion | Parse timestamps, sort chronologically |
| Validation | 0 null or duplicate timestamps, 0 negative counts |
| Missing intervals | 111,651 of 373,189 slots (29.9%) are absent, mostly overnight; treated as zero activity and flagged |
| Outliers | 4,421 interquartile-rule outliers kept and flagged; 13 extreme intervals (> 3,000 tickets in 15 min) excluded from averages by default |
| Consistency | 59 intervals with sales and redemptions more than 1,000 apart are flagged |
| Features | hour, day of week, month, season, weekend flag, net movement, rolling averages |

The extreme intervals look like bulk or batch entries (for example 7,229 sold and 7,216 redeemed at 20:15 on 15 August 2023). Use the sidebar switch to include them.

## KPI definitions
- **Tickets sold / redeemed per hour:** mean of hourly totals in the selection
- **Net passenger movement:** sales minus redemptions. This measures ticket flow, not headcount
- **Peak window:** consecutive hours whose average volume is at least 90% of the busiest hour
- **Off-Season Utilization Index:** average daily redemptions in Nov-Mar as a percentage of the Jun-Aug average
- **Peak / off-peak:** the busiest quarter of the 168 hour-of-week cells is peak, the quietest quarter is off-peak

## Dashboard modules by role
| Role | Tabs |
|---|---|
| Operations team | Live monitor, Time series, Demand patterns, Peak vs off-peak, Data quality |
| Policy planners | Seasonality & trends, Demand patterns, Peak vs off-peak, Time series, Data quality |
| Management | Executive overview, Seasonality & trends, Peak vs off-peak |

## Deliverables
- Streamlit dashboard: `app.py`
- Research paper: `Ferry_Research_Paper.docx`
- Executive summary for government stakeholders: not yet included

## Limitations
- Tickets are not passengers; net movement is ticket flow, not people waiting or on the island.
- Data is combined across all routes, with no vessel capacity, timetable, weather or event information.
- "Real-time" is simulated from a historical file: the latest timestamp is treated as now, and new data appears only when the file is updated.
- Missing intervals are assumed to be zero activity. 2015 starts on 1 May and 2025 ends on 21 December.
- Results are descriptive, not causal.

## Deploying
Push the folder to GitHub, then deploy on [Streamlit Community Cloud](https://share.streamlit.io) with `app.py` as the main file. The 8.6 MB CSV is within GitHub's file-size limit.

## Data source
Ticket sales and redemption counts every 15 minutes for Toronto Island Park ferries, supplied with the Unified Mentor project brief (City of Toronto Parks, Forestry & Recreation context). Check the original publisher's licence and terms before redistributing the data.

## License
Add a licence of your choice (for example MIT) before publishing.
