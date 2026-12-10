import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import re
import requests
from datetime import datetime, timedelta

# ============================================================
# --- Page Config ---
# ============================================================
st.set_page_config(
    page_title="Ink Chain - Stablecoins",
    page_icon="https://explorer.inkonchain.com/assets/configs/network_icon.svg",
    layout="wide"
)

CHAIN_NAME = "Ink"          # exact chain key as used by DefiLlama
ACCENT = "#4A90E2"          # page intro box
BOX_BG = "#E5F2FF"
CHART_COLOR = "#7132f5"     # charts
TITLE_SIZE = 22             # chart-title font size
POS_COLOR = "#16a34a"       # green for positive change
NEG_COLOR = "#dc2626"       # red for negative change
CARD_COLOR = "#9d70ff"
NEUTRAL_SUB = "#5b3fa6"

# Purple spectrum built around #7132f5 (dark -> light), used for the donut charts.
PURPLE_SPECTRUM = [
    "#4a0fb8", "#5a1ed1", "#7132f5", "#8a54f7", "#a377f9",
    "#bc9afb", "#d5bdfd", "#e2cffe", "#ede1fe", "#f5eefe",
]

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
# ============================================================
# --- Title with Logo ---
# ============================================================
st.markdown(
    """
<div style="display: flex; align-items: center; gap: 15px;">
<img src="https://img.cryptorank.io/coins/ink1729850762329.png" alt="ink" style="width:60px; height:60px;">
<h1 style="margin: 0;">Ink Chain — Stablecoins</h1>
</div>
""",
    unsafe_allow_html=True
)

st.markdown(
    f"""
<div style="
background-color: {BOX_BG};
border-left: 6px solid {ACCENT};
padding: 15px;
border-radius: 10px;
margin-top: 10px;
color: #1a1a1a;
font-size: 16px;
line-height: 1.6;
">
This page tracks the <b>circulating supply of stablecoins</b> bridged to / minted on the
<b>Ink</b> chain — total supply trend, per-token breakdown, peg mechanism, and price
(depeg) monitoring. 
</div>
""",
    unsafe_allow_html=True
)

st.markdown("")
st.markdown(
    """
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
st.markdown("")

# ============================================================
# --- Data Fetchers (DefiLlama free API) ---
# ============================================================

def _pick(d, peg):
    """Value from a {'peggedUSD': x, 'peggedEUR': y, ...} dict: the coin's own peg type first,
    then peggedUSD, then any other non-null value (so non-USD-pegged coins are not dropped)."""
    if not isinstance(d, dict) or not d:
        return None
    for k in (peg, "peggedUSD"):
        if d.get(k) is not None:
            return d[k]
    for v in d.values():
        if v is not None:
            return v
    return None


def stablecoin_logo(name: str):
    """Icon URL for a stablecoin (DefiLlama icon CDN, slug built from the coin's name)."""
    if not name:
        return None
    slug = re.sub(r"[^a-z0-9.\-]", "", str(name).strip().lower().replace(" ", "-"))
    return f"https://icons.llamao.fi/icons/pegged/{slug}?w=48&h=48" if slug else None


@st.cache_data(ttl=3600, show_spinner=False)
def get_stablecoins_on_chain(chain: str) -> pd.DataFrame:
    """Per-stablecoin breakdown for a single chain, with current/prev-day/week/month supply."""
    url = "https://stablecoins.llama.fi/stablecoins?includePrices=true"
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    assets = r.json().get("peggedAssets", []) or []

    rows = []
    for a in assets:
        chain_circ = (a.get("chainCirculating") or {}).get(chain)
        if not chain_circ:
            continue
        peg = a.get("pegType")
        current = _pick(chain_circ.get("current"), peg)
        if not current:
            continue
        rows.append({
            "Logo": stablecoin_logo(a.get("name")),
            "Name": a.get("name"),
            "Symbol": a.get("symbol"),
            "Peg Type": peg,
            "Peg Mechanism": a.get("pegMechanism") or "unknown",
            "Supply": current,
            "Supply Prev Day": _pick(chain_circ.get("circulatingPrevDay"), peg),
            "Supply Prev Week": _pick(chain_circ.get("circulatingPrevWeek"), peg),
            "Supply Prev Month": _pick(chain_circ.get("circulatingPrevMonth"), peg),
            "Price": a.get("price"),
        })
    return pd.DataFrame(rows)


@st.cache_data(ttl=3600, show_spinner=False)
def get_stablecoin_chart(chain: str) -> pd.DataFrame:
    """Historical total stablecoin circulating supply (USD value, all peg types) on a single chain."""
    url = f"https://stablecoins.llama.fi/stablecoincharts/{chain}"
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    data = r.json() or []
    rows = []
    for d in data:
        usd = d.get("totalCirculatingUSD") or {}
        vals = [v for v in usd.values() if isinstance(v, (int, float))]
        if not vals:
            continue
        rows.append({"date": pd.to_datetime(int(d.get("date")), unit="s"), "supply": sum(vals)})
    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.sort_values("date").reset_index(drop=True)
    return df


try:
    with st.spinner("Loading stablecoin data from DefiLlama..."):
        stable_df = get_stablecoins_on_chain(CHAIN_NAME)
        chart_df = get_stablecoin_chart(CHAIN_NAME)
except Exception as e:
    st.error(f"Failed to fetch data from DefiLlama API: {e}")
    st.stop()

if stable_df.empty and chart_df.empty:
    st.warning("No stablecoin data returned for Ink.")
    st.stop()

# ============================================================
# --- Per-token % Changes ---
# ============================================================
if not stable_df.empty:
    stable_df["Change 1d (%)"] = stable_df.apply(
        lambda r: (r["Supply"] - r["Supply Prev Day"]) / r["Supply Prev Day"] * 100
        if r["Supply Prev Day"] else None, axis=1
    )
    stable_df["Change 7d (%)"] = stable_df.apply(
        lambda r: (r["Supply"] - r["Supply Prev Week"]) / r["Supply Prev Week"] * 100
        if r["Supply Prev Week"] else None, axis=1
    )
    stable_df["Change 30d (%)"] = stable_df.apply(
        lambda r: (r["Supply"] - r["Supply Prev Month"]) / r["Supply Prev Month"] * 100
        if r["Supply Prev Month"] else None, axis=1
    )
    # Market cap = supply x current price (USD). If a USD-pegged coin has no price, assume $1.
    price_used = stable_df["Price"].where(stable_df["Price"].notna(),
                                          stable_df["Peg Type"].eq("peggedUSD").map({True: 1.0, False: None}))
    stable_df["Market Cap"] = stable_df["Supply"] * price_used
    mc_total = stable_df["Market Cap"].sum()
    stable_df["Share of Market Cap (%)"] = stable_df["Market Cap"] / mc_total * 100 if mc_total else None
    stable_df = stable_df.sort_values("Market Cap", ascending=False).reset_index(drop=True)

# ============================================================
# --- KPI Calculations ---
# ============================================================
num_stablecoins = stable_df.shape[0] if not stable_df.empty else 0
list_total = stable_df["Supply"].sum() if not stable_df.empty else 0          # sum of per-token supplies
market_cap = stable_df["Market Cap"].sum() if not stable_df.empty else 0       # sum of supply x price

# Headline total = the LAST POINT of the chart series, so the KPI and the chart always agree.
# (Falls back to the per-token sum only if the chart series is unavailable.)
chart_total = None
chart_change_7d = chart_change_30d = None
chart_delta_7d = chart_delta_30d = None
if not chart_df.empty:
    latest_date = chart_df["date"].max()
    latest_val = chart_df.loc[chart_df["date"] == latest_date, "supply"].values[0]
    chart_total = latest_val

    def _past(days):
        past = chart_df[chart_df["date"] <= latest_date - timedelta(days=days)]
        return past.iloc[-1]["supply"] if not past.empty else None

    p7, p30 = _past(7), _past(30)
    if p7:
        chart_change_7d, chart_delta_7d = (latest_val - p7) / p7 * 100, latest_val - p7
    if p30:
        chart_change_30d, chart_delta_30d = (latest_val - p30) / p30 * 100, latest_val - p30
total_supply = chart_total if chart_total is not None else list_total

top_stable = stable_df.iloc[0] if not stable_df.empty else None      # largest by market cap
top_stable_share = (top_stable["Market Cap"] / market_cap * 100) if (top_stable is not None and market_cap) else None

depegged = stable_df[(stable_df["Price"].notna()) & ((stable_df["Price"] < 0.98) | (stable_df["Price"] > 1.02))] if not stable_df.empty else pd.DataFrame()


def fmt_usd(x):
    if x is None:
        return "N/A"
    if abs(x) >= 1e9:
        return f"${x/1e9:,.2f}B"
    if abs(x) >= 1e6:
        return f"${x/1e6:,.2f}M"
    if abs(x) >= 1e3:
        return f"${x/1e3:,.2f}K"
    return f"${x:,.2f}"


def fmt_pct(x):
    return "N/A" if x is None or pd.isna(x) else f"{x:+.2f}%"


# ============================================================
# --- KPI cards ---
# ============================================================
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


def usd_delta_sub(delta, label: str):
    """Footnote with an absolute USD change (green if up, red if down)."""
    if delta is None or pd.isna(delta):
        return None, NEUTRAL_SUB
    arrow = "▲" if delta > 0 else "▼" if delta < 0 else "●"
    color = POS_COLOR if delta > 0 else NEG_COLOR if delta < 0 else "#6b7280"
    sign = "+" if delta > 0 else "−" if delta < 0 else ""
    return f"{arrow} {sign}{fmt_usd(abs(delta))} vs {label}", color


as_of = chart_df["date"].max().strftime("%Y-%m-%d") if not chart_df.empty else datetime.utcnow().strftime("%Y-%m-%d")
st.markdown(f"##### As of {as_of}")

# Row 1 — total supply / market cap / number of coins
r1 = st.columns(3)
txt, clr = change_sub(chart_change_7d, "7d ago")
kpi_card(r1[0], "Total Stablecoin Supply", fmt_usd(total_supply), txt, clr)
kpi_card(r1[1], "Stablecoin Market Cap", fmt_usd(market_cap), "Supply × current price")
kpi_card(r1[2], "Distinct Stablecoins", f"{num_stablecoins}")

# Row 2 — 7d / 30d change and the dominant coin
r2 = st.columns(3)
txt, clr = usd_delta_sub(chart_delta_7d, "7d ago")
kpi_card(r2[0], "Supply Change (7d)", fmt_pct(chart_change_7d), txt, clr)
txt, clr = usd_delta_sub(chart_delta_30d, "30d ago")
kpi_card(r2[1], "Supply Change (30d)", fmt_pct(chart_change_30d), txt, clr)
kpi_card(r2[2], "Dominant Stablecoin", top_stable["Symbol"] if top_stable is not None else "N/A",
         f"{top_stable_share:.2f}% of market cap" if top_stable_share is not None else None)

# Why the per-token sum can differ from the headline total (shown only when it matters)
if chart_total and list_total and abs(list_total - chart_total) / chart_total > 0.01:
    st.caption(
        f"ℹ️ The headline supply ({fmt_usd(chart_total)}) is the latest point of the chart below, which values every "
        f"stablecoin in USD. The per-token list sums to {fmt_usd(list_total)} because it counts each coin in its own "
        f"peg units and is refreshed at a slightly different time."
    )

if not depegged.empty:
    names = ", ".join(f"{r['Symbol']} (${r['Price']:.3f})" for _, r in depegged.iterrows())
    st.warning(f"⚠️ Potential depeg detected: {names}")

st.markdown("---")

# ============================================================
# --- Historical Total Supply Chart (with range selector) ---
# ============================================================
if not chart_df.empty:
    range_map = {"7D": 7, "30D": 30, "90D": 90, "180D": 180, "1Y": 365, "All": None}
    range_choice = st.radio("Range", list(range_map.keys()), horizontal=True, index=5, label_visibility="collapsed")

    days = range_map[range_choice]
    latest_date = chart_df["date"].max()
    plot_df = chart_df if days is None else chart_df[chart_df["date"] >= (latest_date - timedelta(days=days))]

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=plot_df["date"], y=plot_df["supply"],
        mode="lines", fill="tozeroy",
        line=dict(color=CHART_COLOR, width=2),
        fillcolor="rgba(113,50,245,0.15)",
        name="Stablecoin Supply"
    ))
    fig.update_layout(
        title=dict(text="Total Stablecoin Supply Over Time", font=dict(size=TITLE_SIZE)),
        height=440,
        margin=dict(l=10, r=10, t=60, b=10),
        yaxis_title="Supply (USD)",
        xaxis_title=None,
        hovermode="x unified",
        plot_bgcolor="white"
    )
    st.plotly_chart(fig, use_container_width=True)
else:
    st.info("No historical stablecoin supply chart available for Ink.")

st.markdown("---")

# ============================================================
# --- Supply Share & Peg Mechanism (collapsed donut charts) ---
# ============================================================
def collapse_donut(df: pd.DataFrame, label_col: str, value_col: str, title: str, key: str,
                   min_share: float = 3.0, max_slices: int = 7):
    """Donut chart where small slices (< min_share % or beyond the top `max_slices`) are collapsed into one
    'Others' slice. A checkbox expands them back into individual slices."""
    d = df[df[value_col] > 0][[label_col, value_col]].sort_values(value_col, ascending=False).reset_index(drop=True)
    if d.empty:
        st.info("No data available.")
        return
    total = d[value_col].sum()
    small = (d[value_col] / total * 100 < min_share) | (d.index >= max_slices)
    collapsible = int(small.sum()) >= 2
    expand = st.checkbox("Expand 'Others' into individual slices", value=False, key=key, disabled=not collapsible)

    hover = [""] * len(d)
    if collapsible and not expand:
        others = d[small]
        main = d[~small]
        members = ", ".join(f"{r[label_col]} ({r[value_col] / total * 100:.1f}%)" for _, r in others.head(8).iterrows())
        if len(others) > 8:
            members += f", +{len(others) - 8} more"
        plot = pd.concat([main, pd.DataFrame({label_col: [f"Others ({len(others)})"], value_col: [others[value_col].sum()]})],
                         ignore_index=True)
        hover = [""] * len(main) + [f"<br>{members}"]
    else:
        plot = d
    colors = [PURPLE_SPECTRUM[i % len(PURPLE_SPECTRUM)] for i in range(len(plot))]
    fig = go.Figure(go.Pie(
        labels=plot[label_col], values=plot[value_col], hole=0.55, sort=False,
        marker=dict(colors=colors, line=dict(color="white", width=1.5)),
        textinfo="percent+label", textposition="inside",
        customdata=hover,
        hovertemplate="%{label}<br>%{value:,.0f} (%{percent})%{customdata}<extra></extra>",
    ))
    fig.update_layout(
        title=dict(text=title, font=dict(size=TITLE_SIZE)),
        height=440, margin=dict(l=10, r=10, t=60, b=10), showlegend=False,
    )
    st.plotly_chart(fig, use_container_width=True)


col_left, col_right = st.columns(2)

with col_left:
    if not stable_df.empty:
        collapse_donut(stable_df, "Symbol", "Supply", "Supply Share by Stablecoin", key="donut_share")
    else:
        st.info("No per-token data available.")

with col_right:
    if not stable_df.empty:
        mech_df = stable_df.groupby("Peg Mechanism", as_index=False)["Supply"].sum()
        collapse_donut(mech_df, "Peg Mechanism", "Supply", "Supply by Peg Mechanism", key="donut_mech")
    else:
        st.info("No per-token data available.")

st.markdown("---")

# ============================================================
# --- Full Stablecoins Table ---
# ============================================================
st.subheader("Stablecoins on Ink — Full List")

if not stable_df.empty:
    display_df = stable_df[[
        "Logo", "Name", "Symbol", "Peg Type", "Peg Mechanism", "Supply", "Price", "Market Cap",
        "Share of Market Cap (%)", "Change 1d (%)", "Change 7d (%)", "Change 30d (%)"
    ]].copy()
    display_df["Supply"] = display_df["Supply"].apply(fmt_usd)
    display_df["Market Cap"] = display_df["Market Cap"].apply(lambda x: fmt_usd(x) if pd.notnull(x) else "N/A")
    for col in ["Change 1d (%)", "Change 7d (%)", "Change 30d (%)"]:
        display_df[col] = display_df[col].apply(fmt_pct)
    display_df["Price"] = display_df["Price"].apply(lambda x: f"${x:.4f}" if pd.notnull(x) else "N/A")
    display_df["Share of Market Cap (%)"] = display_df["Share of Market Cap (%)"].fillna(0.0)

    # Height fits every row, so the whole list is visible without scrolling inside the table
    table_height = 38 + 35 * len(display_df) + 3
    st.dataframe(
        display_df, use_container_width=True, hide_index=True, height=table_height,
        column_config={
            "Logo": st.column_config.ImageColumn("Logo", width="small"),
            "Share of Market Cap (%)": st.column_config.ProgressColumn(
                "Share of Market Cap", format="%.2f%%", min_value=0, max_value=100),
        },
    )
    st.caption(
        "Supply is in units of each coin's peg (≈ token count). Market Cap = Supply × current price "
        "(a USD-pegged coin with no price is valued at $1). Share = the coin's market cap ÷ the total market cap "
        "of all stablecoins listed here."
    )
else:
    st.info("No stablecoin data available for Ink at this time.")

# ============================================================
# --- Footer ---
# ============================================================
st.markdown(
    f"""
<div style="margin-top:25px; font-size:13px; color:gray;">
Data source: <a href="https://defillama.com/stablecoins/chains/Ink" target="_blank">DefiLlama</a> (free public API, stablecoins.llama.fi) ·
Last refreshed: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')} (cached hourly)
</div>
""",
    unsafe_allow_html=True
)
