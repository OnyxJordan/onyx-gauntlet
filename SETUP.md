# Setup

Everything needed to go from "page is published by hand" to "page updates
itself". Each step says **where** you are when you do it, because the steps
land in four different places.

The four places:

| Where | What lives there |
|---|---|
| **This repo** (github.com/OnyxJordan/onyx-gauntlet) | the pages, the build script, the workflow, repo secrets |
| **Retool** (retoolonyx.retool.com) | the Minigames Live Dashboard, and the workflow that will serve standings over a webhook |
| **The database** | the one index this needs, which neither Retool resource can create (stage 1) |
| **tiiny.host** | nothing any more. The page moved off it. Cancel the plan if the API key was the only reason for it |

---

## You can publish today without any of this

Stages 1 to 4 automate the update. None of them are needed to put correct
standings up right now.

1. Open the **Minigames Live Dashboard**
   (https://retoolonyx--minigames-live-dashboard.retool.app/)
2. **Leaderboard** tab
3. Top right of the page header, set **Affiliates** to **Exclude**.
   It defaults to All. Forgetting is the easiest way to publish standings that
   pay the wrong people.
4. Range buttons, choose **Custom**, enter the dates from the board file
   (`boards/gauntlet.json`, currently `2026-12-01` to `2026-12-07`), press **Go**.
   Do not use the "Last 7 days" preset. It is backward looking and slides
   forward every day, so it stops matching the round.
5. **Export HTML**, top right of the leaderboard card
6. In this repo, open `gauntlet/index.html`, click the pencil, delete
   everything, paste the exported file, commit

GitHub Pages redeploys in a minute or so. Use **Export CSV** for payouts, which
carries real usernames alongside handle, paid and net.

---

## Stage 1. The index

**Where: the database, through whoever administers it. Not Retool.**

**This is optional.** The automation runs without it, every 3 hours. The index
is what would let it run hourly or faster, and would stop each run costing a
full read of the biggest table in the database.

### In one paragraph, for forwarding

The bets table is 38 GB and 37 million rows. The leaderboard asks for
everything inside a date range. There is no index on the date column, so
Postgres reads every row and checks each one, which takes about 63 seconds and
reads the whole table. Adding an index on that column is a single command, does
not alter any data, does not lock writes, and would make the query close to
instant.

### Why it is needed

`"ThirdPartyBet"` is roughly 37 million rows across 38 GB, and no index on it
leads with `createdAt`. The closest is `("userId", "createdAt" DESC)`, which
cannot serve a date range without a `userId` to lead on. So the standings query
reads the entire table every time.

Measured, not guessed: `EXPLAIN` puts the plan at a cost of about 3.46 million,
topped by `Parallel Seq Scan on "ThirdPartyBet"`.

It also lands on the **production primary**. Despite the name, the
`analytics-reader` resource is not a replica. `pg_is_in_recovery()` returns
false.

Run this hourly without the index and you are putting 24 full scans of a 38 GB
table a day through the database that serves the app.

### Why you cannot run it from Retool

Postgres requires you to own a table to index it. `"ThirdPartyBet"` is owned by
**`svc_migrator`**, and neither Retool resource qualifies:

| Resource | Connects as | Owner or superuser? |
|---|---|---|
| `analytics-reader` | `postgres-readonly` | no, and read only |
| `appDatabaseWrite` | `retool_user` | no, member of no roles |

Running it from Retool fails with `must be owner of table ThirdPartyBet`.

### What to ask for

Send this to whoever holds the `svc_migrator` credential or a superuser login,
to run against the production primary:

```sql
CREATE INDEX CONCURRENTLY "ThirdPartyBet_createdAt_idx"
  ON "ThirdPartyBet" ("createdAt");
```

Notes worth passing along with it:

- `CONCURRENTLY` means it will not lock writes, so it is safe during trading.
- On 37 million rows it will take a while. Off-peak is kinder.
- `CONCURRENTLY` cannot run inside a transaction block. If their tool wraps
  statements in one, it has to be run outside it.
- If it fails partway it leaves an invalid index behind. Clean up with
  `DROP INDEX CONCURRENTLY "ThirdPartyBet_createdAt_idx";` and retry.

### Confirming it landed

Anyone with read access can check, including from Retool on `analytics-reader`:

```sql
SELECT indexname FROM pg_indexes
WHERE tablename = 'ThirdPartyBet' AND indexdef LIKE '%(createdAt)%';
```

Two rows means it worked. One row, the `userId` one, means it did not.

---

## Adding a second board

The Rips Rumble needs three edits in Retool and nothing else. They are written
out step by step in [`retool/rips-rumble.md`](./retool/rips-rumble.md): take the
single-row constraint off the storage table, compute and park the Rips
standings in the same `gauntlet-refresh` run, and make the webhook return every
row instead of row 1.

That shape is deliberate. One refresh run computes both boards and one webhook
call returns both, so a second board costs **no extra Retool workflow runs**.
The allowance is 5,000 a month for the whole org and it ran out mid-round once
already.

---

## The Retool side: two workflows

**Both are built and published as of 2026-11-13.** This records what they are,
so they can be rebuilt or understood later.

### `gauntlet-refresh` (schedule, hourly)

Does the slow work, with nothing waiting on it.

**A new round means changing the dates in both blocks below** so they match
`boards/gauntlet.json`. The build refuses to publish when the parked window and
the board file disagree, because shipping one round's numbers under another
round's prize ladder pays the wrong people.

- Trigger: **Schedule**, hourly. Webhook trigger off.
- Block `standings`: Resource query on **analytics-reader**, the full standings
  SQL with the round's dates written in. Block timeout **600000**.
  Regenerate it any time with `python3 build.py --print-sql retool`, then
  replace the two `{{ startTrigger.data... }}` bindings with the literal dates,
  since a scheduled workflow has no incoming request to read them from.
- Block `query1`: Resource query on **retool_db**:

  ```sql
  INSERT INTO gauntlet_standings (id, refreshed_at, round_start, round_end, row_count, payload)
  VALUES (1, now(), '2026-12-01', '2026-12-07', {{ standings.data.length }}, {{ JSON.stringify(standings.data) }}::jsonb)
  ON CONFLICT (id) DO UPDATE SET
    refreshed_at = EXCLUDED.refreshed_at,
    round_start  = EXCLUDED.round_start,
    round_end    = EXCLUDED.round_end,
    row_count    = EXCLUDED.row_count,
    payload      = EXCLUDED.payload
  ```

### `gauntlet-standings` (webhook)

What GitHub calls. Reads the parked copy only, so it answers in about 200ms and
never approaches Retool's 120 second synchronous cap.

- Trigger: **Webhook**. Schedule off.
- Block `standings`: Resource query on **retool_db**:
  `SELECT id, payload, refreshed_at, round_start, round_end FROM gauntlet_standings ORDER BY id`
- Block `code1`: `return { boards: standings.data }`
- Block `response1`: Status code `200`, Return body `code1.data` (no braces,
  that field is an expression box).

It returns **every** board in one answer, and `build.py` picks each board's row
out of it, because one call is one workflow run and the allowance is shared
with every other workflow in the org.

The earlier single-board version returned
`{ standings: ..., refreshed_at: ... }` for row 1 only. The build still accepts
that shape, so the Gauntlet keeps publishing either way; only a second board
needs the version above.

### The storage table

In `retool_db`, created 2026-11-13. **One row per board**: id 1 is the
Gauntlet, id 2 the Rips Rumble. A board file names the row it reads in its
`snapshot_id`.

```sql
CREATE TABLE IF NOT EXISTS gauntlet_standings (
  id           integer PRIMARY KEY DEFAULT 1,
  refreshed_at timestamptz NOT NULL DEFAULT now(),
  round_start  date,
  round_end    date,
  row_count    integer,
  payload      jsonb NOT NULL
);
```

It was built with `CONSTRAINT gauntlet_standings_single_row CHECK (id = 1)`,
which has to come off before a second board can be parked:

```sql
ALTER TABLE gauntlet_standings DROP CONSTRAINT IF EXISTS gauntlet_standings_single_row;
```

`round_start` and `round_end` are not decoration. The build compares them with
the board file's dates and refuses to publish if they disagree, which is what
stops one window's numbers going up under another window's prize ladder.

---

## Stage 5. Make Retool start the publish

**Why.** GitHub's scheduler drops runs. Measured 2026-11-14: asked for a run
every 15 minutes, it fired 3 times in 19 hours. Retool's hourly schedule, over
the same period, fired every hour between :07 and :14 without missing. So the
standings were being recalculated on time and simply never published, leaving
the page up to six hours stale with a fresh snapshot already sitting in
`retool_db`.

The fix is to stop waiting on GitHub's clock. Retool already knows the moment
new standings exist, so it tells GitHub to publish then. The GitHub cron stays
on as a backstop. A publish that finds nothing changed commits nothing, so the
two cannot fight.

### 5a. Make the token

GitHub, as Jordan, at https://github.com/settings/personal-access-tokens/new

| Field | Value |
|---|---|
| Token name | `onyx-gauntlet-retool` |
| Expiration | 1 year |
| Resource owner | OnyxJordan |
| Repository access | **Only select repositories** → `onyx-gauntlet` |
| Permissions → Repository → **Actions** | **Read and write** |

Generate, then copy the token. It is shown once. It is scoped to this one
repository and can do nothing else, so it cannot touch Onyx-BB.

### 5b. Put the token on the resource

The REST resource **GitHub publish (onyx-gauntlet)** already exists, with the
base URL and GitHub headers set:

https://retoolonyx.retool.com/resources/d0a1a8c4-6379-4897-8519-f6620128df2e

Add one header and save:

| Key | Value |
|---|---|
| `Authorization` | `Bearer ` then the token, one space after Bearer |

### 5c. Add the block

Retool → Workflows → **gauntlet-refresh** → add a block at the end, after
`query1`, on the **GitHub publish (onyx-gauntlet)** resource:

| Field | Value |
|---|---|
| Method | `POST` |
| URL | `/repos/OnyxJordan/onyx-gauntlet/actions/workflows/publish.yml/dispatches` |
| Body | dropdown **JSON**, then one row: key `ref`, value `main` |

Then **Publish release**. An unpublished change does nothing.

**It cannot be a Code block.** Retool Workflows' JavaScript runtime has no
`fetch`, so a Code block fails with `ReferenceError: fetch is not defined`.
HTTP calls go through a REST resource. Full detail in
[`retool/github-dispatch.md`](./retool/github-dispatch.md).

### 5d. Check it

Press **Run** at the top of `gauntlet-refresh`. The block should return **204**
with an empty body, which is success, and a `publish` run should appear within
seconds at
https://github.com/OnyxJordan/onyx-gauntlet/actions

If not, the status says which thing is wrong:

| Status | Meaning |
|---|---|
| 200 or 201 | Wrong URL. A dispatch returns 204 |
| 401 | Token wrong, expired, or the `Bearer ` prefix is missing |
| 403 | Token is missing Actions "Read and write" |
| 404 | Token cannot see the repository, so repository access was not set |
| 422 | Wrong `ref`. It must be `main` |

---

## Stage 6. Read the standings from the database, not the webhook

**Why.** Every publish used to call the `gauntlet-standings` webhook, and each
call is a Retool **workflow run**. Those are metered: 5,000 a month for the
whole org, shared with the CRM workflows. The Gauntlet was spending roughly
4,300 of them a month on its own, the org hit 100% on 2026-11-21, and the
board stopped refreshing in the middle of a round.

`gauntlet-refresh` already parks the standings in `retool_db`, and Retool
Database is an ordinary Postgres you can connect to. Reading the parked row
directly is a database query, not a workflow run, so it costs nothing from the
allowance. `gauntlet-refresh` becomes the only thing that spends runs: about
24 a day instead of 50.

It also gains a safety check the webhook cannot do. The parked row records the
window the standings were computed over, so the build compares it against
the board file and refuses to publish if they disagree. That is the mistake that
otherwise ships last round's numbers under this round's dates and prizes.

### 6a. Get the connection string

Retool → **Database** (top nav) → **Connect** (top right).

**Checked 2026-11-21: this account has no Connect button**, so Retool
Database is not reachable from outside and this stage cannot be completed.
The build falls back to the webhook by itself, which is why nothing is
broken by that. Everything below is written down for the day the plan does
offer it, or for a future Retool Database.

### 6b. Put it in the repo

GitHub → the repo → **Settings** → **Secrets and variables** → **Actions** →
**New repository secret**

- Name: `RETOOL_DB_URL`
- Secret: the connection string

Leave `RETOOL_WEBHOOK_URL` in place. It is the fallback, and the build uses it
automatically if the database is unreachable, so a networking problem makes a
publish cost one run rather than fail.

### 6c. Check it

Actions → **publish** → Run workflow. The log should say:

```
reading from retool_db (costs no Retool workflow run)
read 943 rows straight from retool_db, no workflow run spent
```

If it instead says `database read skipped (...)` followed by the reason, the
reason is the thing to fix. The commonest one is Retool Database refusing
connections from outside; it does not restrict by IP by default, but if it has
been locked down, the webhook keeps working in the meantime.

### Things that cost time, so they are written down

- A **Resource query** block runs SQL; a **Code** block runs JavaScript. Pasting
  SQL into a Code block gives `SyntaxError: Unexpected identifier 'INTO'`.
- Block names are **case sensitive** in `{{ }}` references.
- The small **▶** on a block runs it from the browser and dies on a long query
  with `Internal Error running a block: Failed to fetch`. Use the top **Run**.
- A webhook workflow with no **Response** block returns a run id immediately and
  runs in the background, so the caller gets no data.
- Retool is behind Cloudflare, which rejects Python's default user agent with
  `403 error code: 1010`. `build.py` sends an ordinary one.
- An unpublished change does not affect the live webhook. Publish after editing.

