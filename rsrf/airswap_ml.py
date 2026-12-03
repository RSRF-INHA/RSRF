from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, brier_score_loss, f1_score,
                             mean_absolute_error, mean_squared_error, precision_score,
                             recall_score, roc_auc_score, precision_recall_curve)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def read_config(path):
    with open(path, encoding='utf-8') as f:
        c = json.load(f)
    parse_surge_threshold(c['surge_threshold'])
    if c['surge_definition'] not in ('max', 'endpoint'):
        raise ValueError('surge_definition must be max or endpoint')
    if not 1 <= c['surge_horizon'] <= c['horizon']:
        raise ValueError('Require 1 <= surge_horizon <= horizon')
    if c['ensemble_members'] < 2 or c['scenario_count'] < 20:
        raise ValueError('Use at least two ensemble members and 20 scenarios')
    if min(c['split'].values()) <= 0 or sum(c['split'].values()) >= 1:
        raise ValueError('Split fractions must be positive and sum to less than 1')
    return c


def parse_surge_threshold(value):
    if isinstance(value, str):
        m = re.fullmatch(r'train_p(\d+(?:\.\d+)?)', value)
        if m:
            q = float(m.group(1)) / 100
            if 0 < q < 1:
                return q, None
            raise ValueError('Train percentile must be strictly between 0 and 100')
    x = float(value)
    if not np.isfinite(x) or x <= 0:
        raise ValueError('Surge threshold must be positive and finite')
    return None, x


def read_data(path, c, truth=None):
    if c.get("input_profile") == "prepared":
        from prepared_data import adapt_prepared
        return adapt_prepared(path,c,truth)
    if c.get("input_profile") == "incheon":
        from incheon_data import adapt
        return adapt(path,c,truth)
    p = Path(path)
    df = pd.read_parquet(p) if p.suffix.lower() == '.parquet' else pd.read_csv(p, dtype={c['columns']['station_id']: 'string'})
    df = df.rename(columns={v: k for k, v in c['columns'].items()})
    required = ['timestamp', 'station_id', 'pm25', 'pm25_observed']
    absent = set(required) - set(df)
    if absent:
        raise ValueError(f'Missing required columns: {sorted(absent)}')
    if df[required[:2]].isna().any().any():
        raise ValueError('Missing timestamp or station_id')
    t = pd.to_datetime(df['timestamp'], errors='raise')
    if t.dt.tz is None:
        t = t.dt.tz_localize('Asia/Seoul')
    else:
        t = t.dt.tz_convert('Asia/Seoul')
    if not t.eq(t.dt.floor('h')).all():
        raise ValueError('Use hourly observation timestamps, not rounded sub-hour records')
    df['timestamp'] = t
    df['station_id'] = df['station_id'].astype(str).str.strip()
    if df['station_id'].eq('').any() or df.duplicated(['station_id', 'timestamp']).any():
        raise ValueError('Empty station ID or duplicate station/time rows')
    flag = df['pm25_observed'].astype(str).str.lower().str.strip().map({'true': True, 'false': False, '1': True, '0': False, '1.0': True, '0.0': False})
    if flag.isna().any():
        raise ValueError('pm25_observed must contain boolean or 0/1 values')
    df['pm25_observed'] = flag.astype(bool)
    cols = ['pm25'] + [k for k in c['weather_columns'] if k in df and k != 'pm25']
    for k in cols:
        df[k] = pd.to_numeric(df[k], errors='raise').replace([np.inf, -np.inf], np.nan)
    if (df['pm25'].dropna() < 0).any() or (df['pm25_observed'] & df['pm25'].isna()).any():
        raise ValueError('Invalid PM2.5 values: clean sentinels and preserve measured values')
    df = df[required + cols[1:]].sort_values(['station_id', 'timestamp'])
    return df


def features(df, c, station_ids=None, with_targets=True):
    if c.get("input_profile") == "prepared":
        from prepared_data import prepared_features
        return prepared_features(df,c,station_ids,with_targets)
    ids = sorted(df.station_id.unique()) if station_ids is None else list(station_ids)
    if set(df.station_id) - set(ids):
        raise ValueError('Unknown station ID; use training station metadata')
    timeline = pd.date_range(df.timestamp.min(), df.timestamp.max(), freq='h')
    index = pd.MultiIndex.from_product([ids, timeline], names=['station_id', 'timestamp'])
    z = df.set_index(['station_id', 'timestamp']).reindex(index).reset_index()
    z['pm25_observed'] = z['pm25_observed'].eq(True)
    g = z.groupby('station_id', sort=False)['pm25']
    x = {'pm25': z.pm25, 'pm25_missing': (~z.pm25_observed).astype('float32')}
    for lag in c['lags']:
        prev = g.shift(lag)
        x[f'lag_{lag}'] = prev
        x[f'delta_{lag}'] = z.pm25 - prev
    for w in c['rolling_windows']:
        r = g.rolling(w, min_periods=1)
        x[f'mean_{w}'] = r.mean().reset_index(level=0, drop=True)
        x[f'std_{w}'] = r.std(ddof=0).reset_index(level=0, drop=True)
        x[f'count_{w}'] = r.count().reset_index(level=0, drop=True)
    h = z.timestamp.dt.hour.to_numpy()
    day = z.timestamp.dt.dayofyear.to_numpy()
    x.update({'hour_sin': np.sin(2*np.pi*h/24), 'hour_cos': np.cos(2*np.pi*h/24),
              'year_sin': np.sin(2*np.pi*day/365.25), 'year_cos': np.cos(2*np.pi*day/365.25),
              'weekday': z.timestamp.dt.dayofweek})
    for col in c['weather_columns']:
        if col in z:
            x[col] = z[col]
    actual = z.get('pm25_truth', z.pm25).where(z.pm25_observed)
    grouped = actual.groupby(z.timestamp)
    count = grouped.transform('count') - actual.notna().astype(int)
    total = grouped.transform('sum') - actual.fillna(0)
    x['other_station_mean'] = total / count.where(count > 0)
    x['other_station_count'] = count
    for i, s in enumerate(ids):
        x[f'station_{i}'] = z.station_id.eq(s).astype('float32')
    X = pd.DataFrame(x, index=z.index).astype('float32').replace([np.inf, -np.inf], np.nan)
    meta = z[['station_id', 'timestamp', 'pm25', 'pm25_observed']].copy()
    if 'pm25_truth' in z:
        meta['pm25_truth'] = z.pm25_truth
    if not with_targets:
        return X, meta, None
    real = z.get('pm25_truth', z.pm25).where(z.pm25_observed)
    Y = np.column_stack([real.groupby(z.station_id, sort=False).shift(-h).to_numpy() for h in range(1, c['horizon']+1)])
    return X, meta, Y


def temporal_masks(meta, c):
    times = pd.DatetimeIndex(meta.timestamp.unique()).sort_values()
    n = len(times)
    fractions = c['split']
    i, j, k = (int(n*f) for f in (fractions['train'], fractions['train']+fractions['validation'], sum(fractions.values())))
    if not 0 < i < j < k < n:
        raise ValueError('Dataset too short for four temporal splits')
    edges = [times[0], times[i], times[j], times[k], times[-1] + pd.Timedelta(hours=1)]
    if c.get('split_dates'):
        edges=[pd.Timestamp(v) for v in c['split_dates']]
        edges=[v.tz_localize('Asia/Seoul') if v.tzinfo is None else v.tz_convert('Asia/Seoul') for v in edges]
        if len(edges)!=5 or any(a>=b for a,b in zip(edges,edges[1:])):
            raise ValueError('split_dates requires 5 strictly increasing KST boundaries')
    t = meta.timestamp
    out = {}
    for a, name in enumerate(['train', 'validation', 'calibration', 'test']):
        out[name] = ((t >= edges[a]) & (t + pd.Timedelta(hours=c['horizon']) < edges[a+1])).to_numpy()
    return out, [str(t) for t in edges]


def surge_deltas(meta, Y, c):
    h = c['surge_horizon']
    y = Y[:, :h]
    observed = meta.pm25_observed.to_numpy()
    valid = observed & (np.isfinite(y[:, -1]) if c['surge_definition']=='endpoint' else np.isfinite(y).all(axis=1))
    delta = np.full(len(meta), np.nan)
    future = y[valid, -1] if c['surge_definition']=='endpoint' else y[valid].max(axis=1)
    delta[valid] = future - meta.get('pm25_truth',meta.pm25).to_numpy()[valid]
    return delta, valid


def classifier_labels(meta, Y, c, masks):
    delta, valid = surge_deltas(meta,Y,c)
    q, threshold = parse_surge_threshold(c['surge_threshold'])
    if q is not None:
        v = delta[masks['train'] & valid]
        if not len(v):
            raise ValueError('No valid train labels')
        threshold = float(np.quantile(v,q))
        if threshold <= 0:
            raise ValueError('Train percentile is non-positive; choose a meaningful positive candidate')
    return (delta >= threshold).astype(int), valid, threshold


def candidate_report(df,c):
    _,meta,Y = features(df,c)
    masks,edges = temporal_masks(meta,c)
    rows=[]
    for definition in c.get('surge_definition_candidates',['max','endpoint']):
        cc=dict(c,surge_definition=definition)
        delta,valid=surge_deltas(meta,Y,cc)
        train=delta[valid & masks['train']]
        if not len(train):
            raise ValueError('No valid training deltas')
        for candidate in c.get('surge_candidates',['train_p85','train_p90','train_p95']):
            q,threshold=parse_surge_threshold(candidate)
            if q is not None:
                threshold=float(np.quantile(train,q))
            counts={}
            for name in ('train','validation','calibration'):
                v=delta[valid & masks[name]]
                counts[name]={'n':int(len(v)), 'positives':int((v>=threshold).sum()),'positive_rate':float((v>=threshold).mean()) if len(v) else None}
            rows.append({'definition':definition,'horizon':cc['surge_horizon'],'candidate':candidate,'threshold_ug_m3':threshold,'usable':bool(threshold>0 and all(0<d['positives']<d['n'] for d in counts.values())), 'splits':counts})
    return {'split_edges_kst':edges,'candidates':rows,'note':'Thresholds fitted on Train only; no Test label statistics. Select a meaningful event definition before final Test. Different thresholds define different tasks.'}


def regressor(c, params, seed):
    return RandomForestRegressor(**params, random_state=seed, n_jobs=c['n_jobs'])


def classifier(c, params, seed):
    return RandomForestClassifier(**params, random_state=seed, n_jobs=c['n_jobs'], class_weight=c.get('class_weight'))


def optimize(c, kind, X, y, val_x, val_y, trials, sampler):
    if trials <= 0:
        return dict(c['rf']), []
    import optuna
    if sampler == 'gp':
        search = optuna.samplers.GPSampler(seed=c['seed'], n_startup_trials=min(5, max(1, trials-1)))
    else:
        search = optuna.samplers.RandomSampler(seed=c['seed'])
    study = optuna.create_study(direction='maximize' if kind=='classification' else 'minimize', sampler=search)
    def objective(t):
        params = dict(n_estimators=t.suggest_int('n_estimators', 50, 200, step=50),
                      max_depth=t.suggest_int('max_depth', 5, 20),
                      min_samples_leaf=t.suggest_int('min_samples_leaf', 2, 30),
                      max_features=t.suggest_float('max_features', .3, 1.0))
        model = (classifier if kind=='classification' else regressor)(c, params, c['seed']).fit(X, y)
        if kind=='classification':
            return average_precision_score(val_y, model.predict_proba(val_x)[:, 1])
        return mean_absolute_error(val_y, model.predict(val_x))
    study.optimize(objective, n_trials=trials)
    return study.best_params, [{'trial': t.number, 'value': t.value, 'params': t.params} for t in study.trials]


def logit(p):
    p = np.clip(p, 1e-6, 1-1e-6)
    return np.log(p/(1-p)).reshape(-1, 1)


def calibrated(model, cal, X):
    return cal.predict_proba(logit(model.predict_proba(X)[:,1]))[:,1]


def choose_threshold(y, p):
    precision, recall, thresholds = precision_recall_curve(y, p)
    if not len(thresholds):
        raise ValueError('No decision threshold candidates')
    f = 2 * precision[:-1] * recall[:-1] / np.maximum(precision[:-1]+recall[:-1], 1e-12)
    return float(thresholds[np.argmax(f)])


def class_metrics(y, p, threshold, probability=True):
    pred = p >= threshold
    return {'n': int(len(y)), 'positives': int(y.sum()), 'ap': float(average_precision_score(y,p)) if np.unique(y).size>1 else None,
            'roc_auc': float(roc_auc_score(y,p)) if np.unique(y).size>1 else None,
            'f1': float(f1_score(y,pred,zero_division=0)), 'precision': float(precision_score(y,pred,zero_division=0)),
            'recall': float(recall_score(y,pred,zero_division=0)), 'brier': float(brier_score_loss(y,p)) if probability else None, 'threshold': float(threshold)}


def bootstrap_rows(times, hours, rng):
    ns = pd.DatetimeIndex(times).as_unit('ns').asi8
    block = (ns-ns.min()) // (hours * 3_600_000_000_000)
    order = np.argsort(block, kind='stable')
    groups = np.split(order, np.flatnonzero(np.diff(block[order]))+1)
    selected = rng.integers(0,len(groups),size=len(groups))
    return np.concatenate([groups[i] for i in selected])


def ensemble_stats(models, X):
    p = np.stack([m.predict(X) for m in models], axis=0)
    if p.ndim == 2:
        p = p[..., None]
    return p.mean(axis=0), p.std(axis=0, ddof=1)


def scenarios(mean, std, floor, pool, n, seed):
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(pool), size=(len(mean),n))
    scale = np.maximum(std, floor)
    return np.maximum(0, mean[:,None,:] + pool[idx] * scale[:,None,:])


def forecast_metrics(y, mean, low=None, high=None):
    result = {'n': int(len(y)), 'mae': float(mean_absolute_error(y, mean)),
              'rmse': float(np.sqrt(mean_squared_error(y, mean))),
              'mae_by_horizon': np.mean(np.abs(y-mean),axis=0).tolist()}
    if low is not None:
        result.update({'coverage90_by_horizon': np.mean((low<=y)&(y<=high),axis=0).tolist(),
                       'width90_by_horizon': np.mean(high-low,axis=0).tolist()})
    return result


def fit(args):
    c = read_config(args.config)
    if getattr(args,'surge_threshold',None) is not None:
        parse_surge_threshold(args.surge_threshold)
        c['surge_threshold']=args.surge_threshold
    if getattr(args,'surge_definition',None) is not None:
        c['surge_definition']=args.surge_definition
    df = read_data(args.data, c, getattr(args,'truth',None))
    ids = sorted(df.station_id.unique())
    X, meta, Y = features(df,c,ids)
    masks, edges = temporal_masks(meta,c)
    y, class_valid, surge_threshold = classifier_labels(meta,Y,c,masks)
    reg_valid = meta.pm25_observed.to_numpy() & np.isfinite(Y).all(axis=1)
    # Fit shared imputer only on train timestamps with measured current PM2.5.
    fit_mask = masks['train'] & meta.pm25_observed.to_numpy()
    if not fit_mask.any():
        raise ValueError('No measured training inputs')
    imp = SimpleImputer(strategy='median', keep_empty_features=True, add_indicator=True).fit(X.loc[fit_mask])
    Z = imp.transform(X).astype('float32')
    rule_col = 'pm_chg3' if c.get('input_profile') == 'prepared' else 'delta_3'
    rule = X[rule_col].to_numpy(copy=True) if rule_col in X else None
    del X
    splits = {name: {'class': np.flatnonzero(mask & class_valid), 'reg': np.flatnonzero(mask & reg_valid)} for name, mask in masks.items()}
    for name,s in splits.items():
        if min(len(s['class']),len(s['reg']))==0:
            raise ValueError(f'Empty {name} split; inspect missingness and time range')
        if name!='test' and np.unique(y[s['class']]).size<2:
            raise ValueError(f'{name} has only one class; inspect surge threshold or get more data')
    tr, va, ca, te = (splits[k]['class'] for k in ('train','validation','calibration','test'))
    print('Training classifier...',flush=True)
    cp, c_trials = optimize(c,'classification', Z[tr],y[tr],Z[va],y[va],args.bo_trials,args.sampler)
    lr = make_pipeline(StandardScaler(),LogisticRegression(max_iter=1000,random_state=c['seed'])).fit(Z[tr],y[tr])
    cm = classifier(c,cp,c['seed']).fit(Z[tr],y[tr])
    cal = LogisticRegression(max_iter=1000).fit(logit(cm.predict_proba(Z[ca])[:,1]), y[ca])
    if cal.coef_[0,0] <= 0:
        raise ValueError('Non-monotone probability calibration; inspect calibration class balance and period')
    lr_t = choose_threshold(y[va],lr.predict_proba(Z[va])[:,1])
    rf_t = choose_threshold(y[va],cm.predict_proba(Z[va])[:,1])
    threshold = float(cal.predict_proba(logit(np.array([rf_t])))[:,1][0])
    report = {'config':c,'split_edges_kst':edges,'surge_threshold':surge_threshold,'n_features':Z.shape[1], 'station_ids':ids,
              'positive_rate_by_split':{k:float(y[v['class']].mean()) for k,v in splits.items() if k!='test' or getattr(args,'evaluate_test',False)},
              'split_counts':{k:{t:int(len(v)) for t,v in a.items()} for k,a in splits.items() if k!='test' or getattr(args,'evaluate_test',False)},
              'classification_validation':{'lr':class_metrics(y[va],lr.predict_proba(Z[va])[:,1],lr_t),
                                'rf_raw':class_metrics(y[va],cm.predict_proba(Z[va])[:,1],rf_t)},
              'bo':{'sampler':args.sampler,'classification_trials':c_trials},
              'evaluation_note':'Validation used for selection; calibration fit on separate period. Test evaluated only with --evaluate-test or evaluate.py after freezing design.'}
    if getattr(args,'evaluate_test',False):
        report['classification']={'lr':class_metrics(y[te],lr.predict_proba(Z[te])[:,1],lr_t),
            'rf_raw':class_metrics(y[te],cm.predict_proba(Z[te])[:,1],rf_t),
            'rf_calibrated':class_metrics(y[te],calibrated(cm,cal,Z[te]),threshold)}
    if rule is not None:
        vr=va[np.isfinite(rule[va])]
        if len(vr) and np.unique(y[vr]).size==2:
            rt=choose_threshold(y[vr],rule[vr])
            report['classification_validation']['rule_3h_delta']=class_metrics(y[vr],rule[vr],rt,probability=False)
            if getattr(args,'evaluate_test',False):
                er=te[np.isfinite(rule[te])]
                if len(er):
                    report['classification']['rule_3h_delta']=class_metrics(y[er],rule[er],rt,probability=False)
                    report['classification']['rf_calibrated_on_rule_subset']=class_metrics(y[er],calibrated(cm,cal,Z[er]),threshold)
    tr, va, ca, te = (splits[k]['reg'] for k in ('train','validation','calibration','test'))
    print('Training regression and ensemble...',flush=True)
    rp,r_trials = optimize(c,'regression',Z[tr],Y[tr],Z[va],Y[va],args.bo_trials,args.sampler)
    single = regressor(c,rp,c['seed']).fit(Z[tr],Y[tr])
    rng = np.random.default_rng(c['seed'])
    models = []
    for m in range(c['ensemble_members']):
        sampled = tr[bootstrap_rows(meta.timestamp.iloc[tr],c['bootstrap_block_hours'],rng)]
        models.append(regressor(c,rp,c['seed']+m+1).fit(Z[sampled],Y[sampled]))
        print(f'Ensemble {m+1}/{c["ensemble_members"]}',flush=True)
    val_mean,_ = ensemble_stats(models,Z[va])
    floor = np.maximum(1.,np.mean(np.abs(Y[va]-val_mean),axis=0))
    cal_mean,cal_std = ensemble_stats(models,Z[ca])
    pool = (Y[ca]-cal_mean)/np.maximum(cal_std,floor)
    if len(pool)>c['residual_pool_size']:
        pool = pool[rng.choice(len(pool),c['residual_pool_size'],replace=False)]
    report['regression_validation']={'persistence':forecast_metrics(Y[va],np.repeat(meta.pm25.to_numpy()[va,None],c['horizon'],axis=1)),
        'rf':forecast_metrics(Y[va],single.predict(Z[va]).reshape(-1,c['horizon'])),
        'ensemble':forecast_metrics(Y[va],val_mean)}
    if getattr(args,'evaluate_test',False):
        mean,std = ensemble_stats(models,Z[te])
        lo,hi = [],[]
        for start in range(0,len(te),512):
            sc = scenarios(mean[start:start+512],std[start:start+512],floor,pool,c['scenario_count'],c['seed']+start)
            q = np.quantile(sc,[.05,.95],axis=1)
            lo.append(q[0]); hi.append(q[1])
        report['regression'] = {'persistence':forecast_metrics(Y[te],np.repeat(meta.pm25.to_numpy()[te,None],c['horizon'],axis=1)),
                                'rf':forecast_metrics(Y[te],single.predict(Z[te]).reshape(-1,c['horizon'])),
                                'ensemble':forecast_metrics(Y[te],mean,np.concatenate(lo),np.concatenate(hi))}
    report['bo']['regression_trials'] = r_trials
    report['params'] = {'classification':cp,'regression':rp}
    out = Path(args.out); out.mkdir(parents=True,exist_ok=True)
    c=dict(c,split_dates=edges)
    bundle = dict(config=c,station_ids=ids,columns=list(imp.feature_names_in_),imputer=imp,classifier=cm,
                  calibrator=cal,class_threshold=threshold,surge_threshold=surge_threshold,models=models,
                  lr=lr,lr_threshold=lr_t,rf_raw_threshold=rf_t,regressor=single,
                  residual_pool=pool,scale_floor=floor,model_version=args.version)
    joblib.dump(bundle,out/'models.joblib',compress=3)
    (out/'metrics.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    print(f'Saved {out}/models.joblib and metrics.json',flush=True)


def forecast_from_data(data,bundle,station=None,as_of=None,truth=None):
    b=bundle
    c = b['config']
    df = read_data(data,c,truth)
    if as_of:
        t = pd.Timestamp(as_of)
        t = t.tz_localize('Asia/Seoul') if t.tzinfo is None else t.tz_convert('Asia/Seoul')
        df = df.loc[df.timestamp<=t]
    if df.empty:
        raise ValueError('No available observations')
    # In production pass only records received by the inference issue time.
    t = df.timestamp.max()
    station_names = dict(zip(df.station_id,df.station_name)) if 'station_name' in df else {}
    df = df.loc[df.timestamp>=t-pd.Timedelta(hours=max(c['lags']+c['rolling_windows'])+1)]
    X,meta,_ = features(df,c,b['station_ids'],with_targets=False)
    mask = meta.timestamp.eq(t) & meta.pm25_observed
    if station:
        mask &= meta.station_id.eq(str(station))
    if not mask.any():
        raise ValueError('No valid current measurement for requested station')
    missing = set(b['columns']) - set(X)
    if missing:
        raise ValueError(f'Missing training features in live data: {sorted(missing)}')
    Z = b['imputer'].transform(X.loc[mask,b['columns']]).astype('float32')
    p = calibrated(b['classifier'],b['calibrator'],Z)
    mean,std = ensemble_stats(b['models'],Z)
    sc = scenarios(mean,std,b['scale_floor'],b['residual_pool'],c['scenario_count'],c['seed'])
    q = np.quantile(sc,[.05,.95],axis=1)
    result=[]
    for i,(_,r) in enumerate(meta.loc[mask].iterrows()):
        h=c['surge_horizon']; v=sc[i,:,:h]
        event=(v[:,-1] if c['surge_definition']=='endpoint' else v.max(axis=1))-r.pm25 >= b['surge_threshold']
        result.append({'station_id':r.station_id,'station_name':str(station_names.get(r.station_id,r.station_id)),
                       'observation_at':t.isoformat(),'historical_replay':bool(as_of),
                       'generated_at':datetime.now(timezone.utc).isoformat(),'interval_semantics':'hour_ending_assumed','nominal_interval_coverage':0.90,'model_version':b['model_version'],
                       'current_pm25':float(r.pm25),'surge_definition':c['surge_definition'],'surge_horizon':c['surge_horizon'],'surge_threshold':b['surge_threshold'],
                       'surge_probability_classifier':float(p[i]),'surge_alert':bool(p[i]>=b['class_threshold']),'surge_alert_threshold':float(b['class_threshold']),
                       'surge_probability_from_regression':float(event.mean()),
                       'forecast':[{'horizon':j+1,'target_time':(t+pd.Timedelta(hours=j+1)).isoformat(),
                                    'interval_start':(t+pd.Timedelta(hours=j)).isoformat(),
                                    'mean':float(mean[i,j]),'lower90':float(q[0,i,j]),'upper90':float(q[1,i,j]),
                                    'ensemble_std':float(std[i,j])} for j in range(c['horizon'])],
                       'joint_scenarios':sc[i].tolist()})
    return result

def predict(args):
    result=forecast_from_data(args.data,joblib.load(args.model),args.station,args.as_of,args.truth)
    Path(args.out).parent.mkdir(parents=True,exist_ok=True)
    Path(args.out).write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    print(f'Saved {args.out} ({len(result)} stations)')


def demo(args):
    rng = np.random.default_rng(2026)
    times = pd.date_range('2024-01-01',periods=24*100,freq='h',tz='Asia/Seoul')
    n=len(times); background=35+15*np.sin(np.arange(n)*2*np.pi/24)
    noise=np.zeros(n)
    for i in range(1,n):
        noise[i]=.65*noise[i-1]+rng.normal(0,11)+(rng.uniform(45,85) if rng.random()<.065 else 0)
    rows=[]
    for s in range(3):
        pm=np.maximum(0,background+noise+rng.normal(0,5,n)+s*2)
        flag=rng.random(n)>.015
        flag[-1]=True
        rows.append(pd.DataFrame({'timestamp':times,'station_id':f'DEMO_{s+1}','pm25':np.where(flag,pm,np.nan),
                                  'pm25_observed':flag,'pm10':pm*1.5+rng.uniform(0,10,n),
                                  'temperature':13+5*np.sin(np.arange(n)*2*np.pi/24)+rng.normal(0,1,n),
                                  'wind_u':rng.normal(0,2,n),'wind_v':rng.normal(0,2,n)}))
    pd.concat(rows,ignore_index=True).to_csv(args.out,index=False)
    print(f'Saved synthetic demo: {args.out}; NOT real observations')


def prepare_data(args):
    from incheon_data import read_table
    d=read_table(args.data)
    Path(args.out).parent.mkdir(parents=True,exist_ok=True)
    d.to_csv(args.out,index=False,encoding="utf-8-sig")
    print(f"Saved {len(d)} rows, {len(d.columns)} unchanged columns to {args.out}")

def inspect_data(args):
    from incheon_data import inspect
    c=read_config(args.config)
    if c.get('input_profile') == 'prepared':
        from prepared_data import inspect_prepared
        df=read_data(args.data,c,args.truth)
        report=inspect_prepared(df,c)
        report['surge_candidates']=candidate_report(df,c)
    else:
        report=inspect(args.data,c,args.truth)
        report['surge_candidates']=candidate_report(read_data(args.data,c,args.truth),c)
    Path(args.out).parent.mkdir(parents=True,exist_ok=True)
    Path(args.out).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))

def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='cmd',required=True)
    q=sub.add_parser('demo'); q.add_argument('--out',default='demo.csv'); q.set_defaults(fn=demo)
    q=sub.add_parser('train'); q.add_argument('--data',required=True); q.add_argument('--config',default='config.json'); q.add_argument('--truth'); q.add_argument('--out',default='artifacts'); q.add_argument('--version',default='model-v1'); q.add_argument('--surge-threshold'); q.add_argument('--surge-definition',choices=['max','endpoint']); q.add_argument('--evaluate-test',action='store_true'); q.add_argument('--bo-trials',type=int,default=0); q.add_argument('--sampler',choices=['gp','random'],default='gp'); q.set_defaults(fn=fit)
    q=sub.add_parser('predict'); q.add_argument('--data',required=True); q.add_argument('--model',required=True); q.add_argument('--out',default='forecast.json'); q.add_argument('--station'); q.add_argument('--as-of'); q.add_argument('--truth'); q.set_defaults(fn=predict)
    q=sub.add_parser('prepare'); q.add_argument('--data',required=True); q.add_argument('--out',required=True); q.set_defaults(fn=prepare_data)
    q=sub.add_parser('inspect'); q.add_argument('--data',required=True); q.add_argument('--config',default='config.json'); q.add_argument('--truth'); q.add_argument('--out',default='data_audit.json'); q.set_defaults(fn=inspect_data)
    a=p.parse_args(); a.fn(a)

if __name__=='__main__':
    main()
