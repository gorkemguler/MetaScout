"""Content review of a scan's documents with InkScout.

MetaScout's own --scan-content flags patterns while it scans. A review goes
further: it reads every document a run found (fetching what MetaScout did
not download, from the archive when the site no longer serves it), checks
legacy Office files and scans, and writes a ranked, masked review queue
for a person or an AI assistant to verify. Findings written after that
review become a report with a direct link to each document
(`inkscout report`).

InkScout is an optional dependency: pip install 'metascout[review]'.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Callable

try:
    from inkscout import pipeline as _pipeline
    from inkscout import sheets as _sheets
    from inkscout import sources as _sources
    from inkscout.fetch import Fetcher as _Fetcher
    from inkscout.store import Store as _Store
    INKSCOUT_AVAILABLE = True
except ImportError:  # optional, see pyproject.toml [review]
    INKSCOUT_AVAILABLE = False

INSTALL_HINT = "pip install 'metascout[review]'  (or: pip install git+https://github.com/gorkemguler/InkScout.git)"


@dataclass
class ReviewResult:
    work_dir: str
    review_path: str
    documents: int
    read: int
    failed: int
    candidates: int
    visual: int


def run_review(report_dir: str, *, work_dir: str | None = None, archive: bool = True, sheets: bool = True,
               max_mb: int = 100, log: Callable[[str], None] = lambda _m: None) -> ReviewResult:
    """Review the documents listed in REPORT_DIR/report.json into WORK_DIR
    (default REPORT_DIR/review)."""
    if not INKSCOUT_AVAILABLE:
        raise RuntimeError(f"Content review needs InkScout: {INSTALL_HINT}")
    report_path = os.path.join(report_dir, "report.json")
    if not os.path.isfile(report_path):
        raise FileNotFoundError(f"No report.json in {report_dir!r}: run `metascout scan` with the JSON report on.")
    work = work_dir or os.path.join(report_dir, "review")
    store = _Store(work)
    added = _sources.from_metascout(store, report_path)
    log(f"Review: {added} document(s) from the scan")
    store.save()
    todo = [r for r in store.docs.values() if not store.file_path(r).exists()]
    if todo:
        log(f"Review: fetching {len(todo)} document(s)")
        _Fetcher(store, max_mb=max_mb, archive=archive).fetch_all(todo)
        store.save()
    _pipeline.analyse(store)
    store.save()
    queue = []
    if sheets and _sheets.available():
        queue = _pipeline.render_sheets(store)
        store.save()
    review_path = _pipeline.write_review(store)
    docs = list(store.docs.values())
    read = [r for r in docs if r.get("chars") is not None]
    return ReviewResult(
        work_dir=work, review_path=str(review_path), documents=len(docs), read=len(read),
        failed=sum(1 for r in docs if r.get("error") and r.get("chars") is None),
        candidates=sum(1 for r in read if r.get("score", 0) > 0),
        visual=len(queue) if queue else sum(1 for r in read if r.get("scanned")),
    )
