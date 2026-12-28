#!/usr/bin/env python3
"""
Render og.png and icon.png from build.py's THEME.

These two files are the only brand surface on this site that a browser does
not re-colour from a stylesheet. og.png is what Slack, iMessage and every
other unfurler shows when somebody posts a board link; icon.png is the
favicon and the icon a phone keeps when the page is saved to a home screen.
Both used to be hand-made PNGs committed once, which meant that after the
site went Christmas they were the two things still arriving in Onyx purple,
and the link preview is seen by more people than the page it points at.

So they are generated now, from the same THEME constant the pages read:

    python3 make_cards.py            # both, for the theme in force
    python3 make_cards.py --check    # re-render to a temp dir and diff

Run it after changing THEME and commit whatever changes, exactly as you would
after changing any other generated file. Needs playwright-core and the
Chromium already on disk; it is a developer tool and nothing in the publish
workflow calls it, because the cards change about twice a year.
"""
import argparse
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from build import THEME  # noqa: E402  the single source of the season

MARK = ("m39.041 109.178 18.493 9.863-33.972 17.945L0 124.384v-84.11l39.041-20.411z"
        "m21.918-81.37-18.493-9.863L76.438 0 100 12.603v84.246L60.959 117.26z")
WORD = ("M28.344 0C4.264 0 0 4.076 0 23.472S4.263 46.85 28.344 46.85s28.25-4.03 28.25-23.378C56.595 4.122 52.426 0 28"
        ".345 0m12.134 25.018c0 8.948-2.108 11.01-10.447 11.01h-3.326c-8.433 0-10.495-2.015-10.495-11.01v-3.139c0-8.9"
        "95 2.061-11.057 10.494-11.057h3.327c8.34 0 10.447 2.062 10.447 11.057zM217.667 45.866l-16.852-23.094L216.776"
        ".984h-18.459l-7.616 13.618L183.232.984h-34.294l-8.425 15.88-9.097-15.88h-31.39v30.332L84.378.983h-23.19v44.8"
        "82h14.57V13.741l16.678 32.125h22.067V2.633l17.475 26.742v16.491h16.023V29.61l17.045-26.911 14.796 20.168-16."
        "803 23h19.115l7.97-14.196 8.053 14.196z")

# Per theme: the mark's colour, the strapline's colour, the hairline rule, and
# whether the card gets a dusting of snow. Keys match site.css's palettes.
SKINS = {
    "": {"mark": "#b038f9", "line": "#b038f9", "strap": "#b038f9",
         "bg": "#0c0c0c", "grid": "rgba(176,56,249,.055)", "snow": False},
    "christmas": {"mark": "#ff3b4e", "line": "#f5c451", "strap": "#f5c451",
                  "bg": "#0c0c0c", "grid": "rgba(255,59,78,.06)", "snow": True},
    # New Year keeps the house purple mark and takes gold for the rule and the
    # strapline, the same places gold goes on the pages themselves.
    "newyear": {"mark": "#b038f9", "line": "#f5c451", "strap": "#f5c451",
                "bg": "#0c0c0c", "grid": "rgba(176,56,249,.06)",
                "snow": False, "bursts": True},
}


def skin():
    return SKINS.get(THEME) or SKINS[""]


def flakes():
    """A scatter of snow for the card. Fixed positions, not random: the file
    is committed, and a card that differs on every run makes every rebuild
    look like a change."""
    pts = [(78, 92, 15, .55), (232, 476, 11, .4), (402, 128, 9, .45),
           (560, 545, 13, .35), (690, 70, 10, .5), (905, 455, 16, .45),
           (1062, 150, 12, .5), (1140, 350, 9, .35), (168, 300, 8, .3),
           (980, 585, 10, .3), (330, 590, 9, .28), (1190, 540, 11, .3)]
    out = []
    for x, y, r, a in pts:
        # Full diameters, not spokes from the centre: three lines through the
        # middle at 60 degrees give the six points a flake needs. Three spokes
        # from the centre give a Y, which at this size reads as a stray glyph.
        arms = "".join(
            f'<line x1="0" y1="-{r}" x2="0" y2="{r}" transform="rotate({d})"/>'
            for d in (0, 60, 120))
        out.append(f'<g transform="translate({x},{y})" stroke="#dfeeff" '
                   f'stroke-width="2" stroke-linecap="round" opacity="{a}">{arms}</g>')
    return "".join(out)


def bursts():
    """Fireworks for the New Year card. Same contract as flakes(): fixed
    positions, because the file is committed and a card that differs on every
    run makes every rebuild look like a change. Drawn as arms from a gap at
    the centre, matching the shape the pages fall."""
    pts = [(150, 120, 46, .5, "#d795ff"), (1050, 150, 54, .45, "#f5c451"),
           (320, 520, 34, .32, "#f5c451"), (905, 500, 40, .34, "#d795ff"),
           (640, 86, 26, .28, "#cfd4e0"), (1140, 400, 30, .3, "#d795ff"),
           (210, 330, 22, .24, "#cfd4e0"), (980, 300, 24, .26, "#f5c451")]
    out = []
    for x, y, r, a, col in pts:
        arms = []
        for i in range(12):
            import math
            ang = math.pi * i / 6
            inner, outer = r * .24, r * (.7 if i % 2 else .95)
            arms.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (
                math.cos(ang) * inner, math.sin(ang) * inner,
                math.cos(ang) * outer, math.sin(ang) * outer))
        out.append('<g transform="translate(%d,%d)" stroke="%s" stroke-width="2" '
                   'stroke-linecap="round" opacity="%s">%s'
                   '<circle cx="0" cy="0" r="%.1f" fill="%s" stroke="none"/></g>'
                   % (x, y, col, a, "".join(arms), r * .1, col))
    return "".join(out)


def og_svg():
    s = skin()
    snow = flakes() if s["snow"] else (bursts() if s.get("bursts") else "")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">
  <rect width="1200" height="630" fill="{s['bg']}"/>
  <g stroke="{s['grid']}" stroke-width="1">
    {"".join(f'<line x1="{x}" y1="0" x2="{x}" y2="630"/>' for x in range(0, 1201, 60))}
    {"".join(f'<line x1="0" y1="{y}" x2="1200" y2="{y}"/>' for y in range(0, 631, 60))}
  </g>
  {snow}
  <g transform="translate(345,163) scale(1.21)"><path d="{MARK}" fill="{s['mark']}"/></g>
  <g transform="translate(510,197) scale(1.59)"><path d="{WORD}" fill="#fcfcfc"/></g>
  <g stroke="{s['line']}" stroke-width="1" opacity=".75">
    <line x1="322" y1="381" x2="878" y2="381"/>
  </g>
  <circle cx="320" cy="381" r="3.5" fill="{s['line']}"/>
  <circle cx="880" cy="381" r="3.5" fill="{s['line']}"/>
  <text x="600" y="463" text-anchor="middle" fill="{s['strap']}"
        font-family="Geist Mono, ui-monospace, monospace" font-size="31"
        letter-spacing="9" font-weight="500">LIVE LEADERBOARDS</text>
</svg>"""


# The icon is drawn once at 512 and scaled, so every size is the same artwork
# and a phone never gets a differently-proportioned mark at a different size.
#
# The mark sits inside the maskable safe zone as drawn, which is why the same
# file can be offered as both "any" and "maskable": Android masks a maskable
# icon down to, at worst, a circle of 80% of the icon's width, and the mark's
# half-diagonal here is 178px against that circle's 205px radius. Moving the
# mark or scaling it up past about 2.5 would break that, and the corners of
# the mark would start being shaved off on some Android launchers.
ICONS = (("icon", 512),             # manifest "any" + maskable, favicon
         ("icon-192", 192),         # manifest, the size Android actually uses
         ("apple-touch-icon", 180))  # what iOS keeps on the home screen


def icon_svg(size=512):
    s = skin()
    k = size / 512
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">
  <rect width="{size}" height="{size}" fill="{s['bg']}"/>
  <g transform="scale({k})">
    <g transform="translate(146,104) scale(2.2)"><path d="{MARK}" fill="{s['mark']}"/></g>
  </g>
</svg>"""


def render(out_dir):
    """SVG -> PNG through the Chromium already on this machine."""
    out_dir = pathlib.Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    work = pathlib.Path(tempfile.mkdtemp())
    (work / "og.svg").write_text(og_svg())
    for name, size in ICONS:
        (work / f"{name}.svg").write_text(icon_svg(size))
    shots = json.dumps([["og", 1200, 630]]
                       + [[name, size, size] for name, size in ICONS])
    script = work / "shot.js"
    script.write_text("""
const { chromium } = require('playwright');
(async () => {
  const [dir, out] = process.argv.slice(2);
  const b = await chromium.launch({ args: ['--no-sandbox'] });
  for (const [name, w, h] of SHOTS) {
    const p = await b.newPage({ viewport: { width: w, height: h } });
    await p.goto('file://' + dir + '/' + name + '.svg', { waitUntil: 'networkidle' });
    await p.screenshot({ path: out + '/' + name + '.png', omitBackground: false });
    await p.close();
  }
  await b.close();
})();
""".replace("SHOTS", shots))
    subprocess.run(["node", str(script), str(work), str(out_dir)],
                   check=True, cwd=ROOT)
    shutil.rmtree(work, ignore_errors=True)
    return [out_dir / "og.png"] + [out_dir / f"{n}.png" for n, _ in ICONS]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true",
                    help="render to a temp dir and report whether the committed "
                         "files match, instead of overwriting them")
    args = ap.parse_args()
    where = pathlib.Path(tempfile.mkdtemp()) if args.check else ROOT
    made = render(where)
    label = THEME or "house onyx"
    if args.check:
        bad = [p.name for p in made
               if not (ROOT / p.name).exists()
               or (ROOT / p.name).read_bytes() != p.read_bytes()]
        shutil.rmtree(where, ignore_errors=True)
        print(f"{label}: " + ("up to date" if not bad
                              else "stale, re-run without --check: " + ", ".join(bad)))
        return 1 if bad else 0
    for p in made:
        print(f"{label}: wrote {p.name} ({p.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
