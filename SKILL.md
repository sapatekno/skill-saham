---
name: skill-saham
description: Equity and crypto analysis workflow for Indonesian, US, and crypto scopes.
---

# skill-saham

<instructions>
Dependency wajib:
- Skill ini harus dieksekusi setelah `skill-axiom` aktif sebagai proses awal utama.

Gunakan skill ini WAJIB saat intent pengguna terkait saham/kripto: analisa ticker, prediksi harga, teknikal, sentimen berita, rekomendasi beli/jual/tunggu.

## Trigger Intent (Mandatory)
Aktifkan jika prompt mengandung salah satu pola:
- Kode saham/ticker (contoh: BBCA, TLKM, AAPL, TSLA, BTCUSDT, ETH)
- Kata kunci: saham, stock, emiten, analisa teknikal, support, resistance, target harga, buy/sell, kripto, crypto
- Permintaan prediksi horizon waktu (khusus skill ini: tepat 3 minggu ke depan)

## Scope Wajib
Analisa harus memilih tepat satu scope:
- `indo` untuk saham Indonesia
- `us` untuk saham US
- `kripto` untuk aset kripto

Jika scope ambigu, lakukan klarifikasi singkat sebelum analisa.

## Tahap Awal Wajib (Candidate Finder)
Sebelum analisa individual simbol, jalankan candidate finder untuk mendapatkan 5 kandidat terbaik saat ini:
- `python3 skills/skill-saham/scripts/find_candidates.py --scope <indo|us|kripto> --top-k 5`
- Pipeline candidate finder wajib:
  - hard gate data minimum (`>=3` sumber harga dan `>=3` sumber berita),
  - scoring bertahap (trend/regime, momentum, setup quality, sentiment fusion, risk engine <=2%),
  - diversification pass agar top-5 tidak terlalu terkonsentrasi tema/sektor (bila metadata tersedia).

## Kontrak Analisa
Untuk setiap analisa simbol:
1. Wajib ambil data harga multi-sumber minimal 3 sumber valid.
2. Wajib ambil berita/sentimen multi-sumber minimal 3 sumber valid.
3. Wajib lakukan analisa teknikal + ringkasan berita/sentimen.
4. Wajib prediksi horizon tepat 3 minggu ke depan.
5. Wajib membuat chart PNG berisi candlestick, volume, support-resistance, dan label aksi.
   - Style chart premium pastel-professional (background terang lembut, grid halus, warna aksi konsisten).
   - Overlay wajib: MA fast/slow, ATR label/mini-indicator.
   - Panel RSI/MACD tidak ditampilkan pada mode chart premium revisi ini.
   - Jika tersedia: garis proyeksi 3 minggu (dashed) + confidence shading.
   - Garis horizontal penting (support/resistance/current/forecast) wajib diberi label harga di sisi kanan chart.
   - Timeline/sumbu waktu wajib punya tick label yang readable.
   - Varian style chart via env `SKILL_SAHAM_CHART_VARIANT=A|B|C` (default `A`).
   - Production lock saat ini: gunakan varian `A` sebagai default permanen kecuali user override eksplisit.
   - Fallback jika data panel tidak cukup: panel tetap dirender dengan label `DATA LIMITED` (tidak hard-fail selama chart utama terbentuk).
6. Jangan gunakan data palsu. Jika data kurang dari minimum sumber, hasilkan hard-fail terstruktur.

## Output Wajib
Tag wajib saat skill ini aktif:
- Baris terpisah `💵 SAHAM` harus selalu ditampilkan pada output user-facing ketika `skill-saham` dipanggil.

Output harus memuat:
- Harga hari ini
- Saran aksi (`beli`/`jual`/`tunggu`) dengan emoji status:
  - `🟢` untuk BUY/BELI
  - `🔴` untuk SELL/JUAL
  - `🟠` untuk TUNGGU
- Tepat setelah saran aksi: field `Keyakinan` (persen, dibatasi 50-95)
- Jika `beli`: target harga masuk + take profit
- Jika `jual`: harga ideal jual
- Support dan resistance terdekat
- Ringkasan teknikal
- Ringkasan berita/sentimen
- Prediksi harga 3 minggu
- Path chart PNG di `output_to_user/`

## Aturan Laporan Training (Permanen)
- Semua laporan training/report (termasuk report harian jam 06:00) WAJIB menampilkan waktu dalam format WIB (`Asia/Jakarta`).
- Semua hasil training/backtesting WAJIB menyertakan data range (`tanggal mulai` sampai `tanggal akhir`) minimal per scope, ideal per simbol.

## Objective Training (Permanen, Semua Scope)
- Objective utama training/backtesting adalah `WIN_RATE_FIRST_RISK_CAPPED`:
  - prioritas 1: naikkan `symbol pass rate` (persentase simbol PASS),
  - prioritas 2: naikkan `directional hit rate` (akurasi arah prediksi),
  - optimisasi wajib penalize eksposur risiko tinggi,
  - score internal hanya indikator sekunder.
- Aturan ini berlaku permanen untuk seluruh scope: `indo`, `us`, `kripto`.
- Aturan wajib lain tetap berlaku: minimum 3 sumber harga + minimum 3 sumber berita/sentimen, hard-fail jika kurang.
- Hard cap risiko per trade wajib: `nominal risk <= 2% modal` menggunakan ATR stop + position sizing.
- Strategi teknikal default: trend filter MA + momentum RSI/MACD/ADX + ATR stop/sizing, dengan VCP sebagai `FILTER` tambahan (bukan wajib keras).
- Mode opsional `VCP_STRICT` didukung jika user meminta VCP dijadikan syarat wajib.
- Metodologi news/sentiment lanjutan wajib aktif untuk mendukung sinyal teknikal:
  - source tiering
  - symbol relevance scoring
  - event-type classifier
  - time-decay sentiment
  - surprise-vs-expectation feature
  - sentiment confidence gate
  - regime-aware fusion with technical
  - risk overlay untuk high-impact events
- Production profile lock wajib:
  - simpan baseline champion per scope pada profile eksplisit,
  - challenger tidak boleh dipromosikan jika win-rate turun >2pp atau risk compliance <100%,
  - jika challenger ditolak, rollback ke champion params (production tetap lock).

## Hard Fail Conditions
Hasil analisa HARUS gagal (`status=FAIL`) jika salah satu terjadi:
- Sumber harga valid < 3
- Sumber berita valid < 3
- Data harga utama tidak cukup untuk indikator teknikal
- Chart gagal dibuat

Format fail wajib JSON terstruktur:
```json
{
  "status": "FAIL",
  "reason_code": "PRICE_SOURCES_INSUFFICIENT",
  "message": "Valid price sources 2/3",
  "details": {
    "scope": "us",
    "symbol": "AAPL",
    "price_sources_ok": ["yahoo_chart", "stooq"],
    "price_sources_failed": ["yahoo_spark"],
    "news_sources_ok": ["google_news", "bing_news"],
    "news_sources_failed": ["yahoo_rss"]
  }
}
```

## Eksekusi Script
Gunakan entrypoint ini:
- `python3 skills/skill-saham/scripts/analyze_asset.py --scope <indo|us|kripto> --symbol <TICKER>`

Training/backtesting:
- `python3 skills/skill-saham/scripts/backtest_training.py --scope <indo|us|kripto>`
- `python3 skills/skill-saham/scripts/generate_training_report.py --scope <indo|us|kripto>`

## Output Schema
Gunakan template varian: `skills/skill-saham/templates/analysis_output_v1|v2|v3.md`.
Jangan kirim analisa non-terstruktur.
Tetap patuhi tag wajib `💵 SAHAM` pada output user-facing.
Varian template bisa dipilih via env `SKILL_SAHAM_REPORT_VARIANT=V1|V2|V3` (default `V2`).
</instructions>
