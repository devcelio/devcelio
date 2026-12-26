# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright>=1.47", "pillow>=10"]
# ///
"""Draws every image of the profile README in the Haze language.

  FONTS=/path/to/devcelio-site/site/fonts NUNITO=/path/to/nunito-latin.woff2 uv run tools/build.py [--year]

The fonts stay out of this repository (the General Sans license does not allow redistributing them).
--year reads the contribution calendar of the year in year.json again before drawing.
Needs Google Chrome.
"""
import base64, datetime, hashlib, io, json, os, re, sys, urllib.request
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "tools" / "art"
OUT = ROOT / "imgs"
YEAR = ROOT / "tools" / "year.json"
CELL = 4

BAYER = [
    [0, 32, 8, 40, 2, 34, 10, 42], [48, 16, 56, 24, 50, 18, 58, 26],
    [12, 44, 4, 36, 14, 46, 6, 38], [60, 28, 52, 20, 62, 30, 54, 22],
    [3, 35, 11, 43, 1, 33, 9, 41], [51, 19, 59, 27, 49, 17, 57, 25],
    [15, 47, 7, 39, 13, 45, 5, 37], [63, 31, 55, 23, 61, 29, 53, 21],
]

BLUE = {
    "light": dict(card="#FFFFFF", raised="#F7F9FD", ink="#0D1530", soft="#45506E", faint="#626D8A", line="rgb(13 21 48 / .12)",
                  accent="#2450C8", onAccent="#F4F7FF", haze=["#E3E9F4", "#BDCBE8", "#8AA8EA", "#4C78E2", "#2450C8"]),
    "dark": dict(card="#131A30", raised="#1B2440", ink="#EAF0FF", soft="#B3BEDB", faint="#8490B0", line="rgb(234 240 255 / .14)",
                 accent="#7C9FFF", onAccent="#0D1530", haze=["#0A0F1F", "#101A3A", "#172A66", "#2242A6", "#3460E0"]),
}
RED = {
    "light": dict(card="#FFFFFF", raised="#FBF6F3", ink="#2A0F0E", soft="#6E4A46", faint="#836762", line="rgb(42 15 14 / .12)",
                  accent="#D0312D", onAccent="#FFF6F2", haze=["#EFE2DE", "#D9BDB9", "#E59C8E", "#E3604F", "#D0312D"]),
    "dark": dict(card="#2A1614", raised="#361D1A", ink="#FBEDE8", soft="#D2B3AC", faint="#A48580", line="rgb(251 237 232 / .14)",
                 accent="#F0705C", onAccent="#2A0F0E", haze=["#1B0E0D", "#2B1513", "#4A1D19", "#8A2A23", "#C8372F"]),
}
NIGHT = dict(card="#1E153E", raised="#2A1D54", ink="#F6F0FF", soft="#E4DCFA", faint="#B3A5D6", line="rgb(246 240 255 / .14)",
             accent="#F6F0FF", onAccent="#140F24", haze=["#140F24", "#2A1D54", "#4E3896", "#8C68D6", "#F0B8C8"])


def uri(data: bytes, mime: str = "image/png") -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def png(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return uri(buf.getvalue())


def haze(ramp: list[str], width: int, height: int, tide=None) -> str:
    """The five-tone Bayer ramp, one pixel per cell. `tide` gives, per column, how many cells the ramp climbs."""
    cols, rows = -(-width // CELL), -(-height // CELL)
    tones = [tuple(int(h[i:i + 2], 16) for i in (1, 3, 5)) for h in ramp]
    img = Image.new("RGB", (cols, rows))
    for x in range(cols):
        climb = tide(x / (cols - 1)) if tide else rows
        for y in range(rows):
            f = 4 * max(0.0, (y - (rows - climb)) / max(1, climb - 1))
            base = min(3, int(f))
            img.putpixel((x, y), tones[base + (f - base > (BAYER[y & 7][x & 7] + .5) / 64)])
    return png(img)


def year_tide(low: float, high: float):
    """Square root scale, so the quiet weeks still show next to the busiest ones."""
    weeks = json.loads(YEAR.read_text())["weeks"]
    top = max(weeks) ** .5

    def tide(u: float) -> float:
        p = u * (len(weeks) - 1)
        i = min(int(p), len(weeks) - 2)
        t = p - i
        a, b = weeks[i] ** .5 / top, weeks[i + 1] ** .5 / top
        return low + (high - low) * (a + (b - a) * t)
    return tide


def refresh_year() -> None:
    year = json.loads(YEAR.read_text())["year"]
    url = f"https://github.com/users/devcelio/contributions?from={year}-01-01&to={year}-12-31"
    html = urllib.request.urlopen(url).read().decode()
    days = dict(re.findall(r'data-date="([\d-]+)" id="([^"]+)"', html))
    counts = dict(re.findall(r'for="(contribution-day[^"]+)"[^>]*>([\d,]+) contribution', html))
    weeks: dict[int, int] = {}
    today = datetime.date.today()
    for date, cell in days.items():
        day = datetime.date.fromisoformat(date)
        if day.year == year and day <= today:
            week = min(51, (day.timetuple().tm_yday - 1) // 7)
            weeks[week] = weeks.get(week, 0) + int(counts.get(cell, "0").replace(",", ""))
    values = [weeks[w] for w in sorted(weeks)]
    if not sum(values):
        sys.exit("no contributions found: GitHub probably changed the calendar markup")
    YEAR.write_text(json.dumps({"year": year, "total": sum(values), "weeks": values}, indent=2) + "\n")


def portrait() -> str:
    """The pixel portrait without its flat blue background."""
    img = Image.open(ART / "portrait.png").convert("RGBA")
    back, todo = img.getpixel((0, 0)), [(x, 0) for x in range(img.width)] + [(x, y) for x in (0, img.width - 1) for y in range(img.height)]
    while todo:
        x, y = todo.pop()
        if 0 <= x < img.width and 0 <= y < img.height and img.getpixel((x, y)) == back:
            img.putpixel((x, y), (0, 0, 0, 0))
            todo += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    return png(img)


ARROW = '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 11.5l7-7M5.5 4.5h6v6"/></svg>'

CSS = """
*{box-sizing:border-box;margin:0}
body{font:400 17px/26px "General Sans";color:var(--ink);-webkit-font-smoothing:antialiased;width:max-content}
.px{image-rendering:pixelated;display:block}
.fill{position:absolute;inset:auto auto 0 0}
h1{font-weight:500;letter-spacing:-.025em}
h2{font:500 30px/35px "General Sans";letter-spacing:-.02em}
.soft{color:var(--soft)} .small{font-size:15px;line-height:22px}
.mono{font:400 13px/18px "Geist Mono";color:var(--faint)}
.go{display:inline-flex;align-items:center;gap:6px;font-weight:500;font-size:16px;color:var(--accent)}
.panel{position:relative;overflow:hidden;border-radius:32px}
.box{background:var(--card);border:1px solid var(--line);border-radius:26px}
"""


def hero(c, small):
    w, h = (390, 500) if small else (846, 440)
    back = haze(c["haze"], w, h, year_tide(8, 72) if small else year_tide(10, 92))
    cols, rows = -(-w // CELL) * CELL, -(-h // CELL) * CELL
    size = 270 if small else 360
    text = "left:28px;right:28px;top:32px" if small else "left:48px;top:48px;width:450px"
    title = "44px/48px" if small else "72px/76px"
    return f"""<div id="shot" class="panel" style="width:{w}px;height:{h}px">
      <img class="px fill" src="{back}" style="width:{cols}px;height:{rows}px">
      <img class="px" src="{portrait()}" style="position:absolute;right:{0 if small else 24}px;bottom:0;width:{size}px;height:{size}px">
      <div style="position:absolute;{text}">
        <h1 style="font-size:{title.split('/')[0]};line-height:{title.split('/')[1]}">Celio Junior</h1>
        <p class="soft" style="margin-top:16px;font-size:{17 if small else 20}px;line-height:{26 if small else 30}px">Software engineering intern at Nubank, student at UNICAMP. I build a lot of cool stuff, a lot of weird stuff, and make videos about it.</p>
      </div>
    </div>"""


def product(c, small, name, icon, text, meta, link, stage, font="General Sans", weight=500):
    w = 390 if small else 846
    copy = f"""<div style="padding:{'24px' if small else '32px'};display:flex;flex-direction:column;align-items:flex-start;{'' if small else 'width:380px;'}font-family:'{font}'">
        {icon}<h2 style="font-family:'{font}';font-weight:{weight}">{name}</h2>
        <p class="soft" style="margin-top:12px">{text}</p>
        <p class="mono" style="margin-top:12px;{"font-family:'Nunito';font-size:15px" if font == 'Nunito' else ''}">{meta}</p>
        <span class="go" style="margin-top:{20 if small else 'auto'}{'px' if small else ''}">{link}{ARROW}</span></div>"""
    sw, sh = (w - 2, 280) if small else (464, 340)
    back = haze(c["haze"], sw, sh)
    pic = f"""<div style="position:relative;overflow:hidden;width:{sw}px;height:{sh}px;flex:none">
        <img class="px fill" src="{back}" style="width:{-(-sw // CELL) * CELL}px;height:{-(-sh // CELL) * CELL}px">{stage}</div>"""
    parts = pic + copy if small else copy + pic
    return f"""<div id="shot" class="box" style="width:{w}px;overflow:hidden;display:flex;{'flex-direction:column' if small else ''}">{parts}</div>"""


def posta(c, small):
    captions = [("Instagram", "What if your grandma's phone picked up with AI? I wired an old one to a voice assistant."),
                ("TikTok", "I made a landline talk back. Just listen."),
                ("YouTube", "Turning a 90s landline into an AI phone")]
    cards = "".join(f'<div style="background:{c["card"]};border:1px solid {c["line"]};border-radius:18px;padding:12px 16px"><p style="font-weight:500;font-size:15px;line-height:20px">{n}</p><p class="soft small" style="font-size:14px;line-height:20px">{t}</p></div>' for n, t in captions)
    pad = "left:24px;right:24px" if small else "left:56px;right:56px"
    stage = f'<div style="position:absolute;{pad};top:50%;transform:translateY(-50%);display:flex;flex-direction:column;gap:8px">{cards}</div>'
    icon = f'<img src="{uri((ART / "posta-icon.png").read_bytes())}" style="width:54px;height:54px;margin-bottom:20px">'
    return product(c, small, "Posta Mais", icon, "Takes one short video and writes the caption for each network. You review, it publishes.",
                   "iPhone app, in development", "postamais.app", stage)


def nimbo(c, small):
    bubble = "border-radius:18px;padding:10px 16px;font:400 15px/21px Nunito;position:absolute"
    left = 24 if small else 32
    k = 4 if not small else 3
    stage = f"""<p style="{bubble};left:{left}px;top:{24 if small else 32}px;background:#3C2A76;color:{c['ink']}">Why is the sky blue?</p>
      <p style="{bubble};left:{left}px;top:{76 if small else 88}px;width:{208 if small else 224}px;background:{c['card']};border:1px solid {c['line']};color:{c['soft']}">Air scatters the Sun's blue light the most, so it reaches you from everywhere.</p>
      <img class="px" src="{uri((ART / 'nimbo.png').read_bytes())}" style="position:absolute;right:{4 if small else 8}px;bottom:{16 if small else 24}px;width:{48 * k}px;height:{52 * k}px">"""
    return product(c, small, "Nimbo", "", "A tiny AI pet that runs on an ESP32 and lives on your keychain. You ask out loud, it answers.",
                   "Hardware and firmware, going open source", "nimbo.bot", stage, "Nunito", 300)


REPOS = {
    "resume-template": ("Resume Template", "Agent skills that write, tailor and compile clean LaTeX resumes.", "1.8k+ stars"),
    "supermnist-c": ("superMNIST-c", "A neural network written from scratch in C that reads handwritten digits.", "C"),
}


def row(c, small, first, last, name, text, meta):
    """One linked slice of the open source card: the slices stack with no gap, so together they read as one box."""
    pad = 24 if small else 32
    edge = f"1px solid {c['line']}"
    outer = f"width:{390 if small else 846}px;background:{c['card']};border:{edge};padding:{4 if first else 0}px {pad}px {4 if last else 0}px;"
    outer += "border-radius:" + ("26px 26px " if first else "0 0 ") + ("26px 26px;" if last else "0 0;")
    outer += ("" if first else "border-top:0;") + ("" if last else "border-bottom:0;")
    line = "" if last else f"border-bottom:{edge};"
    arrow = f'<span style="color:{c["accent"]};display:flex">{ARROW}</span>'
    if small:
        return f"""<div id="shot" style="{outer}"><div style="padding:20px 0;{line}">
          <div style="display:flex;justify-content:space-between;align-items:center"><p style="font-weight:500;font-size:18px">{name}</p>{arrow}</div>
          <p class="soft" style="font-size:16px;line-height:24px;margin-top:4px">{text}</p><p class="mono" style="margin-top:8px">{meta}</p></div></div>"""
    return f"""<div id="shot" style="{outer}"><div style="padding:20px 0;{line}display:grid;grid-template-columns:152px 1fr 94px 16px;gap:16px;align-items:center">
      <p style="font-weight:500;white-space:nowrap">{name}</p><p class="soft" style="font-size:16px;line-height:24px">{text}</p><p class="mono" style="text-align:right">{meta}</p>{arrow}</div></div>"""


PATH = [
    ("Nubank", "Software engineering intern. Full stack on GenAI systems in Clojure and TypeScript, live in five countries.", "2026 to now"),
    ("ioasys", "Software engineering intern. Core developer of Inhotim's native iPhone app, in Swift.", "2025"),
    ("ROBOCAMP", "Co-founder and president of UNICAMP's robotics club. A seven-week bootcamp for 60 students.", "Leadership"),
    ("UNICAMP", "Information Systems. Research on a neural network running on an FPGA, and teaching assistant for C and operating systems.", "2023 to 2027"),
]


def path(c, small):
    items = ""
    for i, (where, text, when) in enumerate(PATH):
        line = "" if i == len(PATH) - 1 else f"border-bottom:1px solid {c['line']};"
        if small:
            items += f'<div style="padding:20px 0;{line}"><div style="display:flex;justify-content:space-between;align-items:baseline"><p style="font-weight:500;font-size:18px">{where}</p><p class="mono">{when}</p></div><p class="soft" style="font-size:16px;line-height:24px;margin-top:4px">{text}</p></div>'
        else:
            items += f'<div style="padding:20px 0;{line}display:grid;grid-template-columns:152px 1fr 110px;gap:16px;align-items:baseline"><p style="font-weight:500">{where}</p><p class="soft" style="font-size:16px;line-height:24px">{text}</p><p class="mono" style="text-align:right">{when}</p></div>'
    return f'<div id="shot" class="box" style="width:{390 if small else 846}px;padding:4px {24 if small else 32}px">{items}</div>'


LINKS = {"site": "devcelio.net", "linkedin": "LinkedIn", "instagram": "Instagram", "youtube": "YouTube", "tiktok": "TikTok", "x": "X", "email": "Email"}


def pill(c, name, primary):
    look = f"background:{c['accent']};color:{c['onAccent']};border:1px solid transparent" if primary else f"background:{c['card']};border:1px solid {c['line']}"
    return f'<div id="shot" style="{look};height:44px;border-radius:999px;padding:0 20px;display:flex;align-items:center;gap:8px;font-weight:500;font-size:16px">{name}{ARROW if primary else ""}</div>'


def jobs():
    for theme in ("light", "dark"):
        for small in (False, True):
            tag = f"{'-small' if small else ''}-{theme}"
            blue, red = BLUE[theme], RED[theme]
            yield f"hero{tag}", blue, hero(blue, small), small
            yield f"posta-mais{tag}", red, posta(red, small), small
            yield f"path{tag}", blue, path(blue, small), small
            for i, (slug, data) in enumerate(REPOS.items()):
                yield f"repos/{slug}{tag}", blue, row(blue, small, i == 0, i == len(REPOS) - 1, *data), small
            if theme == "dark":
                yield f"nimbo{'-small' if small else ''}", NIGHT, nimbo(NIGHT, small), small
        for i, (slug, name) in enumerate(LINKS.items()):
            yield f"links/{slug}-{theme}", BLUE[theme], pill(BLUE[theme], name, i == 0), True


def publish(name: str, data: bytes) -> None:
    """Put a hash of the content in the file name and point the README at it: GitHub caches images by address."""
    path = f"{name}.{hashlib.sha256(data).hexdigest()[:8]}.png"
    readme = ROOT / "README.md"
    text, found = re.subn(rf"\./imgs/{re.escape(name)}(\.[0-9a-f]{{8}})?\.png", f"./imgs/{path}", readme.read_text())
    if not found:
        sys.exit(f"README.md does not use {name}")
    for old in (OUT / name).parent.glob(f"{Path(name).name}.*png"):
        old.unlink()
    (OUT / path).parent.mkdir(parents=True, exist_ok=True)
    (OUT / path).write_bytes(data)
    readme.write_text(text)


def main() -> None:
    if "--year" in sys.argv:
        refresh_year()
    fonts = Path(os.environ["FONTS"])
    faces = [("General Sans", w, fonts / f"general-sans-{w}.woff2") for w in (400, 500)]
    faces += [("Geist Mono", 400, fonts / "geist-mono-400.woff2"), ("Nunito", "200 900", Path(os.environ["NUNITO"]))]
    css = "".join(f'@font-face{{font-family:"{f}";font-weight:{w};src:url({uri(p.read_bytes(), "font/woff2")})}}' for f, w, p in faces) + CSS
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        pages = {s: browser.new_page(device_scale_factor=s, viewport={"width": 900, "height": 800}) for s in (2, 3)}
        for name, c, html, small in jobs():
            page = pages[3 if small else 2]
            root = ";".join(f"--{k}:{v}" for k, v in c.items() if k != "haze")
            page.set_content(f"<style>{css}:root{{{root}}}</style>{html}")
            page.evaluate("document.fonts.ready")
            shot = page.locator("#shot").screenshot(omit_background=True)
            buf = io.BytesIO()
            Image.open(io.BytesIO(shot)).save(buf, "PNG", optimize=True)
            publish(name, buf.getvalue())
        browser.close()


if __name__ == "__main__":
    main()
