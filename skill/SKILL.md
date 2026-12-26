---
name: bookmarked-consolidated
description: Automate turning Indonesian legislation PDFs (single regulations or consolidated texts / naskah konsolidasi) into Swiss Editorial bookmarked PDFs and full-page interactive HTML previews with offline download support.
---

# Bookmarked & Consolidated Laws Workflow

End-to-end pipeline for Indonesian legislation (*peraturan perundang-undangan*): official JDIH acquisition → clean structured JSON → Swiss Editorial PDF with hierarchical bookmarks → zero-defect audit → Google Drive + WordPress full-page HTML preview.

## Configuration Placeholders
Replace these placeholders with your own targets:
- **WordPress site (`wpcom_site`)**: `<WP_SITE_ID>` (`https://<YOUR_DOMAIN>`)
- **WordPress index page**: `<INDEX_PAGE_ID>` (`https://<YOUR_DOMAIN>/bookmarked-laws/`)
- **Google Drive folder**: `<GDRIVE_FOLDER_ID>`
- **Naming convention**: `<prefix>_<Jenis>_Nomor_<No>_Tahun_<Tahun>_<TopikRingkas>_bookmark.pdf`
- **Bundled scripts**: `scripts/build_preview_json.py`, `scripts/render_swiss_pdf.py`, `scripts/bookmark_law.py` (requires `pymupdf` and Headless Chrome)

## Source & Copyright Policy
- **Public publishing**: Always use **official government JDIH PDFs** (`peraturan.go.id`, `peraturan.bpk.go.id`, `jdih.kemenkeu.go.id`, `jdih.setneg.go.id`) — public domain under Pasal 43 huruf a UU Hak Cipta. Prefer native digital text PDFs over scanned OCR PDFs; if only scanned PDFs exist, re-OCR cleanly and cross-check against the source pages.
- **Paywalled / third-party PDFs**: Keep strictly private; never publish publicly.

## Mode A (Single Regulation) & Mode B (Consolidated Text) Pipeline

1. **Acquire & verify source PDF**:
   - Verify actual title/number/year on page 1 (never trust filenames blindly).
   - Check legal status, amendments, and relevant Putusan MK / MA.
2. **Extract structured JSON**:
   ```bash
   python3 scripts/build_preview_json.py \
     --pdf <source.pdf> \
     --mode <auto|single|consolidated> \
     --slug <slug> \
     --title "<Full Official Title>" \
     --short-title "<Short Title>" \
     --pdf-url "<PUBLIC_PDF_URL>" \
     --out data/<slug>.json
   ```
   - Extracts **Konsiderans**, **Batang Tubuh** (`BAB` → `Bagian` → `Paragraf` → `Pasal`), **Penjelasan** (`I. UMUM` + `II. PASAL DEMI PASAL`), amendment history (Mode B), and **Lampiran** index.
   - Applies contextual list nesting (`depth-1` aligned with first letter of `(1)`, `depth-2` aligned with first letter of `a.`) and splits inline `; dan` / `; atau` / `; dan/atau` items.
3. **Mandatory Zero-Defect Audit (before rendering/uploading)**:
   Verify programmatically on JSON and rendered PDF:
   - `0` missing sequential Pasals and `0` duplicate Pasals.
   - `0` merged ayats (`(?<=[.\*])\s+\(\d+[a-z]?\)\s+[A-Z"“\[]`).
   - `0` stray JDIH/Setneg/BPK watermarks or running page headers inside Pasal text.
   - `0` soft hyphens (`\u00ad`) and `0` broken paren spacings.
   - `100%` `Penjelasan Pasal Demi Pasal` coverage (Mode A) and `100%` BAB/Bagian bookmark accuracy.
4. **Render Swiss Editorial PDF & inject bookmarks**:
   ```bash
   python3 scripts/render_swiss_pdf.py \
     --json data/<slug>.json \
     --out <output_bookmark.pdf>
   ```
   - For regulations with heavy Lampiran tables/forms, pass `--append-from <latest_pdf> --append-start <page>` to append Lampiran pages losslessly.
   - Re-sync final PDF page numbers (`Hal. X`, `pageCount`, `bookmarkCount`, `fileSize`) into `data/<slug>.json`.
5. **Publish**:
   - Upload PDF to `<GDRIVE_FOLDER_ID>` (or `gdrive mutate update <FILE_ID> <pdf>` to preserve existing links) and enable public reader access.
   - Package `wordpress/bookmarked-laws-viewer.php`, `viewer/`, and `data/` into the WordPress plugin ZIP and update on `<YOUR_DOMAIN>`.
   - Create child page `/bookmarked-laws/<slug>/` with `[bookmarked_law_preview id="<slug>"]` and add `Pratinjau HTML` + `Unduh PDF ↗` links to `<INDEX_PAGE_ID>`.
