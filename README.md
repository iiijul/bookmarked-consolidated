# bookmarked-consolidated

Pipeline & Swiss Editorial reader untuk menata ulang peraturan perundang-undangan Indonesia (*peraturan tunggal* maupun *naskah konsolidasi*) menjadi:
1. **PDF Swiss Editorial ber-bookmark bertingkat** (A4, indentasi pasal/ayat/huruf/angka sejajar lurus, *lossless Lampiran append*, dan audit *zero-defect*).
2. **Pratinjau HTML Full-Page Interaktif** (*freeze pane* atas & kiri, pencarian pasal, filter perubahan `*`/`**`, panel lipat **Konsiderans** & **Penjelasan Pasal**, serta tombol **HTML ↓** untuk mengunduh salinan *offline* mandiri).
3. **Plugin WordPress & Agent Skill** untuk otomatisasi publikasi.

Dikembangkan oleh **Julianda Rosyadi** ([iiijul.id/bookmarked-laws](https://iiijul.id/bookmarked-laws/)).

**Live Demo (GitHub Pages):** https://iiijul.github.io/bookmarked-consolidated/

---

## Struktur Repositori

```text
bookmarked-consolidated/
├── index.html                  # Halaman indeks demo (siap GitHub Pages)
├── viewer/
│   └── index.html              # Swiss Editorial HTML Reader (online & offline)
├── data/                       # 9 contoh JSON peraturan domain publik (UU/PP/Perpres/PMK)
├── scripts/
│   ├── build_preview_json.py   # Ekstraktor PDF -> JSON terstruktur (Mode A & B)
│   ├── render_swiss_pdf.py     # Generator PDF Swiss Editorial + bookmark + audit
│   └── bookmark_law.py         # Injektor TOC bookmark PDF bertingkat
├── wordpress/
│   └── bookmarked-laws-viewer.php  # Plugin WordPress full-page [bookmarked_law_preview]
├── skill/
│   └── SKILL.md                # Template Agent Skill (sanitized)
├── requirements.txt
└── LICENSE
```

## Peraturan Contoh yang Disertakan (`data/`)

Seluruh naskah peraturan perundang-undangan resmi Republik Indonesia berstatus **domain publik** (Pasal 43 huruf a UU Hak Cipta):

| Slug | Peraturan | Mode | Struktur |
|---|---|---|---|
| `perpres-16-2018-konsolidasi` | Perpres 16/2018 jo. Perpres 12/2021 jo. Perpres 46/2025 | Konsolidasi | 15 BAB, 109 Pasal (15 sisipan), 72 perubahan, 69 bookmark |
| `pmk-62-2023-konsolidasi` | PMK 62/2023 jo. PMK 107/2024 jo. PMK 41/2026 | Konsolidasi | 11 BAB, 267 Pasal, 73 perubahan, Lampiran I–IV |
| `uu-ite-konsolidasi` | UU ITE (UU 11/2008 jo. 19/2016 jo. 1/2024) | Konsolidasi | 13 BAB, 63 Pasal, 23 perubahan |
| `uu-6-2023` | UU 6/2023 — Cipta Kerja (jo. Perppu 2/2022) *(catatan Putusan MK 168/PUU-XXI/2023, 112/PUU-XXIII/2025, 168, 203, & 213/PUU-XXIII/2025)* | Tunggal | 15 BAB, 186 Pasal, 1.127 hal., 99 bookmark |
| `uu-1-2022` | UU 1/2022 — HKPD *(catatan Putusan MK 19/PUU-XXII/2024)* | Tunggal | 12 BAB, 193 Pasal, Penjelasan 193/193 |
| `uu-17-2003` | UU 17/2003 — Keuangan Negara | Tunggal | 11 BAB, 39 Pasal, Penjelasan 39/39 |
| `uu-1-2004` | UU 1/2004 — Perbendaharaan Negara | Tunggal | 14 BAB, 74 Pasal, Penjelasan 74/74 |
| `uu-15-2004` | UU 15/2004 — Pemeriksaan Keuangan Negara | Tunggal | 8 BAB, 29 Pasal, Penjelasan 29/29 |
| `pp-1-2024` | PP 1/2024 — Harmonisasi Kebijakan Fiskal Nasional | Tunggal | 8 BAB, 99 Pasal, Penjelasan 99/99 |

---

## Cara Menjalankan Secara Lokal

### 1. Buka Pratinjau HTML (Viewer)
Jalankan server statis dari root repositori:

```bash
python3 -m http.server 8000
```

Lalu buka `http://127.0.0.1:8000/` (atau langsung `http://127.0.0.1:8000/viewer/index.html?doc=uu-1-2022`).

### 2. Ekstrak PDF → JSON & Render PDF Swiss Editorial
Pasang dependensi Python (`pymupdf`) dan pastikan Google Chrome terpasang untuk rendering PDF headless:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Ekstrak PDF resmi menjadi JSON terstruktur:

```bash
python3 scripts/build_preview_json.py \
  --pdf input.pdf \
  --mode single \
  --slug uu-contoh \
  --title "Undang-Undang Nomor ... Tahun ..." \
  --short-title "UU .../..." \
  --pdf-url "https://example.com/uu-contoh.pdf" \
  --out data/uu-contoh.json
```

Render ulang menjadi PDF Swiss Editorial ber-bookmark + audit otomatis:

```bash
python3 scripts/render_swiss_pdf.py \
  --json data/uu-contoh.json \
  --out output_swiss_bookmark.pdf
```

*(Untuk peraturan dengan Lampiran tabel teknis seperti PMK, tambahkan `--append-from source.pdf --append-start <halaman>` agar Lampiran disambung secara lossless.)*

### 3. Pasang sebagai Plugin WordPress
Kemas `wordpress/bookmarked-laws-viewer.php`, `viewer/`, dan `data/` ke dalam satu folder `bookmarked-laws-viewer/` lalu unggah sebagai plugin ZIP di WordPress. Gunakan shortcode pada halaman mana pun:

```text
[bookmarked_law_preview id="uu-1-2022"]
```

Plugin akan otomatis merender halaman secara *full-page* dengan tombol kembali ke halaman indeks `/bookmarked-laws/`.

### 4. Gunakan sebagai Agent Skill
Salin `skill/SKILL.md` dan `scripts/` ke direktori skill agen Anda, lalu ganti placeholder `<WP_SITE_ID>`, `<GDRIVE_FOLDER_ID>`, dan `<YOUR_DOMAIN>` sesuai konfigurasi Anda.

---

## Lisensi

Kode sumber (skrip Python, viewer HTML/CSS/JS, dan plugin WordPress) dirilis di bawah **MIT License** — lihat [LICENSE](LICENSE). Naskah peraturan perundang-undangan Indonesia pada folder `data/` merupakan domain publik sesuai Pasal 43 huruf a UU Nomor 28 Tahun 2014 tentang Hak Cipta.
