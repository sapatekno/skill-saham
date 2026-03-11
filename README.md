# skill-saham

Skill untuk analisa saham/kripto horizon 3 minggu dengan hard validation sumber data.

## Struktur
- `SKILL.md`: trigger, kontrak output, hard-fail condition.
- `scripts/analyze_asset.py`: entrypoint analisa simbol.
- `scripts/backtest_training.py`: training + backtesting + tuning + scoring.
- `scripts/generate_training_report.py`: laporan harian per scope.
- `templates/analysis_output_v1|v2|v3.md`: varian format output analisa.
- `templates/training_report_v1|v2|v3.md`: varian format laporan training.
- `templates/VARIANTS.md`: dokumentasi perbedaan visual varian.
- `state/`: persistence skor, tuning params, dan log training.

## Cara Pakai
Analisa satu simbol:
```bash
python3 skills/skill-saham/scripts/analyze_asset.py --scope indo --symbol BBCA
python3 skills/skill-saham/scripts/analyze_asset.py --scope us --symbol AAPL
python3 skills/skill-saham/scripts/analyze_asset.py --scope kripto --symbol BTCUSDT
```

Training/backtest:
```bash
python3 skills/skill-saham/scripts/backtest_training.py --scope indo
python3 skills/skill-saham/scripts/backtest_training.py --scope us
python3 skills/skill-saham/scripts/backtest_training.py --scope kripto
```

Cari kandidat top-5 sebelum analisa per simbol:
```bash
python3 skills/skill-saham/scripts/find_candidates.py --scope indo --top-k 5
python3 skills/skill-saham/scripts/find_candidates.py --scope us --top-k 5
python3 skills/skill-saham/scripts/find_candidates.py --scope kripto --top-k 5
```

Generate laporan harian:
```bash
python3 skills/skill-saham/scripts/generate_training_report.py --scope indo
python3 skills/skill-saham/scripts/generate_training_report.py --scope us
python3 skills/skill-saham/scripts/generate_training_report.py --scope kripto
```

Switch varian format report (default `V2`):
```bash
SKILL_SAHAM_REPORT_VARIANT=V1 python3 skills/skill-saham/scripts/analyze_asset.py --scope indo --symbol BBCA
SKILL_SAHAM_REPORT_VARIANT=V2 python3 skills/skill-saham/scripts/analyze_asset.py --scope indo --symbol BBCA
SKILL_SAHAM_REPORT_VARIANT=V3 python3 skills/skill-saham/scripts/generate_training_report.py --scope indo
```

## Troubleshooting
- `PRICE_SOURCES_INSUFFICIENT`: sumber harga valid kurang dari 3. Cek koneksi, simbol, atau market sedang tutup.
- `NEWS_SOURCES_INSUFFICIENT`: sumber berita valid kurang dari 3. Coba ulang setelah beberapa menit.
- `TECHNICAL_DATA_INSUFFICIENT`: data OHLC terlalu sedikit untuk indikator.
- `CHART_RENDER_FAILED`: generator PNG gagal, cek izin tulis `output_to_user/`.
- Jika endpoint membatasi akses (`HTTP 429/403`), script otomatis mencoba fallback source lain.

## Catatan
- Tidak menggunakan data sintetis/fiktif.
- Analisa gagal secara terstruktur jika minimum sumber tidak terpenuhi.
- Laporan training/report wajib menampilkan waktu WIB (`Asia/Jakarta`).
- Laporan training wajib mencantumkan data range backtesting (`start_date` s/d `end_date`) minimal per scope.
- Output user-facing saat skill aktif wajib menyertakan tag `💵 SAHAM`.
- Objective training/backtesting menggunakan mode `WIN_RATE_FIRST_RISK_CAPPED` (pass-rate prioritas utama, directional hit rate prioritas kedua, score internal sekunder) untuk semua scope `indo/us/kripto`.
- Risk per trade hard cap `<= 2%` modal dengan ATR stop + position sizing.
- Objective tuning menambahkan penalti untuk risk exposure tinggi agar optimisasi tidak sekadar mengejar skor.
- Engine strategi default: trend filter MA + momentum trigger RSI/MACD/ADX + ATR stop/sizing.
- News/sentiment engine lanjutan aktif: source tiering, relevance scoring, event-type classifier, time-decay, surprise-vs-expectation, confidence gate, regime-aware fusion, high-impact risk overlay.
- Production profile lock + champion-challenger aktif: profile baseline eksplisit, promotion guard (`win-rate drop >2pp` atau `risk compliance <100%` => reject), rollback ke champion params jika challenger gagal.
- VCP default dipakai sebagai filter tambahan (`vcp_mode=FILTER`) agar coverage simbol tetap baik; mode opsional `VCP_STRICT` tersedia jika ingin wajib.
- Untuk cron harian, direkomendasikan menjalankan `--iterations 5` per scope agar latihan maksimal.
- Chart renderer sekarang menampilkan multi-panel premium:
  - Candlestick + volume + support/resistance + action annotation
  - MA fast/slow overlay
  - ATR label
  - Proyeksi 3 minggu (dashed) + confidence shading jika forecast tersedia
  - Label harga kanan untuk garis support/resistance/current/forecast
  - Timeline tick label yang lebih jelas/readable
  - Varian style chart: `SKILL_SAHAM_CHART_VARIANT=A|B|C` (default `A`, production lock saat ini)
- Fallback chart:
  - Jika data tambahan terbatas, chart utama tetap dibuat dengan fallback label seperlunya.
