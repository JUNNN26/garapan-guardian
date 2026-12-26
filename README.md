# Garapan Guardian

A small personal agent that lives on a Fly.io Sprite and keeps me honest about my daily garapan — the Web3 grind: quests, testnets, airdrop farming, the usual.

It holds one checklist per day, resets it at midnight Asia/Jakarta, counts streaks, nudges me at the right hours, and mirrors today's list into a GitHub issue so there's a public-ish record of whether I actually showed up.

Built for Fly.io Hack-mas 2026, December 26, 2026.

## What it does

- **Daily checklist.** A fixed set of garapan tasks plus any custom ones I add. Everything unchecks itself at 00:00 Asia/Jakarta. The reset is computed from the clock, not from a cron job, so a sleeping Sprite still wakes up on the correct day.
- **Streaks.** Counts consecutive days where every default task got checked. One missed day resets it to zero.
- **Guardian nudges.** Time-aware messages that change through the day: a morning kickoff, a midday "you've done two of six", an evening warning when the streak is at risk, and a late-night "stop farming, go to sleep". The nudge text is derived from the current hour in Asia/Jakarta and how much of the list is done.
- **Custom tasks.** Add and remove your own garapan. They persist across restarts and reset with the day; the streak itself is judged on the default tasks.
- **GitHub sync.** One button (or one API call) creates or updates today's issue in a repo you choose, with the checklist rendered as GitHub task-list items. Re-syncing the same day updates the existing issue instead of spamming a new one.
- **Ugly Christmas sweater UI.** Tinsel borders, a repeating snowflake background, red-and-green everything. It is deliberately unpleasant. It is also the only UI.

## Why a Sprite + connector

A Sprite is the right shape for this because the guardian is supposed to be *always there* — it's a long-lived personal process with its own disk, not a request-scoped function. The checklist state is a JSON file on that disk, which means no database, no migrations, no external state store, and no cold-start cost to read it. The Sprite also has its own identity, so "the guardian" is a thing that exists rather than a thing that gets invoked.

The connector matters for a different reason: I did not want a GitHub token sitting on the Sprite. A personal agent that runs unattended for months is exactly the kind of thing you don't want holding a long-lived credential in a plaintext file. With the Sprites GitHub connector, the OAuth credential lives in the connector gateway and the Sprite just asks the gateway to do the work. If the Sprite's disk is dumped, there's nothing useful in it. If I revoke access, it's revoked in one place.

That's the whole design argument: state on the Sprite's disk, credentials in the gateway, nothing in between.

## How the connector is set up

One-time, in the Fly.io dashboard:

1. Open the **Connectors** section of the dashboard.
2. Pick **GitHub** and start the OAuth flow.
3. Authorize the GitHub account that owns (or can write to) the target repo.
4. When asked which Sprites get access, grant it to the **`garapan-guardian`** sprite specifically. Don't grant it to everything.
5. Set `GITHUB_REPO` to `owner/repo` for the repo you want the issues in.

After that the Sprite can call the connector without ever seeing a token. If the sync call fails with an auth error, the usual cause is that step 4 was skipped or the grant was revoked — re-run the flow rather than looking for a token on disk, because there isn't one.

## Run locally

Requires Python 3.9+ (for `zoneinfo`). No dependencies, no virtualenv needed.

```sh
python3 app.py
```

Then open <http://localhost:8080>.

Environment variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `PORT` | `8080` | HTTP port to bind |
| `DATA_FILE` | `./data/state.json` | Where the checklist state is persisted |
| `GITHUB_REPO` | _(unset)_ | `owner/repo` for issue sync |

Locally, `GITHUB_REPO` is usually unset and sync is a no-op that returns a clear "not configured" response instead of failing. If you do set it, the sync call still needs the connector, which only exists inside a Sprite — so expect it to report that it can't reach the gateway. Everything else works fine on a laptop.

Example:

```sh
PORT=9000 DATA_FILE=/tmp/garapan.json python3 app.py
```

## Run on a Sprite

Copy the app to the Sprite, then register it as an HTTP service:

```sh
sprite-env services create http --cmd /usr/bin/python3 --args /home/sprite/garapan-guardian/app.py --http-port 8080
```

That assumes the app lives at `/home/sprite/garapan-guardian/app.py`. The Sprite's disk holds `DATA_FILE`, so the checklist and streak survive restarts and redeploys. Point `DATA_FILE` somewhere under `/home/sprite` if you change it — anything outside the persistent path is gone on the next boot.

## Tests

```sh
python3 -m unittest
```

The suite covers the parts that are easy to get subtly wrong: the Asia/Jakarta day boundary (including the case where the server's own timezone is something else entirely), streak increment and reset, custom task add/remove, and the issue body rendering. It uses a temporary `DATA_FILE` and never touches the network.

## API

All responses are JSON. The UI is just a thin client over these.

| Method | Path | What it does |
| --- | --- | --- |
| `GET` | `/` | The ugly sweater UI |
| `GET` | `/api/state` | Today's checklist, streak, current nudge, date in Asia/Jakarta |
| `POST` | `/api/add` | Add a custom task (`{"title": "..."}`) |
| `POST` | `/api/toggle` | Flip a task's done state (`{"id": 1}`) |
| `POST` | `/api/delete` | Remove a custom task (`{"id": 7}`) |
| `POST` | `/api/sync` | Create or update today's GitHub issue via the connector |
| `GET` | `/healthz` | Liveness check, returns `{"ok": true}` |

`GET /api/state` is the one to look at if something seems off — it reports the date the server thinks it is in Asia/Jakarta, which is the source of truth for the reset.

## An honest note

This was built during Hack-mas 2026, in one sitting, with AI tools doing a lot of the typing. It works and I use it, but treat it as a hack-day project rather than a polished product: error handling is thin in places, the UI is intentionally bad, there's no auth on the HTTP endpoints (it's meant to be reachable only by me), and the GitHub sync assumes one issue per day per repo. If you fork it, the parts worth keeping are the day-boundary logic and the connector-not-credential approach; the rest is replaceable.

## License

MIT. See `LICENSE`.