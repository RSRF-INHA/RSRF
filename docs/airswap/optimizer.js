(function(root,factory){
  const api=factory();
  if(typeof module==='object'&&module.exports)module.exports=api;else root.AirSwapPlanner=api;
})(typeof globalThis!=='undefined'?globalThis:this,function(){
  'use strict';
  const SLOTS=12,MAX_ACTIVITIES=8,EPS=1e-9;
  function validate(plan,earliest=0){
    if(!Number.isInteger(earliest)||earliest<0||earliest>SLOTS)throw new Error('Invalid planning window');
    if(!Array.isArray(plan)||plan.length>MAX_ACTIVITIES)throw new Error('활동은 최대 8개까지 입력할 수 있습니다.');
    const occupied=new Set(),ids=new Set();
    for(const a of plan){
      if(!a||typeof a.id!=='string'||ids.has(a.id)||typeof a.name!=='string'||!a.name.trim()||a.name.length>60)throw new Error('활동 이름 또는 ID가 올바르지 않습니다.');
      ids.add(a.id);
      if(!Number.isInteger(a.start)||!Number.isInteger(a.duration)||a.start<earliest||a.duration<1||a.start+a.duration>SLOTS)throw new Error(`${a.name}: 예측 범위 안에서 시간을 선택하세요.`);
      if(typeof a.outdoor!=='boolean'||typeof a.fixed!=='boolean'||!Number.isInteger(a.maxShift)||a.maxShift<0||a.maxShift>SLOTS)throw new Error(`${a.name}: 활동 제약이 올바르지 않습니다.`);
      for(let t=a.start;t<a.start+a.duration;t++){if(occupied.has(t))throw new Error(`${a.name}: 다른 활동과 시간이 겹칩니다.`);occupied.add(t);}
    }
    return true;
  }
  function checkForecast(f){
    if(!f||!Array.isArray(f.scenarios)||f.scenarios.length!==256||!Array.isArray(f.weights)||f.weights.length!==256)throw new Error('예측 경로가 누락되었습니다.');
    const vector=x=>Array.isArray(x)&&x.length===6&&x.every(v=>Number.isFinite(v)&&v>=0);
    if(![f.mean,f.lower90,f.upper90].every(vector)||!f.scenarios.every(vector)||!f.weights.every(w=>Number.isFinite(w)&&w>=0))throw new Error('예측 자료 형식이 올바르지 않습니다.');
    const sum=f.weights.reduce((a,b)=>a+b,0);
    if(Math.abs(sum-1)>1e-8||!f.lower90.every((v,i)=>v<=f.upper90[i]))throw new Error('예측 확률 또는 구간이 올바르지 않습니다.');
    for(let h=0;h<6;h++)if(Math.abs(f.scenarios.reduce((s,r,k)=>s+r[h]*f.weights[k],0)-f.mean[h])>1e-7)throw new Error('예측 경로와 평균이 일치하지 않습니다.');
  }
  function overlap(plan){
    const h=Array(6).fill(0);
    for(const a of plan)if(a.outdoor)for(let t=a.start;t<a.start+a.duration;t++)h[Math.floor(t/2)]+=.5;
    return h;
  }
  const dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0);
  function optimize(plan,f,mode='mean',earliest=0){
    validate(plan,earliest);checkForecast(f);
    if(mode!=='mean'&&mode!=='upper')throw new Error('Unknown criterion');
    const v=mode==='upper'?f.upper90:f.mean;
    const n=plan.length,full=(1<<n)-1;
    const dp=Array.from({length:SLOTS+1},()=>Array(1<<n).fill(null));
    dp[earliest][0]={cost:0,move:0,changed:0,starts:Array(n).fill(-1)};
    const put=(t,mask,x)=>{const old=dp[t][mask];if(!old||x.cost<old.cost-EPS||Math.abs(x.cost-old.cost)<=EPS&&(x.move<old.move||x.move===old.move&&x.changed<old.changed))dp[t][mask]=x;};
    const pre=[0];for(let t=0;t<SLOTS;t++)pre.push(pre[t]+v[Math.floor(t/2)]*.5);
    for(let t=0;t<=SLOTS;t++)for(let mask=0;mask<=full;mask++){
      const d=dp[t][mask];if(!d)continue;
      if(t<SLOTS)put(t+1,mask,d);
      for(let i=0;i<n;i++){
        if(mask&(1<<i))continue;
        const a=plan[i],end=t+a.duration,shift=Math.abs(t-a.start);
        if(end>SLOTS||(a.fixed?shift!==0:shift>a.maxShift))continue;
        const starts=d.starts.slice();starts[i]=t;
        put(end,mask|(1<<i),{cost:d.cost+(a.outdoor?pre[end]-pre[t]:0),move:d.move+shift,changed:d.changed+(shift?1:0),starts});
      }
    }
    const best=dp[SLOTS][full];if(!best)throw new Error('제약을 만족하는 일정이 없습니다.');
    const candidate=plan.map((a,i)=>({...a,start:best.starts[i]}));validate(candidate,earliest);
    const originalScore=dot(overlap(plan),v),candidateScore=dot(overlap(candidate),v);
    return {candidate,mode,originalScore,candidateScore,movementMinutes:best.move*30,changed:best.changed};
  }
  function weightedQuantile(values,weights,q){
    const rows=values.map((v,i)=>[v,weights[i]]).sort((a,b)=>a[0]-b[0]);let cum=0;
    for(const [v,w] of rows){cum+=w;if(cum>=q)return v;}return rows.at(-1)[0];
  }
  function compare(original,candidate,f,earliest=0){
    validate(original,earliest);validate(candidate,earliest);checkForecast(f);
    if(original.length!==candidate.length)throw new Error('활동 수가 변경되었습니다.');
    const byId=new Map(candidate.map(a=>[a.id,a]));
    for(const a of original){const b=byId.get(a.id);if(!b||a.name!==b.name||a.duration!==b.duration||a.outdoor!==b.outdoor||a.fixed!==b.fixed||a.maxShift!==b.maxShift||Math.abs(a.start-b.start)>(a.fixed?0:a.maxShift))throw new Error('활동 제약 위반');}
    const h0=overlap(original),h1=overlap(candidate),before=dot(h0,f.mean),after=dot(h1,f.mean);
    const delta=f.scenarios.map(r=>dot(h0,r)-dot(h1,r));
    const benefit=f.weights.reduce((s,w,i)=>s+(delta[i]>EPS?w:0),0);
    return {before,after,reduction:before-after,reductionPct:before>EPS?(before-after)/before*100:null,improvementProbability:Math.max(0,Math.min(1,benefit)),lower90:weightedQuantile(delta,f.weights,.05),upper90:weightedQuantile(delta,f.weights,.95),outdoorHours:h0.reduce((s,x)=>s+x,0)};
  }
  return {SLOTS,MAX_ACTIVITIES,validate,checkForecast,overlap,optimize,compare,weightedQuantile};
});
