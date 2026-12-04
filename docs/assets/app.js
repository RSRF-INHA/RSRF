(() => {
  'use strict';
  const {anchor} = window.RSRF_RESULTS;
  const project = window.RSRF_PROJECT || {};
  const $ = id => document.getElementById(id);
  const colors = ['#919191','#b8b8b8','#b8b8b8','#244d8b'];
  const escape = v => String(v).replace(/[&<>"']/g, s=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));
  const signed = (v,d=2) => `${v>0?'+':v<0?'−':''}${Math.abs(v).toFixed(d)}`;
  const text = (x,y,s,attrs='') => `<text x="${x}" y="${y}" ${attrs}>${escape(s)}</text>`;
  const line = (x,y,a,b,attrs='') => `<line x1="${x}" y1="${y}" x2="${a}" y2="${b}" ${attrs}/>`;
  const svg = (el,w,h,content,title) => {el.innerHTML=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${escape(title)}"><title>${escape(title)}</title>${content}</svg>`;};
  const width = el => Math.max(250,Math.round(el.clientWidth||el.parentElement.clientWidth||700));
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

  if ($('anchor-chart')) {
    for(const id of ['gap','trend']) {
      $(id).addEventListener('input',renderAnchor);
      $(id).addEventListener('change',renderAnchor);
    }
    $('reset').addEventListener('click', () => {$('gap').value='15'; $('trend').value='6'; renderAnchor();});
    renderAnchor();
  }
  if ($('prob')) { $('prob').addEventListener('input',renderMass); renderMass(); }
  let timer;
  window.addEventListener('resize',()=>{clearTimeout(timer);timer=setTimeout(()=>{

    if ($('anchor-chart')) renderAnchor();

  },100);});
})();
