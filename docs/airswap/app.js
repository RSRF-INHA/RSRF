(() => {
  'use strict';
  const $=id=>document.getElementById(id), P=window.AirSwapPlanner;
  const MODEL_VERSION='rsrf-b3-30t-20261204-v1';
  let payload=null,livePayload=null,liveBusy=false;
  const isLive=()=>payload?.mode==='observational_nowcast';
  const earliest=()=>isLive()&&forecast?Math.max(0,Math.min(12,Math.ceil((Date.now()-Date.parse(forecast.as_of))/1800000))):0;
  const CACHE_KEY='airswap-last-forecast-v1',STATION_CACHE_KEY='airswap-station-forecasts-v1';
  const STATIONS=new Map([['823611','신흥'],['823613','영종'],['823631','구월동'],['823652','검단'],['823705','청라'],['823706','송도'],['823802','길상'],['831493','영흥']]);
  const stationPayloads=new Map();
  const sameSnapshot=(a,b)=>!!a&&!!b&&a.as_of===b.as_of&&a.generated_at===b.generated_at;
  const inLatest=p=>!!p&&!!livePayload&&sameSnapshot(p,livePayload)&&livePayload.forecasts.some(f=>f.station_id===p.forecasts[0].station_id);
  function rememberStations(data){
    for(const f of data.forecasts){
      if(!STATIONS.has(f.station_id))continue;
      const previous=stationPayloads.get(f.station_id);
      if(previous&&(Date.parse(previous.as_of)>Date.parse(data.as_of)||(previous.as_of===data.as_of&&Date.parse(previous.generated_at)>Date.parse(data.generated_at))))continue;
      stationPayloads.set(f.station_id,{...data,forecasts:[{...f,station_name:STATIONS.get(f.station_id)}]});
    }
  }
  function stationOptions(){
    const chosen=$('station').value;
    $('station').replaceChildren(...Array.from(STATIONS,([id,name])=>{
      const p=stationPayloads.get(id);
      const status=!p?'자료 대기':!fresh(p)?'예측 기간 종료':!inLatest(p)?'마지막 예측':!recent(p)?'갱신 지연':'';
      return option(id,name+(status?' · '+status:''));
    }));
    $('station').value=STATIONS.has(chosen)?chosen:stationPayloads.has('823705')?'823705':Array.from(STATIONS.keys()).find(id=>stationPayloads.has(id))||'823705';
    $('station').disabled=false;
  }
  const validTimes=p=>p&&Number.isFinite(Date.parse(p.as_of))&&Date.parse(p.as_of)<=Date.now()&&Date.parse(p.generated_at)>=Date.parse(p.as_of)&&Date.parse(p.generated_at)<=Date.now()+60000;
  const fresh=p=>validTimes(p)&&Date.now()-Date.parse(p.as_of)<6*3600000;
  const recent=p=>validTimes(p)&&Date.now()-Date.parse(p.as_of)<=120*60000;
  const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const dateFmt=new Intl.DateTimeFormat('ko-KR',{timeZone:'Asia/Seoul',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
  const clockFmt=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Seoul',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
  const timeAt=(f,slot)=>new Date(Date.parse(f.as_of)+slot*30*60000);
  const clock=(f,slot)=>clockFmt.format(timeAt(f,slot));
  const fullTime=t=>dateFmt.format(new Date(t));
  const val=(n,d=1)=>Number(n).toFixed(d);
  const pct=n=>val(n*100,1)+'%';
  const sorted=a=>a.slice().sort((a,b)=>a.start-b.start||a.id.localeCompare(b.id));
  const option=(v,label)=>{const o=document.createElement('option');o.value=String(v);o.textContent=label;return o;};
  const displayDuration=n=>n<2?'30분':n%2?`${Math.floor(n/2)}시간 30분`:`${n/2}시간`;
  let forecast=null,plan=[],nextId=1,selectedResult=null;
  const newActivity=(name,start,duration,outdoor,fixed=false,maxShift=8)=>({id:`a${nextId++}`,name,start,duration,outdoor,fixed,maxShift});
  const defaultPlan=()=>{const e=earliest();if(12-e<2)return [];return [newActivity('과제',e,1,false),newActivity('야외 러닝',Math.max(e+1,10),Math.min(2,12-Math.max(e+1,10)),true)];};
  function error(el,message){el.hidden=!message;el.textContent=message||'';}
  function emptyComparison(message='활동을 입력하고 일정 비교하기를 누르면 제약을 만족하는 변경안을 찾습니다.'){
    selectedResult=null;
    $('comparison-body').innerHTML=`<div class="empty-state"><p>${esc(message)}</p></div>`;
    renderTimeline();
  }
  function invalidate(){error($('plan-error'),'');emptyComparison('일정이 변경되었습니다. 다시 비교해 보세요.');}
  function validatePayload(data){
    if(!P||!data||data.schema_version!==1||data.mode!=='observational_nowcast'||data.horizon_hours!==6||!Array.isArray(data.forecasts)||!data.forecasts.length||data.model_version!==MODEL_VERSION||data.surge_threshold!==9)throw new Error('사용할 수 있는 최신 예측 자료가 없습니다.');
    const ids=new Set();
    for(const f of data.forecasts){if(typeof f.id!=='string'||ids.has(f.id)||!Number.isFinite(Date.parse(f.as_of))||typeof f.station_id!=='string'||typeof f.station_name!=='string'||!Number.isFinite(f.surge_probability)||f.surge_probability<0||f.surge_probability>1)throw new Error('예측 자료가 올바르지 않습니다.');ids.add(f.id);P.checkForecast(f);if(f.as_of!==data.as_of)throw new Error('예측 기준 시각이 일치하지 않습니다.');}
  }
  function dates(){
    payload=stationPayloads.get($('station').value)||null;
    const rows=payload?.forecasts||[];
    $('date').replaceChildren(...(rows.length?rows.map(f=>option(f.id,fullTime(f.as_of))):[option('','자료 대기')]));
    $('date').disabled=!rows.length;
    chooseForecast();
  }
  function chooseForecast(){
    const previous=forecast;
    forecast=payload?.forecasts.find(f=>f.id===$('date').value)||null;
    if(!forecast){plan=[];unavailable();return;}
    P.checkForecast(forecast);if(isLive()&&previous?.as_of!==forecast.as_of)plan=[];error($('load-error'),'');$('forecast-content').hidden=false;$('workspace').hidden=false;
    $('forecast-caption').textContent=`${forecast.station_name} 관측소 · ${fullTime(forecast.as_of)} 기준`;
    $('forecast-window').textContent=`${clock(forecast,0)}–${clock(forecast,12)} (KST)`;
    $('forecast-note').textContent=`최신 관측 기반 실험 예측 · 생성 ${fullTime(payload.generated_at)} KST. 현재 시각 이후의 30분 단위 일정만 비교할 수 있습니다. 시간별 5–95% 가중 분위수이며 공식 대기질 예보가 아닙니다.`;
    $('surge-prob').textContent=val(forecast.surge_probability*100,1);
    $('fallback').hidden=forecast.reweight_supported;
    drawForecast();renderActivities();invalidate();updateAvailability();if(fresh(payload)&&earliest()<12)runComparison(false);
  }
  function drawForecast(){
    const f=forecast,w=1200,h=232,T=55,B=16,ph=h-T-B;
    const max=Math.ceil(Math.max(20,...f.upper90,...f.mean)/10)*10;
    const x=i=>(i+.5)*w/6,y=v=>T+(1-v/max)*ph;
    const first=Math.min(5,Math.floor(earliest()/2));
    const low=first+f.mean.slice(first).indexOf(Math.min(...f.mean.slice(first)));
    let svg=`<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="${esc(f.station_name)} 시간별 PM2.5 평균과 90% 예측구간. 아래에 시간별 수치가 있습니다.">`;
    for(const k of [0,15,max])svg+=`<line x1="0" y1="${y(k)}" x2="${w}" y2="${y(k)}" stroke="#deddd6" stroke-dasharray="${k===15?'4 5':'0'}"/><text x="-10" y="${y(k)+4}" text-anchor="end" font-size="11" fill="#7e7e76">${k}</text>`;
    const band=[`0,${y(f.upper90[0])}`,...f.upper90.map((v,i)=>`${x(i)},${y(v)}`),`${w},${y(f.upper90[5])}`,`${w},${y(f.lower90[5])}`,...f.lower90.map((v,i)=>`${x(i)},${y(v)}`).reverse(),`0,${y(f.lower90[0])}`];
    svg+=`<polygon points="${band.join(' ')}" fill="#dcebf8" fill-opacity=".85"/><polyline points="${f.mean.map((v,i)=>`${x(i)},${y(v)}`).join(' ')}" fill="none" stroke="#1c1c1b" stroke-width="2" vector-effect="non-scaling-stroke"/>`;
    f.mean.forEach((v,i)=>{svg+=`<circle cx="${x(i)}" cy="${y(v)}" r="3.5" fill="#1c1c1b"><title>${clock(f,2*i)}–${clock(f,2*i+2)}: ${val(v)} μg/m³ (${val(f.lower90[i])}–${val(f.upper90[i])})</title></circle>`;});
    const anchor=low<3?'start':'end',tx=x(low)+(low<3?25:-25);
    if(fresh(payload)&&earliest()<12)svg+=`<path d="M${x(low)},${y(f.mean[low])-7} V32 H${tx}" fill="none" stroke="#7e7e76" stroke-width="1"/><text x="${tx}" y="21" text-anchor="${anchor}" font-size="13" fill="#1c1c1b">${clock(f,Math.max(earliest(),2*low))}–${clock(f,2*low+2)}, 남은 구간 중 가장 낮아요</text>`;
    svg+='</svg>';
    $('forecast-chart').innerHTML=svg;
    $('hour-values').innerHTML=f.mean.map((m,i)=>`<div class="${2*i+2<=earliest()?'elapsed':''}"><strong>${clock(f,2*i)}–${clock(f,2*i+2)}</strong><small>${val(m)} (${val(f.lower90[i])}–${val(f.upper90[i])})</small></div>`).join('');
  }
  function renderActivities(){
    const root=$('activities');root.replaceChildren();
    for(const a of sorted(plan)){
      const item=$('activity-template').content.firstElementChild.cloneNode(true);
      item.dataset.id=a.id;const name=item.querySelector('.activity-name'),start=item.querySelector('.start'),duration=item.querySelector('.duration'),type=item.querySelector('.type'),fixed=item.querySelector('.fixed'),shift=item.querySelector('.shift');
      name.value=a.name;type.value=a.outdoor?'outdoor':'indoor';fixed.checked=a.fixed;
      for(let j=earliest();j<12;j++)start.add(option(j,clock(forecast,j)));
      if(a.start<earliest()){const expired=option(a.start,clock(forecast,a.start)+' (경과)');expired.disabled=true;start.add(expired);}
      for(let j=1;j<=12;j++)duration.add(option(j,displayDuration(j)));
      for(let j=0;j<=12;j++)shift.add(option(j,j===0?'0분':displayDuration(j)));
      start.value=String(a.start);duration.value=String(a.duration);shift.value=String(a.maxShift);shift.disabled=a.fixed;
      const appearance=()=>{item.querySelector('.move-rule').hidden=a.fixed;item.querySelector('.fixed-rule').hidden=!a.fixed;type.classList.toggle('is-outdoor',a.outdoor);};
      appearance();
      const update=()=>{a.name=name.value;a.start=Number(start.value);a.duration=Number(duration.value);a.outdoor=type.value==='outdoor';a.fixed=fixed.checked;a.maxShift=Number(shift.value);shift.disabled=a.fixed;appearance();invalidate();};
      name.addEventListener('input',update);for(const el of [start,duration,type,fixed,shift])el.addEventListener('change',update);
      item.querySelector('.delete-activity').addEventListener('click',()=>{plan=plan.filter(x=>x.id!==a.id);renderActivities();invalidate();});
      root.append(item);
    }
    $('add-activity').disabled=plan.length>=P.MAX_ACTIVITIES;
    if(!plan.length){const p=document.createElement('p');p.className='caption';p.textContent='활동을 추가해 주세요.';root.append(p);}
  }
  function addActivity(){
    const used=new Set();for(const a of plan)for(let t=a.start;t<Math.min(12,a.start+a.duration);t++)used.add(t);
    const start=Array.from({length:12},(_,i)=>i).find(i=>i>=earliest()&&!used.has(i));
    if(start===undefined){error($('plan-error'),'빈 시간대가 없습니다. 기존 활동의 시간을 조정해 주세요.');return;}
    const a=newActivity('새 활동',start,1,true);plan.push(a);renderActivities();invalidate();$('activities').querySelector(`[data-id="${a.id}"] .activity-name`)?.select();
  }
  function renderTimeline(candidate=null,original=plan){
    if(!forecast)return;
    const byId=new Map(original.map(a=>[a.id,a]));
    let valid=true;
    try{P.validate(original,earliest());}catch{valid=false;}
    const row=(label,arr,isCandidate=false)=>{
      let content='';
      if(!arr)content='<p class="timeline-placeholder">일정 비교하기를 눌러 변경안을 확인하세요.</p>';
      else if(!valid)content='<p class="timeline-placeholder">활동 시간과 겹치는 일정을 확인해 주세요.</p>';
      else{
        const used=new Set(arr.flatMap(a=>Array.from({length:a.duration},(_,i)=>a.start+i)));
        for(let i=0;i<12;i+=2)if(!used.has(i)&&!used.has(i+1))content+=`<div class="slot-empty" style="grid-column:${i+1}/span 2">${i+2<=earliest()?'지난 시간':'비어 있음'}</div>`;
        content+=sorted(arr).map(a=>{
          const previous=byId.get(a.id),moved=previous&&previous.start!==a.start;
          const detail=moved?`${clock(forecast,previous.start)}에서 옮김`:`${a.outdoor?'실외':'실내'}${a.fixed?' · 고정':''}`;
          return `<div class="activity-block ${a.outdoor?'outdoor':''} ${a.fixed?'fixed':''} ${moved?'moved':''} ${a.duration===1?'short':''}" style="grid-column:${a.start+1}/span ${a.duration}" title="${esc(a.name)} · ${clock(forecast,a.start)}–${clock(forecast,a.start+a.duration)} · ${detail}"><strong>${esc(a.name)||'새 활동'}</strong><small>${detail}</small></div>`;
        }).join('');
      }
      return `<div class="schedule-row ${isCandidate?'candidate':''}"><div class="schedule-label">${label}<small>${isCandidate?'평균 농도×시간 최소화':'입력한 일정'}</small></div><div class="schedule-track">${content}</div></div>`;
    };
    let arrows='';
    if(valid&&candidate)arrows=candidate.filter(a=>byId.get(a.id)?.start!==a.start).map(a=>{
      const before=byId.get(a.id);if(!before)return '';
      const from=(before.start+a.duration/2)*100,to=(a.start+a.duration/2)*100;
      return `<path d="M${from},2 C${from},24 ${to},24 ${to},44" fill="none" stroke="#00a574" stroke-width="1.4" vector-effect="non-scaling-stroke" marker-end="url(#move-arrow)"/>`;
    }).join('');
    $('plan-timeline').innerHTML=row('지금 일정',original)+`<div class="movement-arrows" aria-hidden="true"><svg viewBox="0 0 1200 48" preserveAspectRatio="none"><defs><marker id="move-arrow" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7" fill="none" stroke="#00a574"/></marker></defs>${arrows}</svg></div>`+row('AirSwap',candidate,true);
  }
  function downloadPlan(){
    if(!selectedResult)return;
    if(isLive()&&(!fresh(payload)||selectedResult.original.some(a=>a.start<earliest())||selectedResult.candidate.some(a=>a.start<earliest()))){invalidate();error($('plan-error'),'이미 경과한 일정이 있습니다. 다시 비교해 주세요.');return;}
    const {original,candidate,metrics,mode}=selectedResult;
    const format=arr=>sorted(arr).map(a=>({...a,start_time:timeAt(forecast,a.start).toISOString(),end_time:timeAt(forecast,a.start+a.duration).toISOString(),start_kst:clock(forecast,a.start),end_kst:clock(forecast,a.start+a.duration),duration_min:a.duration*30}));
    const obj={mode:payload.mode,forecast_id:forecast.id,station:forecast.station_name,as_of:forecast.as_of,model_version:payload.model_version,criterion:mode,original:format(original),candidate:format(candidate),metrics};
    const url=URL.createObjectURL(new Blob([JSON.stringify(obj,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=`airswap-${forecast.id}.json`;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  function runComparison(reportError=true){
    if(!forecast)return;
    if(isLive()&&(!fresh(payload)||earliest()>=12)){expireLive();return;}
    error($('plan-error'),'');
    try{
      if(!plan.length){emptyComparison('비교할 활동이 없습니다.');return;}
      const original=plan.map(a=>({...a}));const opt=P.optimize(original,forecast,'mean',earliest()),m=P.compare(original,opt.candidate,forecast,earliest());
      const meaningful=opt.originalScore-opt.candidateScore>1e-8;
      const changed=opt.candidate.filter(a=>original.find(b=>b.id===a.id).start!==a.start);
      const story=changed.length?changed.map(a=>`<strong>${esc(a.name)}</strong>을 ${clock(forecast,original.find(b=>b.id===a.id).start)}에서 <strong>${clock(forecast,a.start)}</strong>로 옮겨요.`).join(' '):!m.outdoorHours?'실외 활동이 없어 계산할 농도·시간 지표가 없어요.':'주어진 제약 안에서는 현재 일정을 유지하는 것이 좋아요.';
      const conclusion=meaningful&&m.reductionPct!==null?`예상 농도·시간 지표가 <strong>${val(m.reductionPct)}% 낮아져요.</strong>`:'현재 일정과 비교안의 예상 지표가 같아요.';
      $('comparison-body').innerHTML=`<p class="result-story">${story}</p><div class="result-score"><span class="before" aria-label="기존 지표">${val(m.before,2)}</span><span class="arrow" aria-label="에서">→</span><strong class="after" aria-label="비교안 지표">${val(m.after,2)}</strong><span class="unit">μg·h/m³</span></div><p class="result-conclusion">${conclusion}</p><dl class="result-metrics"><div><dt>예측 시나리오상 개선 비율</dt><dd>${pct(m.improvementProbability)}</dd></div><div><dt>예상 감소량의 90% 범위</dt><dd>${val(m.lower90,2)} ~ ${val(m.upper90,2)} <small>μg·h/m³</small></dd></div><div><dt>바뀌는 활동 / 총 시작 시각 이동</dt><dd>${opt.changed}개 / ${opt.movementMinutes}분</dd></div></dl><p class="result-caution">${forecast.scenarios.length}개 농도 예측 시나리오에 가중치를 반영한 비율이에요. 감소량이 양수면 비교안의 지표가 더 낮다는 뜻이에요.${m.lower90<0?' 감소량이 음수면 일정을 바꾼 후 지표가 오히려 높아질 수 있어요.':''}</p><div class="comparison-actions">${meaningful?'<button type="button" class="apply-button" id="apply-plan">이 일정으로 적용</button>':''}<button type="button" class="text-button download-button" id="download-plan">비교 결과 저장 (.json)</button></div>`;
      renderTimeline(opt.candidate,original);
      selectedResult={original,candidate:opt.candidate,metrics:m,mode:opt.mode};
      $('download-plan').addEventListener('click',downloadPlan);
      $('apply-plan')?.addEventListener('click',()=>{if(isLive()&&(!fresh(payload)||opt.candidate.some(a=>a.start<earliest()))){invalidate();error($('plan-error'),'이미 경과한 일정이 있습니다. 다시 비교해 주세요.');return;}plan=opt.candidate.map(a=>({...a}));renderActivities();runComparison();});
    }catch(e){emptyComparison('시간과 제약을 확인한 뒤 다시 비교해 주세요.');if(reportError)error($('plan-error'),e.message||'일정 계산에 실패했습니다.');}
  }
  function unavailable(){
    const name=STATIONS.get($('station').value)||'선택한';
    $('mode-name').textContent='자료 대기';
    $('mode-description').textContent=`${name} 관측소의 예측을 기다리고 있습니다`;
    $('data-status').classList.remove('is-live');
    $('forecast-content').hidden=true;$('workspace').hidden=true;$('plan-timeline').hidden=true;
    $('station').disabled=false;$('date').disabled=true;
    $('date').replaceChildren(option('','자료 대기'));
    error($('load-error'),`${name} 관측소의 최신 예측과 이 브라우저에 저장된 이전 예측이 없습니다. 다른 관측소를 선택하거나 다음 갱신을 기다려 주세요.`);
    selectedResult=null;
    $('forecast-chart').replaceChildren();$('hour-values').replaceChildren();$('plan-timeline').replaceChildren();
    $('comparison-body').replaceChildren();$('surge-prob').textContent='–';
  }
  function updateAvailability(){
    if(!payload||!forecast)return;
    const usable=fresh(payload)&&earliest()<12,current=recent(payload)&&inLatest(payload);
    $('forecast-content').hidden=false;
    $('workspace').hidden=!usable;
    $('plan-timeline').hidden=!usable;
    $('station').disabled=false;$('date').disabled=false;
    $('data-status').classList.toggle('is-live',current);
    $('mode-name').textContent=current?'최신 관측 기반':!fresh(payload)?'예측 기간 종료':!inLatest(payload)?'마지막 예측':'갱신 지연';
    $('mode-description').textContent=usable?(current?'실험 예측 · 정기 갱신 시도':'마지막 예측의 남은 미래 구간 사용'):'마지막 예측 보기 · 일정 비교 중지';
    $('forecast-title').textContent=fresh(payload)?'PM2.5 예측':'마지막 PM2.5 예측 (과거 자료)';
    const stamp=`${fullTime(payload.as_of)} KST 기준 · 생성 ${fullTime(payload.generated_at)} KST`;
    error($('load-error'),!usable?`${stamp}. ${fresh(payload)?'비교할 수 있는 미래 30분 구간이 없습니다.':'예측 범위가 종료되었습니다.'} 마지막 그래프를 과거 자료로 표시하며 새 예측을 기다립니다.`:!current?`${stamp}. 새 예측 갱신이 지연되어 ${clock(forecast,earliest())}–${clock(forecast,12)}의 남은 구간만 비교합니다.`:'');
    $('forecast-note').textContent=`${stamp}. ${usable?'현재 시각 이후의 30분 단위 일정만 비교합니다.':'현재 시각의 예측이나 관측 결과가 아닌 과거 예측입니다.'} 공식 대기질 예보가 아닙니다.`;
    if(!usable)selectedResult=null;
  }
  function expireLive(){
    if(payload&&forecast){drawForecast();updateAvailability();}
    else unavailable();
  }
  function cacheForecast(){
    try{
      const text=JSON.stringify({schema_version:1,entries:Array.from(stationPayloads.values())});
      if(text.length<=3000000)localStorage.setItem(STATION_CACHE_KEY,text);
      if(livePayload)localStorage.setItem(CACHE_KEY,JSON.stringify(livePayload));
    }catch{}
  }
  function restoreForecast(){
    for(const key of [CACHE_KEY,STATION_CACHE_KEY]){
      try{
        const text=localStorage.getItem(key);if(!text)continue;
        if(text.length>3000000)throw new Error('cache too large');
        const data=JSON.parse(text);
        if(key===CACHE_KEY){
          validatePayload(data);if(!validTimes(data))throw new Error('invalid timestamps');
          livePayload=data;rememberStations(data);
        }else{
          if(data.schema_version!==1||!Array.isArray(data.entries)||data.entries.length>STATIONS.size)throw new Error('invalid cache');
          for(const entry of data.entries){
            try{validatePayload(entry);if(validTimes(entry)&&entry.forecasts.length===1)rememberStations(entry);}catch{}
          }
        }
      }catch{try{localStorage.removeItem(key);}catch{}}
    }
    selectLive();
    if(stationPayloads.size)$('live-message').textContent='이 브라우저에 저장된 마지막 예측입니다. 서버의 새 자료를 확인하고 있습니다.';
  }
  function selectLive(){
    stationOptions();plan=[];selectedResult=null;
    dates();
    if(forecast)emptyComparison('현재 시각 이후의 활동을 추가하여 비교하세요.');
  }
  async function refreshLive(trigger='manual'){
    if(liveBusy)return;liveBusy=true;$('refresh-live').disabled=true;
    try{
      const ctl=new AbortController(),timer=setTimeout(()=>ctl.abort(),6000);
      try{
        const r=await fetch('live.json?t='+Date.now(),{cache:'no-store',signal:ctl.signal});
        if(!r.ok)throw new Error('unavailable');
        const data=await r.json();validatePayload(data);
        if(!validTimes(data))throw new Error('invalid timestamps');
        if(livePayload&&Date.parse(data.as_of)<Date.parse(livePayload.as_of))throw new Error('older snapshot');
        livePayload=data;rememberStations(data);cacheForecast();
      }finally{clearTimeout(timer);}
      $('live-message').textContent=`마지막 수신 예측 기준 ${fullTime(livePayload.as_of)} KST · 전체 8개 중 이번 예측 ${livePayload.forecasts.filter(f=>STATIONS.has(f.station_id)).length}개`;
      const selected=stationPayloads.get($('station').value)||null;
      stationOptions();
      if(!sameSnapshot(selected,payload)){
        if(!plan.length||!fresh(payload)||earliest()>=12||(trigger==='manual'&&window.confirm('새 예측이 있습니다. 현재 입력을 초기화하고 전환할까요?')))selectLive();
        else $('live-message').textContent+=' · 새 예측이 있습니다. 최신 자료 확인을 눌러 전환할 수 있습니다.';
      }
      if(!payload)unavailable();
      updateAvailability();
    }catch(e){
      $('live-message').textContent=payload?'새 자료 수신에 실패했습니다. 마지막 예측과 기준 시각을 유지합니다.':'예측을 불러오지 못했고 저장된 자료도 없습니다. 잠시 후 다시 확인하세요.';
      if(payload)updateAvailability();else unavailable();
    }finally{liveBusy=false;$('refresh-live').disabled=false;}
  }
  try{
    if(!P)throw new Error('일정 비교 기능을 불러오지 못했습니다. 페이지를 새로고침하세요.');
    $('station').addEventListener('change',()=>{plan=[];dates();});
    $('date').addEventListener('change',chooseForecast);
    $('refresh-live').addEventListener('click',()=>refreshLive('manual'));
    $('reset-plan').addEventListener('click',()=>{plan=defaultPlan();renderActivities();invalidate();});
    $('clear-plan').addEventListener('click',()=>{plan=[];renderActivities();invalidate();});
    $('add-activity').addEventListener('click',addActivity);
    $('compare-plan').addEventListener('click',()=>runComparison());
    restoreForecast();refreshLive('initial');
    setInterval(()=>{if(!document.hidden)refreshLive('poll');},300000);
    let prevSlot=earliest();setInterval(()=>{stationOptions();if(isLive()&&forecast){updateAvailability();if(!fresh(payload)||earliest()>=12){expireLive();return;}const slot=earliest();if(slot!==prevSlot){prevSlot=slot;drawForecast();renderActivities();if(plan.some(a=>a.start<slot)||selectedResult?.candidate.some(a=>a.start<slot)){invalidate();error($('plan-error'),'일부 활동 시작 시각이 지났습니다. 다시 설정하세요.');}}}},15000);
  }catch(e){error($('load-error'),e.message||'예측 자료를 불러오지 못했습니다.');$('forecast-content').hidden=true;$('workspace').hidden=true;}
})();


