#!/usr/bin/env python3
from __future__ import annotations
"""
Extract a structured JSON preview from a Bookmarked Laws PDF (Mode A single or Mode B consolidated).

Usage:
  python3 build_preview_json.py \
    --pdf <input.pdf> \
    --slug <slug> \
    --pdf-url <drive_share_url> \
    --out <output.json>
"""

import argparse
import json
import os
import re
from pathlib import Path
import fitz


HEADER_RE = re.compile(r"^iiijul\.id\s*·")
WATERMARK_RE = re.compile(r"^(?:DHendianto-BiroHukum.*|bookmark by julianda rosyadi.*)$", re.I)
SHORT_TITLE_RE = re.compile(
    r"^(UU ITE Konsolidasi|PMK 62/2023 Konsolidasi)\s*\(.*\)$"
)
BAB_RE = re.compile(r"^BAB\s+([IVXLCDM]+)$")
BAGIAN_RE = re.compile(r"^Bagian\s+(Pertama|Ke[a-z]+)(?:\s*[—-]\s*(.+))?$", re.IGNORECASE)
PARAGRAF_RE = re.compile(r"^Paragraf\s+(\d+)(?:\s*[—-]\s*(.+))?$", re.IGNORECASE)
TRAILING_PARAGRAF_RE = re.compile(r"\s+(Paragraf\s+\d+\s*[—-]\s*.+)$")
PASAL_RE = re.compile(r"^(Pasal\s+\d+[A-Z]?)(\*{1,2}(?:,\*{1,2})?)?$")
CLOSING_RE = re.compile(
    r"^(?:(?i:Agar\s+setiap\s+orang|Disahkan\s+di|Diundangkan\s+di|PENJELASAN\s*$)|LEMBARAN\s+NEGARA\b)"
)
STATUS_RE = re.compile(
    r"^(Diubah|Disisipkan|Dihapus|Penjelasan diubah|Tetap)\b"
)
AYAT_RE = re.compile(r"^(\(\d+[a-z]?\))\s+(.*)$")
NUM_ITEM_RE = re.compile(r"^(\d+[a-z]?\.)(?:\s+|(?=[A-Z]))(.*)$")
LETTER_ITEM_RE = re.compile(r"^([a-z]\d*\.)\s+(.*)$")

OCR_FIXES = [
    (r"\bREVIS!\b", "REVISI"),
    (r"\bSANKS!\b", "SANKSI"),
    (r"\bKernenterian\b", "Kementerian"),
    (r"\bTerna\b", "Tema"),
    (r"\bBehan\b", "Beban"),
    (r"\bJ\s+enderal\b", "Jenderal"),
    (r"\bK\s+ementerian\b", "Kementerian"),
    (r"\bm1\b", "ini"),
]


def clean_ocr_heading(text: str) -> str:
    for pat, rep in OCR_FIXES:
        text = re.sub(pat, rep, text)
    return re.sub(r"\s+", " ", text).strip()


def format_size(num_bytes: int) -> str:
    if num_bytes >= 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.1f} MB".replace(".", ",")
    return f"{num_bytes / 1024:.1f} KB".replace(".", ",")


def join_lines(lines: list[str]) -> str:
    """Join wrapped PDF lines into a clean paragraph without breaking hyphenated words."""
    out = ""
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if not out:
            out = s
        elif out.endswith("-") and not out.endswith(" -"):
            out = out + s
        else:
            out = out + " " + s
    out = re.sub(r"([A-Za-z])-\s+([a-z])", r"\1-\2", out)
    return re.sub(r"\s+", " ", out).strip()


def parse_cover(doc: fitz.Document) -> dict:
    blocks = sorted(doc[0].get_text("blocks"), key=lambda b: (round(b[1], 1), round(b[0], 1)))
    text = doc[0].get_text("text")
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    sources = []
    disclaimer = ""
    edition = ""
    subtitle_lines = []
    title = ""
    mode = "single"

    if any("NASKAH KONSOLIDASI" in l for l in lines[:3]):
        mode = "consolidated"

    # Extract multi-line title cleanly from the second text block on cover
    clean_blocks = [join_lines(b[4].splitlines()) for b in blocks if join_lines(b[4].splitlines())]
    if len(clean_blocks) >= 2 and "BOOKMARKED LAWS" in clean_blocks[0]:
        title = clean_blocks[1]
        if len(clean_blocks) >= 3 and not clean_blocks[2].startswith("SUMBER RESMI"):
            subtitle_lines = [clean_blocks[2]]
    elif clean_blocks:
        title = clean_blocks[0]

    in_sources = False
    in_disclaimer = False
    for line in lines:
        if line.startswith("SUMBER RESMI"):
            in_sources = True
            in_disclaimer = False
            continue
        if line.startswith("Tanda perubahan:"):
            in_sources = False
            continue
        if line.startswith("Catatan Redaksi"):
            in_disclaimer = True
            disclaimer = line.replace("Catatan Redaksi (Disclaimer):", "").strip()
            continue
        if line.startswith("Dikompilasi"):
            in_disclaimer = False
            continue
        if line.startswith("Edisi "):
            edition = line
            continue

        if in_sources:
            if "—" in line:
                left, right = line.split("—", 1)
                marker = ""
                m = re.search(r"\((\*{1,2})\)", left)
                if m:
                    marker = m.group(1)
                    left = left.replace(f"({marker})", "").strip()
                sources.append(
                    {"label": left.strip(), "detail": right.strip(), "marker": marker}
                )
            elif sources:
                sources[-1]["detail"] += " " + line
        elif in_disclaimer:
            disclaimer = (disclaimer + " " + line).strip()

    return {
        "mode": mode,
        "title": title,
        "subtitle": join_lines(subtitle_lines),
        "sources": sources,
        "disclaimer": disclaimer,
        "edition": edition,
    }


def parse_amendments(doc: fitz.Document, start_page: int, end_page: int) -> list[dict]:
    """Parse Ringkasan Riwayat Perubahan Pasal table blocks."""
    amendments = []
    for pno in range(start_page, end_page):
        blocks = doc[pno].get_text("blocks")
        for b in sorted(blocks, key=lambda x: (round(x[1], 1), round(x[0], 1))):
            txt = b[4].strip()
            if not txt or HEADER_RE.match(txt) or SHORT_TITLE_RE.match(txt):
                continue
            lines = [l.strip() for l in txt.splitlines() if l.strip()]
            if not lines:
                continue
            m = PASAL_RE.match(lines[0])
            if not m or len(lines) < 3:
                continue
            pasal_name = m.group(1)
            marker = m.group(2) or ""
            bab = lines[1] if lines[1].startswith("BAB") else ""
            status = lines[2] if bab else lines[1]
            note_lines = lines[3:] if bab else lines[2:]
            amendments.append(
                {
                    "pasal": pasal_name,
                    "marker": marker,
                    "bab": bab,
                    "status": status,
                    "note": join_lines(note_lines),
                }
            )
    return amendments


def normalize_structural_line(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^BAB\s+([IVXLCDM]+)\b", r"BAB \1", s)
    s = re.sub(r"^Pasal\s+(\d+[A-Z]?)\b", r"Pasal \1", s)
    s = re.sub(r"^Bagian\s+(Pertama|Ke[a-z]+)\b", r"Bagian \1", s, flags=re.I)
    s = re.sub(r"^Paragraf\s+(\d+)\b", r"Paragraf \1", s, flags=re.I)
    s = re.sub(r"^I\.\s+UMUM\b", "I. UMUM", s, flags=re.I)
    s = re.sub(r"^II\.\s+PASAL\s+DEMI\s+PASAL\b", "II. PASAL DEMI PASAL", s, flags=re.I)
    s = re.sub(r"^Ayat\s+\((\d+[a-z]?)\)", r"Ayat (\1)", s, flags=re.I)
    return s


def strip_page_header(lines: list[str]) -> list[str]:
    cleaned = []
    skip_next_short = False
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if HEADER_RE.match(s):
            skip_next_short = True
            continue
        if skip_next_short and SHORT_TITLE_RE.match(s):
            skip_next_short = False
            continue
        skip_next_short = False
        if WATERMARK_RE.match(s):
            continue
        if re.match(r"^\d+$", s):
            continue
        if re.match(r"^-\s*\d+\s*-$", s):
            continue
        if re.match(r"^\d{4},\s*No\.?\s*\d+$", s):
            continue
        if re.match(r"^No\.?\s*\d+$", s):
            continue
        if re.match(r"^(www\.)?(jdih\.[a-z]+\.go\.id|peraturan\.go\.id)$", s, re.I):
            continue
        cleaned.append(normalize_structural_line(s))
    return cleaned


AYAT_SENTENCE_SPLIT_RE = re.compile(
    r"(?<=[.\*])\s+(?=\(\d+[a-z]?\)\s+[A-Z\"“\[])"
)
INLINE_SPLIT_RE = re.compile(
    r";\s+(dan/atau|dan|atau)\s+([a-z]\d*\.|\d+[a-z]?\.)\s+"
)


def _split_inline_items(btype: str, num: str, text: str) -> list[dict]:
    if btype in ("letter", "item"):
        pos = 0
        parts = []
        cur_t, cur_n = btype, num
        for m in INLINE_SPLIT_RE.finditer(text):
            head = text[pos:m.start()].rstrip() + f"; {m.group(1)}"
            parts.append({"type": cur_t, "num": cur_n, "text": head})
            next_num = m.group(2)
            cur_t = "item" if next_num[0].isdigit() else "letter"
            cur_n = next_num
            pos = m.end()
        tail = text[pos:].strip()
        if parts:
            if tail:
                parts.append({"type": cur_t, "num": cur_n, "text": tail})
            return parts
    item = {"type": btype, "text": text}
    if num:
        item["num"] = num
    return [item]


def flush_block(blocks: list[dict], current_type: str | None, current_num: str, buf: list[str]):
    if not buf:
        return
    text = join_lines(buf)
    if not text:
        return
    text = re.sub(r"\bJ\s+enderal\b", "Jenderal", text)
    text = re.sub(r"\bK\s+ementerian\b", "Kementerian", text)
    btype = current_type or "prose"

    # First split any merged Ayat '(2) ...' inside the paragraph at genuine sentence boundaries
    ayat_chunks = AYAT_SENTENCE_SPLIT_RE.split(text)
    for idx, chunk in enumerate(ayat_chunks):
        chunk = chunk.strip()
        if not chunk:
            continue
        if idx == 0 and btype != "prose":
            c_type, c_num, c_txt = btype, current_num, chunk
        else:
            m_ay = AYAT_RE.match(chunk)
            m_num = NUM_ITEM_RE.match(chunk)
            m_let = LETTER_ITEM_RE.match(chunk)
            if m_ay:
                c_type, c_num, c_txt = "ayat", m_ay.group(1), m_ay.group(2)
            elif m_num and btype == "prose":
                c_type, c_num, c_txt = "item", m_num.group(1), m_num.group(2)
            elif m_let and btype == "prose":
                c_type, c_num, c_txt = "letter", m_let.group(1), m_let.group(2)
            else:
                c_type, c_num, c_txt = btype, current_num if idx == 0 else "", chunk
        blocks.extend(_split_inline_items(c_type, c_num, c_txt))


def assign_block_depths(blocks: list[dict]):
    """Assign contextual nesting depth (0=prose/ayat, 1=first sub-level, 2=second sub-level)."""
    stack: list[str] = []
    for b in blocks:
        t = b["type"]
        if t in ("prose", "ayat"):
            stack = []
            b["depth"] = 0
        elif t in ("letter", "item"):
            if t in stack:
                idx = stack.index(t)
                stack = stack[: idx + 1]
            else:
                stack.append(t)
            b["depth"] = len(stack)
        else:
            b["depth"] = 0


def parse_batang_tubuh(
    doc: fitz.Document, start_page: int, end_page: int, stop_on_closing: bool = False
) -> list[dict]:
    chapters = []
    cur_bab = None
    cur_bagian = None
    cur_pasal = None

    block_type = None
    block_num = ""
    block_buf: list[str] = []
    pending_paragraf = ""

    def close_block():
        nonlocal block_type, block_num, block_buf
        if cur_pasal is not None and block_buf:
            flush_block(cur_pasal["blocks"], block_type, block_num, block_buf)
        block_type = None
        block_num = ""
        block_buf = []

    def ensure_bab(label: str, title: str, page: int):
        nonlocal cur_bab, cur_bagian, cur_pasal
        close_block()
        cur_pasal = None
        cur_bagian = None
        bab_num = label.replace("BAB", "").strip().lower()
        cur_bab = {
            "id": f"bab-{bab_num}",
            "label": label,
            "title": clean_ocr_heading(title),
            "page": page,
            "bagians": [],
            "pasals": [],
        }
        chapters.append(cur_bab)

    def ensure_bagian(label: str, title: str, page: int):
        nonlocal cur_bagian, cur_pasal
        close_block()
        cur_pasal = None
        if cur_bab is None:
            return
        idx = len(cur_bab["bagians"]) + 1
        cur_bagian = {
            "id": f"{cur_bab['id']}-bagian-{idx}",
            "label": label,
            "title": clean_ocr_heading(title),
            "page": page,
            "pasals": [],
        }
        cur_bab["bagians"].append(cur_bagian)

    def start_pasal(heading: str, marker: str, page: int):
        nonlocal cur_pasal, pending_paragraf
        close_block()
        if cur_bab is None:
            ensure_bab("BAB I", "KETENTUAN UMUM", page)
        slug_num = heading.replace("Pasal", "").strip().lower()
        cur_pasal = {
            "id": f"pasal-{slug_num}",
            "heading": heading,
            "marker": marker,
            "status": "",
            "page": page,
            "blocks": [],
        }
        if pending_paragraf:
            cur_pasal["sectionHeading"] = pending_paragraf
            pending_paragraf = ""
        if cur_bagian is not None:
            cur_bagian["pasals"].append(cur_pasal)
        else:
            cur_bab["pasals"].append(cur_pasal)

    for pno in range(start_page, end_page):
        raw_lines = doc[pno].get_text("text").splitlines()
        lines = strip_page_header(raw_lines)
        i = 0
        done = False
        while i < len(lines):
            line = lines[i]

            if stop_on_closing and cur_bab is not None and CLOSING_RE.match(line):
                close_block()
                done = True
                break

            m_bab = BAB_RE.match(line)
            if m_bab:
                title_parts = []
                j = i + 1
                while j < len(lines):
                    nxt = lines[j]
                    if (
                        PASAL_RE.match(nxt)
                        or BAGIAN_RE.match(nxt)
                        or BAB_RE.match(nxt)
                    ):
                        break
                    title_parts.append(nxt)
                    j += 1
                ensure_bab(f"BAB {m_bab.group(1)}", " ".join(title_parts), pno + 1)
                i = j
                continue

            m_bag = BAGIAN_RE.match(line)
            if m_bag and cur_bab is not None:
                title_parts = [m_bag.group(2)] if m_bag.group(2) else []
                j = i + 1
                while j < len(lines):
                    nxt = lines[j]
                    if (
                        PASAL_RE.match(nxt)
                        or PARAGRAF_RE.match(nxt)
                        or BAB_RE.match(nxt)
                        or BAGIAN_RE.match(nxt)
                    ):
                        break
                    title_parts.append(nxt)
                    j += 1
                ensure_bagian(f"Bagian {m_bag.group(1)}", " ".join(title_parts), pno + 1)
                i = j
                continue

            m_pasal = PASAL_RE.match(line)
            if m_pasal:
                start_pasal(m_pasal.group(1), m_pasal.group(2) or "", pno + 1)
                i += 1
                if i < len(lines) and STATUS_RE.match(lines[i]):
                    cur_pasal["status"] = lines[i]
                    i += 1
                continue

            m_par = PARAGRAF_RE.match(line)
            if m_par:
                close_block()
                title_parts = [m_par.group(2)] if m_par.group(2) else []
                j = i + 1
                while j < len(lines):
                    nxt = lines[j]
                    if (
                        PASAL_RE.match(nxt)
                        or BAB_RE.match(nxt)
                        or BAGIAN_RE.match(nxt)
                        or PARAGRAF_RE.match(nxt)
                    ):
                        break
                    title_parts.append(nxt)
                    j += 1
                p_title = clean_ocr_heading(" ".join(title_parts))
                pending_paragraf = f"Paragraf {m_par.group(1)} — {p_title}" if p_title else f"Paragraf {m_par.group(1)}"
                i = j
                continue

            if cur_pasal is None:
                i += 1
                continue

            m_tp = TRAILING_PARAGRAF_RE.search(line)
            if m_tp:
                before = line[:m_tp.start()].strip()
                if before:
                    if not block_buf:
                        block_type = "prose"
                        block_num = ""
                    block_buf.append(before)
                close_block()
                pending_paragraf = clean_ocr_heading(m_tp.group(1))
                i += 1
                continue

            # Wrapped sentence-ending number (e.g. "...dalam Pasal\n177." or "...Tahun\n1945.")
            if (
                block_buf
                and re.match(r"^\d+\.$", line)
                and re.search(r"\b(?:Pasal|Tahun|Nomor|angka|huruf|ayat|Rp)$", block_buf[-1], re.I)
            ):
                block_buf.append(line)
                i += 1
                continue

            if (
                i + 1 < len(lines)
                and lines[i + 1]
                and (
                    re.match(r"^\(\d+[a-z]?\)$", line)
                    or re.match(r"^\d+[a-z]?\.$", line)
                    or re.match(r"^[a-z]\d*\.$", line)
                )
            ):
                line = line + " " + lines[i + 1]
                lines[i + 1] = ""

            if not line:
                i += 1
                continue

            m_ayat = AYAT_RE.match(line)
            if m_ayat:
                close_block()
                block_type = "ayat"
                block_num = m_ayat.group(1)
                block_buf = [m_ayat.group(2)]
                i += 1
                continue

            m_num = NUM_ITEM_RE.match(line)
            if m_num:
                close_block()
                block_type = "item"
                block_num = m_num.group(1)
                block_buf = [m_num.group(2)]
                i += 1
                continue

            m_let = LETTER_ITEM_RE.match(line)
            if m_let:
                close_block()
                block_type = "letter"
                block_num = m_let.group(1)
                block_buf = [m_let.group(2)]
                i += 1
                continue

            if not block_buf:
                block_type = "prose"
                block_num = ""
            block_buf.append(line)
            i += 1
        if done:
            break

    close_block()
    for ch in chapters:
        for p in ch["pasals"]:
            assign_block_depths(p["blocks"])
        for bg in ch["bagians"]:
            for p in bg["pasals"]:
                assign_block_depths(p["blocks"])
    return chapters


def parse_single_konsiderans(doc: fitz.Document, end_page_inclusive: int) -> dict:
    """Extract Menimbang, Mengingat, and Menetapkan before BAB I."""
    lines: list[str] = []
    for pno in range(0, min(end_page_inclusive + 1, len(doc))):
        pg_lines = strip_page_header(doc[pno].get_text("text").splitlines())
        for ln in pg_lines:
            if BAB_RE.match(ln):
                break
            lines.append(ln)
        else:
            continue
        break

    section = None
    sec_lines: dict[str, list[str]] = {"menimbang": [], "mengingat": [], "menetapkan": []}
    for ln in lines:
        if re.match(r"^Menimbang\b", ln, re.I):
            section = "menimbang"
            rest = re.sub(r"^Menimbang\s*:?\s*", "", ln, flags=re.I).strip()
            if rest and rest != ":":
                sec_lines["menimbang"].append(rest)
            continue
        if re.match(r"^Mengingat\b", ln, re.I):
            section = "mengingat"
            rest = re.sub(r"^Mengingat\s*:?\s*", "", ln, flags=re.I).strip()
            if rest and rest != ":":
                sec_lines["mengingat"].append(rest)
            continue
        if re.match(r"^Dengan\s+Persetujuan\b", ln, re.I) or re.match(r"^MEMUTUSKAN\b", ln, re.I):
            section = None
            continue
        if re.match(r"^Menetapkan\b", ln, re.I):
            section = "menetapkan"
            rest = re.sub(r"^Menetapkan\s*:?\s*", "", ln, flags=re.I).strip()
            if rest and rest != ":":
                sec_lines["menetapkan"].append(rest)
            continue
        if section is not None:
            if ln == ":":
                continue
            sec_lines[section].append(ln)

    def split_list_items(raw_lines: list[str], item_re: re.Pattern) -> list[str]:
        items: list[str] = []
        buf: list[str] = []
        for ln in raw_lines:
            if item_re.match(ln):
                if buf:
                    items.append(join_lines(buf))
                buf = [ln]
            elif buf:
                buf.append(ln)
            else:
                buf = [ln]
        if buf:
            items.append(join_lines(buf))
        return [it for it in items if it]

    menimbang = split_list_items(sec_lines["menimbang"], re.compile(r"^[a-z]\.(?:\s|$)"))
    mengingat = split_list_items(
        [re.sub(r"^:\s*", "", ln) for ln in sec_lines["mengingat"]],
        re.compile(r"^\d+\.(?:\s|$)"),
    )
    menetapkan = re.sub(r"^:\s*", "", join_lines(sec_lines["menetapkan"]))

    return {
        "menimbang": menimbang,
        "mengingat": mengingat,
        "menetapkan": menetapkan,
    }


def parse_single_penjelasan(doc: fitz.Document, start_page: int) -> dict:
    """Extract Penjelasan I. UMUM and II. PASAL DEMI PASAL."""
    umum_paras: list[str] = []
    pasal_map: dict[str, list[dict]] = {}
    mode = None  # "umum" | "pasal"
    cur_pasal_id = ""
    cur_block_type = "prose"
    cur_block_num = ""
    cur_buf: list[str] = []
    umum_buf: list[str] = []

    def flush_umum():
        nonlocal umum_buf
        if umum_buf:
            t = join_lines(umum_buf)
            if t and not re.match(r"^(?:I|II)\.$", t):
                umum_paras.append(t)
            umum_buf = []

    def flush_pasal_block():
        nonlocal cur_buf, cur_block_type, cur_block_num
        if cur_pasal_id and cur_buf:
            txt = join_lines(cur_buf)
            if txt:
                if cur_block_type == "prose":
                    pasal_map.setdefault(cur_pasal_id, []).append(
                        {"type": "prose", "text": txt, "depth": 0}
                    )
                else:
                    pasal_map.setdefault(cur_pasal_id, []).append(
                        {
                            "type": cur_block_type,
                            "num": cur_block_num,
                            "text": txt,
                            "depth": 0 if cur_block_type == "ayat" else 1,
                        }
                    )
        cur_buf = []
        cur_block_type = "prose"
        cur_block_num = ""

    end_re = re.compile(r"^TAMBAHAN\s+LEMBARAN\s+NEGARA", re.I)
    expl_pasal_re = re.compile(r"^Pasal\s+(\d+[A-Z]?)$")
    expl_ayat_re = re.compile(r"^Ayat\s+(\(\d+[a-z]?\))(?:\s+(.*))?$", re.I)
    expl_sub_re = re.compile(r"^(Huruf\s+[a-z]|Angka\s+\d+)(?:\s+(.*))?$", re.I)

    def _is_umum_para_start(ln: str, x0: float, prev_x0: float | None, prev_text: str) -> bool:
        if re.match(r"^(?:\d+\.|[A-Z]\.|[a-z]\.)\s+", ln):
            return True
        if prev_text.rstrip().endswith((".", ":", ";")) and prev_x0 is not None and x0 > prev_x0 + 15:
            return True
        return False

    for pno in range(start_page, len(doc)):
        raw_blocks = doc[pno].get_text("blocks")
        raw_blocks = sorted(raw_blocks, key=lambda b: (round(b[1], 1), round(b[0], 1)))
        prev_umum_x0: float | None = None

        for b in raw_blocks:
            b_lines = strip_page_header(b[4].splitlines())
            if not b_lines:
                continue
            bx0 = float(b[0])

            # Merge split label-only line inside block (e.g. "I." + "UMUM" or "1." + "Heading")
            merged_lines: list[str] = []
            idx_l = 0
            while idx_l < len(b_lines):
                cur_l = b_lines[idx_l]
                if (
                    idx_l + 1 < len(b_lines)
                    and re.match(r"^(?:I|II|\d+|[a-z])\.$", cur_l)
                ):
                    merged_lines.append(f"{cur_l} {b_lines[idx_l + 1]}")
                    idx_l += 2
                else:
                    merged_lines.append(cur_l)
                    idx_l += 1

            # In single-line-per-block PDFs, join wrapped lines in the same block into one line
            iter_lines = (
                [join_lines(merged_lines)]
                if mode == "umum" and len(merged_lines) > 1 and not re.match(r"^(?:I\.|II\.|UMUM|PASAL\s+DEMI\s+PASAL)", merged_lines[0], re.I)
                else merged_lines
            )

            for ln in iter_lines:
                if end_re.match(ln):
                    flush_umum()
                    flush_pasal_block()
                    return {"umum": umum_paras, "pasalDemiPasal": pasal_map}

                if re.match(r"^(?:I\.\s*)?UMUM$", ln, re.I):
                    flush_umum()
                    flush_pasal_block()
                    mode = "umum"
                    prev_umum_x0 = None
                    continue
                if re.match(r"^(?:II\.\s*)?PASAL\s+DEMI\s+PASAL$", ln, re.I):
                    flush_umum()
                    flush_pasal_block()
                    mode = "pasal"
                    prev_umum_x0 = None
                    continue
                if re.match(r"^(?:I|II)\.$", ln):
                    continue

                if mode == "umum":
                    prev_txt = umum_buf[-1] if umum_buf else ""
                    if umum_buf and _is_umum_para_start(ln, bx0, prev_umum_x0, prev_txt):
                        flush_umum()
                    umum_buf.append(ln)
                    prev_umum_x0 = bx0
                elif mode == "pasal":
                    m_p = expl_pasal_re.match(ln)
                    if m_p:
                        flush_pasal_block()
                        cur_pasal_id = f"pasal-{m_p.group(1).lower()}"
                        pasal_map.setdefault(cur_pasal_id, [])
                        continue
                    if not cur_pasal_id:
                        continue
                    m_a = expl_ayat_re.match(ln)
                    if m_a:
                        flush_pasal_block()
                        cur_block_type = "ayat"
                        cur_block_num = m_a.group(1)
                        if m_a.group(2):
                            cur_buf.append(m_a.group(2))
                        continue
                    m_s = expl_sub_re.match(ln)
                    if m_s:
                        flush_pasal_block()
                        cur_block_type = "letter"
                        cur_block_num = m_s.group(1)
                        if m_s.group(2):
                            cur_buf.append(m_s.group(2))
                        continue
                    m_l = LETTER_ITEM_RE.match(ln)
                    if m_l and cur_block_type in ("ayat", "letter", "prose") and len(cur_buf) > 0:
                        flush_pasal_block()
                        cur_block_type = "letter"
                        cur_block_num = m_l.group(1)
                        cur_buf.append(m_l.group(2))
                        continue
                    cur_buf.append(ln)

    flush_umum()
    flush_pasal_block()
    return {"umum": umum_paras, "pasalDemiPasal": pasal_map}


def build_single_preview(
    doc: fitz.Document,
    pdf_path: Path,
    slug: str,
    pdf_url: str,
    short_title_override: str = "",
    title_override: str = "",
) -> dict:
    # Locate key pages
    body_start = 0
    penjelasan_start = len(doc)
    umum_page = None
    pasal_expl_page = None
    ln_info = ""
    tln_info = ""

    for i in range(len(doc)):
        txt = doc[i].get_text("text")
        if body_start == 0 and re.search(r"^\s*BAB\s+I\b", txt, re.M):
            body_start = i
        if penjelasan_start == len(doc) and re.search(r"^\s*PENJELASAN\s*$", txt, re.M):
            penjelasan_start = i
        if umum_page is None and i >= penjelasan_start and re.search(r"I\.\s+UMUM\b", txt):
            umum_page = i + 1
        if pasal_expl_page is None and i >= penjelasan_start and re.search(r"II\.\s+PASAL\s+DEMI\s+PASAL\b", txt):
            pasal_expl_page = i + 1
        m_ln = re.search(r"LEMBARAN\s+NEGARA\s+REPUBLIK\s+INDONESIA\s+TAHUN\s+(\d+)\s+NOMOR\s+(\d+)", txt, re.I)
        if m_ln and not ln_info:
            ln_info = f"LN RI Tahun {m_ln.group(1)} Nomor {m_ln.group(2)}"
        m_tln = re.search(r"TAMBAHAN\s+LEMBARAN\s+NEGARA\s+REPUBLIK\s+INDONESIA\s+NOMOR\s+(\d+)", txt, re.I)
        if m_tln and not tln_info:
            tln_info = f"TLN RI Nomor {m_tln.group(1)}"

    konsiderans = parse_single_konsiderans(doc, body_start)
    chapters = parse_batang_tubuh(doc, body_start, penjelasan_start, stop_on_closing=True)
    penjelasan = (
        parse_single_penjelasan(doc, penjelasan_start)
        if penjelasan_start < len(doc)
        else {"umum": [], "pasalDemiPasal": {}}
    )

    pasal_count = sum(
        len(ch["pasals"]) + sum(len(b["pasals"]) for b in ch["bagians"])
        for ch in chapters
    )

    title = title_override or short_title_override or slug
    short_title = short_title_override or title
    subtitle_parts = [p for p in [ln_info, tln_info] if p]
    subtitle = " · ".join(subtitle_parts) if subtitle_parts else "Naskah Asli & Penjelasan Resmi"
    edition = f"{len(chapters)} BAB · {pasal_count} Pasal · {len(doc)} Halaman"

    # Build standardized TOC
    toc_outline = [
        {"level": 1, "title": "Sampul", "page": 1, "target": "sec-cover"},
        {"level": 1, "title": "Konsiderans", "page": 2, "target": "sec-konsiderans"},
        {"level": 1, "title": "BATANG TUBUH", "page": body_start + 1, "target": "sec-body"},
    ]
    for ch in chapters:
        toc_outline.append(
            {
                "level": 2,
                "title": f"{ch['label']} — {ch['title']}" if ch["title"] else ch["label"],
                "page": ch["page"],
                "target": ch["id"],
            }
        )
        for bg in ch["bagians"]:
            tgt = bg["pasals"][0]["id"] if bg["pasals"] else ch["id"]
            toc_outline.append(
                {
                    "level": 3,
                    "title": f"{bg['label']} — {bg['title']}" if bg["title"] else bg["label"],
                    "page": bg["page"],
                    "target": tgt,
                }
            )
    if penjelasan_start < len(doc):
        toc_outline.append(
            {"level": 1, "title": "PENJELASAN", "page": penjelasan_start + 1, "target": "sec-penjelasan"}
        )
        if penjelasan["umum"]:
            toc_outline.append(
                {"level": 2, "title": "I. UMUM", "page": umum_page or (penjelasan_start + 1), "target": "penjelasan-umum"}
            )
        if penjelasan["pasalDemiPasal"]:
            toc_outline.append(
                {"level": 2, "title": "II. PASAL DEMI PASAL", "page": pasal_expl_page or (penjelasan_start + 1), "target": "penjelasan-pasal"}
            )

    sources = []
    if ln_info or tln_info:
        sources.append({"label": "Lembaran Negara", "detail": subtitle, "marker": ""})
    sources.append({"label": "Sumber Naskah", "detail": "BPK-RI / JDIH resmi (tanpa watermark, dengan bookmark hierarkis)", "marker": ""})

    return {
        "slug": slug,
        "mode": "single",
        "title": title,
        "shortTitle": short_title,
        "subtitle": subtitle,
        "edition": edition,
        "pdfUrl": pdf_url,
        "pageCount": len(doc),
        "bodyPageCount": penjelasan_start - body_start,
        "bookmarkCount": len(toc_outline),
        "babCount": len(chapters),
        "pasalCount": pasal_count,
        "fileSize": format_size(pdf_path.stat().st_size),
        "disclaimer": (
            "Naskah ini diformat ulang dari dokumen PDF resmi untuk kemudahan membaca, "
            "pencarian, dan navigasi bookmark. Untuk keperluan hukum formal, tetap merujuk "
            "pada salinan resmi Lembaran Negara dan Tambahan Lembaran Negara Republik Indonesia."
        ),
        "sources": sources,
        "konsiderans": konsiderans,
        "amendments": [],
        "toc": toc_outline,
        "chapters": chapters,
        "penjelasan": penjelasan,
        "appendices": [],
    }


def build_preview(
    pdf_path: Path,
    slug: str,
    pdf_url: str,
    short_title_override: str = "",
    mode: str = "auto",
    title_override: str = "",
) -> dict:
    doc = fitz.open(str(pdf_path))
    if mode == "single":
        return build_single_preview(doc, pdf_path, slug, pdf_url, short_title_override, title_override)

    toc = doc.get_toc()
    cover = parse_cover(doc)
    if mode == "auto" and cover["mode"] == "single" and not any("NASKAH KONSOLIDASI" in l for l in doc[0].get_text("text").splitlines()[:5]):
        return build_single_preview(doc, pdf_path, slug, pdf_url, short_title_override, title_override)

    # Locate section page boundaries from TOC
    summary_start = None
    body_start = 0
    appendix_start = len(doc)
    appendices = []

    for lvl, title, pg in toc:
        t_up = title.upper()
        if "RINGKASAN RIWAYAT PERUBAHAN" in t_up and summary_start is None:
            summary_start = pg - 1
        elif ("BATANG TUBUH" in t_up or t_up.startswith("BAB I")) and body_start == 0:
            body_start = pg - 1
        elif (t_up.startswith("LAMPIRAN") or t_up.startswith("PENJELASAN")) and lvl <= 2:
            if pg - 1 < appendix_start and pg - 1 > body_start:
                appendix_start = pg - 1
            if lvl == 2 or (lvl == 1 and not any(t_up == "LAMPIRAN (BERLAKU — PMK 41/2026)" for _ in [0])):
                if "LAMPIRAN (" not in t_up:
                    appendices.append({"title": clean_ocr_heading(title), "page": pg})

    # Compute pageEnd for appendices
    for idx, app in enumerate(appendices):
        app["pageEnd"] = appendices[idx + 1]["page"] - 1 if idx + 1 < len(appendices) else len(doc)

    amendments = []
    if summary_start is not None and body_start > summary_start:
        amendments = parse_amendments(doc, summary_start, body_start)

    chapters = parse_batang_tubuh(doc, body_start, appendix_start)

    # Map chapter/bagian/pasal IDs for fast lookup
    pasal_count = sum(
        len(ch["pasals"]) + sum(len(b["pasals"]) for b in ch["bagians"])
        for ch in chapters
    )

    short_title = short_title_override or cover["title"]
    if not cover["edition"]:
        cover["edition"] = f"{len(chapters)} BAB · {pasal_count} Pasal · {len(doc)} Halaman"

    # Build clean bookmark outline mapped to chapter/pasal/appendix IDs
    pasal_by_page: list[tuple[int, dict]] = []
    bab_by_label: dict[str, str] = {}
    for ch in chapters:
        bab_by_label[ch["label"].upper()] = ch["id"]
        for p in ch["pasals"]:
            pasal_by_page.append((p["page"], p))
        for bg in ch["bagians"]:
            for p in bg["pasals"]:
                pasal_by_page.append((p["page"], p))

    def nearest_target(title_str: str, page_num: int) -> str:
        t_up = title_str.upper()
        if "SAMPUL" in t_up:
            return "sec-cover"
        if "RINGKASAN RIWAYAT" in t_up:
            return "sec-amendments"
        if "LAMPIRAN" in t_up or "PENJELASAN" in t_up:
            for idx, app in enumerate(appendices):
                if app["page"] == page_num:
                    return f"app-{idx}"
            return "sec-appendices"
        m_bab = re.match(r"^(BAB\s+[IVXLCDM]+)\b", t_up)
        if m_bab and m_bab.group(1) in bab_by_label:
            return bab_by_label[m_bab.group(1)]
        m_pas = re.match(r"^PASAL\s+(\d+[A-Z]?)", t_up)
        if m_pas:
            return f"pasal-{m_pas.group(1).lower()}"
        # For Bagian bookmarks, jump to the first Pasal on or after that page
        for pg, p_obj in pasal_by_page:
            if pg >= page_num:
                return p_obj["id"]
        return "sec-body"

    toc_outline = []
    for lvl, raw_t, pg in toc:
        clean_t = clean_ocr_heading(raw_t)
        target_id = nearest_target(clean_t, pg)
        if lvl == 3 and clean_t.lower().startswith("bagian "):
            for _, p_obj in pasal_by_page:
                if p_obj["id"] == target_id and "sectionHeading" not in p_obj:
                    p_obj["sectionHeading"] = clean_t
                    break
        toc_outline.append(
            {
                "level": lvl,
                "title": clean_t,
                "page": pg,
                "target": target_id,
            }
        )

    return {
        "slug": slug,
        "mode": cover["mode"],
        "title": cover["title"],
        "shortTitle": short_title,
        "subtitle": cover["subtitle"],
        "edition": cover["edition"],
        "pdfUrl": pdf_url,
        "pageCount": len(doc),
        "bodyPageCount": appendix_start - body_start,
        "bookmarkCount": len(toc),
        "babCount": len(chapters),
        "pasalCount": pasal_count,
        "fileSize": format_size(pdf_path.stat().st_size),
        "disclaimer": cover["disclaimer"],
        "sources": cover["sources"],
        "amendments": amendments,
        "toc": toc_outline,
        "chapters": chapters,
        "appendices": appendices,
    }


def main():
    ap = argparse.ArgumentParser(description="Build JSON preview for Bookmarked Laws HTML Viewer.")
    ap.add_argument("--pdf", required=True, help="Path to bookmarked PDF")
    ap.add_argument("--slug", required=True, help="URL/data slug (e.g. uu-ite-konsolidasi)")
    ap.add_argument("--pdf-url", required=True, help="Google Drive share URL for full PDF")
    ap.add_argument("--short-title", default="", help="Optional short title")
    ap.add_argument("--title", default="", help="Optional full title override")
    ap.add_argument("--mode", choices=["auto", "single", "consolidated"], default="auto", help="Extraction mode")
    ap.add_argument("--out", required=True, help="Output JSON path")
    args = ap.parse_args()

    data = build_preview(
        Path(args.pdf),
        args.slug,
        args.pdf_url,
        args.short_title,
        mode=args.mode,
        title_override=args.title,
    )
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    expl_cnt = len(data.get("penjelasan", {}).get("pasalDemiPasal", {}))
    print(
        f"Wrote {out_path} ({format_size(out_path.stat().st_size)}): "
        f"mode={data['mode']}, {data['babCount']} BAB, {data['pasalCount']} Pasal, "
        f"{len(data['amendments'])} amendment rows, {expl_cnt} penjelasan pasal, {len(data['appendices'])} appendices."
    )


if __name__ == "__main__":
    main()
