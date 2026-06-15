"""
Turbo Temp Differential Alarm Dashboard
----------------------------------------
Requirements:
    pip install streamlit google-cloud-bigquery pandas db-dtypes

Run:
    streamlit run turbo_alarm_dashboard.py
"""

import streamlit as st
import pandas as pd
from google.cloud import bigquery
from google.oauth2 import service_account
import json

# ─────────────────────────────────────────────
# PAGE CONFIG
# ─────────────────────────────────────────────
st.set_page_config(
    page_title="Turbo Temp Alarm Monitor",
    page_icon="🌡️",
    layout="wide",
)

# ─────────────────────────────────────────────
# STYLING
# ─────────────────────────────────────────────
st.markdown("""
<style>
    /* Base */
    html, body, [class*="css"] { font-family: 'Inter', sans-serif; }
    .block-container { padding: 2rem 2.5rem; }

    /* Header banner */
    .dash-header {
        background: linear-gradient(135deg, #0f1923 0%, #1a2f45 100%);
        border-left: 4px solid #e85d04;
        border-radius: 6px;
        padding: 1.2rem 1.6rem;
        margin-bottom: 1.6rem;
    }
    .dash-header h1 { color: #ffffff; font-size: 1.5rem; margin: 0; font-weight: 700; }
    .dash-header p  { color: #8da9c4; font-size: 0.82rem; margin: 0.3rem 0 0; }

    /* KPI metric row */
    .kpi-row { display: flex; gap: 1rem; margin-bottom: 1.6rem; flex-wrap: wrap; }
    .kpi-card {
        background: #1a2f45;
        border: 1px solid #243b55;
        border-radius: 8px;
        padding: 0.9rem 1.2rem;
        min-width: 140px;
        flex: 1;
    }
    .kpi-label { color: #8da9c4; font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.06em; }
    .kpi-value { color: #ffffff; font-size: 1.6rem; font-weight: 700; margin-top: 0.2rem; }
    .kpi-value.red   { color: #e85d04; }
    .kpi-value.amber { color: #f4a522; }
    .kpi-value.green { color: #36b37e; }

    /* Unit card */
    .unit-card {
        background: #111c27;
        border: 1px solid #1e3148;
        border-radius: 8px;
        margin-bottom: 0.8rem;
        overflow: hidden;
    }
    .unit-card-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 0.85rem 1.2rem;
        cursor: pointer;
    }
    .unit-id   { color: #e2eaf4; font-size: 1rem; font-weight: 600; }
    .unit-sub  { color: #8da9c4; font-size: 0.75rem; margin-top: 0.1rem; }
    .badge {
        display: inline-block;
        border-radius: 20px;
        padding: 0.18rem 0.65rem;
        font-size: 0.72rem;
        font-weight: 600;
        letter-spacing: 0.03em;
    }
    .badge-red   { background: #3d1205; color: #e85d04; border: 1px solid #e85d04; }
    .badge-amber { background: #3d2505; color: #f4a522; border: 1px solid #f4a522; }
    .badge-green { background: #0a2e1f; color: #36b37e; border: 1px solid #36b37e; }

    /* Block detail table inside expander */
    .block-table { width: 100%; border-collapse: collapse; font-size: 0.8rem; }
    .block-table th {
        background: #0f1923;
        color: #8da9c4;
        text-align: left;
        padding: 0.5rem 0.8rem;
        font-weight: 500;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        font-size: 0.7rem;
    }
    .block-table td {
        color: #c9d8e8;
        padding: 0.55rem 0.8rem;
        border-bottom: 1px solid #1a2f45;
    }
    .block-table tr:last-child td { border-bottom: none; }
    .block-table tr:hover td { background: #152236; }
    .pct-high  { color: #e85d04; font-weight: 700; }
    .pct-mid   { color: #f4a522; font-weight: 600; }
    .pct-low   { color: #36b37e; }

    /* Divider */
    hr { border: none; border-top: 1px solid #1e3148; margin: 1.2rem 0; }

    /* Streamlit overrides */
    .stExpander { border: none !important; background: transparent !important; }
    div[data-testid="stMetricValue"] { font-size: 1.4rem; }
</style>
""", unsafe_allow_html=True)


# ─────────────────────────────────────────────
# BIGQUERY CONNECTION
# ─────────────────────────────────────────────
@st.cache_resource
def get_bq_client():
    """
    Auth options — uncomment whichever matches your setup:

    Option A: Service account JSON key file
        credentials = service_account.Credentials.from_service_account_file("path/to/key.json")
        return bigquery.Client(credentials=credentials, project="keane-prod")

    Option B: Service account JSON stored in st.secrets (recommended for deployment)
        credentials = service_account.Credentials.from_service_account_info(
            st.secrets["gcp_service_account"]
        )
        return bigquery.Client(credentials=credentials, project="keane-prod")

    Option C: Application Default Credentials (local dev — run `gcloud auth application-default login`)
        return bigquery.Client(project="keane-prod")
    """
    # ← Change this to Option A or B for production
    return bigquery.Client(project="keane-prod")


# ─────────────────────────────────────────────
# QUERY
# ─────────────────────────────────────────────
QUERY = """
DECLARE cutoff_ts TIMESTAMP DEFAULT TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 48 HOUR);

WITH base AS (
  SELECT
    Unit_Number,
    TimeStamp,
    COALESCE(engine_left_exhaust_temp,  0) AS turbo1_temp,
    COALESCE(engine_right_exhaust_temp, 0) AS turbo2_temp,
    FLOOR(
      TIMESTAMP_DIFF(TimeStamp, cutoff_ts, MINUTE) / 720
    ) AS block_12hr
  FROM `keane-prod.datavan.mdtdvfractrailer`
  WHERE
    _PARTITIONTIME >= cutoff_ts
    AND COALESCE(RPM, 0)         > 0
    AND COALESCE(Actual_Gear, 0) > 0
),

aggregated AS (
  SELECT
    Unit_Number,
    block_12hr,
    DATETIME(
      TIMESTAMP_ADD(cutoff_ts, INTERVAL CAST(block_12hr * 720 AS INT64) MINUTE),
      "America/Chicago"
    ) AS window_start_cst,
    DATETIME(
      TIMESTAMP_ADD(cutoff_ts, INTERVAL CAST((block_12hr + 1) * 720 AS INT64) MINUTE),
      "America/Chicago"
    ) AS window_end_cst,
    ROUND(AVG(turbo1_temp), 2) AS avg_turbo1_temp,
    ROUND(AVG(turbo2_temp), 2) AS avg_turbo2_temp,
    ROUND(
      ABS(AVG(turbo1_temp) - AVG(turbo2_temp))
      / NULLIF((AVG(turbo1_temp) + AVG(turbo2_temp)) / 2, 0)
      * 100, 2
    ) AS pct_diff,
    COUNT(*) AS qualifying_records
  FROM base
  GROUP BY Unit_Number, block_12hr
),

flagged AS (
  SELECT * FROM aggregated
  WHERE pct_diff >= 15 AND qualifying_records > 1000
),

unit_summary AS (
  SELECT
    Unit_Number,
    COUNT(DISTINCT block_12hr)     AS times_flagged,
    ROUND(MAX(pct_diff), 2)        AS max_pct_diff,
    ROUND(MIN(pct_diff), 2)        AS min_pct_diff,
    ROUND(AVG(pct_diff), 2)        AS avg_pct_diff,
    ROUND(AVG(avg_turbo1_temp), 2) AS overall_avg_turbo1,
    ROUND(AVG(avg_turbo2_temp), 2) AS overall_avg_turbo2,
    MIN(window_start_cst)          AS first_flagged_window,
    MAX(window_end_cst)            AS last_flagged_window,
    SUM(qualifying_records)        AS total_records,
    ARRAY_AGG(
      STRUCT(
        block_12hr,
        window_start_cst,
        window_end_cst,
        avg_turbo1_temp,
        avg_turbo2_temp,
        pct_diff,
        qualifying_records
      )
      ORDER BY block_12hr
    ) AS blocks
  FROM flagged
  GROUP BY Unit_Number
)

SELECT * FROM unit_summary
ORDER BY times_flagged DESC, max_pct_diff DESC
"""

BLOCKS_QUERY = """
DECLARE cutoff_ts TIMESTAMP DEFAULT TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 48 HOUR);

WITH base AS (
  SELECT
    Unit_Number,
    TimeStamp,
    COALESCE(engine_left_exhaust_temp,  0) AS turbo1_temp,
    COALESCE(engine_right_exhaust_temp, 0) AS turbo2_temp,
    FLOOR(
      TIMESTAMP_DIFF(TimeStamp, cutoff_ts, MINUTE) / 720
    ) AS block_12hr
  FROM `keane-prod.datavan.mdtdvfractrailer`
  WHERE
    _PARTITIONTIME >= cutoff_ts
    AND COALESCE(RPM, 0)         > 0
    AND COALESCE(Actual_Gear, 0) > 0
),
aggregated AS (
  SELECT
    Unit_Number,
    block_12hr,
    DATETIME(
      TIMESTAMP_ADD(cutoff_ts, INTERVAL CAST(block_12hr * 720 AS INT64) MINUTE),
      "America/Chicago"
    ) AS window_start_cst,
    DATETIME(
      TIMESTAMP_ADD(cutoff_ts, INTERVAL CAST((block_12hr + 1) * 720 AS INT64) MINUTE),
      "America/Chicago"
    ) AS window_end_cst,
    ROUND(AVG(turbo1_temp), 2) AS avg_turbo1_temp,
    ROUND(AVG(turbo2_temp), 2) AS avg_turbo2_temp,
    ROUND(
      ABS(AVG(turbo1_temp) - AVG(turbo2_temp))
      / NULLIF((AVG(turbo1_temp) + AVG(turbo2_temp)) / 2, 0)
      * 100, 2
    ) AS pct_diff,
    COUNT(*) AS qualifying_records
  FROM base
  GROUP BY Unit_Number, block_12hr
)
SELECT * FROM aggregated
WHERE pct_diff >= 15 AND qualifying_records > 1000
ORDER BY Unit_Number, block_12hr
"""


# ─────────────────────────────────────────────
# DATA LOADING
# ─────────────────────────────────────────────
@st.cache_data(ttl=300)   # refresh every 5 minutes
def load_data():
    client = get_bq_client()
    summary_df = client.query(QUERY).to_dataframe()
    blocks_df  = client.query(BLOCKS_QUERY).to_dataframe()
    return summary_df, blocks_df


# ─────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────
def severity_badge(pct):
    if pct >= 100:
        return f'<span class="badge badge-red">CRITICAL {pct:.0f}%</span>'
    elif pct >= 50:
        return f'<span class="badge badge-amber">HIGH {pct:.0f}%</span>'
    else:
        return f'<span class="badge badge-green">MODERATE {pct:.0f}%</span>'

def pct_color_class(pct):
    if pct >= 100: return "pct-high"
    elif pct >= 50: return "pct-mid"
    return "pct-low"

def fmt_dt(dt):
    try:
        return pd.Timestamp(dt).strftime("%m/%d/%Y %I:%M %p")
    except Exception:
        return str(dt)


# ─────────────────────────────────────────────
# MAIN APP
# ─────────────────────────────────────────────
def main():
    # Header
    st.markdown("""
    <div class="dash-header">
        <h1>🌡️ Turbo Temp Differential Alarm Monitor</h1>
        <p>Frac Pump Trailers — flagged units with &gt;15% temp differential between left & right exhaust · 48-hour rolling window · 12-hour blocks</p>
    </div>
    """, unsafe_allow_html=True)

    # Load data
    with st.spinner("Fetching data from BigQuery..."):
        try:
            summary_df, blocks_df = load_data()
        except Exception as e:
            st.error(f"BigQuery connection error: {e}")
            st.info("💡 Check your GCP credentials. See the `get_bq_client()` function in the script for setup options.")
            st.stop()

    if summary_df.empty:
        st.success("✅ No units flagged in the last 48 hours.")
        return

    # ── KPI Row ───────────────────────────────
    total_units    = len(summary_df)
    critical_units = len(summary_df[summary_df["max_pct_diff"] >= 100])
    high_units     = len(summary_df[(summary_df["max_pct_diff"] >= 50) & (summary_df["max_pct_diff"] < 100)])
    total_flags    = int(summary_df["times_flagged"].sum())

    st.markdown(f"""
    <div class="kpi-row">
        <div class="kpi-card">
            <div class="kpi-label">Units Flagged</div>
            <div class="kpi-value">{total_units}</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-label">Critical (&ge;100%)</div>
            <div class="kpi-value red">{critical_units}</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-label">High (50–99%)</div>
            <div class="kpi-value amber">{high_units}</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-label">Total Block Flags</div>
            <div class="kpi-value">{total_flags}</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-label">Worst Diff</div>
            <div class="kpi-value red">{summary_df["max_pct_diff"].max():.1f}%</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("<hr>", unsafe_allow_html=True)

    # ── Filters ───────────────────────────────
    col_f1, col_f2, col_f3 = st.columns([2, 2, 1])
    with col_f1:
        search = st.text_input("🔍 Search unit number", placeholder="e.g. 621996")
    with col_f2:
        severity_filter = st.selectbox(
            "Severity filter",
            ["All", "Critical (≥100%)", "High (50–99%)", "Moderate (<50%)"]
        )
    with col_f3:
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("🔄 Refresh data"):
            st.cache_data.clear()
            st.rerun()

    # Apply filters
    filtered = summary_df.copy()
    if search:
        filtered = filtered[filtered["Unit_Number"].astype(str).str.contains(search)]
    if severity_filter == "Critical (≥100%)":
        filtered = filtered[filtered["max_pct_diff"] >= 100]
    elif severity_filter == "High (50–99%)":
        filtered = filtered[(filtered["max_pct_diff"] >= 50) & (filtered["max_pct_diff"] < 100)]
    elif severity_filter == "Moderate (<50%)":
        filtered = filtered[filtered["max_pct_diff"] < 50]

    st.markdown(f"**{len(filtered)} unit(s) shown**")
    st.markdown("<hr>", unsafe_allow_html=True)

    # ── Unit Cards ────────────────────────────
    for _, row in filtered.iterrows():
        unit       = str(row["Unit_Number"])
        unit_blocks = blocks_df[blocks_df["Unit_Number"] == row["Unit_Number"]].copy()

        label = (
            f"Unit {unit}  ·  "
            f"Flagged {int(row['times_flagged'])}x  ·  "
            f"Max diff: {row['max_pct_diff']}%  ·  "
            f"Avg T1: {row['overall_avg_turbo1']}°F  ·  "
            f"Avg T2: {row['overall_avg_turbo2']}°F"
        )

        with st.expander(label, expanded=False):
            # Summary metrics inside card
            m1, m2, m3, m4, m5 = st.columns(5)
            m1.metric("Max Diff %",    f"{row['max_pct_diff']}%")
            m2.metric("Min Diff %",    f"{row['min_pct_diff']}%")
            m3.metric("Avg Diff %",    f"{row['avg_pct_diff']}%")
            m4.metric("Avg Left (T1)", f"{row['overall_avg_turbo1']}°F")
            m5.metric("Avg Right (T2)",f"{row['overall_avg_turbo2']}°F")

            st.markdown(
                f"<p style='color:#8da9c4; font-size:0.78rem; margin:0.5rem 0 0.8rem;'>"
                f"📅 First flagged: <b style='color:#c9d8e8'>{fmt_dt(row['first_flagged_window'])}</b> &nbsp;|&nbsp; "
                f"Last flagged: <b style='color:#c9d8e8'>{fmt_dt(row['last_flagged_window'])}</b> &nbsp;|&nbsp; "
                f"Total records: <b style='color:#c9d8e8'>{int(row['total_records']):,}</b>"
                f"</p>",
                unsafe_allow_html=True
            )

            # Block detail table
            if not unit_blocks.empty:
                rows_html = ""
                for _, b in unit_blocks.iterrows():
                    pct   = b["pct_diff"]
                    css   = pct_color_class(pct)
                    badge = severity_badge(pct)
                    rows_html += f"""
                    <tr>
                        <td>Block {int(b['block_12hr'])}</td>
                        <td>{fmt_dt(b['window_start_cst'])}</td>
                        <td>{fmt_dt(b['window_end_cst'])}</td>
                        <td>{b['avg_turbo1_temp']}°F</td>
                        <td>{b['avg_turbo2_temp']}°F</td>
                        <td class="{css}">{pct}%</td>
                        <td>{badge}</td>
                        <td>{int(b['qualifying_records']):,}</td>
                    </tr>"""

                st.markdown(f"""
                <table class="block-table">
                    <thead>
                        <tr>
                            <th>Block</th>
                            <th>Window Start (CST)</th>
                            <th>Window End (CST)</th>
                            <th>Avg Left Temp</th>
                            <th>Avg Right Temp</th>
                            <th>Diff %</th>
                            <th>Severity</th>
                            <th>Records</th>
                        </tr>
                    </thead>
                    <tbody>{rows_html}</tbody>
                </table>
                """, unsafe_allow_html=True)
            else:
                st.info("No block detail available for this unit.")

    # ── Raw export ────────────────────────────
    st.markdown("<hr>", unsafe_allow_html=True)
    with st.expander("📥 Export raw data"):
        st.dataframe(blocks_df, use_container_width=True)
        csv = blocks_df.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="Download CSV",
            data=csv,
            file_name="turbo_alarm_blocks.csv",
            mime="text/csv"
        )


if __name__ == "__main__":
    main()
