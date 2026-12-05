"""Sleeper fetch helpers and SFGL keeper-board logic (no Streamlit)."""

import requests
import pandas as pd
from collections import defaultdict
from itertools import chain

# Draft year -> prior season's Sleeper league ID. The year dropdown is built
# from this dict and defaults to the newest year. To add next season, add a
# mapping of the upcoming draft year to the league ID you just finished.
draft_year_to_prev_league_id = {
    2024: "992340899759714304",  # 2023 season for 2024 draft
    2025: "1120508461290291200",  # 2024 season for 2025 draft
    2026: "1253535600603037696",  # 2025 season for 2026 draft
    2027: "1327460051689967616",  # 2026 season for 2027 draft
}

DEFAULT_MAX_WEEK = 18
DEFAULT_MAX_KEEPERS = 4
REQUEST_TIMEOUT = 30
PLAYERS_TIMEOUT = 60

NOT_ELIGIBLE_EARLY_ROUND = "Not Eligible (Drafted in Rounds 1-3)"

PLAYERS_URL = "https://api.sleeper.app/v1/players/nfl"


class SleeperFetchError(Exception):
    """Raised when a Sleeper API request fails or returns unusable data."""


def player_display_name(players, player_id):
    data = players.get(player_id) or {}
    name = f"{data.get('first_name', '')} {data.get('last_name', '')}".strip()
    return name or "Unknown"


def season_last_week(league):
    """Last transaction week to fetch (regular season plus playoffs)."""
    settings = league.get("settings") or {}
    return max(
        DEFAULT_MAX_WEEK,
        settings.get("last_scored_leg") or 0,
        settings.get("leg") or 0,
        settings.get("playoff_week_start") or 0,
    )


def league_max_keepers(league):
    settings = league.get("settings") or {}
    return settings.get("max_keepers") or DEFAULT_MAX_KEEPERS


def keeper_round_for_player(player_id, player_to_draft_round, player_to_is_keeper):
    """Return an int keeper cost or a not-eligible label."""
    if player_id not in player_to_draft_round:
        return 10
    entry_round = player_to_draft_round[player_id]
    proposed = entry_round - 3
    # Check rounds 1-3 first: proposed < 1 is true for those rounds, so the
    # more specific label never fired when this ran after the proposed < 1 check.
    if not player_to_is_keeper.get(player_id, False) and entry_round <= 3:
        return NOT_ELIGIBLE_EARLY_ROUND
    if proposed < 1:
        return "Not Eligible"
    return proposed


def acquisition_method(
    player_id,
    roster_id,
    add_transactions,
    player_to_draft_round,
    player_to_is_keeper,
):
    add_trans_list = add_transactions[roster_id][player_id]
    if add_trans_list:
        latest_add = max(add_trans_list, key=lambda t: t["status_updated"])
        acq_type = latest_add["type"]
        if acq_type == "waiver":
            bid = latest_add.get("settings", {}).get("waiver_bid")
            return f"Waiver (FAAB ${bid})" if bid is not None else "Waiver"
        if acq_type == "free_agent":
            return "Free Agent Pickup"
        if acq_type == "trade":
            return "Trade"
        return acq_type.capitalize()
    if player_id in player_to_draft_round:
        if player_to_is_keeper.get(player_id, False):
            return "Kept"
        return "Draft"
    return "Unknown"


def fetch_json(url, timeout=REQUEST_TIMEOUT):
    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        raise SleeperFetchError(
            "Failed to load data from Sleeper. Please try again."
        ) from exc


def fetch_nfl_players():
    data = fetch_json(PLAYERS_URL, timeout=PLAYERS_TIMEOUT)
    if not data:
        raise SleeperFetchError(
            "Sleeper returned an empty NFL player list. Please try again."
        )
    return data


def fetch_league(league_id):
    league = fetch_json(f"https://api.sleeper.app/v1/league/{league_id}")
    if not league:
        raise SleeperFetchError(
            "Could not find that Sleeper league. Check the league ID and try again."
        )
    return league


def fetch_draft_picks(draft_id):
    if not draft_id:
        raise SleeperFetchError(
            "This league has no draft ID, so keeper costs cannot be calculated."
        )
    picks = fetch_json(f"https://api.sleeper.app/v1/draft/{draft_id}/picks")
    if not picks:
        raise SleeperFetchError(
            "Sleeper returned no draft picks for this league. Please try again."
        )
    return picks


def fetch_rosters(league_id):
    rosters = fetch_json(f"https://api.sleeper.app/v1/league/{league_id}/rosters")
    if not rosters:
        raise SleeperFetchError(
            "Sleeper returned no rosters for this league. Please try again."
        )
    return rosters


def fetch_users(league_id):
    users = fetch_json(f"https://api.sleeper.app/v1/league/{league_id}/users")
    if not users:
        raise SleeperFetchError(
            "Sleeper returned no users for this league. Please try again."
        )
    return users


def fetch_transactions(league_id, last_week, stop_at_first_empty=False, fetch_json_fn=None):
    """Fetch transactions for every week through last_week.

    stop_at_first_empty reproduces the old bug (bail out on the first week
    with no transactions) so we can compare Unknown acquisition counts.
    """
    getter = fetch_json_fn or fetch_json
    transactions = []
    for week in range(1, last_week + 1):
        trans = getter(
            f"https://api.sleeper.app/v1/league/{league_id}/transactions/{week}"
        )
        if not trans:
            if stop_at_first_empty:
                break
            continue
        transactions.extend(trans)
    return transactions


def collect_add_transactions(transactions):
    add_transactions = defaultdict(lambda: defaultdict(list))
    for trans in transactions:
        if trans.get("status") != "complete":
            continue
        adds = trans.get("adds") or {}
        for player_id, roster_id in adds.items():
            add_transactions[roster_id][player_id].append(trans)
    return add_transactions


def index_draft_picks(draft_picks):
    player_to_draft_round = {}
    player_to_is_keeper = {}
    for pick in draft_picks:
        player_id = pick.get("player_id")
        if player_id:
            player_to_draft_round[player_id] = pick["round"]
            player_to_is_keeper[player_id] = pick.get("is_keeper", False)
    return player_to_draft_round, player_to_is_keeper


def team_maps(rosters, users):
    owner_to_name = {}
    for user in users:
        owner_id = user.get("user_id")
        name = user.get("display_name", "Unknown")
        team_name = user.get("metadata", {}).get("team_name", name)
        owner_to_name[owner_id] = team_name
    roster_id_to_team = {
        roster["roster_id"]: owner_to_name.get(roster["owner_id"], "Unknown Team")
        for roster in rosters
    }
    return owner_to_name, roster_id_to_team


def build_player_records(
    players,
    rosters,
    owner_to_name,
    add_transactions,
    player_to_draft_round,
    player_to_is_keeper,
):
    """One record per rostered player, used for boards and tests."""
    records = []
    sorted_rosters = sorted(rosters, key=lambda r: r.get("roster_id", 0))
    for roster in sorted_rosters:
        roster_id = roster.get("roster_id")
        owner_id = roster.get("owner_id")
        team_name = owner_to_name.get(owner_id, "Unknown Team")
        for player_id in roster.get("players") or []:
            player_data = players.get(player_id) or {}
            records.append(
                {
                    "player_id": player_id,
                    "player_name": player_display_name(players, player_id),
                    "team_name": team_name,
                    "roster_id": roster_id,
                    "position": player_data.get("position", "Unknown"),
                    "acq_method": acquisition_method(
                        player_id,
                        roster_id,
                        add_transactions,
                        player_to_draft_round,
                        player_to_is_keeper,
                    ),
                    "keeper_round": keeper_round_for_player(
                        player_id, player_to_draft_round, player_to_is_keeper
                    ),
                }
            )
    return records


def build_draft_names(players, draft_picks, roster_id_to_team):
    team_to_round_drafted = defaultdict(lambda: defaultdict(list))
    for pick in draft_picks:
        player_id = pick.get("player_id")
        roster_id = pick.get("roster_id")
        if not player_id or not roster_id:
            continue
        team_name = roster_id_to_team.get(roster_id, "Unknown Team")
        name = player_display_name(players, player_id)
        if pick.get("is_keeper", False):
            name += " (Kept)"
        team_to_round_drafted[team_name][pick["round"]].append(name)
    return team_to_round_drafted


def build_roster_df(teams, positions, team_to_pos_to_players):
    data = []
    for pos in positions:
        row = [pos]
        for team in teams:
            pls = team_to_pos_to_players[team].get(pos, [])
            pls.sort(key=lambda x: x[0])
            players_str = "\n".join(p[0] for p in pls) if pls else ""
            acq_str = "\n".join(p[1] for p in pls) if pls else ""
            keeper_str = "\n".join(p[2] for p in pls) if pls else ""
            row.extend([players_str, acq_str, keeper_str])
        data.append(row)

    columns_tuples = [(" ", "Position")] + list(
        chain.from_iterable(
            (
                (team, "Players"),
                (team, "Acquisition Method"),
                (team, "Keeper Round"),
            )
            for team in teams
        )
    )
    return pd.DataFrame(data, columns=pd.MultiIndex.from_tuples(columns_tuples))


def records_to_boards(records, team_names, team_to_round_drafted):
    team_to_pos_to_players = defaultdict(lambda: defaultdict(list))
    team_to_round_players = defaultdict(lambda: defaultdict(list))
    for rec in records:
        keeper_round = rec["keeper_round"]
        keeper_round_str = (
            str(keeper_round) if isinstance(keeper_round, int) else keeper_round
        )
        team_to_pos_to_players[rec["team_name"]][rec["position"]].append(
            (rec["player_name"], rec["acq_method"], keeper_round_str)
        )
        if isinstance(keeper_round, int):
            team_to_round_players[rec["team_name"]][keeper_round].append(
                rec["player_name"]
            )

    all_positions = set()
    for team in team_to_pos_to_players:
        all_positions.update(team_to_pos_to_players[team].keys())
    desired_order = ["QB", "RB", "WR", "TE", "K", "DEF"]
    positions = [p for p in desired_order if p in all_positions] + [
        p for p in sorted(all_positions) if p not in desired_order
    ]

    mid = len(team_names) // 2 + len(team_names) % 2
    roster_df1 = build_roster_df(team_names[:mid], positions, team_to_pos_to_players)
    roster_df2 = build_roster_df(team_names[mid:], positions, team_to_pos_to_players)

    keeper_data = []
    draft_data = []
    for rnd in range(1, 17):
        keeper_row = [rnd]
        draft_row = [rnd]
        for team_name in team_names:
            keepers = team_to_round_players[team_name].get(rnd, [])
            drafted = team_to_round_drafted[team_name].get(rnd, [])
            keeper_row.append("\n".join(sorted(keepers)) if keepers else "")
            draft_row.append("\n".join(sorted(drafted)) if drafted else "")
        keeper_data.append(keeper_row)
        draft_data.append(draft_row)

    keeper_df = pd.DataFrame(keeper_data, columns=["Round"] + team_names)
    draft_df = pd.DataFrame(draft_data, columns=["Round"] + team_names)
    return keeper_df, draft_df, roster_df1, roster_df2


def replace_newline(x):
    if isinstance(x, str):
        return x.replace("\n", "<br>")
    return x


def load_league_data(league_id, stop_at_first_empty=False, fetch_json_fn=None):
    """Fetch Sleeper data and build player records plus board inputs."""
    getter = fetch_json_fn or fetch_json
    players = fetch_nfl_players() if fetch_json_fn is None else getter(PLAYERS_URL)
    if not players:
        raise SleeperFetchError(
            "Sleeper returned an empty NFL player list. Please try again."
        )
    league = (
        fetch_league(league_id)
        if fetch_json_fn is None
        else getter(f"https://api.sleeper.app/v1/league/{league_id}")
    )
    if not league:
        raise SleeperFetchError(
            "Could not find that Sleeper league. Check the league ID and try again."
        )
    draft_id = league.get("draft_id")
    if not draft_id:
        raise SleeperFetchError(
            "This league has no draft ID, so keeper costs cannot be calculated."
        )
    draft_picks = (
        fetch_draft_picks(draft_id)
        if fetch_json_fn is None
        else getter(f"https://api.sleeper.app/v1/draft/{draft_id}/picks")
    )
    if not draft_picks:
        raise SleeperFetchError(
            "Sleeper returned no draft picks for this league. Please try again."
        )
    rosters = (
        fetch_rosters(league_id)
        if fetch_json_fn is None
        else getter(f"https://api.sleeper.app/v1/league/{league_id}/rosters")
    )
    if not rosters:
        raise SleeperFetchError(
            "Sleeper returned no rosters for this league. Please try again."
        )
    users = (
        fetch_users(league_id)
        if fetch_json_fn is None
        else getter(f"https://api.sleeper.app/v1/league/{league_id}/users")
    )
    if not users:
        raise SleeperFetchError(
            "Sleeper returned no users for this league. Please try again."
        )
    last_week = season_last_week(league)
    transactions = fetch_transactions(
        league_id,
        last_week,
        stop_at_first_empty=stop_at_first_empty,
        fetch_json_fn=getter,
    )

    player_to_draft_round, player_to_is_keeper = index_draft_picks(draft_picks)
    owner_to_name, roster_id_to_team = team_maps(rosters, users)
    add_transactions = collect_add_transactions(transactions)
    sorted_rosters = sorted(rosters, key=lambda r: r.get("roster_id", 0))
    team_names = [
        roster_id_to_team.get(r.get("roster_id"), "Unknown Team") for r in sorted_rosters
    ]
    records = build_player_records(
        players,
        rosters,
        owner_to_name,
        add_transactions,
        player_to_draft_round,
        player_to_is_keeper,
    )
    team_to_round_drafted = build_draft_names(players, draft_picks, roster_id_to_team)
    keeper_df, draft_df, roster_df1, roster_df2 = records_to_boards(
        records, team_names, team_to_round_drafted
    )
    return {
        "league": league,
        "team_names": team_names,
        "records": records,
        "team_to_round_drafted": team_to_round_drafted,
        "keeper_df": keeper_df,
        "draft_df": draft_df,
        "roster_df1": roster_df1,
        "roster_df2": roster_df2,
        "last_week": last_week,
        "transaction_count": len(transactions),
        "max_keepers": league_max_keepers(league),
    }
