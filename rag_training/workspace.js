/* Route adapter for the existing account, library and conversation controllers. */
window.workspace=(()=>{
  const path=location.pathname, loginPage=path==='/login', home=path==='/'||loginPage;
  const cloud=mode==='supabase', libraryMode=cloud||mode==='development';
  const signed=document.body.dataset.session==='yes', auth=cloud||mode==='production';
  const detail=path.startsWith('/documents/')&&path!=='/documents/upload';
  const historyPage=path==='/chat/history', chat=!historyPage&&(path==='/chat'||path.startsWith('/chat/'));
  const $=byId, stage=$('stage'), actions=$('actions'), feedback=$('feedback'), view=$('summaryView');
  const head=document.querySelector('header .wrap'), rail=$('rail'), drawer=$('drawer');
  const mobile=matchMedia('(max-width: 900px)');
  const titles={'/dashboard':'Dashboard','/documents':'Documents','/documents/upload':'Upload documents',
    '/chat':'AI Chat','/chat/history':'Chat history','/settings':'Settings','/profile':'Profile',
    '/preferences':'Preferences','/login':'Sign in','/403':'Access denied','/admin':'Administration'};
  const title=detail?'Document details':chat?'AI Chat':titles[path];
  const privateAI=document.body.dataset.privacy==='private';
  const draft=(space=workspaceId)=>'docgems.draft.'+(accountId||mode)+'.'+space;
  const ready=d=>d.present&&d.chunks>0;
  let preferencesReady, files, loading=true, invalid=false, follow=true, started=false;
  const link=(parent,url,text,primary=false)=>{
    const a=append(parent,'a',text);a.href=url;if(primary)a.className='accent';return a;
  };
  function destination(){
    const next=new URLSearchParams(location.search).get('next')||sessionStorage.getItem('dg.return');
    sessionStorage.removeItem('dg.return');
    return /^\/(dashboard|documents(\/(upload|[a-f0-9]+))?|chat(\/(history|[a-f0-9-]+))?|profile|preferences|settings|admin)$/.test(next)?next:'/dashboard';
  }
  function failed(){
    stage.removeAttribute('aria-busy');
    feedback.textContent='Unable to load this workspace. ';
    link(feedback,path,'Retry');
    if(home){stage.hidden=false;$('heroLinks').textContent='';link($('heroLinks'),'/dashboard','Open Dashboard',true)}
  }
  function setMenu(open){
    if(mobile.matches){
      rail.hidden=!open;$('shade').hidden=!open;
      stage.inert=open;
      head.inert=open;
      $('mainContent').inert=open;
      if(open)rail.querySelector('a')?.focus();else if(drawer.getAttribute('aria-expanded')==='true')drawer.focus();
    }else{
      rail.hidden=!open;stage.inert=false;head.inert=false;$('mainContent').inert=false;$('shade').hidden=true;
      localStorage.setItem('dg.compact',String(!open));
    }
    document.body.classList.toggle('expanded',open);
    drawer.setAttribute('aria-expanded',String(open));
  }
  function navigation(me){
    head.prepend(drawer);
    const group=(name,urls)=>{
      append(rail,'small',name);
      for(const url of urls){
        const a=link(rail,url,titles[url]||'Public home');
        if(url===path||url==='/documents'&&detail||url==='/chat'&&chat)a.setAttribute('aria-current','page');
      }
    };
    group('Workspace',['/dashboard',...(libraryMode?['/documents','/documents/upload']:[]),'/chat',...(cloud?['/chat/history']:[])]);
    if(['admin','super_admin'].includes(me.role))group('Administration',['/admin']);
    group('Account',[...(cloud?['/settings',...(privateAI?['/preferences']:[]),'/profile']:[]),'/']);
    if(auth)append(rail,'button','Sign out').onclick=()=>accountMenu.signOut();
    drawer.onclick=()=>setMenu(rail.hidden);
    const dismiss=append(rail,'button','Close menu');dismiss.className='dismissDrawer';
    dismiss.onclick=()=>setMenu(false);
    rail.onkeydown=e=>{
      if(!mobile.matches||e.key!=='Tab')return;
      const first=rail.querySelector('a');
      if(e.shiftKey&&document.activeElement===first){e.preventDefault();dismiss.focus()}
      else if(!e.shiftKey&&document.activeElement===dismiss){e.preventDefault();first.focus()}
    };
    $('shade').onclick=()=>setMenu(false);
    document.addEventListener('keydown',e=>{
      if(mobile.matches&&!rail.hidden&&e.key==='Escape')setMenu(false);
    });
    const resize=()=>setMenu(!mobile.matches&&localStorage.getItem('dg.compact')!=='true');
    mobile.addEventListener('change',resize);resize();
    if(cloud)append(head,'small',workspaceName).className='spaceLabel';
  }
  function signInDialog(){
    const dialog=$('signinDialog'), controls=$('signinControls');
    const show=()=>{
      if(!dialog.open)dialog.showModal();
      (cloud?$('google'):$('username')).focus();
    };
    if(cloud){
      controls.append($('signinMessage'),$('google'));
      $('google').onclick=()=>sessionStorage.setItem('dg.return',destination());
    }else controls.append(login,statusLine);
    $('dismissLogin').onclick=()=>dialog.close();
    dialog.onclose=()=>{
      if(!cloud){login.reset();statusLine.textContent=''}
      if(loginPage||location.search.includes('signin=')){
        history.replaceState(null,'','/');
        sessionStorage.removeItem('dg.return');
        head.querySelector('a[href="/login"]')?.focus();
      }
    };
    document.addEventListener('click',e=>{
      const trigger=e.target.closest('a[href="/login"]');
      if(!trigger||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;
      e.preventDefault();show();
    });
    if(loginPage||new URLSearchParams(location.search).has('signin'))show();
  }
  async function landing(){
    const bar=$('publicLinks'), hero=$('heroLinks'), foot=$('footLinks');
    head.querySelector('.brand').after(bar);
    bar.append($('displayOpen'));
    document.addEventListener('keydown',e=>{
      if(e.key==='Escape'&&bar.classList.contains('shown')){
        bar.classList.remove('shown');drawer.setAttribute('aria-expanded','false');drawer.focus();
      }
    });
    $('processing').textContent=$('ai-label').textContent+'.';
    head.prepend(drawer);drawer.setAttribute('aria-controls','publicLinks');
    drawer.onclick=()=>{drawer.setAttribute('aria-expanded',String(bar.classList.toggle('shown')))};
    bar.onclick=e=>{if(e.target.closest('a')){bar.classList.remove('shown');drawer.setAttribute('aria-expanded','false')}};
    if(!auth||signed){
      link(head,'/dashboard','Open Dashboard',true);
      link(foot,'/dashboard','Dashboard');
      const summary=libraryMode?await libraryActions.requestLibrary(null,false,workspaceId,'?count_only=true'):null;
      hero.replaceChildren();
      if(summary?.count===0){
        link(hero,'/documents/upload','Upload First Document',true);
        link(hero,'/documents','Manage Documents');
      }else{
        if(summary){link(hero,'/documents','Manage Documents',true);link(hero,'/documents/upload','Upload Document')}
        link(hero,'/chat','Open Workspace',!summary);
      }
    }else{
      hero.replaceChildren();
      link(head,'/login','Sign In');link(head,'/login','Get Started',true);
      link(hero,'/login','Get Started',true);link(hero,'/login','Sign In');link(foot,'/login','Sign In');
    }
    $('closing').append(hero.firstElementChild.cloneNode(true));
    if(auth&&!signed)signInDialog();
  }
  async function dashboard(me){
    link(actions,'/chat','Start new chat');
    if(!libraryMode){feedback.textContent='Search your assigned document index.';return}
    const [state,historyData]=await Promise.all([
      libraryActions.requestLibrary(null,false,workspaceId,'?initial=true&compact=true'),cloud?historyRequest('?page_size=5&newest=true'):[]
    ]);
    const recent=historyData.items||historyData;
    const job=state.job, docs=state.documents||[];
    const running=job?.state==='running';
    feedback.textContent=running?'Processing documents · '+job.percent+'%':job?.state==='failed'?'Processing failed. '+job.detail:'';
    if(running){
      const check=async()=>{
        try{
          const job=await libraryActions.jobStatus();
          if(job.state==='running'){
            feedback.textContent='Processing documents · '+job.percent+'%';
            setTimeout(check,3000);
          }else if(!document.querySelector('dialog[open]'))location.reload();
          else link(feedback,'/dashboard','Refresh status');
        }catch{failed()}
      };
      setTimeout(check,3000);
    }
    link(actions,'/documents','Manage Documents');
    link(actions,'/documents/upload',docs.length||running?'Upload Document':'Upload First Document',true);
    if(running){
      append(view,'p','Indexing is in progress. This dashboard will refresh when processing finishes.');
      return;
    }
    if(!docs.length&&job?.state!=='failed'){
      append(view,'h2','Start your library');
      append(view,'p','Upload a document. Once indexing finishes, select it and ask a question.');
    }else{
      append(view,'h2',me.display_name?'Welcome back, '+me.display_name:'Your workspace');
      const cards=append(view,'div','');cards.className='cards';
      const metrics=[['Documents',docs.length],['Ready',docs.filter(ready).length],
        ['Awaiting index',docs.filter(d=>d.present&&!d.chunks).length]];
      if(cloud)metrics.push(['Conversations',historyData.total??recent.length]);
      if(docs.every(d=>Number.isFinite(d.size)))metrics.push(['File size',size(docs.reduce((n,d)=>n+d.size,0))]);
      for(const [name,value] of metrics)append(append(cards,'article',name),'strong',String(value));
      append(view,'h3','Recently modified');
      for(const d of docs.sort((a,b)=>b.modified-a.modified).slice(0,5))row(view,d);
    }
    if(cloud){
      append(view,'h3','Recent conversations');
      link(view,'/chat/history','View history');
      const ordered=recent.sort((a,b)=>Date.parse(b.updated_at)-Date.parse(a.updated_at));
      for(const c of ordered.slice(0,5))link(view,'/chat/'+c.id,c.title).className='entry';
      if(ordered.length)link(actions,'/chat/'+ordered[0].id,'Continue previous conversation');
      else append(view,'p','No saved conversations yet.');
      $('workspaces').classList.remove('inactive');stage.append($('workspaces'));
    }
  }
  function size(n){return n<1024?n+' B':n<1048576?Math.ceil(n/1024)+' KB':(n/1048576).toFixed(1)+' MB'}
  function row(parent,doc){
    const line=append(parent,'div','');line.className='entry';
    if(!detail)link(line,'/documents/'+doc.id,parent===view?doc.name:'Details');
    const meta=[ready(doc)?'Ready':doc.present?'Not indexed':'Missing',doc.name.split('.').pop().toUpperCase()];
    if(Number.isFinite(doc.size))meta.push(size(doc.size));
    if(doc.modified)meta.push('Modified '+new Date(doc.modified*1000).toLocaleDateString());
    append(line,'small',meta.join(' · '));
  }
  function scope(){
    invalid=!!files&&[...chosen].some(name=>!files.some(d=>ready(d)&&d.name===name));
    if($('contextNotice')){
      $('contextNotice').textContent=invalid?'Selected files unavailable. Remove them or choose other documents.':
        chosen.size?chosen.size+' selected':'All indexed documents in this workspace';
    }
    if($('selectionBar'))$('selectionBar').hidden=!chosen.size;
    if(chat&&$('contextNotice'))$('contextNotice').setAttribute('role',invalid?'alert':'status');
    if(chat&&libraryMode)$('starters').lastElementChild.hidden=chosen.size<2;
    if(chat&&!chatId&&!loading&&libraryMode)sessionStorage.setItem(draft(),JSON.stringify([...chosen]));
  }
  function documents(state){
    files=state.documents;scope();
    if(detail&&!files.some(matches))feedback.textContent='This file is missing or belongs to another workspace.';
    if(chat&&mode==='development')form.hidden=!files.some(ready);
    if(chat&&!files.some(ready))feedback.textContent='No ready files. Upload or index a document to ask a question.';
    else if(chat)feedback.textContent='';
  }
  function matches(doc){return !detail||doc.id===path.split('/')[2]}
  function openChat(){
    if(chat){terms.focus();return}
    if(invalid||chosen.size>250){feedback.textContent='Choose up to 250 ready files.';return}
    sessionStorage.setItem(draft(),JSON.stringify([...chosen]));
    location.assign('/chat');
  }
  function uploaded(target,names,state){
    const readyNames=state.documents.filter(d=>ready(d)&&names.has(d.name.toLowerCase())).map(d=>d.name);
    const list=$('uploadResult');if(!list)return;
    list.replaceChildren();
    if(target!==workspaceId){
      append(list,'p','Ready in the destination workspace · '+readyNames.join(', '));
      if(readyNames.length)append(list,'button','Start Chatting in destination').onclick=()=>{
        sessionStorage.setItem(draft(target),JSON.stringify(readyNames));
        sessionStorage.setItem('docgems.workspace.'+accountId,target);location.assign('/chat');
      };
      append(list,'button','Open destination library').onclick=()=>{
        sessionStorage.setItem('docgems.workspace.'+accountId,target);location.assign('/documents');
      };return;
    }
    append(list,'p','Ready · '+readyNames.join(', '));
    if(readyNames.length!==names.size)append(list,'p','Some files are unavailable. Only those listed above will be selected.');
    if(readyNames.length)append(list,'button','Start Chatting').onclick=()=>{
      chosen.clear();readyNames.forEach(n=>chosen.add(n));openChat();
    };
    link(list,'/documents/upload','Upload More Documents');
  }
  async function library(){
    const upload=path==='/documents/upload';
    const section=$('library');section.hidden=false;
    $('hideLibrary').hidden=true;
    if(!upload){
      if(detail)link(actions,'/documents','All documents');
      link(actions,'/documents/upload','Upload Document',true);
      for(const id of ['uploadWorkspace','dropzone','selection','upload'])$(id).hidden=true;
      $('uploadWorkspace').style.display='none';
      const clear=append($('askSelected').parentNode,'button','Clear selection');
      clear.onclick=()=>{chosen.clear();syncScope()};$('askSelected').after(clear);
      const bar=append(section,'div','');bar.id='selectionBar';bar.hidden=true;
      $('askSelected').before(bar);bar.append($('askSelected'),clear);
      const sort=append($('filters'),'select','');sort.setAttribute('aria-label','Sort documents');
      for(const label of ['Name','Recently modified','Largest first'])sort.add(new Option(label,label));
      sort.onchange=()=>{
        files.sort((a,b)=>sort.selectedIndex===1?b.modified-a.modified:sort.selectedIndex===2?b.size-a.size:a.name.localeCompare(b.name));
        libraryActions.filter().catch(failed);
      };
      const list=$('documents');
      const empty=append(list.parentNode,'p','');
      const update=()=>empty.textContent=list.children.length?'':files?.length?'No matching documents.':'No documents yet.';
      new MutationObserver(update).observe(list,{childList:true});
      await libraryActions.resume();update();
      if(!files){failed();return}
      if(!detail){
        const selection=JSON.parse(sessionStorage.getItem(draft())||'[]');
        selection.forEach(n=>chosen.add(n));syncScope();
        if(invalid)feedback.textContent='Some draft documents are unavailable. Clear the selection to choose again.';
      }
    }else{
      link(actions,'/documents','Manage Documents');
      $('reindex').hidden=true;$('watch').parentElement.hidden=true;
      const result=append(section,'div','');result.className='links';result.id='uploadResult';
      $('libraryStatus').after(result);
      for(let node=result.nextElementSibling;node;node=node.nextElementSibling)node.hidden=true;
      await libraryActions.resume();
      if(!files){failed();return}
      $('uploads').addEventListener('change',()=>result.replaceChildren());
    }
  }
  function restore(conversation){
    if(!chat)return;
    const last=conversation?.turns.at(-1);
    const names=last?.selected_files||last?.response?.replay?.files||[];
    if(last&&!last.selected_files&&!last.response?.replay)
      feedback.textContent='No saved file selection for this turn. Check your document scope before asking again.';
    chosen.clear();names.forEach(n=>chosen.add(n));syncScope();
  }
  function activeChat(id){
    if(!chat)return;
    if(id&&location.pathname==='/chat')sessionStorage.removeItem(draft());
    history.replaceState(null,'',id?'/chat/'+id:'/chat');
    for(const b of chatList.children)if(b.dataset.id===id)b.setAttribute('aria-current','page');
  }
  function pager(list,offset,total,load){
    const id=list.id+'Pages';
    let controls=$(id);
    if(!controls){
      controls=append(list.parentNode,'div','');controls.id=id;controls.className='links pages';
      controls.setAttribute('role','group');controls.setAttribute('aria-label','Page navigation');
      list.after(controls);
    }
    controls.replaceChildren();controls.hidden=total<=25&&!offset;
    if(controls.hidden)return;
    const prev=append(controls,'button','Previous');prev.disabled=!offset;
    const range=append(controls,'span',total>offset?(offset+1)+'–'+Math.min(offset+25,total)+' of '+total:'No more results');
    range.setAttribute('role','status');
    const next=append(controls,'button','Next');next.disabled=offset+25>=total;
    async function move(n){
      await load(n);
      list.tabIndex=-1;list.focus();list.scrollTop=0;
    }
    prev.onclick=()=>move(Math.max(0,offset-25));next.onclick=()=>move(offset+25);
  }
  function includeChat(c){
    const after=$('afterDate')?.value;
    return !after||new Date(c.updated_at)>=new Date(after+'T00:00:00');
  }
  function historyRow(button,c){
    if(historyPage)append(button,'small',c.selected_files?.join(' · ')||'Workspace context');
    if(c.updated_at)append(button,'small',new Date(c.updated_at).toLocaleString());
    if(c.id===chatId)button.setAttribute('aria-current','page');
  }
  async function conversation(){
    panel.hidden=false;$('close').hidden=true;
    if(!historyPage){
      const options=append(form,'details','');
      append(options,'summary','Answer settings');
      for(const el of [$('answerModes'),$('customAnswer'),$('notice')])options.append(el);
      const compose=append(form,'div','');compose.className='compose';
      compose.append(terms.parentNode,submit,stopChat);
      const context=append($('chatMain'),'details','');
      context.id='contextPanel';append(context,'summary','Documents & analysis');
      $('chatScope').after(context);
      context.append($('attachBar'),$('reviewOutput'));
      if(!libraryMode)context.hidden=true;
      if(mobile.matches)expandHistory(false);
      $('starters').lastElementChild.hidden=chosen.size<2;
      $('kind').parentNode.classList.add('answerType');
    }
    if(historyPage){
      view.append(historyPanel,statusLine);
      findChats.placeholder='Search title, text or document';
      const date=append(historyPanel,'input','');date.type='date';date.id='afterDate';
      date.setAttribute('aria-label','Active since');chatFilter.after(date);
      date.onchange=()=>loadChats(false);
      panel.hidden=true;link(actions,'/chat','New chat',true);
      $('newChat').onclick=()=>location.assign('/chat');
      chatFilter.onchange=()=>loadChats(false);
      await loadChats(false);return;
    }
    if(cloud)link(actions,'/chat/history','History');
    if(libraryMode){
      link(actions,'/documents','Select documents');link(actions,'/documents/upload','Upload document');
      const context=append(panel,'p','');context.id='contextNotice';$('accessHint').after(context);
      await libraryActions.resume();
      if(!files){failed();return}
      if(!cloud)form.hidden=!files.some(ready);
      if(!files.some(ready))$('contextPanel').open=true;
    }
    if(cloud){
      await preferencesReady;setHistoryMode(saving);
      const id=path.split('/')[2];
      if(id&&!/^[a-zA-Z0-9-]+$/.test(id)){feedback.textContent='Invalid conversation.';return}
      if(!await loadChats(!!id,id)){
        feedback.textContent=statusLine.textContent;form.hidden=true;
        link(actions,'/chat','Start a new chat');return;
      }
      $('newChat').onclick=()=>{sessionStorage.removeItem(draft());location.assign('/chat')};
      chatFilter.onchange=()=>loadChats(false);
    }
    if(!chatId&&libraryMode){
      const names=JSON.parse(sessionStorage.getItem(draft())||'[]');
      names.forEach(n=>chosen.add(n));syncScope();
    }
    loading=false;scope();
    terms.addEventListener('keydown',e=>{
      if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();form.requestSubmit()}
    });
    results.onscroll=()=>{follow=results.scrollHeight-results.scrollTop-results.clientHeight<80};
  }
  function accountPage(me){
    const watchForm=(id,status)=>{
      let dirty=false;
      const target=$(id);
      target.addEventListener('input',()=>dirty=true);
      new MutationObserver(()=>{
        if(/saved|loaded|restored/i.test($(status).textContent))dirty=false;
      }).observe($(status),{childList:true});
      window.addEventListener('beforeunload',e=>{if(dirty&&!document.body.hidden){e.preventDefault();e.returnValue=true}});
      return ()=>dirty=false;
    };
    if(path==='/profile'){
      const reset=watchForm('profileForm','profileStatus');
      for(const id of ['identity','profileForm','profileStatus','usageBox'])view.append($(id));
      const cancel=append($('profileForm'),'button','Cancel');cancel.type='button';
      cancel.onclick=()=>{reset();$('displayName').value=me.display_name};
      $('profileForm').addEventListener('submit',()=>{$('profileStatus').textContent='Saving…'});
      new MutationObserver(()=>{if($('profileStatus').textContent==='Profile saved.')me.display_name=$('displayName').value})
        .observe($('profileStatus'),{childList:true});
    }else{
      const section=$(path==='/settings'?'privacyCenter':'personalPanel');
      view.append(section);section.open=true;
      const privacy=path==='/settings';
      const reset=watchForm(privacy?'preferences':'personalForm',privacy?'privacyStatus':'personalStatus');
      const cancel=append(section,'button','Cancel edits');cancel.type='button';
      cancel.onclick=()=>{reset();location.reload()};
    }
  }
  async function start(me={}){
    if(started)return;started=true;
    stage.setAttribute('aria-busy','true');
    try{
      if(home)return await landing();
      if(path==='/403'){link(view,'/','Return home');return}
      navigation(me);
      if(path==='/dashboard')return await dashboard(me);
      if(chat||historyPage&&cloud)return await conversation();
      if(path.startsWith('/documents')&&libraryMode)return await library();
      if(cloud&&['/profile','/settings','/preferences'].includes(path)&&(path!=='/preferences'||privateAI))
        return accountPage(me);
      feedback.textContent='This feature is unavailable in this deployment.';
      link(view,'/dashboard','Dashboard');
    }catch(error){failed()}
    finally{stage.removeAttribute('aria-busy')}
  }
  function init(){
    const legacy={'#account':'/profile','#privacyCenter':'/settings','#personalPanel':'/preferences','#library':'/documents','#chat-panel':'/chat'};
    if(home&&legacy[location.hash]){location.replace(legacy[location.hash]);return}
    if(home&&signed&&sessionStorage.getItem('dg.return')){location.replace(destination());return}
    if(loginPage&&(signed||!auth)){location.replace(destination());return}
    head.querySelector('.brand').href=home||loginPage?'/':'/dashboard';
    if(!home&&!loginPage&&auth)window.addEventListener('pagehide',()=>{document.body.hidden=true});
    if(home)document.querySelector('#landing').setAttribute('role','main');
    document.querySelector('[data-skip]').href=home?'#landing':'#mainContent';
    if(home){stage.hidden=true;$('mainContent').hidden=true;$('landing').tabIndex=-1}
    else{
      document.title=title+' · DocGems';$('pageTitle').textContent=title;
      $('mainContent').prepend(stage);
      document.body.classList.add(loginPage?'auth':chat?'conversation':'module');
      for(const el of [...$('mainContent').children])if(el!==stage&&el!==$('viewer')&&!(chat&&el===panel)&&
        !(path.startsWith('/documents')&&el===$('library')))el.classList.add('inactive');
      if(loginPage||path==='/403')drawer.hidden=true;
      if(cloud&&signed&&path!=='/403'&&!loginPage)stage.setAttribute('aria-busy','true');
    }
    if(!cloud||!signed||loginPage||path==='/403')start();
  }
  return {init,start:(me,prefs)=>{preferencesReady=prefs;feedback.textContent='';return start(me)},failed,scope,documents,matches,row,openChat,
    uploaded,restore,activeChat,historyRow,includeChat,pager,destination,blocked:()=>chat&&(loading||invalid),follow:()=>follow};
})();
workspace.init();
