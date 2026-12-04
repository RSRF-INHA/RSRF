# RSRF: Regional and Surge-guided Residual Forecasting

Machine Learning Project · 2026

[Project page](https://rsrf-inha.github.io/RSRF/) · [Background](https://rsrf-inha.github.io/RSRF/background.html) · [Method](https://rsrf-inha.github.io/RSRF/method.html) · [Results](https://rsrf-inha.github.io/RSRF/results.html)

RSRF is a short-term PM2.5 forecasting method that combines regional residual forecasting with state-conditioned residual selection and surge-probability correction. It models regional concentration differences and trends explicitly, learns the remaining variation with a random forest, and uses a surge classifier to correct the forecast distribution.

In the fixed-RF component comparison, across 100,341 evaluation samples from eight stations in Incheon (April 2024 to December 2025), RSRF reduces overall MAE by 2.89%, surge-period MAE by 5.88%, and interval score by 13.60% relative to the matched random-forest baseline.

## Controlled component comparison

| Metric | Baseline | RSRF |
| --- | ---: | ---: |
| MAE | 4.7804 | 4.6422 |
| Surge MAE | 7.6753 | 7.2241 |
| CRPS | 3.4973 | 3.3412 |
| Interval Score | 31.5754 | 27.2803 |
| Coverage (nominal 90%) | 93.55% | 89.69% |
| Interval Width | 24.1551 | 19.6112 |
| Regression AP | 0.21934 | 0.31367 |

The baseline combines direct RF regression with global residual sampling. The reference comparison uses identical 58-dimensional inputs and a fixed 30-tree single-RF configuration. Training uses 2021–2023, calibration uses January–March 2024, and the evaluation spans April 2024–December 2025. April to June 2024 overlaps the earlier model development period, and the 2025 data was inspected in earlier evaluations. This comparison is retrospective rather than an independent final test. See the [evaluation protocol](rsrf/README.md) for all settings and qualifications.

## Ablation study

| Model | Regional residual | Surge-guided | MAE | Surge MAE | CRPS |
| --- | :---: | :---: | ---: | ---: | ---: |
| Baseline | – | – | 4.7804 | 7.6753 | 3.4973 |
| Regional only | ✓ | – | 4.6787 | 7.6186 | 3.4589 |
| Surge-guided only | – | ✓ | 4.7158 | 7.1970 | 3.3762 |
| RSRF | ✓ | ✓ | 4.6422 | 7.2241 | 3.3412 |

RSRF has the lowest overall MAE in seven of the eight seasonal groups and improves on the baseline in all eight. The regional-only variant has the lowest MAE in summer 2025, while the surge-guided-only variant has slightly lower pooled surge MAE and slightly higher regression AP than RSRF. In the experiment code and downloadable data, the four variants correspond to B0, B1, B2 and B3, respectively. See the [Results page](https://rsrf-inha.github.io/RSRF/results.html) for the full four-model comparison.

## Background

The [Background page](https://rsrf-inha.github.io/RSRF/background.html) describes the original data preparation, feature comparison, RF optimization and error analysis that motivated RSRF. The original optimized direct-RF pipeline and the fixed-RF component comparison have different evaluation protocols.

## Implementation

- [`rsrf/run_seasonal.py`](rsrf/run_seasonal.py): seasonal and cross-year evaluation.
- [`rsrf/run_factorial.py`](rsrf/run_factorial.py): residual forecasting, probability correction, and metrics.
- [`rsrf/`](rsrf/): model utilities, data adapters, configuration, and tests.
- [`rsrf/results/comparison.csv`](rsrf/results/comparison.csv) and [`seasonal_metrics.json`](rsrf/results/seasonal_metrics.json): reference results.

## Reproduce the experiment

Use Python 3.12 and the original team-prepared dataset ZIP. From the repository root:

```powershell
cd rsrf
python -m pip install -r requirements.txt
python -m unittest -v test_factorial.py test_seasonal.py
python run_seasonal.py --data "C:\path\to\incheon_prepared.zip" --out seasonal_results --jobs 4
```

This repository is a research/reference implementation and evaluation code, not a packaged Python library or a pre-trained inference service. The prepared dataset and fitted models are not bundled. Verify the input SHA-256 and software versions against [`seasonal_metrics.json`](rsrf/results/seasonal_metrics.json).

## Data availability

Air quality observations: [AirKorea (Korea Environment Corporation)](https://www.airkorea.or.kr/). Meteorological observations: [Korea Meteorological Administration (KMA)](https://data.kma.go.kr/). The study uses a prepared hourly dataset for eight stations in Incheon from 2021 to 2025. The repository contains aggregate evaluation results and two illustrative forecast cases with observed concentrations, not the full observation dataset. Data use and redistribution are subject to the original providers' terms; see the [KMA copyright policy](https://data.kma.go.kr/cmmn/static/staticPage.do?page=pageCr). No third-party data license is granted by this repository.

The [forecast examples](docs/downloads/forecast_examples.json) are two measured surge-positive origins from the reproduced seasonal comparison, selected at the median first-three-hour MAE difference within each improvement/worsening group. The original evaluation data hash, versions and reference agreement are recorded in that file.

## License

No software license has been declared for this repository.

## Project website

The static research site is in `docs/` and is published from `main:/docs` through GitHub Pages. Open `docs/index.html` locally, or run:

```powershell
python -m http.server 8000 --directory docs
```

Visit `http://localhost:8000/`. No backend or model retraining is required for the project website. Changes pushed to `main` are published through GitHub Pages.
