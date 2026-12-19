"""Accessibility checks that need no browser: python -m tools a11y

* WCAG 2.1 contrast of the page's text colours on its backgrounds (4.5:1 for text, 3:1 for the
  focus ring), read from the CSS custom properties in web/style.css;
* index.html: a language, a skip link, a main landmark, zoom not blocked;
* web/app.js templates: every input, select and textarea has a label, every image has alt text,
  status messages are announced (role="status" / "alert" / aria-live).
"""

from __future__ import annotations

import re
from pathlib import Path

from .report import Check, emit

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"

# (foreground, background, what, minimum ratio)
PAIRS = [
    ("--ink", "--paper", "body text", 4.5), ("--ink-2", "--paper", "secondary text", 4.5),
    ("--ink-3", "--paper", "hints, table heads", 4.5), ("--ink-3", "--card", "hints in panels", 4.5),
    ("--ink-3", "--altyn-wash", "hints on your highlighted row", 4.5), ("--ink-3", "--kok-wash", "hints on teal wash", 4.5),
    ("--kok", "--paper", "links, money in", 4.5), ("--kok", "--card", "links in panels", 4.5),
    ("--qyzyl", "--card", "errors, money out", 4.5), ("--night", "--ink", "buttons", 4.5),
    ("--night", "--altyn", "vote button", 4.5), ("--ink", "--altyn-wash", "demo banner", 4.5),
    ("--night-mute", "--card", "input placeholders", 4.5),
    ("--night-ink", "--night", "home text (B4)", 4.5), ("--night-ink-2", "--night", "home secondary (B4)", 4.5),
    ("--night-mute", "--night", "home labels (B4)", 4.5), ("--pulse", "--night", "home found / focus (B4)", 4.5),
    ("--kok", "--paper", "focus ring", 3.0),
    ("--night-ink-2", "--surface", "text in banners and code codes", 4.5), ("--night-ink", "--surface-2", "code blocks", 4.5),
    ("--night-ink-2", "--surface-2", "verify block text", 4.5), ("--night-mute", "--surface-2", "verify block hints", 4.5),
    ("--pulse", "--wash", "status and chips on wash", 4.5), ("--pulse-out", "--wash-out", "flags on wash", 4.5),
    ("--pulse-out", "--night", "money out", 4.5), ("--night", "--pulse-hover", "button hover", 4.5),
    ("--night", "--hover", "button hover (neutral)", 4.5), ("--night-mute", "--surface", "hints in banners", 4.5),
    ("--in-1", "--paper", "strip: first stripe is visible", 3.0), ("--out-2", "--paper", "strip: spending stripes", 3.0),
]


THEMES = ("dark", "light")


def css_vars(css: str, theme: str = "dark") -> dict[str, str]:
    """Colour tokens of one theme: the [data-theme="..."] block (the dark one is also :root)."""
    block = re.search(r'(?::root,\s*)?\[data-theme="%s"\]\s*\{(.*?)\}' % theme, css, re.S)
    return dict(re.findall(r"(--[\w-]+)\s*:\s*(#[0-9A-Fa-f]{6})", block.group(1) if block else ""))


def luminance(hex_: str) -> float:
    r, g, b = (int(hex_.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def check_contrast(css: str) -> list[Check]:
    out = []
    for theme in THEMES:
        v = css_vars(css, theme)
        for fg, bg, what, need in PAIRS:
            a, b = v.get(fg, fg), v.get(bg, bg)
            if not (a.startswith("#") and b.startswith("#")):
                out.append(Check("FAIL", f"contrast ({theme}): {what}", f"{fg} or {bg} not found"))
                continue
            r = contrast(a, b)
            out.append(Check("PASS" if r >= need else "FAIL", f"contrast ({theme}): {what}",
                             f"{fg} on {bg}: {r:.2f}:1 (need {need}:1)"))
    return out


def check_html(html: str) -> list[Check]:
    viewport = re.search(r'name="viewport" content="([^"]+)"', html)
    zoom_ok = viewport is not None and not re.search(r"user-scalable\s*=\s*no|maximum-scale\s*=\s*1(?:\.0)?\b",
                                                     viewport.group(1))
    return [
        Check("PASS" if re.search(r'<html lang="[a-z]{2}"', html) else "FAIL", "page language set", "<html lang>"),
        Check("PASS" if 'class="skip"' in html and 'href="#main"' in html else "FAIL", "skip link to main content"),
        Check("PASS" if re.search(r'<main id="main"', html) else "FAIL", "main landmark"),
        Check("PASS" if zoom_ok else "FAIL", "zoom not blocked", viewport.group(1) if viewport else "no viewport"),
        Check("PASS" if 'aria-label="Language"' in html else "FAIL",
              "language switch is labelled", "nav aria-label, aria-pressed set by the script"),
    ]


def check_templates(js: str) -> list[Check]:
    unlabelled = []
    for m in re.finditer(r"<(input|select|textarea)\b([^>]*)>", js):
        attrs = m.group(2)
        if 'type="radio"' in attrs or "type=\"hidden\"" in attrs:
            continue  # radios sit inside <label class="chip">
        idm = re.search(r'id="([\w-]+)"', attrs)
        before = js[max(0, m.start() - 400):m.start()]
        wrapped = before.rfind("<label") > before.rfind("</label>")
        if not wrapped and not (idm and f'for="{idm.group(1)}"' in js) and "aria-label" not in attrs:
            unlabelled.append(idm.group(1) if idm else m.group(1))
    imgs = [m.group(0)[:40] for m in re.finditer(r"<img\b[^>]*>", js) if "alt=" not in m.group(0)]
    live = len(re.findall(r'role="(?:status|alert)"|aria-live="polite"', js))
    return [
        Check("FAIL" if unlabelled else "PASS", "form fields have labels", ", ".join(unlabelled) or "all labelled"),
        Check("FAIL" if imgs else "PASS", "images have alt text", ", ".join(imgs) or "all have alt"),
        Check("PASS" if live >= 5 else "WARN", "messages are announced", f"{live} live regions (status/alert)"),
        Check("PASS" if "prefers-reduced-motion" in js else "WARN", "reduced motion respected in scripts"),
    ]


def run_checks() -> list[Check]:
    css = (WEB / "style.css").read_text(encoding="utf-8")
    checks = check_contrast(css)
    checks.append(Check("PASS" if "prefers-reduced-motion" in css else "FAIL", "reduced motion respected in CSS"))
    checks.append(Check("PASS" if ":focus-visible" in css else "FAIL", "visible keyboard focus"))
    checks += check_html((WEB / "index.html").read_text(encoding="utf-8"))
    js = "\n".join((WEB / f).read_text(encoding="utf-8") for f in ("app.js", "compare.js") if (WEB / f).is_file())
    checks += check_templates("\n".join(line for line in js.splitlines() if not line.lstrip().startswith("//")))
    # tables wider than a phone scroll inside a region: it must be reachable by keyboard and named
    regions = re.findall(r'<div class="cmp-wrap"[^>]*>', js)
    bad = [r for r in regions if 'tabindex="0"' not in r or "aria-label" not in r]
    checks.append(Check("FAIL" if bad else "PASS", "scrollable tables are focusable and named",
                        f"{len(regions)} regions" if not bad else ", ".join(bad)))
    return checks


def main(argv: list[str] | None = None) -> int:
    return emit(run_checks(), title="Accessibility (static checks)")
