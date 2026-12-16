"""
Builds the GitHub statistics cards from live GitHub GraphQL data, in the same
visual system as the rest of the profile (see build.py).

Runs in GitHub Actions (.github/workflows/github-stats.yml) with GITHUB_TOKEN:
    python src/github_stats.py <login> <out_dir>
Local layout check with fake numbers:
    python src/github_stats.py <login> <out_dir> --mock
"""
from __future__ import annotations

import datetime as dt
import json
import os
import random
import sys
import urllib.request

import build
from build import THEMES, L, Svg, measure

QUERY = """
query($login: String!) {
  user(login: $login) {
    repositories(ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, first: 100) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""

HEAT = {
    "dark": ["#1c1c21", "#1e3a8a", "#1d4ed8", "#3b82f6", "#93c5fd"],
    "light": ["#ebebee", "#bfdbfe", "#93c5fd", "#3b82f6", "#1d4ed8"],
}
MONTHS = {
    "ru": ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"],
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
}


def fetch(login: str) -> dict:
    token = os.environ["GITHUB_TOKEN"]
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        payload = json.load(r)
    if payload.get("errors"):
        raise SystemExit(f"GraphQL errors: {payload['errors']}")
    return payload["data"]["user"]


def mock() -> dict:
    rnd = random.Random(7)
    start = dt.date.today() - dt.timedelta(days=364)
    start -= dt.timedelta(days=(start.weekday() + 1) % 7)  # weeks start on Sunday
    weeks, day = [], start
    while day <= dt.date.today():
        week = []
        for _ in range(7):
            if day <= dt.date.today():
                c = 0 if rnd.random() < 0.45 else rnd.choice([1, 1, 2, 3, 4, 6, 9, 12])
                week.append({"date": day.isoformat(), "contributionCount": c})
            day += dt.timedelta(days=1)
        weeks.append({"contributionDays": week})
    total = sum(d["contributionCount"] for w in weeks for d in w["contributionDays"])
    langs = [("PHP", "#4F5D95", 900000), ("JavaScript", "#f1e05a", 210000), ("Blade", "#f7523f", 80000),
             ("CSS", "#563d7c", 50000), ("HTML", "#e34c26", 20000)]
    return {
        "repositories": {"totalCount": 7, "nodes": [{"stargazerCount": 0, "languages": {"edges": [
            {"size": s, "node": {"name": n, "color": c}} for n, c, s in langs]}}]},
        "contributionsCollection": {"contributionCalendar": {"totalContributions": total, "weeks": weeks}},
    }


def summarize(user: dict) -> dict:
    cal = user["contributionsCollection"]["contributionCalendar"]
    days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    # streaks (today without contributions yet does not break the current streak)
    longest = run = 0
    for d in days:
        run = run + 1 if d["contributionCount"] else 0
        longest = max(longest, run)
    current = 0
    for i, d in enumerate(reversed(days)):
        if d["contributionCount"]:
            current += 1
        elif i == 0:
            continue
        else:
            break
    langs: dict[str, list] = {}
    stars = 0
    for repo in user["repositories"]["nodes"]:
        stars += repo["stargazerCount"]
        for e in repo["languages"]["edges"]:
            name = e["node"]["name"]
            langs.setdefault(name, [e["node"]["color"] or "#8b8b93", 0])[1] += e["size"]
    total_size = sum(v[1] for v in langs.values()) or 1
    top = sorted(langs.items(), key=lambda kv: -kv[1][1])[:6]
    return dict(
        total=cal["totalContributions"], weeks=cal["weeks"], current=current, longest=longest,
        repos=user["repositories"]["totalCount"], stars=stars,
        langs=[(n, c, s / total_size) for n, (c, s) in top],
    )


def plural(n: int, one: str, few: str, many: str) -> str:
    if build.LANG == "en":
        return one if n == 1 else many
    n = abs(n) % 100
    if 11 <= n <= 19:
        return many
    return {1: one, 2: few, 3: few, 4: few}.get(n % 10, many)


def overview(theme: str, d: dict) -> Svg:
    W = 900
    tiles = [
        (f"{d['total']}", L("контрибуций за год", "contributions in the last year")),
        (f"{d['current']}", L(f"{plural(d['current'], 'день', 'дня', 'дней')} — текущая серия",
                              f"{plural(d['current'], 'day', '', 'days')} — current streak")),
        (f"{d['longest']}", L(f"{plural(d['longest'], 'день', 'дня', 'дней')} — лучшая серия",
                              f"{plural(d['longest'], 'day', '', 'days')} — longest streak")),
        (f"{d['repos']}", L("публичных репозиториев", "public repositories")),
    ]
    langs = d["langs"]
    # legend layout
    legend, x, y0 = [], 28, 0
    for name, color, share in langs:
        label = f"{name} {share * 100:.1f}%"
        w = 16 + measure(label, 13, 500) + 22
        if x + w > W - 28:
            x, y0 = 28, y0 + 26
        legend.append((x, y0, name, color, share))
        x += w
    H = 24 + 104 + 30 + 22 + 10 + 22 + y0 + 22 + 6
    s = Svg(W, H, theme, L("GitHub-статистика", "GitHub stats"))
    t = s.t
    s.add(f'<rect x="1" y="1" width="898" height="{H - 2}" rx="18" fill="{t["surface"]}" stroke="{t["line"]}"/>')
    tw = (W - 56 - 3 * 12) / 4
    for i, (num, lab) in enumerate(tiles):
        tx = 28 + i * (tw + 12)
        s.add(f'<rect x="{tx:.1f}" y="24" width="{tw:.1f}" height="104" rx="12" fill="{t["alt"]}" stroke="{t["line"]}"/>')
        s.text(tx + 18, 76, num, 34, 700, ls=-0.8, fill=t["accent"] if i == 1 else t["text"])
        s.text(tx + 18, 104, lab, 13, 400, fill=t["text3"])
    y = 24 + 104 + 36
    s.text(28, y, L("// языки в публичных репозиториях", "// languages in public repositories"), 12, 400, "mono", t["text3"])
    y += 16
    bx, bw = 28, W - 56
    s.defs_add(f'<clipPath id="bar"><rect x="{bx}" y="{y}" width="{bw}" height="10" rx="5"/></clipPath>')
    parts, cx = [], bx
    for name, color, share in langs:
        w = bw * share
        parts.append(f'<rect x="{cx:.1f}" y="{y}" width="{w + 0.5:.1f}" height="10" fill="{color}"/>')
        cx += w
    s.add(f'<rect x="{bx}" y="{y}" width="{bw}" height="10" rx="5" fill="{t["line"]}"/>')
    s.add(f'<g clip-path="url(#bar)">{"".join(parts)}</g>')
    y += 38
    for lx, ly, name, color, share in legend:
        s.add(f'<circle cx="{lx + 5}" cy="{y + ly - 4.5}" r="5" fill="{color}"/>')
        s.runs(lx + 16, y + ly, [(name, t["text"], 500), (f" {share * 100:.1f}%", t["text3"], 400)], 13, "sans")
    return s


def heatmap(theme: str, d: dict) -> Svg:
    W = 900
    weeks = d["weeks"][-53:]
    cell, gap = 12.5, 3.3
    gw = len(weeks) * (cell + gap) - gap
    x0 = (W - gw) / 2
    H = 24 + 22 + 7 * (cell + gap) + 46
    s = Svg(W, H, theme, L(f"{d['total']} контрибуций за последний год", f"{d['total']} contributions in the last year"))
    t = s.t
    s.add(f'<rect x="1" y="1" width="898" height="{H - 2}" rx="18" fill="{t["surface"]}" stroke="{t["line"]}"/>')
    counts = sorted(c["contributionCount"] for w in weeks for c in w["contributionDays"] if c["contributionCount"])
    q = [counts[int(len(counts) * p)] for p in (0.25, 0.5, 0.75)] if counts else [1, 2, 3]

    def level(n):
        if n == 0:
            return 0
        return 1 + sum(n > v for v in q)

    gy = 24 + 22
    last_month = None
    cells = []
    for wi, w in enumerate(weeks):
        x = x0 + wi * (cell + gap)
        first = dt.date.fromisoformat(w["contributionDays"][0]["date"])
        if first.month != last_month and first.day <= 7 and wi < len(weeks) - 2:
            s.text(x, 36, MONTHS[build.LANG][first.month - 1], 11, 400, "mono", t["text3"])
        last_month = first.month if first.day <= 7 else last_month
        for c in w["contributionDays"]:
            wd = (dt.date.fromisoformat(c["date"]).weekday() + 1) % 7
            y = gy + wd * (cell + gap)
            cells.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell}" height="{cell}" rx="3" '
                         f'fill="{HEAT[theme][level(c["contributionCount"])]}"/>')
    s.add("".join(cells))
    fy = gy + 7 * (cell + gap) + 24
    s.runs(x0, fy, [(f"{d['total']}", t["text"], 600),
                    (L(f" {plural(d['total'], 'контрибуция', 'контрибуции', 'контрибуций')} за последний год",
                      f" {plural(d['total'], 'contribution', '', 'contributions')} in the last year"), t["text3"], 400)],
           13, "sans")
    more, less = L("больше", "more"), L("меньше", "less")
    lx = x0 + gw - 5 * (cell + gap) - measure(more, 11, 400, "mono") - 8
    s.text(lx - 8, fy, less, 11, 400, "mono", t["text3"], anchor="end")
    for i, col in enumerate(HEAT[theme]):
        s.add(f'<rect x="{lx + i * (cell + gap):.1f}" y="{fy - 11}" width="{cell}" height="{cell}" rx="3" fill="{col}"/>')
    s.text(lx + 5 * (cell + gap) + 5, fy, more, 11, 400, "mono", t["text3"])
    return s


def main():
    login, out = sys.argv[1], sys.argv[2]
    build.OUT = build.pathlib.Path(out)
    data = summarize(mock() if "--mock" in sys.argv else fetch(login))
    for build.LANG in ("ru", "en"):
        for theme in THEMES:
            overview(theme, data).save("github-stats")
            heatmap(theme, data).save("github-contributions")
    print(f"total={data['total']} current={data['current']} longest={data['longest']} repos={data['repos']}")


if __name__ == "__main__":
    main()
