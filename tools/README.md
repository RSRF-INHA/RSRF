# Publishing the optimized-model comparison

현재 공개 페이지는 기존 고정 RF 구성 요소 비교만 표시한다. 이후 최적화 실험의 실제 결과를 받으면 다음 절차로 Home의 대표 결과와 Results 상단의 Main results를 갱신할 수 있다. 기존 Ablation/Seasonal analysis 및 예측 사례는 그대로 유지된다.

1. `optimized_results.template.json`을 복사해 별도 JSON을 작성한다. 팀원 결과 파일에서 같은 평가 표본, 시간 분할, 급증 정의, 입력 정보, 평가 지표 정의, 비교 가능한 최적화 예산을 먼저 확인한다. `matched_evaluation_confirmed`는 이 확인을 마친 뒤에만 `true`로 설정한다. 이 스크립트는 결과 형식을 검증하며 실제 실험의 공정성을 자동 증명하지는 않는다.
2. `source`에는 실제 결과 파일의 이름 및 재현 가능한 식별 정보, `protocol`에는 탐색 예산과 Calibration·평가 조건, `baseline_setting` / `rsrf_setting`에는 각 모델의 실제 학습 및 Ensemble 설정을 적는다. `split_edges`는 Train/Validation/Calibration/Evaluation을 나누는 5개 KST 날짜(YYYY-MM-DD, 각 구간 종료일 제외)다. `n`은 두 모델의 공통 회귀 평가 표본 수, `n_surge`는 그중 실제 급증 표본 수다.
3. 두 모델의 1~6시간 가중 평균 예측 MAE, 급증 표본의 1~3시간 MAE, marginal CRPS, 90% interval score, coverage, interval width, regression-derived AP(선택)를 입력한다. coverage와 AP는 0~1 단위. 시간별 MAE는 6개 값이며 전체 MAE와 일치해야 한다. 수치를 임의로 채우거나 과거 별도 평가 수치를 섞지 않는다. 제공된 팀 결과의 원래 포맷이 다르면 정확한 지표 정의를 확인하고 변환한다.
4. Repository 루트에서 실행한다.

```powershell
python tools/publish_optimized_results.py path/to/optimized_results.json
Start-Process .\docs\results.html
```

`docs/index.html`, `docs/results.html`, `docs/assets/figures/optimized-horizon.svg`, `docs/downloads/optimized_results.json`이 생성/갱신된다. 새 JSON은 공개용 집계 수치만 포함한다. 실제 성능에 관계없이 증가·감소 방향과 두 모델의 수치를 그대로 표시한다. 이 네 파일을 확인한 뒤 Commit/Push한다. Raw 데이터 및 모델 파일은 필요하지 않으며 업로드하지 않는다.

현재 템플릿의 null 값은 실제 결과가 아니다. 결과가 없는 상태에서 실행하면 검증 단계에서 중단된다. 이전 평가에 사용했던 기간을 새 독립 Test라고 표기하지 않는다. README의 기존 수치와 설명은 고정 RF 구성 요소 비교로 남겨둔다.
