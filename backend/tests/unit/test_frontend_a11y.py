"""Static HTML, CSS, and ES-module accessibility and CSP compliance unit tests."""

from html.parser import HTMLParser
from pathlib import Path

import pytest

_STATIC_DIR = Path(__file__).resolve().parents[2] / "app" / "static"
_STYLES_CSS = _STATIC_DIR / "styles.css"
_JS_DIR = _STATIC_DIR / "js"


class _A11yHTMLInspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.html_lang: str | None = None
        self.headings: list[int] = []
        self.landmarks: dict[str, str | None] = {}
        self.nav_aria_label: str | None = None
        self.skip_links: list[str] = []
        self.labels_for: set[str] = set()
        self.controls: list[tuple[str, str | None]] = []
        self.images: list[tuple[str | None, str | None]] = []
        self.status_live_modes: list[str | None] = []
        self.alert_live_modes: list[str | None] = []
        self.inline_style_found = False
        self.inline_event_found = False
        self.inline_script_found = False
        self._in_script_without_src = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        for key in attr_map:
            if key == "style":
                self.inline_style_found = True
            if key.startswith("on"):
                self.inline_event_found = True

        if tag == "html":
            self.html_lang = attr_map.get("lang")
        elif tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.headings.append(int(tag[1:]))
        elif tag in {"header", "nav", "main", "footer"}:
            self.landmarks[tag] = attr_map.get("id")
            if tag == "nav":
                self.nav_aria_label = attr_map.get("aria-label")
        elif tag == "a" and "skip-link" in (attr_map.get("class") or ""):
            if attr_map.get("href"):
                self.skip_links.append(attr_map["href"] or "")
        elif tag == "label":
            if attr_map.get("for"):
                self.labels_for.add(attr_map["for"] or "")
        elif tag in {"input", "select", "textarea"}:
            self.controls.append((tag, attr_map.get("id")))
        elif tag == "img":
            self.images.append((attr_map.get("src"), attr_map.get("alt")))
        elif tag == "script" and not attr_map.get("src"):
            self._in_script_without_src = True

        role = attr_map.get("role")
        if role == "status":
            self.status_live_modes.append(attr_map.get("aria-live"))
        elif role == "alert":
            self.alert_live_modes.append(attr_map.get("aria-live"))

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._in_script_without_src = False

    def handle_data(self, data: str) -> None:
        if self._in_script_without_src and data.strip():
            self.inline_script_found = True


@pytest.mark.parametrize("filename", ["index.html", "404.html"])
def test_html_accessibility_and_csp_hygiene(filename: str) -> None:
    html_text = (_STATIC_DIR / filename).read_text(encoding="utf-8")
    inspector = _A11yHTMLInspector()
    inspector.feed(html_text)

    assert inspector.html_lang == "en"
    assert inspector.headings.count(1) == 1
    for prev, nxt in zip(inspector.headings, inspector.headings[1:], strict=False):
        assert nxt - prev <= 1, f"Skipped heading level in {inspector.headings}"

    assert {"header", "nav", "main", "footer"} <= set(inspector.landmarks)
    assert inspector.landmarks["main"] == "main"
    assert inspector.nav_aria_label
    assert "#main" in inspector.skip_links

    if filename == "index.html":
        assert inspector.controls, "Expected form controls in index.html"
        assert "consent" in inspector.labels_for
        assert 'id="consent"' in html_text
        assert r'pattern="[A-Za-z0-9_.@\-]{3,64}"' in html_text
        assert 'href="#privacy"' in html_text
        assert 'href="#accessibility"' in html_text
        assert 'id="verify-dialog"' in html_text
        assert "<dialog" in html_text
        assert inspector.status_live_modes == ["polite"]
        assert inspector.alert_live_modes == ["assertive"]
    else:
        assert "Page not found" in html_text
        assert 'href="/#report"' in html_text

    for tag, control_id in inspector.controls:
        assert control_id, f"Control <{tag}> is missing an id attribute"
        assert control_id in inspector.labels_for, (
            f"Control <{tag} id='{control_id}'> has no matching <label for='{control_id}'>"
        )

    for src, alt in inspector.images:
        assert alt and alt.strip(), f"Image '{src}' must have non-empty alt text"

    assert inspector.inline_style_found is False
    assert inspector.inline_event_found is False
    assert inspector.inline_script_found is False


def test_css_and_js_wcag_and_csp_compliance() -> None:
    css = _STYLES_CSS.read_text(encoding="utf-8")
    assert ":focus-visible" in css
    assert "prefers-reduced-motion: reduce" in css
    assert "prefers-reduced-transparency" in css
    assert "prefers-contrast" in css
    assert "forced-colors" in css
    assert "@supports not (backdrop-filter" in css
    assert "prefers-color-scheme: dark" in css
    assert "max-width: 600px" in css

    vendor_dir = _STATIC_DIR / "vendor"
    assert vendor_dir.is_dir(), "Expected vendor directory for third-party effects"
    vendor_total_bytes = 0
    for entry in vendor_dir.iterdir():
        if entry.is_dir():
            assert (entry / "LICENSE").is_file(), f"Missing LICENSE in {entry}"
            vendor_total_bytes += sum(f.stat().st_size for f in entry.rglob("*") if f.is_file())
    assert vendor_total_bytes <= 30 * 1024, (
        f"Vendored assets {vendor_total_bytes}B exceed 30 KB limit"
    )
    assert 'id="shortcuts-dialog"' in (_STATIC_DIR / "index.html").read_text(encoding="utf-8")

    assert (_STATIC_DIR / "manifest.webmanifest").is_file()

    forbidden_js_patterns = (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "eval(",
        "new Function",
        "confirm(",
    )
    js_files = sorted([*_JS_DIR.rglob("*.js"), *vendor_dir.rglob("*.js")])
    assert {p.name for p in js_files} >= {
        "api.js",
        "dom.js",
        "components.js",
        "motion.js",
        "a11y-prefs.js",
        "labels.js",
        "shell.js",
        "shortcuts.js",
        "router.js",
        "app.js",
        "home.js",
        "report.js",
        "report_media.js",
        "report_preview.js",
        "items.js",
        "item_detail.js",
        "matches.js",
        "verify.js",
        "pin.js",
        "handover.js",
        "trace.js",
        "notifications.js",
        "accessibility.js",
        "info.js",
    }
    combined_js = ""
    for js_path in js_files:
        source = js_path.read_text(encoding="utf-8")
        combined_js += "\n" + source
        line_count = len(source.splitlines())
        assert line_count < 300, f"{js_path.name} is {line_count} lines (must be < 300)"
        for pattern in forbidden_js_patterns:
            assert pattern not in source, (
                f"Forbidden DOM/CSP pattern '{pattern}' found in {js_path.name}"
            )

    assert "renderNotFoundView" in combined_js
    assert "renderPrivacyView" in combined_js
    assert '"privacy"' in combined_js
    assert '"accessibility"' in combined_js
    assert "Page not found" in combined_js
    assert "#report" in combined_js
