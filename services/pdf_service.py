"""ATS-friendly downloadable PDF generator for job-specific CVs and cover letters using PyMuPDF."""

import logging
import re
from typing import List, Tuple

import fitz  # PyMuPDF

logger = logging.getLogger("careerpilot.services.pdf")

_PAGE_WIDTH = 595.28   # A4 points
_PAGE_HEIGHT = 841.89  # A4 points
_MARGIN_X = 46.0
_MARGIN_TOP = 46.0
_MARGIN_BOTTOM = 44.0
_CONTENT_WIDTH = _PAGE_WIDTH - (2 * _MARGIN_X)


def _latin_safe(text: str) -> str:
    """Normalize typography so standard ATS-readable PDF fonts preserve clean characters."""
    replacements = {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2022": "-",
        "\u00b7": "|",
        "\u00a0": " ",
        "\u2026": "...",
    }
    cleaned = text or ""
    for src, dst in replacements.items():
        cleaned = cleaned.replace(src, dst)
    cleaned = re.sub(r"\*\*(.*?)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"__(.*?)__", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]*)`", r"\1", cleaned)
    return cleaned.encode("latin-1", "replace").decode("latin-1")


def _wrap_line(
    text: str,
    fontname: str,
    fontsize: float,
    max_width: float,
) -> List[str]:
    """Word-wrap a line to fit inside max_width points."""
    words = text.split()
    if not words:
        return [""]
    lines: List[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if fitz.get_text_length(candidate, fontname=fontname, fontsize=fontsize) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _classify_markdown_blocks(markdown_text: str) -> List[Tuple[str, str]]:
    """Parse structured CV/cover-letter markdown into ATS-friendly single-column blocks."""
    blocks: List[Tuple[str, str]] = []
    for raw_line in (markdown_text or "").splitlines():
        line = _latin_safe(raw_line).rstrip()
        stripped = line.strip()
        if not stripped:
            blocks.append(("spacer", ""))
        elif stripped.startswith("# "):
            blocks.append(("h1", stripped[2:].strip()))
        elif stripped.startswith("## "):
            blocks.append(("h2", stripped[3:].strip().upper()))
        elif stripped.startswith("### "):
            blocks.append(("h3", stripped[4:].strip()))
        elif re.match(r"^\s{2,}[-*]\s+", raw_line):
            blocks.append(("sub_bullet", f"- {stripped.lstrip('-* ').strip()}"))
        elif stripped.startswith(("- ", "* ")):
            blocks.append(("bullet", f"- {stripped[2:].strip()}"))
        elif re.match(r"^[-_*]{3,}$", stripped):
            blocks.append(("rule", ""))
        else:
            blocks.append(("body", stripped))
    return blocks


def render_text_to_pdf_bytes(
    title: str,
    subtitle: str,
    body_markdown: str,
    footer_note: str = "",
) -> bytes:
    """
    Render structured markdown into a clean, single-column, ATS-parseable PDF using PyMuPDF.
    No multi-column tables or floating boxes that break Applicant Tracking Systems.
    """
    doc = fitz.open()
    page = doc.new_page(width=_PAGE_WIDTH, height=_PAGE_HEIGHT)
    y = _MARGIN_TOP

    accent_color = (0.09, 0.25, 0.49)  # Clean Navy Slate
    text_color = (0.10, 0.12, 0.16)
    muted_color = (0.40, 0.45, 0.52)
    rule_color = (0.82, 0.85, 0.90)

    def ensure_space(needed_height: float) -> None:
        nonlocal page, y
        if y + needed_height > _PAGE_HEIGHT - _MARGIN_BOTTOM:
            page = doc.new_page(width=_PAGE_WIDTH, height=_PAGE_HEIGHT)
            y = _MARGIN_TOP

    blocks = _classify_markdown_blocks(body_markdown)
    # If body already begins with an H1 candidate name, use clean header styling directly;
    # otherwise print explicit document title first.
    has_leading_h1 = bool(blocks and blocks[0][0] == "h1")
    if not has_leading_h1 and title:
        safe_title = _latin_safe(title)
        for wrapped in _wrap_line(safe_title, "hebo", 16.5, _CONTENT_WIDTH):
            ensure_space(21.0)
            page.insert_text(
                fitz.Point(_MARGIN_X, y + 14),
                wrapped,
                fontname="hebo",
                fontsize=16.5,
                color=accent_color,
            )
            y += 21.0

    if subtitle and not has_leading_h1:
        safe_sub = _latin_safe(subtitle)
        for wrapped in _wrap_line(safe_sub, "helv", 9.5, _CONTENT_WIDTH):
            ensure_space(13.5)
            page.insert_text(
                fitz.Point(_MARGIN_X, y + 9),
                wrapped,
                fontname="helv",
                fontsize=9.5,
                color=muted_color,
            )
            y += 13.5
        y += 4.0
        page.draw_line(
            fitz.Point(_MARGIN_X, y),
            fitz.Point(_PAGE_WIDTH - _MARGIN_X, y),
            color=accent_color,
            width=1.0,
        )
        y += 12.0

    for idx_block, (kind, content) in enumerate(blocks):
        if kind == "spacer":
            y += 5.0
            continue
        if kind == "rule":
            ensure_space(10.0)
            page.draw_line(
                fitz.Point(_MARGIN_X, y + 4),
                fitz.Point(_PAGE_WIDTH - _MARGIN_X, y + 4),
                color=rule_color,
                width=0.6,
            )
            y += 9.0
            continue

        if kind == "h1":
            font, size, line_h, color, x_offset = ("hebo", 17.0, 22.0, accent_color, 0.0)
            if idx_block > 0:
                y += 4.0
        elif kind == "h2":
            ensure_space(22.0)
            y += 6.0
            page.insert_text(
                fitz.Point(_MARGIN_X, y + 11.0),
                content,
                fontname="hebo",
                fontsize=11.0,
                color=accent_color,
            )
            y += 14.5
            page.draw_line(
                fitz.Point(_MARGIN_X, y),
                fitz.Point(_PAGE_WIDTH - _MARGIN_X, y),
                color=rule_color,
                width=0.75,
            )
            y += 6.0
            continue
        elif kind == "h3":
            font, size, line_h, color, x_offset = ("hebo", 10.5, 14.5, text_color, 0.0)
            y += 3.0
        elif kind == "sub_bullet":
            font, size, line_h, color, x_offset = ("helv", 9.8, 13.8, text_color, 18.0)
        elif kind == "bullet":
            font, size, line_h, color, x_offset = ("helv", 9.8, 13.8, text_color, 8.0)
        else:
            font, size, line_h, color, x_offset = ("helv", 10.0, 14.0, text_color, 0.0)

        avail_w = _CONTENT_WIDTH - x_offset
        wrapped_lines = _wrap_line(content, font, size, avail_w)
        for idx, line_text in enumerate(wrapped_lines):
            ensure_space(line_h)
            indent = x_offset + (8.0 if kind in ("bullet", "sub_bullet") and idx > 0 else 0.0)
            page.insert_text(
                fitz.Point(_MARGIN_X + indent, y + size),
                line_text,
                fontname=font,
                fontsize=size,
                color=color,
            )
            y += line_h

    total_pages = len(doc)
    if total_pages > 1 or footer_note:
        safe_footer = _latin_safe(footer_note)
        for page_idx, p in enumerate(doc, start=1):
            footer_y = _PAGE_HEIGHT - 24.0
            if safe_footer:
                p.insert_text(
                    fitz.Point(_MARGIN_X, footer_y),
                    safe_footer,
                    fontname="helv",
                    fontsize=8.0,
                    color=muted_color,
                )
            if total_pages > 1:
                page_label = f"Page {page_idx} of {total_pages}"
                label_w = fitz.get_text_length(page_label, fontname="helv", fontsize=8.0)
                p.insert_text(
                    fitz.Point(_PAGE_WIDTH - _MARGIN_X - label_w, footer_y),
                    page_label,
                    fontname="helv",
                    fontsize=8.0,
                    color=muted_color,
                )

    pdf_bytes = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return pdf_bytes
