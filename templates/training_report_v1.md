💵 SAHAM
# Laporan Training Harian - {{scope}}

## Ringkasan Sesi
- Objective Mode: {{objective_mode}}
- Run At (WIB): {{run_at_wib}}
- Run At (UTC): {{run_at}}
- Saham/Asset Diambil: {{sample_symbols}}
- Symbol Pass/Fail: {{pass_count}} / {{fail_count}}
- Win-Rate/Fail-Rate: {{win_rate_pct}}% / {{fail_rate_pct}}%
- Directional Hit Rate: {{directional_hit_rate_pct}}%
- Avg R-Multiple Proxy: {{avg_r_multiple_proxy}}
- Risk Cap Compliance (<=2%): {{risk_cap_compliance_pct}}% (consistent={{risk_cap_consistent}})
- Skor Keahlian Scope: {{score_before}} -> {{score_after}} (delta {{score_delta}})
- Production Config: changed={{production_config_changed}}, decision={{production_status}} ({{production_reason}})
- Production Profile: {{production_profile_path}}

## Tuning Up
- Parameter Sebelum: {{params_before}}
- Parameter Sesudah: {{params_after}}
- Status: tuning otomatis diterapkan berdasarkan hasil backtest terbaru.

## Roleplay Backtesting Per Simbol
{{symbol_sections}}
