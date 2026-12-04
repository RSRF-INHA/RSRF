(() => {
  'use strict';
  const $=id=>document.getElementById(id), P=window.AirSwapPlanner;
  const replayPayload=window.AIRSWAP_REPLAY;
  let payload=replayPayload,livePayload=null,liveBusy=false;
  const isLive=()=>payload?.mode==='observational_nowcast';
  const earliest=()=>isLive()&&forecast?Math.max(0,Math.min(12,Math.ceil((Date.now()-Date.parse(forecast.as_of))/1800000))):0;
  const fresh=p=>p&&Number.isFinite(Date.parse(p.as_of))&&Date.parse(p.as_of)<=Date.now()&&Date.now()-Date.parse(p.as_of)<=120*60000&&Date.parse(p.generated_at)>=Date.parse(p.as_of)&&Date.parse(p.generated_at)<=Date.now()+60000;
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
  const defaultPlan=()=>{const e=earliest();if(!isLive())return [newActivity('과제',0,2,false),newActivity('팀 미팅',4,2,false,true,0),newActivity('야외 러닝',8,2,true),newActivity('독서',10,2,false)];if(12-e<2)return [];return [newActivity('과제',e,1,false),newActivity('야외 러닝',Math.max(e+1,10),Math.min(2,12-Math.max(e+1,10)),true)];};
  function error(el,message){el.hidden=!message;el.textContent=message||'';}
  function emptyComparison(message='활동을 입력하고 일정 비교하기를 누르면 제약을 만족하는 변경안을 찾습니다.'){
    selectedResult=null;
    $('comparison-body').innerHTML=`<div class="empty-state"><span class="swap-symbol" aria-hidden="true">⇄</span><h3>일정을 비교해 보세요.</h3><p>${esc(message)}</p></div>`;
  }
  function invalidate(){error($('plan-error'),'');emptyComparison('일정 또는 비교 기준이 변경되었습니다. 다시 비교해 보세요.');}
  function validatePayload(data){
    if(!P||!data||data.schema_version!==1||!['historical_replay','observational_nowcast'].includes(data.mode)||data.horizon_hours!==6||!Array.isArray(data.forecasts)||!data.forecasts.length||data.model_version!==replayPayload.model_version||data.surge_threshold!==9)throw new Error('사용할 수 있는 과거 예측 자료가 없습니다.');
    const ids=new Set();
    for(const f of data.forecasts){if(typeof f.id!=='string'||ids.has(f.id)||!Number.isFinite(Date.parse(f.as_of))||typeof f.station_id!=='string'||typeof f.station_name!=='string'||!Number.isFinite(f.surge_probability)||f.surge_probability<0||f.surge_probability>1)throw new Error('예측 자료가 올바르지 않습니다.');ids.add(f.id);P.checkForecast(f);if(data.mode==='observational_nowcast'&&f.as_of!==data.as_of)throw new Error('예측 기준 시각이 일치하지 않습니다.');}
  }
  function dates(preferred){
    const rows=payload.forecasts.filter(f=>f.station_id===$('station').value).sort((a,b)=>a.as_of.localeCompare(b.as_of));
    $('date').replaceChildren(...rows.map(f=>option(f.id,fullTime(f.as_of))));
    const same=rows.find(f=>f.as_of===preferred);
    if(same)$('date').value=same.id;
    chooseForecast();
  }
  function chooseForecast(){
    const previous=forecast;
    forecast=payload.forecasts.find(f=>f.id===$('date').value)||null;
    if(!forecast){error($('load-error'),'해당 시점의 유효한 예측이 없습니다.');$('forecast-content').hidden=true;$('workspace').hidden=true;return;}
    P.checkForecast(forecast);if(isLive()&&!fresh(payload)){expireLive();return;}if(isLive()&&previous?.as_of!==forecast.as_of)plan=[];error($('load-error'),'');$('forecast-content').hidden=false;$('workspace').hidden=false;
    $('forecast-caption').textContent=`${forecast.station_name} 관측소 · ${fullTime(forecast.as_of)} 기준`;
    $('forecast-window').textContent=`${clock(forecast,0)}–${clock(forecast,12)} (KST)`;
    $('forecast-note').textContent=isLive()?`최신 관측 기반 실험 예측 · 생성 ${fullTime(payload.generated_at)} KST. 현재 시각 이후의 30분 단위 일정만 비교할 수 있습니다. 시간별 5–95% 가중 분위수이며 공식 대기질 예보가 아닙니다.`:'과거 자료 재현 · 실시간 예보가 아닙니다. 시간별 5–95% 가중 분위수이며, 여섯 시간 전체를 동시에 90% 보장하는 구간은 아닙니다.';
    $('surge-prob').textContent=val(forecast.surge_probability*100,1);
    const first=Math.min(5,Math.floor(earliest()/2));
    const low=first+forecast.mean.slice(first).indexOf(Math.min(...forecast.mean.slice(first)));
    $('low-window').textContent=`${clock(forecast,Math.max(earliest(),2*low))}–${clock(forecast,2*low+2)}`;
    $('low-value').textContent=`${val(forecast.mean[low])} μg/m³ · 시간 구간 근사`;
    $('fallback').hidden=forecast.reweight_supported;
    drawForecast();renderActivities();invalidate();runComparison(false);
  }
  function drawForecast(){
    const f=forecast;const w=700,h=244,L=42,R=20,T=10,B=34,pw=w-L-R,ph=h-T-B;
    const top=Math.max(5,...f.upper90,...f.mean),step=top>40?10:top>20?5:top>10?5:2;
    const max=Math.ceil(top/step)*step,x=i=>L+pw*i/5,y=v=>T+(1-v/max)*ph;
    let svg=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(f.station_name)} 관측소 시간별 평균과 90% 예측구간">`;
    for(let k=0;k<=max;k+=step){const yy=y(k);svg+=`<line x1="${L}" y1="${yy}" x2="${w-R}" y2="${yy}" stroke="#e1e7de"/><text x="${L-8}" y="${yy+4}" text-anchor="end" font-size="11" fill="#65756b">${k}</text>`;}
    const upper=f.upper90.map((v,i)=>`${x(i)},${y(v)}`),lower=f.lower90.map((v,i)=>`${x(i)},${y(v)}`).reverse();
    svg+=`<polygon points="${upper.concat(lower).join(' ')}" fill="#dceadb" fill-opacity=".9"/><polyline points="${f.mean.map((v,i)=>`${x(i)},${y(v)}`).join(' ')}" fill="none" stroke="#305d49" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>`;
    for(let i=0;i<6;i++)svg+=`<circle cx="${x(i)}" cy="${y(f.mean[i])}" r="4" fill="#305d49"><title>${clock(f,2*(i+1))}: ${val(f.mean[i],2)} μg/m³ (${val(f.lower90[i],2)}–${val(f.upper90[i],2)})</title></circle><text x="${x(i)}" y="${h-12}" font-size="11" fill="#65756b" text-anchor="middle">${clock(f,2*(i+1))}</text>`;
    $('forecast-chart').innerHTML=svg+'</svg>';
    $('hour-values').innerHTML=f.mean.map((m,i)=>`<div><span>+${i+1}h</span><strong>${val(m)}</strong><span>${val(f.lower90[i])}–${val(f.upper90[i])}</span></div>`).join('');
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
      for(let j=0;j<=12;j++)shift.add(option(j,j===0?'이동 없음':`±${displayDuration(j)}`));
      start.value=String(a.start);duration.value=String(a.duration);shift.value=String(a.maxShift);shift.disabled=a.fixed;
      const update=()=>{a.name=name.value;a.start=Number(start.value);a.duration=Number(duration.value);a.outdoor=type.value==='outdoor';a.fixed=fixed.checked;a.maxShift=Number(shift.value);shift.disabled=a.fixed;invalidate();};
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
  function timelineRow(label,arr,original){
    const byId=new Map(original.map(a=>[a.id,a]));
    return `<div class="timeline-row"><div class="row-label" style="grid-column:1;grid-row:1">${esc(label)}</div>${Array.from({length:12},(_,i)=>`<div class="slot-bg" style="grid-column:${i+2}" aria-hidden="true"></div>`).join('')}${sorted(arr).map(a=>{
      const moved=byId.get(a.id).start!==a.start;return `<div class="activity-block ${a.outdoor?'outdoor':''} ${moved?'moved':''}" style="grid-column:${a.start+2}/span ${a.duration}" title="${esc(a.name)} ${clock(forecast,a.start)}–${clock(forecast,a.start+a.duration)} ${a.fixed?'고정':''}"><strong>${a.fixed?'◆ ':''}${esc(a.name)}</strong><small>${clock(forecast,a.start)}–${clock(forecast,a.start+a.duration)}</small></div>`;}).join('')}</div>`;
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
    if(isLive()&&!fresh(payload)){expireLive();return;}
    error($('plan-error'),'');
    try{
      if(!plan.length){emptyComparison('비교할 활동이 없습니다.');return;}
      const original=plan.map(a=>({...a}));const opt=P.optimize(original,forecast,$('criterion').value,earliest()),m=P.compare(original,opt.candidate,forecast,earliest());
      const meaningful=opt.originalScore-opt.candidateScore>1e-8;
      const header=!m.outdoorHours?'실외 활동이 없습니다.':!meaningful?'현재 일정에서 변경 이점이 없습니다.':opt.mode==='upper'?'보수적 점수가 더 낮은 일정입니다.':'예상 농도·시간 지표가 더 낮은 일정입니다.';
      const subtitle=!meaningful?'원래 일정을 유지합니다.':`${opt.changed}개 활동 변경 · 총 시작 시각 이동 ${opt.movementMinutes}분`;
      const changed=opt.candidate.filter(a=>original.find(b=>b.id===a.id).start!==a.start);
      const delta=m.reductionPct===null?'–':`${m.reductionPct>=0?'−':'+'}${val(Math.abs(m.reductionPct))}%`;
      const bars=`<div class="timeline-scroll"><div class="timeline"><div class="timeline-times"><span></span>${Array.from({length:6},(_,i)=>`<span style="grid-column:${2*i+2}/span 2">${clock(forecast,2*i)}</span>`).join('')}</div>${timelineRow('기존 일정',original,original)}${timelineRow('AirSwap',opt.candidate,original)}</div></div>`;
      $('comparison-body').innerHTML=`${bars}<div class="verdict"><div><h3>${esc(header)}</h3><p>${esc(subtitle)}</p></div><div class="big-delta">${delta}</div></div><div class="metrics"><div class="metric"><span>예상 지표 · 기존</span><strong>${val(m.before,2)}</strong><small>μg·h/m³</small></div><div class="metric"><span>예상 지표 · 비교안</span><strong>${val(m.after,2)}</strong><small>μg·h/m³</small></div><div class="metric"><span>개선 경로 비율</span><strong>${pct(m.improvementProbability)}</strong><small>256개 가중 예측 경로</small></div></div><p class="caption">예상 감소량의 90% 범위: ${val(m.lower90,2)} ~ ${val(m.upper90,2)} μg·h/m³${m.lower90<0?' (증가하는 경로도 포함)':''}. 양수는 비교안의 지표가 낮다는 뜻입니다.</p>${opt.mode==='upper'?`<p class="caption">시간별 상한 합산 점수: ${val(opt.originalScore,2)} → ${val(opt.candidateScore,2)} μg·h/m³. 전체 일정의 95% 분위수와는 다릅니다.</p>`:''}${changed.length?`<div class="changes"><h3>변경된 활동</h3>${changed.map(a=>`<div class="change-row"><span>${esc(a.name)}</span><span>${clock(forecast,original.find(b=>b.id===a.id).start)} → ${clock(forecast,a.start)}</span></div>`).join('')}</div>`:''}<div class="comparison-actions"><button type="button" class="secondary" id="download-plan">비교 결과 저장 (.json)</button>${meaningful?'<button type="button" class="secondary" id="apply-plan">비교안 적용</button>':''}</div>`;
      selectedResult={original,candidate:opt.candidate,metrics:m,mode:opt.mode};
      $('download-plan').addEventListener('click',downloadPlan);
      $('apply-plan')?.addEventListener('click',()=>{if(isLive()&&(!fresh(payload)||opt.candidate.some(a=>a.start<earliest()))){invalidate();error($('plan-error'),'이미 경과한 일정이 있습니다. 다시 비교해 주세요.');return;}plan=opt.candidate.map(a=>({...a}));renderActivities();runComparison();});
    }catch(e){emptyComparison('시간과 제약을 확인한 뒤 다시 비교해 주세요.');if(reportError)error($('plan-error'),e.message||'일정 계산에 실패했습니다.');}
  }
  function expireLive(){
    $('mode-name').textContent='최신 자료 지연';$('mode-description').textContent='예측 기준 시각으로부터 2시간 경과';
    $('data-status').classList.remove('is-live');$('forecast-content').hidden=true;$('workspace').hidden=true;
    error($('load-error'),'최신 예측의 유효 시간이 지났습니다. 최신 자료를 다시 확인하거나 과거 재현으로 전환하세요.');
    $('source-mode').querySelector('[value="live"]').disabled=true;selectedResult=null;
  }
  function selectSource(mode){
    if(mode==='live'&&!fresh(livePayload)){expireLive();return;}
    const oldStation=$('station').value;
    payload=mode==='live'?livePayload:replayPayload;validatePayload(payload);forecast=null;plan=[];selectedResult=null;
    $('source-mode').value=mode;$('mode-name').textContent=isLive()?'최신 관측 기반':'과거 데이터 재현';
    $('mode-description').textContent=isLive()?'실험 예측 · 시간별 갱신':'실시간 예보가 아닙니다';$('data-status').classList.toggle('is-live',isLive());
    const stations=new Map(payload.forecasts.map(f=>[f.station_id,f.station_name]));$('station').replaceChildren(...Array.from(stations,([id,name])=>option(id,name)));
    $('station').value=stations.has(oldStation)?oldStation:stations.has('823705')?'823705':stations.keys().next().value;
    if(!isLive())plan=defaultPlan();dates(isLive()?payload.as_of:'2025-07-15T09:00:00+09:00');
    $('reset-plan').textContent='예시 일정';
    if(isLive())emptyComparison('현재 시각 이후의 활동을 추가하여 비교하세요.');
  }
  async function refreshLive(trigger='manual',canAuto=()=>false){
    if(liveBusy)return;liveBusy=true;$('refresh-live').disabled=true;
    try{
      if(location.protocol==='file:')throw new Error('file preview');
      const ctl=new AbortController(),timer=setTimeout(()=>ctl.abort(),6000);let r;
      try{r=await fetch('live.json?t='+Date.now(),{cache:'no-store',signal:ctl.signal});if(!r.ok)throw new Error('unavailable');const data=await r.json();validatePayload(data);if(data.mode!=='observational_nowcast'||!fresh(data))throw new Error('stale');livePayload=data;}finally{clearTimeout(timer);}
      $('source-mode').querySelector('[value="live"]').disabled=false;
      $('live-message').textContent=`최신 관측 기준 ${fullTime(livePayload.as_of)} KST · ${livePayload.forecasts.length}개 관측소`;
      const auto=trigger==='initial'&&canAuto();
      if(auto)selectSource('live');
      else if(!isLive()){
        if(trigger==='manual'&&(!plan.length||window.confirm('최신 예측으로 전환하면 기존 일정 입력이 초기화됩니다. 전환할까요?')))selectSource('live');
      }else if(livePayload.as_of!==payload.as_of){
        if(!plan.length||(trigger==='manual'&&window.confirm('새 예측이 있습니다. 현재 입력을 초기화하고 전환할까요?')))selectSource('live');
        else $('live-message').textContent+=' · 새 예측이 있습니다. 최신 자료 확인을 눌러 전환할 수 있습니다.';
      }else if(!fresh(payload))selectSource('live');
    }catch(e){
      $('live-message').textContent=fresh(livePayload)?'최신 자료 갱신을 확인하지 못했습니다. 마지막 유효 예측은 계속 사용할 수 있습니다.':'현재 사용할 수 있는 최신 예측이 없습니다. 과거 데이터 재현을 이용할 수 있습니다.';
      if(!fresh(livePayload))$('source-mode').querySelector('[value="live"]').disabled=true;
      if(isLive()&&!fresh(payload))expireLive();
    }finally{liveBusy=false;$('refresh-live').disabled=false;}
  }
  try{
    validatePayload(replayPayload);
    $('station').addEventListener('change',()=>dates(forecast?.as_of));
    $('date').addEventListener('change',chooseForecast);
    $('source-mode').addEventListener('change',()=>{
      const mode=$('source-mode').value;if(plan.length&&!window.confirm('예측 자료를 변경하면 기존 일정 입력이 초기화됩니다. 전환할까요?')){$('source-mode').value=isLive()?'live':'replay';return;}selectSource(mode);
    });
    $('refresh-live').addEventListener('click',()=>refreshLive('manual'));
    $('reset-plan').addEventListener('click',()=>{plan=defaultPlan();renderActivities();invalidate();});
    $('clear-plan').addEventListener('click',()=>{plan=[];renderActivities();invalidate();});
    $('add-activity').addEventListener('click',addActivity);
    $('compare-plan').addEventListener('click',()=>runComparison());
    $('criterion').addEventListener('change',()=>{$('criterion-note').textContent=$('criterion').value==='upper'?'시간별 95% 분위수를 활동 시간에 곱해 합산합니다. 같은 점수에서는 이동 시간이 짧은 일정을 우선합니다.':'같은 점수에서는 이동 시간이 짧은 일정을 우선합니다.';invalidate();});
    selectSource('replay');
    // Do not reset a user's schedule during a background fetch. Only auto-select live
    // on initial load if no interaction has occurred.
    let interacted=false;document.addEventListener('pointerdown',()=>{interacted=true;},{once:true});document.addEventListener('keydown',()=>{interacted=true;},{once:true});
    const initialRefresh=async()=>{await refreshLive('initial',()=>!interacted);};
    initialRefresh();
    setInterval(()=>{if(!document.hidden)refreshLive('poll');},300000);
    let prevSlot=earliest();setInterval(()=>{if(isLive()){if(!fresh(payload)){expireLive();return;}const slot=earliest();if(slot!==prevSlot){prevSlot=slot;renderActivities();if(plan.some(a=>a.start<slot)||selectedResult?.candidate.some(a=>a.start<slot)){invalidate();error($('plan-error'),'일부 활동 시작 시각이 지났습니다. 다시 설정하세요.');}}}},15000);
  }catch(e){error($('load-error'),e.message||'예측 자료를 불러오지 못했습니다.');$('forecast-content').hidden=true;$('workspace').hidden=true;}
})();
