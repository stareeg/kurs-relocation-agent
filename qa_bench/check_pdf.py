#!/usr/bin/env python3
"""Check that a PDF has a real text layer.

Usage: uv run --no-project --with pypdf python qa_bench/data/check_pdf.py <path> [path ...]

Prints for each file: pages, text_pages (pages with >= MIN_CHARS chars), ratio.
Exit code 1 if any file fails the check (pages >= MIN_PAGES and ratio >= MIN_RATIO).
"""
import sys

from pypdf import PdfReader

MIN_PAGES = 5
MIN_CHARS = 200
MIN_RATIO = 0.90


def check(path):
    reader = PdfReader(path)
    n = len(reader.pages)
    text_pages = 0
    for page in reader.pages:
        try:
            txt = page.extract_text() or ""
        except Exception:
            txt = ""
        if len(txt.strip()) >= MIN_CHARS:
            text_pages += 1
    ratio = text_pages / n if n else 0.0
    return n, text_pages, ratio


def main(argv):
    ok = True
    for path in argv:
        try:
            n, t, r = check(path)
        except Exception as e:
            print(f"{path}\tpages=ERROR\ttext_pages=ERROR\tratio=ERROR\t({e})")
            ok = False
            continue
        good = n >= MIN_PAGES and r >= MIN_RATIO
        ok = ok and good
        print(f"{path}\tpages={n}\ttext_pages={t}\tratio={r:.3f}\t{'OK' if good else 'FAIL'}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main(sys.argv[1:])
