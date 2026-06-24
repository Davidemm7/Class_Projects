const token = sessionStorage.getItem('shh_token');
if (!token) window.location.href = '/ui/signin.html';
const H = { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token };
const AUTH = { 'Authorization': 'Bearer ' + token };

const log = document.getElementById('log');
const logInner = document.getElementById('loginner');
const listEl = document.getElementById('list');
const searchEl = document.getElementById('search');
const who = sessionStorage.getItem('shh_name') || '';
const role = (sessionStorage.getItem('shh_role') || '').toLowerCase();

document.getElementById('who').textContent = who;
const roleChip = document.getElementById('rolechip');
roleChip.textContent = role || 'user';
roleChip.classList.add(role === 'hr' || role === 'admin' ? 'rolechip-hr' : 'rolechip-emp');

let activeConv = null;

document.getElementById('signout').onclick = () => { sessionStorage.clear(); window.location.href = '/ui/signin.html'; };
function authGuard(r){ if (r.status === 401){ sessionStorage.clear(); window.location.href='/ui/signin.html'; throw new Error('unauth'); } return r; }
function escapeHtml(s){ const d=document.createElement('div'); d.textContent=s; return d.innerHTML; }

// ---------- HR document upload ----------
const isHR = role === 'hr' || role === 'admin';
if (isHR){
  const addBtn = document.getElementById('adddoc');
  const panel = document.getElementById('uploadpanel');
  addBtn.style.display = '';
  addBtn.onclick = () => { panel.style.display = panel.style.display==='none' ? 'block':'none'; };
  document.getElementById('uploadclose').onclick = () => { panel.style.display='none'; };
  document.getElementById('uppreviewclose').onclick = () => { document.getElementById('uppreview').classList.remove('show'); };
  document.getElementById('uploadbtn').onclick = async () => {
    const fileEl = document.getElementById('file');
    const status = document.getElementById('upstatus');
    if (!fileEl.files.length){ status.textContent='Choose a file first.'; return; }
    const fd = new FormData();
    fd.append('file', fileEl.files[0]);
    fd.append('version', document.getElementById('upver').value || 'v1');
    fd.append('locale', document.getElementById('uploc').value || 'en');
    if(activeConv) fd.append('conversation_id', activeConv);
    status.textContent = 'Uploading…';
    try{
      const r = await fetch('/ingest/file', { method:'POST', headers: AUTH, body: fd }).then(authGuard);
      if (!r.ok){ const t = await r.text(); status.textContent = 'Failed ('+r.status+'): '+t.slice(0,140); return; }
      const ack = await r.json();
      fileEl.value = '';
      if(ack.conversation_id){ activeConv = ack.conversation_id; openConversation(ack.conversation_id); }
      // Show the preview panel + progress bar right away in a processing state.
      document.getElementById('uppreviewhead').textContent = `Document content — ${escapeHtml(ack.source || 'document')}`;
      document.getElementById('uppreviewtext').textContent = 'Processing… extracting and embedding the document. The text will appear here when ready.';
      document.getElementById('uppreview').classList.add('show');
      const prog = document.getElementById('upprogress');
      prog.classList.add('show','indet');
      status.textContent = 'Processing… large PDFs (OCR + embedding) can take a while.';
      pollIngest(ack.job_id, status);
    }catch(err){
      if(String(err && err.message)==='unauth') return;
      const msg = (err && err.message) ? err.message : 'connection lost';
      status.textContent = 'Upload failed: ' + msg + '. Check the API is running.';
    }
  };

  async function pollIngest(jobId, status){
    const prev = document.getElementById('uppreview');
    const head = document.getElementById('uppreviewhead');
    const body = document.getElementById('uppreviewtext');
    const prog = document.getElementById('upprogress');
    const bar = document.getElementById('upprogressbar');
    const setBar = (pct)=>{ prog.classList.remove('indet'); bar.style.left='0'; bar.style.width=pct+'%'; };
    for(let i=0;i<800;i++){                 // ~20 min ceiling
      await new Promise(res=>setTimeout(res,1500));
      let r;
      try{ r = await fetch('/ingest/file/status/'+encodeURIComponent(jobId), { headers: AUTH }).then(authGuard); }
      catch(_){ continue; }                 // transient drop: keep polling
      if(!r.ok) continue;
      const d = await r.json();
      if(d.status==='processing'){
        const where = d.stage ? (' ('+d.stage+')') : '';
        if(d.ocr_total>0 && d.embedded===0){
          const pct = Math.max(2, Math.round(100*d.ocr_page/d.ocr_total));
          setBar(pct);
          status.textContent = `OCR page ${d.ocr_page}/${d.ocr_total} (${pct}%)…`;
        }else if(d.total_chunks>0){
          const pct = Math.max(2, Math.round(100*d.embedded/d.total_chunks));
          setBar(pct);
          status.textContent = `Embedding ${d.embedded}/${d.total_chunks} chunks (${pct}%)…`;
        }else{
          prog.classList.add('indet');     // counts not known yet
          status.textContent = 'Processing'+where+'… large PDFs (OCR + embedding) can take a while.';
        }
        continue;
      }
      if(d.status==='error'){
        prog.classList.remove('show','indet');
        status.textContent = 'Ingestion failed: '+(d.error||'unknown error');
        return;
      }
      if(d.status==='done'){
        setBar(100);
        status.innerHTML = `✓ Ingested <b>${escapeHtml(d.source)}</b> — ${d.chunks} chunks, ${d.pii_redactions} PII redaction(s), v${d.version} (${d.locale}).`;
        head.textContent = `Document content — ${d.source}`;
        body.textContent = d.extracted_text || '(no text preview available)';
        prev.classList.add('show');
        if(d.conversation_id){ activeConv = d.conversation_id; openConversation(d.conversation_id); }
        setTimeout(()=>prog.classList.remove('show'), 800);
        return;
      }
    }
    prog.classList.remove('show','indet');
    status.textContent = 'Still processing… reopen the conversation shortly to see the document.';
  }
}

// ---------- conversations ----------
async function loadConversations(){
  const r = await fetch('/conversations', { headers: AUTH }).then(authGuard);
  renderList(await r.json());
}
function renderList(convs){
  listEl.innerHTML = '';
  convs.forEach(c => {
    const row = document.createElement('div');
    row.className = 'conv' + (c.id === activeConv ? ' active' : '');
    const t = document.createElement('span'); t.className='conv-title'; t.textContent = c.title || 'New chat';
    row.appendChild(t);

    const kebab = document.createElement('button');
    kebab.className='conv-kebab'; kebab.textContent='⋮'; kebab.title='Options';
    const menu = document.createElement('div'); menu.className='conv-menu';
    const renameBtn = document.createElement('button'); renameBtn.textContent='Rename';
    const delBtn = document.createElement('button'); delBtn.className='danger'; delBtn.textContent='Delete';
    menu.appendChild(renameBtn); menu.appendChild(delBtn); row.appendChild(kebab); row.appendChild(menu);

    kebab.onclick = (e)=>{ e.stopPropagation();
      document.querySelectorAll('.conv-menu.open').forEach(m=>{ if(m!==menu) m.classList.remove('open'); });
      menu.classList.toggle('open');
    };
    renameBtn.onclick = async (e)=>{ e.stopPropagation(); menu.classList.remove('open');
      const name = prompt('Rename conversation', c.title || 'New chat');
      if(name===null) return;
      await fetch('/conversations/'+c.id, {method:'PATCH', headers:H, body: JSON.stringify({title:name})}).then(authGuard);
      loadConversations();
    };
    delBtn.onclick = async (e)=>{ e.stopPropagation(); menu.classList.remove('open');
      await fetch('/conversations/'+c.id, {method:'DELETE', headers:AUTH}).then(authGuard);
      if(c.id===activeConv){activeConv=null;logInner.innerHTML='';}
      loadConversations();
    };
    row.onclick = ()=>openConversation(c.id);
    listEl.appendChild(row);
  });
}
// close any open conv menu when clicking elsewhere
document.addEventListener('click', ()=> document.querySelectorAll('.conv-menu.open').forEach(m=>m.classList.remove('open')));
async function openConversation(id){
  activeConv = id;
  const r = await fetch(`/conversations/${id}/messages`, { headers: AUTH }).then(authGuard);
  const msgs = await r.json();
  logInner.innerHTML='';
  msgs.forEach(m => m.role==='user' ? addUser(m.content) : addBot(m.content, m.meta));
  loadConversations();
}
document.getElementById('newchat').onclick = ()=>{ activeConv=null; logInner.innerHTML=''; document.getElementById('q').focus(); };

// ---------- search ----------
let searchTimer;
searchEl.addEventListener('input', ()=>{
  clearTimeout(searchTimer);
  const q = searchEl.value.trim();
  searchTimer = setTimeout(async ()=>{
    if (!q){ loadConversations(); return; }
    const r = await fetch('/search?q='+encodeURIComponent(q), { headers: AUTH }).then(authGuard);
    const hits = await r.json();
    listEl.innerHTML='';
    if(!hits.length){ const e=document.createElement('div'); e.className='conv-empty'; e.textContent='No matches'; listEl.appendChild(e); return; }
    hits.forEach(h=>{ const row=document.createElement('div'); row.className='conv';
      row.innerHTML=`<span class="conv-title"><b>${h.role}:</b> ${escapeHtml(h.snippet)}</span>`;
      row.onclick=()=>{ searchEl.value=''; openConversation(h.conversation_id); }; listEl.appendChild(row); });
  }, 200);
});

// ---------- messages ----------
function addUser(text){ const d=document.createElement('div'); d.className='msg user'; const b=document.createElement('div'); b.textContent=text; d.appendChild(b); logInner.appendChild(d); log.scrollTop=log.scrollHeight; }
function addBot(text, meta){
  const isDoc = meta && meta.kind==='document';
  const d=document.createElement('div'); d.className='msg bot'+(meta&&meta.decision==='escalated'?' escalated':'')+(isDoc?' document':'');
  if(isDoc){
    const head=document.createElement('div'); head.className='doc-head';
    const tag=document.createElement('span'); tag.className='doc-tag'; tag.textContent=`Document · ${meta.source||''} · ${meta.chunks||0} chunks`;
    const x=document.createElement('button'); x.className='doc-close'; x.textContent='×'; x.title='Collapse';
    head.appendChild(tag); head.appendChild(x); d.appendChild(head);
    const b=document.createElement('div'); b.className='doc-body'; b.textContent=text; d.appendChild(b);
    x.onclick=()=>{ const hidden=b.style.display==='none'; b.style.display=hidden?'':'none'; x.textContent=hidden?'×':'+'; x.title=hidden?'Collapse':'Expand'; };
    logInner.appendChild(d); log.scrollTop=log.scrollHeight; return;
  }
  const b=document.createElement('div'); b.textContent=text; d.appendChild(b);
  if(meta && Object.keys(meta).length) d.appendChild(buildMeta(meta));
  logInner.appendChild(d); log.scrollTop=log.scrollHeight;
}

// ---------- live "thinking" progress (SSE) ----------
const STAGE_INFO = {
  router:    { t: 'Routing your question…',            p: 15 },
  records:   { t: 'Looking up your records…',          p: 55 },
  sensitive: { t: 'Sensitive topic — escalating…',     p: 90 },
  retrieve:  { t: 'Retrieving HR policies…',           p: 50 },
  validate:  { t: 'Running validator (guardrail)…',    p: 68 },
  generate:  { t: 'Generating answer…',                p: 86 },
};
function makeThinking(){
  const d = document.createElement('div'); d.className='msg bot thinking';
  d.innerHTML = `
    <div class="think-row"><span class="spinner"></span><span class="think-label" id="tlabel">Starting…</span></div>
    <div class="progress"><div class="progress-bar" id="pbar"></div></div>`;
  logInner.appendChild(d); log.scrollTop=log.scrollHeight;
  const lbl=d.querySelector('#tlabel'), bar=d.querySelector('#pbar');
  return {
    el:d,
    stage:(name, extra)=>{ const info=STAGE_INFO[name]; if(!info) return;
      let t = info.t;
      if(name==='generate' && extra && extra.model){
        t = extra.model==='extractive'
          ? 'Generating answer (local fallback)…'
          : `Generating answer with ${extra.model}…`;
      }
      lbl.textContent=t; bar.style.width=info.p+'%'; },
    done:()=>{ bar.style.width='100%'; setTimeout(()=>d.remove(),120); }
  };
}

async function askStream(q){
  const thinking = makeThinking();
  let finalData = null;
  try{
    const r = await fetch('/ask/stream', { method:'POST', headers:H, body: JSON.stringify({question:q, conversation_id:activeConv}) }).then(authGuard);
    if(!r.ok || !r.body){ thinking.done(); addBot('Error: '+r.status); return; }
    const reader = r.body.getReader();
    const dec = new TextDecoder();
    let buf = '';
    while(true){
      const {value, done} = await reader.read();
      if(done) break;
      buf += dec.decode(value, {stream:true});
      let idx;
      while((idx = buf.indexOf('\n\n')) >= 0){
        const chunk = buf.slice(0, idx); buf = buf.slice(idx+2);
        const line = chunk.split('\n').find(l => l.startsWith('data:'));
        if(!line) continue;
        const ev = JSON.parse(line.slice(5).trim());
        if(ev.stage === 'done'){ finalData = ev; }
        else { thinking.stage(ev.stage, ev); }
      }
    }
  }catch(err){ thinking.done(); if(String(err.message)!=='unauth') addBot('Network error.'); return; }
  thinking.done();
  if(finalData){
    activeConv = finalData.conversation_id;
    const ans = (finalData.answer && finalData.answer.trim())
      ? finalData.answer
      : "I couldn't generate an answer just now — the model may still be warming up. Please try again in a moment.";
    addBot(ans, finalData);
    loadConversations();
  } else {
    addBot("No response received from the server. Please try again.");
  }
}

function buildTrace(d){
  const steps=[{label:'Router',state:'done'}];
  if(d.route==='sensitive') steps.push({label:'Sensitive guard',state:'blocked',note:'escalated'});
  else if(d.route==='records') steps.push({label:'Records',state:'done'});
  else{
    if(d.decision==='escalated'&&(d.escalation_reason==='low_confidence'||d.escalation_reason==='out_of_scope')){ steps.push({label:'Retrieve',state:'blocked',note:d.escalation_reason==='out_of_scope'?'out of scope':'low confidence'}); steps.push({label:'Validate',state:'skipped'}); steps.push({label:'Generate (LLM)',state:'skipped'}); }
    else{ steps.push({label:'Retrieve',state:'done'});
      if(d.validation&&String(d.validation).startsWith('failed')){ steps.push({label:'Validate',state:'blocked',note:String(d.validation).split(':')[1]||'blocked'}); steps.push({label:'Generate (LLM)',state:'skipped'}); }
      else{ steps.push({label:'Validate',state:'passed',note:'passed'}); const gen=d.model&&d.model!=='extractive'?`Generate (${d.model})`:(d.model==='extractive'?'Generate (fallback)':'Generate (LLM)'); steps.push({label:gen,state:'done'}); } }
  }
  const wrap=document.createElement('div'); wrap.className='trace';
  steps.forEach((s,i)=>{ if(i){const a=document.createElement('span');a.className='trace-arrow';a.textContent='›';wrap.appendChild(a);}
    const c=document.createElement('span'); c.className='chip chip-'+s.state; if(s.label.indexOf('Validate')===0) c.classList.add('chip-validator');
    let ic=s.state==='passed'?'✓ ':s.state==='blocked'?'⚠ ':s.state==='skipped'?'· ':''; c.textContent=ic+s.label+(s.note?` (${s.note})`:''); wrap.appendChild(c); });
  return wrap;
}
function buildMeta(d){
  const meta=document.createElement('div'); meta.className='meta'; meta.appendChild(buildTrace(d));
  const line=document.createElement('div'); line.className='meta-line';
  line.textContent=`route: ${d.route} · decision: ${d.decision}`+(d.confidence!=null?` · confidence: ${d.confidence}`:'')+(d.locale?` · lang: ${d.locale}`:'');
  meta.appendChild(line);
  if(d.citations&&d.citations.length){ const c=document.createElement('div'); c.className='cites';
    d.citations.forEach(x=>{
      const parts=[]; if(x.source) parts.push(x.source); if(x.version) parts.push('v'+x.version); if(x.score!=null) parts.push('score '+x.score);
      const tip=(x.section?x.section+' — ':'')+(parts.join(' · ')||'source');
      const sp=document.createElement('span'); sp.className='cite';
      const num=document.createElement('span'); num.className='cite-n'; num.textContent=`[${x.n}]`;
      const sec=document.createElement('span'); sec.className='cite-sec'; sec.textContent=x.section||x.source||'';
      sp.appendChild(num); sp.appendChild(sec);
      sp.title=tip; sp.dataset.tip=tip;
      c.appendChild(sp);
    });
    meta.appendChild(c);
  }
  return meta;
}

document.getElementById('composer').onsubmit = async (e)=>{
  e.preventDefault();
  const input=document.getElementById('q'); const q=input.value.trim(); if(!q) return;
  addUser(q); input.value='';
  await askStream(q);
};

loadConversations();
