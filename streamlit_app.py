import streamlit as st
import requests

import keeper_data as kd

# Must be the first Streamlit command in the script.
st.set_page_config(
    layout="wide",
    page_title="SFGL: Keeper-Tool",
    page_icon="NPC.jpg",
)

# Add CSS for HTML tables with a modern navy blue and grey color scheme
st.markdown("""
<style>
.dataframe {
    width: 100% !important;
    table-layout: auto !important;
    margin: 0 auto;
    border-collapse: collapse;
}
.dataframe th, .dataframe td {
    text-align: center;
    padding: 10px;
    white-space: pre-wrap;
    word-break: break-word;
    vertical-align: top;
    min-width: 150px;
    border: 1px solid #e0e0e0;
}
.roster-table th, .roster-table td {
    font-size: 12px;
    min-width: 100px;
    padding: 5px;
    border: 1px solid #e0e0e0;
}
.dataframe th {
    background-color: #1a2a44; /* Navy blue header */
    color: #ffffff;
    font-weight: bold;
}
.roster-table th {
    background-color: #1a2a44; /* Navy blue header */
    color: #ffffff;
    font-weight: bold;
}
.dataframe td {
    background-color: #f5f7fa; /* Light grey background */
}
.roster-table td {
    background-color: #f5f7fa; /* Light grey background */
}
.dataframe tr:nth-child(even) td {
    background-color: #e9ecef; /* Slightly darker grey for even rows */
}
.roster-table tr:nth-child(even) td {
    background-color: #e9ecef; /* Slightly darker grey for even rows */
}
div[data-testid="stVerticalBlock"] {
    width: 100%;
    max-width: none !important;
}
.stSelectbox div[role="combobox"] {
    max-width: 150px !important;
}
.stButton>button {
    background-color: #1a2a44;
    color: white;
    border: none;
    padding: 10px 20px;
    border-radius: 5px;
}
.stButton>button:hover {
    background-color: #2c4066; /* Darker navy on hover */
}
</style>
""", unsafe_allow_html=True)

PLAYERS_CACHE_TTL = 12 * 60 * 60  # players file is large and changes slowly
LEAGUE_CACHE_TTL = 60 * 60


@st.cache_data(ttl=PLAYERS_CACHE_TTL, show_spinner=False)
def fetch_nfl_players():
    return kd.fetch_nfl_players()


@st.cache_data(ttl=LEAGUE_CACHE_TTL, show_spinner=False)
def fetch_sleeper_json(url):
    try:
        response = requests.get(url, timeout=kd.REQUEST_TIMEOUT)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        raise kd.SleeperFetchError(
            "Failed to load data from Sleeper. Please try again."
        ) from exc


def load_league_boards(league_id):
    data = kd.load_league_data(league_id, fetch_json_fn=_cached_get)
    data["keeper_df"] = data["keeper_df"].map(kd.replace_newline)
    data["draft_df"] = data["draft_df"].map(kd.replace_newline)
    data["roster_df1"] = data["roster_df1"].map(kd.replace_newline)
    data["roster_df2"] = data["roster_df2"].map(kd.replace_newline)
    return data


def _cached_get(url):
    """Route every Sleeper URL through cache_data, with a long TTL for players."""
    if url.rstrip("/").endswith("/players/nfl"):
        return fetch_nfl_players()
    return fetch_sleeper_json(url)


st.title("Who the FUCK can I keep?")
st.text("if you cant read anything hit the 3 dots in the top right (SETTINGS) & change to 'light mode'")
draft_years = sorted(kd.draft_year_to_prev_league_id.keys())
draft_year = st.selectbox("Draft Year", draft_years, index=len(draft_years) - 1)

if st.button("Show me plz"):
    league_id = kd.draft_year_to_prev_league_id.get(draft_year)
    if not league_id:
        st.error("Invalid Draft Year selected.")
    else:
        prev_year = draft_year - 1
        try:
            with st.spinner("Loading data..."):
                data = load_league_boards(league_id)
        except kd.SleeperFetchError as exc:
            st.error(str(exc))
        else:
            st.success("Here you go you lazy sack of shit")

            tab1, tab2, tab3 = st.tabs(
                ["Draft Keeper Board", f"{prev_year} Draft", f"{prev_year} Rosters"]
            )

            with tab1:
                st.caption(
                    f"Each team may keep a maximum of {data['max_keepers']} players."
                )
                html = data["keeper_df"].to_html(
                    escape=False, index=False, classes="dataframe"
                )
                st.markdown(
                    f'<div style="width:100%;">{html}</div>',
                    unsafe_allow_html=True,
                )

            with tab2:
                html = data["draft_df"].to_html(
                    escape=False, index=False, classes="dataframe"
                )
                st.markdown(
                    f'<div style="width:100%;">{html}</div>',
                    unsafe_allow_html=True,
                )

            with tab3:
                html1 = data["roster_df1"].to_html(
                    escape=False,
                    index=False,
                    classes=["dataframe", "roster-table"],
                )
                st.markdown(
                    f'<div style="width:100%;">{html1}</div>',
                    unsafe_allow_html=True,
                )
                st.markdown("<br>", unsafe_allow_html=True)  # Add spacing between blocks
                html2 = data["roster_df2"].to_html(
                    escape=False,
                    index=False,
                    classes=["dataframe", "roster-table"],
                )
                st.markdown(
                    f'<div style="width:100%;">{html2}</div>',
                    unsafe_allow_html=True,
                )
