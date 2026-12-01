"""Small text helpers shared by the UI modules."""
from __future__ import annotations

import re

_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+!|<>~])")
_AUTOLINK = re.compile(r"(https?|ftp|www)(:|\.)", re.IGNORECASE)


def md_escape(text) -> str:
    """Show user or model text literally inside Markdown.

    Item names are free text (typed, scanned or written by the model), so
    "**bold** [link](http://x)" or "<img ...>" must appear as typed, not as
    formatting, a link or an image (found in the 2026-11-30 bug test).
    """
    text = str(text if text is not None else "")
    # Gradio also turns bare web addresses into links: break "http://" and
    # "www." with an invisible zero-width space so a name never becomes one.
    text = _AUTOLINK.sub(lambda m: m.group(1) + "\u200b" + m.group(2), text)
    return _MD_SPECIAL.sub(r"\\\1", text)
