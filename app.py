import requests
import pandas as pd
import streamlit as st
from streamlit_gsheets import GSheetsConnection

# ---------------------------------------------------------
# 1. PAGE CONFIG & CONSTANTS
# ---------------------------------------------------------
st.set_page_config(
    page_title="Brewers Prospect & PSA 10 Tracker",
    page_icon="⚾",
    layout="wide",
)

BASE_URL = "https://statsapi.mlb.com/api/v1"

DEFAULT_WATCHLIST = [
    {
        "Player": "Jesus Made",
        "Card": "2025 Bowman Chrome 1st #BCP-50 (PSA 10)",
        "Strategy": "Long-Term Hold",
        "Buy_Price": 97.00,
        "Current_Comp": 97.00,
        "PSA_10_Pop": 1250,
        "Owned": True,
    },
    {
        "Player": "Luis Pena",
        "Card": "2025 Bowman Chrome 1st #BCP-38 (PSA 10)",
        "Strategy": "Long-Term Hold",
        "Buy_Price": 48.00,
        "Current_Comp": 48.00,
        "PSA_10_Pop": 680,
        "Owned": True,
    },
    {
        "Player": "Andrew Fischer",
        "Card": "2026 Bowman Chrome 1st #BCP-149 (PSA 10)",
        "Strategy": "Short-Term Flip",
        "Buy_Price": 42.00,
        "Current_Comp": 42.00,
        "PSA_10_Pop": 210,
        "Owned": True,
    },
    {
        "Player": "Jett Williams",
        "Card": "2022 Bowman Draft 1st #BDC-190 (PSA 10)",
        "Strategy": "Short-Term Flip",
        "Buy_Price": 0.00,
        "Current_Comp": 40.00,
        "PSA_10_Pop": 940,
        "Owned": False,
    },
]

LEVEL_MAP = {
    1: "MLB",
    11: "Triple-A (AAA)",
    12: "Double-A (AA)",
    13: "High-A (A+)",
    14: "Single-A (A)",
    16: "Rookie / Complex",
}

# ---------------------------------------------------------
# 2. MLB STATS API HELPER FUNCTIONS
# ---------------------------------------------------------
@st.cache_data(ttl=3600)
def find_player_id(player_name: str):
    url = f"{BASE_URL}/people/search"
    params = {"names": player_name, "sportIds": "1,11,12,13,14,16"}
    try:
        resp = requests.get(url, params=params, timeout=10).json()
        people = resp.get("people", [])
        if not people:
            return None
        for person in people:
            team_name = person.get("currentTeam", {}).get("name", "")
            if any(k in team_name for k in ["Brewers", "Biloxi", "Wisconsin", "Nashville", "Carolina"]):
                return person["id"]
        return people[0]["id"]
    except Exception:
        return None


@st.cache_data(ttl=3600)
def fetch_prospect_stats(player_name: str, season: int) -> dict:
    player_id = find_player_id(player_name)
    if not player_id:
        return {"Player": player_name, "Status": "Player ID not found"}

    bio_resp = requests.get(f"{BASE_URL}/people/{player_id}", timeout=10).json()
    person = bio_resp.get("people", [{}])[0]
    age = person.get("currentAge", "N/A")
    pos = person.get("primaryPosition", {}).get("abbreviation", "N/A")

    stats_url = f"{BASE_URL}/people/{player_id}/stats"
    params = {
        "stats": "season",
        "season": season,
        "group": "hitting",
        "sportIds": "1,11,12,13,14,16",
    }
    stats_resp = requests.get(stats_url, params=params, timeout=10).json()
    stats_list = stats_resp.get("stats", [])
    splits = stats_list[0].get("splits", []) if stats_list else []

    if not splits:
        return {
            "Player": player_name,
            "MLB_ID": player_id,
            "Pos": pos,
            "Age": age,
            "Highest_Level": "No stats for season",
            "G": 0,
            "AVG": ".000",
            "OBP": ".000",
            "SLG": ".000",
            "OPS": ".000",
            "HR": 0,
            "SB": 0,
            "BB%": "0.0%",
            "K%": "0.0%",
        }

    total_g = total_pa = total_ab = total_h = total_hr = total_sb = total_bb = total_so = total_tb = total_hbp = total_sf = 0
    highest_sport_id = 99

    for split in splits:
        s = split.get("stat", {})
        sport_id = split.get("sport", {}).get("id", 99)
        if sport_id < highest_sport_id:
            highest_sport_id = sport_id

        total_g += int(s.get("gamesPlayed", 0))
        total_pa += int(s.get("plateAppearances", 0))
        total_ab += int(s.get("atBats", 0))
        total_h += int(s.get("hits", 0))
        total_hr += int(s.get("homeRuns", 0))
        total_sb += int(s.get("stolenBases", 0))
        total_bb += int(s.get("baseOnBalls", 0))
        total_so += int(s.get("strikeOuts", 0))
        total_tb += int(s.get("totalBases", 0))
        total_hbp += int(s.get("hitByPitch", 0))
        total_sf += int(s.get("sacFlies", 0))

    avg = (total_h / total_ab) if total_ab > 0 else 0.0
    obp_denom = total_ab + total_bb + total_hbp + total_sf
    obp = ((total_h + total_bb + total_hbp) / obp_denom) if obp_denom > 0 else 0.0
    slg = (total_tb / total_ab) if total_ab > 0 else 0.0
    ops = obp + slg
    bb_pct = (total_bb / total_pa * 100) if total_pa > 0 else 0.0
    k_pct = (total_so / total_pa * 100) if total_pa > 0 else 0.0

    return {
        "Player": player_name,
        "MLB_ID": player_id,
        "Pos": pos,
        "Age": age,
        "Highest_Level": LEVEL_MAP.get(highest_sport_id, "MiLB"),
        "G": total_g,
        "AVG": f"{avg:.3f}".lstrip("0"),
        "OBP": f"{obp:.3f}".lstrip("0"),
        "SLG": f"{slg:.3f}".lstrip("0"),
        "OPS": f"{ops:.3f}".lstrip("0"),
        "HR": total_hr,
        "SB": total_sb,
        "BB%": f"{bb_pct:.1f}%",
        "K%": f"{k_pct:.1f}%",
    }

# ---------------------------------------------------------
# 3. GOOGLE SHEETS CONNECTION
# ---------------------------------------------------------
conn = st.connection("gsheets", type=GSheetsConnection)

def load_portfolio() -> pd.DataFrame:
    df = conn.read(worksheet="Portfolio", ttl=0)
    if df is None or df.empty:
        df = pd.DataFrame(DEFAULT_WATCHLIST)
        conn.update(worksheet="Portfolio", data=df)
    df["Owned"] = df["Owned"].astype(bool)
    df["Buy_Price"] = pd.to_numeric(df["Buy_Price"], errors="coerce").fillna(0.0)
    df["Current_Comp"] = pd.to_numeric(df["Current_Comp"], errors="coerce").fillna(0.0)
    df["PSA_10_Pop"] = pd.to_numeric(df["PSA_10_Pop"], errors="coerce").fillna(0).astype(int)
    return df

def save_portfolio(df: pd.DataFrame):
    conn.update(worksheet="Portfolio", data=df)

# ---------------------------------------------------------
# 4. DASHBOARD UI LAYOUT
# ---------------------------------------------------------
st.title("⚾ Brewers Prospect & PSA 10 Card Tracker")
st.caption("Live MiLB stats via MLB Stats API + cloud-synced Google Sheets PSA 10 portfolio.")

st.sidebar.header("⚙️ Dashboard Settings")
budget = st.sidebar.number_input("Total Card Budget ($)", min_value=50.0, max_value=5000.0, value=200.0, step=10.0)
selected_season = st.sidebar.selectbox("MLB / MiLB Stats Season", options=[2027, 2026, 2025], index=1)

if st.sidebar.button("🔄 Refresh Live MLB API Stats"):
    st.cache_data.clear()
    st.rerun()

st.sidebar.markdown("---")
st.sidebar.markdown(
    "**Quick Comp Links:**\n"
    "- [130point Sold Comps](https://130point.com/sales/)\n"
    "- [PSA Population Report](https://www.psacard.com/pop)"
)

portfolio_df = load_portfolio()

owned_df = portfolio_df[portfolio_df["Owned"] == True].copy()
total_invested = owned_df["Buy_Price"].sum()
total_value = owned_df["Current_Comp"].sum()
net_profit = total_value - total_invested
roi_pct = ((net_profit / total_invested) * 100) if total_invested > 0 else 0.0
remaining_budget = budget - total_invested

col1, col2, col3, col4 = st.columns(4)
col1.metric("Total Invested", f"${total_invested:,.2f}", f"${remaining_budget:,.2f} budget left")
col2.metric("Current PSA 10 Value", f"${total_value:,.2f}")
col3.metric("Net Profit / Loss", f"${net_profit:+,.2f}")
col4.metric("Portfolio ROI", f"{roi_pct:+.1f}%")

st.markdown("---")

st.subheader(f"📊 Live Prospect Performance ({selected_season} Season)")
prospect_names = portfolio_df["Player"].dropna().unique().tolist()

with st.spinner("Pulling live stats from statsapi.mlb.com..."):
    stats_rows = [fetch_prospect_stats(name, selected_season) for name in prospect_names]

st.dataframe(pd.DataFrame(stats_rows), use_container_width=True, hide_index=True)

st.markdown("---")

st.subheader("💎 PSA 10 Card Portfolio & ROI Editor")
st.write("Edit prices or add new prospects below, then click **Save to Google Sheets**.")

edited_df = st.data_editor(
    portfolio_df,
    num_rows="dynamic",
    use_container_width=True,
    column_config={
        "Owned": st.column_config.CheckboxColumn("Owned?", default=False),
        "Buy_Price": st.column_config.NumberColumn("Buy Price ($)", min_value=0.0, format="$%.2f"),
        "Current_Comp": st.column_config.NumberColumn("Current Comp ($)", min_value=0.0, format="$%.2f"),
        "PSA_10_Pop": st.column_config.NumberColumn("PSA 10 Pop", min_value=0, step=1),
        "Strategy": st.column_config.SelectboxColumn(
            "Strategy",
            options=["Long-Term Hold", "Short-Term Flip", "Watchlist"],
            default="Watchlist",
        ),
    },
)

if st.button("💾 Save to Google Sheets"):
    save_portfolio(edited_df)
    st.success("Synced to Google Sheets!")
    st.rerun()

if not owned_df.empty:
    st.subheader("📈 Per-Card Gain / Loss ($)")
    chart_data = owned_df.set_index("Player")[["Buy_Price", "Current_Comp"]]
    st.bar_chart(chart_data)
