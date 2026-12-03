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
from sklearn.metrics import average_precision_score, brier_score_loss
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import RobustScaler
from threadpoolctl import threadpool_limits
from airswap_ml import read_config, read_data, features, classifier_labels, classifier, regressor, logit
from run_factorial import reweight, weighted_summary, metrics, paired_blocks

ROOT=Path(__file__).resolve().parent
EDGES=['2021-01-01 01:00','2024-01-01 00:00','2024-04-01 00:00','2024-07-01 00:00','2025-01-01 00:00','2026-01-01 00:00']
NAMES=['train','calibration','2024_Q2','2024_H2','2025_full']
MODELS=['B0','B1','B2','B3']


def make_groups(t):
    year,month=t.year.to_numpy(),t.month.to_numpy()
    groups=[]
    def add(name,kind,mask,period,complete=None):
        if mask.any():groups.append((name,kind,mask,period,complete))
    add('2024_Q2_reference','reference',(year==2024)&(month<=6),'2024-04 to 2024-06')
    add('2024_H2','period',(year==2024)&(month>=7),'2024-07 to 2024-12')
    add('2024_AprDec','matched_year',year==2024,'2024-04 to 2024-12')
    add('2025_AprDec','matched_year',(year==2025)&(month>=4),'2025-04 to 2025-12')
    add('2025_full','year',year==2025,'2025-01 to 2025-12')
    add('all','pooled',np.ones(len(t),bool),'2024-04 to 2025-12')
    for yr in (2024,2025):
        for season,months in [('spring',[3,4,5]),('summer',[6,7,8]),('autumn',[9,10,11]),('winter',[12,1,2])]:
            mask=(year==yr)&np.isin(month,months);observed=sorted(set(month[mask]))
            add(f'{yr}_{season}','calendar_season',mask,','.join(f'{yr}-{m:02}' for m in observed),set(observed)==set(months))
    add('winter_2024_2025','contiguous_winter',((year==2024)&(month==12))|((year==2025)&(month<=2)),'2024-12 to 2025-02',True)
    add('2025_spring_AprMay','matched_season',(year==2025)&np.isin(month,[4,5]),'2025-04 to 2025-05',False)
    add('2025_winter_Dec','matched_season',(year==2025)&(month==12),'2025-12',False)
    return groups


def forecast_arrays(point,y,current,residuals,indices,p,gated,tau,h_surge):
    n,k=indices.shape
    result={key:[] for key in ('mean','median','lo','hi','crps','prob','ess','unsupported')}
    for start in range(0,n,256):
        sl=slice(start,start+256)
        sc=np.maximum(0,point[sl,None,:]+residuals[indices[sl]])
        ev=sc[:,:,:h_surge].max(axis=2)-current[sl,None]>=tau
        if gated:w,ok=reweight(ev,p[sl])
        else:w=np.full(ev.shape,1.0/k);ok=np.ones(len(sc),bool)
        m,md,lo,hi,cs=weighted_summary(sc,w,y[sl])
        for key,a in zip(result,(m,md,lo,hi,cs,(w*ev).sum(axis=1),1/(w*w).sum(axis=1),~ok)):result[key].append(a)
    return {k:np.concatenate(v) for k,v in result.items()}


def summary(point,y,current,event,p,a,mask,tau,h):
    point,y,current,event,p=[v[mask] for v in (point,y,current,event,p)]
    a={k:v[mask] for k,v in a.items()};e=a['mean']-y;emd=a['median']-y
    lo,hi=a['lo'],a['hi'];cover=(lo<=y)&(y<=hi)
    score=hi-lo+20*np.maximum(lo-y,0)+20*np.maximum(y-hi,0)
    pos=event.astype(bool);up=y[:,h-1]-current>=tau;down=y[:,h-1]-current<=-tau
    def avg(v):return float(np.mean(v)) if v.size else None
    vals=dict(n=len(y),n_surge=int(pos.sum()),positive_rate=float(pos.mean()),point_mae=avg(np.abs(point-y)),point_surge_mae=avg(np.abs(point[pos,:h]-y[pos,:h])),mae_mean=avg(np.abs(e)),mae_median=avg(np.abs(emd)),rmse_mean=float(np.sqrt(np.mean(e*e))),surge_mae_mean=avg(np.abs(e[pos,:h])),surge_peak_bias=avg(a['mean'][pos,:h].max(axis=1)-y[pos,:h].max(axis=1)),h3_up_bias=avg(e[up,h-1]),h3_down_bias=avg(e[down,h-1]),crps=avg(a['crps']),interval_score=avg(score),coverage90=avg(cover),width90=avg(hi-lo),event_ap=float(average_precision_score(event,a['prob'])) if pos.any() else None,event_brier=float(brier_score_loss(event,a['prob'])),event_probability_abs_gap=avg(np.abs(a['prob']-p)),unsupported=int(a['unsupported'].sum()),mean_ess=avg(a['ess']),min_ess=float(a['ess'].min()),mae_mean_by_horizon=np.abs(e).mean(axis=0).tolist(),coverage_by_horizon=cover.mean(axis=0).tolist(),crps_by_horizon=a['crps'].mean(axis=0).tolist())
    rows=dict(mae_mean=np.abs(e).mean(1),mae_median=np.abs(emd).mean(1),surge_mae_mean=np.where(pos,np.abs(e[:,:h]).mean(1),np.nan),crps=a['crps'].mean(1),interval_score=score.mean(1))
    return vals,rows


def run(args):
    started=time.perf_counter();out=args.out.resolve();out.mkdir(parents=True,exist_ok=True)
    if (out/'seasonal_metrics.json').exists():raise FileExistsError('Choose a new --out directory.')
    c=read_config(ROOT/'config.spatial.quick.json');c['n_jobs']=args.jobs
    edges=[pd.Timestamp(v,tz='Asia/Seoul') for v in EDGES]
    df=read_data(args.data,c);df=df[df.timestamp<edges[-1]].copy();X,meta,Y=features(df,c);del df
    t=meta.timestamp;h=c['surge_horizon'];H=c['horizon']
    masks={n:((t>=a)&(t+pd.Timedelta(hours=H)<b)).to_numpy() for n,a,b in zip(NAMES,edges,edges[1:])}
    event,valid,tau=classifier_labels(meta,Y,c,masks);current=meta.pm25_truth.to_numpy()
    reg_valid=meta.pm25_observed.to_numpy()&np.isfinite(Y).all(1)
    split={name:{'reg':np.flatnonzero(m&reg_valid),'cls':np.flatnonzero(m&valid)} for name,m in masks.items()}
    tr,ca=split['train']['reg'],split['calibration']['reg'];tc,cc=split['train']['cls'],split['calibration']['cls']
    va=np.concatenate([split[name]['reg'] for name in NAMES[2:]])
    assert np.array_equal(event[va],(Y[va,:h].max(1)-current[va]>=tau).astype(int))
    im=SimpleImputer(strategy='median',add_indicator=True,keep_empty_features=True).fit(X.loc[masks['train']&meta.pm25_observed.to_numpy()])
    Z=im.transform(X).astype('float32');g=X.other_pm25_minus_local.to_numpy();r=X.other_pm25_mean_chg3.to_numpy();d=X.pm_chg3.to_numpy();del X
    print('Split counts:',{n:{k:len(v) for k,v in s.items()} for n,s in split.items()},'features',Z.shape[1],'tau',tau,flush=True)
    evtime=pd.DatetimeIndex(t.iloc[va]);groups=make_groups(evtime)
    y=Y[va];C=current[va];event_eval=event[va]
    cl=classifier(c,c['rf'],c['seed']).fit(Z[tc],event[tc]);platt=LogisticRegression(max_iter=1000).fit(logit(cl.predict_proba(Z[cc])[:,1]),event[cc]);assert platt.coef_[0,0]>0
    p=platt.predict_proba(logit(cl.predict_proba(Z[va])[:,1]))[:,1];del cl
    print('Common classifier ready',flush=True)
    state=np.column_stack([current,g,r,d]);state=np.where(np.isfinite(state),state,np.nanmedian(state[tr],axis=0));state=RobustScaler().fit(state[tr]).transform(state)
    k=c['scenario_count'];pool_n=min(c['residual_pool_size'],len(ca));rng=np.random.default_rng(c['seed']);pool=ca[rng.choice(len(ca),pool_n,replace=False)]
    global_idx=rng.integers(0,pool_n,size=(len(va),k),dtype=np.int32)
    local_idx=NearestNeighbors(n_neighbors=k,algorithm='kd_tree',n_jobs=args.jobs).fit(state[pool]).kneighbors(state[va],return_distance=False).astype(np.int32);del state
    group_results={name:dict(kind=kind,period=period,complete_season=full,n=int(mask.sum()),n_surge=int(event_eval[mask].sum()),classifier=metrics(event_eval[mask],p[mask]),models={}) for name,kind,mask,period,full in groups}
    allrows={};anchor_params={};B=np.column_stack([np.nan_to_num(g,nan=0.),np.nan_to_num(r,nan=0.)])
    for use_anchor in (False,True):
        if use_anchor:
            anchor=LinearRegression().fit(B[tr],Y[tr]-current[tr,None]);anchor_params={'coef':anchor.coef_.tolist(),'intercept':anchor.intercept_.tolist()}
            target=Y[tr]-current[tr,None]-anchor.predict(B[tr]);off_ca=current[pool,None]+anchor.predict(B[pool]);off_va=current[va,None]+anchor.predict(B[va])
        else:target=Y[tr];off_ca=0.;off_va=0.
        model=regressor(c,c['rf'],c['seed']).fit(Z[tr],target);cal=np.maximum(0,off_ca+model.predict(Z[pool]));point=np.maximum(0,off_va+model.predict(Z[va]));del model
        residuals=Y[pool]-cal
        print('Regressor ready:', 'regional' if use_anchor else 'direct',flush=True)
        for gated in (False,True):
            name={(False,False):'B0',(True,False):'B1',(False,True):'B2',(True,True):'B3'}[use_anchor,gated]
            arrays=forecast_arrays(point,y,C,residuals,local_idx if gated else global_idx,p,gated,tau,h)
            for group,kind,mask,period,full in groups:
                vals,rows=summary(point,y,C,event_eval,p,arrays,mask,tau,h)
                group_results[group]['models'][name]=vals
                if group=='all':allrows[name]=rows
            del arrays
            print(name,'complete: pooled',{k:group_results['all']['models'][name][k] for k in ('mae_mean','surge_mae_mean','crps','interval_score','coverage90')},flush=True)
    reference=json.loads((ROOT/'reference_q2.json').read_text(encoding='utf-8'))
    keys=['point_mae','mae_mean','mae_median','surge_mae_mean','crps','interval_score','coverage90','width90','event_ap','event_brier']
    diffs={m:{k:group_results['2024_Q2_reference']['models'][m][k]-reference['results'][m][k] for k in keys} for m in MODELS}
    with args.data.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
    repro=dict(same_input=sha==reference['input_sha256'],max_abs_metric_difference=max(abs(x) for vals in diffs.values() for x in vals.values()),metric_differences=diffs)
    report=dict(protocol='Frozen B0-B3 exploratory seasonal/year comparison; no tuning, no adaptive/ESS, no BO or multi-RF ensemble. Original Q2 protocol preserved, six-hour purge at all listed boundaries. Winter calendar groups Jan-Feb and Dec of same year are non-contiguous. Previously inspected 2025 is not independent final test.',edges_kst=[str(s) for s in edges],counts={n:{k:len(v) for k,v in s.items()} for n,s in split.items()},rf=c['rf'],seed=c['seed'],feature_count=Z.shape[1],surge_threshold=tau,scenario_count=k,residual_pool_size=pool_n,input_sha256=sha,anchor=anchor_params,versions=dict(numpy=np.__version__,pandas=pd.__version__,sklearn=sklearn.__version__),reproduction_q2=repro,groups=group_results,pooled_bootstrap=paired_blocks(allrows,evtime,c['seed']),elapsed_seconds=time.perf_counter()-started)
    (out/'seasonal_metrics.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    fields=['n','n_surge','positive_rate','point_mae','point_surge_mae','mae_mean','mae_median','rmse_mean','surge_mae_mean','crps','interval_score','coverage90','width90','event_ap','event_brier','unsupported','mean_ess','min_ess']
    table=pd.DataFrame([dict(group=name,kind=group['kind'],period=group['period'],complete_season=group['complete_season'],model=m,**{k:group['models'][m][k] for k in fields},classifier_ap=group['classifier']['ap'],classifier_brier=group['classifier']['brier']) for name,group in group_results.items() for m in MODELS])
    table.to_csv(out/'comparison.csv',index=False,encoding='utf-8-sig')
    print('Q2 reproduction:',repro['same_input'],repro['max_abs_metric_difference'],flush=True)
    print(table[['group','model','n','mae_mean','surge_mae_mean','crps','interval_score','coverage90','event_ap']].round(5).to_string(index=False),flush=True)
    print('Completed in',report['elapsed_seconds'],'seconds',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--data',required=True,type=Path);parser.add_argument('--out',type=Path,default=Path('seasonal_results'));parser.add_argument('--jobs',type=int,default=4);args=parser.parse_args()
    if args.jobs<1:parser.error('--jobs must be positive')
    with threadpool_limits(limits=1):run(args)
