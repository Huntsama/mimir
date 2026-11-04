"""Pre-ingest check: scan corpus text for personal data before anything goes to a hosted model.

  python scripts/check_personal_data.py [corpus] [--blocklist scripts/blocklist.txt]

Checks, per file and line:
  - blocklist terms (one per line, case-insensitive, '#' comments; configurable with --blocklist or
    the MIMIR_BLOCKLIST environment variable; scripts/blocklist.txt is git-ignored, copy the example)
  - Belgian national numbers (YY.MM.DD-XXX.CC, or 11 digits that pass the mod-97 check)
  - email addresses
  - phone numbers (international +/00 prefix, or Belgian national format)

Output is "file:line (page N): kind: match", never the surrounding text. Exit code 1 on any hit, 0 if clean.
Institutional emails and lawyers' addresses in rulings may legitimately hit: review them, nothing is deleted.
"""
import argparse
import os
import re
import sys
from pathlib import Path

TEXT_EXT = {".txt", ".md", ".csv", ".json"}
HERE = Path(__file__).resolve().parent

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
NATIONAL_FMT = re.compile(r"(?<!\d)\d{2}\.\d{2}\.\d{2}-\d{3}\.\d{2}(?!\d)")
ELEVEN = re.compile(r"(?<![\d.])\d{2}[ .-]?\d{2}[ .-]?\d{2}[ .-]?\d{3}[ .-]?\d{2}(?![\d.])")
PHONE_INTL = re.compile(r"(?<![\w+])(?:\+|00)\d{2}[\s./-]?\(?0?\)?\d(?:[\s./-]?\d){7,9}(?!\d)")
PHONE_BE = re.compile(r"(?<![\d.])0\d{1,2}[\s./-]\d{2,3}(?:[\s./-]?\d{2}){2,3}(?!\d)")


def valid_national(digits: str) -> bool:
    """Belgian national number checksum; people born from 2000 on use a leading 2 in the checksum."""
    base, check = int(digits[:9]), int(digits[9:])
    return 97 - base % 97 == check or 97 - (2_000_000_000 + base) % 97 == check


def load_blocklist(path):
    if not path or not Path(path).is_file():
        return []
    terms = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            terms.append(re.compile(re.escape(line), re.I))
    return terms


def read_units(path: Path):
    """Yield (page, text) units for a file: one per PDF page, or the whole text file as page None."""
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader
        for n, page in enumerate(PdfReader(str(path)).pages, 1):
            yield n, page.extract_text() or ""
    else:
        yield None, path.read_text(encoding="utf-8", errors="replace")


def scan_text(text: str, blocklist):
    """Return [(line_no, kind, match)] for one block of text."""
    hits = []
    for no, line in enumerate(text.splitlines(), 1):
        for rx in blocklist:
            hits += [(no, "blocklist", m.group()) for m in rx.finditer(line)]
        hits += [(no, "national number", m.group()) for m in NATIONAL_FMT.finditer(line)]
        for m in ELEVEN.finditer(line):
            digits = re.sub(r"\D", "", m.group())
            if not NATIONAL_FMT.fullmatch(m.group()) and valid_national(digits):
                hits.append((no, "national number", m.group()))
        hits += [(no, "email", m.group()) for m in EMAIL.finditer(line)]
        seen = set()
        for rx in (PHONE_INTL, PHONE_BE):
            for m in rx.finditer(line):
                if m.span() not in seen and not NATIONAL_FMT.fullmatch(m.group()):
                    seen.add(m.span())
                    hits.append((no, "phone", m.group()))
    return hits


def scan_file(path: Path, blocklist):
    out = []
    for page, text in read_units(path):
        out += [(page, *h) for h in scan_text(text, blocklist)]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", nargs="?", default=str(HERE.parent / "corpus"))
    ap.add_argument("--blocklist", default=os.getenv("MIMIR_BLOCKLIST", str(HERE / "blocklist.txt")))
    args = ap.parse_args(argv)

    blocklist = load_blocklist(args.blocklist)
    if not blocklist:
        print(f"note: no blocklist terms loaded from {args.blocklist}", file=sys.stderr)
    files = sorted(p for p in Path(args.folder).rglob("*") if p.is_file() and (p.suffix.lower() in TEXT_EXT or p.suffix.lower() == ".pdf"))
    total = 0
    for f in files:
        for page, no, kind, match in scan_file(f, blocklist):
            where = f"{f}:{no}" + (f" (page {page})" if page else "")
            print(f"{where}: {kind}: {match}")
            total += 1
    print(f"{len(files)} files scanned, {total} hits", file=sys.stderr)
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
