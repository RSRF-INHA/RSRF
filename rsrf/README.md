# AirSwap: frozen B0–B3 seasonal and cross-year comparison

This package extends the existing controlled B0–B3 experiment, without developing or tuning another algorithm. The prepared input ZIP and deployed 200-tree GP-BO model are not modified. The original factorial code and Q2 reference metrics are bundled to check reproducibility. No training data or fitted model is included.

## Run on Windows

Extract to a new folder and open PowerShell in that folder. Use the existing `airswap` Python environment.

```powershell
conda shell.powershell hook | Out-String | Invoke-Expression
conda activate airswap
python -m unittest -v test_factorial.py test_seasonal.py
python run_seasonal.py --data "$HOME\Desktop\ML\AirSwap_Model_Ready\data\incheon_prepared.zip" --out seasonal_results --jobs 4
Get-Content seasonal_results\comparison.csv -Encoding UTF8
```

Use a fresh output directory for a repeated run. Requirements: Python 3.12 or compatible, NumPy 2.3.5, pandas 2.2.3, scikit-learn 1.8.0, threadpoolctl (scikit-learn dependency). Reference execution versions and input SHA-256 are recorded in `results/seasonal_metrics.json`.

## Protocol

- Train: 2021–2023. Calibration: Jan–Mar 2024. Evaluation: Apr–Jun 2024, Jul–Dec 2024, Jan–Dec 2025. KST. Purge the last six forecast-origin hours of each split to prevent targets crossing split boundaries. A single frozen classifier and two single-RF regressors are shared across all evaluation dates.
- Same 58-dimensional A3 features, RF hyperparameters, seed 2026, train-only P90 surge threshold +9 ug/m3, calibration residual pool size 4,000, 256 forecast samples, and weighting formula as the preceding B0–B3 experiment. The imputer, anchor and scaler use Train only; the probability calibrator and residual pool use Jan–Mar 2024 only. No adaptive weights, ESS constraints, additional features, BO, or multi-RF ensemble.
- B0: direct concentration RF plus global residual sampling. B1: regional anchor + residual RF plus global residual sampling. B2: direct RF plus state-conditioned residual sampling and original classifier-guided reweighting. B3: both proposed algorithms. The same calibration rows and common random sample indices or nearest-neighbor indices are used for corresponding comparisons. The original Q2 evaluation is first in the sampling sequence so the previous experiment can be reproduced.
- All metrics use the same complete measured six-hour targets. `event_ap` refers to the regression distribution's implied surge score; the independent classifier itself is identical in all variants. `mae_mean` and `mae_median` distinguish distribution mean/median. `surge_mae_mean` is mean forecast MAE over the first three horizons on observed surge-positive origins. `crps` is the average marginal CRPS, not a joint trajectory score; coverage is marginal. Raw samples are internal numerical representations of the forecast distribution, not a new application or scheduling feature.
- Seasons are grouped by forecast-origin calendar month (spring Mar–May, summer Jun–Aug, autumn Sep–Nov, winter Jan–Feb and Dec of the same calendar year). For 2024, only Apr–May and Dec are available for evaluation; these are explicitly incomplete seasons. The 2025 winter calendar group contains non-contiguous months. A separate contiguous Dec 2024–Feb 2025 winter group is supplied. Forecasts may cross internal season boundaries; evaluation origins define season membership. Additional matched-month groups compare Apr–Dec in both years, Apr–May and Dec. Groups overlap: never sum or average all summary rows together. The `all` group is the actual pooled estimate, not a mean of seasonal APs.
- These are controlled single-RF (30-tree) research comparisons, not results for the earlier 200-tree deployed model. 2025 was already inspected in the original project; these extended comparisons are exploratory, not an independent final test. Upstream team preprocessing is inherited and full causal/operational auditing remains pending. No model settings are selected using the new evaluation rows. The seven-day paired block bootstrap intervals are descriptive and do not establish general statistical significance.

## Outputs

- `comparison.csv`: group/model summary including sample counts, MAE/RMSE, surge MAE, marginal CRPS, interval score, coverage, width, event AP/Brier, and ESS.
- `seasonal_metrics.json`: detailed metrics, per-horizon results, protocol, Q2 reproduction differences, anchor coefficients and pooled paired bootstrap differences versus B0.
- `run.log`, `unit_test.log`: actual execution records (reference results included in the delivered package).
