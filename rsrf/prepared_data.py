from __future__ import annotations
import json
import zipfile
from pathlib import Path
import numpy as np
import pandas as pd
from incheon_data import parse_time

FEATURES = ['PM25','PM10','NO2','CO','temp_c','wind_speed_ms','wind_dir_sin','wind_dir_cos','rain_mm','sea_pressure_asos112','pm_lag1','pm_lag3','pm_lag6','pm_chg1','pm_chg3','pm_chg6','pm_mean3','pm_mean6','hour_sin','hour_cos','month_sin','month_cos','weekday','stn_823611','stn_823613','stn_823631','stn_823652','stn_823705','stn_823706','stn_823802','stn_831493','humidity_pct','humidity_pct_missing','O3','PM25_filled','PM25_missing','PM10_missing','temp_c_missing','rain_missing']
META = ['datetime','airkorea_code','airkorea_name','kma_code','PM25_obs']


def read_csv(source):
    return pd.read_csv(source,encoding='utf-8-sig',dtype={'airkorea_code':str})


def load_prepared(path):
    p=Path(path)
    if p.suffix.lower()=='.zip':
        with zipfile.ZipFile(p) as z:
            names=sorted(n for n in z.namelist() if Path(n).name.startswith('model_ready_') and n.lower().endswith('.csv'))
            if not names or len({Path(n).name for n in names})!=len(names):raise ValueError('Missing or duplicate model_ready_*.csv files')
            manifests=[n for n in z.namelist() if Path(n).name=='features.json']
            if manifests and (len(manifests)!=1 or json.loads(z.read(manifests[0]).decode('utf-8-sig'))['features_39']!=FEATURES):raise ValueError('Unexpected features.json')
            return pd.concat([read_csv(z.open(n)) for n in names],ignore_index=True)
    if p.is_dir():
        files=sorted(p.glob('model_ready_*.csv'))
        if not files:raise ValueError('No model_ready_*.csv in directory')
        return pd.concat([read_csv(f) for f in files],ignore_index=True)
    if p.suffix.lower()=='.csv':return read_csv(p)
    raise ValueError('Expected ZIP, folder of model_ready_*.csv, or CSV')


def adapt_prepared(path,c,truth=None):
    if truth is not None:raise ValueError('Prepared profile uses PM25_obs; omit --truth')
    raw=load_prepared(path)
    absent=set(META+FEATURES)-set(raw.columns)
    if absent:raise ValueError(f'Missing prepared columns: {sorted(absent)}')
    t=parse_time(raw.datetime)
    sid=raw.airkorea_code.astype('string').str.strip().str.replace(r'\.0$','',regex=True)
    if sid.isna().any() or sid.eq('').any():raise ValueError('Missing station ID')
    expected=set(c.get('prepared_station_ids',[]))
    if expected and set(sid)-expected:raise ValueError('Unexpected station ID')
    vals=raw[FEATURES].apply(pd.to_numeric,errors='raise').replace([np.inf,-np.inf],np.nan)
    obs=pd.to_numeric(raw.PM25_obs,errors='raise').replace([np.inf,-np.inf],np.nan)
    if (obs.dropna()<0).any() or (vals.PM25.dropna()<0).any():raise ValueError('Negative PM2.5')
    if not np.allclose(vals.PM25[obs.notna()],obs.dropna(),rtol=0,atol=1e-8):raise ValueError('PM25 differs from measured PM25_obs')
    filled,missing=vals.PM25_filled,vals.PM25_missing
    if not filled.isin([0,1]).all() or not missing.isin([0,1]).all() or not (filled+missing).eq(obs.isna().astype(int)).all():raise ValueError('Inconsistent PM25 fill flags')
    for col in [x for x in FEATURES if x.startswith('stn_')]:
        if not vals[col].eq(sid.eq(col[4:]).astype(int)).all():raise ValueError(f'Invalid station one-hot: {col}')
    out=vals.assign(timestamp=t,station_id=sid.astype(str),station_name=raw.airkorea_name.astype(str),kma_code=raw.kma_code,pm25=vals.PM25,pm25_truth=obs,pm25_observed=obs.notna())
    if out.duplicated(['station_id','timestamp']).any():raise ValueError('Duplicate station/time rows')
    for h in (1,2,3):
        if f'y{h}' in raw:out[f'_supplied_y{h}']=pd.to_numeric(raw[f'y{h}'],errors='raise')
        if f't{h}' in raw:
            ts=pd.to_datetime(raw[f't{h}'],errors='raise');out[f'_supplied_t{h}']=ts.dt.tz_localize('Asia/Seoul') if ts.dt.tz is None else ts.dt.tz_convert('Asia/Seoul')
    return out.sort_values(['station_id','timestamp']).reset_index(drop=True)


def prepared_features(df,c,station_ids=None,with_targets=True):
    ids=sorted(df.station_id.unique()) if station_ids is None else list(station_ids)
    if set(df.station_id)-set(ids):raise ValueError('Unknown station ID')
    timeline=pd.date_range(df.timestamp.min(),df.timestamp.max(),freq='h')
    index=pd.MultiIndex.from_product([ids,timeline],names=['station_id','timestamp'])
    z=df.set_index(['station_id','timestamp']).reindex(index).reset_index()
    z['pm25_observed']=z.pm25_observed.eq(True)
    excluded = set(c.get('prepared_exclude_features', []))
    unknown = excluded - set(FEATURES)
    if unknown:
        raise ValueError(f'Unknown excluded features: {sorted(unknown)}')
    selected = [name for name in FEATURES if name not in excluded]
    if not selected:
        raise ValueError('No selected features')
    X=z[selected].astype('float32')
    spatial_mode = c.get('prepared_spatial_mode', 'none')
    if spatial_mode == 'regional':
        from spatial_features import regional_features
        X = pd.concat([X, regional_features(z)], axis=1)
    elif spatial_mode != 'none':
        raise ValueError(f'Unknown prepared_spatial_mode: {spatial_mode}')
    meta=z[['station_id','timestamp','pm25','pm25_observed','pm25_truth']].copy()
    if not with_targets:return X,meta,None
    actual=z.pm25_truth.where(z.pm25_observed)
    Y=np.column_stack([actual.groupby(z.station_id,sort=False).shift(-h).to_numpy() for h in range(1,c['horizon']+1)])
    return X,meta,Y


def inspect_prepared(df,c):
    g=df.groupby('station_id',sort=False);checks={}
    for h in (1,2,3):
        if f'_supplied_y{h}' not in df:continue
        next_time=g.timestamp.shift(-h);expected=g.pm25_truth.shift(-h)
        inside=next_time.eq(df.timestamp+pd.Timedelta(hours=h))
        checks[f'y{h}_mismatches']=int((inside & ~np.isclose(df[f'_supplied_y{h}'],expected,equal_nan=True)).sum())
        if f'_supplied_t{h}' in df:checks[f't{h}_mismatches']=int((inside & ~df[f'_supplied_t{h}'].eq(next_time)).sum())
    if any(checks.values()):raise ValueError(f'Supplied target mismatch: {checks}')
    causal=g.pm25_truth.ffill(limit=2)
    checks['short_fill_mismatches']=int((df.PM25_filled.eq(1)&~np.isclose(df.PM25,causal,equal_nan=True)).sum())
    if c.get('split_dates'):
        a,b=[pd.Timestamp(v,tz='Asia/Seoul') if pd.Timestamp(v).tzinfo is None else pd.Timestamp(v).tz_convert('Asia/Seoul') for v in c['split_dates'][:2]]
        m=df.assign(month=df.timestamp.dt.month)
        med=m.loc[m.timestamp.ge(a)&m.timestamp.lt(b)].groupby(['station_id','month']).pm25_truth.median()
        ref=m.join(med.rename('_median'),on=['station_id','month'])._median
        checks['long_fill_train_month_median_mismatches']=int((df.PM25_missing.eq(1)&~np.isclose(df.PM25,ref,equal_nan=True)).sum())
    if any(checks.values()):raise ValueError(f'PM25 fill audit mismatch: {checks}')
    stations=[{'station_id':sid,'station_name':name,'kma_code':int(kma),'rows':len(z),'observed_pm25':int(z.pm25_observed.sum())} for (sid,name,kma),z in df.groupby(['station_id','station_name','kma_code'])]
    return {'rows':len(df),'start':str(df.timestamp.min()),'end':str(df.timestamp.max()),'stations':stations,'feature_columns':FEATURES,'feature_count':len(FEATURES),'missing_by_feature':{k:int(df[k].isna().sum()) for k in FEATURES},'measured_pm25_count':int(df.pm25_observed.sum()),'target_checks':checks,'note':'Provided features retained. Targets reconstructed from PM25_obs at exact hourly offsets. Other upstream imputation and operational latency still require verification.'}
