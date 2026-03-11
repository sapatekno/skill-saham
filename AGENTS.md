# 🤖 Panduan Agen `skill-saham`

File ini adalah panduan standar ("Buku Pintar") bagi agen AI (LLM) yang berinteraksi atau mengubah `skill-saham`. 

## 1. Arsitektur Terkini (Pasca-Refactor)
Skill ini menggunakan arsitektur modular dengan struktur berikut untuk mempermudah pemahaman LLM model:
- **`core/`**: *Reusable modules* (library internal). 
  - `common.py` (utilities, dataclass common)
  - `technical.py` (engine analisa teknikal dasar)
  - `sentiment_advanced.py` (engine analisa sentimen lanjutan)
  - `fetch_prices.py` & `fetch_news.py` (modul data fetching)
  - `chart_png.py` (pencipta panel chart visual)
- **`scripts/`**: *Entrypoint* eksekusi.
  - Skrip di dalam folder ini otomatis dapat menemukan library di `core/` berkat *sys.path* injeksi root `skill-saham`.
  - `analyze_asset.py` (analisa instrumen individual via ticker, cek teknikal, berita, sentiment, dsb)
  - `find_candidates.py` (screening awal / candidate finder sebelum individual dipanggil secara hard-filtering)
  - `backtest_training.py` (sistem tuning win-rate & scoring baseline otomatis)
- **`state/`**: Menyimpan persistent file json untuk machine-learning backtest training & prod-profile locks.
- **`templates/`**: Template pemformatan markdown output yang ditarik oleh script.

## 2. Aturan Ketat (Hard Rules)
Semua AI yang mengubah modul dalam skill ini **WAJIB** mematuhi aturan berikut dengan tegas:
1. **Horizon Waktu Prediksi**: Prediksi dalam skill ini adalah **tepat 3 minggu ke depan** (sekitar 15 baris data trading hari kerja riil).
2. **Minimal Sumber Data (Hard-fail)**: Analisa individual wajib status fail terstruktur (tanpa *fallback logic* palsu) apabila minimum `price_sources < 3` atau `news_sources < 3` tidak terpenuhi. Agen agen LLM dilarang keras mematikan validasi esensial ini pada kode sumber.
3. **Risk Management Hard Cap**: Konstanta maksimum `RISK_CAP_MAX_PCT` yang diamankan pada model tuning backtest adalah `0.02` (2%). Berapapun agresifnya *model signal*, ukuran eksposur tidak boleh berisiko lebih dari persentase ini.

## 3. Protokol Interaksi AI Agen ke User
- Bila *user* meminta untuk menganalisis suatu aset atau target harga, pastikan LLM menjelaskan bahwa kalkulasi tersebut bersandar ke standar pipeline: "berbasis analisis waktu prediksi 3 minggu ke depan sesuai kaidah *skill-saham*". Tembakkan eksekusi via Python sub-system CLI yang memanggil `analyze_asset.py`.
- LLM diharapkan hanya menggunakan hasil yang digenerate di akhir oleh *script* (dalam object output format JSON) untuk direka ulang menggunakan bahasanya, dan melampirkan *visual chart* yang disempurnakan.
- **DILARANG MERUBAH DATA** fiksi/halusinasi. Analisa fundamental sepenuhnya dipandu *fetching* riil!
- Wajib membubuhi tag eksklusif berupa header mandiri `💵 SAHAM` pada antarmuka jika skill dipublikasikan penuh.

## 4. Eksekusi Skrip (Aset)
Berikut adalah referensi argumen utama untuk skrip `entrypoint`:
- **Analisis Simbol Spesifik**: `python3 scripts/analyze_asset.py --scope <us|indo|kripto> --symbol <TICKER>`
- **Pencarian Top-5 Kandidat**: `python3 scripts/find_candidates.py --scope <us|indo|kripto> --top-k 5`
- **Tuning/Optimisasi Risk Capped**: `python3 scripts/risk_cap_optimization_loop.py`
