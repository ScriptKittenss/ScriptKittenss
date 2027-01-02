"""Keep the README's open source section in step with merged pull requests.

Runs daily from .github/workflows/open-source.yml with the built-in GITHUB_TOKEN.
Set OSS_DATA to a saved API response to draw without calling GitHub.
"""
import base64
import json
import os
import re
import sys
import urllib.request
from html import escape
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
OUT = ROOT / "assets/open-source"
README = ROOT / "README.md"
USER = "ScriptKittenss"
RAW = f"https://raw.githubusercontent.com/{USER}/{USER}/main/assets/open-source"
CREAM, INK, TEAL, YELLOW, RED, PALE = "#f1e2b6", "#15181c", "#2f9db4", "#ecbd12", "#c33d2e", "#fff6dc"
COLOURS = [(TEAL, PALE), (RED, PALE), (YELLOW, INK), (INK, PALE), (CREAM, INK), (TEAL, PALE)]
MOST = 6  # projects shown; the header links to the full list

SEARCH = f"is:pr is:merged author:{USER} -user:{USER} -org:Script-Kittens sort:updated-desc"
QUERY = """query($q:String!){search(query:$q,type:ISSUE,first:100){issueCount nodes{... on PullRequest{
  title mergedAt repository{name nameWithOwner stargazerCount}}}}}"""


def fetch():
    if os.environ.get("OSS_DATA"):
        reply = json.loads(Path(os.environ["OSS_DATA"]).read_text())
        found = (reply.get("data") or {}).get("search")
        if reply.get("errors") or not found or not found["nodes"]:
            sys.exit(f"No pull requests returned, leaving the README as it is: {reply.get('errors')}")
        return found
    # REST search without a token: the Actions GITHUB_TOKEN is scoped to this
    # repo and its GraphQL search undercounts PRs merged elsewhere (41 vs 57
    # on 2026-12-30). Public search needs no auth.
    import urllib.parse
    nodes, total, stars = [], 0, {}
    for page in (1, 2):
        url = ("https://api.github.com/search/issues?per_page=100&page=%d&q=%s"
               % (page, urllib.parse.quote(SEARCH)))
        request = urllib.request.Request(url, headers={"User-Agent": USER})
        with urllib.request.urlopen(request, timeout=60) as response:
            reply = json.load(response)
        total = reply["total_count"]
        for item in reply["items"]:
            owner_repo = item["repository_url"].split("/repos/")[1]
            if owner_repo not in stars:
                req = urllib.request.Request(
                    f"https://api.github.com/repos/{owner_repo}",
                    headers={"User-Agent": USER})
                try:
                    with urllib.request.urlopen(req, timeout=30) as response:
                        stars[owner_repo] = json.load(response)["stargazers_count"]
                except Exception:
                    stars[owner_repo] = 0
            nodes.append({
                "title": item["title"],
                "mergedAt": (item.get("pull_request") or {}).get("merged_at") or item["updated_at"],
                "repository": {"name": owner_repo.split("/")[1],
                               "nameWithOwner": owner_repo,
                               "stargazerCount": stars[owner_repo]},
            })
        if len(nodes) >= total:
            break
    if not nodes:
        sys.exit("No pull requests returned, leaving the README as it is")
    return {"issueCount": total, "nodes": nodes}


class Font:
    def __init__(self, name):
        font = TTFont(HERE / f"{name}.ttf")
        self.glyphs, self.cmap, self.upem = font.getGlyphSet(), font.getBestCmap(), font["head"].unitsPerEm

    def names(self, text):
        return [self.cmap.get(ord(c), self.cmap[ord("?")]) for c in text]

    def width(self, text, size):
        return sum(self.glyphs[n].width for n in self.names(text)) * size / self.upem

    def draw(self, text, x, y, size, fill, anchor="start"):
        """Text as outlines, so it looks the same on every device."""
        scale = size / self.upem
        x -= {"start": 0, "middle": 0.5, "end": 1}[anchor] * self.width(text, size)
        pen = SVGPathPen(self.glyphs, lambda v: f"{v:.1f}".rstrip("0").rstrip("."))
        for name in self.names(text):
            self.glyphs[name].draw(TransformPen(pen, (scale, 0, 0, -scale, x, y)))
            x += self.glyphs[name].width * scale
        return f'<path fill="{fill}" d="{pen.getCommands()}"/>'

    def wrap(self, text, size, room, most):
        lines, words = [""], text.split()
        while words:
            trial = f"{lines[-1]} {words[0]}".strip()
            if self.width(trial, size) <= room or not lines[-1]:
                lines[-1] = trial
                words.pop(0)
            elif len(lines) < most:
                lines.append("")
            else:
                while self.width(lines[-1] + "...", size) > room:
                    lines[-1] = lines[-1].rsplit(" ", 1)[0]
                lines[-1] += "..."
                break
        return lines


def short(count):
    return f"{count / 1000:.1f}".removesuffix(".0") + "K" if count >= 1000 else str(count)


def plural(count, word):
    return f"{count} {word}" + ("" if count == 1 else "es" if word.endswith("fix") else "s")


def clean(title):
    title = re.sub(r"^\w+(\([^)]*\))?!?:\s*", "", title).split(" ##")[0]
    return title[:1].upper() + title[1:]


def save(name, width, height, label, colour, body, gap=0):
    tile = lambda n: "data:image/png;base64," + base64.b64encode((HERE / f"grain-{n}.png").read_bytes()).decode()
    (OUT / f"{name}.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img"><title>{escape(label)}</title>'
        '<defs><pattern id="g" width="420" height="260" patternUnits="userSpaceOnUse">'
        f'<image opacity=".4" width="420" height="260" href="{tile("light")}"/><image opacity=".4" width="420" height="260" href="{tile("dark")}"/></pattern></defs>'
        f'<rect width="{width - gap}" height="{height}" fill="{colour}"/><rect width="{width - gap}" height="{height}" fill="url(#g)"/>{body}</svg>\n',
        encoding="utf-8",
    )


def main():
    found = fetch()
    projects = {}
    for pull in found["nodes"]:
        repo = pull["repository"]
        projects.setdefault(repo["nameWithOwner"], {**repo, "pulls": []})["pulls"].append(pull)
    ranked = sorted(projects.values(), key=lambda p: (-len(p["pulls"]), -p["stargazerCount"]))[:MOST]
    total, big, small = found["issueCount"], Font("display"), Font("text")
    summary = f"{plural(total, 'fix')} merged in {plural(len(projects), 'project')}"

    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.svg"):
        old.unlink()

    stamp = (
        f'<g transform="rotate(-13 733 44)"><circle cx="733" cy="44" r="37" fill="{CREAM}" stroke="{RED}" stroke-width="4"/>'
        + big.draw("MERGED", 733, 39, 11.5, RED, "middle") + big.draw(str(total), 733, 62, 22, RED, "middle") + "</g>"
    )
    save("header", 800, 88, summary, CREAM,
         big.draw(f"{plural(total, 'fix')} merged".upper(), 26, 48, 28, INK)
         + small.draw(f"in {plural(len(projects), 'open source project')}. See all of them on GitHub", 27, 72, 15.5, INK) + stamp)

    def panel(i, project, full, gap=0):
        width, height = full - gap, 62 if full == 800 else 76
        fill, colour = COLOURS[i % len(COLOURS)]
        count, slug = len(project["pulls"]), re.sub(r"[^a-z0-9]+", "-", project["nameWithOwner"].lower())
        title = clean(max(project["pulls"], key=lambda p: p["mergedAt"])["title"])
        side = f"{short(project['stargazerCount'])} stars"
        body = small.draw(side, width - 24, 28, 13.5, colour, "end")
        name, size = project["name"].upper(), 18
        while big.width(name, size) > width - 26 - 24 - small.width(side, 13.5) - 16:
            size -= 0.5
        body += big.draw(name, 26, 29, size, colour)
        tag = f"{count} fixes" if count > 1 else ""
        room = width - 50 - (small.width(tag, 13.5) + 18 if tag else 0)
        for n, line in enumerate(small.wrap(title, 14, room, 2)):
            body += small.draw(line, 26, 49 + 17 * n, 14, colour)
        if tag:
            body += small.draw(tag, width - 24, 49, 13.5, colour, "end")
        label = f"{project['nameWithOwner']}: {plural(count, 'merged fix')}. Latest: {title}"
        save(slug, full, height, label, fill, body, gap)
        url = f"https://github.com/{project['nameWithOwner']}/pulls?q=is%3Apr+is%3Amerged+author%3A{USER}"
        return f'<a href="{url}"><img src="{RAW}/{slug}.svg" width="{round(full * 1.0175)}" alt="{escape(label, quote=True)}" /></a>'

    everything = f"https://github.com/search?q=is%3Apr+is%3Amerged+author%3A{USER}+-user%3A{USER}+-org%3AScript-Kittens&amp;type=pullrequests"
    rows = [f'<a href="{everything}"><img src="{RAW}/header.svg" width="814" alt="{summary}. See all of them on GitHub" /></a>']
    items = list(enumerate(ranked))
    if len(items) % 2:
        rows.append(panel(*items.pop(0), 800))
    for left, right in zip(items[::2], items[1::2]):
        rows.append(panel(*left, 400, gap=6) + panel(*right, 400))

    text = README.read_text(encoding="utf-8")
    block = '<!-- open-source:start -->\n<p align="center">\n' + "\n".join(rows) + "\n</p>\n<!-- open-source:end -->"
    text, first = re.subn(r"<!-- open-source:start -->.*?<!-- open-source:end -->", lambda _: block, text, flags=re.S)
    text, second = re.subn(r"(<!-- fixes -->).*?(<!-- /fixes -->)", lambda m: m[1] + summary + m[2], text)
    if first != 1 or second != 1:
        sys.exit("README markers are missing")
    README.write_text(text, encoding="utf-8")
    print(summary, "|", [(p["nameWithOwner"], len(p["pulls"]), p["stargazerCount"]) for p in ranked])


if __name__ == "__main__":
    main()
