"""
Generates every SVG used by the profile README into ../assets.

Each asset is produced twice (dark / light) so README <picture> elements can
follow the viewer's GitHub theme. Fonts (Onest, JetBrains Mono — SIL OFL) are
subset per file and embedded as WOFF2, so the typography renders the same on
every device. Icons: skillicons.dev (src/icons/si-*, sl-*) and Simple Icons
(src/icons/simple-*).

    pip install fonttools brotli
    python src/build.py
"""
from __future__ import annotations

import base64
import html
import io
import pathlib
import re
from collections import defaultdict

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
OUT = ROOT / "assets"

# Palette taken from nishonov.ru (its own light / dark tokens).
THEMES = {
    "dark": dict(
        bg="#0e0e10", alt="#141417", surface="#18181b", text="#f4f4f5",
        text2="#a1a1aa", text3="#71717a", line="#26262b", line2="#34343a",
        accent="#60a5fa", accent2="#93c5fd", ok="#4ade80",
        str="#86efac", num="#fbbf24", glow=0.22,
    ),
    "light": dict(
        bg="#fafaf9", alt="#f2f2f0", surface="#ffffff", text="#111113",
        text2="#55555d", text3="#85858d", line="#e4e4e7", line2="#d0d0d6",
        accent="#2563eb", accent2="#1d4ed8", ok="#16a34a",
        str="#15803d", num="#b45309", glow=0.12,
    ),
}

SANS = "Onest-e, 'Segoe UI', -apple-system, 'Helvetica Neue', Arial, sans-serif"
MONO = "JBM-e, ui-monospace, 'SF Mono', Menlo, Consolas, monospace"


# --------------------------------------------------------------------------- fonts
class Face:
    def __init__(self, path: pathlib.Path, wght: int):
        vf = TTFont(path)
        font = instancer.instantiateVariableFont(vf, {"wght": wght})
        buf = io.BytesIO()
        font.save(buf)
        self.raw = buf.getvalue()
        self.upm = font["head"].unitsPerEm
        self.cmap = font.getBestCmap()
        self.hmtx = font["hmtx"]

    def width(self, s: str, size: float, ls: float = 0) -> float:
        units = 0
        for ch in s:
            g = self.cmap.get(ord(ch), ".notdef")
            units += self.hmtx[g][0]
        return units * size / self.upm + ls * len(s)

    def woff2(self, chars: set[str]) -> str:
        font = TTFont(io.BytesIO(self.raw), recalcTimestamp=False)
        opts = subset.Options()
        opts.flavor = "woff2"
        opts.layout_features = ["*"]
        opts.name_IDs = []
        opts.notdef_outline = True
        sub = subset.Subsetter(opts)
        sub.populate(text="".join(sorted(chars)) + " ")
        sub.subset(font)
        out = io.BytesIO()
        font.flavor = "woff2"
        font.save(out)
        return base64.b64encode(out.getvalue()).decode()


FACES: dict[tuple[str, int], Face] = {}
FAMILY_FILE = {"sans": "Onest-VF.ttf", "mono": "JetBrainsMono-VF.ttf"}
FAMILY_CSS = {"sans": "Onest-e", "mono": "JBM-e"}


def face(fam: str, w: int) -> Face:
    key = (fam, w)
    if key not in FACES:
        FACES[key] = Face(SRC / "fonts" / FAMILY_FILE[fam], w)
    return FACES[key]


def measure(s: str, size: float, w: int = 400, fam: str = "sans", ls: float = 0) -> float:
    return face(fam, w).width(s, size, ls)


def wrap(s: str, size: float, maxw: float, w: int = 400, fam: str = "sans") -> list[str]:
    lines, cur = [], ""
    for word in s.split():
        trial = (cur + " " + word).strip()
        if cur and measure(trial, size, w, fam) > maxw:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


LANG = "ru"


def L(ru: str, en: str) -> str:
    """Pick the string for the language currently being rendered."""
    return en if LANG == "en" else ru


def esc(s: str) -> str:
    return html.escape(s, quote=False)


# --------------------------------------------------------------------------- svg builder
class Svg:
    def __init__(self, w: int, h: int, theme: str, title: str):
        self.w, self.h, self.name = w, h, theme
        self.t = THEMES[theme]
        self.title = title
        self.els: list[str] = []
        self.defs: list[str] = []
        self.used: dict[tuple[str, int], set[str]] = defaultdict(set)

    def add(self, s: str):
        self.els.append(s)

    def defs_add(self, s: str):
        self.defs.append(s)

    def text(self, x, y, s, size=16, w=400, fam="sans", fill=None, anchor="start",
             ls=0.0, opacity=None, extra=""):
        self.used[(fam, w)].update(s)
        fill = fill or self.t["text"]
        a = f' text-anchor="{anchor}"' if anchor != "start" else ""
        l = f' letter-spacing="{ls}"' if ls else ""
        o = f' opacity="{opacity}"' if opacity is not None else ""
        ff = SANS if fam == "sans" else MONO
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{ff}" font-size="{size}" '
                 f'font-weight="{w}" fill="{fill}"{a}{l}{o}{extra}>{esc(s)}</text>')

    def runs(self, x, y, parts, size=14, fam="mono", w=400):
        """parts: list of (text, color[, weight]) rendered as one line."""
        ff = SANS if fam == "sans" else MONO
        spans = []
        for p in parts:
            txt, col = p[0], p[1]
            pw = p[2] if len(p) > 2 else w
            self.used[(fam, pw)].update(txt)
            spans.append(f'<tspan fill="{col}" font-weight="{pw}">{esc(txt)}</tspan>')
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{ff}" font-size="{size}" '
                 f'xml:space="preserve">{"".join(spans)}</text>')

    def render(self) -> str:
        css = []
        for (fam, w), chars in sorted(self.used.items()):
            data = face(fam, w).woff2(chars)
            css.append(f'@font-face{{font-family:{FAMILY_CSS[fam]};font-weight:{w};'
                       f'src:url(data:font/woff2;base64,{data}) format("woff2");}}')
        css.append("text{font-variant-ligatures:none;font-feature-settings:'calt' 0,'liga' 0}")
        style = f"<style>{''.join(css)}</style>"
        defs = f"<defs>{''.join(self.defs)}</defs>" if self.defs else ""
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}" fill="none" role="img" aria-label="{esc(self.title)}">'
                f"<title>{esc(self.title)}</title>{style}{defs}{''.join(self.els)}</svg>")

    def save(self, stem: str):
        OUT.mkdir(exist_ok=True)
        lang = "" if LANG == "ru" else f"-{LANG}"
        (OUT / f"{stem}{lang}-{self.name}.svg").write_text(self.render(), encoding="utf-8")


# --------------------------------------------------------------------------- icons
_icon_n = 0


def skill_icon(name: str, theme: str, x, y, size) -> str:
    global _icon_n
    _icon_n += 1
    prefix = "si" if theme == "dark" else "sl"
    raw = (SRC / "icons" / f"{prefix}-{name}.svg").read_text(encoding="utf-8")
    start = raw.index("<svg", raw.index("<svg") + 4)
    inner = raw[start: raw.rindex("</g>")].strip()
    if re.search(r"<script|\son\w+=", inner, re.I):
        raise ValueError(f"unexpected content in icon {name}")
    p = f"i{_icon_n}_"
    for ident in set(re.findall(r'id="([^"]+)"', inner)):
        inner = inner.replace(f'id="{ident}"', f'id="{p}{ident}"')
        inner = inner.replace(f"url(#{ident})", f"url(#{p}{ident})")
        inner = inner.replace(f'href="#{ident}"', f'href="#{p}{ident}"')
    inner = re.sub(r'width="256" height="256"', f'x="{x:.1f}" y="{y:.1f}" width="{size}" height="{size}"',
                   inner, count=1)
    return inner


def simple_icon(name: str, x, y, size, fill) -> str:
    raw = (SRC / "icons" / f"simple-{name}.svg").read_text(encoding="utf-8")
    d = re.search(r'<path d="([^"]+)"', raw).group(1)
    return (f'<svg x="{x:.1f}" y="{y:.1f}" width="{size}" height="{size}" viewBox="0 0 24 24">'
            f'<path fill="{fill}" d="{d}"/></svg>')


def line_icon(kind: str, x, y, size, stroke) -> str:
    """Tiny hand-drawn 24x24 stroke icons for things without a brand logo."""
    paths = {
        "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3z"/>',
        "mail": '<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="m4 7 8 6 8-6"/>',
        "spark": '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>',
        "arrow": '<path d="M7 17 17 7M9 7h8v8"/>',
        "api": '<path d="M8 6 3 12l5 6M16 6l5 6-5 6M13.5 4l-3 16"/>',
        "db": '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3"/>',
        "bolt": '<path d="M13 3 5 14h6l-1 7 8-11h-6l1-7z"/>',
        "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
        "cart": '<circle cx="9" cy="20" r="1.4"/><circle cx="18" cy="20" r="1.4"/><path d="M2.5 3.5h3l2.4 11.2a1.5 1.5 0 0 0 1.5 1.2h8.4a1.5 1.5 0 0 0 1.5-1.1L21 8H6.4"/>',
        "brain": '<path d="M9 4a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 2 5 3 3 0 0 0 6 1V5a2 2 0 0 0-3-1zM15 4a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-2 5 3 3 0 0 1-6 1"/>',
        "search": '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
        "agent": '<rect x="4" y="8" width="16" height="11" rx="3"/><path d="M12 4v4M9 13h.01M15 13h.01"/>',
        "prompt": '<path d="m5 8 4 4-4 4M12 16h7"/>',
        "chart": '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
    }
    return (f'<svg x="{x:.1f}" y="{y:.1f}" width="{size}" height="{size}" viewBox="0 0 24 24" '
            f'fill="none" stroke="{stroke}" stroke-width="1.8" stroke-linecap="round" '
            f'stroke-linejoin="round">{paths[kind]}</svg>')


def pulse(cx, cy, r, color, dur="2.2s") -> str:
    return (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{color}"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{color}" stroke-width="1.5">'
            f'<animate attributeName="r" values="{r};{r * 2.6}" dur="{dur}" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values=".9;0" dur="{dur}" repeatCount="indefinite"/></circle>')


def dot_grid(svg: Svg, pid: str, gap=22, opacity=1.0):
    t = svg.t
    svg.defs_add(f'<pattern id="{pid}" width="{gap}" height="{gap}" patternUnits="userSpaceOnUse">'
                 f'<circle cx="1" cy="1" r="1" fill="{t["line2"]}" opacity="{opacity}"/></pattern>')


def chip(svg: Svg, x, y, label, h=38, size=16, icon=None, w=500):
    """icon: ('simple', name) | ('line', kind) | None. Returns chip width."""
    t = svg.t
    pad = 15
    iw = 17 if icon else 0
    gap = 9 if icon else 0
    tw = measure(label, size, w)
    cw = pad * 2 + iw + gap + tw
    svg.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{cw:.1f}" height="{h}" rx="10" '
            f'fill="{t["alt"]}" stroke="{t["line2"]}"/>')
    cx = x + pad
    if icon:
        kind, name = icon
        iy = y + (h - iw) / 2
        if kind == "simple":
            svg.add(simple_icon(name, cx, iy, iw, t["text2"]))
        else:
            svg.add(line_icon(name, cx, iy, iw, t["text2"]))
        cx += iw + gap
    svg.text(cx, y + h / 2 + size * 0.36, label, size, w, fill=t["text2"])
    return cw


def chip_width(label, size=16, icon=None, w=500):
    return 30 + (26 if icon else 0) + measure(label, size, w)


# --------------------------------------------------------------------------- assets
W = 900


def hero(theme: str):
    s = Svg(W, 480, theme, L("Джасурбек Нишонов — Full-stack веб-разработчик", "Dzhasurbek Nishonov — Full-stack web developer"))
    t = s.t
    s.defs_add(f'<radialGradient id="glow" cx="80%" cy="0%" r="70%">'
               f'<stop offset="0" stop-color="{t["accent"]}" stop-opacity="{t["glow"]}"/>'
               f'<stop offset="1" stop-color="{t["accent"]}" stop-opacity="0"/></radialGradient>')
    s.defs_add('<linearGradient id="fade" x1="0" y1="0" x2="1" y2="1">'
               '<stop offset="0" stop-color="#fff" stop-opacity=".05"/>'
               '<stop offset=".55" stop-color="#fff" stop-opacity=".9"/>'
               '<stop offset="1" stop-color="#fff" stop-opacity=".15"/></linearGradient>'
               '<mask id="gm"><rect width="900" height="480" fill="url(#fade)"/></mask>')
    s.defs_add('<clipPath id="card"><rect x="1" y="1" width="898" height="478" rx="22"/></clipPath>')
    dot_grid(s, "dots")
    s.add(f'<rect x="1" y="1" width="898" height="478" rx="22" fill="{t["bg"]}"/>')
    s.add('<g clip-path="url(#card)">'
          f'<rect width="900" height="480" fill="url(#dots)" mask="url(#gm)"/>'
          f'<rect width="900" height="480" fill="url(#glow)"/></g>')
    s.add(f'<rect x="1" y="1" width="898" height="478" rx="22" stroke="{t["line"]}"/>')

    # top bar
    s.add(f'<rect x="40" y="30" width="38" height="38" rx="10" fill="{t["text"]}"/>')
    s.text(59, 55, L("ДН", "DN"), 15, 700, fill=t["bg"], anchor="middle")
    s.text(90, 55, L("Нишонов", "Nishonov"), 17, 600)
    s.text(860, 54, "nishonov.ru", 13, 400, "mono", t["text3"], anchor="end")
    s.add(line_icon("arrow", 860 - measure("nishonov.ru", 13, 400, "mono") - 22, 41, 16, t["text3"]))

    # status pill
    label = L("Открыт для новых проектов", "Open to new projects")
    pw = 40 + measure(label, 13, 500)
    s.add(f'<rect x="40" y="98" width="{pw:.1f}" height="30" rx="15" fill="{t["surface"]}" stroke="{t["line"]}"/>')
    s.add(pulse(57, 113, 3.5, t["ok"]))
    s.text(70, 117.5, label, 13, 500, fill=t["text2"])

    # name + role
    s.text(38, 190, L("Джасурбек", "Dzhasurbek"), 62, 700, ls=-1.8)
    s.text(38, 254, L("Нишонов", "Nishonov"), 62, 700, ls=-1.8)
    s.runs(40, 296, [("Full-stack", t["accent"], 600), (L(" веб-разработчик", " web developer"), t["text2"], 500)], 25, "sans")
    desc = L("Разрабатываю надёжные сайты, веб-приложения, API, Telegram-ботов и решения на базе ИИ для бизнеса.",
             "I build reliable websites, web apps, APIs, Telegram bots and AI-powered solutions for business.")
    for i, ln in enumerate(wrap(desc, 16.5, 400)):
        s.text(40, 332 + i * 24, ln, 16.5, 400, fill=t["text2"])

    # stats
    x = 40
    stats = [("5+", L("лет в разработке", "years of experience")), ("3", L("компании", "companies")),
             ("20+", L("технологий", "technologies"))]
    for num, lab in stats:
        s.text(x, 440, num, 30, 700, ls=-0.5)
        s.text(x, 462, lab, 12.5, 400, fill=t["text3"])
        nw = max(measure(num, 30, 700), measure(lab, 12.5)) + 26
        x += nw
        if num != "20+":
            s.add(f'<line x1="{x - 13}" y1="414" x2="{x - 13}" y2="464" stroke="{t["line"]}"/>')

    # code window
    code = [
        [("<?php", t["text3"])],
        [],
        [("$developer", t["accent"]), (" = [", t["text3"])],
        [("    'name'  ", t["text"]), ("=> ", t["text3"]), (L("'Джасурбек Нишонов'", "'Dzhasurbek Nishonov'"), t["str"]), (",", t["text3"])],
        [("    'role'  ", t["text"]), ("=> ", t["text3"]), ("'Full-stack'", t["str"]), (",", t["text3"])],
        [("    'stack' ", t["text"]), ("=> [", t["text3"]), ("'PHP'", t["str"]), (", ", t["text3"]),
         ("'Laravel'", t["str"]), (", ", t["text3"]), ("'React'", t["str"]), ("],", t["text3"])],
        [("    'ai'    ", t["text"]), ("=> [", t["text3"]), ("'LLM'", t["str"]), (", ", t["text3"]),
         ("'RAG'", t["str"]), (", ", t["text3"]), (L("'AI-агенты'", "'AI agents'"), t["str"]), ("],", t["text3"])],
        [("    'since' ", t["text"]), ("=> ", t["text3"]), ("2021", t["num"]), (",", t["text3"])],
        [("];", t["text3"])],
    ]
    fs = 12.5
    longest = max(measure("".join(p[0] for p in ln), fs, 400, "mono") for ln in code)
    cw = longest + 30 + 44
    cx = 862 - cw
    cy, lh = 96, 23
    ch = 44 + len(code) * lh + 30
    s.add(f'<rect x="{cx:.1f}" y="{cy}" width="{cw:.1f}" height="{ch}" rx="16" fill="{t["surface"]}" stroke="{t["line2"]}"/>')
    s.add(f'<line x1="{cx:.1f}" y1="{cy + 40}" x2="{cx + cw:.1f}" y2="{cy + 40}" stroke="{t["line"]}"/>')
    for i in range(3):
        s.add(f'<circle cx="{cx + 20 + i * 15:.1f}" cy="{cy + 20}" r="4.5" fill="{t["line2"]}"/>')
    s.text(cx + cw / 2, cy + 25, "developer.php", 12, 400, "mono", t["text3"], anchor="middle")
    for i, ln in enumerate(code):
        y = cy + 44 + 22 + i * lh
        s.text(cx + 30, y, str(i + 1), 11, 400, "mono", t["text3"], anchor="end", opacity=0.55)
        if ln:
            s.runs(cx + 44, y, ln, fs, "mono")
    last_y = cy + 44 + 22 + (len(code) - 1) * lh
    caret_x = cx + 44 + measure("];", fs, 400, "mono") + 3
    s.add(f'<rect x="{caret_x:.1f}" y="{last_y - 12}" width="7.5" height="15" rx="1" fill="{t["accent"]}">'
          f'<animate attributeName="opacity" values="1;1;0;0" keyTimes="0;.5;.5;1" dur="1.1s" repeatCount="indefinite"/></rect>')

    # floating ~/stack tag (nod to the site)
    tag = "PHP · Laravel · React"
    tw = measure(tag, 14, 600) + 32
    tx, ty = cx - 26, cy + ch - 22
    s.add(f'<rect x="{tx:.1f}" y="{ty}" width="{tw:.1f}" height="56" rx="12" fill="{t["bg"]}" stroke="{t["line2"]}"/>')
    s.text(tx + 16, ty + 22, "~/stack", 11, 400, "mono", t["accent"])
    s.text(tx + 16, ty + 42, tag, 14, 600)
    s.save("hero")


def sections():
    return [
        ("01", L("Обо мне", "About me"), "about"),
        ("02", L("Технологии", "Tech stack"), "stack"),
        ("03", L("Избранные проекты", "Featured projects"), "projects"),
        ("04", L("GitHub-статистика", "GitHub stats"), "github"),
        ("05", L("Сейчас в работе", "Currently working on"), "now"),
        ("06", L("Контакты", "Contact"), "contact"),
    ]


def section(theme: str, num: str, title: str, slug: str):
    s = Svg(W, 64, theme, f"{num} — {title}")
    t = s.t
    s.defs_add(f'<linearGradient id="hl" x1="0" x2="1"><stop offset="0" stop-color="{t["line2"]}"/>'
               f'<stop offset="1" stop-color="{t["line2"]}" stop-opacity="0"/></linearGradient>')
    s.text(0, 41, num, 15, 600, "mono", t["accent"])
    nx = measure(num, 15, 600, "mono") + 10
    s.text(nx, 41, "—", 15, 400, "mono", t["text3"])
    tx = nx + measure("—", 15, 400, "mono") + 12
    s.text(tx, 43, title, 29, 700, ls=-0.6)
    lx = tx + measure(title, 29, 700, ls=-0.6) + 22
    tag = f"// {slug}"
    rx = W - measure(tag, 12.5, 400, "mono")
    s.add(f'<rect x="{lx:.1f}" y="33.5" width="{rx - lx - 16:.1f}" height="1" fill="url(#hl)"/>')
    s.text(W, 39, tag, 12.5, 400, "mono", t["text3"], anchor="end")
    s.save(f"section-{num}")


def timeline(theme: str):
    s = Svg(W, 214, theme, L("Опыт: 2021 — фриланс, 2022 — Интелсиб, 2023 — Окцепт, 2025 — Direct Marketing",
                             "Experience: 2021 — freelance, 2022 — Intelsib, 2023 — Okcept, 2025 — Direct Marketing"))
    t = s.t
    s.add(f'<rect x="1" y="1" width="898" height="212" rx="18" fill="{t["surface"]}" stroke="{t["line"]}"/>')
    items = [
        ("2021 — 2022", L("Фриланс", "Freelance"), L("Full-stack разработчик", "Full-stack developer"),
         ["PHP", "OpenCart", "WordPress", "MODX"]),
        ("2022 — 2023", L("Интелсиб", "Intelsib"), L("PHP-разработчик", "PHP developer"),
         ["PHP", L("1С-Битрикс", "1C-Bitrix"), "WordPress"]),
        ("2023 — 2025", L("Окцепт", "Okcept"), L("Backend-разработчик", "Backend developer"), ["PHP", "Laravel", "React"]),
        (L("2025 — сейчас", "2025 — present"), "Direct Marketing", L("Full-stack разработчик", "Full-stack developer"),
         ["Laravel", "React", "Docker"]),
    ]
    x0, col, ly = 36, 210, 74
    s.defs_add(f'<linearGradient id="tl" x1="0" x2="1"><stop offset="0" stop-color="{t["line2"]}"/>'
               f'<stop offset=".72" stop-color="{t["line2"]}"/><stop offset="1" stop-color="{t["accent"]}"/></linearGradient>')
    s.add(f'<rect x="{x0}" y="{ly - 0.75}" width="{W - 2 * x0}" height="1.5" fill="url(#tl)"/>')
    for i, (period, comp, role, tags) in enumerate(items):
        x = x0 + i * col
        last = i == len(items) - 1
        s.text(x, 50, period, 12.5, 500 if last else 400, "mono", t["accent"] if last else t["text3"])
        if last:
            s.add(pulse(x + 6, ly, 5.5, t["accent"]))
        else:
            s.add(f'<circle cx="{x + 6}" cy="{ly}" r="5.5" fill="{t["surface"]}" stroke="{t["text3"]}" stroke-width="1.6"/>')
        s.text(x, 118, comp, 20, 700, ls=-0.3)
        s.text(x, 143, role, 14, 400, fill=t["text2"])
        while tags and measure(" · ".join(tags), 11.5, 400, "mono") > col - 18:
            tags = tags[:-1]
        s.text(x, 180, " · ".join(tags), 11.5, 400, "mono", t["text3"])
    s.save("timeline")


def stack_data():
  return [
    ("Backend", ["php", "laravel", "python", "django"], [("REST API", ("line", "api"))]),
    ("Frontend", ["js", "react", "redux", "html", "css", "bootstrap"], []),
    (L("Базы данных", "Databases"), ["mysql"], [(L("Проектирование схем", "Schema design"), ("line", "db")),
                                                (L("Оптимизация запросов", "Query optimization"), ("line", "bolt")),
                                                (L("Индексы и миграции", "Indexes & migrations"), None)]),
    (L("CMS и e-commerce", "CMS & e-commerce"), ["wordpress"], [(L("1С-Битрикс", "1C-Bitrix"), None),
                                                                ("OpenCart", ("line", "cart")),
                                                                ("MODX", ("simple", "modx"))]),
    (L("DevOps и инструменты", "DevOps & tools"), ["docker", "git"], [
        ("Telegram Bot API", ("simple", "telegram")),
        (L("CRM-интеграции", "CRM integrations"), ("line", "link")), ("SEO", ("line", "chart"))]),
    (L("AI и автоматизация", "AI & automation"), [], [
        ("Claude API", ("simple", "claude")), ("OpenAI API", ("line", "spark")),
        (L("LLM-интеграции", "LLM integrations"), ("line", "brain")),
        (L("RAG и векторный поиск", "RAG & vector search"), ("line", "search")),
        (L("AI-агенты", "AI agents"), ("line", "agent")),
        (L("Промпт-инжиниринг", "Prompt engineering"), ("line", "prompt"))]),
  ]


def stack(theme: str):
    ICON, GAP, CH = 52, 10, 40
    left, x0, xmax, pad = 34, 286, 866, 26
    # layout pass
    rows = []
    for name, icons, chips in stack_data():
        items = [("icon", n, ICON) for n in icons] + [("chip", c, chip_width(c[0], icon=c[1])) for c in chips]
        lines, cur, x = [], [], x0
        for it in items:
            if cur and x + it[2] > xmax:
                lines.append(cur)
                cur, x = [], x0
            cur.append((x, it))
            x += it[2] + GAP
        lines.append(cur)
        rows.append((name, lines))
    lh = ICON + 12
    h = sum(len(lines) * lh - 12 + pad * 2 for _, lines in rows) + 2
    s = Svg(W, h, theme, L("Технологии: Backend, Frontend, базы данных, CMS, DevOps, AI",
                          "Tech stack: backend, frontend, databases, CMS, DevOps, AI"))
    t = s.t
    s.add(f'<rect x="1" y="1" width="898" height="{h - 2}" rx="18" fill="{t["surface"]}" stroke="{t["line"]}"/>')
    y = 1
    for i, (name, lines) in enumerate(rows):
        rh = len(lines) * lh - 12 + pad * 2
        if i:
            s.add(f'<line x1="24" y1="{y}" x2="876" y2="{y}" stroke="{t["line"]}"/>')
        s.text(left, y + pad + 22, f"0{i + 1}", 12, 500, "mono", t["accent"])
        s.text(left + 30, y + pad + 23, name, 18, 600, ls=-0.2)
        for j, ln in enumerate(lines):
            ly = y + pad + j * lh
            for x, it in ln:
                if it[0] == "icon":
                    s.add(skill_icon(it[1], theme, x, ly, ICON))
                else:
                    label, icon = it[1]
                    chip(s, x, ly + (ICON - CH) / 2, label, CH, 16, icon)
        y += rh
    s.save("stack")


def projects():
    return [
        ("/01", L("Платформа онлайн-продаж", "Online sales platform"),
         L("Интернет-торговля с каталогом, корзиной, личным кабинетом и интеграцией платёжных систем.",
           "E-commerce with a product catalog, cart, customer account and payment system integrations."),
         ["Laravel", "React", "MySQL"], "shop"),
        ("/02", L("Корпоративная панель управления", "Corporate management dashboard"),
         L("Внутренняя система с аналитикой, отчётностью и разграничением прав доступа для сотрудников.",
           "Internal system with analytics, reporting and role-based access control for employees."),
         ["PHP", "JavaScript", "Bootstrap"], "dash"),
        ("/03", L("Telegram-боты и Mini App для бизнеса", "Telegram bots & Mini Apps for business"),
         L("Автоматизация продаж и заявок: бот и мини-приложение с синхронизацией данных в CRM.",
           "Sales and lead automation: a bot and a mini app with data synced to CRM."),
         ["Laravel", "Telegram API", "CRM"], "bot"),
    ]


def illo(s: Svg, kind: str, x, y, w, h):
    t = s.t
    L, A, S2 = t["line2"], t["accent"], t["surface"]
    o = []
    if kind == "shop":
        o.append(f'<rect x="{x + 18}" y="{y + 18}" width="{w - 36}" height="{h - 36}" rx="10" fill="{S2}" stroke="{L}"/>')
        o.append(f'<line x1="{x + 18}" y1="{y + 44}" x2="{x + w - 18}" y2="{y + 44}" stroke="{L}"/>')
        for i in range(3):
            o.append(f'<circle cx="{x + 32 + i * 11}" cy="{y + 31}" r="3" fill="{L}"/>')
        o.append(f'<rect x="{x + w - 78}" y="{y + 24}" width="46" height="14" rx="7" fill="{A}" opacity=".9"/>')
        o.append(line_icon("cart", x + w - 74, y + 25, 12, S2))
        tw, th = (w - 36 - 16 * 2 - 2 * 12) / 3, 52
        for r in range(2):
            for c in range(3):
                tx = x + 34 + c * (tw + 12)
                ty = y + 58 + r * (th + 14)
                hl = (r, c) == (0, 1)
                o.append(f'<rect x="{tx:.1f}" y="{ty}" width="{tw:.1f}" height="{th}" rx="6" fill="none" stroke="{A if hl else L}"/>')
                o.append(f'<rect x="{tx + 6:.1f}" y="{ty + 6}" width="{tw - 12:.1f}" height="22" rx="3" fill="{A if hl else L}" opacity="{.35 if hl else .55}"/>')
                o.append(f'<rect x="{tx + 6:.1f}" y="{ty + 34}" width="{(tw - 12) * .7:.1f}" height="4" rx="2" fill="{L}"/>')
                o.append(f'<rect x="{tx + 6:.1f}" y="{ty + 42}" width="{(tw - 12) * .4:.1f}" height="4" rx="2" fill="{A if hl else L}"/>')
    elif kind == "dash":
        o.append(f'<rect x="{x + 18}" y="{y + 18}" width="{w - 36}" height="{h - 36}" rx="10" fill="{S2}" stroke="{L}"/>')
        o.append(f'<line x1="{x + 70}" y1="{y + 18}" x2="{x + 70}" y2="{y + h - 18}" stroke="{L}"/>')
        for i in range(5):
            o.append(f'<rect x="{x + 30}" y="{y + 34 + i * 18}" width="{28 if i else 20}" height="5" rx="2.5" fill="{A if i == 1 else L}"/>')
        # lock = access rights
        lx, ly = x + 32, y + h - 50
        o.append(f'<rect x="{lx}" y="{ly + 8}" width="18" height="14" rx="3" fill="none" stroke="{A}" stroke-width="1.6"/>')
        o.append(f'<path d="M{lx + 4} {ly + 8}v-3a5 5 0 0 1 10 0v3" stroke="{A}" stroke-width="1.6" fill="none"/>')
        kx = x + 84
        kw = (w - 36 - 66 - 2 * 8 - 14) / 3
        for i in range(3):
            o.append(f'<rect x="{kx + i * (kw + 8):.1f}" y="{y + 32}" width="{kw:.1f}" height="34" rx="6" fill="none" stroke="{L}"/>')
            o.append(f'<rect x="{kx + i * (kw + 8) + 8:.1f}" y="{y + 42}" width="{kw * .45:.1f}" height="5" rx="2.5" fill="{A if i == 0 else L}"/>')
            o.append(f'<rect x="{kx + i * (kw + 8) + 8:.1f}" y="{y + 52}" width="{kw * .7:.1f}" height="4" rx="2" fill="{L}"/>')
        base = y + h - 32
        bars = [.35, .55, .42, .7, .5, .88, .62]
        bw = 14
        for i, b in enumerate(bars):
            bh = b * 92
            o.append(f'<rect x="{kx + 4 + i * (bw + 9)}" y="{base - bh:.1f}" width="{bw}" height="{bh:.1f}" rx="3" '
                     f'fill="{A if i == 5 else L}" opacity="{1 if i == 5 else .8}"/>')
        o.append(f'<line x1="{kx}" y1="{base + .5}" x2="{x + w - 30}" y2="{base + .5}" stroke="{L}"/>')
    else:  # bot
        px, py, pw, ph = x + 28, y + 20, 92, h - 40
        o.append(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="16" fill="{S2}" stroke="{L}"/>')
        o.append(f'<rect x="{px + pw / 2 - 14}" y="{py + 8}" width="28" height="5" rx="2.5" fill="{L}"/>')
        bubbles = [(0, 46, 52), (1, 58, 40), (0, 42, 64), (1, 50, 30)]
        by = py + 26
        for side, bw, _ in bubbles:
            bx = px + 8 if side == 0 else px + pw - 8 - bw
            o.append(f'<rect x="{bx}" y="{by}" width="{bw}" height="18" rx="8" fill="{A if side else L}" opacity="{.85 if side else .7}"/>')
            by += 26
        o.append(f'<rect x="{px + 8}" y="{py + ph - 26}" width="{pw - 16}" height="16" rx="8" fill="none" stroke="{L}"/>')
        # CRM block
        cx, cy, cw, chh = x + w - 104, y + 44, 80, h - 88
        o.append(f'<rect x="{cx}" y="{cy}" width="{cw}" height="{chh}" rx="10" fill="{S2}" stroke="{L}"/>')
        o.append(f'<line x1="{cx}" y1="{cy + 24}" x2="{cx + cw}" y2="{cy + 24}" stroke="{L}"/>')
        s.used[("mono", 500)].update("CRM")
        o.append(f'<text x="{cx + cw / 2}" y="{cy + 16.5}" text-anchor="middle" font-family="{MONO}" font-size="10.5" '
                 f'font-weight="500" fill="{t["text3"]}">CRM</text>')
        for i in range(4):
            ry = cy + 36 + i * 16
            o.append(f'<rect x="{cx + 10}" y="{ry}" width="8" height="8" rx="2" fill="{A if i == 1 else L}"/>')
            o.append(f'<rect x="{cx + 24}" y="{ry + 2}" width="{40 - (i % 2) * 12}" height="4" rx="2" fill="{L}"/>')
        # sync arrows
        ax1, ax2 = px + pw + 10, cx - 10
        for k, (yy, d) in enumerate([(cy + 40, 1), (cy + chh - 40, -1)]):
            a, b = (ax1, ax2) if d == 1 else (ax2, ax1)
            o.append(f'<line x1="{a}" y1="{yy}" x2="{b}" y2="{yy}" stroke="{A}" stroke-width="1.6" stroke-dasharray="4 5">'
                     f'<animate attributeName="stroke-dashoffset" values="{18 * d};0" dur="1.2s" repeatCount="indefinite"/></line>')
            o.append(f'<path d="M{b - 6 * d} {yy - 5} L{b} {yy} L{b - 6 * d} {yy + 5}" stroke="{A}" stroke-width="1.6" fill="none" stroke-linecap="round"/>')
    s.add("".join(o))


def project(theme: str, idx: int):
    num, title, desc, tags, kind = projects()[idx]
    tx, tmax = 36, 520
    tlines = wrap(title, 28, tmax, 700)
    dlines = wrap(desc, 16.5, 480)
    chip_y = max(270 - 72, 98 + len(tlines) * 34 + 2 + len(dlines) * 25 + 6)
    H = chip_y + 36 + 36
    s = Svg(W, H, theme, f"{L('Проект', 'Project')} {num}: {title}")
    t = s.t
    s.add(f'<rect x="1" y="1" width="898" height="{H - 2}" rx="18" fill="{t["surface"]}" stroke="{t["line"]}"/>')
    s.text(tx, 56, num, 14, 500, "mono", t["accent"])
    y = 98
    for ln in tlines:
        s.text(tx, y, ln, 28, 700, ls=-0.5)
        y += 34
    y += 2
    for ln in dlines:
        s.text(tx, y, ln, 16.5, 400, fill=t["text2"])
        y += 25
    cx = tx
    for tag in tags:
        cx += chip(s, cx, chip_y, tag, 36, 14.5) + 8
    # illustration panel
    px, pw, ph = 582, 294, 222
    py = (H - ph) / 2
    dot_grid(s, f"pd{idx}", 16)
    s.add(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="14" fill="{t["alt"]}"/>')
    s.add(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="14" fill="url(#pd{idx})" opacity=".7"/>')
    s.add(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="14" stroke="{t["line"]}"/>')
    illo(s, kind, px, py, pw, ph)
    s.save(f"project-0{idx + 1}")


def now(theme: str):
    lines = [
        L("Высоконагруженные сайты и системы автоматизации", "High-load websites and automation systems"),
        L("Telegram Mini App и боты с интеграцией в CRM и внешние API",
          "Telegram Mini Apps and bots integrated with CRM and external APIs"),
        L("AI-ассистенты и агенты, поиск по базе знаний (RAG)", "AI assistants and agents, knowledge-base search (RAG)"),
        L("LLM-интеграции в сайты, CRM и Telegram-ботов", "LLM integrations for websites, CRM and Telegram bots"),
    ]
    h = 56 + 34 + 34 + len(lines) * 32 + 34 + 30
    s = Svg(W, h, theme, L("Сейчас в работе", "Currently working on"))
    t = s.t
    s.add(f'<rect x="1" y="1" width="898" height="{h - 2}" rx="18" fill="{t["surface"]}" stroke="{t["line"]}"/>')
    s.add(f'<line x1="1" y1="42" x2="899" y2="42" stroke="{t["line"]}"/>')
    for i in range(3):
        s.add(f'<circle cx="{24 + i * 15}" cy="21.5" r="4.5" fill="{t["line2"]}"/>')
    s.text(450, 26, "~/nishonov — now.md", 12, 400, "mono", t["text3"], anchor="middle")
    y = 82
    s.runs(30, y, [("$ ", t["accent"]), ("cat now.md", t["text"])], 15, "mono")
    y += 34
    s.runs(30, y, [("# ", t["text3"]), ("Direct Marketing", t["text"], 600), (L(" · full-stack · 2025 — сейчас", " · full-stack · 2025 — present"), t["text3"])], 14, "mono")
    y += 38
    for ln in lines:
        s.text(30, y, "→", 16, 500, "mono", t["accent"])
        s.text(58, y, ln, 17.5, 500, fill=t["text"])
        y += 32
    y += 8
    s.runs(30, y, [("$ ", t["accent"])], 15, "mono")
    cx = 30 + measure("$ ", 15, 400, "mono")
    s.add(f'<rect x="{cx:.1f}" y="{y - 13}" width="8" height="16" rx="1" fill="{t["accent"]}">'
          f'<animate attributeName="opacity" values="1;1;0;0" keyTimes="0;.5;.5;1" dur="1.1s" repeatCount="indefinite"/></rect>')
    s.save("now")


def contact(theme: str):
    s = Svg(W, 250, theme, L("Давайте обсудим ваш проект", "Let's discuss your project"))
    t = s.t
    s.defs_add(f'<radialGradient id="cg" cx="100%" cy="100%" r="75%"><stop offset="0" stop-color="{t["accent"]}" stop-opacity="{t["glow"]}"/>'
               f'<stop offset="1" stop-color="{t["accent"]}" stop-opacity="0"/></radialGradient>')
    s.add(f'<rect x="1" y="1" width="898" height="248" rx="20" fill="{t["bg"]}"/>')
    s.add(f'<rect x="1" y="1" width="898" height="248" rx="20" fill="url(#cg)"/>')
    s.add(f'<rect x="1" y="1" width="898" height="248" rx="20" stroke="{t["line"]}"/>')
    label = L("Открыт для новых проектов", "Open to new projects")
    pw = 40 + measure(label, 13, 500)
    s.add(f'<rect x="40" y="36" width="{pw:.1f}" height="30" rx="15" fill="{t["surface"]}" stroke="{t["line"]}"/>')
    s.add(pulse(57, 51, 3.5, t["ok"]))
    s.text(70, 55.5, label, 13, 500, fill=t["text2"])
    s.text(38, 118, L("Давайте обсудим", "Let's discuss"), 40, 700, ls=-1)
    s.text(38, 164, L("ваш проект", "your project"), 40, 700, ls=-1, fill=t["accent"])
    s.text(40, 200, L("Опишите задачу — отвечу в течение рабочего дня.", "Describe your task — I'll reply within one business day."), 15.5, 400, fill=t["text2"])
    s.text(40, 222, L("Быстрее всего — в Telegram.", "Telegram is the fastest way to reach me."), 15.5, 400, fill=t["text2"])
    rows = [("email", "info@nishonov.ru"), ("telegram", "@dzhasurbek"), ("web", "nishonov.ru")]
    kx, vx = 560, 650
    y = 100
    for k, v in rows:
        s.text(kx, y, k, 13, 400, "mono", t["text3"])
        s.text(vx, y, v, 15, 500, "mono", t["text"])
        s.add(f'<line x1="{kx}" y1="{y + 16}" x2="860" y2="{y + 16}" stroke="{t["line"]}"/>')
        y += 42
    s.save("contact")


def buttons():
  return [
    ("portfolio", L("Портфолио", "Portfolio"), ("line", "globe"), True),
    ("telegram", "Telegram", ("simple", "telegram"), False),
    ("email", "Email", ("line", "mail"), False),
    ("whatsapp", "WhatsApp", ("simple", "whatsapp"), False),
    ("instagram", "Instagram", ("simple", "instagram"), False),
  ]


def button(theme: str, slug: str, label: str, icon, primary: bool):
    t = THEMES[theme]
    size, h = 15, 44
    w = 18 + 18 + 9 + measure(label, size, 600) + 20
    s = Svg(int(w + 2), h + 2, theme, label)
    fill = t["text"] if primary else t["surface"]
    fg = t["bg"] if primary else t["text"]
    stroke = t["text"] if primary else t["line2"]
    s.add(f'<rect x="1" y="1" width="{w:.1f}" height="{h}" rx="12" fill="{fill}" stroke="{stroke}"/>')
    kind, name = icon
    ix, iy = 19, 1 + (h - 18) / 2
    s.add(simple_icon(name, ix, iy, 18, fg) if kind == "simple" else line_icon(name, ix, iy, 18, fg))
    s.text(ix + 18 + 9, 1 + h / 2 + size * 0.36, label, size, 600, fill=fg)
    s.save(f"btn-{slug}")


def main():
    global LANG
    for LANG in ("ru", "en"):
        render_all()
    files = sorted(OUT.glob("*.svg"))
    total = sum(f.stat().st_size for f in files)
    print(f"{len(files)} files, {total / 1024:.0f} KiB")


def render_all():
    for theme in THEMES:
        hero(theme)
        for num, title, slug in sections():
            section(theme, num, title, slug)
        timeline(theme)
        stack(theme)
        for i in range(len(projects())):
            project(theme, i)
        now(theme)
        contact(theme)
        for b in buttons():
            button(theme, *b)


if __name__ == "__main__":
    main()
