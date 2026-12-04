(() => {
  'use strict';
  const project = window.RSRF_PROJECT || {};
  const $ = id => document.getElementById(id);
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
})();
