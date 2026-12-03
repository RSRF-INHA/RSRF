from __future__ import annotations

import numpy as np
import pandas as pd

SPATIAL_FEATURES = [
    'other_pm25_mean',
    'other_pm25_max',
    'other_pm25_count',
    'other_pm25_mean_chg1',
    'other_pm25_mean_chg3',
    'other_pm25_minus_local',
]


def regional_features(z: pd.DataFrame) -> pd.DataFrame:
    actual = z.pm25_truth.where(z.pm25_observed)
    panel = z.assign(_actual=actual).pivot(
        index='timestamp', columns='station_id', values='_actual'
    ).sort_index()
    changes = {h: panel - panel.shift(h, freq='h') for h in (1, 3)}
    out = pd.DataFrame(np.nan, index=z.index, columns=SPATIAL_FEATURES, dtype='float64')
    out['other_pm25_count'] = 0.0
    for sid, idx in z.groupby('station_id', sort=False).groups.items():
        times = pd.DatetimeIndex(z.loc[idx, 'timestamp'])
        other = panel.drop(columns=sid)
        if other.shape[1] == 0:
            continue
        mean = other.mean(axis=1).reindex(times).to_numpy()
        out.loc[idx, 'other_pm25_mean'] = mean
        out.loc[idx, 'other_pm25_max'] = other.max(axis=1).reindex(times).to_numpy()
        out.loc[idx, 'other_pm25_count'] = other.count(axis=1).reindex(times).to_numpy()
        for h in (1, 3):
            out.loc[idx, f'other_pm25_mean_chg{h}'] = changes[h].drop(columns=sid).mean(axis=1).reindex(times).to_numpy()
        out.loc[idx, 'other_pm25_minus_local'] = mean - actual.loc[idx].to_numpy()
    return out.astype('float32')
