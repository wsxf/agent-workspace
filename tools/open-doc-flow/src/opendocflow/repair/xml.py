"""Safe XML byte sanitisation and strict well-formedness checks."""
from __future__ import annotations

import codecs
import re
from collections import Counter
from typing import List, Tuple

from lxml import etree

# XML 1.0 forbids these control characters. \t (0x09), \n (0x0A), \r (0x0D)
# are valid and must be preserved.
ILLEGAL_XML_BYTES = bytes(list(range(0x00, 0x09)) + [0x0B, 0x0C] + list(range(0x0E, 0x20)))
_ILLEGAL_BYTE_RE = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_ILLEGAL_CODEPOINTS = set(range(0x00, 0x09)) | {0x0B, 0x0C} | set(range(0x0E, 0x20))

_XML_DECL_ENC_RE = re.compile(
    br"^<\?xml\b[^>]*?\bencoding\s*=\s*([\"'])([^\"']+)\1",
    re.DOTALL,
)
_DOCTYPE_OPEN = b"<!doctype"


def has_illegal_control_chars(data: bytes) -> bool:
    """Return True when ``data`` contains characters illegal in XML 1.0."""
    if not data:
        return False
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        codec = "utf-16-le" if data.startswith(codecs.BOM_UTF16_LE) else "utf-16-be"
        try:
            text = data[2:].decode(codec, errors="ignore")
        except Exception:
            return False
        return any(ord(ch) in _ILLEGAL_CODEPOINTS for ch in text)
    return _ILLEGAL_BYTE_RE.search(data) is not None


def _strip_doctype(data: bytes) -> Tuple[bytes, int]:
    """Remove ``<!DOCTYPE ...>`` declarations, including internal subsets."""
    count = 0
    out = bytearray()
    n = len(data)
    lower = data.lower()
    i = 0
    while i < n:
        idx = lower.find(_DOCTYPE_OPEN, i)
        if idx == -1:
            out.extend(data[i:])
            break
        out.extend(data[i:idx])
        k = idx + len(_DOCTYPE_OPEN)
        bracket_depth = 0
        quote: bytes = b""
        while k < n:
            ch = data[k : k + 1]
            if quote:
                if ch == quote:
                    quote = b""
            else:
                if ch in (b'"', b"'"):
                    quote = ch
                elif ch == b"[":
                    bracket_depth += 1
                elif ch == b"]":
                    if bracket_depth > 0:
                        bracket_depth -= 1
                elif ch == b">" and bracket_depth == 0:
                    k += 1
                    break
            k += 1
        count += 1
        i = k
    if count == 0:
        return data, 0
    return bytes(out), count


def sanitize_xml_bytes(data: bytes) -> Tuple[bytes, List[str]]:
    """Clean recoverable issues from an XML part.

    Returns ``(new_bytes, rules)`` where ``rules`` describes each change made.
    Unrecoverable problems are left untouched so strict validation can reject
    the part instead of guessing content.
    """
    rules: List[str] = []
    cur = data

    # UTF-16 XML parts are rare in OOXML; handle them conservatively by
    # removing illegal code points and re-encoding with the same BOM.
    if cur.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        little = cur.startswith(codecs.BOM_UTF16_LE)
        codec = "utf-16-le" if little else "utf-16-be"
        bom = codecs.BOM_UTF16_LE if little else codecs.BOM_UTF16_BE
        try:
            text = cur[2:].decode(codec, errors="strict")
        except UnicodeDecodeError:
            return data, []
        removed = [ch for ch in text if ord(ch) in _ILLEGAL_CODEPOINTS]
        if removed:
            text = "".join(ch for ch in text if ord(ch) not in _ILLEGAL_CODEPOINTS)
            counts = Counter(f"U+{ord(ch):04X}" for ch in removed)
            detail = ",".join(f"{k}x{v}" for k, v in sorted(counts.items()))
            rules.append(f"removed_illegal_chars:{len(removed)}[{detail}]")
            cur = bom + text.encode(codec)
        return cur, rules

    if cur.startswith(codecs.BOM_UTF8):
        cur = cur[len(codecs.BOM_UTF8) :]
        rules.append("removed_utf8_bom")

    illegal_matches = _ILLEGAL_BYTE_RE.findall(cur)
    if illegal_matches:
        counts = Counter(b[0] for b in illegal_matches)
        cur = _ILLEGAL_BYTE_RE.sub(b"", cur)
        detail = ",".join(f"0x{byte:02x}x{cnt}" for byte, cnt in sorted(counts.items()))
        rules.append(f"removed_illegal_control_chars:{len(illegal_matches)}[{detail}]")

    # Only fix declaration/encoding mismatch when the document is pure ASCII,
    # which is valid UTF-8 regardless of the (ASCII-compatible) original.
    decl = _XML_DECL_ENC_RE.match(cur)
    if decl is not None:
        declared = decl.group(2).decode("ascii", errors="ignore").strip().lower()
        if declared not in ("utf-8", "utf8") and cur.isascii():
            start, end = decl.start(2), decl.end(2)
            cur = cur[:start] + b"utf-8" + cur[end:]
            rules.append(f"normalized_xml_declaration_encoding:{declared}->utf-8")

    cleaned, doctype_count = _strip_doctype(cur)
    if doctype_count:
        cur = cleaned
        rules.append(f"removed_doctype:{doctype_count}")

    return cur, rules


def is_well_formed_xml(data: bytes) -> bool:
    """Strictly validate XML bytes with a non-resolving, non-network parser."""
    if not data:
        return False
    parser = etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        huge_tree=False,
        recover=False,
        load_dtd=False,
        dtd_validation=False,
    )
    try:
        etree.fromstring(data, parser=parser)
        return True
    except (etree.XMLSyntaxError, ValueError, TypeError):
        return False
