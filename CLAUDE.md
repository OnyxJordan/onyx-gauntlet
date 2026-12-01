# CLAUDE.md: Mini Games Gauntlet leaderboard

Onboards a fresh session onto the **Onyx Odds Mini Games Gauntlet** public
leaderboard, built for Jordan (GitHub `OnyxJordan`, jordan@onyxodds.com). Read
all of it before touching anything. Most of what follows was learned by getting
it wrong first.

This repo is standalone. It has no relationship to `OnyxJordan/Onyx-BB` (the
fantasy best-ball product) beyond having briefly lived inside it; that copy was
deleted in Onyx-BB#3 precisely so there is one source of truth. Do not put
leaderboard code back there.

## State verified 2026-11-30

The site is **three pages**, and `build.py` builds all of them in one run.

| URL | What | Source row |
|---|---|---|
| `/` | homepage, one card per board | n/a, built from the boards |
| `/gauntlet/` | Mini Games Gauntlet, Dec 1 to 7 (Mon), 10,000 across 20 (Jordan 12/1) | `gauntlet_standings` id 1 |
| `/rumble/` | Rips Rumble, Dec 1 to 7 (Mon), 5,000 across 20, half of last round (Jordan 12/1) | `gauntlet_standings` id 2 |

- **The Thanksgiving theme is gone.** Jordan, 2026-11-30: "make the branding
  fully back to Onyx type branding and I want the tailing leaves to turn into
  Onyx O's". `site.css` now carries the real tokens read off onyxodds.com's
  `:root`, and the shape that falls past every hero is the Onyx mark. The
  harvest build is in git before this date, and the purple build that preceded
  it is tagged `round-2026-11-12_purple`.
- **A new round needs its dates changed in two places**, here and in Retool.
  `boards/gauntlet.json` carries Dec 1 to 7; the `gauntlet-refresh` workflow
  parks the standings with its own literal dates, and the build refuses to
  publish when the two disagree rather than shipping one round's numbers under
  another's ladder. See section 4.
- **The Rumble runs again Dec 1 to 7**, 5,000 across 20 (Jordan 12/1: "all
  prizes should be 50% of what they were the week before", so the Gauntlet is
  10,000 and the Rumble 5,000). Its dates also live in step 2b of the
  `gauntlet-refresh` workflow in Retool (`retool/rips-rumble.md`). Until that is
  changed to Dec 1 to 7 the build refuses to publish the Rumble and its page
  stays as the Nov 26 to 27 final; the Gauntlet is unaffected.
- Still open from before: `"ThirdPartyBet"` has no `createdAt` index, and
  Retool Database offers no external connection string on this account, so the
  standings come over the webhook rather than straight from the database.

## 1. The product in one paragraph

A public, read-only standings page for a recurring sweepstakes contest on Onyx
Mini Games. Players are ranked by **handle** over a date window, top 20 win a
share of a 10,000 Bonus Onyx Cash pool, and the page shows masked handles with
prizes. It is a single self-contained HTML file: no build step, no framework,
no runtime API calls, all data inlined.

## 2. The thing that is easy to miss

**The dashboard already builds this page.** The Minigames Live Dashboard
(Retool app `e068a374-6c26-11f1-8422-77b4193c4333`, published at
https://retoolonyx--minigames-live-dashboard.retool.app/) has an **Export HTML**
button in `frontend/components/minigames/LeaderboardTable.tsx`, and its
`buildHtml()` produces exactly this page.

That is the primary publishing path, and it needs no code here at all. See
`SETUP.md`, "You can publish today". `build.py` exists to do the same thing on a
schedule, not to replace it.

Consequences:

- `template.html` was **derived from real dashboard output**, not hand written,
  so rendered pages match the export structurally. Keep it that way.
- `mask()` in `build.py` mirrors `maskUsername()` in the dashboard's
  `frontend/utils/format.ts`. The board file's ladder mirrors `PRIZE_TABLE` in the
  same file. Both pairs must change together or the two paths disagree.

## 3. Privacy rule, load bearing

**Only masked handles and prizes may reach the page.** The data array is
`[{"r":1,"u":"j******kt","p":2500}, ...]`. The page source is public, so a real
username in it is a published username.

An earlier draft of this pipeline shipped real usernames and masked them in the
browser. That was a regression against what the dashboard already did. `render()`
in `build.py` has a guard that refuses to write the file if an unmasked handle
reaches the data; it is tested by breaking `mask()` on purpose. Do not remove it.

**Search by real username works without breaking that.** Players could not find
themselves, because typing a whole handle cannot match the mask it is shown as.
So each row also carries `k`, a salted sha256 of the lowercased handle
(`search_key()` in `build.py`, `SEARCH_SALT` shared with `digest()` in
`template.html` — change one and search silently stops working). The page hashes
what is typed and compares. An exact match wins outright and shows that one row;
otherwise it falls back to substring matching against masked handles.
When the typed name has been hashed and matches no row, the count line says
"No player named ... on this round's board yet" above the could-be list (Jordan
2026-11-20: a full username that had not played this round looked like search
returning the wrong people).

Be honest about what that costs: a digest is not a secret. Someone holding a
list of usernames can hash it and learn which of those names are on the board.
The mask already gives the first letter, the last two and the length, so this
turns a likely guess into a confirmed one. The list still cannot be read off the
page. Jordan asked for the search on 2026-11-14 knowing the page is public; if
the trade is ever unwanted, drop `"k"` from the rows in `render()` and search
degrades to masked handles only.

## 4. File map

| Path | What it is |
|---|---|
| `index.html` | The published homepage. Generated. |
| `<slug>/index.html` | A published board page. Generated. |
| `home.html` | Homepage template |
| `template.html` | Board-page template, with `__DATA__`, `__TITLE__`, `__NAV__` and the rest |
| `site.css` | Everything the three pages share: tokens, header, tabs, hero, footer. **The theme lives here** |
| `onyx.js` | The raster art engine: turkeys, leaves, cards, the cascade that follows the pointer |
| `tools/shape-grid.js` | Prints a shape as the ~13 cell grid it actually becomes. **Use it before judging any new shape**: three passes of card art looked right at 56 pixels and arrived as a blob |
| `build.py` | Fetch, rank, mask, render every board plus the homepage. Standard library only |
| `boards/<slug>.json` | One board: dates, ladder, copy, which snapshot row to read. **Adding a board is adding a file** |
| `sql/<slug>.sql` | That board's ranking rule. One source of truth, shared with Retool via `--print-sql` |
| `state/<slug>.json` | That board's previous ranks, as digests, for the Move column |
| `.github/workflows/publish.yml` | The only workflow: build every board, commit, and GitHub's own builder deploys |
| `retool/rips-rumble.md` | The Retool edits the Rumble needs |
| `SETUP.md` | How the automation is wired, step by step |
| `README.md` | Operating guide |

To add a board: write `boards/<slug>.json` and `sql/<slug>.sql`, add the slug to
`DEFAULT_BOARDS` in `build.py`, and park its standings in a new row of
`gauntlet_standings`. Nothing else changes, and it costs no extra Retool runs.

## 5. The ranking rule

`sql/gauntlet.sql`, copied from the dashboard's
`/backend/minigames/leaderboard.ts` so the two cannot drift:

- Rank order is **handle descending**, rounds descending as the tiebreak. The
  page never renumbers; rank is the query's row order.
- **SWEEP balances only.**
- **Internal users excluded**: flagged internal, or an `@onyxodds.com` email.
- **Affiliates are included.** Jordan excluded them on 2026-09-23 and reversed
  it on 2026-11-14: some affiliates promote the leaderboard, so removing the
  whole group was wrong. `exclude_affiliates` stays false. Individuals are
  removed one at a time via `excluded` in the board file, which holds digests
  rather than usernames because the repo is public; generate one with
  `build.py --exclude-key`. An exclusion moves everyone below it up a place,
  so it changes who is paid.
- Dates inclusive, Eastern.

`build.py --print-sql retool` regenerates it with Retool bindings. Always
generate; never retype.

## 6. Database facts worth not rediscovering

- **`analytics-reader` is not a replica.** `pg_is_in_recovery()` is false. It is
  the production primary, reached as `postgres-readonly`. Treat query cost as
  production load.
- **`"ThirdPartyBet"` has no index leading with `createdAt`.** 37M rows, 38 GB,
  so the standings query full-scans it. `EXPLAIN` cost about 3.46 million.
- **Neither Retool resource can create that index.** The table is owned by
  `svc_migrator`; `analytics-reader` is `postgres-readonly` and
  `appDatabaseWrite` is `retool_user`, a superuser of nothing and a member of no
  roles. It needs an infra credential. Full detail in `SETUP.md` stage 1.
- The query is heavy enough to exceed short client timeouts. Retool's own
  runtime is fine with a raised block timeout.

## 6b. Look and feel

The page follows the Onyx design system from `OnyxJordan/onyx-baseball-fix`
(`onyx.css`), so the Gauntlet matches the rest of Onyx. Type and structure never
change between rounds: Archivo at 125% width for the extended uppercase display,
Geist Mono for labels, Doto for raster numerals, the mint-free sticky header,
marquee, diamond-marked eyebrow, bracket buttons and raster art.

**Only the palette changes for a seasonal round.** Every colour is a token on
`:root`, including the channel forms `--ox-accent-rgb`, `--ox-black-rgb` and
`--ox-stroke-rgb` that the row tints and sticky header use. Those channel
tokens exist because the first Thanksgiving pass missed three `rgba(176,56,249)`
literals and left purple podium rows under an orange theme.

| Round | Accent | Tag to restore it |
|---|---|---|
| Nov 12 to 18, the house look | `--ox-purple:#b038f9` | `round-2026-11-12_purple` |
| Nov 20 to 27, Thanksgiving | `--ox-purple:#ff8a3d` harvest orange, `--ox-lilac:#ffc46b` amber, warmed greys | `git log -S` before 2026-12-01 |
| Dec 1 to 7, the house look | the real onyxodds.com tokens, read off the live site's `:root` rather than eyeballed | current |

Restore an earlier look with
`git checkout <tag> -- site.css template.html onyx.js`, which leaves the board files and the
standings alone.

Up/down/flat colours keep the meaning they have on `picks.html`, whatever the
palette: green up, red down, muted flat, accent for New.

### The art engine

`onyx.js` is copied from the baseball repo but **this copy has diverged**, and
the extras must survive any resync:

- Tones `amber`, `ember`, `cranberry`, `wheat` beside the house purple set.
  Unused since Dec 1 but kept, because a seasonal round only needs the tokens
  back.
- Shapes `mark` and `wordmark` (the two real Onyx logos, paths identical to the
  `logo-mark` and `word-mark` SVGs the live site serves), `cardBall` and
  `cardSport`, and the seasonal `turkey`, `leaf`, `acorn`, `pumpkin`, `wheat`,
  all drawn with ordinary canvas calls in the unit box `ball()` sets up, the
  same way the ball sports are drawn, so they rasterise into the character ramp
  like everything else.
  **`wordmark` does not survive the raster below about 40 cells** and lands as a
  block of characters. Use `mark` anywhere small: the art row, the crests, the
  falling particles.
- **Falling shapes.** `data-ox-fall` on a canvas makes the pointer shed shapes
  that are thrown along the swipe, drift down, sway and fade, and that the
  pointer shoves aside and drags around itself so the cascade parts rather than
  being passed through. `data-ox-rain` adds some per second on their own, for a
  page nobody is touching. They keep falling after the pointer goes, so `tick()`
  treats a canvas with any in the air as hot and gives it the full frame
  clock instead of the idle 20fps. Capped at 46, spawned every 26ms (twice on a
  fast drag), and off entirely under `prefers-reduced-motion`.

  Four things here were each a failed attempt first, so do not undo them:

  - **They sample the real silhouette**, rasterised once per shape into the
    `fallMask` cache and read back per particle with that particle's rotation
    and size. A five-lobed radial blob was tried for the leaf and never read as
    a leaf at any size; the same approach is what makes the Onyx mark legible at
    13 cells.
  - **A made object does not tumble.** `this.flat` (every shape in the list a
    card or a logo) keeps the face to the viewer, rocks instead of turning,
    falls at a steady rate and draws solid. A card or a logo turning end over
    end reads as a bug. `this.portrait` (cards only) is the separate question of
    width: the mark is drawn to fill its square, so narrowing it squashes the
    logo.
  - **They have their own canvas** (`.hero-fall`, `data-ox-art="none"`, which
    draws nothing). Sharing the textured canvas meant the opacity that quietened
    the background texture dimmed them to the same 13%.
  - **`data-ox-lens="0"`** switches off the pointer bulge and ripple for a
    canvas. With the lens left on, the leaves looked like debris on water rather
    than a cascade. The lens stays on everywhere else.

## 6d. How the page actually gets deployed

**Pages serves this repo from the `main` branch.** GitHub's own "pages build
and deployment" workflow (event `dynamic`, not a file in this repo) runs on
every push, including the ones the publish job makes with `GITHUB_TOKEN`. So
committing `index.html` is the whole publish; there is no deploy step and
there must not be one.

Adding `actions/deploy-pages` puts a second deployer against GitHub's, and the
loser fails with `No artifacts named "github-pages" were found for this
workflow run`. That reddened three runs on 2026-11-20, and two more earlier in
the week that were wrongly written off as flakes. `pages.yml` was deleted the
same day for the same reason.

If the page ever needs to be built rather than served as-is, switch Pages to
the Actions source in Settings **and** add the deploy steps back in the same
change, never one without the other.

## 6e. Retool workflow runs are a budget

The org has **5,000 workflow runs a month**, shared with every other Retool
workflow (the CRM ones included). The Gauntlet spends them in three places,
and two of them are easy to forget:

| What | Runs |
|---|---|
| `gauntlet-refresh`, hourly | 24/day |
| `gauntlet-standings`, the webhook | only when the database read fails |

**A publish used to cost a Retool run**, because `build.py` read the standings
through the webhook. At `*/15` that was about 4,300 runs a month for the
Gauntlet alone; the org hit 100% on 2026-11-21 and the board stopped
refreshing mid-round.

Two things fixed it, and both must stay. The backstop cron is four a day and
must not go back to `*/15`. And `build.py` now reads the parked row straight
out of `retool_db` over Postgres (`RETOOL_DB_URL`, SETUP stage 6), which is a
database query rather than a workflow run. The webhook is still there and the
build falls back to it by itself, so a database problem costs a run instead of
a publish.

The database path is also the only one that can see the window the standings
were computed over, and it refuses to publish when that disagrees with
the board file. Keep that check: it is the guard against last round's numbers
appearing under this round's dates and prize ladder.

## 7. Gotchas

- **The affiliate toggle on the dashboard defaults to All.** A hand export made
  without switching it to Exclude publishes standings that pay the wrong people.
  The automated path is unaffected.
- **Do not use the dashboard's "Last 7 days" preset for a round.** It is
  backward looking and slides daily. Use Custom, matching the board file.
- **`pool` in a board file is a checksum.** If the ladder does not sum to it the
  build aborts. That is intended; it catches the typo that pays the wrong total.
- **A finished round must be marked final.** `"final": true` switches the hero
  line to "Final Standings as of". The previous page sat frozen for two months
  saying "Updated as of September 15", telling players it was current.
- **`<` is escaped to `<` in the data array**, same as the dashboard does,
  so no handle can close the script tag.
- **Masking is not cleaning.** Spaces in handles, signup fallback ids and
  duplicates are reported by `build.py` but not rewritten, because masking hides
  most of what used to matter. Flag them upstream rather than editing here.

## 8. House style (from Jordan, applies across Onyx work)

- **Sweepstakes copy:** never use `$`; spell amounts out. Never use "cash"
  alone; the branded term is **"Bonus Onyx Cash"**. Footer: "No purchase
  necessary. 18+. Terms apply." The page complies already, printing `2,500`
  with no symbol.
- **No em dashes in anything Jordan reads.** That includes docs and commit
  messages in this repo.
- **Never invent data.** Fields that cannot be sourced are null.
- **Never put model identifiers in commits, PRs, code, or comments.** End
  commits with the attribution lines the session's system reminder specifies.
- Jordan states problems tersely and works from the live artifact. Root-cause
  rather than patch the symptom, verify before claiming, and lead summaries with
  what changed.

## 9. Open items

- `SETUP.md` stages 1 to 4 are all outstanding. Stage 1, the index, gates the
  rest.
- Custom domain. `onyxjordan.github.io/onyx-gauntlet` works, but pointing
  something like `gauntlet.onyxodds.com` at it is one CNAME and avoids ever
  being locked to a host again.
- The prize ladder is duplicated between here and the dashboard's `format.ts`.
  Worth collapsing to one source if a round ever changes structure.
