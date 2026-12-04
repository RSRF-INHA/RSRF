# RSRF: Experiment protocol

Reference implementation and evaluation of Regional and Surge-guided Residual Forecasting (RSRF). The repository contains the experiment code, configuration, and reference metrics. The prepared input dataset and fitted models are not included.

## Run the experiments

From the `rsrf/` directory, use Python 3.12 and install the dependencies:

```powershell
python -m pip install -r requirements.txt
python -m unittest -v test_factorial.py test_seasonal.py
python run_seasonal.py --data path/to/incheon_prepared.zip --out seasonal_results --jobs 4
```

Use a new output directory for each run. The reference software versions and the SHA-256 of the prepared input ZIP are recorded in `results/seasonal_metrics.json`.

## Models

| Experiment ID | Model | Regional residual forecasting | Surge-guided residual correction |
| --- | --- | :---: | :---: |
| B0 | Baseline (direct RF + global residual sampling) | | |
| B1 | Regional only | ✓ | |
| B2 | Surge-guided only | | ✓ |
| B3 | RSRF | ✓ | ✓ |

All four variants share the same 58-dimensional inputs and RF settings: 30 trees, max depth 10, min samples leaf 20, max features 0.5, seed 2026. A shared calibrated classifier estimates the probability that PM2.5 increases by at least 9 μg/m³ within three hours (training-set P90). Two regressors predict six future concentrations directly or via a regional anchor and residuals, respectively. The calibration pool contains 4,000 residual vectors; each predictive distribution uses 256 samples. Corresponding variants share residual sampling indices where applicable. If either surge or non-surge group is absent, uniform weights are used.

## Evaluation protocol

- Train: 2021–2023. Calibration: January–March 2024. Evaluation: April–June 2024, July–December 2024, and January–December 2025 (KST). Forecast origins whose six-hour targets cross a split boundary are excluded. The imputer, regional anchor and scaler are fitted on Train; the classifier calibrator and residual pool are built on Calibration.
- All metrics use common complete measured six-hour targets. `mae_mean` and `mae_median` refer to the distribution mean and median. `surge_mae_mean` is MAE over the first three horizons for observed surge-positive origins. `crps` is mean marginal CRPS; interval coverage is marginal. `event_ap` is computed from the regression distribution, not from the shared RF classifier.
- Seasonal groups use the month of the forecast origin: spring (March–May), summer (June–August), autumn (September–November), winter (January–February and December of the same year). Spring and winter 2024 are incomplete. The 2025 calendar-winter group is non-contiguous; a separate December 2024–February 2025 group is provided. Forecasts can cross internal season boundaries. Additional matched-month groups overlap with the seasonal and annual groups. The `all` group is computed on pooled samples; do not sum or average overlapping groups.
- The April–June 2024 reference comparison is retained in `reference_q2.json`. The evaluation is retrospective: April–June 2024 overlaps earlier model development, and the 2025 data was inspected in earlier evaluations. Paired seven-day block bootstrap intervals are descriptive. The reported performance concerns the fixed RF settings and the prepared historical dataset.

## Outputs

- `results/comparison.csv`: group and model summary, sample counts, error and probabilistic metrics.
- `results/seasonal_metrics.json`: detailed metrics, per-horizon results, input hash, software versions, anchor coefficients, reference agreement, and paired bootstrap intervals.
- `results/run.log` and `results/unit_test.log`: execution and test records.

## Data sources

Air quality: [AirKorea (Korea Environment Corporation)](https://www.airkorea.or.kr/). Meteorology: [Korea Meteorological Administration](https://data.kma.go.kr/). The prepared dataset is not distributed; obtain the source data under the respective providers' terms.

## AirSwap historical replay

[AirSwap](https://rsrf-inha.github.io/RSRF/airswap/) uses the B3 predictive distribution to compare activity schedules over six hours. The frontend is static; the supplied forecast snapshots were generated from the original prepared dataset with the fixed RF configuration. No real-time forecast is implied.

`serve_b3.py` trains and exports the B3 inference bundle independently of the evaluation script. Its replay function requires measured current observations, checks the training feature schema and uses only data rows at or before the forecast origin. The upstream prepared features are inherited from the research dataset. Run from `rsrf/`:

```powershell
python serve_b3.py --data path/to/incheon_prepared.zip --bundle ../artifacts/rsrf_b3.joblib --train --verify --export ../docs/airswap/forecasts.js
```

To reuse the saved bundle, omit `--train`. `--as-of` accepts an hourly KST timestamp (repeat to export several origins). The exporter requires the reference input ZIP hash; `--verify` compares the pooled B3 metrics with `results/seasonal_metrics.json`. Keep the prepared data and model bundle private. Load only trusted model files with the reference dependency versions. The published snapshots contain generated forecasts and weighted paths, not source observations or model weights.

The planner in `docs/airswap/optimizer.js` minimizes the expected outdoor concentration-time index (or a sum of marginal upper-quantile scores) with fixed durations, immovable activities, permitted start-time shifts and non-overlap constraints. It uses twelve half-hour slots within the six-hour forecast horizon and supports up to eight activities. It computes schedule differences from the same weighted forecast paths; these are model-based estimates, not measured exposure or health outcomes.

Run the planner tests from the repository root with Node.js:

```powershell
node tests/test_airswap_planner.js
```
