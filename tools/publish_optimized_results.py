from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
METRICS = [
    ('mae_mean', 'MAE', 'min'), ('surge_mae_mean', 'Surge MAE', 'min'),
    ('crps', 'CRPS', 'min'), ('interval_score', 'Interval Score', 'min'),
    ('coverage90', 'Coverage (90% target)', 'target'), ('width90', 'Interval Width', 'min'),
    ('event_ap', 'Regression AP', 'max'),
]

def number(v, name, lower=0, upper=math.inf):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lower <= v <= upper:
        raise ValueError(f'Invalid {name}: {v!r}')
    return float(v)


def validate(d):
    if d.get('matched_evaluation_confirmed') is not True:
        raise ValueError('Confirm identical evaluation origins, labels, horizons, metric definitions and comparable tuning budgets first.')
    for k in ('source', 'protocol', 'baseline_setting', 'rsrf_setting'):
        if not isinstance(d.get(k), str) or not d[k].strip():
            raise ValueError(f'Missing {k}')
    edges = [date.fromisoformat(x) for x in d['split_edges']]
    if len(edges) != 5 or any(a >= b for a, b in zip(edges, edges[1:])):
        raise ValueError('split_edges must contain five strictly increasing ISO dates (end exclusive).')
    for k in ('n', 'n_surge', 'n_stations'):
        if type(d.get(k)) is not int or d[k] <= 0:
            raise ValueError(f'Invalid {k}')
    if d['n_surge'] > d['n']:
        raise ValueError('n_surge exceeds n')
    if d.get('surge_threshold') != 9 or d.get('forecast_horizon') != 6 or d.get('surge_horizon') != 3:
        raise ValueError('The site expects the same +9 surge definition and 3h/6h horizons.')
    a,b=d['baseline'],d['rsrf']
    for model in (a,b):
        for k,_,_ in METRICS:
            if k == 'event_ap' and model.get(k) is None:
                continue
            number(model[k], k, upper=1 if k in ('coverage90','event_ap') else math.inf)
        h=model['mae_mean_by_horizon']
        if not isinstance(h,list) or len(h)!=6:
            raise ValueError('Six horizon MAEs are required.')
        for v in h: number(v,'horizon MAE')
        if abs(sum(h)/6-model['mae_mean']) > 0.002:
            raise ValueError('Horizon MAEs do not average to overall MAE. Check sample sets and metric definitions.')
    if (a.get('event_ap') is None) != (b.get('event_ap') is None):
        raise ValueError('Regression AP must be present for both models or omitted for both.')
    return edges


def fmt(k,v):
    return f'{100*v:.2f}%' if k=='coverage90' else f'{v:.5f}' if k=='event_ap' else f'{v:.4f}'


def table(a,b):
    rows=[]
    for k,label,goal in METRICS:
        if a.get(k) is None: continue
        x,y=a[k],b[k]
        score=lambda v: abs(v-.9) if goal=='target' else -v if goal=='max' else v
        cells=[fmt(k,x),fmt(k,y)]
        if score(x)<score(y): cells[0]=f'<strong>{cells[0]}</strong>'
        if score(y)<score(x): cells[1]=f'<strong>{cells[1]}</strong>'
        delta=f'{100*(y-x):+.2f} pp' if k=='coverage90' else (f'{100*(y-x)/x:+.2f}%' if x else '—')
        rows.append(f'<tr><th scope="row">{label}</th><td>{cells[0]}</td><td>{cells[1]}</td><td>{delta}</td></tr>')
    return '<div class="table-wrap comparison-table"><table><thead><tr><th scope="col">Metric</th><th scope="col">Optimized baseline</th><th scope="col">Optimized RSRF</th><th scope="col">Change</th></tr></thead><tbody>'+''.join(rows)+'</tbody></table></div>'


def chart(a,b):
    W,H=720,270;L,R,T,B=57,23,44,46;pw=(W-L-R-62)/2;ph=H-T-B
    base=a['mae_mean_by_horizon'];ours=b['mae_mean_by_horizon'];v=base+ours
    lo=max(0,min(v)-max(.1,(max(v)-min(v))*.12)); hi=max(v)+max(.1,(max(v)-min(v))*.12)
    xp=lambda i:L+i*pw/5; yp=lambda x:T+(hi-x)/(hi-lo)*ph
    s=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" aria-label="Optimized model horizon MAE and relative change"><rect width="100%" height="100%" fill="white"/>','<g font-family="Arial, sans-serif" font-size="11" fill="#444">']
    def text(x,y,v,align='middle'):
        s.append(f'<text x="{x:.2f}" y="{y:.2f}" text-anchor="{align}">{html.escape(str(v))}</text>')
    def line(x,y,xx,yy,attr): s.append(f'<line x1="{x:.2f}" y1="{y:.2f}" x2="{xx:.2f}" y2="{yy:.2f}" {attr}/>')
    text(L+pw/2,16,'MAE (µg/m³)')
    for i in range(5):
        y=lo+(hi-lo)*i/4;line(L,yp(y),L+pw,yp(y),'stroke="#e5e5e5"');text(L-7,yp(y)+4,f'{y:.2f}','end')
    for arr,color,dash in [(base,'#919191','5 4'),(ours,'#244d8b','0')]:
        points=' '.join(f'{xp(i):.2f},{yp(y):.2f}' for i,y in enumerate(arr));s.append(f'<polyline points="{points}" stroke="{color}" stroke-width="2.4" stroke-dasharray="{dash}" fill="none"/>')
        for i,y in enumerate(arr):s.append(f'<circle cx="{xp(i):.2f}" cy="{yp(y):.2f}" r="3" fill="{color}"/>')
    for i in range(6):text(xp(i),H-B+17,f'+{i+1}h')
    text(L+pw/2,H-5,'Optimized baseline (gray), RSRF (blue)')
    start=L+pw+62;step=pw/6;change=[100*(x-y)/x if x else None for x,y in zip(base,ours)]; finite=[x for x in change if x is not None]; lim=max(1,max((abs(x) for x in finite),default=0))*1.25
    yy=lambda x:T+(lim-x)/(2*lim)*ph
    text(start+pw/2,16,'Relative MAE reduction (%)');line(start,yy(0),start+pw,yy(0),'stroke="#777"');text(start-6,yy(0)+4,'0','end')
    for i,vv in enumerate(change):
        x=start+(i+.5)*step;text(x,H-B+17,f'+{i+1}h')
        if vv is None: text(x,yy(0)-7,'N/A');continue
        s.append(f'<rect x="{x-step*.3:.2f}" y="{min(yy(0),yy(vv)):.2f}" width="{step*.6:.2f}" height="{abs(yy(vv)-yy(0)):.2f}" fill="{"#244d8b" if vv>=0 else "#b36d35"}"/>');text(x,yy(vv)-6 if vv>=0 else yy(vv)+13,f'{vv:+.2f}')
    s.append('</g></svg>');return ''.join(s),lo,hi


def replace_block(s,key,content):
    start=f'<!-- {key}_START -->';end=f'<!-- {key}_END -->'
    if s.count(start)!=1 or s.count(end)!=1 or s.index(start)>s.index(end):
        raise ValueError(f'Missing or duplicated marker: {key}')
    return s[:s.index(start)]+start+'\n'+content+'\n'+s[s.index(end):]


def publish(d):
    edges=validate(d);a,b=d['baseline'],d['rsrf']; esc=html.escape
    tags=['Train','Validation','Calibration','Evaluation']
    dates=''.join(f'<div>{tag}<small>{edges[i].isoformat()}<br/>~ {edges[i+1].isoformat()} (exclusive)</small></div>' for i,tag in enumerate(tags))
    svg,lo,hi=chart(a,b);version=hashlib.sha256(json.dumps(d,sort_keys=True).encode()).hexdigest()[:12]
    figure=f'<figure class="static-figure"><img class="plot" src="assets/figures/optimized-horizon.svg?v={version}" alt="Optimized baseline and RSRF horizon MAE comparison"/><figcaption>예측 시간별 MAE 및 기준 모델 대비 감소율. 왼쪽 세로축: {lo:.2f}~{hi:.2f} μg/m³.</figcaption></figure>'
    period=f'{edges[3].isoformat()}~{edges[4].isoformat()} (종료일 제외)'
    shared=f'{d["n_stations"]}개 측정소, {d["n"]:,}개 표본(급증 {d["n_surge"]:,}개), {period}'
    block=f'''<section class="article section static-results optimized-results" id="main-results"><h2>Main results</h2><p>최적화된 직접 RF 기반 모델과 RSRF를 동일 평가 표본에서 비교했습니다. {esc(shared)}.</p><div class="split split-four">{dates}</div><p>{esc(d['protocol'])}</p><p><strong>Optimized baseline:</strong> {esc(d['baseline_setting'])}<br/><strong>Optimized RSRF:</strong> {esc(d['rsrf_setting'])}</p>{table(a,b)}<p class="small">Coverage의 변화는 %p이며, 나머지는 기준 모델 대비 상대 변화율입니다. Coverage와 AP를 제외한 지표 단위는 μg/m³입니다.</p>{figure}<p class="file-links"><a href="downloads/optimized_results.json">Evaluation data (JSON)</a></p></section>'''
    summary=f'''<h2>Representative results</h2><p>최적화된 직접 RF 기준 모델과 RSRF의 비교에서 전체 MAE는 {a['mae_mean']:.4f} → {b['mae_mean']:.4f} μg/m³, 급증 MAE는 {a['surge_mae_mean']:.4f} → {b['surge_mae_mean']:.4f} μg/m³로 나타났습니다. {esc(shared)}.</p>{figure}'''
    results=ROOT/'docs/results.html';home=ROOT/'docs/index.html'
    r=replace_block(results.read_text(encoding='utf-8'),'OPTIMIZED_RESULTS',block);h=replace_block(home.read_text(encoding='utf-8'),'REPRESENTATIVE_RESULTS',summary)
    (ROOT/'docs/assets/figures/optimized-horizon.svg').write_text(svg,encoding='utf-8');(ROOT/'docs/downloads/optimized_results.json').write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');results.write_text(r,encoding='utf-8');home.write_text(h,encoding='utf-8')
    print('Updated Home and Results; fixed-RF ablation and qualitative results preserved.')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('metrics',type=Path);args=parser.parse_args()
    try: publish(json.loads(args.metrics.read_text(encoding='utf-8-sig')))
    except (KeyError,ValueError,TypeError) as exc: parser.error(str(exc))
