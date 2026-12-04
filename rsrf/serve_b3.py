from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import RobustScaler
from threadpoolctl import threadpool_limits

from airswap_ml import classifier, classifier_labels, features, logit, read_config, read_data, regressor
from run_factorial import reweight, weighted_summary
from run_seasonal import EDGES, NAMES

ROOT = Path(__file__).resolve().parent
DATA_SHA = 'd5cb98c511652700d4bffd3091fba5968de2b34a6c54d074e18285f17ed7fb13'
MODEL_VERSION = 'rsrf-b3-30t-20261204-v1'
STATIONS = {'823611':'신흥','823613':'영종','823631':'구월동','823652':'검단','823705':'청라','823706':'송도','823802':'길상','831493':'영흥'}
DEFAULT_TIMES = ['2025-01-15T09:00:00+09:00','2025-07-15T09:00:00+09:00','2025-10-05T03:00:00+09:00']


def stamp(value):
    t = pd.Timestamp(value)
    t = t.tz_localize('Asia/Seoul') if t.tzinfo is None else t.tz_convert('Asia/Seoul')
    if t != t.floor('h'):
        raise ValueError('Forecast origin must be on the hour')
    return t


def masks_for(meta, c):
    t = meta.timestamp
    edges = [stamp(x) for x in EDGES]
    return {n: ((t >= a) & (t + pd.Timedelta(hours=c['horizon']) < b)).to_numpy()
            for n,a,b in zip(NAMES,edges,edges[1:])}


def inputs(X, meta):
    C = meta.pm25_truth.to_numpy()
    g,r,d = [X[k].to_numpy() for k in ('other_pm25_minus_local','other_pm25_mean_chg3','pm_chg3')]
    B = np.column_stack([np.nan_to_num(g,nan=0.),np.nan_to_num(r,nan=0.)])
    return C,B,np.column_stack([C,g,r,d])


def train_bundle(df,c,digest):
    X,meta,Y = features(df[df.timestamp < stamp(EDGES[2])].copy(),c)
    masks = masks_for(meta,c)
    event,valid,tau = classifier_labels(meta,Y,c,masks)
    C,B,state = inputs(X,meta)
    reg_valid = meta.pm25_observed.to_numpy() & np.isfinite(Y).all(1)
    tr,ca = [np.flatnonzero(masks[k]&reg_valid) for k in ('train','calibration')]
    tc,cc = [np.flatnonzero(masks[k]&valid) for k in ('train','calibration')]
    im = SimpleImputer(strategy='median',add_indicator=True,keep_empty_features=True).fit(X.loc[masks['train']&meta.pm25_observed.to_numpy()])
    Z=im.transform(X).astype('float32')
    if Z.shape[1]!=58 or X.shape[1]!=45 or tau!=9: raise ValueError('Unexpected feature schema or surge threshold')
    cl=classifier(c,c['rf'],c['seed']).fit(Z[tc],event[tc])
    platt=LogisticRegression(max_iter=1000).fit(logit(cl.predict_proba(Z[cc])[:,1]),event[cc])
    if platt.coef_[0,0]<=0: raise ValueError('Non-monotonic calibration')
    anchor=LinearRegression().fit(B[tr],Y[tr]-C[tr,None])
    model=regressor(c,c['rf'],c['seed']).fit(Z[tr],Y[tr]-C[tr,None]-anchor.predict(B[tr]))
    med=np.nanmedian(state[tr],axis=0)
    state=np.where(np.isfinite(state),state,med)
    scaler=RobustScaler().fit(state[tr])
    rng=np.random.default_rng(c['seed']);pool=ca[rng.choice(len(ca),min(c['residual_pool_size'],len(ca)),replace=False)]
    cal=np.maximum(0,(C[pool,None]+anchor.predict(B[pool]))+model.predict(Z[pool]))
    knn=NearestNeighbors(n_neighbors=c['scenario_count'],algorithm='kd_tree',n_jobs=c['n_jobs']).fit(scaler.transform(state[pool]))
    return dict(version=MODEL_VERSION,source_commit='4fb91d3cd4a1f513ae13cd4e589f556d2133103c',data_sha256=digest,versions=dict(numpy=np.__version__,pandas=pd.__version__,sklearn=sklearn.__version__),config=c,station_ids=sorted(df.station_id.unique()),feature_columns=list(X.columns),imputer=im,classifier=cl,calibrator=platt,anchor=anchor,residual_rf=model,state_median=med,state_scaler=scaler,knn=knn,residuals=Y[pool]-cal,threshold=tau,counts=dict(train_reg=len(tr),train_cls=len(tc),cal_reg=len(ca),cal_cls=len(cc)))


def distribution(b,X,meta):
    if list(X.columns)!=b['feature_columns']: raise ValueError('Feature columns/order differ from training')
    if not meta.pm25_observed.all(): raise ValueError('Missing current observation; no forecast issued')
    C,B,state=inputs(X,meta)
    if not np.isfinite(C).all(): raise ValueError('Invalid current PM2.5')
    Z=b['imputer'].transform(X).astype('float32')
    p=b['calibrator'].predict_proba(logit(b['classifier'].predict_proba(Z)[:,1]))[:,1]
    point=np.maximum(0,(C[:,None]+b['anchor'].predict(B))+b['residual_rf'].predict(Z))
    state=b['state_scaler'].transform(np.where(np.isfinite(state),state,b['state_median']))
    ix=b['knn'].kneighbors(state,return_distance=False)
    sc=np.maximum(0,point[:,None,:]+b['residuals'][ix])
    ev=sc[:,:,:b['config']['surge_horizon']].max(2)-C[:,None]>=b['threshold']
    w,supported=reweight(ev,p)
    order=np.argsort(sc,axis=1)
    a=np.take_along_axis(sc,order,axis=1)
    ww=np.take_along_axis(np.broadcast_to(w[:,:,None],sc.shape),order,axis=1)
    cum=np.cumsum(ww,axis=1)
    def q(qv):
        j=np.argmax(cum>=qv,axis=1)
        return np.take_along_axis(a,j[:,None,:],axis=1)[:,0,:]
    return dict(point=point,mean=np.einsum('nkh,nk->nh',sc,w),lo=q(.05),hi=q(.95),median=q(.5),probability=p,regression_probability=(w*ev).sum(1),supported=supported,scenarios=sc,weights=w)


def replay(b,df,as_of):
    t=stamp(as_of)
    if not stamp(EDGES[2])<=t<stamp(EDGES[-1]): raise ValueError('Historical replay origin must be in Apr 2024–Dec 2025')
    history=df.loc[(df.timestamp<=t)&(df.timestamp>=t-pd.Timedelta(hours=48))].copy()
    if history.empty or history.timestamp.max()!=t: return []
    X,meta,_=features(history,b['config'],station_ids=b['station_ids'],with_targets=False)
    m=meta.timestamp.eq(t)&meta.pm25_observed
    X,meta=X.loc[m],meta.loc[m]
    if meta.empty:return []
    d=distribution(b,X,meta)
    out=[]
    for i,(_,row) in enumerate(meta.iterrows()):
        sid=str(row.station_id)
        out.append(dict(id=f'{sid}-{t.strftime("%Y%m%d%H")}',station_id=sid,station_name=STATIONS[sid],as_of=t.isoformat(),surge_probability=float(d['probability'][i]),regression_surge_probability=float(d['regression_probability'][i]),reweight_supported=bool(d['supported'][i]),mean=d['mean'][i].tolist(),lower90=d['lo'][i].tolist(),upper90=d['hi'][i].tolist(),scenarios=d['scenarios'][i].tolist(),weights=d['weights'][i].tolist()))
    return out


def verify(b,df):
    from sklearn.metrics import average_precision_score
    X,meta,Y=features(df[df.timestamp<stamp(EDGES[-1])].copy(),b['config'])
    masks=masks_for(meta,b['config']); ids=np.concatenate([np.flatnonzero(masks[k]&meta.pm25_observed.to_numpy()&np.isfinite(Y).all(1)) for k in NAMES[2:]])
    y=Y[ids]; C=meta.pm25_truth.to_numpy()[ids]; ev=y[:,:3].max(1)-C>=b['threshold']
    acc={k:[] for k in ('mean','lo','hi','prob','crps','supported')}
    for start in range(0,len(ids),1024):
        ix=ids[start:start+1024];d=distribution(b,X.iloc[ix],meta.iloc[ix]);mm,md,lo,hi,crps=weighted_summary(d['scenarios'],d['weights'],Y[ix])
        for a,bb in [(mm,d['mean']),(lo,d['lo']),(hi,d['hi'])]:np.testing.assert_allclose(a,bb,atol=1e-12,rtol=0)
        assert np.all(d['scenarios']>=0) and np.allclose(d['weights'].sum(1),1)
        for k,v in zip(acc,(mm,lo,hi,d['regression_probability'],crps,d['supported'])):acc[k].append(v)
    z={k:np.concatenate(v) for k,v in acc.items()};e=np.abs(z['mean']-y);lo=z['lo'];hi=z['hi']
    metrics=dict(mae_mean=float(e.mean()),surge_mae_mean=float(e[ev,:3].mean()),crps=float(z['crps'].mean()),interval_score=float((hi-lo+20*np.maximum(lo-y,0)+20*np.maximum(y-hi,0)).mean()),coverage90=float(((lo<=y)&(y<=hi)).mean()),width90=float((hi-lo).mean()),event_ap=float(average_precision_score(ev,z['prob'])),unsupported=int((~z['supported']).sum()))
    ref=json.loads((ROOT/'results/seasonal_metrics.json').read_text(encoding='utf-8'))['groups']['all']['models']['B3']
    delta={k:abs(v-ref[k]) for k,v in metrics.items()}
    if max(delta.values())>1e-8 or len(ids)!=100341 or int(ev.sum())!=11681:raise RuntimeError(f'Reference mismatch: {delta}')
    return dict(samples=len(ids),surge_samples=int(ev.sum()),metrics=metrics,max_abs_diff=max(delta.values()),metric_differences=delta)


def main():
    ap=argparse.ArgumentParser(description='RSRF B3 historical inference')
    ap.add_argument('--data',type=Path,required=True);ap.add_argument('--bundle',type=Path,required=True);ap.add_argument('--train',action='store_true');ap.add_argument('--verify',action='store_true');ap.add_argument('--verify-out',type=Path);ap.add_argument('--export',type=Path);ap.add_argument('--as-of',action='append');ap.add_argument('--jobs',type=int,default=4);args=ap.parse_args()
    if args.jobs<1:ap.error('--jobs must be positive')
    with args.data.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
    if digest!=DATA_SHA:ap.error('Prepared dataset hash differs from reference')
    c=read_config(ROOT/'config.spatial.quick.json');c['n_jobs']=args.jobs
    with threadpool_limits(limits=1):
        df=read_data(args.data,c)
        if args.train:
            if args.bundle.exists():ap.error('Bundle exists; choose a new path')
            b=train_bundle(df,c,digest);args.bundle.parent.mkdir(parents=True,exist_ok=True)
            tmp=args.bundle.with_suffix('.tmp');joblib.dump(b,tmp,compress=3);os.replace(tmp,args.bundle)
            print('Saved private bundle',args.bundle,flush=True)
        else:
            b=joblib.load(args.bundle)
            if b['version']!=MODEL_VERSION or b['data_sha256']!=digest:raise ValueError('Bundle version/data mismatch')
        if args.export:
            records=[r for t in (args.as_of or DEFAULT_TIMES) for r in replay(b,df,t)]
            if not records:raise ValueError('No valid forecasts')
            payload=dict(schema_version=1,mode='historical_replay',model_version=b['version'],source_commit=b['source_commit'],nominal_interval=.9,surge_threshold=b['threshold'],horizon_hours=6,forecasts=records)
            args.export.parent.mkdir(parents=True,exist_ok=True);args.export.write_text('window.AIRSWAP_REPLAY = '+json.dumps(payload,ensure_ascii=False,allow_nan=False,separators=(',',':'))+';\n',encoding='utf-8')
            print('Exported',len(records),'forecasts',flush=True)
        if args.verify:
            report=verify(b,df);print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
            if args.verify_out:args.verify_out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')

if __name__=='__main__':main()
