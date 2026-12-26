#!/usr/bin/env python3
from __future__ import annotations
"""
Render a Swiss Editorial PDF from a Bookmarked Laws JSON file,
optionally append lossless Lampiran pages from a source PDF,
inject exact hierarchical bookmarks, and run the zero-defect audit.
"""

import argparse
import html
import json
import re
import subprocess
import tempfile
from pathlib import Path
import fitz

CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def esc(s: str) -> str:
    return html.escape(str(s or ""), quote=True)


def render_markers_html(text: str) -> str:
    safe = esc(text)
    return re.sub(
        r"(\*{1,2}(?:,\*{1,2})?)(?=\s*$)",
        r'<sup class="marker">\1</sup>',
        safe,
    )


def sup_marker(m: str) -> str:
    return f'<sup class="marker">{esc(m)}</sup>' if m else ""


def build_html(data: dict) -> str:
    is_single = data.get("mode") == "single"
    kicker_text = (
        "Naskah Peraturan · Bookmarked Laws"
        if is_single
        else "Naskah Konsolidasi · Bookmarked Laws"
    )
    sources_li = "".join(
        f'<li><strong>{esc(s["label"])}</strong>{sup_marker(s.get("marker", ""))} — {esc(s["detail"])}</li>'
        for s in data.get("sources", [])
    )

    legend_html = (
        ""
        if is_single
        else '<p class="legend">Tanda perubahan: <strong style="color:#C41E14">*</strong> = Perubahan Pertama · <strong style="color:#C41E14">**</strong> = Perubahan Kedua · <strong style="color:#C41E14">*,**</strong> = Diubah pada keduanya. Tanda diletakkan pada judul Pasal bila perubahan mencakup seluruh pasal/sisipan, atau di akhir kalimat ayat/angka bila hanya ayat/angka tertentu yang berubah.</p>'
    )

    # Konsiderans (Mode A)
    kons_html = ""
    kons = data.get("konsiderans")
    if is_single and kons:
        menimbang_html = "".join(
            f'<div class="kons-item">{esc(item)}</div>'
            for item in kons.get("menimbang", [])
        )
        mengingat_html = "".join(
            f'<div class="kons-item">{esc(item)}</div>'
            for item in kons.get("mengingat", [])
        )
        menetapkan_html = (
            f'<div class="kons-label">MEMUTUSKAN</div>'
            f'<p class="blk-prose"><strong>Menetapkan:</strong> {esc(kons["menetapkan"])}</p>'
            if kons.get("menetapkan")
            else ""
        )
        kons_html = (
            f'<section class="konsiderans-page">'
            f'<div class="sec-cap">Konsiderans</div>'
            f'<div class="kons-label">Menimbang</div>{menimbang_html}'
            f'<div class="kons-label">Mengingat</div>{mengingat_html}'
            f'{menetapkan_html}'
            f'</section>'
        )

    amend_rows = "".join(
        f"<tr>"
        f'<td class="col-pasal">{esc(a["pasal"])}{sup_marker(a.get("marker", ""))}</td>'
        f'<td class="col-bab">{esc(a["bab"])}</td>'
        f'<td class="col-status">{esc(a["status"])}</td>'
        f'<td>{esc(a["note"])}</td>'
        f"</tr>"
        for a in data.get("amendments", [])
    )

    chapters_html = []
    for ch in data.get("chapters", []):
        all_pasals = list(ch.get("pasals", []))
        for bg in ch.get("bagians", []):
            for idx, p in enumerate(bg.get("pasals", [])):
                if idx == 0 and not p.get("sectionHeading"):
                    p = dict(p, sectionHeading=f'{bg["label"]} — {bg["title"]}')
                all_pasals.append(p)

        pasals_html = []
        for p in all_pasals:
            sec_banner = (
                f'<div class="bagian-head">{esc(p["sectionHeading"])}</div>'
                if p.get("sectionHeading")
                else ""
            )
            blocks_html = []
            for b in p.get("blocks", []):
                btype = b.get("type", "prose")
                depth = min(int(b.get("depth", 0)), 2)
                if btype in ("ayat", "item", "letter"):
                    blocks_html.append(
                        f'<div class="blk blk-{btype} depth-{depth}">'
                        f'<span class="blk-num">{esc(b.get("num", ""))}</span>'
                        f'<div class="blk-txt">{render_markers_html(b.get("text", ""))}</div>'
                        f"</div>"
                    )
                else:
                    blocks_html.append(
                        f'<p class="blk-prose">{render_markers_html(b.get("text", ""))}</p>'
                    )

            status_html = (
                f'<span class="pasal-status">{esc(p["status"])}</span>'
                if p.get("status")
                else ""
            )
            marker_html = (
                f'<sup class="marker">{esc(p["marker"])}</sup>'
                if p.get("marker")
                else ""
            )
            pasals_html.append(
                f"{sec_banner}"
                f'<section class="pasal">'
                f'<div class="pasal-head">'
                f'<span class="pasal-title">{esc(p["heading"])}{marker_html}</span>'
                f"{status_html}"
                f"</div>"
                f'{"".join(blocks_html)}'
                f"</section>"
            )

        chapters_html.append(
            f'<div class="bab-head">'
            f'<div class="bab-lbl">{esc(ch["label"])}</div>'
            f'<div class="bab-ttl">{esc(ch["title"])}</div>'
            f"</div>"
            f'{"".join(pasals_html)}'
        )

    # Penjelasan (Mode A)
    penjelasan_html = ""
    penj = data.get("penjelasan")
    if is_single and penj and (penj.get("umum") or penj.get("pasalDemiPasal")):
        umum_html = ""
        if penj.get("umum"):
            umum_paras = "".join(
                f'<p class="blk-prose">{esc(p)}</p>' for p in penj["umum"]
            )
            umum_html = f'<div class="expl-subhead">I. UMUM</div>{umum_paras}'

        pdp_html = ""
        pdp = penj.get("pasalDemiPasal", {})
        if pdp:
            entries = []
            for ch in data.get("chapters", []):
                ch_pasals = list(ch.get("pasals", []))
                for bg in ch.get("bagians", []):
                    ch_pasals.extend(bg.get("pasals", []))
                for p in ch_pasals:
                    p_blocks = pdp.get(p["id"], [])
                    if not p_blocks:
                        continue
                    b_html = []
                    for b in p_blocks:
                        bt = b.get("type", "prose")
                        dp = min(int(b.get("depth", 0)), 2)
                        if bt in ("ayat", "item", "letter"):
                            b_html.append(
                                f'<div class="blk blk-{bt} depth-{dp}">'
                                f'<span class="blk-num">{esc(b.get("num", ""))}</span>'
                                f'<div class="blk-txt">{esc(b.get("text", ""))}</div>'
                                f'</div>'
                            )
                        else:
                            b_html.append(f'<p class="blk-prose">{esc(b.get("text", ""))}</p>')
                    entries.append(
                        f'<div class="expl-pasal">'
                        f'<div class="expl-pasal-head">{esc(p["heading"])}</div>'
                        f'{"".join(b_html)}'
                        f'</div>'
                    )
            pdp_html = f'<div class="expl-subhead expl-pdp-start">II. PASAL DEMI PASAL</div>{"".join(entries)}'

        penjelasan_html = (
            f'<section class="penjelasan-page">'
            f'<div class="bab-head">'
            f'<div class="bab-lbl">PENJELASAN</div>'
            f'<div class="bab-ttl">{esc(data["title"])}</div>'
            f'</div>'
            f'{umum_html}'
            f'{pdp_html}'
            f'</section>'
        )

    return f"""<!doctype html>
<html lang="id">
<head>
<meta charset="utf-8" />
<style>
  @page {{
    size: A4;
    margin: 20mm 16mm 18mm 16mm;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: "Helvetica Neue", Helvetica, Arial, sans-serif;
    font-size: 9.5pt;
    line-height: 1.52;
    color: #111111;
  }}
  .marker {{
    color: #C41E14;
    font-weight: 700;
    font-size: 0.72em;
    vertical-align: super;
    line-height: 0;
    margin-left: 1px;
  }}
  /* Cover */
  .cover {{
    page-break-after: always;
    padding-top: 12mm;
  }}
  .kicker {{
    font-size: 8.5pt;
    font-weight: 700;
    letter-spacing: 0.08em;
    color: #C41E14;
    text-transform: uppercase;
    margin-bottom: 6mm;
  }}
  .cover h1 {{
    font-size: 24pt;
    line-height: 1.15;
    margin: 0 0 5mm;
    letter-spacing: -0.02em;
  }}
  .cover .sub {{
    font-size: 10.5pt;
    color: #333333;
    margin: 0 0 8mm;
  }}
  .sec-cap {{
    font-size: 8pt;
    font-weight: 700;
    letter-spacing: 0.06em;
    color: #555555;
    text-transform: uppercase;
    border-top: 1pt solid #111111;
    padding-top: 3mm;
    margin: 0 0 3mm;
  }}
  .sources {{
    list-style: none;
    padding: 0;
    margin: 0 0 6mm;
  }}
  .sources li {{
    font-size: 8.8pt;
    margin-bottom: 2.2mm;
    padding-left: 3mm;
    border-left: 1.5pt solid #D8D8D4;
  }}
  .legend {{
    font-size: 8.2pt;
    color: #444444;
    margin: 0 0 6mm;
  }}
  .disclaimer {{
    font-size: 8.2pt;
    color: #444444;
    background: #F7F7F5;
    border: 0.75pt solid #D8D8D4;
    padding: 3.5mm 4mm;
    margin: 0 0 8mm;
  }}
  .colophon {{
    font-size: 8.5pt;
    color: #555555;
    border-top: 0.5pt solid #D8D8D4;
    padding-top: 3mm;
  }}
  /* Summary Table */
  .summary-page {{
    page-break-after: always;
  }}
  .summary-page h2 {{
    font-size: 14pt;
    margin: 0 0 2mm;
  }}
  .summary-note {{
    font-size: 8pt;
    color: #555555;
    margin: 0 0 4mm;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 8pt;
  }}
  th {{
    text-align: left;
    padding: 2mm 2mm;
    border-top: 1pt solid #111111;
    border-bottom: 1pt solid #111111;
    font-weight: 700;
    background: #F7F7F5;
  }}
  td {{
    padding: 1.8mm 2mm;
    border-bottom: 0.5pt solid #D8D8D4;
    vertical-align: top;
  }}
  .col-pasal {{ white-space: nowrap; font-weight: 700; width: 14%; }}
  .col-bab {{ white-space: nowrap; width: 10%; color: #444; }}
  .col-status {{ width: 26%; color: #C41E14; font-weight: 500; }}
  /* Body */
  .bab-head {{
    text-align: center;
    margin: 7mm 0 4mm;
    padding: 2.5mm 0;
    border-top: 1pt solid #111111;
    border-bottom: 0.5pt solid #D8D8D4;
    break-after: avoid;
  }}
  .bab-lbl {{
    font-size: 9pt;
    font-weight: 700;
    letter-spacing: 0.06em;
    color: #C41E14;
  }}
  .bab-ttl {{
    font-size: 11pt;
    font-weight: 700;
    margin-top: 1mm;
  }}
  .bagian-head {{
    font-size: 9pt;
    font-weight: 700;
    color: #222222;
    background: #F7F7F5;
    border-left: 2pt solid #111111;
    padding: 1.5mm 3mm;
    margin: 4mm 0 2.5mm;
    break-after: avoid;
  }}
  .pasal {{
    margin-bottom: 4mm;
  }}
  .pasal-head {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 8px;
    border-bottom: 0.5pt solid #E2E2DE;
    padding-bottom: 1mm;
    margin-bottom: 2mm;
    break-after: avoid;
  }}
  .pasal-title {{
    font-weight: 700;
    font-size: 10pt;
  }}
  .pasal-status {{
    font-size: 7.5pt;
    color: #C41E14;
    border: 0.5pt solid rgba(196, 30, 20, 0.35);
    padding: 0.4mm 2mm;
    border-radius: 2pt;
    white-space: nowrap;
  }}
  .blk-prose {{
    margin: 0 0 1.8mm;
    text-align: justify;
  }}
  .blk {{
    display: grid;
    grid-template-columns: 28px minmax(0, 1fr);
    gap: 6px;
    align-items: baseline;
    margin-bottom: 1.6mm;
  }}
  .blk.depth-1 {{
    padding-left: 34px;
    grid-template-columns: 30px minmax(0, 1fr);
  }}
  .blk.depth-2 {{
    padding-left: 70px;
    grid-template-columns: 24px minmax(0, 1fr);
  }}
  .blk-num {{
    font-weight: 500;
    color: #222222;
  }}
  .blk-txt {{
    text-align: justify;
  }}
  /* Konsiderans & Penjelasan (Mode A) */
  .konsiderans-page {{
    page-break-after: always;
  }}
  .kons-label {{
    font-size: 8.5pt;
    font-weight: 700;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    color: #C41E14;
    margin: 4mm 0 1.5mm;
    break-after: avoid;
  }}
  .kons-item {{
    font-size: 9pt;
    line-height: 1.48;
    margin-bottom: 1.6mm;
    text-align: justify;
    padding-left: 4mm;
  }}
  .penjelasan-page {{
    page-break-before: always;
  }}
  .expl-subhead {{
    font-size: 10pt;
    font-weight: 700;
    color: #111111;
    border-left: 2pt solid #C41E14;
    padding: 1.2mm 3mm;
    background: #F7F7F5;
    margin: 5mm 0 3mm;
    break-after: avoid;
  }}
  .expl-pdp-start {{
    page-break-before: always;
  }}
  .expl-pasal {{
    margin-bottom: 3.2mm;
  }}
  .expl-pasal-head {{
    font-size: 9.2pt;
    font-weight: 700;
    color: #111111;
    border-bottom: 0.5pt solid #E2E2DE;
    padding-bottom: 0.6mm;
    margin-bottom: 1.2mm;
    break-after: avoid;
  }}
</style>
</head>
<body>
  <section class="cover">
    <div class="kicker">{kicker_text}</div>
    <h1>{esc(data["title"])}</h1>
    <p class="sub">{esc(data.get("subtitle", ""))}</p>
    <div class="sec-cap">Sumber Resmi</div>
    <ul class="sources">{sources_li}</ul>
    {legend_html}
    <p class="disclaimer"><strong>Catatan Redaksi (Disclaimer):</strong> {esc(data.get("disclaimer", ""))}</p>
    <div class="colophon">Dikompilasi &amp; diberi bookmark oleh Julianda Rosyadi · iiijul.id<br/>{esc(data.get("edition", ""))}</div>
  </section>

  {kons_html}

  {f'''<section class="summary-page">
    <h2>Ringkasan Riwayat Perubahan Pasal ({len(data.get("amendments", []))} Pasal)</h2>
    <p class="summary-note">Keterangan tanda: * Perubahan Pertama · ** Perubahan Kedua · *,** Diubah pada keduanya.</p>
    <table>
      <thead><tr><th>Pasal</th><th>BAB</th><th>Status</th><th>Keterangan</th></tr></thead>
      <tbody>{amend_rows}</tbody>
    </table>
  </section>''' if data.get("amendments") else ""}

  {"".join(chapters_html)}

  {penjelasan_html}
</body>
</html>"""


def stamp_headers_and_build_toc(doc: fitz.Document, data: dict, body_page_count: int) -> list[list]:
    short_title = data.get("shortTitle", data["title"])
    for pno in range(1, body_page_count):
        page = doc[pno]
        w = page.rect.width
        page.insert_text((45, 28), f"iiijul.id · Hal. {pno + 1}", fontsize=7.5, color=(0.45, 0.45, 0.45))
        page.insert_text((45, 38), short_title[:95], fontsize=7.5, color=(0.45, 0.45, 0.45))
        page.draw_line((45, 43), (w - 45, 43), color=(0.85, 0.85, 0.83), width=0.5)

    # Scan rendered body pages to find exact new page numbers for BAB / Bagian / Pasal
    page_texts = [doc[i].get_text("text") for i in range(body_page_count)]

    def find_page(pattern: str, min_pg: int = 1) -> int:
        rx = re.compile(pattern, re.MULTILINE)
        for i in range(min_pg - 1, body_page_count):
            if rx.search(page_texts[i]):
                return i + 1
        return min_pg

    is_single = data.get("mode") == "single"
    summary_pg = 2 if data.get("amendments") else (2 if is_single and data.get("konsiderans") else 1)
    first_bab_pg = find_page(r"^BAB\s+I\s*$", 2 if not data.get("amendments") else summary_pg + 1)
    penjelasan_pg = find_page(r"^PENJELASAN\s*$", first_bab_pg) if is_single else body_page_count
    umum_pg = find_page(r"^I\.\s+UMUM\b", penjelasan_pg) if is_single else body_page_count
    pdp_pg = find_page(r"^II\.\s+PASAL\s+DEMI\s+PASAL\b", penjelasan_pg) if is_single else body_page_count

    toc = []
    orig_append_start = None
    for app in data.get("appendices", []):
        if orig_append_start is None or app["page"] < orig_append_start:
            orig_append_start = app["page"]

    last_pg = 1
    for item in data.get("toc", []):
        lvl = item["level"]
        title = item["title"]
        t_up = title.upper()
        if "SAMPUL" in t_up:
            pg = 1
        elif "KONSIDERANS" in t_up:
            pg = 2
        elif "RINGKASAN RIWAYAT" in t_up:
            pg = summary_pg
        elif "BATANG TUBUH" in t_up:
            pg = first_bab_pg
        elif t_up == "PENJELASAN":
            pg = penjelasan_pg
        elif t_up == "I. UMUM":
            pg = umum_pg
        elif t_up == "II. PASAL DEMI PASAL":
            pg = pdp_pg
        elif "LAMPIRAN" in t_up and orig_append_start is not None:
            pg = body_page_count + (item["page"] - orig_append_start) + 1
        else:
            m_bab = re.match(r"^(BAB\s+[IVXLCDM]+)\b", title)
            m_pas = re.match(r"^(Pasal\s+\d+[A-Z]?)", title)
            m_bag = re.match(r"^(Bagian\s+(?:Pertama|Ke[a-z]+))", title, re.I)
            if m_bab:
                pg = find_page(rf"^{re.escape(m_bab.group(1))}\s*$", first_bab_pg)
            elif m_pas:
                pg = find_page(rf"^{re.escape(m_pas.group(1))}(?:\*{{1,2}}(?:,\*{{1,2}})?)?\s*$", last_pg)
            elif m_bag:
                pg = find_page(rf"^{re.escape(m_bag.group(1))}\b", last_pg)
            else:
                pg = last_pg
        last_pg = pg
        toc.append([lvl, title, pg])
    return toc


def audit_pdf(doc: fitz.Document, body_page_count: int, data: dict):
    body_text = "\n".join(doc[i].get_text("text") for i in range(body_page_count))
    hyphen_space = re.findall(r"[A-Za-z]+-\s+[a-z]+", body_text)
    soft_hyphens = body_text.count("\u00ad")
    stray_jdih = re.findall(r"(?:jdih\.[a-z]+\.go\.id|peraturan\.go\.id)", body_text, re.I)
    dhendianto = re.findall(r"DHendianto", body_text, re.I)
    broken_parens = re.findall(r"\(\s+\d+[a-z]?|\d+[a-z]?\s+\)", body_text)
    print(
        f"Audit ({body_page_count} body pages, {len(doc)} total pages): "
        f"hyphen_space={len(hyphen_space)}, soft_hyphens={soft_hyphens}, "
        f"stray_jdih={len(stray_jdih)}, dhendianto={len(dhendianto)}, broken_parens={len(broken_parens)}"
    )
    if soft_hyphens or stray_jdih or dhendianto or broken_parens:
        raise RuntimeError("Zero-defect audit failed!")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--append-from", default="")
    ap.add_argument("--append-start", type=int, default=0, help="1-based start page to append")
    args = ap.parse_args()

    data = json.loads(Path(args.json).read_text(encoding="utf-8"))
    html_str = build_html(data)

    with tempfile.TemporaryDirectory() as tmp:
        html_path = Path(tmp) / "doc.html"
        raw_pdf = Path(tmp) / "raw.pdf"
        html_path.write_text(html_str, encoding="utf-8")

        subprocess.run(
            [
                CHROME_BIN,
                "--headless=new",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--print-to-pdf={raw_pdf}",
                str(html_path),
            ],
            check=True,
        )

        doc = fitz.open(str(raw_pdf))
        body_page_count = len(doc)

        if args.append_from and args.append_start > 0:
            src = fitz.open(args.append_from)
            doc.insert_pdf(src, from_page=args.append_start - 1, to_page=len(src) - 1)
            src.close()

        toc = stamp_headers_and_build_toc(doc, data, body_page_count)
        doc.set_toc(toc)
        doc.set_metadata(
            {
                "title": f'{data["shortTitle"]} (Bookmarked by iiijul.id)',
                "author": "Julianda Rosyadi (iiijul.id)",
                "creator": "iiijul.id Bookmarked Laws",
            }
        )
        audit_pdf(doc, body_page_count, data)

        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(out_path), garbage=4, deflate=True)
        print(f"Saved {out_path} ({len(doc)} pages, {len(toc)} bookmarks)")


if __name__ == "__main__":
    main()
