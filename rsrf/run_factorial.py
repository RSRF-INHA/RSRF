from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import RobustScaler
from threadpoolctl import threadpool_limits

from airswap_ml import read_config, read_data, features, classifier_labels, classifier, regressor, logit

ROOT = Path(__file__).resolve().parent
EDGES = ['2021-01-01 01:00', '2024-01-01 00:00', '2024-04-01 00:00', '2024-07-01 00:00']
NAMES = ['train', 'calibration', 'evaluation']


def metrics(y, p):
    return dict(ap=float(average_precision_score(y, p)), roc_auc=float(roc_auc_score(y, p)), brier=float(brier_score_loss(y, p)))


def reweight(events, p):
    k = events.shape[1]
    n1 = events.sum(axis=1)
    valid = (n1 > 0) & (n1 < k)
    w = np.full(events.shape, 1.0 / k)
    w[valid] = np.where(events[valid], p[valid, None] / n1[valid, None], (1 - p[valid, None]) / (k - n1[valid, None]))
    return w, valid


def weighted_summary(scenarios, w, actual):
    order = np.argsort(scenarios, axis=1)
    a = np.take_along_axis(scenarios, order, axis=1)
    ww = np.take_along_axis(np.broadcast_to(w[:, :, None], scenarios.shape), order, axis=1)
    cum = np.cumsum(ww, axis=1)
    def quantile(q):
        i = np.argmax(cum >= q, axis=1)
        return np.take_along_axis(a, i[:, None, :], axis=1)[:, 0, :]
    crps = (ww * np.abs(a - actual[:, None, :])).sum(axis=1) - (ww * a * (2*cum - ww - 1)).sum(axis=1)
    return np.einsum('nkh,nk->nh', scenarios, w), quantile(.5), quantile(.05), quantile(.95), crps


def evaluate(point, y, current, event, residuals, indices, p, gated, tau, h_surge):
    n, k = indices.shape
    means, medians, lows, highs, crps, probs, ess, unsupported = [], [], [], [], [], [], [], 0
    for start in range(0, n, 256):
        sl = slice(start, start + 256)
        sc = np.maximum(0, point[sl, None, :] + residuals[indices[sl]])
        ev = sc[:, :, :h_surge].max(axis=2) - current[sl, None] >= tau
        if gated:
            w, ok = reweight(ev, p[sl])
            unsupported += int((~ok).sum())
        else:
            w = np.full(ev.shape, 1.0 / k)
        m, md, lo, hi, cs = weighted_summary(sc, w, y[sl])
        means.append(m); medians.append(md); lows.append(lo); highs.append(hi); crps.append(cs)
        probs.append((w*ev).sum(axis=1)); ess.append(1/(w*w).sum(axis=1))
    m, md, lo, hi, cs, prob, ess = [np.concatenate(v) for v in (means, medians, lows, highs, crps, probs, ess)]
    e = m-y
    emd = md-y
    cover = (lo<=y)&(y<=hi)
    score = hi-lo+20*np.maximum(lo-y,0)+20*np.maximum(y-hi,0)
    up = y[:, h_surge-1]-current >= tau
    down = y[:, h_surge-1]-current <= -tau
    pos = event.astype(bool)
    result = dict(n=n, n_surge=int(pos.sum()), point_mae=float(np.abs(point-y).mean()), point_surge_mae=float(np.abs(point[pos,:h_surge]-y[pos,:h_surge]).mean()), mae_mean=float(np.abs(e).mean()), mae_median=float(np.abs(emd).mean()), rmse_mean=float(np.sqrt(np.mean(e*e))), surge_mae_mean=float(np.abs(e[pos,:h_surge]).mean()), surge_peak_bias=float((m[pos,:h_surge].max(axis=1)-y[pos,:h_surge].max(axis=1)).mean()), h3_up_bias=float(e[up,h_surge-1].mean()), h3_down_bias=float(e[down,h_surge-1].mean()), crps=float(cs.mean()), interval_score=float(score.mean()), coverage90=float(cover.mean()), width90=float((hi-lo).mean()), event_ap=float(average_precision_score(event,prob)), event_brier=float(brier_score_loss(event,prob)), event_probability_abs_gap=float(np.abs(prob-p).mean()), unsupported=unsupported, mean_ess=float(ess.mean()), min_ess=float(ess.min()), mae_mean_by_horizon=np.abs(e).mean(axis=0).tolist(), coverage_by_horizon=cover.mean(axis=0).tolist(), crps_by_horizon=cs.mean(axis=0).tolist())
    per_row = dict(mae_mean=np.abs(e).mean(axis=1), surge_mae_mean=np.where(pos,np.abs(e[:,:h_surge]).mean(axis=1),np.nan), crps=cs.mean(axis=1), interval_score=score.mean(axis=1))
    return result, per_row


def paired_blocks(rows, timestamps, seed):
    times = pd.DatetimeIndex(timestamps).as_unit('ns').asi8
    block = (times-times.min()) // (168*3600*10**9)
    unique, membership = np.unique(block, return_inverse=True)
    draws = np.random.default_rng(seed).integers(0, len(unique), size=(2000,len(unique)))
    comparisons = {}
    for name in ('B1','B2','B3'):
        comparisons[name] = {}
        for metric in rows['B0']:
            diff = rows[name][metric]-rows['B0'][metric]
            finite = np.isfinite(diff)
            sums = np.bincount(membership[finite], weights=diff[finite], minlength=len(unique))
            counts = np.bincount(membership[finite], minlength=len(unique))
            estimates = sums[draws].sum(axis=1)/np.maximum(1,counts[draws].sum(axis=1))
            comparisons[name][metric] = dict(delta=float(diff[finite].mean()), percentile95=np.quantile(estimates,[.025,.975]).tolist())
    return dict(block_hours=168, n_blocks=len(unique), resamples=2000, note='Exploratory paired non-overlapping time-block bootstrap; all stations in each block are resampled together. Few blocks and seasonality limit inference.', versus_B0=comparisons)


def run(args):
    started = time.perf_counter()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if (out/'factorial_metrics.json').exists():
        raise FileExistsError('Output already contains results. Choose a new --out directory.')
    c = read_config(ROOT/'config.spatial.quick.json')
    c['n_jobs'] = args.jobs
    edges = [pd.Timestamp(s,tz='Asia/Seoul') for s in EDGES]
    df = read_data(args.data,c)
    df = df[df.timestamp<edges[-1]].copy()
    X,meta,Y = features(df,c)
    del df
    t = meta.timestamp
    masks = {name: ((t>=a)&(t+pd.Timedelta(hours=c['horizon'])<b)).to_numpy() for name,a,b in zip(NAMES,edges,edges[1:])}
    y, class_valid, tau = classifier_labels(meta,Y,c,masks)
    C = meta.pm25_truth.to_numpy()
    reg_valid = meta.pm25_observed.to_numpy()&np.isfinite(Y).all(axis=1)
    split = {name: {'reg':np.flatnonzero(m&reg_valid), 'cls':np.flatnonzero(m&class_valid)} for name,m in masks.items()}
    tr,ca,va = [split[name]['reg'] for name in NAMES]
    tc,cc,vc = [split[name]['cls'] for name in NAMES]
    if min(map(len,(tr,ca,va,tc,cc,vc)))<256 or any(len(np.unique(y[idx]))!=2 for idx in (tc,cc,vc,va)):
        raise ValueError('Invalid experiment split')
    assert np.array_equal(y[va],(Y[va,:3].max(1)-C[va]>=tau).astype(int))
    im = SimpleImputer(strategy='median',add_indicator=True,keep_empty_features=True).fit(X.loc[masks['train']&meta.pm25_observed.to_numpy()])
    Z = im.transform(X).astype('float32')
    g = X.other_pm25_minus_local.to_numpy(); r = X.other_pm25_mean_chg3.to_numpy(); d = X.pm_chg3.to_numpy()
    del X
    print('Split counts:',{name:{k:len(v) for k,v in s.items()} for name,s in split.items()},'features',Z.shape[1],'tau',tau,flush=True)
    timings = {}
    ts=time.perf_counter()
    cl=classifier(c,c['rf'],c['seed']).fit(Z[tc],y[tc])
    raw_cal=cl.predict_proba(Z[cc])[:,1]
    platt=LogisticRegression(max_iter=1000).fit(logit(raw_cal),y[cc])
    if platt.coef_[0,0]<=0:
        raise ValueError('Non-monotone calibration')
    raw=cl.predict_proba(Z[va])[:,1]
    p=platt.predict_proba(logit(raw))[:,1]
    direct={'raw':metrics(y[va],raw),'calibrated':metrics(y[va],p)}
    del cl
    timings['classifier']=time.perf_counter()-ts
    print('Common classifier ready',direct,flush=True)
    state=np.column_stack([C,g,r,d])
    med=np.nanmedian(state[tr],axis=0)
    state=np.where(np.isfinite(state),state,med)
    scaler=RobustScaler().fit(state[tr]); state=scaler.transform(state)
    k=c['scenario_count']; pool_n=min(c['residual_pool_size'],len(ca))
    rng=np.random.default_rng(c['seed'])
    pool=ca[rng.choice(len(ca),pool_n,replace=False)]
    global_idx=rng.integers(0,pool_n,size=(len(va),k),dtype=np.int32)
    local_idx=NearestNeighbors(n_neighbors=k,algorithm='kd_tree',n_jobs=args.jobs).fit(state[pool]).kneighbors(state[va],return_distance=False).astype(np.int32)
    results={}; rows={}; point_results={}; anchor_params={}
    B=np.column_stack([np.nan_to_num(g,nan=0.),np.nan_to_num(r,nan=0.)])
    for use_anchor in (False,True):
        ts=time.perf_counter()
        if use_anchor:
            anchor=LinearRegression().fit(B[tr],Y[tr]-C[tr,None])
            anchor_params={'coef':anchor.coef_.tolist(),'intercept':anchor.intercept_.tolist()}
            target=Y[tr]-C[tr,None]-anchor.predict(B[tr])
            offset_ca=C[pool,None]+anchor.predict(B[pool]); offset_va=C[va,None]+anchor.predict(B[va])
        else:
            target=Y[tr]; offset_ca=0.; offset_va=0.
        model=regressor(c,c['rf'],c['seed']).fit(Z[tr],target)
        cal_pred=np.maximum(0,offset_ca+model.predict(Z[pool])); point=np.maximum(0,offset_va+model.predict(Z[va]))
        residuals=Y[pool]-cal_pred
        del model
        label='regional' if use_anchor else 'level'
        timings[f'fit_{label}']=time.perf_counter()-ts
        point_results[label]=dict(mae=float(np.abs(point-Y[va]).mean()),rmse=float(np.sqrt(np.mean((point-Y[va])**2))),surge_mae=float(np.abs(point[y[va]==1,:3]-Y[va][y[va]==1,:3]).mean()))
        print(f'{label} RF ready: {point_results[label]}',flush=True)
        for gate in (False,True):
            key = { (False,False):'B0', (True,False):'B1', (False,True):'B2', (True,True):'B3' }[use_anchor,gate]
            ts=time.perf_counter()
            results[key],rows[key]=evaluate(point,Y[va],C[va],y[va],residuals,local_idx if gate else global_idx,p,gate,tau,c['surge_horizon'])
            timings[key]=time.perf_counter()-ts
            print(key,json.dumps(results[key]),flush=True)
    bootstrap=paired_blocks(rows,t.iloc[va],c['seed'])
    results={key:results[key] for key in ('B0','B1','B2','B3')}
    effect={m:float(results['B3'][m]-results['B2'][m]-results['B1'][m]+results['B0'][m]) for m in ('mae_mean','surge_mae_mean','crps','interval_score')}
    with args.data.open('rb') as f: sha=hashlib.file_digest(f,'sha256').hexdigest()
    report=dict(protocol='Exploratory 2x2 factorial, single-RF controlled baseline, no BO or ensemble; no 2025 metrics. B2/B3 use calibrated probability (lambda=1); no hyperparameter selection on evaluation.',edges_kst=[str(s) for s in edges],counts={name:{k:len(v) for k,v in s.items()} for name,s in split.items()},positive_rates={name:float(y[s['cls']].mean()) for name,s in split.items()},feature_count=Z.shape[1],surge_threshold=tau,rf=c['rf'],seed=c['seed'],n_jobs=args.jobs,residual_pool_size=pool_n,scenario_count=k,input_sha256=sha,versions=dict(numpy=np.__version__,pandas=pd.__version__,sklearn=sklearn.__version__),classifier_common_subset=direct,anchor=anchor_params,point_results=point_results,results=results,interaction_contrast=effect,paired_bootstrap=bootstrap,timing_seconds=timings,total_seconds=time.perf_counter()-started)
    (out/'factorial_metrics.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    columns=['point_mae','mae_mean','mae_median','surge_mae_mean','surge_peak_bias','crps','interval_score','coverage90','width90','event_ap','event_brier','unsupported','mean_ess']
    table=pd.DataFrame.from_dict(results,orient='index')[columns];table.index.name='model';table.to_csv(out/'comparison.csv',encoding='utf-8-sig')
    print(table.round(5).to_string(),flush=True)
    print(f'Completed in {report["total_seconds"]:.1f} s. Results: {out}',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--data',required=True,type=Path)
    parser.add_argument('--out',type=Path,default=Path('factorial_results'))
    parser.add_argument('--jobs',type=int,default=4)
    args=parser.parse_args()
    if args.jobs<1:parser.error('--jobs must be positive')
    with threadpool_limits(limits=1):run(args)
