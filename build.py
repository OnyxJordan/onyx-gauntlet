#!/usr/bin/env python3
"""
Onyx Odds, Mini Games Gauntlet leaderboard builder.

Renders template.html into index.html, which GitHub Pages serves. Publishing is
a git commit, not an upload, so there is no hosting API key anywhere in here.

The page this produces is structurally identical to the dashboard's own
"Export HTML" button (Minigames Live Dashboard, LeaderboardTable.tsx): the data
array holds masked handles and prizes only, never real usernames. That matters.
The page source is public, so a real username embedded here is a published
username.

Standings can come from:

  --source retool   POST to a Retool workflow webhook running standings.sql.
                    The automated path.
  --source json     A local JSON file shaped like that webhook's response, or a
                    CSV-to-JSON of the dashboard's "Export CSV". For replaying a
                    snapshot or publishing without credentials.

If you just want today's numbers up without any of this, you do not need the
script at all: use Export HTML on the dashboard and drop the file in as
index.html. See README section 2.

Fail-safe: zero usable rows exits nonzero before writing, so a bad fetch cannot
blank the live page.

Run:
  python3 build.py --source json --json-file standings.json
  python3 build.py --source retool
  python3 build.py --print-sql retool
"""

import argparse
import datetime
import hashlib
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
TEMPLATE = ROOT / "template.html"
HOME_TEMPLATE = ROOT / "home.html"
BOARDS = ROOT / "boards"
HOME_OUT = ROOT / "index.html"

# Every board is one file in boards/. It carries its dates, prize ladder and
# page copy, which row of the parked snapshot it reads, and which query
# produced it. Adding a third board is adding a file, not editing this script.
DEFAULT_BOARDS = ("gauntlet", "rumble")

# The site's seasonal dress, as one word written onto <html data-theme="...">.
# site.css holds the house Onyx palette on :root and every seasonal palette as
# an override block keyed off this attribute, so a season is a palette swap
# rather than a rewrite of the stylesheet: set this back to "" and the whole
# site returns to house Onyx on the next publish, with nothing else to undo.
# The board files' art (which shapes fall, which tones they take) is separate
# and seasonal in its own right, because a theme cannot know that the Rumble
# draws card packs while the Gauntlet draws the Onyx mark.
#   ""           house Onyx: purple, lilac, blue on black
#   "christmas"  red, holly and gold, with snow (Jordan 12/16, through the 26th)
#   "newyear"    house purple on violet, gold prizes, fireworks and confetti,
#                and the countdown drawn as a ball drop (Jordan 12/28, for the
#                30th and 31st). The only theme that keeps the house accent:
#                it changes the ground, not the purple standing on it.
THEME = "newyear"

# Where this site is served from. Only the share-card tags need it: an
# unfurler fetches og:image by itself and has nowhere to resolve a relative
# path against, so those URLs have to be absolute. Everything the browser
# loads stays relative, because the site sits on a project path rather than a
# domain root.
SITE = "https://onyxjordan.github.io/onyx-gauntlet/"


def board_path(slug):
    return BOARDS / f"{slug}.json"


def board_sql(cfg):
    return ROOT / cfg.get("sql", "sql/gauntlet.sql")


def board_out(cfg):
    return ROOT / cfg["out"]


def site_boards():
    """Every board that exists on disk, in menu order. Used for the nav, so a
    board file that has not been written yet simply does not get a tab."""
    return [load_board(s) for s in DEFAULT_BOARDS if board_path(s).exists()]


def here(cfg=None):
    """How far the page at `cfg` sits below the site root, as a href prefix.

    The site is served from a project path (onyxjordan.github.io/onyx-gauntlet/),
    not a domain root, so every link has to be relative. A board page lives one
    directory down; the homepage is the root itself."""
    if cfg is None:
        return ""
    return "../" * len(Path(cfg["out"]).parent.parts)


def nav_html(current=None):
    """The header pill row. `current` is the board being rendered, or None on
    the homepage."""
    up = here(current)
    out = [f'<a class="tab" href="{up or "./"}"'
           + (' aria-current="page"' if current is None else "")
           + "><b>Home</b><i>Home</i></a>"]
    for cfg in site_boards():
        folder = Path(cfg["out"]).parent
        mine = current is not None and cfg["slug"] == current["slug"]
        label = cfg.get("nav_label", cfg.get("title", cfg["slug"]))
        short = cfg.get("nav_short", label.split()[-1])
        out.append(
            f'<a class="tab" href="{up}{folder}/"'
            + (' aria-current="page"' if mine else "")
            + f"><b>{label}</b><i>{short}</i></a>"
        )
    return "\n      ".join(out)


def theme_attr():
    """THEME as the attribute that goes on <html>, or nothing at all.

    An empty THEME renders no attribute rather than data-theme="", so the
    house build's markup is byte for byte what it was before seasons existed
    and a diff after the holiday shows the palette coming off, nothing more."""
    if not THEME:
        return ""
    if not re.fullmatch(r"[a-z][a-z0-9-]*", THEME):
        raise SystemExit(f"THEME {THEME!r} must be lowercase letters, digits and hyphens")
    return f' data-theme="{THEME}"'


def boost_days(cfg):
    """The board's boost days as [(date, multiplier), ...], earliest first.

    The board file carries "boosts": [{"date": ..., "multiplier": ...}, ...].
    A single "boost_date"/"boost_multiplier" pair is still read, because the
    December 9 round shipped that shape and a board file written then must not
    silently lose its boost.

    Dates are parsed here rather than at the point of use, so a malformed one
    fails the build instead of reaching the query as a literal, and the same
    day cannot appear twice with two multipliers, which would make the hero
    line and the SQL disagree about what a day is worth."""
    raw = list(cfg.get("boosts") or [])
    if not raw and cfg.get("boost_date"):
        raw = [{"date": cfg["boost_date"],
                "multiplier": cfg.get("boost_multiplier", 2)}]
    out = {}
    for b in raw:
        day = datetime.date.fromisoformat(b["date"])
        mult = int(b.get("multiplier", 2))
        if mult < 1:
            raise SystemExit(f"{cfg['slug']}: a boost multiplier must be 1 or more")
        if day in out:
            raise SystemExit(f"{cfg['slug']}: {day} is listed as a boost twice")
        out[day] = mult
    return sorted(out.items())


def stake_sum(cfg):
    """What goes inside SUM() for the ranked value.

    Normally the stake column itself. On a boost day, that column multiplied
    for the rows falling inside one calendar day, Eastern, so a boost keeps
    counting for the rest of the round rather than only while the day is live.
    Each day is a fixed date and goes in as a literal in every flavor: it is
    not the round window and never comes from the request.

    Several days become several WHEN arms of one CASE, which is why the days
    cannot overlap: Postgres takes the first arm that matches, so a day listed
    twice would quietly pay the first multiplier and ignore the second.

    A board with no boosts renders exactly the plain column it rendered before
    this existed, so leaving them out changes nothing."""
    col = cfg["stake_col"]
    days = boost_days(cfg)
    if not days:
        return col
    when = cfg["time_col"]
    arms = "\n".join(
        f"                 WHEN {when} >= '{day}'::date::timestamp AT TIME ZONE 'America/New_York'\n"
        f"                  AND {when} <  ('{day}'::date + 1)::timestamp AT TIME ZONE 'America/New_York'\n"
        f"                 THEN {col} * {mult}"
        for day, mult in days)
    return f"CASE\n{arms}\n                 ELSE {col} END"


def boost_lines(cfg):
    """The hero pill and the terms sentence for the boost days, or two empty
    strings. Both come from the same board field the query does, so the page
    cannot advertise a multiplier the ranking is not applying, or stay silent
    about one it is."""
    days = boost_days(cfg)
    if not days:
        return "", ""
    # "2X", not "2x": the rest of the hero is uppercase mono.
    parts = [(f"{mult}X", f"{day:%A %B} {day.day}") for day, mult in days]
    pill = " · ".join(f"{label} {pretty}" for label, pretty in parts)
    if len(parts) == 1:
        label, pretty = parts[0]
        terms = f" Stake placed on {pretty} counts {label} toward the ranking."
    else:
        each = ", ".join(f"{pretty} counts {label}" for label, pretty in parts[:-1])
        label, pretty = parts[-1]
        terms = (f" Stake placed on {each} and {pretty} counts {label} "
                 f"toward the ranking.")
    return f'<p class="boost">{pill}</p>', terms



def banner_html(cfg, up):
    """The promo creatives for this board, in board-file order.

    Paths are stored relative to the site root and made relative to the page
    here, because a board page sits one directory down. Decorative in the sense
    that the standings do not depend on them, but each carries real alt text:
    the prize and the dates are in the picture and nowhere else on the row."""
    out = []
    for b in cfg.get("banners", []):
        src, alt = b.get("src"), b.get("alt", "")
        if not src:
            continue
        if not (ROOT / src).exists():
            raise SystemExit(f"{cfg['slug']}: banner {src} is not in the repo")
        out.append(f'<img class="promo" src="{up}{src}" alt="{html.escape(alt)}" '
                   f'width="645" height="268" loading="lazy">')
    return "\n      ".join(out)


def home_banner_html(boards):
    """The same creatives on the front door, every board's in menu order.

    The homepage is where someone lands, so a promo that only exists on a board
    page is a promo most people never see. Each one is wrapped in a link to the
    board it belongs to, because a banner that reads as an ad and does nothing
    when tapped is worse than no banner: a board with no page yet (the round
    has not opened) is left as a plain image rather than linked to a 404."""
    out = []
    for cfg in boards:
        folder = Path(cfg["out"]).parent
        live = board_out(cfg).exists()
        for img in banner_html(cfg, "").split("\n      "):
            if not img:
                continue
            out.append(f'<a href="{folder}/">{img}</a>' if live else img)
    return "\n      ".join(out)


def board_state(cfg):
    """Movement state, one file per board. They must not share: the Rumble's
    ranks have nothing to do with the Gauntlet's."""
    return ROOT / "state" / f"{cfg['slug']}.json"

EASTERN = ZoneInfo("America/New_York")

# An affiliate is a user whose id owns a Promotion. {alias} is the board's own
# table alias, because each board's query joins a different table: the Gauntlet
# reads "ThirdPartyBet" as tpb, the Rumble "RipsWalletTransaction" as rwt.
AFFILIATE_EXCLUDE = (
    '  AND NOT EXISTS (SELECT 1 FROM "Promotion" _aff '
    'WHERE _aff."ownerUserId" = {alias}."userId")'
)
# A handle ending in a long digit run is usually a signup fallback id.
FALLBACK_ID = re.compile(r"\d{6,}$")


# --------------------------------------------------------------------------
# round config
# --------------------------------------------------------------------------

def load_board(slug):
    path = board_path(slug)
    if not path.exists():
        raise SystemExit(f"no board called {slug!r}; looked for {path}")
    cfg = json.loads(path.read_text())
    cfg.setdefault("slug", slug)
    cfg["prize_table"] = expand_prizes(cfg.get("prizes", {}))
    pool, total = cfg.get("pool"), sum(cfg["prize_table"])
    if pool is not None and total != pool:
        raise SystemExit(
            f"{slug}: prize ladder sums to {total:,} but the board declares pool "
            f"{pool:,}. Fix one or the other before publishing."
        )
    return cfg


def expand_prizes(prizes):
    """{'1': 2500, '10-20': 100} -> [2500, 0, ..., 100] indexed by rank-1."""
    by_rank = {}
    for key, amount in prizes.items():
        if key.startswith("_"):
            continue
        lo, hi = (int(p) for p in key.split("-", 1)) if "-" in key else (int(key), int(key))
        if lo < 1 or hi < lo:
            raise SystemExit(f"bad prize range {key!r} in the board file")
        for r in range(lo, hi + 1):
            if r in by_rank:
                raise SystemExit(f"rank {r} gets a prize twice in the board file")
            by_rank[r] = amount
    return [by_rank.get(r, 0) for r in range(1, max(by_rank) + 1)] if by_rank else []


# --------------------------------------------------------------------------
# the ranking query
# --------------------------------------------------------------------------

def standings_sql(cfg, flavor="psycopg", sql_path=None):
    """Fill standings.sql's markers and rewrite its :named parameters for the
    client that will run it. 'psycopg' also doubles every literal percent sign,
    which psycopg would otherwise read as a placeholder: the internal-user
    filter contains a real one, in LIKE '%@onyxodds.com'."""
    sql = (sql_path or board_sql(cfg)).read_text()
    affiliate = (AFFILIATE_EXCLUDE.format(alias=cfg.get("user_alias", "tpb"))
                 if cfg.get("exclude_affiliates", True) else "")
    # int() is the guard: cap reaches the query as a literal, not a bind param.
    sql = (sql.replace("  /*AFFILIATE_FILTER*/", affiliate)
              .replace("/*STAKE*/", stake_sum(cfg))
              .replace("/*ROW_LIMIT*/", f"LIMIT {int(cfg.get('cap', 1000))}"))
    if flavor == "psycopg":
        return (sql.replace("%", "%%")
                   .replace(":start_date", "%(start_date)s")
                   .replace(":end_date", "%(end_date)s"))
    if flavor == "retool":
        return (sql.replace(":start_date", "{{ startTrigger.data.startDate }}")
                   .replace(":end_date", "{{ startTrigger.data.endDate }}"))
    if flavor == "scheduled":
        # A scheduled workflow has no incoming request to read the dates from,
        # so they go in as literals. Taken from the board file, which is the
        # same file the page's dates and prize ladder come from: paste this and
        # the two cannot disagree.
        return (sql.replace(":start_date", f"'{cfg['start_date']}'")
                   .replace(":end_date", f"'{cfg['end_date']}'"))
    raise SystemExit(f"unknown SQL flavor {flavor!r}")


# --------------------------------------------------------------------------
# standings sources
# --------------------------------------------------------------------------

class Skip(Exception):
    """This source cannot be used; try the next one."""


def capture_as_of(cfg, payload):
    """The standings are produced on Retool's own schedule and parked in
    retool_db, so by the time we read them they are already minutes or hours
    old. Record when they were gathered, so the page can be stamped with that
    rather than with now: otherwise a frozen snapshot publishes as current."""
    if isinstance(payload, dict) and payload.get("refreshed_at"):
        cfg["_data_as_of"] = snapshot_id(payload["refreshed_at"])


def snapshot_id(raw):
    """Identify a snapshot by the instant it was taken, not by how that instant
    happened to be spelled.

    This is what decides whether a run is a republish of standings already on
    the page, and so whether the movement arrows hold or are recomputed. It has
    to be stable. Retool returns '...T17:07:49.651Z' today, but '+00:00',
    different fractional digits or a non-UTC offset all name the same moment,
    and comparing the text would read any of those as new data, recompute every
    delta against the snapshot's own ranks, and flatten the arrows to zero.
    That was a real bug; this is what stops it coming back by accident.

    Anything unparseable falls back to the raw text, which is no worse than
    what it replaced."""
    text = str(raw)
    try:
        dt = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc).isoformat()


def unwrap(payload):
    """Accept {'standings': [...]}, {'data': [...]} or a bare array."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("standings", "data", "rows", "result"):
            if isinstance(payload.get(key), list):
                return payload[key]
    return []


def usernames(rows):
    """Pull the username out of standings rows, preserving the query's order."""
    out = []
    for row in rows:
        if isinstance(row, str):
            out.append(row.strip())
            continue
        if not isinstance(row, dict):
            continue
        for key in ("username", "player", "name", "user_id"):
            val = row.get(key)
            if isinstance(val, str) and val.strip():
                out.append(val.strip())
                break
    return out


def from_retool_db(cfg):
    """Read the parked standings straight out of retool_db over Postgres.

    The webhook does the same job, but every call to it is a Retool *workflow
    run*, and those are a metered allowance shared with every other workflow in
    the org. Reading the row directly is an ordinary database query and costs
    none of them. On 2026-11-21 the org hit 100% of 5,000 runs mid-round and
    the board stopped refreshing; this is what stops that recurring.

    Needs RETOOL_DB_URL, the connection string from Retool's Database tab.
    Raises Skip if it cannot be used, so the caller falls back to the webhook
    rather than failing the publish."""
    url = os.environ.get("RETOOL_DB_URL", "").strip()
    if not url:
        raise Skip("RETOOL_DB_URL is not set")
    try:
        import psycopg2
        import psycopg2.extras
    except ImportError:
        raise Skip("psycopg2 is not installed")

    # Retool Database requires TLS and will not negotiate without this.
    if "sslmode=" not in url:
        url += ("&" if "?" in url else "?") + "sslmode=require"
    try:
        conn = psycopg2.connect(url, connect_timeout=20)
    except Exception as exc:                       # noqa: BLE001 - any failure falls back
        raise Skip(f"could not connect: {str(exc).strip()[:160]}")
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SET statement_timeout = '30s'")
            cur.execute("SELECT payload, refreshed_at, round_start, round_end, row_count "
                        "FROM gauntlet_standings WHERE id = %s",
                        (int(cfg.get("snapshot_id", 1)),))
            row = cur.fetchone()
    except Exception as exc:                       # noqa: BLE001
        raise Skip(f"query failed: {str(exc).strip()[:160]}")
    finally:
        conn.close()

    if not row:
        raise Skip(f"gauntlet_standings has no row "
                   f"{cfg.get('snapshot_id', 1)} yet")
    payload, refreshed_at, round_start, round_end, _count = row

    # Only this path can see the window the standings were actually computed
    # over, because the webhook does not return it. Checking it here catches
    # the mismatch that otherwise ships last round's numbers under this
    # round's dates and prize ladder.
    want = (cfg.get("start_date"), cfg.get("end_date"))
    got = (str(round_start), str(round_end))
    if all(got) and got != want:
        raise SystemExit(
            f"the parked standings for {cfg['slug']} cover {got[0]} to {got[1]}, but "
            f"boards/{cfg['slug']}.json says {want[0]} to {want[1]}.\nThe dates live in "
            f"two places: the board file here "
            f"and the standings block of the gauntlet-refresh workflow in Retool. "
            f"Change them together, then let the refresh run once.")

    cfg["_data_as_of"] = snapshot_id(refreshed_at.isoformat()
                                     if hasattr(refreshed_at, "isoformat") else refreshed_at)
    rows = payload if isinstance(payload, list) else unwrap(payload)
    if not rows:
        raise Skip("the parked payload is empty")
    print(f"read {len(rows)} rows straight from retool_db, no workflow run spent",
          file=sys.stderr)
    return usernames(rows)


# The webhook answer, kept for the rest of the run. One call returns every
# board, so publishing two boards costs the same one Retool workflow run as
# publishing one. Spending a run per board is what exhausted the org's
# allowance in November.
_WEBHOOK_CACHE = None


def pick_snapshot(payload, cfg):
    """Find this board's parked snapshot in the webhook's answer.

    Two shapes are accepted. The one the workflow returns now is a list of
    rows straight out of gauntlet_standings, each with its id; the older one
    is a bare standings array, which can only ever be the Gauntlet.

    Anything else is refused rather than guessed at: handing the Rumble the
    Gauntlet's standings would publish real players under the wrong prize
    ladder, which is the single worst thing this script can do."""
    want = int(cfg.get("snapshot_id", 1))
    rows = payload.get("boards") if isinstance(payload, dict) else None
    if rows is None and isinstance(payload, dict) and isinstance(payload.get("standings"), list):
        first = payload["standings"][0] if payload["standings"] else None
        # A row carrying a payload is a snapshot record, not a player.
        if isinstance(first, dict) and "payload" in first:
            rows = payload["standings"]
    if rows is None:
        if want != 1:
            raise SystemExit(
                f"the Retool webhook answered with one board's standings, but this "
                f"board reads snapshot {want}. Publishing the other board's numbers "
                f"under this ladder is not something to risk, so nothing was written. "
                f"Update the gauntlet-standings workflow to return every row of "
                f"gauntlet_standings; SETUP.md has the two blocks.")
        return payload

    for row in rows:
        if not isinstance(row, dict) or int(row.get("id", -1)) != want:
            continue
        got = (str(row.get("round_start") or ""), str(row.get("round_end") or ""))
        wanted = (cfg.get("start_date"), cfg.get("end_date"))
        if all(got) and got != wanted:
            raise SystemExit(
                f"the parked standings for {cfg['slug']} cover {got[0]} to {got[1]}, "
                f"but boards/{cfg['slug']}.json says {wanted[0]} to {wanted[1]}.\n"
                f"The dates live in two places: the board file here and the "
                f"standings block of the gauntlet-refresh workflow in Retool. "
                f"Change them together, then let the refresh run once.")
        return {"standings": row.get("payload"), "refreshed_at": row.get("refreshed_at")}

    raise SystemExit(
        f"gauntlet_standings has no row {want} yet, so {cfg['slug']} has nothing to "
        f"publish. Add the block that writes it in the gauntlet-refresh workflow "
        f"and run it once; SETUP.md has the SQL.")


def from_retool(cfg, timeout=600):
    global _WEBHOOK_CACHE
    if _WEBHOOK_CACHE is not None:
        payload = pick_snapshot(_WEBHOOK_CACHE, cfg)
        capture_as_of(cfg, payload)
        rows = unwrap(payload)
        if not rows:
            raise SystemExit(f"the parked payload for {cfg['slug']} is empty")
        return usernames(rows)
    url = os.environ.get("RETOOL_WEBHOOK_URL", "").strip()
    key = os.environ.get("RETOOL_WORKFLOW_KEY", "").strip()
    if not url:
        raise SystemExit("RETOOL_WEBHOOK_URL is not set. See README section 4.")
    body = json.dumps({
        "startDate": cfg.get("start_date", ""),
        "endDate": cfg.get("end_date", ""),
        "board": cfg.get("slug", "gauntlet"),
        "snapshotId": cfg.get("snapshot_id", 1),
    }).encode()
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    # Retool sits behind Cloudflare, which rejects urllib's default
    # "Python-urllib/3.x" agent with 403 "error code: 1010" before the request
    # ever reaches Retool. Any ordinary agent string gets through.
    req.add_header("User-Agent",
                   "onyx-gauntlet/1.0 (+https://github.com/OnyxJordan/onyx-gauntlet)")
    if key:
        req.add_header("X-Workflow-Api-Key", key)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode()
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:400].decode(errors="replace")
        if "1010" in detail:
            detail += ("\nThat is Cloudflare blocking the client, not Retool refusing "
                       "the key. Check the User-Agent header above still looks ordinary.")
        raise SystemExit(f"Retool webhook returned HTTP {exc.code}: {detail}")
    except urllib.error.URLError as exc:
        raise SystemExit(f"Retool webhook unreachable: {exc.reason}")

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        raise SystemExit(f"Retool webhook did not return JSON. First 300 chars:\n{raw[:300]}")

    _WEBHOOK_CACHE = payload
    payload = pick_snapshot(payload, cfg)
    capture_as_of(cfg, payload)
    rows = unwrap(payload)
    if not rows:
        # A webhook workflow with no Response block answers instantly with a run
        # id and executes in the background, so the caller gets no standings.
        hint = ""
        if isinstance(payload, dict) and any(
                k in payload for k in ("workflowRunId", "runId", "workflow_run_id")):
            hint = ("\nThat is a run id, not standings. The workflow has no Response "
                    "block, so it answered immediately and ran in the background. "
                    "Add a Response block returning code1's data, then publish.")
        raise SystemExit("Retool webhook returned no standings rows. "
                         f"It returned:\n{json.dumps(payload)[:300]}{hint}")
    return usernames(rows)


# --------------------------------------------------------------------------
# render
# --------------------------------------------------------------------------

# GitHub Pages serves every file here with max-age=600 and there is no way to
# change that header. For ten minutes after a publish a browser is entitled to
# hand back whatever it already had, and it decides that per file: the page,
# the stylesheet and the script each expire on their own clock. So a reader
# could get today's markup wearing last week's stylesheet, which looks exactly
# like a feature that was shipped and then came back wrong.
#
# Stamping the asset URLs with the hash of their own contents ends that. A page
# asks for site.css?v=<hash of this site.css>, so markup can only ever pair
# with the assets it was built against: a changed stylesheet is a URL the
# browser has never seen and must fetch, and an unchanged one keeps its cache.
ASSET_FILES = ("site.css", "onyx.js")

# What counts as "this build" for the staleness check: the code that makes a
# page, not the numbers on it. Data freshness is latest.json's per-board stamp.
CODE_FILES = ("template.html", "home.html", "site.css", "onyx.js", "build.py")

_VERSIONS = {}


def _version(names):
    key = tuple(names)
    if key not in _VERSIONS:
        h = hashlib.sha256()
        for n in names:
            p = ROOT / n
            h.update(n.encode("utf-8"))
            h.update(p.read_bytes() if p.exists() else b"")
        _VERSIONS[key] = h.hexdigest()[:10]
    return _VERSIONS[key]


def asset_version():
    """Cache key for the shared stylesheet and script."""
    return _version(ASSET_FILES)


def build_version():
    """Identifies the code a page was rendered from, so a page left open
    through a deploy can tell it is running the old one."""
    return _version(CODE_FILES)


def player_key(u):
    """Stable, non-reversible id for one player, so previous ranks can be
    carried between runs without committing real usernames to a public repo.
    Masked names are not usable as a key: they collide, and two players who
    both mask to the same string would swap movement arrows."""
    return hashlib.sha256(u.encode("utf-8")).hexdigest()[:16]


# Shared with the page, which hashes what someone types and compares. Changing
# it on one side only breaks search silently, so both sides must move together.
SEARCH_SALT = "onyx-gauntlet:"


def search_key(u):
    """Lets a player type their real username into the page and find their own
    row, without the page ever containing a real username.

    The page cannot match what it does not hold, and it holds only masked
    handles, so searching for "jordan" against "j****an" finds nothing. Instead
    every row carries this digest, the page hashes whatever is typed the same
    way, and compares. Nothing reversible ships.

    Normalised to lowercase and trimmed, because people do not retype their own
    handle with the capitalisation they signed up with.

    Worth being clear about the tradeoff: a digest is not a secret. Someone
    holding a list of usernames could hash it and learn which of those names
    appear on the board. They could already narrow that down from the masked
    handle, which gives the first letter, the last two and the length, so this
    makes confirming a guess exact rather than likely. The full list still
    cannot be read off the page. If that trade is not wanted, drop "k" from the
    rows below and the search falls back to masked handles only."""
    return hashlib.sha256(
        (SEARCH_SALT + u.strip().lower()).encode("utf-8")
    ).hexdigest()[:12]


# The Move column answers "where was this player a day ago".
#
# It used to answer "where was this player at the last refresh", and that was
# the wrong question. The board is ranked by stake, the leaders sit on stakes
# nobody overtakes in an hour, so the whole top of the page read flat update
# after update while only the deep ranks churned. Measured on 2026-11-14: of
# ranks 1 to 25, twenty had not moved at all, while ranks 200 to 400 were
# almost entirely in motion. An hour is simply too short a window at the top.
#
# A day is long enough that the leaders genuinely change places and short
# enough to still feel live.
MOVE_WINDOW_HOURS = 24

# How far apart stored snapshots need to be. Every refresh does not need
# keeping: anchors a few hours apart put the baseline within a few hours of a
# day old, which is close enough, and keeps this file small enough to rewrite
# on every publish without bloating the repository.
ANCHOR_SPACING_HOURS = 3

# Keep a little more than the window, so there is always an anchor old enough
# to serve it rather than falling back to the oldest thing on hand.
HISTORY_KEEP_HOURS = MOVE_WINDOW_HOURS + 6


def load_previous(path):
    """Movement state: a short history of standings snapshots, oldest first.

    Each entry is {"as_of": <snapshot id>, "order": [player keys in rank
    order]}, so a player's rank is their index plus one. Storing the order
    rather than a key-to-rank map halves the file.

    Two older formats are migrated rather than discarded, because dropping
    this file costs a publish that reads New against all thousand players."""
    blank = {"history": []}
    if not path.exists():
        return blank
    try:
        prev = json.loads(path.read_text())
    except json.JSONDecodeError:
        print(f"{path} is unreadable; treating every player as new", file=sys.stderr)
        return blank

    if isinstance(prev.get("history"), list):
        out = []
        for h in prev["history"]:
            if h.get("as_of") and isinstance(h.get("order"), list):
                out.append({"as_of": snapshot_id(h["as_of"]), "order": h["order"]})
        out.sort(key=lambda h: h["as_of"])
        return {"history": out}

    # Older formats kept rank maps: {"ranks": {...}} first, then
    # {"shown_ranks": ..., "baseline_ranks": ...}. Convert whatever is there
    # into ordered anchors, oldest first.
    hist = []
    for as_of_key, ranks_key in (("baseline_as_of", "baseline_ranks"),
                                 ("shown_as_of", "shown_ranks"),
                                 ("as_of", "ranks"),
                                 ("data_as_of", "ranks")):
        ranks, as_of = prev.get(ranks_key), prev.get(as_of_key)
        if isinstance(ranks, dict) and ranks and as_of:
            entry = {"as_of": snapshot_id(as_of), "order": ranks_to_order(ranks)}
            if entry["as_of"] not in [h["as_of"] for h in hist]:
                hist.append(entry)
    hist.sort(key=lambda h: h["as_of"])
    return {"history": hist}


def ranks_to_order(ranks):
    """A {key: rank} map back into rank order. Ranks are unique and start at
    one, so sorting by rank reconstructs the list exactly."""
    return [k for k, _ in sorted(ranks.items(), key=lambda kv: kv[1])]


def pick_baseline(history, now_id):
    """The anchor the Move column is measured from: the most recent one at
    least MOVE_WINDOW_HOURS older than the snapshot being published.

    Before there is a full day of history, fall back to the oldest anchor
    there is, so the column still says something true, just over a shorter
    window. It widens on its own as the round runs."""
    now = parse_snapshot(now_id)
    # Only ever measure against something that genuinely came earlier. Without
    # this, publishing a snapshot older than the stored anchors would compare
    # it against the future and report movement backwards.
    past = [h for h in history if parse_snapshot(h["as_of"]) < now]
    if not past:
        return None
    cutoff = now - datetime.timedelta(hours=MOVE_WINDOW_HOURS)
    older = [h for h in past if parse_snapshot(h["as_of"]) <= cutoff]
    return older[-1] if older else past[0]


def parse_snapshot(sid):
    """Snapshot ids are canonical UTC isoformat, so this round-trips. An
    unparseable one sorts as very old rather than crashing the build."""
    try:
        return datetime.datetime.fromisoformat(sid)
    except (ValueError, TypeError):
        return datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)


def movement(names, baseline):
    """Spots gained since the baseline snapshot, positive for a climb. None
    means the player was not in it, which the page shows as New rather than as
    an improvement from nowhere."""
    was = {}
    if baseline:
        was = {k: i + 1 for i, k in enumerate(baseline["order"])}
    return [None if (p := was.get(player_key(u))) is None else p - (i + 1)
            for i, u in enumerate(names)]


def save_previous(names, when, data_as_of, state, path):
    """Record this snapshot as an anchor, if the newest one is old enough to
    need company, then drop anchors past the retention window.

    Keys are a truncated sha256 of the username, so no real usernames reach
    this public repo."""
    history = list(state["history"])
    now = parse_snapshot(data_as_of)

    newest = parse_snapshot(history[-1]["as_of"]) if history else None
    if newest is None or now - newest >= datetime.timedelta(hours=ANCHOR_SPACING_HOURS):
        history.append({"as_of": data_as_of,
                        "order": [player_key(u) for u in names]})

    keep = now - datetime.timedelta(hours=HISTORY_KEEP_HOURS)
    # Always leave two anchors standing, so a gap in refreshes cannot prune
    # the history down to nothing and reset every arrow to New.
    while len(history) > 2 and parse_snapshot(history[0]["as_of"]) < keep:
        history.pop(0)

    # The state file's own comment says to delete it to reset every arrow to
    # New, and that is how a new round starts. Deleting the LAST one also takes
    # the directory with it, because git does not track empty directories, and
    # then this write fails and the board does not publish at all. Resetting
    # movement must never be able to take a board down, so make the directory.
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "_comment": f"Movement state for the Move column, which reports "
                    f"movement over {MOVE_WINDOW_HOURS} hours. Each history "
                    f"entry is one standings snapshot, players in rank order, "
                    f"keyed by a truncated sha256 of the username. Delete this "
                    f"file to reset every arrow to New.",
        "written_at": when.isoformat(),
        "window_hours": MOVE_WINDOW_HOURS,
        "history": history,
    }, indent=0, sort_keys=True) + "\n")


def mask(u):
    """first char + stars + last two. Mirrors maskUsername() in the dashboard's
    frontend/utils/format.ts. Change both together or the two will disagree."""
    if not u:
        return ""
    if len(u) <= 2:
        return u
    return u[0] + "*" * max(1, len(u) - 3) + u[-2:]


def updated_line(when, final=False):
    lead = "Final Standings" if final else "Updated"
    clock = f"{when.hour % 12 or 12}:{when.minute:02d} {'AM' if when.hour < 12 else 'PM'}"
    return f"{lead} {clock} ET · {when.strftime('%B')} {when.day}, {when.year}"


def round_line(cfg):
    """The round window, for the hero and the terms. Reads from the board file, so
    the dates on the page cannot drift from the dates the query ran with.

    Collapses the month when both ends share it, "November 12 to 18, 2026",
    and the year when both ends share that."""
    try:
        a = datetime.date.fromisoformat(cfg["start_date"])
        b = datetime.date.fromisoformat(cfg["end_date"])
    except (KeyError, ValueError):
        raise SystemExit(f"{cfg.get('slug', 'this board')} needs start_date and "
                         "end_date as YYYY-MM-DD")
    if a == b:
        return f"{a.strftime('%B')} {a.day}, {a.year}"
    if (a.year, a.month) == (b.year, b.month):
        return f"{a.strftime('%B')} {a.day} to {b.day}, {b.year}"
    if a.year == b.year:
        return f"{a.strftime('%B')} {a.day} to {b.strftime('%B')} {b.day}, {b.year}"
    return (f"{a.strftime('%B')} {a.day}, {a.year} to "
            f"{b.strftime('%B')} {b.day}, {b.year}")


def drop_excluded(names, cfg):
    """Remove named individuals from the standings before ranking.

    Affiliates as a group are in the board: some of them promote the
    leaderboard, so excluding all of them was wrong. Individuals are taken out
    one at a time instead, which is what "excluded" in the board file is for.

    It holds digests, not usernames, because this repository is public and a
    username committed to it is a published username. Generate one with:

        python3 build.py --exclude-key "thehandle"

    Matching ignores case and surrounding spaces, so the handle does not have
    to be typed exactly as the player signed up."""
    keys = {k.strip().lower() for k in cfg.get("excluded", []) if isinstance(k, str)}
    if not keys:
        return names, 0
    kept = [u for u in names if search_key(u) not in keys]
    return kept, len(names) - len(kept)


def report(names):
    """Advisory only. Masking hides most of what used to need cleaning, so this
    flags what masking does not fix rather than rewriting anything."""
    seen, dupes, fallbacks, spaced = {}, [], [], []
    for i, u in enumerate(names, start=1):
        if re.search(r"\s", u):
            spaced.append((i, u))
        if FALLBACK_ID.search(u):
            fallbacks.append((i, u))
        first = seen.get(u.lower())
        if first:
            dupes.append((i, u, first))
        else:
            seen[u.lower()] = i
    for label, hits in (("duplicate handles", dupes),
                        ("handles containing spaces", spaced),
                        ("likely signup fallback ids", fallbacks)):
        if hits:
            print(f"  {label}: {len(hits)}", file=sys.stderr)
            for hit in hits[:5]:
                print(f"    rank {hit[0]}: {hit[1]}", file=sys.stderr)


# The homepage's own art, per theme. A board page takes its shapes and tones
# from its board file; the homepage belongs to no board, so its art lives here
# and follows THEME. Same keys a board's "art" block uses.
HOME_ART = {
    "": {"fall": "mark", "fall_tone": "purple", "rain": 2.4,
         "field_tone": "purple", "crest": "mark", "crest_tone": "purple",
         "row": [["mark", "purple"], ["mark", "lilac"], ["mark", "blue"],
                 ["mark", "lilac"], ["mark", "purple"]]},
    "christmas": {"fall": "snowflake", "fall_tone": "snow", "rain": 1.1,
                  "field_tone": "red", "crest": "tree", "crest_tone": "holly",
                  "row": [["tree", "holly"], ["gift", "red"],
                          ["snowflake", "snow"], ["gift", "gold"],
                          ["tree", "holly"]]},
    "newyear": {"fall": "firework", "fall_tone": "gold",
                "fall_tones": "gold,gold,lilac,silver", "rain": 1.0,
                "field_tone": "purple", "crest": "firework",
                "crest_tone": "lilac",
                "row": [["firework", "purple"], ["sparkle", "gold"],
                        ["mark", "lilac"], ["sparkle", "silver"],
                        ["firework", "purple"]]},
}


# The ball drop. Markup rather than a flag because it is three elements and a
# class, and because the page should carry nothing at all for the seasons that
# do not have one: a hidden element in every other round is weight no reader
# ever sees. The clock script finds it by id, stands it in for the progress
# bar when it is there, and falls back to the bar when it is not.
DROP = """    <div class="drop" id="drop" hidden>
      <div class="drop-track" aria-hidden="true">
        <i class="drop-pole"></i>
        <i class="drop-base"></i>
        <i class="drop-ball" id="dropBall"></i>
      </div>
      <p class="drop-txt" id="dropTxt"></p>
    </div>
    <!-- The payoff line, in its own fixed layer rather than in the clock's
         column. In the column it would expand that column at the exact moment
         the ball touches down, shoving the ball out from under itself on the
         one frame everybody is looking at it. Fixed costs nothing in flow. -->
    <div class="nye" id="nye" hidden aria-live="polite"><b>Happy New Year!</b></div>"""


def drop_html():
    return DROP if THEME == "newyear" else ""


def home_art():
    """The homepage art block for the theme in force, falling back to house
    Onyx so a theme added to site.css without art here still builds."""
    return HOME_ART.get(THEME) or HOME_ART[""]


def clock_data(cfg):
    """The round's moments as UTC milliseconds, for the live clock.

    Every boundary this page cares about is a calendar day in New York: the
    round opens at midnight Eastern, the boosts run a day each, the round
    closes at the end of its last day. A browser in Berlin or Los Angeles
    cannot work those boundaries out from a date string without carrying a
    timezone database, and getting it wrong by an hour on Christmas Day is the
    one mistake this feature must not make. So the arithmetic happens here,
    where zoneinfo is, and the page receives instants it can simply compare
    against Date.now()."""
    def ms(day, after=False):
        when = datetime.datetime.combine(
            day + datetime.timedelta(days=1 if after else 0),
            datetime.time.min, EASTERN)
        return int(when.timestamp() * 1000)

    start = datetime.date.fromisoformat(cfg["start_date"])
    end = datetime.date.fromisoformat(cfg["end_date"])
    return json.dumps({
        "open": ms(start),
        "close": ms(end, True),
        "days": (end - start).days + 1,
        "boosts": [{"from": ms(d), "to": ms(d, True), "mult": m,
                    "label": f"{m}X", "when": f"{d:%A} {d:%B} {d.day}"}
                   for d, m in boost_days(cfg)],
    }, separators=(",", ":"))


def ordinal(n):
    """1 -> 1st. The teens are the exception every naive version gets wrong."""
    if 10 <= n % 100 <= 20:
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th') }"


def prize_terms(cfg):
    """The prize ladder written out for the terms, as runs of equal prizes.

    The Prize column already shows a player what their own place pays, but it
    only shows the places on screen, so a hundred-place ladder is invisible
    below the fold and nobody can see what the tail is worth before they play.
    This is the whole ladder in one block, built from the same table the page
    pays from, so it cannot drift from what the rows say.

    Runs collapse: ten places at 250 read as one line, not ten. A single place
    that interrupts a run (this round, 25th paying more than its neighbours
    for Christmas Day) falls out of that naturally and gets its own line."""
    table = cfg["prize_table"]
    out, i = [], 0
    while i < len(table):
        j = i
        while j + 1 < len(table) and table[j + 1] == table[i]:
            j += 1
        if table[i] > 0:
            where = (ordinal(i + 1) if i == j
                     else f"{ordinal(i + 1)}&ndash;{ordinal(j + 1)}")
            out.append(f'<li><b>{where}</b> {table[i]:,}</li>')
        i = j + 1
    return "\n          ".join(out)


def prize_note(cfg):
    """An optional line under the ladder, for a place that needs explaining."""
    note = (cfg.get("prize_note") or "").strip()
    return f'<p class="pnote">{html.escape(note)}</p>' if note else ""


def art_row(shapes):
    """The row of raster art above the terms. One canvas per named shape."""
    return "\n      ".join(
        f'<canvas data-ox-art="{name}" data-ox-tone="{tone}" data-ox-fade="0" '
        f'data-ox-calm=".5" data-ox-cell="6"></canvas>'
        for name, tone in shapes
    )


def leftover_check(html, what):
    """Refuse to write a page that still has a placeholder in it.

    The existing check runs the other way round: it catches a template that
    has lost a placeholder the builder fills. It cannot catch the opposite,
    a placeholder added to the template that the builder was never taught to
    fill, which sails through and ships as literal __LIKE_THIS__ in a href.
    Adding one and forgetting the other is a two-file edit, so this is the
    half that was missing."""
    left = sorted(set(re.findall(r"__[A-Z][A-Z0-9_]{2,}__", html)))
    if left:
        raise SystemExit(f"refusing to write: {what} still contains "
                         f"{', '.join(left)} with nothing to put there")


def render(names, cfg, when, deltas=None, template=TEMPLATE, stamp=None):
    table = cfg["prize_table"]
    shown = names[: int(cfg.get("cap", 1000))]
    deltas = deltas or [None] * len(shown)
    rows = [
        {"r": i + 1, "u": mask(u), "p": table[i] if i < len(table) else 0,
         "d": deltas[i] if i < len(deltas) else None, "k": search_key(u)}
        for i, u in enumerate(shown)
    ]
    # Escape < exactly as the dashboard's buildHtml does, so no handle can close
    # the script tag.
    data = json.dumps(rows, separators=(",", ":")).replace("<", "\\u003c")

    paid = sum(1 for p in table if p > 0)
    head = cfg.get("headline") or [cfg.get("title", ""), ""]
    qualifier = (cfg.get("qualifier") or "").strip()
    art = cfg.get("art") or {}
    html = template.read_text()
    for placeholder, value in (("__UPDATED__",
                                stamp or updated_line(when, cfg.get("final", False))),
                               # Board identity. Every one of these used to be
                               # typed into the template, which is why there was
                               # only ever one board.
                               ("__TITLE__", cfg.get("title", cfg["slug"])),
                               ("__EYEBROW__", cfg.get("eyebrow", "")),
                               ("__H1A__", head[0]),
                               ("__H1B__", head[-1]),
                               ("__RANKED_BY__", cfg.get("ranked_by", "Live Standings")),
                               ("__BANNERS__", banner_html(cfg, here(cfg))),
                               ("__BOOST__", boost_lines(cfg)[0]),
                               ("__BOOST_TERM__", boost_lines(cfg)[1]),
                               ("__MEASURE__", cfg.get("measure", "")),
                               ("__SWEEPS__", f" {qualifier}" if qualifier else ""),
                               ("__UNIT__", cfg.get("tiebreak", "rounds")),
                               ("__NAV__", nav_html(cfg)),
                               # The art. Each board falls its own thing past
                               # the headline and shows its own row above the
                               # terms, so two boards in one round still read
                               # as two different contests.
                               ("__FALL__", art.get("fall", "mark")),
                               ("__FALL_TONE__", art.get("fall_tone", "purple")),
                               ("__FALL_TONES__", art.get("fall_tones", "")),
                               ("__RAIN__", str(art.get("rain", 0))),
                               ("__CREST__", art.get("crest", "mark")),
                               ("__CREST_TONE__", art.get("crest_tone", "purple")),
                               ("__FIELD_TONE__", art.get("field_tone", "purple")),
                               ("__ARTROW__", art_row(
                                   [tuple(s) for s in art.get("row", [])]
                                   or [("mark", "purple"), ("mark", "lilac"),
                                       ("mark", "blue"), ("mark", "lilac"),
                                       ("mark", "purple")])),
                               # Board pages sit one directory down, so
                               # the shared assets are reached relatively.
                               ("__UP__", here(cfg)),
                               # Cache identity. __ASSETV__ pins the stylesheet
                               # and script this markup was built against;
                               # __ASOF__ lets the page work out, against
                               # latest.json, that it is the stale copy.
                               ("__ASSETV__", asset_version()),
                               ("__HOST__", site_host()),
                               ("__ASOF__", cfg.get("_data_as_of")
                                or when.isoformat()),
                               ("__SITE__", SITE),
                               ("__THEME__", theme_attr()),
                               ("__OGURL__", SITE + f"{Path(cfg['out']).parent}/"),
                               ("__ROUND__", round_line(cfg)),
                               # Counted from the ladder rather than written out,
                               # so the terms cannot promise a different number of
                               # places or a different pool than the page pays.
                               ("__PLACES__", str(paid)),
                               ("__POOL__", f"{sum(table):,}"),
                               # what the prizes are paid in (Jordan 12/28: the Rumble pays Rips Cash, not Onyx Cash)
                               ("__PRIZE_UNIT__", cfg.get("prize_unit", "Onyx Cash")),
                               ("__PRIZE_LIST__", prize_terms(cfg)),
                               ("__PRIZE_NOTE__", prize_note(cfg)),
                               ("__CLOCK__", clock_data(cfg)),
                               ("__DROP__", drop_html()),
                               ("__SLUG__", cfg["slug"]),
                               ("__ABSENT__", cfg.get("absent",
                                   "Players appear after their first round")),
                               ("__DATA__", data)):
        if placeholder not in html:
            raise SystemExit(f"template is missing {placeholder}")
        html = html.replace(placeholder, value)

    leftover_check(html, TEMPLATE.name)

    if re.search(r"var ALL=.*?[\"']u[\"']:\s*[\"'][^\"'*]{3,}[\"']", html):
        raise SystemExit("refusing to write: an unmasked handle reached the page data")
    return html, rows


# --------------------------------------------------------------------------
# homepage
# --------------------------------------------------------------------------

def board_status(cfg, today=None):
    """Where this board sits against today, Eastern. Returns (class, label)."""
    today = today or datetime.datetime.now(EASTERN).date()
    start = datetime.date.fromisoformat(cfg["start_date"])
    end = datetime.date.fromisoformat(cfg["end_date"])
    if today < start:
        return "soon", f"Opens {start.strftime('%B')} {start.day}"
    if today > end:
        return "done", "Final"
    return "live", "Live Now"


def board_card(cfg, stats, up=""):
    """One homepage card. `stats` is what build_board returned for this board,
    or None when it could not be built: the card still appears, with the dates
    and the prize ladder, which are known from the board file alone."""
    klass, label = board_status(cfg)
    head = cfg.get("headline") or [cfg.get("title", ""), ""]
    table = cfg["prize_table"]
    paid = stats["paid"] if stats else sum(1 for v in table if v > 0)
    players = f"{len(stats['rows']):,}" if stats else "&mdash;"
    folder = Path(cfg["out"]).parent
    # The card wears the board's own crest, in the board's own tone, so a card
    # never has to be edited when a board's art changes. Hardcoding a shape per
    # slug here is what left these two rendering last season's art after the
    # board files had already moved on.
    card_art = cfg.get("art", {})
    art = card_art.get("crest", "mark")
    art_tone = card_art.get("crest_tone", "purple")
    # Only link to a board that has a page. Before a round opens there are no
    # standings to publish, so the page does not exist yet and a link to it
    # would be a 404 on the front door.
    live = board_out(cfg).exists()
    open_tag = f'<a class="bcard" href="{up}{folder}/">' if live else '<div class="bcard">'
    close_tag = "</a>" if live else "</div>"
    cta = ('<span class="btn sm">View Standings</span>' if live
           else '<span class="btn sm" aria-disabled="true">Standings Open Soon</span>')
    return f"""{open_tag}
        <canvas data-ox-art="{art}" data-ox-tone="{art_tone}" data-ox-fade="0"
                data-ox-calm=".45" data-ox-cell="5" data-ox-lens="0" aria-hidden="true"></canvas>
        <span class="bflag {klass}">{label}</span>
        <h2>{head[0]} <em>{head[-1]}</em></h2>
        <p class="bwhen">{round_line(cfg)}</p>
        <p class="bwhat">Ranked by {cfg.get('measure', '')}.</p>
        <div class="bnums">
          <div><b>{sum(table):,}</b><i>{cfg.get('prize_unit', 'Onyx Cash')} Prizes</i></div>
          <div><b>{paid}</b><i>Winners</i></div>
          <div><b>{players}</b><i>Players</i></div>
        </div>
        {cta}
      {close_tag}"""


def placeholder_board(cfg):
    """Write a board's page before it has any standings.

    A board with no parked row cannot be built, and until its page exists the
    homepage card and the header tab either point at a 404 or have to be
    disabled. This writes the real page with an empty table instead: the dates,
    the prize ladder and the terms are all known from the board file alone, so
    the URL works from the moment the board is announced.

    Rewritten on every run until the round opens, so a change to the template
    or to the board's art reaches it like it reaches every other page. It would
    otherwise be frozen at whatever the site looked like the day the board was
    announced.

    After the round opens this does nothing unless the page is missing
    entirely, because by then the page may hold real standings and those are
    never overwritten with an empty board."""
    out = board_out(cfg)
    if out.exists() and not not_open_yet(cfg["slug"]):
        return False
    start = datetime.date.fromisoformat(cfg["start_date"])
    stamp = f"Standings open {start.strftime('%B')} {start.day}, {start.year}"
    html, _rows = render([], cfg, datetime.datetime.now(EASTERN), stamp=stamp)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    print(f"{cfg['slug']}: wrote {out} as a pre-round page, 0 players",
          file=sys.stderr)
    return True


def write_latest(built):
    """A few bytes at the site root saying when each board's numbers were
    gathered.

    A board page is static, so somebody who leaves it open through an hourly
    refresh is reading a table that has already been replaced and has no way
    to know. The pages poll this and offer a reload when their own stamp is
    behind it. It is written separately from the homepage because a homepage
    that cannot be built must not take this with it."""
    out = {b["cfg"]["slug"]: (b["cfg"].get("_data_as_of")
                              or b["when"].isoformat())
           for b in built}
    # Which build is published. The pages no longer read this: they used to
    # offer a refresh when the code behind them moved, and that turned out to
    # be a notice about our deploys rather than about the standings. It is
    # kept because it is the only way to ask the published site which build it
    # is serving without scraping a page, which is worth twenty bytes on a
    # site whose whole deploy story is a commit.
    out["_build"] = build_version()
    (ROOT / "latest.json").write_text(json.dumps(out, sort_keys=True) + "\n")
    print(f"latest: {', '.join(sorted(k for k in out if k != '_build'))}"
          f" (build {out['_build']})", file=sys.stderr)


# --------------------------------------------------------------------------
# installable app
# --------------------------------------------------------------------------
#
# Saved to a phone's home screen this should open like an app: its own window,
# no address bar, the Onyx mark on the springboard. That needs a manifest, the
# Apple meta tags in the page head (iOS does not read the manifest for this),
# icons at the sizes each platform actually uses, and, for Android to treat it
# as installable at all, a service worker that can answer offline.
#
# The service worker here is deliberately the smallest one that satisfies that,
# because a service worker is how this kind of site usually starts serving
# yesterday's page forever. It never caches a page. Navigations always go to
# the network, and the only thing it can serve in their place is a dedicated
# offline card. What it does cache is the versioned assets, which carry a hash
# of their own contents in the URL and therefore cannot go stale by
# construction, plus the icons, in a cache named for the build that made them.


def site_host():
    """The host these pages call home, taken from SITE rather than typed again.

    It matters because these same generated files are mirrored onto
    app.onyxodds.com/leaderboards/, which is Onyx's production origin. The
    installable-app layer below is ours to install on our own host and nobody
    else's, and this is how a page tells which one it is standing on."""
    return SITE.split("//", 1)[-1].split("/", 1)[0]


def write_manifest():
    boards = site_boards()
    man = {
        # Everything here is relative to the manifest's own URL. The same file
        # is served from this site's root and from a directory inside the Onyx
        # app, and a manifest whose scope does not contain the page that links
        # it is thrown away, so an absolute path would work in one place and
        # silently do nothing in the other.
        "id": "./",
        "name": "Onyx Odds Leaderboards",
        # What fits under an icon on a home screen. Kept the same in every
        # season: an icon that renames itself at Christmas looks like a
        # different app, and people lose it.
        "short_name": "Onyx Boards",
        "description": "Live standings for the Onyx leaderboards.",
        "start_url": "./",
        "scope": "./",
        "display": "standalone",
        "display_override": ["standalone", "minimal-ui"],
        # Not locked to portrait: the table is worth turning the phone for.
        "orientation": "any",
        # Both match the page's own background, so the splash screen and the
        # window chrome are the same black the site is. The season changes the
        # accents, never this.
        "background_color": "#0c0c0c",
        "theme_color": "#0c0c0c",
        "lang": "en-US",
        "dir": "ltr",
        "categories": ["sports", "entertainment"],
        "icons": [
            {"src": "./icon-192.png", "sizes": "192x192",
             "type": "image/png", "purpose": "any"},
            {"src": "./icon.png", "sizes": "512x512",
             "type": "image/png", "purpose": "any"},
            # Same file again: the mark is drawn well inside the safe zone, so
            # it survives being masked to a circle. See ICONS in make_cards.py.
            {"src": "./icon.png", "sizes": "512x512",
             "type": "image/png", "purpose": "maskable"},
        ],
        # Long-press the installed icon and go straight to a board.
        "shortcuts": [{"name": c.get("title", c["slug"]),
                       "short_name": c.get("eyebrow") or c.get("title", c["slug"]),
                       "url": "./" + c["slug"] + "/"}
                      for c in boards],
    }
    (ROOT / "manifest.webmanifest").write_text(
        json.dumps(man, indent=2) + "\n")
    print(f"manifest: {len(man['shortcuts'])} shortcuts", file=sys.stderr)


OFFLINE = """<!DOCTYPE html>
<html lang="en"{theme}>
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
<meta name="theme-color" content="#0c0c0c">
<title>Onyx Odds &mdash; offline</title>
<style>
/* Everything inline. This page is shown when the network is gone, so it
   cannot depend on a stylesheet it would have to fetch. */
html,body{{margin:0;height:100%;background:#0c0c0c;color:#d9c9c4;
  font:400 16px/1.6 ui-sans-serif,system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
  -webkit-font-smoothing:antialiased}}
main{{min-height:100%;display:flex;flex-direction:column;align-items:center;
  justify-content:center;gap:18px;padding:40px 24px;text-align:center;
  box-sizing:border-box}}
svg{{width:54px;height:auto;opacity:.9}}
h1{{margin:0;font-size:19px;letter-spacing:.01em;color:#fcfcfc;font-weight:600}}
p{{margin:0;max-width:30ch;font-size:14px;opacity:.72}}
a{{display:inline-block;margin-top:6px;padding:11px 20px;border-radius:999px;
  border:1px solid rgba(255,255,255,.16);color:#fcfcfc;text-decoration:none;
  font-size:14px;letter-spacing:.02em}}
a:active{{background:rgba(255,255,255,.06)}}
</style>
</head>
<body>
<main>
  <svg viewBox="0 0 100 128" aria-hidden="true"><path fill="{mark}" d="{path}"/></svg>
  <h1>No connection</h1>
  <p>The standings need the network. This page will load as soon as you are
     back on it.</p>
  <a href="./">Try again</a>
</main>
</body>
</html>
"""

# The Onyx mark, so the offline card is recognisably this site and not a
# browser error page. Same path the cards are drawn from.
MARK_PATH = ("m39.041 109.178 18.493 9.863-33.972 17.945L0 124.384v-84.11"
             "l39.041-20.411zm21.918-81.37-18.493-9.863L76.438 0 100 12.603"
             "v84.246L60.959 117.26z")


def write_offline():
    # New Year keeps the house purple, so only Christmas moves the accent.
    accent = "#ff3b4e" if THEME == "christmas" else "#b038f9"
    (ROOT / "offline.html").write_text(OFFLINE.format(
        theme=theme_attr(), mark=accent, path=MARK_PATH))


SW = """/* Onyx leaderboards, service worker.

   Build {build}. Regenerated by build.py; do not edit this file directly.

   The one rule here: a page is never served from cache. Navigations go to the
   network every time, and if the network is not there the offline card is
   shown instead. This site had a long-running complaint about refreshes
   handing back old pages, and a service worker is the usual way that becomes
   permanent instead of a ten minute annoyance.

   What is cached is the versioned assets. Their URLs carry a hash of their own
   contents, so a changed file is a URL that has never been seen and an
   unchanged one is a URL that can safely be answered from disk forever. The
   cache is named for the build, so a deploy drops everything the last one
   left, which is also what refreshes the icons when the season changes.

   Nothing here is written as a path from the root. These files are also
   mirrored into a directory of the Onyx app, and a worker that assumed it
   lived at the root would look for its own files in the wrong place. Its own
   registration scope is where it is, so everything is resolved from that. */
var CACHE = 'onyx-boards-{build}';
var BASE = self.registration.scope;
var OFFLINE = new URL('offline.html', BASE).href;
var PRECACHE = [OFFLINE, new URL('icon-192.png', BASE).href];

self.addEventListener('install', function (e) {{
  e.waitUntil(caches.open(CACHE).then(function (c) {{
    return c.addAll(PRECACHE);
  }}).then(function () {{ return self.skipWaiting(); }}));
}});

self.addEventListener('activate', function (e) {{
  e.waitUntil(caches.keys().then(function (keys) {{
    return Promise.all(keys.map(function (k) {{
      return k === CACHE ? null : caches.delete(k);
    }}));
  }}).then(function () {{ return self.clients.claim(); }}));
}});

self.addEventListener('fetch', function (e) {{
  var req = e.request;
  if (req.method !== 'GET') return;
  var url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  /* Pages: network, always. The offline card only ever stands in for a
     request that failed outright. */
  if (req.mode === 'navigate') {{
    e.respondWith(fetch(req)['catch'](function () {{
      return caches.match(OFFLINE);
    }}));
    return;
  }}

  /* latest.json is how an open page learns it is out of date. Answering it
     from a cache would defeat the only thing it is for. */
  if (url.pathname.indexOf('latest.json') !== -1) return;

  /* Immutable by construction, or an icon this build owns. */
  var keep = url.searchParams.has('v') || /\\.(png|ico|webmanifest)$/.test(url.pathname);
  if (!keep) return;

  e.respondWith(caches.match(req).then(function (hit) {{
    if (hit) return hit;
    return fetch(req).then(function (res) {{
      if (res && res.status === 200 && res.type === 'basic') {{
        var copy = res.clone();
        caches.open(CACHE).then(function (c) {{ c.put(req, copy); }});
      }}
      return res;
    }});
  }}));
}});
"""


def write_sw():
    (ROOT / "sw.js").write_text(SW.format(build=build_version()))


def write_app_files():
    """The three generated files that make this installable. Written on every
    build so a change of season reaches them without anybody remembering to,
    and byte-identical between builds that did not change the code, so they do
    not churn the repo on an hourly publish."""
    write_manifest()
    write_offline()
    write_sw()


def write_home(built):
    """The front door. Lists every board on disk, filled in from whichever of
    them built this run, and never fails the publish: a homepage that cannot be
    written leaves the board pages up rather than taking them down."""
    by_slug = {b["cfg"]["slug"]: b for b in built}
    boards = site_boards()
    cards = "\n      ".join(board_card(c, by_slug.get(c["slug"])) for c in boards)
    pool = sum(sum(c["prize_table"]) for c in boards)
    count = {1: "one board", 2: "two boards", 3: "three boards"}.get(
        len(boards), f"{len(boards)} boards")
    # The stamp is the freshest board's, not now(): it is the age of the
    # numbers on the cards, and saying "now" would overstate them.
    when = max((b["when"] for b in built), default=datetime.datetime.now(EASTERN))
    words = ["Onyx Leaderboards"] + [c.get("title", c["slug"]) for c in boards] \
        + [f"{pool:,} in Prizes", "Live Standings"]

    art = home_art()
    html = HOME_TEMPLATE.read_text()
    for placeholder, value in (("__NAV__", nav_html(None)),
                               ("__BANNERS__", home_banner_html(boards)),
                               ("__CARDS__", cards),
                               ("__POOL__", f"{pool:,}"),
                               ("__COUNT__", count),
                               ("__UPDATED__", updated_line(when)),
                               ("__SITE__", SITE),
                               ("__ASSETV__", asset_version()),
                               ("__HOST__", site_host()),
                               ("__THEME__", theme_attr()),
                               # The hero's own art, from HOME_ART rather than
                               # a board file: the front door belongs to no
                               # board, so a season has to dress it from here.
                               ("__FIELD_TONE__", str(art.get("field_tone", "purple"))),
                               ("__FALL__", str(art.get("fall", "mark"))),
                               ("__FALL_TONE__", str(art.get("fall_tone", "purple"))),
                               ("__FALL_TONES__", str(art.get("fall_tones", ""))),
                               ("__RAIN__", str(art.get("rain", 2.4))),
                               ("__CREST__", str(art.get("crest", "mark"))),
                               ("__CREST_TONE__", str(art.get("crest_tone", "purple"))),
                               ("__ARTROW__", art_row(
                                   [tuple(s) for s in art.get("row", [])])),
                               ("__OGURL__", SITE),
                               ("__WORDS__", json.dumps(words).replace("<", "\\u003c"))):
        if placeholder not in html:
            raise SystemExit(f"home.html is missing {placeholder}")
        html = html.replace(placeholder, value)
    leftover_check(html, HOME_TEMPLATE.name)
    HOME_OUT.write_text(html)
    print(f"home: wrote {HOME_OUT}: {len(boards)} boards, {pool:,} in total prizes",
          file=sys.stderr)


# --------------------------------------------------------------------------

def parse_iso_eastern(text):
    """Read an ISO timestamp from the stored snapshot and express it Eastern."""
    t = str(text).strip().replace("Z", "+00:00")
    dt = datetime.datetime.fromisoformat(t)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(EASTERN)


def parse_when(text):
    if not text:
        return datetime.datetime.now(EASTERN)
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d %I:%M %p", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(text, fmt).replace(tzinfo=EASTERN)
        except ValueError:
            continue
    raise SystemExit(f"could not read --at {text!r}; use 'YYYY-MM-DD HH:MM' (Eastern)")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the Onyx leaderboard pages.")
    ap.add_argument("--source", choices=("auto", "db", "retool", "json"), default="auto",
                    help="auto: the database if RETOOL_DB_URL is set, else the webhook")
    ap.add_argument("--json-file", type=Path,
                    help="standings JSON, with --source json. \"{board}\" in the "
                         "path is replaced with each board's slug.")
    ap.add_argument("--at", help="timestamp for the hero line, Eastern. Default: now.")
    ap.add_argument("--final", action="store_true",
                    help='say "Final Standings as of" (same as "final": true in the board file)')
    ap.add_argument("--print-sql", choices=("psycopg", "retool", "scheduled"),
                    metavar="FLAVOR",
                    help="print the standings query for each board and exit. "
                         "\"scheduled\" writes the board's dates in as literals, "
                         "which is what the Retool scheduled workflow needs.")
    ap.add_argument("--exclude-key", metavar="USERNAME",
                    help="print the digest to add to \"excluded\" in a board file "
                         "to keep this player out of the standings, and exit")
    ap.add_argument("--board", choices=DEFAULT_BOARDS,
                    help="build one board instead of all of them")
    ap.add_argument("--out", type=Path, default=None,
                    help="write this board somewhere else; skips the homepage "
                         "and leaves the movement state alone")
    args = ap.parse_args(argv)

    if args.exclude_key:
        print(search_key(args.exclude_key))
        print(f'Add that line to "excluded" in the board file. It is a one-way '
              f'digest, so the handle itself never reaches this public repo.',
              file=sys.stderr)
        return 0

    slugs = [args.board] if args.board else list(DEFAULT_BOARDS)

    # --source json is the offline escape hatch, and pointing every board at
    # one file would publish one board's players under another's prize ladder.
    if (args.source == "json" and len(slugs) > 1
            and "{board}" not in str(args.json_file or "")):
        raise SystemExit(
            "--source json is building more than one board, so --json-file must "
            "contain \"{board}\" (for example fixtures/{board}.json). Without it "
            "every board would be fed the same standings. Use --board to build one.")

    if args.print_sql:
        for slug in slugs:
            if len(slugs) > 1:
                print(f"-- ===== {slug} =====")
            print(standings_sql(load_board(slug), args.print_sql))
        return 0

    built, failed = [], []
    for slug in slugs:
        try:
            built.append(build_board(slug, args))
        except (SystemExit, Exception) as why:
            # One board must never take the others down with it. The Gauntlet
            # keeps publishing while the Rumble has no parked row yet, and a
            # bad Rumble ladder cannot freeze the Gauntlet mid-round.
            #
            # Anything at all is caught, not just the deliberate SystemExits:
            # the point is that the other boards' pages stay correct and keep
            # updating, and an unexpected error is exactly the case where that
            # matters most. The board that failed is left as it last was.
            if len(slugs) == 1:
                raise
            # A board whose round has not opened has nothing to publish, so
            # that is normal and must not read as a fault: it would cry wolf on
            # every run until the round starts, and a warning nobody acts on is
            # a warning nobody reads when it matters.
            waiting = not_open_yet(slug)
            print(f"{slug}: {'nothing to publish yet' if waiting else 'NOT published'}: "
                  f"{why!s} ({type(why).__name__})", file=sys.stderr)
            if not waiting:
                failed.append(slug)
            if args.out is None:
                try:
                    placeholder_board(load_board(slug))
                except Exception as oops:          # noqa: BLE001
                    print(f"{slug}: no pre-round page either: {oops}", file=sys.stderr)

    if not built:
        raise SystemExit("no board could be built; leaving every page as it stands.")

    if args.out is None:
        # Both of these are conveniences built on top of boards that have
        # already been written, so neither may take the site down: a signpost
        # that cannot be drawn and a freshness file that cannot be written are
        # both better than a publish that fails.
        try:
            write_latest(built)
        except Exception as why:
            print(f"latest: NOT written: {why}", file=sys.stderr)
        try:
            write_app_files()
        except Exception as why:
            # Its own guard, like the two around it: a manifest that cannot be
            # written must not take the boards down with it.
            print(f"app files: NOT written: {why}", file=sys.stderr)
        if HOME_TEMPLATE.exists():
            try:
                write_home(built)
            except Exception as why:
                print(f"home: NOT rewritten: {why}", file=sys.stderr)

    if failed:
        # Loud, but not a failed run: the boards that did build are published
        # and must not be rolled back because another one could not be.
        print(f"::warning::built {len(built)}, could not build "
              f"{', '.join(failed)}", file=sys.stderr)
    return 0


def not_open_yet(slug):
    """True when this board's round starts in the future, so having no
    standings is expected rather than broken."""
    try:
        start = datetime.date.fromisoformat(load_board(slug)["start_date"])
    except Exception:                              # noqa: BLE001
        return False
    return datetime.datetime.now(EASTERN).date() < start


def build_board(slug, args):
    """Fetch, rank and write one board. Returns what the homepage needs."""
    cfg = load_board(slug)
    if args.final:
        cfg["final"] = True
    out = args.out or board_out(cfg)

    if args.source == "json":
        if not args.json_file:
            raise SystemExit("--source json needs --json-file")
        # "{board}" in the path lets one run feed every board from its own
        # file, which is how both boards get tested together offline.
        path = Path(str(args.json_file).replace("{board}", slug))
        payload = json.loads(path.read_text())
        capture_as_of(cfg, payload)
        names = usernames(unwrap(payload))
    elif args.source == "retool":
        names = from_retool(cfg)
    else:
        # Prefer the database: it costs no Retool workflow run and it is the
        # only source that can check the round window. Anything that stops it
        # working falls through to the webhook rather than failing the
        # publish, because a page that updates and costs a run beats a page
        # that does not update. --source db refuses to fall back, for testing.
        try:
            names = from_retool_db(cfg)
        except Skip as why:
            if args.source == "db":
                raise SystemExit(f"--source db: {why}")
            print(f"{slug}: database read skipped ({why}); falling back to the webhook",
                  file=sys.stderr)
            names = from_retool(cfg)

    print(f"{slug}: {len(names)} rows from {args.source}", file=sys.stderr)
    names, dropped = drop_excluded(names, cfg)
    if dropped:
        # Named, not counted silently: an exclusion moves everyone below it up
        # a place and changes who is paid, so it belongs in the run log.
        print(f"{slug}: excluded {dropped} named "
              f"{'player' if dropped == 1 else 'players'}", file=sys.stderr)
    report(names)
    if not names:
        raise SystemExit("no usable standings; aborting before write so the live page stands.")

    # Explicit --at wins; otherwise use when the data was gathered; otherwise now.
    if args.at:
        when = parse_when(args.at)
    elif cfg.get("_data_as_of"):
        when = parse_iso_eastern(cfg["_data_as_of"])
        age = datetime.datetime.now(EASTERN) - when
        print(f"{slug}: standings gathered {when:%Y-%m-%d %H:%M %Z}, "
              f"{int(age.total_seconds() // 60)} minutes old", file=sys.stderr)
        if age > datetime.timedelta(hours=12):
            raise SystemExit(
                f"the parked standings are {age} old, which means the Retool "
                "schedule has stopped refreshing them. Refusing to publish a "
                "stale snapshot as though it were current."
            )
    else:
        when = parse_when(None)

    statefile = board_state(cfg)
    state = load_previous(statefile)
    data_as_of = cfg.get("_data_as_of") or when.isoformat()
    already_stored = data_as_of in [h["as_of"] for h in state["history"]]

    # The baseline depends only on the snapshot being published and the stored
    # history, never on how many times this has run, so republishing the same
    # standings shows the same arrows rather than flattening them.
    baseline = pick_baseline(state["history"], data_as_of)
    deltas = movement(names, baseline)
    html, rows = render(names, cfg, when, deltas)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)

    # Only record once the page is written, so an aborted build cannot swallow
    # a round of movement.
    if out == board_out(cfg) and not already_stored:
        save_previous(names, when, data_as_of, state, statefile)

    if baseline:
        age = parse_snapshot(data_as_of) - parse_snapshot(baseline["as_of"])
        hours = age.total_seconds() / 3600
        short = hours + 0.05 < MOVE_WINDOW_HOURS
        print(f"{slug}: movement measured over {hours:.1f}h"
              + (f" (still filling the {MOVE_WINDOW_HOURS}h window)" if short else ""),
              file=sys.stderr)
    else:
        print(f"{slug}: no history yet; every player reads New", file=sys.stderr)

    moved = [d for d in deltas if d]
    print(f"{slug}: movement: {sum(1 for d in deltas if d is None)} new, "
          f"{sum(1 for d in moved if d > 0)} up, {sum(1 for d in moved if d < 0)} down, "
          f"{sum(1 for d in deltas if d == 0)} unchanged", file=sys.stderr)
    paid = sum(1 for r in rows if r["p"] > 0)
    print(f"{slug}: wrote {out}: {len(rows)} players, {paid} paid places, "
          f"{sum(r['p'] for r in rows):,} awarded", file=sys.stderr)
    return {"cfg": cfg, "rows": rows, "when": when, "paid": paid}


if __name__ == "__main__":
    sys.exit(main())
