/* Review Studio: keyboard-first claim-evidence review on top of /api/review-protocol/*.
   Scientific rules live in the backend; this client only collects explicit, personal judgments. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const GRACE_MS = 5000;
  const DECISIONS = [
    ['1','SUPPORTED','Gestützt',false],['2','PARTIALLY_SUPPORTED','Teilweise',true],
    ['3','UNSUPPORTED','Nicht gestützt',true],['4','CONTRADICTED','Widersprochen',true],
    ['5','INSUFFICIENT_EVIDENCE','Kontext unzureichend',true],['6','NEEDS_FURTHER_REVIEW','Nicht beurteilbar',true],
    ['g','WRONG_MUNICIPALITY','Falsche Gemeinde',true],['z','WRONG_TEMPORAL_SCOPE','Falscher Zeitbezug',true]];
  const KEY_OF = Object.fromEntries(DECISIONS.map(d => [d[1], d[0]]));
  const LABEL = Object.fromEntries(DECISIONS.map(d => [d[1], d[2]]));
  const CHIPS = [['q','Zahl/Einheit falsch'],['w','Passage irrelevant'],['e','Aussage überdehnt'],['r','Datum/Status fehlt'],['t','Quelle nicht autoritativ']];
  const METRICS = [['supported','Aussage gestützt'],['citation_correct','Zitat korrekt'],['scope_correct','Geltungsbereich korrekt'],['temporal_valid','Zeitbezug gültig'],['hallucinated','Halluziniert (nicht in Quelle)']];
  const STOP = new Set('und oder aber auch wird werden wurde wurden sind ist eine einer einem einen eines dass sich nicht noch nach bei mit von für auf aus dem den der die das des als wie zur zum über unter durch'.split(' '));
  const S = {role:null, user:null, kinds:{}, items:[], kind:'', cache:new Map(), skipped:new Set(), oid:null, obj:null,
    sel:null, reasons:new Set(), free:'', ctxOpen:false, pending:null, restore:new Map(), m:new Map(), counts:{}, shownAt:0, draftTimer:null, attested:false};

  function el(tag, text, cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
  function live(text){const l=$('live');l.textContent='';setTimeout(()=>{l.textContent=text;},30);}
  async function api(path, method='GET', body, extra={}){
    const r = await fetch('/api/review-protocol/'+path, {method, credentials:'same-origin', headers:body===undefined?{}:{'Content-Type':'application/json'}, body:body===undefined?undefined:JSON.stringify(body), ...extra});
    let data = null; try{data = await r.json();}catch(e){/* non-JSON error */}
    if(!r.ok){const err = new Error(data&&data.detail ? (typeof data.detail==='string'?data.detail:JSON.stringify(data.detail)) : 'HTTP '+r.status); err.status=r.status; throw err;}
    return data;
  }
  function show(id){for(const s of ['login','attest','card','done','empty','wrongrole'])$(s).hidden = s!==id;
    for(const id2 of ['progress','bar-tools'])$(id2).hidden = !(S.user && id!=='login');}

  /* ---------- session ---------- */
  async function boot(){
    try{ enter(await api('status')); }catch(e){ if(e.status===401){show('login');$('u').focus();} else {show('login');loginError(e.message);} }
  }
  function loginError(t){const n=$('login-error');n.textContent=t;n.hidden=false;}
  $('login-form').addEventListener('submit', async ev => {
    ev.preventDefault(); $('login-error').hidden=true;
    try{ const d = await api('session','POST',{username:$('u').value,password:$('p').value}); $('p').value=''; enter(d); }
    catch(e){ loginError(e.message); }
  });
  function enter(d){
    S.user = d.account.username; S.role = d.account.role; S.kinds = d.kinds||{};
    $('who').textContent = S.user;
    const sel = $('kind-filter'); sel.length = 1;
    for(const [k,v] of Object.entries(S.kinds)){const o=el('option',v);o.value=k;sel.append(o);}
    if(S.role!=='reviewer'){show('wrongrole');$('bar-tools').hidden=false;return;}
    show('attest'); $('attest-box').focus();
  }
  $('attest-box').addEventListener('change', e => {$('attest-go').disabled = !e.target.checked;});
  $('attest-go').addEventListener('click', async () => {
    if(!$('attest-box').checked) return;
    S.attested = true; await loadQueue(); advance();
  });
  $('logout').addEventListener('click', async () => {
    await flush(S.pending);
    try{await api('session','DELETE');}catch(e){/* session already gone */}
    S.user=null; S.attested=false; S.items=[]; S.cache.clear(); $('attest-box').checked=false; $('attest-go').disabled=true; show('login'); live('Abgemeldet');
  });
  $('kind-filter').addEventListener('change', async e => {
    await flush(S.pending); S.kind=e.target.value; S.skipped.clear(); await loadQueue(); advance();
  });
  $('help-toggle').addEventListener('click', toggleHelp);
  function toggleHelp(){const h=$('help');h.hidden=!h.hidden;$('help-toggle').setAttribute('aria-expanded',String(!h.hidden));}

  /* ---------- queue ---------- */
  async function loadQueue(){
    const items=[]; let offset=0, total=1;
    while(offset<total){
      const q = await api('queue?limit=200&offset='+offset+(S.kind?'&kind='+encodeURIComponent(S.kind):''));
      total=q.total; items.push(...q.items); offset+=q.items.length; if(!q.items.length)break;
    }
    S.items=items; S.byId=new Map(items.map(i=>[i.object_id,i])); progress();
  }
  function progress(){
    const total=S.items.length, done=S.items.filter(i=>i.state!=='PENDING').length;
    const pct = total?Math.round(100*done/total):0;
    $('progress-text').textContent = done+' von '+total; $('progress-pct').textContent = pct+' %';
    $('progress-fill').style.width = pct+'%'; $('progress-track').setAttribute('aria-valuenow',String(pct));
  }
  function nextOid(){
    const open = S.items.filter(i=>i.state==='PENDING');
    const fresh = open.find(i=>!S.skipped.has(i.object_id));
    if(fresh) return fresh.object_id;
    if(open.length){S.skipped.clear(); return open[0].object_id;}
    return null;
  }
  async function advance(){
    const oid = nextOid();
    if(oid===null){ S.oid=null; if(!S.items.length){show('empty');$('empty-text').textContent='Ihnen sind in dieser Auswahl keine Prüfobjekte zugewiesen.';return;} renderSummary(); show('done'); live('Alle Prüfobjekte bearbeitet'); return; }
    await open(oid);
  }

  /* ---------- card ---------- */
  async function getObject(oid){
    if(!S.cache.has(oid)) S.cache.set(oid, await api('object/'+encodeURIComponent(oid).replace(/%3A/g,':')));
    return S.cache.get(oid);
  }
  function prefetch(){
    const open=S.items.filter(i=>i.state==='PENDING'&&i.object_id!==S.oid&&!S.skipped.has(i.object_id));
    if(open[0]) getObject(open[0].object_id).catch(()=>{});
  }
  async function open(oid){
    let obj; try{obj = await getObject(oid);}catch(e){toast('Prüfobjekt konnte nicht geladen werden: '+e.message,true);return;}
    S.oid=oid; S.obj=obj; S.ctxOpen=false; S.sel=null; S.reasons=new Set(); S.free='';
    const saved = S.restore.get(oid);
    if(saved){S.sel=saved.sel;S.reasons=new Set(saved.reasons);S.free=saved.free;S.restore.delete(oid);}
    else{const drafts=(obj.history||[]).filter(h=>h.kind==='protocol_draft'); const d=drafts.length?drafts[drafts.length-1].payload:null;
      if(d&&KEY_OF[d.decision]){S.sel=d.decision;} if(d&&Array.isArray(d.reasons)){S.reasons=new Set(d.reasons.filter(r=>CHIPS.some(c=>c[1]===r)));} if(d&&typeof d.free==='string')S.free=d.free;}
    if(!S.m.has(oid))S.m.set(oid,{ms:0,keys:0,ctx:false});
    render(obj); show('card'); progress();
    S.shownAt=performance.now(); $('card').focus({preventScroll:true}); window.scrollTo(0,0);
    live('Karte '+(S.items.filter(i=>i.state!=='PENDING').length+1)+' von '+S.items.length+'. Aussage: '+obj.payload.claim);
    prefetch();
  }
  function leaveClock(){const m=S.m.get(S.oid);if(m&&S.shownAt){m.ms+=Math.round(performance.now()-S.shownAt);S.shownAt=0;}}

  function contentWords(claim){
    const words = (claim.match(/[\p{L}\p{N}][\p{L}\p{N}.,%\/-]*/gu)||[]).map(w=>w.replace(/[.,]+$/,''));
    const out = new Set();
    for(const w of words){
      const lw=w.toLowerCase();
      if(/\d/.test(w)) out.add(w); else if(w.length>=4 && !STOP.has(lw)) out.add(lw.length>=6 ? lw.slice(0,lw.length-2) : lw);
    }
    return [...out].sort((a,b)=>b.length-a.length);
  }
  function highlight(node, text, claim){
    node.textContent='';
    const words = contentWords(claim).map(w=>w.replace(/[.*+?^${}()|[\]\\\/-]/g,'\\$&'));
    if(!words.length){node.textContent=text;return;}
    let re; try{re=new RegExp('(?<![\\p{L}\\p{N}])(?:'+words.join('|')+')[\\p{L}\\p{N}]*','giu');}catch(e){node.textContent=text;return;}
    let last=0, m;
    while((m=re.exec(text))){ if(m[0]==='')break; if(m.index>last)node.append(text.slice(last,m.index)); const k=el('mark',m[0]); node.append(k); last=m.index+m[0].length; }
    node.append(text.slice(last));
  }
  function row(dl, k, v){ if(v===undefined||v===null||v==='')return; dl.append(el('dt',k)); const dd=el('dd'); if(v instanceof Node)dd.append(v); else dd.textContent=String(v); dl.append(dd); }

  function render(obj){
    const p=obj.payload, src=(obj.sources||[])[0]||{};
    $('c-question').textContent = p.question||'';
    $('c-claim').textContent = p.claim||p.label||'';
    highlight($('c-quote'), src.quote||'', p.claim||'');
    const meta=$('c-meta'); meta.textContent='';
    row(meta,'Quelle',p.source_title);
    if(p.source_url && /^https?:\/\//i.test(p.source_url)){const a=el('a',p.source_url);a.href=p.source_url;a.target='_blank';a.rel='noopener noreferrer';row(meta,'Adresse',a);} else row(meta,'Adresse',p.source_url);
    row(meta,'Gemeinde',(p.municipalities||[]).map(m=>(m.name||'')+(m.ags?' ('+m.ags+')':'')).join(', '));
    row(meta,'Abschnitt / Seite',[src.heading,src.page_ref?'S. '+src.page_ref:''].filter(Boolean).join(' · '));
    row(meta,'Veröffentlicht',p.publication_date); row(meta,'Abgerufen',p.retrieval_date);
    const hash=$('c-hash'); hash.textContent='';
    row(hash,'Dokumentversion (SHA256)',src.sha256); row(hash,'Einheit',src.unit_id); row(hash,'Passage-ID',p.evidence_id); row(hash,'Datenstand',p.snapshot||obj.snapshot_id);
    $('orig-link').href = src.original_url||'#'; $('orig-link').hidden=!src.original_url;
    $('ctx').hidden=true; $('ctx').textContent=''; $('ctx-btn').setAttribute('aria-expanded','false');
    const grid=$('decision-grid'); grid.textContent='';
    for(const [k,code,label,neg] of DECISIONS){
      const b=el('button',label); b.type='button'; b.dataset.code=code; b.dataset.neg=String(neg); b.append(el('kbd',k.toUpperCase())); b.setAttribute('aria-pressed','false');
      b.addEventListener('click',ev=>{select(code); if(ev.detail>0)b.blur();}); grid.append(b);
    }
    const chips=$('chips'); chips.textContent='';
    for(const [k,label] of CHIPS){const b=el('button',label);b.type='button';b.dataset.label=label;b.append(el('kbd',k.toUpperCase()));b.setAttribute('aria-pressed','false');
      b.addEventListener('click',ev=>{toggleReason(label); if(ev.detail>0)b.blur();});chips.append(b);}
    const mg=$('metric-grid'); mg.textContent='';
    for(const [k,label] of METRICS){const l=el('label',label);const s=document.createElement('select');s.dataset.metric=k;
      for(const [v,t] of [['','nicht beurteilt'],['true','ja'],['false','nein']]){const o=el('option',t);o.value=v;s.append(o);} l.append(s);mg.append(l);}
    $('details-box').open=false; $('comment').value=S.free; refresh();
  }
  function composed(){
    const r=[...S.reasons]; const free=S.free.trim();
    return (r.length?'Gründe: '+r.join('; ')+(free?'\n':''):'')+free;
  }
  function refresh(){
    const neg = S.sel && S.sel!=='SUPPORTED';
    for(const b of $('decision-grid').children)b.setAttribute('aria-pressed',String(b.dataset.code===S.sel));
    for(const b of $('chips').children)b.setAttribute('aria-pressed',String(S.reasons.has(b.dataset.label)));
    $('reasons').hidden=!neg; $('comment-wrap').hidden=!S.sel;
    $('composed').textContent = neg ? (composed()?'Wird gespeichert als: '+composed().replace(/\n/g,' – '):'Kommentar erforderlich: Grund wählen oder Text eingeben.') : '';
    $('confirm').disabled=!S.sel;
    $('selected-note').textContent = S.sel ? 'Gewählt: '+LABEL[S.sel] : 'Noch kein Urteil gewählt';
  }
  function select(code){
    if(!S.attested||!S.obj)return;
    S.sel=code; if(code==='SUPPORTED')S.reasons.clear();
    refresh(); scheduleDraft(); live('Urteil gewählt: '+LABEL[code]+(code==='SUPPORTED'?'. Enter bestätigt.':'. Grund wählen oder kommentieren, Enter bestätigt.'));
  }
  function toggleReason(label){
    if(!S.sel||S.sel==='SUPPORTED'){live('Gründe gibt es nur nach einem Urteil außer „Gestützt“.');return;}
    S.reasons.has(label)?S.reasons.delete(label):S.reasons.add(label); refresh(); scheduleDraft(); live('Grund '+(S.reasons.has(label)?'gewählt':'entfernt')+': '+label);
  }
  $('comment').addEventListener('input',e=>{S.free=e.target.value;refresh();scheduleDraft();});
  function scheduleDraft(){
    clearTimeout(S.draftTimer); const oid=S.oid;
    S.draftTimer=setTimeout(async()=>{
      if(S.oid!==oid||(!S.sel&&!S.free))return;
      try{await api('review','POST',{object_id:oid,draft:true,form:{decision:S.sel,reasons:[...S.reasons],free:S.free,comment:composed(),client:'studio-v1'}});}
      catch(e){ if(!/immutable|Immutable/.test(e.message)) live('Entwurf konnte nicht gespeichert werden: '+e.message); }
    },800);
  }

  /* ---------- context ---------- */
  async function toggleContext(){
    const box=$('ctx'), src=(S.obj.sources||[])[0]||{}; const m=S.m.get(S.oid);
    if(!box.hidden){box.hidden=true;$('ctx-btn').setAttribute('aria-expanded','false');return;}
    box.hidden=false; $('ctx-btn').setAttribute('aria-expanded','true'); m.ctx=true;
    if(!src.unit_id){box.textContent='Für diese Belegstelle liegt keine Einheitenkennung vor.';return;}
    box.textContent='Kontext wird geladen …';
    try{
      const d=await api('units/'+src.sha256+'?unit='+encodeURIComponent(src.unit_id));
      box.textContent=''; box.append(el('small','Benachbarte Einheiten derselben Quelle, unverändert aus dem Archiv (kein Modelltext).'));
      for(const u of d.items){const p=el('p',u.text,u.unit_id===src.unit_id?'anchor':''); const tag=el('small',(u.unit_id===src.unit_id?'Belegstelle · ':'Nachbartext · ')+(u.heading||'')+(u.page_ref?' · S. '+u.page_ref:'')); p.prepend(tag); box.append(p);}
      live('Kontext geöffnet');
    }catch(e){box.textContent='Kontext nicht verfügbar: '+e.message;}
  }
  $('ctx-btn').addEventListener('click',toggleContext);

  /* ---------- submit with undo ---------- */
  function buildForm(oid){
    const m=S.m.get(oid); leaveClock();
    const metrics={}; let any=false;
    for(const s of $('metric-grid').querySelectorAll('select')){ if(s.value!==''){metrics[s.dataset.metric]=s.value==='true';any=true;} }
    const form={decision:S.sel,comment:composed(),corrections:{},human_confirmed:true,evidence_inspected:true,independence_confirmed:true,
      interaction:{ms_to_decision:Math.max(0,Math.round(m.ms)),context_opened:!!m.ctx,keystrokes:m.keys,client:'studio-v1'}};
    if(any)form.metric_judgments=metrics;
    return form;
  }
  function confirmCard(){
    if(!S.attested||!S.obj||!S.sel){live('Bitte zuerst ein Urteil wählen.');return;}
    if(S.sel!=='SUPPORTED'&&!composed().trim()){live('Für dieses Urteil ist ein Grund oder Kommentar erforderlich.');$('comment-wrap').hidden=false;$('comment').focus();return;}
    const oid=S.oid, form=buildForm(oid), state={sel:S.sel,reasons:[...S.reasons],free:S.free};
    clearTimeout(S.draftTimer);
    const prev=S.pending; S.pending=null; if(prev)flush(prev);
    const p={oid,form,state,timer:null,label:LABEL[S.sel]}; S.pending=p;
    S.byId.get(oid).state='SUBMITTED'; S.byId.get(oid).local=true; progress();
    p.timer=setTimeout(()=>flush(p),GRACE_MS); showToast(p);
    live('Urteil „'+p.label+'“ wird in 5 Sekunden gespeichert. U macht es rückgängig.');
    advance();
  }
  async function flush(p){
    if(!p)return; clearTimeout(p.timer); if(S.pending===p){S.pending=null;hideToast();}
    try{ await api('review','POST',{object_id:p.oid,form:p.form}); S.counts[p.form.decision]=(S.counts[p.form.decision]||0)+1; p.done=true; renderSummary(); }
    catch(e){
      const it=S.byId.get(p.oid); if(it){it.state='PENDING';delete it.local;}
      S.restore.set(p.oid,p.state); S.skipped.delete(p.oid); progress();
      toast('Urteil nicht gespeichert ('+e.message+'). Bitte erneut bestätigen.',true); await open(p.oid);
    }
  }
  function undo(){
    const p=S.pending; if(!p){live('Nichts rückgängig zu machen.');return;}
    clearTimeout(p.timer); S.pending=null; hideToast();
    const it=S.byId.get(p.oid); it.state='PENDING'; delete it.local;
    S.restore.set(p.oid,p.state); S.skipped.delete(p.oid);
    live('Urteil zurückgenommen. Karte erneut geöffnet.'); open(p.oid);
  }
  $('undo').addEventListener('click',undo);
  $('confirm').addEventListener('click',confirmCard);
  $('skip').addEventListener('click',skip);
  function skip(){ if(!S.obj)return; leaveClock(); S.skipped.add(S.oid); clearTimeout(S.draftTimer); live('Übersprungen; die Karte kommt am Ende erneut.'); const before=S.oid; const n=nextOid(); if(n===before){live('Keine weitere offene Karte.');S.shownAt=performance.now();return;} advance(); }
  function showToast(p){
    const t=$('toast'); t.classList.remove('error'); $('toast-text').textContent='Gewählt: '+p.label+'. Wird gleich gespeichert.'; $('undo').hidden=false; t.hidden=false;
    const f=$('toast-fill'); f.style.transition='none'; f.style.width='100%'; void f.offsetWidth; f.style.transition='width '+GRACE_MS+'ms linear'; f.style.width='0';
  }
  function hideToast(){$('toast').hidden=true;}
  let toastTimer; function toast(text,error){const t=$('toast');t.classList.toggle('error',!!error);$('toast-text').textContent=text;$('undo').hidden=true;$('toast-fill').style.width='0';t.hidden=false;live(text);clearTimeout(toastTimer);toastTimer=setTimeout(()=>{if(!S.pending)t.hidden=true;},8000);}
  window.addEventListener('pagehide',()=>{const p=S.pending; if(p){try{fetch('/api/review-protocol/review',{method:'POST',keepalive:true,credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({object_id:p.oid,form:p.form})});}catch(e){/* page closing */}}});

  function renderSummary(){
    const box=$('summary'); box.textContent='';
    const grid=el('div',undefined,'sum');
    const total=S.items.length, pend=S.items.filter(i=>i.state==='PENDING').length;
    for(const [k,v] of [['Gesamt',total],['Abgegeben',total-pend],['In dieser Sitzung',Object.values(S.counts).reduce((a,b)=>a+b,0)]]){const d=el('div',k);d.prepend(el('b',String(v)));grid.append(d);}
    for(const [code,n] of Object.entries(S.counts)){const d=el('div',LABEL[code]||code);d.prepend(el('b',String(n)));grid.append(d);}
    box.append(grid);
  }

  /* ---------- keyboard ---------- */
  document.addEventListener('keydown',ev=>{
    if(!S.user||ev.isComposing)return;
    const t=ev.target, tag=t.tagName, key=ev.key, lk=key.length===1?key.toLowerCase():key;
    const cardOn=!$('card').hidden;
    if(cardOn&&!['Shift','Control','Alt','Meta'].includes(key)&&S.m.get(S.oid))S.m.get(S.oid).keys++;
    if(ev.ctrlKey||ev.metaKey){ if(key==='Enter'&&cardOn){ev.preventDefault();confirmCard();} return; }
    if(ev.altKey)return;
    if(tag==='TEXTAREA'){
      if(key==='Enter'&&!ev.shiftKey){ev.preventDefault();confirmCard();}
      else if(key==='Escape'){t.blur();$('card').focus();}
      return;
    }
    if(tag==='INPUT'||tag==='SELECT'){ if(key==='Escape')t.blur(); return; }
    if(key==='?'){ev.preventDefault();toggleHelp();return;}
    if(lk==='u'||key==='Backspace'){ if(S.pending){ev.preventDefault();undo();} return; }
    if(!cardOn)return;
    if(key==='Enter'){
      if(tag==='BUTTON'&&!(t.dataset.code&&t.getAttribute('aria-pressed')==='true'))return;
      ev.preventDefault();confirmCard();return;
    }
    const d=DECISIONS.find(x=>x[0]===lk); if(d){ev.preventDefault();select(d[1]);return;}
    const c=CHIPS.find(x=>x[0]===lk); if(c){ev.preventDefault();toggleReason(c[1]);return;}
    if(lk==='k'){ev.preventDefault();if(!S.sel){live('Bitte zuerst ein Urteil wählen.');return;}$('comment-wrap').hidden=false;$('comment').focus();return;}
    if(lk==='c'){ev.preventDefault();toggleContext();return;}
    if(lk==='d'){ev.preventDefault();const b=$('details-box');b.open=!b.open;if(b.open)b.querySelector('select').focus();return;}
    if(lk==='s'){ev.preventDefault();skip();return;}
  });
  boot();
})();
