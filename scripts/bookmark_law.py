#!/usr/bin/env python3
"""
Auto-extract and inject hierarchical PDF bookmarks (Konsiderans, BAB, Bagian,
Paragraf, Penjelasan) for Indonesian legislation PDFs (iiijul.id/bookmarked-laws).
"""

import argparse
import json
import re
import sys

try:
    import fitz  # PyMuPDF
except ImportError:
    print("Error: pymupdf (fitz) is required. Install with: pip install pymupdf", file=sys.stderr)
    sys.exit(1)


HEADER_NOISE_RE = re.compile(
    r"^(PRESIDEN|FRESIDEN|REPUBLIK INDONESIA|REPUEUK INDONESIA|"
    r"MENTERI KEUANGAN|SK No \d+|-\s*\d+\s*-|\.{3,}|SALINAN)$",
    re.I,
)


def clean_line(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def extract_toc(doc) -> list:
    toc = [[1, "Konsiderans & Ketentuan Awal", 1]]
    in_penjelasan = False

    for pno in range(len(doc)):
        raw_lines = [clean_line(l) for l in doc[pno].get_text().splitlines() if clean_line(l)]
        lines = [l for l in raw_lines if not HEADER_NOISE_RE.match(l)]

        i = 0
        while i < len(lines):
            l = lines[i]

            if not in_penjelasan and re.match(r"^PENJELASAN$", l):
                nxt = " ".join(lines[i : i + 4])
                if any(k in nxt.upper() for k in ("UNDANG-UNDANG", "PERATURAN", "ATAS")):
                    in_penjelasan = True
                    toc.append([1, "PENJELASAN", pno + 1])
                    i += 1
                    continue

            if in_penjelasan:
                if re.match(r"^(I\.\s*)?UMUM$", l):
                    toc.append([2, "I. UMUM", pno + 1])
                elif re.match(r"^(II\.\s*)?PASAL DEMI PASAL$", l):
                    toc.append([2, "II. PASAL DEMI PASAL", pno + 1])
                i += 1
                continue

            if re.match(r"^BAB\s+[IVXLCDM]+$", l):
                parts = []
                j = i + 1
                while j < len(lines) and not re.match(r"^(Bagian|Paragraf|Pasal|Pasa1)\b", lines[j], re.I):
                    if lines[j].isupper() or re.match(r"^[A-Z0-9\s,\-\(\)\/\.]+$", lines[j]):
                        parts.append(lines[j])
                        j += 1
                    else:
                        break
                title = f"{l} — {' '.join(parts)}" if parts else l
                toc.append([1, title, pno + 1])
                i = j
                continue

            if re.match(r"^Bagian\s+[A-Za-z]+$", l, re.I):
                parts = []
                j = i + 1
                while j < len(lines) and not re.match(r"^(Paragraf|Pasal|Pasa1|BAB|Bagian)\b", lines[j], re.I):
                    if len(lines[j]) < 85 and not lines[j].endswith("."):
                        parts.append(lines[j])
                        j += 1
                    else:
                        break
                label = l[0].upper() + l[1:]
                title = f"{label} — {' '.join(parts)}" if parts else label
                toc.append([2, title, pno + 1])
                i = j
                continue

            if re.match(r"^Paragraf\s+\d+$", l, re.I):
                parts = []
                j = i + 1
                while j < len(lines) and not re.match(r"^(Pasal|Pasa1|BAB|Bagian|Paragraf)\b", lines[j], re.I):
                    if len(lines[j]) < 85 and not lines[j].endswith("."):
                        parts.append(lines[j])
                        j += 1
                    else:
                        break
                title = f"{l} — {' '.join(parts)}" if parts else l
                toc.append([3, title, pno + 1])
                i = j
                continue

            i += 1

    return toc


def main():
    parser = argparse.ArgumentParser(description="Auto-bookmark Indonesian legislation PDFs.")
    parser.add_argument("--input", required=True, help="Path to source PDF")
    parser.add_argument("--output", help="Path to write bookmarked PDF")
    parser.add_argument("--preview", action="store_true", help="Print extracted TOC hierarchy")
    parser.add_argument("--export-toc", help="Export extracted TOC to a JSON file for review/editing")
    parser.add_argument("--toc-json", help="Load verified TOC JSON instead of auto-extracting")
    parser.add_argument("--title", help="PDF metadata title")
    args = parser.parse_args()

    doc = fitz.open(args.input)
    text_pages = sum(1 for p in doc if len(p.get_text().strip()) > 30)
    print(f"Source: {args.input} | Pages: {len(doc)} | Searchable pages: {text_pages}/{len(doc)}")

    if args.toc_json:
        with open(args.toc_json, "r", encoding="utf-8") as f:
            toc = json.load(f)
    else:
        toc = extract_toc(doc)

    if args.export_toc:
        with open(args.export_toc, "w", encoding="utf-8") as f:
            json.dump(toc, f, indent=2, ensure_ascii=False)
        print(f"Exported {len(toc)} TOC entries to {args.export_toc}")

    if args.preview or not args.output:
        print(f"\n=== TOC PREVIEW ({len(toc)} entries) ===")
        for lvl, title, pg in toc:
            print(f"p.{pg:3d} | {'  ' * (lvl - 1)}{title}")

    if args.output:
        doc.set_toc(toc)
        if args.title:
            doc.set_metadata({
                "title": args.title,
                "author": "Republik Indonesia (Bookmarked by Julianda Rosyadi - iiijul.id)",
            })
        doc.save(args.output, garbage=3, deflate=True)
        doc.close()

        v = fitz.open(args.output)
        print(f"\nSaved & verified: {args.output} | Pages: {len(v)} | Bookmarks: {len(v.get_toc())}")
        v.close()
    else:
        doc.close()


if __name__ == "__main__":
    main()
