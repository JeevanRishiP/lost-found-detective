"""Static HTML accessibility and CSP compliance unit tests."""

from html.parser import HTMLParser
from pathlib import Path

_INDEX_HTML = Path(__file__).resolve().parents[2] / "app" / "static" / "index.html"
_JS_DIR = Path(__file__).resolve().parents[2] / "app" / "static" / "js"


class _A11yHTMLInspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.html_lang: str | None = None
        self.h1_count = 0
        self.landmarks: set[str] = set()
        self.skip_links: list[str] = []
        self.labels_for: set[str] = set()
        self.controls: list[tuple[str, str | None]] = []
        self.role_status_count = 0
        self.role_alert_count = 0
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
        elif tag == "h1":
            self.h1_count += 1
        elif tag in {"header", "nav", "main", "footer"}:
            self.landmarks.add(tag)
        elif tag == "a" and "skip-link" in (attr_map.get("class") or ""):
            if attr_map.get("href"):
                self.skip_links.append(attr_map["href"] or "")
        elif tag == "label":
            if attr_map.get("for"):
                self.labels_for.add(attr_map["for"] or "")
        elif tag in {"input", "select", "textarea"}:
            self.controls.append((tag, attr_map.get("id")))
        elif tag == "script" and not attr_map.get("src"):
            self._in_script_without_src = True

        role = attr_map.get("role")
        if role == "status":
            self.role_status_count += 1
        elif role == "alert":
            self.role_alert_count += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._in_script_without_src = False

    def handle_data(self, data: str) -> None:
        if self._in_script_without_src and data.strip():
            self.inline_script_found = True


def test_index_html_accessibility_and_csp_hygiene() -> None:
    html_text = _INDEX_HTML.read_text(encoding="utf-8")
    inspector = _A11yHTMLInspector()
    inspector.feed(html_text)

    assert inspector.html_lang == "en"
    assert inspector.h1_count == 1
    assert {"header", "nav", "main", "footer"} <= inspector.landmarks
    assert "#main" in inspector.skip_links

    assert inspector.controls, "Expected form controls in index.html"
    for tag, control_id in inspector.controls:
        assert control_id, f"Control <{tag}> is missing an id attribute"
        assert control_id in inspector.labels_for, (
            f"Control <{tag} id='{control_id}'> has no matching <label for='{control_id}'>"
        )

    assert inspector.role_status_count == 1
    assert inspector.role_alert_count == 1
    assert inspector.inline_style_found is False
    assert inspector.inline_event_found is False
    assert inspector.inline_script_found is False


def test_js_modules_under_300_lines_and_no_inner_html() -> None:
    for name in ("api.js", "views.js", "app.js"):
        source = (_JS_DIR / name).read_text(encoding="utf-8")
        line_count = len(source.splitlines())
        assert line_count < 300, f"{name} is {line_count} lines (must be < 300)"
        assert "innerHTML" not in source
