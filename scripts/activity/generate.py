"""Draw assets/readme/activity.svg from live GitHub data.

Runs daily from .github/workflows/activity.yml with the built-in GITHUB_TOKEN.
Set ACTIVITY_DATA to a saved API response to draw without calling GitHub.
"""
import base64
import json
import os
import sys
import urllib.request
from collections import Counter
from datetime import date
from html import escape
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

HERE = Path(__file__).parent
OUT = HERE.parents[1] / "assets/readme/activity.svg"
USER = os.environ.get("ACTIVITY_USER", "ScriptKittenss")
CREAM, INK, TEAL, YELLOW, RED, PALE = "#f1e2b6", "#15181c", "#2f9db4", "#ecbd12", "#c33d2e", "#fff6dc"
W, GAP, DAYS = 800, 6, 90
MARKUP = {"HTML", "CSS", "SCSS"}  # page markup outweighs real code by file size

QUERY = """query($u:String!){user(login:$u){
  followers{totalCount}
  pullRequests(states:MERGED,first:100){totalCount nodes{repository{owner{login}}}}
  contributionsCollection{contributionCalendar{weeks{contributionDays{date contributionCount}}}
    commitContributionsByRepository(maxRepositories:100){repository{nameWithOwner}
      contributions(first:100,orderBy:{field:OCCURRED_AT,direction:DESC}){nodes{occurredAt commitCount}}}}
  repositories(first:100,ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC){nodes{name
    languages(first:20,orderBy:{field:SIZE,direction:DESC}){edges{size node{name}}}}}
}}"""


def fetch():
    if os.environ.get("ACTIVITY_DATA"):
        reply = json.loads(Path(os.environ["ACTIVITY_DATA"]).read_text())
    else:
        request = urllib.request.Request(
            "https://api.github.com/graphql",
            json.dumps({"query": QUERY, "variables": {"u": USER}}).encode(),
            {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "User-Agent": USER},
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            reply = json.load(response)
    if reply.get("errors") or not reply.get("data", {}).get("user"):
        sys.exit(f"GitHub API error: {reply.get('errors')}")
    return reply["data"]["user"]


class Font:
    def __init__(self, name):
        font = TTFont(HERE / f"{name}.ttf")
        self.glyphs, self.cmap, self.upem = font.getGlyphSet(), font.getBestCmap(), font["head"].unitsPerEm

    def draw(self, text, x, y, size, fill, anchor="start"):
        """Text as outlines, so it looks the same on every device."""
        scale = size / self.upem
        names = [self.cmap.get(ord(c), self.cmap[ord("?")]) for c in text]
        width = sum(self.glyphs[n].width for n in names) * scale
        x -= {"start": 0, "middle": width / 2, "end": width}[anchor]
        pen = SVGPathPen(self.glyphs, lambda v: f"{v:.1f}".rstrip("0").rstrip("."))
        for name in names:
            self.glyphs[name].draw(TransformPen(pen, (scale, 0, 0, -scale, x, y)))
            x += self.glyphs[name].width * scale
        return f'<path fill="{fill}" d="{pen.getCommands()}"/>'


def day_label(day):
    return f"{day:%b} {day.day}"


def panel(x, y, w, h, fill):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"/><rect x="{x}" y="{y}" width="{w}" height="{h}" fill="url(#grain)"/>'


def main():
    user = fetch()
    contributions = user["contributionsCollection"]
    # Commits here are mostly automatic (counter, graphs), so they are left out.
    automatic, worked_on = Counter(), 0
    for repo in contributions["commitContributionsByRepository"]:
        if repo["repository"]["nameWithOwner"].lower() == f"{USER}/{USER}".lower():
            for item in repo["contributions"]["nodes"]:
                automatic[item["occurredAt"][:10]] += item["commitCount"]
        else:
            worked_on += 1
    days = [
        (date.fromisoformat(d["date"]), max(0, d["contributionCount"] - automatic[d["date"]]))
        for w in contributions["contributionCalendar"]["weeks"]
        for d in w["contributionDays"]
    ]
    big, small, art = Font("display"), Font("text"), []

    merged = user["pullRequests"]["totalCount"]
    outside = sum(n["repository"]["owner"]["login"].lower() != USER.lower() for n in user["pullRequests"]["nodes"])
    total = f"{sum(c for _, c in days):,}"

    # Merged pull requests, then a bar for each recent day
    height = 300
    recent, best = days[-DAYS:], max(days, key=lambda d: d[1])
    art.append(panel(0, 0, W, height, CREAM))
    art.append(big.draw(f"{merged:,} pull request{'s' * (merged != 1)}", 30, 66, 36, INK))
    art.append(small.draw("merged, " + (f"{outside} of them in other people's projects" if outside else "in my own projects"), 32, 96, 19, INK))
    art.append(small.draw(f"Contributions per day, last {DAYS} days", W - 30, 50, 16, RED, "end"))
    art.append(small.draw(f"Updated {day_label(days[-1][0])}, {days[-1][0].year}", W - 30, 73, 14, INK, "end"))
    art.append(small.draw("Not counting this profile repo", W - 30, 94, 14, INK, "end"))
    left, right, base, room = 62, W - 30, height - 42, 112
    top = max(c for _, c in recent) or 1
    step = next(s for m in (1, 10, 100, 1000) for s in (m, 2 * m, 5 * m) if top / s <= 3)
    for value in range(0, top + 1, step):
        y = base - value / top * room
        art.append(f'<path d="M{left} {y:.1f}H{right}" stroke="{INK}" stroke-width="{2 if not value else 1}" opacity="{1 if not value else .18}"/>')
        art.append(small.draw(str(value), left - 10, y + 5, 14, INK, "end"))
    slot = (right - left) / len(recent)
    for i, (day, count) in enumerate(recent):
        x = left + i * slot
        if count:
            tall = max(2, count / top * room)
            art.append(f'<rect x="{x + 1:.1f}" y="{base - tall:.1f}" width="{slot - 2:.1f}" height="{tall:.1f}" fill="{RED if (day, count) == best else TEAL}"/>')
        if day.day == 1:
            art.append(small.draw(f"{day:%b}", x, base + 24, 15, INK))

    # Headline numbers
    y, h, w = height + GAP, 112, (W - 3 * GAP) / 4
    tiles = [
        (total, "contributions, 1 year", TEAL, PALE),
        (f"{best[1]}", f"best day, {day_label(best[0])}", RED, PALE),
        (f"{worked_on}", "public repos worked on", YELLOW, INK),
        (f"{user['followers']['totalCount']:,}", "followers", INK, PALE),
    ]
    for i, (value, label, fill, colour) in enumerate(tiles):
        x = i * (w + GAP)
        art += [panel(round(x, 2), y, round(w, 2), h, fill), big.draw(value, x + 20, y + 62, 40, colour), small.draw(label, x + 21, y + 90, 15, colour)]
    y += h + GAP

    # Languages, by amount of code in public repositories
    sizes = Counter()
    for repo in user["repositories"]["nodes"]:
        if repo["name"].lower() != USER.lower():
            for edge in repo["languages"]["edges"]:
                if edge["node"]["name"] not in MARKUP:
                    sizes[edge["node"]["name"]] += edge["size"]
    legend = ""
    if sizes:
        h, whole = 142, sum(sizes.values())
        shares = [(n, s / whole) for n, s in sizes.most_common(5)]
        rest = 1 - sum(s for _, s in shares)
        if rest > 0.0005:
            shares.append(("Other", rest))
        art.append(panel(0, y, W, h, INK))
        art.append(small.draw("Programming languages in my public repos", 30, y + 36, 19, PALE))
        x, column = 30, (W - 60) / len(shares)
        for i, ((name, share), fill) in enumerate(zip(shares, (TEAL, YELLOW, RED, CREAM, "#7fc4d1", "#8b8674"))):
            wide = share * (W - 60)
            art.append(f'<rect x="{x:.1f}" y="{y + 54}" width="{max(wide - 2, 1):.1f}" height="26" fill="{fill}"/>')
            x += wide
            at = 30 + i * column
            percent = f"{share * 100:.0f}%" if share >= 0.01 else "<1%"
            art += [f'<rect x="{at:.1f}" y="{y + 101}" width="13" height="13" fill="{fill}"/>', small.draw(name, at + 20, y + 113, 15, PALE), small.draw(percent, at + 20, y + 131, 14, "#b9b3a0")]
        legend = " Top languages: " + ", ".join(n for n, _ in shares if n != "Other") + "."
        y += h + GAP

    tile = lambda n: "data:image/png;base64," + base64.b64encode((HERE / f"grain-{n}.png").read_bytes()).decode()
    label = f"{merged} pull requests merged, {outside} in other people's projects. {total} contributions in the last year, not counting this profile repo. Best day: {best[1]} on {day_label(best[0])}.{legend}"
    full = y - GAP
    OUT.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{full}" viewBox="0 0 {W} {full}" role="img"><title>{escape(label)}</title>'
        '<defs><pattern id="grain" width="420" height="260" patternUnits="userSpaceOnUse">'
        f'<image width="420" height="260" href="{tile("light")}"/><image x="0" width="420" height="260" href="{tile("dark")}"/></pattern></defs>'
        + "".join(art) + "</svg>\n",
        encoding="utf-8",
    )
    print(label)


if __name__ == "__main__":
    main()
