from __future__ import annotations

from . import pii_patterns as pii
from .ocr import OCR_AVAILABLE
from .signature import PYPDF_AVAILABLE, has_pdf_digital_signature
from .text_extract import extract_text
from .visual_signature import SIGNATURE_DETECT_AVAILABLE, detect_visual_signature
from ..models import ContentFinding

PHONENUMBERS_AVAILABLE = pii.PHONENUMBERS_AVAILABLE

# Toggle groups exposed to the CLI/web UI (--content-categories). Each maps
# to one or more of the fine-grained pii_patterns detectors; ContentFinding
# itself always carries the fine-grained category (email/phone/tc_kimlik/...)
# regardless of which group turned it on, so the report can group precisely.
ALL_CATEGORIES = ["tc_kimlik", "email_phone", "iban_card", "address_dob", "signature", "secrets", "infra"]

_CONTEXT_RADIUS = 30


def missing_dependencies(categories: set[str]) -> list[str]:
    """Optional dependencies not installed that would improve content-scan
    coverage for the requested categories — used to log one clear warning
    instead of silently under-reporting."""
    missing = []
    if not PYPDF_AVAILABLE:
        missing.append("pypdf (PDF text extraction + PDF digital-signature check)")
    if "email_phone" in categories and not PHONENUMBERS_AVAILABLE:
        missing.append("phonenumbers (phone number detection)")
    if not OCR_AVAILABLE:
        missing.append(
            "pytesseract/Wand (OCR fallback for scanned/image-only PDF pages — optional, "
            "also needs Tesseract, ImageMagick, and Ghostscript installed system-wide)"
        )
    return missing


def missing_visual_signature_dependencies() -> list[str]:
    """What the visual signature check itself needs to run. Separate from
    missing_dependencies(): pypdf and OCR only widen content scanning, so
    their absence must not switch this check off."""
    if SIGNATURE_DETECT_AVAILABLE:
        return []
    return ["signature-detect (visual signature detection — also needs ImageMagick "
            "and Ghostscript installed system-wide, not just the pip package)"]


def _context(text: str, start: int, end: int, masked: str) -> str:
    lo = max(0, start - _CONTEXT_RADIUS)
    hi = min(len(text), end + _CONTEXT_RADIUS)
    before = text[lo:start].replace("\n", " ").strip()
    after = text[end:hi].replace("\n", " ").strip()
    snippet = f"…{before} [{masked}] {after}…"
    return " ".join(snippet.split())


def _mask_all(text: str, matches: list[pii.RawMatch]) -> tuple[str, dict[int, tuple[int, int]]]:
    """The text with every sensitive value already masked, and where each
    match sits in it. A context is cut from this copy, so the text around
    one ID number can't show the next one in the list unmasked."""
    spans: dict[int, tuple[int, int]] = {}
    out: list[str] = []
    pos = shift = 0
    for i, m in sorted(enumerate(matches), key=lambda im: (im[1].start, -im[1].end)):
        if m.start < pos:  # overlaps a value already masked: it is inside that one
            spans[i] = (m.start + shift, min(m.end, pos) + shift)
            continue
        replacement = m.masked if m.raw != m.masked else text[m.start:m.end]
        out.append(text[pos:m.start])
        new_start = m.start + shift
        out.append(replacement)
        shift += len(replacement) - (m.end - m.start)
        spans[i] = (new_start, new_start + len(replacement))
        pos = m.end
    out.append(text[pos:])
    return "".join(out), spans


def scan_document(local_path: str, filetype: str, *, categories: set[str]) -> list[ContentFinding]:
    """Best-effort scan of one downloaded document's body text for personal
    data (PII) and signature hints. Opt-in (see ScanConfig.scan_content) and
    heuristic by nature — every hit here needs a human to verify it, not a
    confirmed leak the way a metadata-tag finding is.

    `document_url` on the returned findings is left blank; the caller (see
    pipeline.py) fills it in, since this function only knows the local file.
    """
    findings: list[ContentFinding] = []
    text = extract_text(local_path, filetype)

    if not text:
        # No extractable text (missing dependency, scanned/image-only PDF,
        # unsupported legacy format, ...) — a PDF can still be structurally
        # signed even with no extractable text, so that check runs anyway.
        if "signature" in categories and filetype.lower() == "pdf" and has_pdf_digital_signature(local_path):
            findings.append(ContentFinding(
                document_url="", category="signature",
                masked_value="digitally signed (PDF /Sig field)", context="",
            ))
        return findings

    matches: list[pii.RawMatch] = []
    if "tc_kimlik" in categories:
        matches += pii.find_tc_kimlik(text)
    if "email_phone" in categories:
        matches += pii.find_emails(text)
        matches += pii.find_phones(text)
    if "iban_card" in categories:
        matches += pii.find_ibans(text)
        matches += pii.find_credit_cards(text)
    if "address_dob" in categories:
        matches += pii.find_dob_hints(text)
        matches += pii.find_address_hints(text)
    if "secrets" in categories:
        matches += pii.find_secrets(text)
    if "infra" in categories:
        matches += pii.find_cloud_links(text)
        matches += pii.find_internal_hosts(text)

    keywords = pii.find_signature_keywords(text) if "signature" in categories else []
    masked_text, spans = _mask_all(text, matches + keywords)

    for i, m in enumerate(matches):
        start, end = spans[i]
        findings.append(ContentFinding(
            document_url="", category=m.category, masked_value=m.masked,
            context=_context(masked_text, start, end, m.masked),
        ))

    if "signature" in categories:
        for j, m in enumerate(keywords, start=len(matches)):
            start, end = spans[j]
            findings.append(ContentFinding(
                document_url="", category="signature",
                masked_value=f'keyword: "{m.masked}"',
                context=_context(masked_text, start, end, m.masked),
            ))
        if filetype.lower() == "pdf" and has_pdf_digital_signature(local_path):
            findings.append(ContentFinding(
                document_url="", category="signature",
                masked_value="digitally signed (PDF /Sig field)", context="",
            ))

    return findings


__all__ = [
    "scan_document", "missing_dependencies", "missing_visual_signature_dependencies", "ALL_CATEGORIES",
    "PYPDF_AVAILABLE", "PHONENUMBERS_AVAILABLE",
    "SIGNATURE_DETECT_AVAILABLE", "detect_visual_signature",
]
