import requests
import streamlit as st
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from datetime import datetime, timedelta, timezone

from common import (
    ACCENT, ACCENT_FILL, MA_COLOR,
    safe_call, empty_ts, show_chart,
    fmt_num,
)

# --- Page Config: Tab Title & Icon ---
st.set_page_config(
    page_title="Ink Chain — Contracts",
    page_icon="https://explorer.inkonchain.com/assets/configs/network_icon.svg",
    layout="wide"
)

# --- Sidebar Footer Slightly Left-Aligned ---
st.sidebar.markdown(
    """
    <style>
    .sidebar-footer {
        position: fixed;
        bottom: 20px;
        width: 250px;
        font-size: 13px;
        color: gray;
        margin-left: 5px; /* Move slightly left */
        text-align: left;
    }
    .sidebar-footer img {
        width: 16px;
        height: 16px;
        vertical-align: middle;
        border-radius: 50%;
        margin-right: 5px;
    }
    .sidebar-footer a {
        color: gray;
        text-decoration: none;
    }
    </style>

    <div class="sidebar-footer">
        <div>
            <a href="https://x.com/inkonchain" target="_blank">
                <img src="https://img.cryptorank.io/coins/ink1729850762329.png" alt="Ink Logo">
                Powered by Ink
            </a>
        </div>
        <div style="margin-top: 5px;">
            <a href="https://x.com/0xeman_raz" target="_blank">
                <img src="https://pbs.twimg.com/profile_images/2060406047391559681/sA9zPNKM_400x400.jpg" alt="Eman Raz">
                Built by Eman Raz
            </a>
        </div>
    </div>
    """,
    unsafe_allow_html=True
)

# --- Title with Logo ---
st.markdown(
    """
    <div style="display: flex; align-items: center; gap: 15px;">
        <img src="https://img.cryptorank.io/coins/ink1729850762329.png" alt="Ink" style="width:60px; height:60px;">
        <h1 style="margin: 0;">Ink Chain — Contracts</h1>
    </div>
    """,
    unsafe_allow_html=True
)

# --- Builder Info ------------------------------------------------------------------------
st.markdown(
    """
    <div style="margin-top: 25px; font-size: 16px;">
        <div style="display: flex; align-items: center; gap: 10px;">
            <img src="https://pbs.twimg.com/profile_images/2060406047391559681/sA9zPNKM_400x400.jpg" alt="Eman Raz" style="width:25px; height:25px; border-radius: 50%;">
            <span>Built by: <a href="https://x.com/0xeman_raz" target="_blank">Eman Raz</a></span>
        </div>
    </div>

    <!-- Support / Tips Box -->
    <div style="
        background-color: #F5F5F5;
        border-left: 5px solid #888;
        padding: 12px;
        border-radius: 10px;
        margin-top: 10px;
        font-size: 15px;
        color: #333;
    ">
        🎁 <b>Support / Tips:</b><br>
        <code>0x621bd661e3d57da1c8237209824827f1027abf62</code>
    </div>
    """,
    unsafe_allow_html=True
)

st.markdown(
    """
    <div style="
        background-color: #F1EAFE;
        border-left: 6px solid #7132f5;
        padding: 15px;
        border-radius: 10px;
        margin-top: 15px;
        color: #1a1a1a;
        font-size: 16px;
        line-height: 1.6;
    ">
    This page analyses the <b>smart contracts</b> of the <b>Ink</b> chain: how many contracts are deployed each
    period, how fast the contract base is growing, how bursty deployments are, and how many contracts get
    <b>verified</b> (source code published on the explorer). Data comes live from the official Ink block explorer
    statistics service.
    </div>
    """,
    unsafe_allow_html=True
)

# Placeholder for the "Key Insights" headlines: it sits at the top of the page but is filled in
# further down, once the data has been loaded and the KPIs have been computed.
insights_box = st.container()

errors = []


def sc(fn, *args, **kwargs):
    return safe_call(errors, fn, *args, **kwargs)


# ============================================================
# --- Constants ---
# ============================================================
STATS_API = "https://explorer.inkonchain.com/stats-service/api/v1/lines"
COUNTERS_API = "https://explorer.inkonchain.com/stats-service/api/v1/counters"
START_DATE = "2024-11-01"          # before Ink mainnet launch; leading empty days are trimmed below
ACCENT_LIGHT = "#b99cf9"           # lighter tint of #7132f5, used where two series are stacked
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
WEEKDAYS_FULL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
SPIKE_MULT = 3.0                   # a "spike day" deploys >= 3x the trailing 30-day median
LARGE_MOVE_PCT = 50.0


# ============================================================
# --- Data fetchers ---
# ============================================================
@st.cache_data(ttl=3600, show_spinner=False)
def get_line(line_id: str, resolution: str, end_date: str) -> pd.DataFrame:
    """One explorer stats line -> DataFrame[date, value].

    Buckets flagged `is_approximate` (the still-running day) and anything dated today or later are
    dropped, so only complete periods are analysed. `end_date` only keys the cache per day."""
    r = requests.get(
        f"{STATS_API}/{line_id}",
        params={"from": START_DATE, "to": end_date, "resolution": resolution},
        timeout=45, headers={"User-Agent": "ink-dashboard/1.0"},
    )
    r.raise_for_status()
    chart = (r.json() or {}).get("chart") or []
    if not chart:
        return empty_ts()
    df = pd.DataFrame(chart)
    if "date" not in df.columns or "value" not in df.columns:
        return empty_ts()
    if "is_approximate" not in df.columns:
        df["is_approximate"] = False
    df["is_approximate"] = df["is_approximate"].fillna(False).astype(bool)
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df = df[~df["is_approximate"]]
    df = df[df["date"].dt.date < datetime.now(timezone.utc).date()]
    return df[["date", "value"]].dropna().sort_values("date").reset_index(drop=True)


@st.cache_data(ttl=300, show_spinner=False)
def get_counters() -> dict:
    """Live explorer counters -> {counter id: float value}."""
    r = requests.get(COUNTERS_API, timeout=30, headers={"User-Agent": "ink-dashboard/1.0"})
    r.raise_for_status()
    out = {}
    for c in (r.json() or {}).get("counters") or []:
        try:
            out[c["id"]] = float(c["value"])
        except (KeyError, TypeError, ValueError):
            continue
    return out


def derive(df: pd.DataFrame) -> pd.DataFrame:
    """Add the derived columns every frame (daily / weekly / monthly / yearly) needs."""
    df = df.copy()
    df["unver"] = (df["new"] - df["new_ver"]).clip(lower=0)                         # new contracts left unverified
    df["ver_share"] = df["new_ver"] / df["new"].where(df["new"] > 0) * 100          # % of new contracts verified
    df["cum_rate"] = df["cum_ver"] / df["cum"].where(df["cum"] > 0) * 100           # % of ALL contracts verified
    df["growth"] = df["cum"].pct_change() * 100                                     # period-over-period growth of contract base
    return df


def build_daily(end_date: str):
    """Merge the four contract lines (+ optional active accounts) into one daily frame."""
    parts = {}
    for key, line_id in (("new", "newContracts"), ("cum", "contractsGrowth"),
                         ("new_ver", "newVerifiedContracts"), ("cum_ver", "verifiedContractsGrowth")):
        d = sc(get_line, line_id, "DAY", end_date, default=None, label=f"explorer {line_id} (DAY)")
        if d is None or d.empty:
            return None
        parts[key] = d.rename(columns={"value": key})
    df = (parts["new"].merge(parts["cum"], on="date").merge(parts["new_ver"], on="date")
          .merge(parts["cum_ver"], on="date"))
    df = df[df["cum"] > 0].sort_values("date").reset_index(drop=True)               # trim days before the first contract
    if df.empty:
        return None
    act = sc(get_line, "activeAccounts", "DAY", end_date, default=None, label="explorer activeAccounts (DAY)")
    if act is not None and not act.empty:
        df = df.merge(act.rename(columns={"value": "active"}), on="date", how="left")
    else:
        df["active"] = np.nan
    df = derive(df)
    med = df["new"].rolling(30, min_periods=14).median().shift(1)                    # trailing median, excludes the day itself
    df["med30"] = med
    df["spike_x"] = df["new"] / med.where(med > 0)
    df["per_k"] = df["new"] / df["active"].where(df["active"] > 0) * 1000            # new contracts per 1,000 active accounts
    return df


def aggregate(D: pd.DataFrame, gran: str):
    """Daily -> Weekly / Monthly / Yearly. Flows are summed, stocks take the last value; incomplete buckets are dropped."""
    if gran == "Daily":
        return D
    s = D.set_index("date")
    if gran == "Weekly":
        rs = s.resample("W-MON", label="left", closed="left")
        span_end = lambda d: d + pd.Timedelta(days=6)
    elif gran == "Monthly":
        rs = s.resample("MS")
        span_end = lambda d: d + pd.offsets.MonthEnd(0)
    else:
        rs = s.resample("YS")
        span_end = lambda d: d + pd.offsets.YearEnd(0)
    out = pd.DataFrame({
        "new": rs["new"].sum(), "new_ver": rs["new_ver"].sum(),
        "cum": rs["cum"].last(), "cum_ver": rs["cum_ver"].last(),
    }).dropna().reset_index()
    out = out.rename(columns={out.columns[0]: "date"})
    out = out[out["date"].map(span_end) <= D["date"].max()].reset_index(drop=True)
    return derive(out) if not out.empty else None


# ============================================================
# --- Filters (each one a separate dropdown) ---
# ============================================================
RANGES = {"7D": 7, "30D": 30, "90D": 90, "Q (current quarter)": "Q", "180D": 180, "1Y": 365,
          "All": None, "Custom range": "custom"}

f1, f2, f3, f4 = st.columns([1, 1, 1, 2])
with f1:
    gran = st.selectbox("Time Frame", ["Daily", "Weekly", "Monthly", "Yearly"], index=0)
with f2:
    range_choice = st.selectbox("Range", list(RANGES.keys()), index=6)
with f3:
    show_ma = st.selectbox("Moving Average", ["On", "Off"], index=0) == "On"
custom_range = None
if RANGES[range_choice] == "custom":
    with f4:
        custom_range = st.date_input("From – To (UTC)", value=(datetime.now(timezone.utc).date() - timedelta(days=90),
                                                               datetime.now(timezone.utc).date() - timedelta(days=1)))

st.markdown("---")


# ============================================================
# --- Load data ---
# ============================================================
today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

with st.spinner("Loading Ink contract data from the explorer..."):
    D = build_daily(today_str)
    counters = sc(get_counters, default={}, label="explorer counters") or {}

if D is None:
    st.warning("Contract data could not be loaded right now. See the data warnings below.")
    if errors:
        with st.expander("⚠️ Data warnings", expanded=True):
            for e in errors:
                st.write(f"- {e}")
    st.stop()

gran_used = gran
base = aggregate(D, gran)
if base is None or base.empty:
    gran_used, base = "Daily", D
    st.warning(f"No complete {gran.lower()} periods are available yet, so the charts below use the Daily time frame.")

MA_WINDOW = {"Daily": 7, "Weekly": 4, "Monthly": 3, "Yearly": 2}[gran_used]


# ============================================================
# --- KPI helpers (all on the daily frame D) ---
# ============================================================
def ser(col):
    return D[["date", col]].rename(columns={col: "value"})


def pct(cur, prev):
    if cur is None or prev is None or pd.isna(cur) or pd.isna(prev) or prev == 0:
        return None
    return (cur - prev) / prev * 100


def window_sum(df, n):
    """Sum of the last n days vs the n days before."""
    if df is None or len(df) < 2 * n:
        return None, None
    v = df["value"]
    cur, prv = v.tail(n).sum(), v.iloc[-2 * n:-n].sum()
    return cur, pct(cur, prv)


def window_avg(df, n):
    """Average of the last n days vs the n days before."""
    if df is None or len(df) < 2 * n:
        return None, None
    v = df["value"]
    cur, prv = v.tail(n).mean(), v.iloc[-2 * n:-n].mean()
    return cur, pct(cur, prv)


def last_vs_prev(df):
    if df is None or len(df) < 2:
        return None, None
    last, prev = df.iloc[-1]["value"], df.iloc[-2]["value"]
    return last, pct(last, prev)


def ytd_sum(df):
    """Sum since Jan 1 of the latest year vs the same period of the previous year."""
    if df is None or df.empty:
        return None, None
    end = df["date"].max()
    start = pd.Timestamp(year=end.year, month=1, day=1)
    cur = df.loc[df["date"] >= start, "value"].sum()
    prev_start = pd.Timestamp(year=end.year - 1, month=1, day=1)
    prev_end = end - pd.DateOffset(years=1)
    if df["date"].min() > prev_start:        # no full previous-year comparison window
        return cur, None
    prv = df.loc[(df["date"] >= prev_start) & (df["date"] <= prev_end), "value"].sum()
    return cur, pct(cur, prv)


def peak(df):
    row = df.loc[df["value"].idxmax()]
    return row["value"], row["date"]


def ver_share_window(n):
    """Verified share (%) of the contracts deployed in the last n days, and its change in pp vs the n days before."""
    if len(D) < 2 * n:
        return None, None
    n_cur, n_prv = D["new"].tail(n).sum(), D["new"].iloc[-2 * n:-n].sum()
    if not n_cur or not n_prv:
        return None, None
    cur = D["new_ver"].tail(n).sum() / n_cur * 100
    prv = D["new_ver"].iloc[-2 * n:-n].sum() / n_prv * 100
    return cur, cur - prv


def pct_str(x):
    return f"{x:.2f}%" if x is not None and not pd.isna(x) else "N/A"


# ============================================================
# --- KPI cards ---
# ============================================================
POS_COLOR = "#16a34a"       # green for positive change
NEG_COLOR = "#dc2626"       # red for negative change
CARD_COLOR = "#9d70ff"
NEUTRAL_SUB = "#5b3fa6"


def kpi_card(col, label: str, value: str, sub: str = None, sub_color: str = NEUTRAL_SUB):
    """Bold KPI card with a #9d70ff colour pattern; `sub` is the footnote under the value."""
    sub_html = (f'<div style="font-size:14px; font-weight:700; color:{sub_color}; margin-top:2px;">{sub}</div>'
                if sub else '<div style="font-size:14px; margin-top:2px;">&nbsp;</div>')
    col.markdown(
        f"""
<div style="background:linear-gradient(180deg,#f7f2ff 0%,#ece3ff 100%); border:1.5px solid {CARD_COLOR};
            border-left:6px solid {CARD_COLOR}; border-radius:14px; padding:14px 16px; margin-bottom:14px;
            box-shadow:0 2px 8px rgba(157,112,255,0.20); min-height:118px;">
  <div style="font-size:14px; font-weight:700; color:{NEUTRAL_SUB};">{label}</div>
  <div style="font-size:28px; font-weight:800; color:#1a1a1a; line-height:1.25; word-break:break-word;">{value}</div>
  {sub_html}
</div>
""",
        unsafe_allow_html=True,
    )


def change_sub(chg, label: str):
    """Footnote text + colour for a % change: green if positive, red if negative."""
    if chg is None or pd.isna(chg):
        return "N/A", "#6b7280"
    arrow = "▲" if chg > 0 else "▼" if chg < 0 else "●"
    color = POS_COLOR if chg > 0 else NEG_COLOR if chg < 0 else "#6b7280"
    return f"{arrow} {chg:+.2f}% vs {label}", color


def pp_sub(d, label: str):
    """Footnote for a change in percentage points."""
    if d is None or pd.isna(d):
        return "N/A", "#6b7280"
    arrow = "▲" if d > 0 else "▼" if d < 0 else "●"
    color = POS_COLOR if d > 0 else NEG_COLOR if d < 0 else "#6b7280"
    return f"{arrow} {d:+.2f} pp vs {label}", color


def card_chg(col, label, value, ch, ref):
    txt, clr = change_sub(ch, ref)
    kpi_card(col, label, value, txt, clr)


first_day, last_day = D.iloc[0]["date"], D.iloc[-1]["date"]
st.markdown(f"##### Latest complete day: {last_day.strftime('%Y-%m-%d')} (UTC)")
st.caption(f"Data available from {first_day.strftime('%Y-%m-%d')} to {last_day.strftime('%Y-%m-%d')} "
           f"({len(D):,} days). Totals in the first row are live explorer counters.")

new_s, ver_s = ser("new"), ser("new_ver")

# Live totals: explorer counters, falling back to the last point of the cumulative series
cum_now, cum_ver_now = D["cum"].iloc[-1], D["cum_ver"].iloc[-1]
live_total = counters.get("totalContracts", cum_now)
live_ver = counters.get("totalVerifiedContracts", cum_ver_now)
live_rate = live_ver / live_total * 100 if live_total else None
cum_30 = D["cum"].iloc[-31] if len(D) > 30 else None
cumv_30 = D["cum_ver"].iloc[-31] if len(D) > 30 else None
rate_30 = (cumv_30 / cum_30 * 100) if (cum_30 and cumv_30 is not None) else None
total_addr = counters.get("totalAddresses")
share_addr = live_total / total_addr * 100 if total_addr else None

# Row 1 — live totals
r1 = st.columns(4)
card_chg(r1[0], "Total Contracts", fmt_num(live_total), pct(cum_now, cum_30), "30d ago")
card_chg(r1[1], "Verified Contracts", fmt_num(live_ver), pct(cum_ver_now, cumv_30), "30d ago")
txt, clr = pp_sub(live_rate - rate_30 if (live_rate is not None and rate_30 is not None) else None, "30d ago")
kpi_card(r1[2], "Verification Rate (all contracts)", pct_str(live_rate), txt, clr)
kpi_card(r1[3], "Contracts Share of All Addresses", pct_str(share_addr),
         f"of {fmt_num(total_addr)} addresses" if total_addr else None)

# Row 2 — new contracts
r2 = st.columns(4)
v, ch = window_sum(new_s, 7)
card_chg(r2[0], "New Contracts (7d)", fmt_num(v), ch, "previous 7d")
v, ch = window_sum(new_s, 30)
card_chg(r2[1], "New Contracts (30d)", fmt_num(v), ch, "previous 30d")
v, ch = ytd_sum(new_s)
card_chg(r2[2], "New Contracts (ytd)", fmt_num(v), ch, "same period last year")
v, ch = last_vs_prev(new_s)
card_chg(r2[3], "New Contracts (last day)", fmt_num(v), ch, "previous day")

# Row 3 — deployment levels
r3 = st.columns(4)
v, ch = window_avg(new_s, 7)
card_chg(r3[0], "New Contracts — 7D Avg / Day", fmt_num(v), ch, "previous 7d")
v, ch = window_avg(new_s, 30)
card_chg(r3[1], "New Contracts — 30D Avg / Day", fmt_num(v), ch, "previous 30d")
pv, pdate = peak(new_s)
kpi_card(r3[2], "Peak Daily New Contracts", fmt_num(pv), f"📅 {pdate.strftime('%b %d, %Y')}")
today_new = counters.get("lastNewContracts")
kpi_card(r3[3], "Deployed Today (so far)", fmt_num(today_new) if today_new is not None else "N/A",
         "Partial day (UTC)" if today_new is not None else None)

# Row 4 — verified contracts
r4 = st.columns(4)
v, ch = window_sum(ver_s, 7)
card_chg(r4[0], "New Verified (7d)", fmt_num(v), ch, "previous 7d")
v, ch = window_sum(ver_s, 30)
card_chg(r4[1], "New Verified (30d)", fmt_num(v), ch, "previous 30d")
v, ch = last_vs_prev(ver_s)
card_chg(r4[2], "New Verified (last day)", fmt_num(v), ch, "previous day")
pv, pdate = peak(ver_s)
kpi_card(r4[3], "Peak Daily New Verified", fmt_num(pv), f"📅 {pdate.strftime('%b %d, %Y')}")

# Row 5 — verification quality and burstiness
r5 = st.columns(4)
sh7, d7 = ver_share_window(7)
txt, clr = pp_sub(d7, "previous 7d")
kpi_card(r5[0], "Verified Share of New (7d)", pct_str(sh7), txt, clr)
sh30, d30 = ver_share_window(30)
txt, clr = pp_sub(d30, "previous 30d")
kpi_card(r5[1], "Verified Share of New (30d)", pct_str(sh30), txt, clr)
today_ver = counters.get("lastNewVerifiedContracts")
kpi_card(r5[2], "Verified Today (so far)", fmt_num(today_ver) if today_ver is not None else "N/A",
         "Partial day (UTC)" if today_ver is not None else None)
last30 = D.tail(30)
spikes30 = last30[last30["spike_x"] >= SPIKE_MULT]
if not spikes30.empty:
    big = spikes30.loc[spikes30["new"].idxmax()]
    kpi_card(r5[3], "Spike Days (30d)", f"{len(spikes30)}",
             f"Largest: {fmt_num(big['new'])} on {big['date'].strftime('%b %d')}")
else:
    kpi_card(r5[3], "Spike Days (30d)", "0", f"No day ≥ {SPIKE_MULT:.0f}× the 30-day median")


# ============================================================
# --- Key Insights (auto-generated headlines, shown at the top of the page) ---
# ============================================================
TONE_STYLE = {
    "up":      ("▲", "#16a34a"),
    "down":    ("▼", "#dc2626"),
    "neutral": ("●", "#6b7280"),
}


def change_phrase(ch, flat=1.0):
    """('up 5.2%' | 'down 3.1%' | 'flat', tone) for a % change; (None, 'neutral') if unavailable."""
    if ch is None or pd.isna(ch):
        return None, "neutral"
    if abs(ch) < flat:
        return "flat", "neutral"
    return (f"up {abs(ch):.1f}%" if ch > 0 else f"down {abs(ch):.1f}%"), ("up" if ch > 0 else "down")


def _why_last(df, ch):
    """Explain a big day-over-day move of a daily series using only the data."""
    if df is None or len(df) < 9:
        return None
    s_ = df["value"]
    last_v, prev_v = s_.iloc[-1], s_.iloc[-2]
    basev = s_.iloc[-9:-2].mean()                    # 7 days before the previous day
    own = s_.iloc[-8:-1].mean()                      # 7 days before the latest day
    parts = []
    if basev > 0 and abs(prev_v / basev - 1) >= 0.30:
        parts.append(f"base effect: the previous day ({fmt_num(prev_v)}) was already "
                     f"{abs(prev_v / basev - 1) * 100:.0f}% {'above' if prev_v > basev else 'below'} its own trailing 7-day average ({fmt_num(basev)})")
    if own > 0:
        vs = (last_v / own - 1) * 100
        if abs(vs) >= 30:
            parts.append(f"the latest day is {abs(vs):.0f}% {'above' if vs > 0 else 'below'} its trailing 7-day average ({fmt_num(own)}), "
                         f"so it is {'a genuine spike' if vs > 0 else 'a genuine drop'} and not only a rebound")
        elif not parts:
            parts.append(f"the latest day is close to its trailing 7-day average ({fmt_num(own)}), "
                         f"so the swing mostly reflects an unusual previous day")
    rec = df.tail(90)
    wd_mean = rec.assign(wd=rec["date"].dt.dayofweek).groupby("wd")["value"].mean()
    d_last, d_prev = df["date"].iloc[-1].dayofweek, df["date"].iloc[-2].dayofweek
    if d_last in wd_mean.index and d_prev in wd_mean.index and wd_mean[d_prev] > 0:
        wd = (wd_mean[d_last] / wd_mean[d_prev] - 1) * 100
        if abs(wd) >= 20:
            parts.append(f"weekday effect: {WEEKDAYS[d_last]} is typically {abs(wd):.0f}% {'higher' if wd > 0 else 'lower'} than {WEEKDAYS[d_prev]}")
    return "; ".join(parts) if parts else None


def _why_window(df, n, ch, mode):
    """Explain a big n-day window move: vs a longer baseline and whether one day drives it."""
    if df is None or len(df) < 2 * n + 30:
        return None
    v = df["value"]
    cur = v.tail(n)
    parts = []
    basev = v.iloc[-(2 * n + 90):-n]                 # up to ~90 days before the current window
    if basev.mean() > 0:
        vs = (cur.mean() / basev.mean() - 1) * 100
        if abs(vs) >= 30:
            parts.append(f"against a longer baseline ({len(basev)} days before) the window is still {abs(vs):.0f}% "
                         f"{'above' if vs > 0 else 'below'} normal, so it is {'a real surge' if vs > 0 else 'a real slowdown'}")
        else:
            parts.append(f"base effect: the comparison window was unusually {'weak' if ch > 0 else 'strong'}; "
                         f"versus the longer baseline the current level is only {vs:+.0f}%")
    if mode == "sum" and cur.sum() > 0 and cur.max() / cur.sum() >= 2.5 / n:
        d = df["date"].iloc[len(df) - n + int(np.argmax(cur.values))]
        parts.append(f"one day ({d.strftime('%b %d')}) contributes {cur.max() / cur.sum() * 100:.0f}% of the window, so the move is concentrated")
    return "; ".join(parts) if parts else None


def _milestone_text():
    """How long the latest block of contracts took to deploy vs the block before it."""
    step = 1_000_000 if cum_now >= 5_000_000 else 100_000
    if cum_now < 2 * step:
        return None
    a = D.loc[D["cum"] >= cum_now - step, "date"]
    b = D.loc[D["cum"] >= cum_now - 2 * step, "date"]
    if a.empty or b.empty:
        return None
    days_a = max((last_day - a.iloc[0]).days, 1)
    days_b = max((a.iloc[0] - b.iloc[0]).days, 1)
    pace = "faster" if days_a < days_b * 0.9 else "slower" if days_a > days_b * 1.1 else "about the same pace"
    tone = "up" if pace == "faster" else "down" if pace == "slower" else "neutral"
    verdict = f"deployment pace is {pace}" if pace != "about the same pace" else "deployment pace is about the same"
    return tone, (f"The latest <b>{fmt_num(step)}</b> contracts took <b>{days_a} days</b> to deploy, versus {days_b} days "
                  f"for the {fmt_num(step)} before — {verdict}.")


def build_insights():
    out = []                                              # (tone, html)
    day = last_day.strftime("%b %d, %Y")

    # 1) Size of the contract base
    g30 = pct(cum_now, cum_30)
    w, tone = change_phrase(g30, flat=0.05)
    out.append((tone, f"<b>{fmt_num(live_total)}</b> contracts exist on Ink"
                      + (f" — the contract base is {w} over the last 30 days." if w else ".")))

    # 2) Verification
    if live_rate is not None:
        sh30_, d30_ = ver_share_window(30)
        tone = "up" if (d30_ is not None and d30_ >= 0.5) else "down" if (d30_ is not None and d30_ <= -0.5) else "neutral"
        txt = f"<b>{fmt_num(live_ver)}</b> contracts are verified (<b>{live_rate:.2f}%</b> of all contracts)"
        if sh30_ is not None:
            txt += (f"; of the contracts deployed in the last 30 days, <b>{sh30_:.2f}%</b> were verified "
                    f"({d30_:+.2f} pp vs the previous 30 days)." if d30_ is not None else f"; {sh30_:.2f}% of recent deployments were verified.")
        else:
            txt += "."
        out.append((tone, txt))

    # 3) New contracts, last 7 days
    n7, n7ch = window_sum(new_s, 7)
    w, tone = change_phrase(n7ch)
    if n7 is not None:
        out.append((tone, f"<b>{fmt_num(n7)}</b> new contracts were deployed in the last 7 days"
                          + (f" ({w} vs the previous 7 days)." if w else ".")))

    # 4) Momentum (7-day vs 30-day average)
    a7, _ = window_avg(new_s, 7)
    a30, _ = window_avg(new_s, 30)
    if a7 is not None and a30:
        ratio = a7 / a30
        if ratio >= 1.10:
            out.append(("up", f"Deployment activity is <b>accelerating</b>: the 7-day average ({fmt_num(a7)}/day) is "
                              f"{abs(ratio - 1) * 100:.0f}% above the 30-day average ({fmt_num(a30)}/day)."))
        elif ratio <= 0.90:
            out.append(("down", f"Deployment activity is <b>cooling</b>: the 7-day average ({fmt_num(a7)}/day) is "
                                f"{abs(1 - ratio) * 100:.0f}% below the 30-day average ({fmt_num(a30)}/day)."))

    # 5) Latest day
    l_new, l_ch = last_vs_prev(new_s)
    l_ver, _ = last_vs_prev(ver_s)
    w, tone = change_phrase(l_ch)
    if l_new is not None:
        out.append((tone, f"<b>{fmt_num(l_new)}</b> contracts were deployed on {day}"
                          + (f" ({w} vs the day before)" if w else "")
                          + (f", of which {fmt_num(l_ver)} were verified." if l_ver is not None else ".")))

    # 6) Records
    for label, s_ in (("daily new contracts", new_s), ("daily new verified contracts", ver_s)):
        top = s_.loc[s_["value"].idxmax()]
        if top["date"] >= last_day - pd.Timedelta(days=6):
            out.append(("up", f"🏆 <b>New all-time high</b> in {label}: <b>{fmt_num(top['value'])}</b> on {top['date'].strftime('%b %d, %Y')}."))
    top = new_s.loc[new_s["value"].idxmax()]
    if top["date"] < last_day - pd.Timedelta(days=6) and l_new is not None:
        out.append(("neutral", f"All-time peak of daily new contracts: <b>{fmt_num(top['value'])}</b> on {top['date'].strftime('%b %d, %Y')}; "
                               f"the latest day is {l_new / top['value'] * 100:.0f}% of that level."))

    # 7) Burstiness
    s30 = D["new"].tail(30)
    if len(s30) >= 14 and s30.sum() > 0:
        top3 = s30.nlargest(3).sum() / s30.sum() * 100
        n_sp = int((D["spike_x"].tail(30) >= SPIKE_MULT).sum())
        level = "highly bursty" if top3 >= 40 else "somewhat bursty" if top3 >= 25 else "steady"
        out.append(("neutral", f"The 3 busiest days account for <b>{top3:.0f}%</b> of the last 30 days' deployments "
                               f"({n_sp} spike day{'s' if n_sp != 1 else ''} at ≥{SPIKE_MULT:.0f}× the 30-day median) — deployment activity is {level}."))

    # 8) Contracts vs users
    if D["active"].notna().sum() >= 30:
        a_cur = D["active"].tail(7).sum()
        a_prv = D["active"].iloc[-14:-7].sum() if len(D) >= 14 else np.nan
        if a_cur > 0 and a_prv and not pd.isna(a_prv):
            per_cur = D["new"].tail(7).sum() / a_cur * 1000
            per_prv = D["new"].iloc[-14:-7].sum() / a_prv * 1000
            w, tone = change_phrase(pct(per_cur, per_prv))
            out.append((tone, f"Ink saw <b>{per_cur:,.0f}</b> new contracts per 1,000 active accounts over the last 7 days"
                              + (f" ({w} vs the previous week)." if w else ".")))
        rec = D.tail(90).dropna(subset=["active"])
        if len(rec) >= 30 and rec["new"].std() > 0 and rec["active"].std() > 0:
            r_ = rec["new"].corr(rec["active"])
            if pd.notna(r_):
                kind = ("tracks user activity closely" if abs(r_) >= 0.6 else
                        "follows user activity only loosely" if abs(r_) >= 0.3 else
                        "is largely independent of user activity")
                out.append(("neutral", f"Over the last 90 days, daily deployments and daily active accounts have a correlation of "
                                       f"<b>{r_:+.2f}</b> — contract deployment {kind}."))

    # 9) Share of addresses
    if share_addr is not None:
        out.append(("neutral", f"Contracts make up <b>{share_addr:.1f}%</b> of all addresses seen on Ink "
                               f"({fmt_num(live_total)} of {fmt_num(total_addr)}) — a large share is typically created by factories, "
                               f"smart wallets and automated deployers rather than by hand-written applications."))

    # 10) Milestone pace
    ms = _milestone_text()
    if ms:
        out.append(ms)

    # 11) Weekday pattern (last 90 days)
    rec = D.tail(90)
    if len(rec) >= 28:
        g = rec.assign(wd=rec["date"].dt.dayofweek).groupby("wd")["new"].mean()
        best, worst = g.idxmax(), g.idxmin()
        if g[worst] > 0:
            out.append(("neutral", f"Over the last 90 days, <b>{WEEKDAYS_FULL[best]}</b> is the busiest deployment day "
                                   f"({fmt_num(g[best])} contracts on average) and <b>{WEEKDAYS_FULL[worst]}</b> the quietest "
                                   f"({fmt_num(g[worst])}) — a {((g[best] / g[worst]) - 1) * 100:.0f}% gap."))
    out.sort(key=lambda x: 0 if "🏆" in x[1] else 1)         # record-high news goes first (stable sort keeps the rest in order)
    return out


def build_large_moves():
    """(tone, headline_html, why) for every headline indicator with |change| >= LARGE_MOVE_PCT."""
    out = []

    def add(ch, headline, why):
        if ch is None or pd.isna(ch) or abs(ch) < LARGE_MOVE_PCT:
            return
        out.append(("up" if ch > 0 else "down", f"{headline} — <b>{ch:+.0f}%</b>", why))

    # Contract base
    g30 = pct(cum_now, cum_30)
    if g30 is not None and cum_30:
        add(g30, f"Total contracts, last 30 days ({fmt_num(cum_30)} → {fmt_num(cum_now)})",
            f"{fmt_num(cum_now - cum_30)} contracts were added to a base of {fmt_num(cum_30)}; a change this large means "
            f"recent deployment volume is big relative to the existing base.")

    for lab, s_ in (("New contracts", new_s), ("New verified contracts", ver_s)):
        for n in (7, 30):
            v, ch = window_sum(s_, n)
            add(ch, f"{lab}, last {n} days ({fmt_num(v)})", _why_window(s_, n, ch, "sum"))
        for n in (7, 30):
            v, ch = window_avg(s_, n)
            add(ch, f"{lab}, {n}D average ({fmt_num(v)}/day)", _why_window(s_, n, ch, "avg"))
        v, ch = last_vs_prev(s_)
        add(ch, f"{lab}, latest day ({fmt_num(v)})", _why_last(s_, ch))
    v, ch = ytd_sum(new_s)
    if v is not None and ch is not None and abs(ch) >= LARGE_MOVE_PCT and ch > -100:
        end = new_s["date"].max()
        add(ch, f"New contracts, year to date ({fmt_num(v)})",
            f"compared with {fmt_num(v / (1 + ch / 100))} in the same period of {end.year - 1}"
            + ("; a much smaller comparison base amplifies the percentage." if ch > 0 else "."))

    # Verified share of new contracts (relative change of the share)
    for n in (7, 30):
        cur, d = ver_share_window(n)
        if cur is not None and d is not None and cur - d > 0:
            rel = d / (cur - d) * 100
            n_ch = pct(D["new"].tail(n).sum(), D["new"].iloc[-2 * n:-n].sum())
            v_ch = pct(D["new_ver"].tail(n).sum(), D["new_ver"].iloc[-2 * n:-n].sum())
            why = f"the share moved from {cur - d:.2f}% to {cur:.2f}% ({d:+.2f} pp)"
            if n_ch is not None and v_ch is not None:
                why += f"; new contracts changed {n_ch:+.0f}% while verified contracts changed {v_ch:+.0f}%"
            add(rel, f"Verified share of new contracts, last {n} days ({cur:.2f}%)", why)
    out.sort(key=lambda x: -abs(float(x[1].split("<b>")[-1].split("%")[0])))
    return out


insights = build_insights()
large_moves = build_large_moves()
with insights_box:
    items = "".join(
        f'<li style="margin:6px 0;"><span style="color:{TONE_STYLE[t][1]}; font-weight:700;">{TONE_STYLE[t][0]}</span> {txt}</li>'
        for t, txt in insights
    )
    if large_moves:
        lm_items = "".join(
            f'<li style="margin:8px 0;"><span style="color:{TONE_STYLE[t][1]}; font-weight:700;">{TONE_STYLE[t][0]}</span> {head}'
            + (f'<div style="font-size:13.5px; color:#4b5563; margin-left:18px;">Why: {why}.</div>' if why else
               '<div style="font-size:13.5px; color:#4b5563; margin-left:18px;">Why: no single driver stands out in the data.</div>')
            + "</li>"
            for t, head, why in large_moves
        )
        lm_block = (f'<div style="border-top:1px dashed #b99cf9; margin-top:10px; padding-top:8px;">'
                    f'<div style="font-weight:700; font-size:16px;">⚠️ Large moves (±{LARGE_MOVE_PCT:.0f}% or more) — what is behind them</div>'
                    f'<ul style="list-style:none; padding-left:0; margin:6px 0 4px 0;">{lm_items}</ul>'
                    f'<div style="font-size:12px; color:#6b7280;">Explanations show what moved in the data (base effect, outlier days, weekday pattern); '
                    f'they do not identify real-world causes such as campaigns, factories or incentives.</div></div>')
    else:
        lm_block = ('<div style="border-top:1px dashed #b99cf9; margin-top:10px; padding-top:8px; font-size:13.5px; color:#6b7280;">'
                    f'No headline indicator moved by ±{LARGE_MOVE_PCT:.0f}% or more.</div>')
    st.markdown(
        f"""
        <div style="background:#F1EAFE; border:1px solid #d9c8fb; border-left:6px solid #7132f5;
                    border-radius:10px; padding:14px 20px; margin-top:12px; color:#1a1a1a; font-size:15.5px; line-height:1.55;">
            <div style="font-weight:700; font-size:18px; margin-bottom:4px;">📰 Key Insights — latest complete day: {last_day.strftime('%Y-%m-%d')} (UTC)</div>
            <ul style="list-style:none; padding-left:0; margin:6px 0 4px 0;">{items}</ul>
            {lm_block}
            <div style="font-size:12px; color:#6b7280; margin-top:8px;">Auto-generated from the daily data; independent of the Time Frame and Range filters below.</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

st.markdown("---")


# ============================================================
# --- Chart helpers ---
# ============================================================
def in_range(df: pd.DataFrame, is_daily: bool = False) -> pd.DataFrame:
    if df is None or df.empty:
        return df
    sel = RANGES[range_choice]
    end = df["date"].max()
    if sel is None:
        return df
    if sel == "custom":
        if isinstance(custom_range, (tuple, list)) and len(custom_range) == 2:
            lo, hi = pd.Timestamp(custom_range[0]), pd.Timestamp(custom_range[1])
            out = df[(df["date"] >= lo) & (df["date"] <= hi)]
        else:
            out = df
    elif sel == "Q":                                 # current calendar quarter to date
        start = pd.Timestamp(year=end.year, month=3 * ((end.month - 1) // 3) + 1, day=1)
        out = df[df["date"] >= start]
    else:
        out = df[df["date"] > end - timedelta(days=sel)]
    if not is_daily and len(out) < 2 and len(df) >= 2:   # coarse time frame + short range -> keep at least 2 periods
        return df.tail(2)
    return out


view = in_range(base)                       # selected time frame + range
view_daily = in_range(D, is_daily=True)     # selected range, always daily (weekday / spike / distribution charts)
if gran_used != "Daily" and len(view) <= 2 and RANGES[range_choice] not in (None,):
    st.caption("The selected range holds fewer than two complete periods for this time frame; the latest periods are shown.")


def tf_title(title: str) -> str:
    return title if gran_used == "Daily" else f"{title} — {gran_used}"


def style_layout(fig, title, units=None, legend=False):
    """Title top-left; legend (when shown) centred and pushed down, clear of the title."""
    fig.update_layout(
        title=dict(text=title, x=0.0, xanchor="left", y=0.97, yanchor="top"),
        height=380,                                   # same height and top margin for every chart, so left/right charts align
        margin=dict(l=10, r=10, t=100, b=10),
        yaxis_title=units, xaxis_title=None, hovermode="x unified", plot_bgcolor="white",
        showlegend=legend,
        legend=dict(orientation="h", x=0.5, xanchor="center", y=1.04, yanchor="bottom"),
    )
    return fig


def bar_chart(title, col, units):
    """Purple bars + black moving-average line."""
    df = view
    fig = go.Figure(go.Bar(x=df["date"], y=df[col], marker_color=ACCENT, name=title))
    legend = bool(show_ma)
    if legend and len(df) > MA_WINDOW:
        fig.add_trace(go.Scatter(x=df["date"], y=df[col].rolling(MA_WINDOW).mean(), mode="lines",
                                 line=dict(color=MA_COLOR, width=2), name=f"{MA_WINDOW}-period MA"))
    return style_layout(fig, tf_title(title), units, legend=legend)


def area_chart(title, col, units):
    df = view
    fig = go.Figure(go.Scatter(x=df["date"], y=df[col], mode="lines", fill="tozeroy",
                               line=dict(color=ACCENT, width=2), fillcolor=ACCENT_FILL, name=title))
    return style_layout(fig, tf_title(title), units)


def line_chart(title, col, units, df=None):
    """Black line."""
    df = view if df is None else df
    fig = go.Figure(go.Scatter(x=df["date"], y=df[col], mode="lines",
                               line=dict(color=MA_COLOR, width=2), name=title))
    return style_layout(fig, tf_title(title) if df is view else title, units)


def verified_split_chart():
    """New contracts split into verified (purple) and unverified (light purple)."""
    df = view
    fig = go.Figure()
    fig.add_trace(go.Bar(x=df["date"], y=df["new_ver"], marker_color=ACCENT, name="Verified"))
    fig.add_trace(go.Bar(x=df["date"], y=df["unver"], marker_color=ACCENT_LIGHT, name="Unverified"))
    fig.update_layout(barmode="stack")
    return style_layout(fig, tf_title("New Contracts: Verified vs Unverified"), "contracts", legend=True)


def weekday_chart(col, title, units):
    """Average of the daily value by weekday over the selected range."""
    if view_daily is None or view_daily.empty:
        return None
    g = view_daily.assign(wd=view_daily["date"].dt.dayofweek).groupby("wd")[col].mean().reindex(range(7))
    fig = go.Figure(go.Bar(x=WEEKDAYS, y=g.values, marker_color=ACCENT,
                           text=[fmt_num(x) if pd.notna(x) else "" for x in g.values], textposition="outside"))
    return style_layout(fig, f"{title} (Selected Range)", units)


def spike_chart():
    """Daily new contracts; spike days (>= 3x trailing 30-day median) in black, with the median as a line."""
    df = view_daily
    if df is None or df.empty:
        return None
    is_sp = df["spike_x"] >= SPIKE_MULT
    fig = go.Figure()
    fig.add_trace(go.Bar(x=df["date"], y=df["new"].where(~is_sp), marker_color=ACCENT, name="Regular day"))
    fig.add_trace(go.Bar(x=df["date"], y=df["new"].where(is_sp), marker_color="#000000",
                         name=f"Spike day (≥{SPIKE_MULT:.0f}× median)"))
    fig.add_trace(go.Scatter(x=df["date"], y=df["med30"], mode="lines", line=dict(color=ACCENT_LIGHT, width=2),
                             name="Trailing 30-day median"))
    fig.update_layout(barmode="stack")
    return style_layout(fig, "Daily New Contracts — Spike Days", "contracts", legend=True)


def distribution_chart():
    df = view_daily
    if df is None or df.empty:
        return None
    fig = go.Figure(go.Histogram(x=df["new"], nbinsx=30, marker_color=ACCENT, name="Days"))
    fig.update_layout(bargap=0.05)
    style_layout(fig, "Distribution of Daily New Contracts (Selected Range)", "number of days")
    fig.update_layout(xaxis_title="new contracts per day", hovermode="closest")
    return fig


def users_scatter():
    df = view_daily
    if df is None or df.empty:
        return None
    d = df.dropna(subset=["active"])
    if d.empty:
        return None
    fig = go.Figure(go.Scatter(x=d["active"], y=d["new"], mode="markers",
                               marker=dict(color=ACCENT, size=7, opacity=0.6),
                               text=d["date"].dt.strftime("%Y-%m-%d"), hovertemplate="%{text}<br>active: %{x:,.0f}<br>new contracts: %{y:,.0f}<extra></extra>",
                               name="Day"))
    style_layout(fig, "New Contracts vs Active Accounts (each dot = one day)", "new contracts")
    fig.update_layout(xaxis_title="active accounts", hovermode="closest")
    return fig


def section_banner(title: str):
    """Full-width horizontal banner for a section heading, styled like the KPI cards."""
    st.markdown(
        f"""
<div style="background:linear-gradient(180deg,#f7f2ff 0%,#ece3ff 100%); border:1.5px solid {CARD_COLOR};
            border-left:6px solid {CARD_COLOR}; border-radius:14px; padding:12px 18px; margin:18px 0 14px 0;
            box-shadow:0 2px 8px rgba(157,112,255,0.20); width:100%;">
  <div style="font-size:24px; font-weight:800; color:#1a1a1a;">{title}</div>
</div>
""",
        unsafe_allow_html=True,
    )


def row(left, right):
    c1, c2 = st.columns(2)
    with c1:
        show_chart(left)
    with c2:
        show_chart(right)


# ============================================================
# --- Contract Deployments ---
# ============================================================
section_banner("Contract Deployments")
row(bar_chart("New Contracts", "new", "contracts"),
    area_chart("Cumulative Contracts", "cum", "contracts"))
row(line_chart("Contract Base Growth Rate (%)", "growth", "% vs previous period"),
    weekday_chart("new", "Average New Contracts by Day of Week", "New contracts"))
row(spike_chart(), distribution_chart())

# ============================================================
# --- Verification ---
# ============================================================
section_banner("Contract Verification")
row(bar_chart("New Verified Contracts", "new_ver", "contracts"),
    area_chart("Cumulative Verified Contracts", "cum_ver", "contracts"))
row(verified_split_chart(),
    line_chart("Verified Share of New Contracts (%)", "ver_share", "% of new contracts"))
row(line_chart("Verification Rate of All Contracts (%)", "cum_rate", "% of all contracts"),
    weekday_chart("new_ver", "Average New Verified Contracts by Day of Week", "New verified contracts"))

# ============================================================
# --- Deployments vs users ---
# ============================================================
if D["active"].notna().any():
    section_banner("Deployments vs Users")
    pk = view_daily.dropna(subset=["per_k"]) if view_daily is not None else None
    row(line_chart("New Contracts per 1,000 Active Accounts", "per_k", "contracts / 1,000 accounts", df=pk) if pk is not None and not pk.empty else None,
        users_scatter())

st.markdown("---")

# ============================================================
# --- Top deployment days ---
# ============================================================
st.subheader("Top Deployment Days (Selected Range)")
if view_daily is not None and not view_daily.empty:
    top = view_daily.nlargest(10, "new")
    top_tbl = pd.DataFrame({
        "Date": top["date"].dt.strftime("%Y-%m-%d"),
        "New Contracts": top["new"].map(lambda x: f"{x:,.0f}"),
        "× 30D Median": top["spike_x"].map(lambda x: f"{x:.1f}×" if pd.notna(x) else "N/A"),
        "New Verified": top["new_ver"].map(lambda x: f"{x:,.0f}"),
        "Verified Share": top["ver_share"].map(pct_str),
        "Share of Range Total": (top["new"] / view_daily["new"].sum() * 100).map(lambda x: f"{x:.1f}%"),
    })
    st.dataframe(top_tbl, use_container_width=True, hide_index=True)
    st.caption("× 30D Median compares the day with the median of the 30 days before it (a spike day is ≥ "
               f"{SPIKE_MULT:.0f}×). Share of Range Total is the day's share of all contracts deployed in the selected range.")
else:
    st.info("No data in the selected range.")

# ============================================================
# --- Monthly summary table ---
# ============================================================
st.subheader("Monthly Summary")

m = D.assign(month=D["date"].dt.to_period("M"))
monthly = m.groupby("month").agg(
    days=("date", "count"),
    new=("new", "sum"),
    new_ver=("new_ver", "sum"),
    avg_new=("new", "mean"),
    peak_new=("new", "max"),
    cum_end=("cum", "last"),
    cumv_end=("cum_ver", "last"),
).reset_index()
monthly["ver_share"] = monthly["new_ver"] / monthly["new"].where(monthly["new"] > 0) * 100
monthly["rate_end"] = monthly["cumv_end"] / monthly["cum_end"].where(monthly["cum_end"] > 0) * 100
monthly["growth"] = monthly["cum_end"].pct_change() * 100
monthly = monthly.sort_values("month", ascending=False)

month_tbl = pd.DataFrame({
    "Month": monthly["month"].astype(str) + monthly["month"].map(
        lambda p: " (partial)" if p == pd.Period(last_day, "M") and last_day != last_day + pd.offsets.MonthEnd(0) else ""),
    "Days": monthly["days"],
    "New Contracts": monthly["new"].map(lambda x: f"{x:,.0f}"),
    "Avg Daily New": monthly["avg_new"].map(lambda x: f"{x:,.0f}"),
    "Peak Day": monthly["peak_new"].map(lambda x: f"{x:,.0f}"),
    "New Verified": monthly["new_ver"].map(lambda x: f"{x:,.0f}"),
    "Verified Share of New": monthly["ver_share"].map(pct_str),
    "Total Contracts (month end)": monthly["cum_end"].map(lambda x: f"{x:,.0f}"),
    "Verification Rate (month end)": monthly["rate_end"].map(pct_str),
    "MoM Growth": monthly["growth"].map(lambda x: f"{x:+.2f}%" if pd.notna(x) else "N/A"),
})
st.dataframe(month_tbl, use_container_width=True, hide_index=True)
st.caption("Verified Share of New = verified ÷ new contracts deployed in the month. Verification Rate = verified ÷ all "
           "contracts at month end. MoM Growth compares the contract base at month end with the previous month end.")

# ============================================================
# --- Detailed data table + download ---
# ============================================================
st.subheader(f"Detailed Data — {gran_used}")

detail = view.sort_values("date", ascending=False)
detail_tbl = pd.DataFrame({
    "Date": detail["date"].dt.strftime("%Y-%m-%d"),
    "New Contracts": detail["new"].astype("int64"),
    "New Verified": detail["new_ver"].astype("int64"),
    "New Unverified": detail["unver"].astype("int64"),
    "Verified Share of New (%)": detail["ver_share"].round(2),
    "Total Contracts": detail["cum"].astype("int64"),
    "Total Verified": detail["cum_ver"].astype("int64"),
    "Verification Rate (%)": detail["cum_rate"].round(3),
    "Growth (%)": detail["growth"].round(3),
})
st.dataframe(detail_tbl, use_container_width=True, hide_index=True)
st.download_button("Download CSV", data=detail_tbl.to_csv(index=False).encode("utf-8"),
                   file_name=f"ink_contracts_{gran_used.lower()}.csv", mime="text/csv")

st.markdown("---")

# ============================================================
# --- Sources ---
# ============================================================
st.subheader("Sources")
st.markdown(
    """
| Metric | Meaning | Source |
|---|---|---|
| New Contracts | Number of new contracts in the network | [Ink Explorer](https://explorer.inkonchain.com/stats/newContracts) · `.../stats-service/api/v1/lines/newContracts` |
| Cumulative Contracts | Cumulative contract growth over time | Ink Explorer · `.../stats-service/api/v1/lines/contractsGrowth` |
| New Verified Contracts | Number of newly verified contracts | [Ink Explorer](https://explorer.inkonchain.com/stats/newVerifiedContracts) · `.../stats-service/api/v1/lines/newVerifiedContracts` |
| Cumulative Verified Contracts | Cumulative verified contract growth over time | Ink Explorer · `.../stats-service/api/v1/lines/verifiedContractsGrowth` |
| Live totals (KPI row 1, "so far today") | Total / verified contracts, total addresses, contracts and verifications deployed today | Ink Explorer · `.../stats-service/api/v1/counters` |
| Active accounts (deployments vs users) | Daily active accounts | Ink Explorer · `.../stats-service/api/v1/lines/activeAccounts` |
| Unverified, verified shares, verification rates, growth rate, spike days, weekday patterns, weekly / monthly / yearly time frames, summaries | Derived | Calculated in this app from the series above |
"""
)
st.caption(
    "Notes: the still-running day (flagged approximate by the API) is excluded from all series; the 'so far today' KPIs come "
    "from the live counters and cover a partial day. Weekly, Monthly and Yearly views are built from the daily series "
    "(new contracts are summed, totals take the last value of the period) and incomplete periods are dropped. 'Verified' means "
    "the contract's source code has been verified on the explorer. A 'contract' is any deployed contract — including "
    "factory-created clones and smart wallets — so counts can be far larger than the number of distinct applications. "
    f"Spike day = at least {SPIKE_MULT:.0f}× the median of the previous 30 days. 'Q' range = current calendar quarter to date. "
    "Period changes compare against the equal-length preceding period (YTD: same dates of the previous year). "
    "Moving average window: 7 (Daily) / 4 (Weekly) / 3 (Monthly) / 2 (Yearly) periods."
)

if errors:
    with st.expander("⚠️ Data warnings"):
        for e in errors:
            st.write(f"- {e}")

st.markdown(
    f"""<div style="margin-top:25px; font-size:13px; color:gray;">
Last refreshed: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}</div>""",
    unsafe_allow_html=True,
)
