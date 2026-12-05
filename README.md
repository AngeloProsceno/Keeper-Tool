# SFGL Keeper-Tool

A Streamlit app for the Sasha French Gambling League (SFGL) on Sleeper. It shows who is eligible to keep, what each keeper will cost in next year's draft, last season's draft board, and how every player ended up on a roster.

The app stays on Streamlit Community Cloud and deploys from the `main` branch.

## Keeper rules

- Keeper cost is the player's prior draft round minus 3.
- Players drafted in rounds 1–3 cannot be kept.
- Undrafted players (waivers, free agents, and similar) are kept in round 10.
- Each team may keep a maximum of 4 players.

## Run locally

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
```

## Adding next year's league

After the current season, add an entry to `draft_year_to_prev_league_id` in `keeper_data.py`. The key is the upcoming draft year; the value is that season's Sleeper league ID (the league you just finished). The year dropdown is built from this dict and defaults to the newest year.

You can copy the league ID from the Sleeper league URL, or from the API at `https://api.sleeper.app/v1/league/<league_id>`.
