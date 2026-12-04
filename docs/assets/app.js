(() => {
  'use strict';
  const {anchor, groups} = window.RSRF_RESULTS;
  const project = window.RSRF_PROJECT || {};
  const $ = id => document.getElementById(id);
  const models = ['B0','B3'];
  const names = ['Baseline','RSRF'];
  const colors = ['#919191','#b8b8b8','#b8b8b8','#244d8b'];
  const seasons = ['2024_spring','2024_summer','2024_autumn','2024_winter','2025_spring','2025_summer','2025_autumn','2025_winter'];
  const periods = {all:'전체 · 2024.04–2025.12', '2024_AprDec':'2024년 4–12월','2025_AprDec':'2025년 4–12월','2025_full':'2025년 전체','2024_spring':'2024 봄 (4–5월)','2024_summer':'2024 여름','2024_autumn':'2024 가을','2024_winter':'2024 겨울 (12월)','2025_spring':'2025 봄','2025_summer':'2025 여름','2025_autumn':'2025 가을','2025_winter':'2025 겨울*','winter_2024_2025':'연속 겨울 (24.12–25.02)','2025_spring_AprMay':'2025 봄 (4–5월)','2025_winter_Dec':'2025 겨울 (12월)'};
  const metricInfo = {
    mae_mean:{label:'MAE',unit:'μg/m³',digits:4,dir:'min',note:'전체 1–6시간 가중 평균 예측의 MAE. 낮을수록 좋습니다.'},
    surge_mae_mean:{label:'Surge MAE',unit:'μg/m³',digits:4,dir:'min',note:'실제 급증 표본에서 첫 3시간의 MAE. 낮을수록 좋습니다.'},
    crps:{label:'CRPS',unit:'μg/m³',digits:4,dir:'min',note:'시간별 marginal CRPS의 평균. 분포 전체의 정확도를 평가합니다.'},
    interval_score:{label:'Interval Score',unit:'μg/m³',digits:4,dir:'min',note:'90% 구간의 폭과 구간 밖 관측값에 대한 벌점. 낮을수록 좋습니다.'},
    coverage90:{label:'Coverage',unit:'%',digits:2,dir:'target',note:'실측값이 90% 예측구간에 포함된 비율. 90%에 가까울수록 좋습니다.'},
    width90:{label:'Interval Width',unit:'μg/m³',digits:4,dir:'min',note:'90% 구간의 평균 폭. Coverage 및 Interval Score와 함께 해석해야 합니다.'},
    event_ap:{label:'Regression AP',unit:'',digits:5,dir:'max',note:'회귀 분포에서 계산한 급증 확률의 AP. 공유 Classifier 자체의 성능은 아닙니다.'}
  };
  const escape = v => String(v).replace(/[&<>"']/g, s=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));
  const fmt = (v,k) => k==='coverage90' ? (100*v).toFixed(2)+'%' : v.toFixed(metricInfo[k].digits);
  const signed = (v,d=2) => `${v>0?'+':v<0?'−':''}${Math.abs(v).toFixed(d)}`;
  const number = v => Number(v).toLocaleString('en-US');
  const text = (x,y,s,attrs='') => `<text x="${x}" y="${y}" ${attrs}>${escape(s)}</text>`;
  const line = (x,y,a,b,attrs='') => `<line x1="${x}" y1="${y}" x2="${a}" y2="${b}" ${attrs}/>`;
  const svg = (el,w,h,content,title) => {el.innerHTML=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${escape(title)}"><title>${escape(title)}</title>${content}</svg>`;};
  const width = el => Math.max(250,Math.round(el.clientWidth||el.parentElement.clientWidth||700));
  const goal = (v,k) => metricInfo[k].dir==='target'?Math.abs(v-.9):metricInfo[k].dir==='max'?-v:v;
  const best = (g,k) => models.reduce((a,b)=>goal(g.models[a][k],k)<=goal(g.models[b][k],k)?a:b);
  const improvement = (g,k) => {
    const a=g.models.B0[k],b=g.models.B3[k];
    return k==='coverage90'?100*(Math.abs(a-.9)-Math.abs(b-.9)):100*(metricInfo[k].dir==='max'?b-a:a-b)/a;
  };
  function linePlot(el, series, labels, cfg){
    const w=width(el),h=cfg.h||232,L=41,R=22,T=22,B=34,pw=w-L-R,ph=h-T-B;
    const xp=i=>L+i*pw/(labels.length-1),yp=v=>T+(cfg.max-v)/(cfg.max-cfg.min)*ph;
    let s=text(L,11,cfg.unit,'font-size="10" fill="#666666"');
    for(const v of cfg.ticks){s+=line(L,yp(v),w-R,yp(v),'stroke="#e5e5e5"')+text(L-7,yp(v)+4,v,'text-anchor="end" fill="#666666" font-size="11"');}
    s+=line(L,h-B,w-R,h-B,'stroke="#bdbdbd"');
    labels.forEach((v,i)=>s+=text(xp(i),h-11,v,'text-anchor="middle" fill="#666666" font-size="11"'));
    for(const q of series){s+=`<polyline points="${q.values.map((v,i)=>`${xp(i)},${yp(v)}`).join(' ')}" stroke="${q.color}" stroke-width="${q.dash?2:2.8}" fill="none" stroke-linejoin="round" stroke-linecap="round" ${q.dash?'stroke-dasharray="5 4"':''}/>`;
      q.values.forEach((v,i)=>{s+=`<circle cx="${xp(i)}" cy="${yp(v)}" r="${q.dash?2.5:3.5}" fill="${q.color}"><title>${escape(q.name+' '+labels[i]+': '+v.toFixed(3))}</title></circle>`;});
    }
    svg(el,w,h,s,cfg.title);
  }
  function hero(){const g=groups.all;linePlot($('hero-chart'),[{name:'Baseline',values:g.models.B0.mae_mean_by_horizon,color:colors[0],dash:true},{name:'RSRF',values:g.models.B3.mae_mean_by_horizon,color:colors[3]}],['+1h','+2h','+3h','+4h','+5h','+6h'],{min:0,max:7,ticks:[0,2,4,6],unit:'MAE (μg/m³)',title:'Baseline and RSRF horizon-wise MAE',h:width($('hero-chart'))<500?200:238});}
  function renderAnchor(){
    const g=Number($('gap').value),r=Number($('trend').value),current=20;
    $('gap-val').textContent=signed(g,0);
    $('trend-val').textContent=signed(r,0);
    const vals=[current,...anchor.coef.map(([a,b],h)=>Math.max(0,current+a*g+b*r+anchor.intercept[h]))];
    if($('regional-mean')) $('regional-mean').textContent=(current+g).toFixed(0);
    for(const h of [1,3,6]) if($('anchor-h'+h)) $('anchor-h'+h).textContent=vals[h].toFixed(2);
    linePlot($('anchor-chart'),[
      {name:'Persistence',values:Array(7).fill(current),color:colors[0],dash:true},
      {name:'Regional anchor',values:vals,color:colors[3]}
    ],['Now','+1h','+2h','+3h','+4h','+5h','+6h'],{min:10,max:35,ticks:[10,15,20,25,30,35],unit:'PM2.5 (μg/m³)',title:'Regional anchor forecast',h:235});
  }
  function renderMass(){const p=Number($('prob').value);$('prob-val').textContent=p+'%';for(const [id,v] of [['positive-mass',p],['negative-mass',100-p]]){$(id).style.width=v+'%';$(id).textContent=v>=15?v+'%':'';$(id).setAttribute('aria-label',v+'%');}$('weighted-mass').setAttribute('aria-label',`Surge ${p}%, non-surge ${100-p}%`);}
  function renderCompare(){
    const k=$('metric').value,id=$('period').value,g=groups[id],info=metricInfo[k],change=improvement(g,k),b=best(g,k), unit=k==='coverage90'?' pp':'%';
    $('period-context').textContent=`${number(g.n)} samples · ${number(g.n_surge)} surge samples`;
    $('delta').textContent=`RSRF vs. Baseline: ${signed(change)}${unit} ${k==='coverage90'?'목표 오차 개선':'개선'}`;
    $('metric-note').textContent=info.note;
    const el=$('compare-chart'),w=width(el),h=120,L=w<480?78:104,R=w<480?58:83,T=18,step=42,pw=w-L-R;
    const vv=models.map(m=>g.models[m][k]*(k==='coverage90'?100:1));
    const max=k==='coverage90'?100:Math.max(...vv)*1.08;
    let s='';if(k==='coverage90'){const target=L+pw*.9;s+=line(target,6,target,91,'stroke="#888888" stroke-dasharray="4 3"')+text(target,111,'90%','text-anchor="middle" font-size="10" fill="#666666"');}
    for(let i=0;i<models.length;i++){
      const y=T+i*step;const bw=vv[i]/max*pw;
      s+=text(L-10,y+16,names[i],`text-anchor="end" font-size="${w<480?11:12}" fill="${models[i]==='B3'?'#244d8b':'#333333'}" font-weight="${models[i]==='B3'?700:450}"`);
      s+=`<rect x="${L}" y="${y}" width="${bw}" height="24" rx="3" fill="${models[i]==='B3'?colors[3]:colors[0]}"><title>${names[i]}: ${fmt(g.models[models[i]][k],k)}</title></rect>`+text(L+bw+7,y+16,fmt(g.models[models[i]][k],k),`font-size="11" font-weight="${models[i]===b?740:450}" fill="${models[i]==='B3'?'#244d8b':'#333333'}"`);
    }
    svg(el,w,h,s,`${periods[id]} ${info.label} comparison`);
    const changes=seasons.map(s=>improvement(groups[s],k)),maxPos=Math.max(0,...changes),maxNeg=Math.max(0,...changes.map(x=>-x)),span=Math.max(maxPos+maxNeg,.001),zero=100*maxNeg/span;
    $('season-label').textContent=k==='coverage90'?'90% 목표 오차 감소 (pp)':'Baseline 대비 개선율 (%)';
    $('seasons').innerHTML=seasons.map((s,i)=>{const v=changes[i],pct=Math.abs(v)/span*100;return `<button class="season-row" type="button" data-period="${s}" aria-pressed="${id===s}"><span>${escape(periods[s])}</span><span class="season-track" style="--zero:${zero}%"><span class="season-bar ${v<0?'negative':''}" style="left:${v<0?zero-pct:zero}%;width:${pct}%"></span></span><b class="${v<0?'negative-text':''}">${signed(v)}${unit}</b></button>`;}).join('');
    $('seasons').querySelectorAll('button').forEach(btn=>btn.addEventListener('click',()=>{const id=btn.dataset.period;$('period').value=id;renderCompare();$('seasons').querySelector(`[data-period="${id}"]`)?.focus({preventScroll:true});}));
  }
  function summary(){const g=groups.all;const keys=['mae_mean','surge_mae_mean','crps','interval_score','coverage90','width90','event_ap'];$('summary-table').innerHTML=`<table><thead><tr><th>Metric</th>${models.map(m=>`<th scope="col" class="${m==='B3'?'our-col':''}">${m==='B3'?'RSRF':'Baseline'}</th>`).join('')}</tr></thead><tbody>${keys.map(k=>`<tr><th scope="row">${metricInfo[k].label}</th>${models.map(m=>`<td class="${m==='B3'?'our-col ':''}${best(g,k)===m?'best':''}">${fmt(g.models[m][k],k)}</td>`).join('')}</tr>`).join('')}</tbody></table>`;}
  function configure(){
    if(project.affiliation&&$('affiliation')) $('affiliation').textContent=project.affiliation;
    if($('authors')&&Array.isArray(project.authors)&&project.authors.length){$('authors').textContent=project.authors.join(', ');$('authors').hidden=false;}
    let repo='';
    const validPart=v=>/^[A-Za-z0-9_.-]+$/.test(v)&&v!=='.'&&v!=='..';
    try{
      if(project.githubUrl){
        const u=new URL(project.githubUrl), parts=u.pathname.replace(/\/$/,'').split('/').filter(Boolean);
        if(u.protocol==='https:'&&u.hostname==='github.com'&&parts.length===2&&parts.every(validPart)) repo='https://github.com/'+parts.join('/');
      }else if(/^[a-z0-9-]+\.github\.io$/i.test(location.hostname)){
        const owner=location.hostname.split('.')[0], first=location.pathname.split('/').filter(Boolean)[0];
        // Root user sites use owner.github.io; project sites use owner/repository.
        const name=first&&!/\.html?$/i.test(first)?first:owner+'.github.io';
        if(validPart(owner)&&validPart(name)) repo='https://github.com/'+owner+'/'+name;
      }
    }catch{}
    if(!repo) return;
    const branch=encodeURIComponent(project.githubBranch||'main');
    document.querySelectorAll('[data-github-path]').forEach(a=>{
      const path=a.dataset.githubPath;
      a.href=repo+(path?'/'+(a.dataset.githubKind||'tree')+'/'+branch+'/'+path.split('/').map(encodeURIComponent).join('/'):'');
      a.target='_blank';a.rel='noopener noreferrer';a.hidden=false;
    });
    for(const id of ['repo-live','home-github-separator']) if($(id)) $(id).hidden=false;
    if($('repo-pending')) $('repo-pending').hidden=true;
  }
  configure();
  if ($('hero-chart')) hero();
  if ($('anchor-chart')) {
    for(const id of ['gap','trend']) {
      $(id).addEventListener('input',renderAnchor);
      $(id).addEventListener('change',renderAnchor);
    }
    $('reset').addEventListener('click', () => {$('gap').value='15'; $('trend').value='6'; renderAnchor();});
    renderAnchor();
  }
  if ($('prob')) { $('prob').addEventListener('input',renderMass); renderMass(); }
  if ($('period')) {
    for (const [id,label] of Object.entries(periods)) {
      const o=document.createElement('option'); o.value=id; o.textContent=label; $('period').append(o);
    }
    $('period').value='all';
    $('metric').addEventListener('change',renderCompare);
    $('period').addEventListener('change',renderCompare);
    renderCompare();
  }
  if ($('summary-table')) summary();
  let timer;
  window.addEventListener('resize',()=>{clearTimeout(timer);timer=setTimeout(()=>{
    if ($('hero-chart')) hero();
    if ($('anchor-chart')) renderAnchor();
    if ($('compare-chart')) renderCompare();
  },100);});
})();
