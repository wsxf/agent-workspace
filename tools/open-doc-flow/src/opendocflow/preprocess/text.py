"""Preprocess plain text, Markdown, HTML, CSV and TSV into ``prepared.html``.

All output is a self-contained UTF-8 HTML document consumed by LibreOffice
(writer).  HTML/Markdown input is sanitised offline: no scripts, no event
handlers, no remote resources, and local images are only referenced when they
resolve inside the source directory.
"""
from __future__ import annotations

import codecs
import csv
import html as html_lib
import io
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote, urlparse

import lxml.etree as etree
import lxml.html as lxml_html
import markdown as markdown_lib

from .. import config
from ..errors import PARSE_ERROR, InputNotFoundError, OdfError, UnsupportedFormatError
from ..models import (
    ContentManifest,
    ConvertOptions,
    DetectedFormat,
    PreprocessOutcome,
    WarningRecord,
)

try:  # Prefer the shared exception once errors.py exposes it.
    from ..errors import ParseError  # type: ignore[attr-defined]
except ImportError:  # pragma: no cover - fallback until shared ParseError lands

    class ParseError(OdfError):  # type: ignore[no-redef]
        code = PARSE_ERROR
        stage = "preprocess"
        default_message = "Failed to parse input text"


TEXT_FORMATS = {"txt", "md", "html", "csv", "tsv"}
FMT_ALIASES = {"markdown": "md", "htm": "html"}

MAX_CSV_ROWS = 20000
MAX_CSV_COLS = 200
MAX_MARKERS = 12
MARKER_CHARS_TEXT = 120
MARKER_CHARS_CELL = 100

_BLOCK_TAGS = {
    "p",
    "div",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "li",
    "td",
    "th",
    "pre",
    "blockquote",
    "caption",
    "dt",
    "dd",
    "figcaption",
    "section",
    "article",
    "header",
    "footer",
    "aside",
    "address",
}

_REMOVE_TAGS = (
    "script",
    "iframe",
    "object",
    "embed",
    "form",
    "input",
    "button",
    "base",
    "link",
    "frame",
    "frameset",
    "applet",
    "template",
    "noscript",
    "video",
    "audio",
    "source",
    "track",
    "svg",
)
_REMOVE_XPATH = " | ".join(f"//{tag}" for tag in _REMOVE_TAGS)

_ALLOWED_DATA_IMAGE_PREFIXES = (
    "data:image/png",
    "data:image/jpeg",
    "data:image/jpg",
    "data:image/gif",
    "data:image/webp",
    "data:image/bmp",
)

_BOMS: Tuple[Tuple[bytes, str], ...] = (
    (b"\x00\x00\xfe\xff", "utf-32"),
    (b"\xff\xfe\x00\x00", "utf-32"),
    (b"\xef\xbb\xbf", "utf-8-sig"),
    (b"\xff\xfe", "utf-16"),
    (b"\xfe\xff", "utf-16"),
)

_CSS_IMPORT_RE = re.compile(r"@import[^;]*;?", re.IGNORECASE | re.DOTALL)
_CSS_URL_RE = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)", re.IGNORECASE | re.DOTALL)


# ---------------------------------------------------------------------------
# CSS / document template
# ---------------------------------------------------------------------------


def font_family_css() -> str:
    """Build a CSS font-family stack from configured preferred fonts."""
    families: List[str] = []
    seen = set()
    for name in list(config.PREFERRED_CJK_FONTS) + list(config.PREFERRED_LATIN_FONTS):
        key = name.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        families.append(f'"{name.strip()}"')
    families.append("sans-serif")
    return ", ".join(families)


def base_css() -> str:
    """Stylesheet shared by every prepared HTML document."""
    stack = font_family_css()
    return "\n".join(
        [
            "html { font-size: 11pt; }",
            f"body {{ font-family: {stack}; line-height: 1.45; color: #111111; }}",
            "p { margin: 0 0 6pt 0; }",
            f"pre, pre.plain, .plain {{ font-family: {stack}; white-space: pre-wrap; word-wrap: break-word; }}",
            "code { font-family: inherit; }",
            "table { border-collapse: collapse; width: 100%; }",
            "td, th { border: 1px solid #999999; padding: 3px 5px; vertical-align: top; "
            "white-space: pre-wrap; word-break: break-word; }",
            "img { max-width: 100%; height: auto; }",
        ]
    )


def _wrap_document(body_html: str, title: str) -> str:
    esc_title = html_lib.escape(title or "", quote=True)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        f"<title>{esc_title}</title>\n"
        "<style>\n"
        f"{base_css()}\n"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        f"{body_html}\n"
        "</body>\n"
        "</html>\n"
    )


# ---------------------------------------------------------------------------
# Decoding
# ---------------------------------------------------------------------------


def _canonical_encoding(name: str) -> str:
    try:
        return codecs.lookup(name).name
    except LookupError:
        return name.lower()


def decode_text(data: bytes, encoding: str = "auto") -> Tuple[str, str]:
    """Decode bytes strictly and return ``(text, encoding_used)``.

    ``auto`` tries: BOM (utf-8-sig / utf-16 / utf-32) -> utf-8 -> gb18030 ->
    cp1252.  Never falls back to ``errors="replace"``; failure raises
    :class:`ParseError`.
    """
    if not isinstance(data, (bytes, bytearray)):
        raise ParseError("decode_text expects bytes input")
    raw = bytes(data)
    enc = (encoding or "auto").strip() or "auto"

    if enc.lower() != "auto":
        canonical = _canonical_encoding(enc)
        try:
            return raw.decode(enc), canonical
        except (LookupError, UnicodeDecodeError) as exc:
            raise ParseError(
                f"Failed to decode text with encoding {enc!r}: {exc}",
                details={"encoding": enc, "bytes": len(raw)},
            ) from exc

    for bom, name in _BOMS:
        if raw.startswith(bom):
            try:
                return raw.decode(name), _canonical_encoding(name)
            except UnicodeDecodeError as exc:
                raise ParseError(
                    f"Invalid {name} input despite BOM: {exc}",
                    details={"encoding": name, "bytes": len(raw)},
                ) from exc

    for name in ("utf-8", "gb18030", "cp1252"):
        try:
            return raw.decode(name), name
        except UnicodeDecodeError:
            continue

    raise ParseError(
        "Unable to decode text as utf-8, gb18030 or cp1252",
        details={"bytes": len(raw)},
    )


# ---------------------------------------------------------------------------
# HTML sanitising
# ---------------------------------------------------------------------------


def _strip_control_chars(value: str) -> str:
    return re.sub(r"[\x00-\x20\x7f]+", "", value or "")


def _url_scheme(value: str) -> str:
    cleaned = _strip_control_chars(value)
    match = re.match(r"^([A-Za-z][A-Za-z0-9+.\-]*):", cleaned)
    if not match:
        return ""
    scheme = match.group(1).lower()
    if len(scheme) == 1:  # e.g. "C:\path" is a path, not a scheme
        return ""
    return scheme


def _is_dangerous_url(value: str) -> bool:
    cleaned = _strip_control_chars(value).lower()
    if cleaned.startswith(("javascript:", "vbscript:")):
        return True
    if cleaned.startswith("data:"):
        return not cleaned.startswith(_ALLOWED_DATA_IMAGE_PREFIXES)
    return False


def _is_remote_url(value: str) -> bool:
    cleaned = _strip_control_chars(value).lower()
    if cleaned.startswith("//"):
        return True
    return _url_scheme(value) in ("http", "https", "ftp")


def _sanitize_css(css_text: str, notes: List[str]) -> str:
    """Remove remote ``@import`` and ``url(...)`` references from CSS."""
    removed = 0

    def _import_repl(_match: "re.Match[str]") -> str:
        nonlocal removed
        removed += 1
        return ""

    result = _CSS_IMPORT_RE.sub(_import_repl, css_text or "")

    def _url_repl(match: "re.Match[str]") -> str:
        nonlocal removed
        target = (match.group(2) or "").strip()
        cleaned = _strip_control_chars(target).lower()
        if cleaned.startswith(("http:", "https:", "//", "data:", "ftp:")):
            removed += 1
            return "none"
        return match.group(0)

    result = _CSS_URL_RE.sub(_url_repl, result)
    if removed:
        notes.append(f"sanitized style: removed {removed} remote url()/@import reference(s)")
    return result


def _resolve_local_image(
    src: str, base_dir: Optional[Path], allow_local_images: bool
) -> Optional[Path]:
    """Resolve an image src to an existing file strictly inside ``base_dir``."""
    if not allow_local_images or base_dir is None:
        return None
    candidate = (src or "").strip()
    if not candidate:
        return None
    scheme = _url_scheme(candidate)
    if scheme == "file":
        parsed = urlparse(candidate)
        if parsed.netloc not in ("", "localhost"):
            return None
        path_part = Path(unquote(parsed.path))
        if not path_part.is_absolute():
            return None
    elif scheme:
        return None
    else:
        cleaned = candidate.split("#", 1)[0].split("?", 1)[0]
        path_part = Path(unquote(cleaned))
        if not path_part.is_absolute():
            path_part = Path(base_dir) / path_part

    try:
        base_resolved = Path(base_dir).resolve()
        resolved = path_part.resolve()
        resolved.relative_to(base_resolved)
    except (OSError, ValueError):
        return None
    if not resolved.is_file():
        return None
    return resolved


def _drop_element(el: Any) -> None:
    try:
        if hasattr(el, "drop_tree"):
            el.drop_tree()
        elif el.getparent() is not None:
            el.getparent().remove(el)
    except Exception:
        pass


def sanitize_html(
    html_text: str,
    base_dir: Optional[Path],
    allow_local_images: bool = True,
) -> Tuple[str, List[str]]:
    """Sanitise untrusted HTML into a full UTF-8 document plus change notes."""
    notes: List[str] = []
    parser = lxml_html.HTMLParser(no_network=True, huge_tree=False, remove_comments=True)
    try:
        doc = lxml_html.document_fromstring(html_text or "", parser=parser)
    except (etree.ParserError, etree.XMLSyntaxError, ValueError):
        doc = lxml_html.document_fromstring("<html><body></body></html>", parser=parser)

    # 1. Drop forbidden element trees.
    element_counts: Dict[str, int] = {}
    for el in doc.xpath(_REMOVE_XPATH):
        tag = el.tag if isinstance(el.tag, str) else "unknown"
        element_counts[tag] = element_counts.get(tag, 0) + 1
        _drop_element(el)
    for tag, count in sorted(element_counts.items()):
        notes.append(f"removed <{tag}> x{count}")

    # 2. Drop all existing <meta> (refresh / legacy charset); ours is added below.
    meta_count = 0
    for el in doc.xpath("//meta"):
        meta_count += 1
        _drop_element(el)
    if meta_count:
        notes.append(f"removed <meta> x{meta_count}")

    # 3. Sanitise <style> elements.
    for style_el in doc.xpath("//style"):
        original = style_el.text or ""
        cleaned = _sanitize_css(original, notes)
        if cleaned != original:
            style_el.text = cleaned

    # 4. Sanitise attributes.
    attr_counts: Dict[str, int] = {}
    remote_images = 0
    local_images = 0
    dropped_src = 0

    def _bump(key: str) -> None:
        attr_counts[key] = attr_counts.get(key, 0) + 1

    for el in list(doc.iter()):
        if not isinstance(el.tag, str):
            continue
        tag = el.tag.lower()
        for name, value in list(el.attrib.items()):
            lname = name.lower()
            lvalue = value or ""
            if lname.startswith("on"):
                del el.attrib[name]
                _bump(f"event attribute ({lname})")
                continue
            if lname in ("srcdoc", "srcset", "formaction", "ping", "dynsrc", "lowsrc", "action"):
                del el.attrib[name]
                _bump(f"attribute ({lname})")
                continue
            if lname == "style":
                cleaned = _sanitize_css(lvalue, notes)
                if cleaned != lvalue:
                    el.attrib[name] = cleaned
                continue
            if lname in ("href", "xlink:href"):
                if _is_dangerous_url(lvalue):
                    del el.attrib[name]
                    _bump("unsafe href")
                elif tag != "a" and _is_remote_url(lvalue):
                    del el.attrib[name]
                    _bump("remote href")
                continue
            if lname in ("src", "background"):
                if tag == "img" and lname == "src":
                    cleaned_lower = _strip_control_chars(lvalue).lower()
                    if _is_dangerous_url(lvalue):
                        del el.attrib[name]
                        dropped_src += 1
                        continue
                    if cleaned_lower.startswith("data:"):
                        if cleaned_lower.startswith(_ALLOWED_DATA_IMAGE_PREFIXES):
                            continue
                        del el.attrib[name]
                        dropped_src += 1
                        continue
                    if _is_remote_url(lvalue):
                        del el.attrib[name]
                        remote_images += 1
                        continue
                    resolved = _resolve_local_image(lvalue, base_dir, allow_local_images)
                    if resolved is None:
                        del el.attrib[name]
                        dropped_src += 1
                        continue
                    try:
                        el.attrib[name] = resolved.as_uri()
                    except ValueError:
                        del el.attrib[name]
                        dropped_src += 1
                        continue
                    local_images += 1
                else:
                    if (
                        _is_dangerous_url(lvalue)
                        or _is_remote_url(lvalue)
                        or _strip_control_chars(lvalue).lower().startswith("data:")
                    ):
                        del el.attrib[name]
                        dropped_src += 1
                continue
            if lname == "poster":
                if _is_dangerous_url(lvalue) or _is_remote_url(lvalue):
                    del el.attrib[name]
                    _bump("remote attribute (poster)")

    if remote_images:
        notes.append(f"removed {remote_images} remote image reference(s)")
    if local_images:
        notes.append(f"rewrote {local_images} local image reference(s) to file URI")
    if dropped_src:
        notes.append(f"removed {dropped_src} local/unsafe image src attribute(s)")
    for key, count in sorted(attr_counts.items()):
        notes.append(f"removed {key} x{count}")

    # 5. Ensure head/body exist and inject our charset + base CSS first.
    head = doc.find("head")
    if head is None:
        head = etree.Element("head")
        doc.insert(0, head)
    body = doc.find("body")
    if body is None:
        etree.SubElement(doc, "body")

    meta = etree.Element("meta")
    meta.set("charset", "utf-8")
    style = etree.Element("style")
    style.text = base_css()
    head.insert(0, style)
    head.insert(0, meta)

    try:
        output = lxml_html.tostring(
            doc, encoding="unicode", method="html", doctype="<!DOCTYPE html>"
        )
    except Exception:
        output = lxml_html.tostring(doc, encoding="unicode", method="html")
    return output, notes


# ---------------------------------------------------------------------------
# Markers / text helpers
# ---------------------------------------------------------------------------


def _normalise_ws(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _sample_markers(values: List[str], limit: int, max_chars: int) -> List[str]:
    cleaned: List[str] = []
    seen = set()
    for raw in values:
        if raw is None:
            continue
        norm = _normalise_ws(raw)
        if not norm:
            continue
        marker = norm[:max_chars].strip()
        if not marker or marker in seen:
            continue
        seen.add(marker)
        cleaned.append(marker)
    if len(cleaned) <= limit:
        return cleaned
    if limit <= 1:
        return [cleaned[0]]
    indices = sorted(
        {int(round(i * (len(cleaned) - 1) / (limit - 1))) for i in range(limit)}
    )
    return [cleaned[i] for i in indices]


def _lines_from_text(text: str) -> List[str]:
    return [line for line in (text or "").splitlines()]


def _block_texts(root: Any) -> List[str]:
    """Extract visible block-level text chunks from a (sanitised) HTML tree."""
    blocks: List[Any] = []
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        tag = el.tag.lower()
        if tag not in _BLOCK_TAGS:
            continue
        if any(
            isinstance(child.tag, str) and child.tag.lower() in _BLOCK_TAGS
            for child in el.iterdescendants()
        ):
            continue
        blocks.append(el)

    chunks: List[str] = []
    for el in blocks:
        raw = el.text_content() or ""
        if el.tag.lower() == "pre":
            chunks.extend(raw.splitlines())
        else:
            chunks.append(raw)

    if not chunks:
        raw = root.text_content() or ""
        chunks.extend(raw.splitlines())
    return [chunk for chunk in (_normalise_ws(c) for c in chunks) if chunk]


def _markers_and_chars_from_html(
    html_text: str, max_chars: int
) -> Tuple[List[str], int]:
    parser = lxml_html.HTMLParser(no_network=True, huge_tree=False, remove_comments=True)
    try:
        doc = lxml_html.document_fromstring(html_text or "", parser=parser)
    except (etree.ParserError, etree.XMLSyntaxError, ValueError):
        return [], 0
    body = doc.find("body")
    root = body if body is not None else doc
    chunks = _block_texts(root)
    markers = _sample_markers(chunks, MAX_MARKERS, max_chars)
    text_chars = len("\n".join(_dedupe_in_order(chunks)))
    return markers, text_chars


def _dedupe_in_order(values: List[str]) -> List[str]:
    seen = set()
    result: List[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


# ---------------------------------------------------------------------------
# CSV / TSV
# ---------------------------------------------------------------------------


def _build_table_html(
    text: str, fmt: str
) -> Tuple[str, List[str], int, int, int, List[WarningRecord], List[str]]:
    delimiter = "," if fmt == "csv" else "\t"
    warnings: List[WarningRecord] = []
    notes: List[str] = []
    rows: List[List[str]] = []
    truncated_rows = False
    truncated_cols = False

    try:
        csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
    except (OverflowError, ValueError):  # pragma: no cover
        pass

    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    try:
        for row in reader:
            if not row:
                continue
            if len(rows) >= MAX_CSV_ROWS:
                truncated_rows = True
                break
            if len(row) > MAX_CSV_COLS:
                truncated_cols = True
                row = row[:MAX_CSV_COLS]
            rows.append(row)
    except csv.Error as exc:
        raise ParseError(
            f"Failed to parse {fmt.upper()} input: {exc}",
            details={"format": fmt},
        ) from exc

    if truncated_rows:
        message = f"{fmt.upper()} input truncated to {MAX_CSV_ROWS} rows"
        warnings.append(
            WarningRecord(code="CSV_ROWS_TRUNCATED", stage="preprocess", message=message)
        )
        notes.append(message)
    if truncated_cols:
        message = f"{fmt.upper()} rows truncated to {MAX_CSV_COLS} columns"
        warnings.append(
            WarningRecord(code="CSV_COLS_TRUNCATED", stage="preprocess", message=message)
        )
        notes.append(message)

    parts: List[str] = ["<table>"]
    if rows:
        header_cells = "".join(
            f"<th>{html_lib.escape(cell, quote=True)}</th>" for cell in rows[0]
        )
        parts.append(f"<thead><tr>{header_cells}</tr></thead>")
        if len(rows) > 1:
            parts.append("<tbody>")
            for row in rows[1:]:
                cells = "".join(
                    f"<td>{html_lib.escape(cell, quote=True)}</td>" for cell in row
                )
                parts.append(f"<tr>{cells}</tr>")
            parts.append("</tbody>")
    parts.append("</table>")

    candidates: List[str] = []
    for row in rows:
        for cell in row:
            candidates.extend((cell or "").splitlines())
    markers = _sample_markers(candidates, MAX_MARKERS, MARKER_CHARS_CELL)
    row_count = len(rows)
    col_count = max((len(row) for row in rows), default=0)
    text_chars = sum(len(cell) for row in rows for cell in row)
    return "\n".join(parts), markers, row_count, col_count, text_chars, warnings, notes


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


def _resolve_format(detected: Optional[DetectedFormat], source: Path) -> str:
    raw = ""
    if detected is not None:
        raw = str(getattr(detected, "fmt", "") or "").strip().lower()
    if not raw:
        raw = source.suffix.lower().lstrip(".")
    raw = FMT_ALIASES.get(raw, raw)
    if raw not in TEXT_FORMATS:
        raise UnsupportedFormatError(
            f"Unsupported text format: {raw or '<unknown>'!r}",
            details={"format": raw, "source": str(source)},
        )
    return raw


def preprocess_text(
    source: Path,
    detected: DetectedFormat,
    workdir: Path,
    options: ConvertOptions,
) -> PreprocessOutcome:
    """Prepare txt/md/html/csv/tsv input as ``workdir/prepared.html``."""
    source = Path(source)
    workdir = Path(workdir)
    if not source.exists():
        raise InputNotFoundError(f"Input not found: {source}", details={"path": str(source)})
    workdir.mkdir(parents=True, exist_ok=True)

    fmt = _resolve_format(detected, source)
    data = source.read_bytes()
    text, encoding_used = decode_text(data, getattr(options, "encoding", "auto") or "auto")

    options_title = getattr(options, "title", None)
    title = options_title or source.stem
    warnings: List[WarningRecord] = []
    manifest_notes: List[str] = [f"encoding={encoding_used}"]
    notes: List[str] = [f"encoding={encoding_used}", f"format={fmt}"]
    line_count = len(text.splitlines())

    if fmt == "txt":
        body = f'<pre class="plain">{html_lib.escape(text, quote=False)}</pre>'
        html_out = _wrap_document(body, title)
        kind = "text"
        markers = _sample_markers(_lines_from_text(text), MAX_MARKERS, MARKER_CHARS_TEXT)
        text_chars = len(text)
        layout: Dict[str, Any] = {
            "encoding": encoding_used,
            "charset": "utf-8",
            "line_count": line_count,
        }
    elif fmt == "md":
        rendered = markdown_lib.markdown(
            text, extensions=["extra", "tables", "fenced_code", "sane_lists"]
        )
        fragment = f"<title>{html_lib.escape(title, quote=True)}</title>\n{rendered}"
        html_out, sanitize_notes = sanitize_html(
            fragment, base_dir=source.parent, allow_local_images=True
        )
        notes.extend(sanitize_notes)
        manifest_notes.extend(sanitize_notes)
        kind = "markdown"
        markers, text_chars = _markers_and_chars_from_html(html_out, MARKER_CHARS_TEXT)
        layout = {
            "encoding": encoding_used,
            "charset": "utf-8",
            "line_count": line_count,
        }
    elif fmt == "html":
        html_out, sanitize_notes = sanitize_html(
            text, base_dir=source.parent, allow_local_images=True
        )
        notes.extend(sanitize_notes)
        manifest_notes.extend(sanitize_notes)
        kind = "html"
        markers, text_chars = _markers_and_chars_from_html(html_out, MARKER_CHARS_TEXT)
        layout = {
            "encoding": encoding_used,
            "charset": "utf-8",
            "line_count": line_count,
        }
    else:  # csv / tsv
        (
            table_html,
            markers,
            row_count,
            col_count,
            text_chars,
            csv_warnings,
            csv_notes,
        ) = _build_table_html(text, fmt)
        html_out = _wrap_document(table_html, title)
        warnings.extend(csv_warnings)
        manifest_notes.extend(csv_notes)
        notes.extend(csv_notes)
        kind = "csv"
        layout = {
            "encoding": encoding_used,
            "charset": "utf-8",
            "delimiter": "," if fmt == "csv" else "\t",
            "row_count": row_count,
            "col_count": col_count,
        }

    output_path = workdir / "prepared.html"
    tmp_path = output_path.with_name(output_path.name + ".tmp")
    tmp_path.write_text(html_out, encoding="utf-8")
    tmp_path.replace(output_path)

    manifest = ContentManifest(
        kind=kind,
        required_markers=markers,
        excluded_markers=[],
        layout_hints=layout,
        expected_pages=None,
        text_chars=text_chars,
        notes=manifest_notes,
    )
    return PreprocessOutcome(
        path=output_path,
        manifest=manifest,
        family="writer",
        backend=None,
        repairs=[],
        warnings=warnings,
        notes=notes,
    )
