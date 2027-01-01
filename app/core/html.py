"""Formatted text (HTML) that is safe to show: product descriptions (docs/rich-descriptions-design.md, H-2).

Everything saved goes through ``clean``. It keeps text styles, headings, paragraphs, lists, tables and links, and
removes everything else: scripts, forms, embedded pages, pictures (H-3), event handlers and unsafe links. What is kept
is plain HTML that Shopify and the marketplaces accept (H-7).
"""

import re
from html import escape

import nh3

TAGS = set(
    "p br hr div span "
    "strong b em i u s strike del sub sup mark "
    "h1 h2 h3 h4 h5 h6 blockquote "
    "ul ol li "
    "table caption colgroup col thead tbody tfoot tr th td "
    "a".split()
)
ATTRIBUTES = {
    "*": {"style"},
    "a": {"href", "title"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan", "scope"},
    "col": {"span"},
    "colgroup": {"span"},
    "ol": {"start"},
}
STYLES = {"color", "background-color", "text-align"}
# Text counts as HTML only when it has a real HTML tag, so plain text such as "size <M>" keeps its line breaks.
_HTML_NAMES = TAGS | set(
    "img picture figure figcaption video audio source track script noscript style link meta iframe frame frameset "
    "object embed svg math form input button select option textarea label fieldset legend section article header "
    "footer nav main aside details summary pre code small big font center body html head title".split()
)
_TAG_RE = re.compile(r"<\s*/?\s*(" + "|".join(sorted(_HTML_NAMES, key=len, reverse=True)) + r")(?=[\s/>])", re.I)


def looks_like_html(text: str) -> bool:
    return bool(_TAG_RE.search(text))


def _paragraphs(text: str) -> str:
    """Plain text as paragraphs: a blank line starts a new one, a single line break is kept as <br>."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n"))]
    return "".join(f"<p>{escape(b).replace(chr(10), '<br>')}</p>" for b in blocks if b)


def clean(text: str | None) -> str | None:
    """Safe HTML for a description, or None when nothing is left."""
    if text is None:
        return None
    text = text.strip()
    if not text:
        return None
    html = text if looks_like_html(text) else _paragraphs(text)
    out = nh3.clean(
        html,
        tags=TAGS,
        attributes=ATTRIBUTES,
        url_schemes={"http", "https", "mailto"},
        url_relative="deny",
        link_rel="noopener noreferrer",
        filter_style_properties=STYLES,
    ).strip()
    out = re.sub(r'\s*style=""', "", out)
    return out if re.sub(r"<[^>]+>|&nbsp;|\s", "", out) or "<hr" in out else None
