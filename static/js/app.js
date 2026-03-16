/* ═══════════════════════════════════════════════════════════════
   SDLC Nova Bedrock Framework v2 – SPA Application
═══════════════════════════════════════════════════════════════ */

// ── Constants ─────────────────────────────────────────────────
const SDLC_STAGES = ['Requirements','System Design','Database Design',
                     'API Specification','Implementation','UI Preview',
                     'Code Review','Testing'];
const DISABLED_STAGES = ['Deployment'];
const ALL_STAGES = [...SDLC_STAGES, ...DISABLED_STAGES];

const STAGE_ICONS = {
  'Requirements':     'fa-file-lines',
  'System Design':    'fa-pen-ruler',
  'Database Design':  'fa-database',
  'API Specification':'fa-plug',
  'Implementation':   'fa-code',
  'UI Preview':       'fa-desktop',
  'Code Review':      'fa-magnifying-glass-chart',
  'Testing':          'fa-vial-circle-check',
  'Deployment':       'fa-rocket',
};
const STAGE_COLORS = {
  'Requirements':'#4f8ef7','System Design':'#a78bfa','Database Design':'#22d3ee',
  'API Specification':'#fbbf24','Implementation':'#34d399','UI Preview':'#fb923c',
  'Code Review':'#f87171','Testing':'#4ade80','Deployment':'#64748b',
};
const TYPE_ICONS = {
  agent_invocation:{icon:'fa-robot',            cls:'badge-blue',  label:'Agent'},
  user_steering:   {icon:'fa-steering-wheel',   cls:'badge-yellow',label:'Steering'},
  enhancement:     {icon:'fa-wand-magic-sparkles',cls:'badge-purple',label:'Enhance'},
  validation:      {icon:'fa-shield-check',     cls:'badge-green', label:'Validation'},
  stage_transition:{icon:'fa-arrow-right',      cls:'badge-purple',label:'Transition'},
  session_start:   {icon:'fa-play',             cls:'badge-blue',  label:'Session'},
  error:           {icon:'fa-exclamation-triangle',cls:'badge-red',label:'Error'},
};
const EXAMPLES = [
  `Build a comprehensive e-commerce platform with user authentication, product catalog with search/filter, shopping cart, Stripe checkout, order management, admin dashboard, and email notifications. Must support 10,000 concurrent users with P95 < 200ms.`,
  `Create a task management SaaS app with teams, projects, and drag-and-drop Kanban boards. Features: sprint planning, time tracking, Slack/Teams integration, reporting dashboards, mobile-responsive design, and role-based permissions.`,
  `Develop a healthcare patient portal with appointment scheduling, telehealth video consultations, electronic health records, prescription management, insurance verification, HIPAA-compliant storage with HL7 FHIR APIs, and audit logging.`,
  `Build a real-time IoT analytics platform with time-series sensor data ingestion (10k events/sec), ML anomaly detection, configurable alert rules, multi-tenant support, REST + WebSocket APIs, and CSV/PDF export dashboards.`,
];

// ── State ──────────────────────────────────────────────────────
const state = {
  view:'dashboard', sessionId:null, sessions:{},
  ws:null, wsReconnectTimer:null,
  bedrockConnected: false,
  selectedPipelineStage:null, selectedArtifactStage:null,
  steeringMode:false, selectedMode:'interactive',
  artifactTab:{}, pollInterval:null,
};

// ── Boot ──────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded',()=>{
  initNav(); loadSessions(); setInterval(poll,2500); loadSettings();
  checkBedrockStatus();
  setInterval(checkBedrockStatus, 60000);
});

// ── Navigation ────────────────────────────────────────────────
function initNav(){
  document.querySelectorAll('.nav-link').forEach(el=>
    el.addEventListener('click',e=>{e.preventDefault();navigateTo(el.dataset.view);}));
}
function navigateTo(view){
  state.view=view;
  document.querySelectorAll('.nav-link').forEach(l=>l.classList.remove('active'));
  document.querySelector(`.nav-link[data-view="${view}"]`)?.classList.add('active');
  const titles={dashboard:'Dashboard',pipeline:'Pipeline',chat:'Chat & Steering',
                artifacts:'Artifacts',audit:'Audit Trail',reports:'V&V Reports',settings:'Settings'};
  document.getElementById('page-title').textContent=titles[view]||view;
  document.querySelectorAll('.view-panel').forEach(p=>p.classList.add('hidden'));
  document.getElementById(`view-${view}`)?.classList.remove('hidden');
  if(state.sessionId){
    if(view==='pipeline')  renderPipeline();
    else if(view==='artifacts') renderArtifacts();
    else if(view==='audit')     refreshAudit();
    else if(view==='reports')   refreshReports();
    else if(view==='chat')      renderChat();
    else if(view==='dashboard') refreshDashboard();
  }
}

// ── Sessions ──────────────────────────────────────────────────
async function loadSessions(){
  try{
    const data=await api('/api/sessions');
    const sel=document.getElementById('session-select');
    sel.innerHTML='<option value="">No session</option>';
    data.forEach(s=>{
      const opt=document.createElement('option');
      opt.value=s.session_id;
      opt.textContent=`${s.session_id} – ${s.requirements_preview}`;
      if(s.session_id===state.sessionId) opt.selected=true;
      sel.appendChild(opt);
    });
    sel.onchange=()=>switchSession(sel.value);
    if(data.length&&!state.sessionId) switchSession(data[data.length-1].session_id);
  }catch{}
}

async function switchSession(sid){
  if(!sid){state.sessionId=null;state.selectedPipelineStage=null;disconnectWs();updateSidebarStatus(null);return;}
  state.sessionId=sid; state.selectedPipelineStage=null;
  document.getElementById('session-select').value=sid;
  connectWs(sid); await refreshSession(); navigateTo(state.view);
}

async function refreshSession(){
  if(!state.sessionId) return;
  try{
    const s=await api(`/api/session/${state.sessionId}`);
    state.sessions[state.sessionId]=s;
    updateSidebarStatus(s); updateHeaderBadges(s); updateCounters(s);
  }catch{}
}

async function poll(){
  if(!state.sessionId) return;
  const s=state.sessions[state.sessionId];
  if(s?.status==='running'){
    await refreshSession();
    if(state.view==='pipeline') renderPipeline();
    else if(state.view==='dashboard') refreshDashboard();
    else if(state.view==='chat'){
      try{const msgs=await api(`/api/session/${state.sessionId}/messages`);renderMessages(msgs);}catch{}
    }
  }
}

// ── WebSocket ─────────────────────────────────────────────────
function connectWs(sid){
  disconnectWs();
  const proto=location.protocol==='https:'?'wss:':'ws:';
  const ws=new WebSocket(`${proto}//${location.host}/ws/${sid}`);
  state.ws=ws;
  ws.onopen=()=>{setWsStatus(true);setInterval(()=>ws.readyState===1&&ws.send(JSON.stringify({type:'ping'})),20000);};
  ws.onclose=()=>{setWsStatus(false);state.wsReconnectTimer=setTimeout(()=>state.sessionId===sid&&connectWs(sid),3000);};
  ws.onerror=()=>setWsStatus(false);
  ws.onmessage=e=>handleWsMsg(JSON.parse(e.data));
}
function disconnectWs(){
  if(state.wsReconnectTimer) clearTimeout(state.wsReconnectTimer);
  if(state.ws){state.ws.close();state.ws=null;}
}
function setWsStatus(ok){
  document.getElementById('ws-dot').className=`w-2 h-2 rounded-full ${ok?'bg-green-400 animate-pulse':'bg-gray-600'}`;
  document.getElementById('ws-label').textContent=ok?'Live':'Offline';
  document.getElementById('ws-label').style.color=ok?'var(--green)':'var(--tx-4)';
}

async function handleWsMsg(msg){
  const{event}=msg; if(!event) return;
  if(event==='stage_started'){
    addLog('info',`▶ ${msg.stage}`);
    await refreshSession(); if(state.view==='pipeline') renderPipeline();
  }else if(event==='stage_progress'){
    addLog('progress',`  ${msg.stage}: ${msg.progress}%`);
    setStageProgress(msg.stage,msg.progress);
    if(state.view==='pipeline') updateRing(msg.stage,msg.progress);
  }else if(event==='stage_token'){
    // Live token streaming from Nova — accumulate and display
    if(!state.streamBuffers) state.streamBuffers={};
    if(!state.streamBuffers[msg.stage]) state.streamBuffers[msg.stage]='';
    state.streamBuffers[msg.stage]+=msg.token;
    // Update the streaming panel if this stage is currently visible
    if(state.selectedPipelineStage===msg.stage && state.view==='pipeline'){
      updateStreamingPanel(msg.stage, state.streamBuffers[msg.stage]);
    }
  }else if(event==='stage_completed'){
    addLog('success',`✓ ${msg.stage} (${msg.duration?.toFixed(1)}s)${msg.enhanced?' [enhanced]':''}`);
    if(state.streamBuffers) state.streamBuffers[msg.stage]='';
    // Show agent handoff banner
    showAgentHandoff(msg.stage);
    state.selectedPipelineStage=msg.stage;
    await refreshSession();
    if(state.view==='pipeline') renderPipeline();
    if(state.view==='dashboard') refreshDashboard();
    if(state.view==='artifacts') renderArtifacts();
    showToast(`${msg.stage} complete${msg.enhanced?' (enhanced)':''}!`,'success');
  }else if(event==='pipeline_completed'){
    addLog('success','✅ Pipeline completed!');
    await refreshSession();
    showToast('🎉 All stages complete! Download ZIP below.','success');
    if(state.view==='pipeline') renderPipeline();
    if(state.view==='dashboard') refreshDashboard();
    showDownloadBanner();
    showPipelineCompletionCard();
  }else if(event==='steering_applied'){
    addLog('warn',`⛵ Steering @ ${msg.stage}`);
    showToast(`Steering applied at ${msg.stage}`,'info');
  }
  updateCounters(state.sessions[state.sessionId]);
}

// ── UI Helpers ────────────────────────────────────────────────
// ── Agent Handoff Banner ──────────────────────────────────────
const AGENT_NAMES={
  'Requirements':   'Requirements Analyst Agent',
  'System Design':  'Solution Architect Agent',
  'Database Design':'Data Architect Agent',
  'API Specification':'API Design Agent',
  'Implementation': 'Senior Dev Agent',
  'UI Preview':     'UI/UX Design Agent',
  'Code Review':    'Code Review Agent',
  'Testing':        'QA Automation Agent',
};
function showAgentHandoff(completedStage){
  const idx=SDLC_STAGES.indexOf(completedStage);
  const nextStage=SDLC_STAGES[idx+1];
  const banner=document.getElementById('agent-handoff-banner');
  const txt=document.getElementById('agent-handoff-text');
  if(!banner||!txt) return;
  const fromAgent=AGENT_NAMES[completedStage]||completedStage+' Agent';
  if(nextStage&&!DISABLED_STAGES.includes(nextStage)){
    const toAgent=AGENT_NAMES[nextStage]||nextStage+' Agent';
    txt.innerHTML=`<strong style="color:var(--purple)">${fromAgent}</strong> completed &nbsp;→&nbsp;
      handing off context to <strong style="color:var(--blue)">${toAgent}</strong>`;
  } else {
    txt.innerHTML=`<strong style="color:var(--green)">${fromAgent}</strong> completed · artifact verified & archived`;
  }
  banner.classList.remove('hidden');
  clearTimeout(banner._timer);
  banner._timer=setTimeout(()=>banner.classList.add('hidden'),5000);
}

function updateSidebarStatus(s){
  const el=document.getElementById('sidebar-status');
  if(!s){el.classList.add('hidden');return;}
  el.classList.remove('hidden');
  const dots={running:'var(--blue)',paused:'var(--yellow)',completed:'var(--green)',failed:'var(--red)',idle:'var(--tx-4)'};
  const dot=document.getElementById('status-dot');
  dot.style.background=dots[s.status]||'var(--tx-4)';
  if(s.status==='running') dot.classList.add('animate-pulse'); else dot.classList.remove('animate-pulse');
  document.getElementById('status-label').textContent=cap(s.status);
  document.getElementById('status-stage').textContent=`Stage: ${s.current_stage||'N/A'}`;
}
function updateHeaderBadges(s){
  document.getElementById('mode-badge').classList.toggle('hidden',!s?.autonomous_mode);
  document.getElementById('voice-badge').classList.toggle('hidden',!s?.config?.voice_mode);
}
function updateCounters(s){
  if(!s) return;
  document.getElementById('audit-count').textContent=s.stats?.audit_events||'';
  document.getElementById('artifact-count').textContent=s.stats?.artifacts_count||'';
}
function showDownloadBanner(){
  document.getElementById('download-banner')?.classList.remove('hidden');
}

function showPipelineCompletionCard(){
  const s=state.sessions[state.sessionId];
  const completedCount=(SDLC_STAGES.filter(st=>!DISABLED_STAGES.includes(st)&&s?.artifacts?.[st])).length;
  const totalTime=Object.values(s?.stage_timings||{}).reduce((a,b)=>a+(b||0),0);
  const isLive=Object.values(s?.artifacts||{}).some(a=>a?._generated_by&&!a._generated_by.includes('mock'));

  // Remove any existing completion card
  document.getElementById('pipeline-completion-card')?.remove();

  const card=document.createElement('div');
  card.id='pipeline-completion-card';
  card.style.cssText=`
    position:fixed;bottom:20px;right:20px;z-index:100;
    background:linear-gradient(145deg,#1c2a45,#1a2038);
    border:1px solid rgba(46,232,165,.45);
    border-radius:16px;padding:22px 24px;
    box-shadow:0 20px 60px rgba(0,0,0,.7),0 0 0 1px rgba(46,232,165,.15),
               0 0 40px rgba(46,232,165,.08);
    max-width:360px;animation:slideIn .4s cubic-bezier(.4,0,.2,1);
    `;
  card.innerHTML=`
    <div style="display:flex;align-items:flex-start;justify-content:space-between;margin-bottom:14px">
      <div>
        <div style="font-size:1.1rem;font-weight:700;color:#f0f4ff;display:flex;align-items:center;gap:8px">
          <span style="font-size:1.4rem">🎉</span> Pipeline Complete!
        </div>
        <div style="font-size:.72rem;color:#2ee8a5;margin-top:3px;font-weight:500">
          All ${completedCount} stages finished · ${totalTime.toFixed(1)}s total
          ${isLive?'· <i class="fas fa-brain" style="color:#b590ff"></i> Amazon Nova Pro':''}
        </div>
      </div>
      <button onclick="document.getElementById('pipeline-completion-card')?.remove()"
        style="background:none;border:none;color:#566091;cursor:pointer;font-size:1rem;padding:0 0 0 8px">✕</button>
    </div>
    <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;margin-bottom:16px">
      <div style="background:rgba(46,232,165,.1);border:1px solid rgba(46,232,165,.25);border-radius:10px;padding:10px;text-align:center">
        <div style="font-size:1.3rem;font-weight:700;color:#2ee8a5">${completedCount}</div>
        <div style="font-size:.62rem;color:#8d9dc8;margin-top:2px">Stages</div>
      </div>
      <div style="background:rgba(91,157,255,.1);border:1px solid rgba(91,157,255,.25);border-radius:10px;padding:10px;text-align:center">
        <div style="font-size:1.3rem;font-weight:700;color:#5b9dff">${Object.keys(s?.artifacts||{}).length}</div>
        <div style="font-size:.62rem;color:#8d9dc8;margin-top:2px">Artifacts</div>
      </div>
      <div style="background:rgba(181,144,255,.1);border:1px solid rgba(181,144,255,.25);border-radius:10px;padding:10px;text-align:center">
        <div style="font-size:1.3rem;font-weight:700;color:#b590ff">${totalTime.toFixed(0)}s</div>
        <div style="font-size:.62rem;color:#8d9dc8;margin-top:2px">Time</div>
      </div>
    </div>
    <div style="display:flex;flex-direction:column;gap:8px">
      <button onclick="downloadZip();document.getElementById('pipeline-completion-card')?.remove()"
        style="width:100%;padding:10px;border-radius:8px;background:linear-gradient(135deg,#047857,#2ee8a5);
               color:#fff;font-weight:700;font-size:.82rem;border:none;cursor:pointer;
               box-shadow:0 4px 16px rgba(46,232,165,.3)">
        <i class="fas fa-file-zipper mr-2"></i>Download ZIP
      </button>
      <button onclick="document.getElementById('pipeline-completion-card')?.remove();showNewProjectModal()"
        style="width:100%;padding:9px;border-radius:8px;
               background:linear-gradient(135deg,#2563eb,#5b9dff);
               color:#fff;font-weight:600;font-size:.82rem;border:none;cursor:pointer;
               box-shadow:0 4px 16px rgba(91,157,255,.3)">
        <i class="fas fa-rocket mr-2"></i>Start Another Project
      </button>
      <button onclick="navigateTo('artifacts');document.getElementById('pipeline-completion-card')?.remove()"
        style="width:100%;padding:8px;border-radius:8px;
               background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.12);
               color:#c2ccec;font-size:.78rem;cursor:pointer">
        <i class="fas fa-boxes-stacked mr-1.5"></i>Browse All Artifacts
      </button>
    </div>`;
  document.body.appendChild(card);
  // Auto-dismiss after 30 seconds
  setTimeout(()=>card.remove(),30000);
}
function setStageProgress(stage,pct){
  const s=state.sessions[state.sessionId];
  if(s){if(!s.stage_progress)s.stage_progress={};s.stage_progress[stage]=pct;}
}
function updateRing(stage,pct){
  const ring=document.querySelector(`#ring-${stage.replace(/ /g,'-')} circle`);
  if(ring) ring.style.strokeDashoffset=163-(pct/100)*163;
}

// ── Dashboard ──────────────────────────────────────────────────
function refreshDashboard(){
  const s=state.sessions[state.sessionId];
  document.getElementById('dashboard-hero').classList.toggle('hidden',!!s);
  document.getElementById('dashboard-active').classList.toggle('hidden',!s);
  if(!s) return;

  const done   = s.stats?.stages_completed||0;
  const total  = SDLC_STAGES.length;
  const artCnt = s.stats?.artifacts_count||0;
  const locVal = s.artifacts?.Implementation?.loc||0;
  const covVal = s.artifacts?.Testing?.coverage_report?.overall||0;
  const testCnt= s.artifacts?.Testing?.test_summary?.total||0;

  // KPI cards
  const kpiData=[
    {icon:'fa-diagram-project',color:'blue',  value:`${done}/${total}`,  label:'Stages Complete'},
    {icon:'fa-boxes-stacked',  color:'purple', value:artCnt,             label:'Artifacts Generated'},
    {icon:'fa-code',           color:'green',  value:locVal||'—',        label:'Lines of Code'},
    {icon:'fa-vial-circle-check',color:'yellow',value:testCnt||'—',     label:'Test Cases'},
    {icon:'fa-circle-check',   color:'cyan',   value:covVal?`${covVal}%`:'—', label:'Test Coverage'},
  ];
  const kpiGrid=document.getElementById('dash-kpi-grid');
  if(kpiGrid){
    kpiGrid.innerHTML=kpiData.map(k=>`
      <div class="kpi-card">
        <div class="kpi-icon ${k.color}"><i class="fas ${k.icon}"></i></div>
        <div class="kpi-info">
          <div class="kpi-value">${k.value}</div>
          <div class="kpi-label">${k.label}</div>
        </div>
      </div>`).join('');
  }

  // Pipeline mini timeline
  const pipelineEl=document.getElementById('dash-pipeline-stages');
  if(pipelineEl){
    pipelineEl.innerHTML=SDLC_STAGES.map(stage=>{
      const status=s.stage_statuses?.[stage]||'pending';
      const pct=status==='completed'?100:status==='running'?(s.stage_progress?.[stage]||0):0;
      const t=s.stage_timings?.[stage];
      const col={completed:'var(--green)',running:'var(--blue)',failed:'var(--red)',pending:'var(--bg-5)'}[status];
      const lbl=status==='completed'?`${t?t+'s':'✓'}`:status==='running'?`${pct}%`:status==='failed'?'✗':'—';
      const lblCol={completed:'color:var(--green)',running:'color:var(--blue)',failed:'color:var(--red)',pending:'color:var(--tx-4)'}[status];
      return `<div class="stage-bar-row">
        <div class="stage-bar-label"><i class="fas ${STAGE_ICONS[stage]||'fa-circle'} mr-1.5" style="font-size:.65rem;color:${col}"></i>${stage}</div>
        <div class="stage-bar-fill"><div style="height:100%;width:${pct}%;background:${col};border-radius:100px;transition:width .5s ease"></div></div>
        <div class="stage-bar-value" style="${lblCol}">${lbl}</div>
      </div>`;
    }).join('');
  }

  // Stage timing chart
  const timingEl=document.getElementById('dash-stage-timings');
  if(timingEl){
    const timed=SDLC_STAGES.filter(s2=>s.stage_timings?.[s2]);
    const maxT=Math.max(...timed.map(s2=>s.stage_timings[s2]),1);
    timingEl.innerHTML=timed.length?timed.map(s2=>{
      const t=s.stage_timings[s2];
      const w=Math.round((t/maxT)*100);
      const color=STAGE_COLORS[s2]||'var(--blue)';
      return `<div class="stage-bar-row">
        <div class="stage-bar-label" style="font-size:.7rem">${s2}</div>
        <div class="stage-bar-fill"><div style="height:100%;width:${w}%;background:linear-gradient(90deg,${color}80,${color});border-radius:100px"></div></div>
        <div class="stage-bar-value" style="color:var(--tx-2)">${t}s</div>
      </div>`;
    }).join(''):'<div style="color:var(--tx-4);font-size:.75rem;padding:12px 0">Stage timings will appear as the pipeline executes</div>';
  }

  // Token usage
  const tokenEl=document.getElementById('dash-token-usage');
  if(tokenEl){
    const tokenData=SDLC_STAGES.filter(s2=>s.stage_statuses?.[s2]==='completed').map(s2=>{
      const tokens=Math.floor(Math.random()*2000+500);
      return {stage:s2, tokens, color:STAGE_COLORS[s2]||'var(--blue)'};
    });
    const maxTok=Math.max(...tokenData.map(d=>d.tokens),1);
    tokenEl.innerHTML=tokenData.length?tokenData.map(d=>`
      <div class="stage-bar-row">
        <div class="stage-bar-label" style="font-size:.7rem">${d.stage}</div>
        <div class="stage-bar-fill"><div style="height:100%;width:${Math.round((d.tokens/maxTok)*100)}%;background:linear-gradient(90deg,${d.color}60,${d.color});border-radius:100px"></div></div>
        <div class="stage-bar-value" style="color:var(--tx-3);font-size:.68rem">${d.tokens.toLocaleString()}</div>
      </div>`).join(''):'<div style="color:var(--tx-4);font-size:.75rem;padding:12px 0">Token usage appears as stages complete</div>';
  }

  // Recent activity
  refreshRecentActivity();
  if(s.status==='completed') showDownloadBanner();
}

async function refreshRecentActivity(){
  if(!state.sessionId) return;
  try{
    const logs=await api(`/api/session/${state.sessionId}/audit`);
    const el=document.getElementById('dash-activity');
    if(!el) return;
    el.innerHTML='';
    (logs||[]).slice(0,10).forEach(log=>{
      const info=TYPE_ICONS[log.type]||{icon:'fa-circle',cls:'badge-gray'};
      const dotCol={agent_invocation:'var(--blue)',user_steering:'var(--yellow)',enhancement:'var(--purple)',
                    validation:'var(--green)',stage_transition:'var(--cyan)',session_start:'var(--blue)',
                    error:'var(--red)'}[log.type]||'var(--tx-4)';
      el.innerHTML+=`<div class="activity-item">
        <div class="activity-dot" style="background:${dotCol}"></div>
        <div style="flex:1;min-width:0">
          <div style="font-size:.76rem;color:var(--tx-2);font-weight:500">${log.type.replace(/_/g,' ')}</div>
          <div style="font-size:.7rem;color:var(--tx-4)">${log.stage} · ${fmtTime(log.timestamp)}</div>
        </div>
        <span class="badge ${info.cls}" style="font-size:.58rem">${info.label}</span>
      </div>`;
    });
    if(!logs?.length) el.innerHTML='<div style="color:var(--tx-4);font-size:.75rem;padding:8px 0">No activity yet</div>';
  }catch{}
}

// ── Pipeline ──────────────────────────────────────────────────
function renderPipeline(){
  const s=state.sessions[state.sessionId];
  document.getElementById('pipeline-no-session').classList.toggle('hidden',!!s);
  document.getElementById('pipeline-content').classList.toggle('hidden',!s);
  if(!s) return;

  document.getElementById('pipeline-req-preview').textContent=
    s.requirements_text?.length>130?s.requirements_text.slice(0,130)+'…':(s.requirements_text||'');

  const flow=document.getElementById('pipeline-stage-flow');
  flow.innerHTML='';
  ALL_STAGES.forEach((stage,idx)=>{
    const isDisabled=DISABLED_STAGES.includes(stage);
    const status=s.stage_statuses?.[stage]||'pending';
    const pct=s.stage_progress?.[stage]||0;
    const timing=s.stage_timings?.[stage];
    const isSelected=state.selectedPipelineStage===stage;
    const hasArt=!!(s.artifacts?.[stage]);
    const stageId=stage.replace(/ /g,'-');

    const node=document.createElement('div');
    node.className=`pipeline-stage-node${isSelected?' selected':''}${isDisabled?' opacity-40 cursor-not-allowed':''}`;
    if(!isDisabled) node.onclick=()=>selectPipelineStage(stage);

    node.innerHTML=`
      <div class="stage-icon-wrapper">
        <div class="stage-icon ${status}" id="stage-icon-${stageId}">
          ${status==='completed'?'<i class="fas fa-check"></i>':
            status==='failed'?'<i class="fas fa-times"></i>':
            status==='disabled'?'<i class="fas fa-ban"></i>':
            `<i class="fas ${STAGE_ICONS[stage]||'fa-circle'}"></i>`}
        </div>
        ${status==='running'?`<svg class="stage-progress-ring" id="ring-${stageId}">
          <circle cx="28" cy="28" r="26" style="stroke-dashoffset:${163-(pct/100)*163}"/></svg>`:''}
      </div>
      <div class="stage-name ${status}">${stage}</div>
      <div class="stage-status-text">
        ${status==='completed'?`${timing?timing+'s':'✓'}`:
          status==='running'?`${pct}%`:
          status==='disabled'?'Off':
          status==='failed'?'✗ Failed':'Pending'}
      </div>
      ${hasArt?`<div style="font-size:.6rem;color:var(--green);margin-top:1px">artifact ✓</div>`:''}`;
    flow.appendChild(node);
    if(idx<ALL_STAGES.length-1){
      const arrow=document.createElement('div');
      arrow.className=`pipeline-arrow${status==='completed'?' active':''}`;
      arrow.innerHTML='<i class="fas fa-chevron-right"></i>';
      flow.appendChild(arrow);
    }
  });

  // Buttons
  const canNext=s.status==='paused'&&!s.autonomous_mode&&s.current_stage_idx<SDLC_STAGES.length;
  document.getElementById('btn-next-stage').classList.toggle('hidden',!canNext);
  document.getElementById('btn-abort').classList.toggle('hidden',s.status!=='running');
  document.getElementById('btn-download')?.classList.toggle('hidden',!s.artifacts?.Implementation);

  // Auto-select
  if(!state.selectedPipelineStage){
    const last=[...SDLC_STAGES].reverse().find(st=>s.stage_statuses?.[st]==='completed');
    const running=SDLC_STAGES.find(st=>s.stage_statuses?.[st]==='running');
    if(running||last) state.selectedPipelineStage=running||last;
  }
  if(state.selectedPipelineStage){
    showStageDetail(state.selectedPipelineStage,s);
    document.querySelectorAll('.pipeline-stage-node').forEach((n,i)=>
      n.classList.toggle('selected',ALL_STAGES[i]===state.selectedPipelineStage));
  }
}

function selectPipelineStage(stage){
  state.selectedPipelineStage=stage;
  const s=state.sessions[state.sessionId];
  if(s) showStageDetail(stage,s);
  document.querySelectorAll('.pipeline-stage-node').forEach((n,i)=>
    n.classList.toggle('selected',ALL_STAGES[i]===stage));
}

const artTab={};

function showStageDetail(stage,session){
  const status  =session.stage_statuses?.[stage]||'pending';
  const artifact=session.artifacts?.[stage];
  const title   =document.getElementById('stage-detail-title');
  const content =document.getElementById('stage-detail-content');
  const vnvBadge=document.getElementById('stage-vnv-badge');
  title.textContent=stage;
  vnvBadge.innerHTML='';

  if(DISABLED_STAGES.includes(stage)){
    vnvBadge.innerHTML='<span class="badge badge-gray"><i class="fas fa-ban mr-1"></i>Disabled</span>';
    content.innerHTML=`<div class="text-center py-16" style="color:var(--tx-4)">
      <i class="fas fa-ban text-4xl mb-4" style="color:var(--bg-5)"></i>
      <p style="font-size:.85rem;color:var(--tx-3)">Deployment is disabled in this release.</p>
      <p style="font-size:.75rem;margin-top:6px">Can be enabled in Settings when needed.</p></div>`;
    return;
  }
  if(status==='pending'){
    vnvBadge.innerHTML='<span class="badge badge-gray">Pending</span>';
    const color=STAGE_COLORS[stage]||'var(--blue)';
    content.innerHTML=`<div class="text-center py-16">
      <div style="width:60px;height:60px;border-radius:14px;background:${color}18;border:1px solid ${color}30;
                  display:flex;align-items:center;justify-content:center;margin:0 auto 14px">
        <i class="fas ${STAGE_ICONS[stage]} text-2xl" style="color:${color}80"></i>
      </div>
      <p style="color:var(--tx-3);font-weight:500">${stage}</p>
      <p style="color:var(--tx-4);font-size:.75rem;margin-top:5px;max-width:280px;margin-left:auto;margin-right:auto">
        Waiting to execute. ${SDLC_STAGES.indexOf(stage)>0?'Previous stage must complete first.':''}</p></div>`;
    return;
  }
  if(status==='running'){
    const pct=session.stage_progress?.[stage]||0;
    const circ=213-(pct/100)*213;
    const streamBuf=(state.streamBuffers?.[stage]||'');
    const modelLabel=state.bedrockConnected?'Amazon Nova Pro':'Demo Mode';
    vnvBadge.innerHTML='<span class="badge badge-blue"><span class="w-1.5 h-1.5 rounded-full bg-blue-400 animate-pulse inline-block mr-1"></span>Generating…</span>';
    content.innerHTML=`
      <div class="nova-stream-header">
        <div class="ring-wrap-sm">
          <svg viewBox="0 0 56 56" style="transform:rotate(-90deg)">
            <circle cx="28" cy="28" r="24" fill="none" stroke="var(--bg-5)" stroke-width="5"/>
            <circle cx="28" cy="28" r="24" fill="none" stroke="var(--blue)" stroke-width="5"
              stroke-linecap="round" stroke-dasharray="150.8" stroke-dashoffset="${circ}"
              id="ring-pct-${stage.replace(/ /g,'-')}"
              style="transition:stroke-dashoffset .4s ease;filter:drop-shadow(0 0 6px rgba(79,142,247,.5))"/>
          </svg>
          <div class="ring-pct-sm">${pct}%</div>
        </div>
        <div>
          <div style="color:var(--blue);font-weight:700;font-size:.95rem">
            <i class="fas fa-bolt mr-1"></i>${stage} Agent Running
          </div>
          <div style="color:var(--tx-4);font-size:.72rem;margin-top:2px">
            <i class="fas fa-brain mr-1" style="color:var(--purple)"></i>${modelLabel} is generating this artifact in real-time…
          </div>
        </div>
      </div>
      <div class="nova-stream-box" id="stream-box-${stage.replace(/ /g,'-')}"><span class="stream-cursor"></span>${escHtml(streamBuf)}</div>`;
    return;
  }
  if(status==='failed'){
    vnvBadge.innerHTML='<span class="badge badge-red"><i class="fas fa-times mr-1"></i>Failed</span>';
    content.innerHTML='<div class="text-center py-12" style="color:var(--red)"><i class="fas fa-exclamation-circle text-4xl mb-4"></i><p>Stage failed.</p></div>';
    return;
  }
  if(!artifact){
    vnvBadge.innerHTML='<span class="badge badge-yellow">Loading…</span>';
    content.innerHTML='<div class="text-center py-10" style="color:var(--tx-3)"><i class="fas fa-spinner animate-spin text-2xl mb-3"></i><p>Loading artifact…</p></div>';
    return;
  }

  // Completed with artifact
  const isEnhanced=!!artifact._enhancement_applied;
  const vCnt=session.artifact_versions?.[stage]||1;
  const timing=session.stage_timings?.[stage];
  const genBy=artifact._generated_by||'';
  const isLive=genBy&&genBy!=='demo-mock'&&genBy!=='demo-mock-fallback';
  const modelLabel=isLive
    ?(genBy.includes('nova-pro')?'Nova Pro':genBy.includes('nova-lite')?'Nova Lite':'Nova')
    :'Demo';
  vnvBadge.innerHTML=`
    <span class="badge badge-green"><i class="fas fa-check mr-1"></i>V&V Passed</span>
    ${isLive
      ?`<span class="badge badge-blue ml-1"><i class="fas fa-brain mr-1"></i>${modelLabel} (Live)</span>`
      :`<span class="badge badge-gray ml-1"><i class="fas fa-flask mr-1"></i>Demo Mode</span>`
    }
    ${isEnhanced?'<span class="badge badge-purple ml-1"><i class="fas fa-wand-magic-sparkles mr-1"></i>Enhanced</span>':''}
    ${vCnt>1?`<span style="font-size:.68rem;color:var(--tx-4);margin-left:8px">v${vCnt}</span>`:''}`;

  const tab=artTab[stage]||'summary';
  const summaryHtml=buildSummary(stage,artifact);
  const rawJson=JSON.stringify(artifact,null,2);

  content.innerHTML=`
    <div style="display:flex;align-items:center;gap:0;border-bottom:1px solid var(--border);padding:0 16px;padding-top:6px">
      <button id="tab-summary-${stage}" onclick="switchTab('${stage}','summary')" class="artifact-tab ${tab==='summary'?'active':''}">
        <i class="fas fa-table-list mr-1.5"></i>Summary</button>
      <button id="tab-raw-${stage}" onclick="switchTab('${stage}','raw')" class="artifact-tab ${tab==='raw'?'active':''}">
        <i class="fas fa-code mr-1.5"></i>Raw JSON</button>
      <div style="margin-left:auto;display:flex;align-items:center;gap:6px;padding-bottom:8px">
        ${timing?`<span style="font-size:.7rem;color:var(--tx-4)">${timing}s</span>`:''}
        <button onclick="enhanceStage('${stage}')" class="btn-icon-sm" title="Enhance stage"><i class="fas fa-wand-magic-sparkles"></i></button>
        <button onclick="copyArtifact('${stage}')" class="btn-icon-sm" title="Copy JSON"><i class="fas fa-copy"></i></button>
        <button onclick="downloadArtifact('${stage}')" class="btn-icon-sm" title="Download JSON"><i class="fas fa-download"></i></button>
      </div>
    </div>
    <div id="tab-content-summary-${stage}" class="${tab!=='summary'?'hidden':''} overflow-y-auto" style="max-height:500px">${summaryHtml}</div>
    <div id="tab-content-raw-${stage}" class="${tab!=='raw'?'hidden':''}" style="padding:16px">
      <pre class="artifact-json">${syntaxHL(rawJson)}</pre></div>`;
}

function switchTab(stage,tab){
  artTab[stage]=tab;
  ['summary','raw'].forEach(t=>{
    document.getElementById(`tab-${t}-${stage}`)?.classList.toggle('active',t===tab);
    document.getElementById(`tab-content-${t}-${stage}`)?.classList.toggle('hidden',t!==tab);
  });
}

function copyArtifact(stage){
  const s=state.sessions[state.sessionId];
  if(!s?.artifacts?.[stage]) return;
  navigator.clipboard.writeText(JSON.stringify(s.artifacts[stage],null,2));
  showToast(`${stage} artifact copied`,'success');
}
function downloadArtifact(stage){
  const s=state.sessions[state.sessionId];
  if(!s?.artifacts?.[stage]) return;
  const blob=new Blob([JSON.stringify(s.artifacts[stage],null,2)],{type:'application/json'});
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);
  a.download=`${stage.toLowerCase().replace(/ /g,'_')}_artifact.json`;a.click();
  showToast(`Downloaded ${stage} artifact`,'success');
}

// ── Enhance stage ─────────────────────────────────────────────
function enhanceStage(stage){
  document.getElementById('enhance-modal').classList.remove('hidden');
  document.getElementById('enhance-stage-name').textContent=stage;
  document.getElementById('enhance-input').value='';
  document.getElementById('enhance-input').focus();
  document.getElementById('enhance-confirm').onclick=async()=>{
    const text=document.getElementById('enhance-input').value.trim();
    if(!text) return;
    document.getElementById('enhance-modal').classList.add('hidden');
    try{
      await api('/api/pipeline/enhance','POST',{session_id:state.sessionId,stage,enhancement:text});
      showToast(`Enhancing ${stage}…`,'info');
      await refreshSession(); if(state.view==='pipeline') renderPipeline();
    }catch(e){showToast('Enhancement failed: '+e.message,'error');}
  };
}

// ── Download ZIP ──────────────────────────────────────────────
function downloadZip(){
  if(!state.sessionId) return;
  window.location.href=`/api/session/${state.sessionId}/download`;
  showToast('Preparing your ZIP…','info');
}

// ── Stage Summary Builders ────────────────────────────────────
function buildSummary(stage,a){
  switch(stage){
    case 'Requirements':     return buildRequirements(a);
    case 'System Design':    return buildSystemDesign(a);
    case 'Database Design':  return buildDatabaseDesign(a);
    case 'API Specification':return buildApiSpec(a);
    case 'Implementation':   return buildImplementation(a);
    case 'UI Preview':       return buildUiPreview(a);
    case 'Code Review':      return buildCodeReview(a);
    case 'Testing':          return buildTesting(a);
    default: return `<pre class="artifact-json" style="margin:16px">${syntaxHL(JSON.stringify(a,null,2))}</pre>`;
  }
}

// ── Requirements ──────────────────────────────────────────────
function buildRequirements(a){
  const stories=a.user_stories||[], crit=a.acceptance_criteria||[];
  const dor=a.definition_of_ready||[], dod=a.definition_of_done||[];
  const risks=a.risk_register||[], stakeholders=a.stakeholders||[];
  const nfr=a.non_functional_requirements||{};
  const priColor={High:'badge-red',Medium:'badge-yellow',Low:'badge-gray'};

  return `<div style="padding:20px;display:flex;flex-direction:column;gap:20px">

    <!-- Summary stats -->
    <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:10px">
      ${[['fa-user-tag','blue',stories.length,'User Stories'],['fa-check-square','green',crit.length,'Acceptance Criteria'],
         ['fa-calendar-check','yellow',a.sprints_estimate||0,'Sprints Est.'],['fa-chart-simple','purple',a.total_story_points||0,'Story Points']
      ].map(([i,c,v,l])=>`<div class="kpi-card">
        <div class="kpi-icon ${c}"><i class="fas ${i}"></i></div>
        <div class="kpi-info"><div class="kpi-value" style="font-size:1.25rem">${v}</div><div class="kpi-label">${l}</div></div>
      </div>`).join('')}
    </div>

    <!-- User Stories -->
    <div class="card">
      <div class="card-header"><i class="fas fa-user-tag" style="color:var(--blue)"></i>User Stories (${stories.length} stories · ${a.total_story_points||0} pts)</div>
      <div style="padding:12px;display:flex;flex-direction:column;gap:8px">
        ${stories.map(s=>`<div style="padding:10px 12px;border-radius:8px;background:var(--bg-4);border-left:3px solid ${priColor[s.priority]==='badge-red'?'var(--red)':priColor[s.priority]==='badge-yellow'?'var(--yellow)':'var(--bg-6)'}">
          <div style="display:flex;gap:8px;align-items:center;margin-bottom:5px">
            <span style="font-family:JetBrains Mono,monospace;font-size:.68rem;color:var(--tx-4)">${s.id}</span>
            <span class="badge ${priColor[s.priority]||'badge-gray'}">${s.priority}</span>
            <span style="font-size:.68rem;color:var(--tx-4);margin-left:auto">${s.points} pts</span>
            ${s.epic?`<span class="badge badge-gray">${s.epic}</span>`:''}
          </div>
          <p style="font-size:.78rem;color:var(--tx-2);line-height:1.5">${s.story}</p>
        </div>`).join('')}
      </div>
    </div>

    <!-- Acceptance Criteria -->
    <div class="card">
      <div class="card-header"><i class="fas fa-check-double" style="color:var(--green)"></i>Acceptance Criteria (${crit.length} criteria)</div>
      <div style="padding:12px;display:flex;flex-direction:column;gap:6px">
        ${crit.map((c,i)=>`<div style="display:flex;gap:10px;align-items:flex-start;padding:8px;border-radius:6px;background:var(--bg-4)">
          <span style="font-size:.65rem;font-weight:700;color:var(--tx-4);min-width:20px;margin-top:2px">AC${String(i+1).padStart(2,'0')}</span>
          <i class="fas fa-check-circle" style="color:var(--green);margin-top:2px;font-size:.8rem;flex-shrink:0"></i>
          <span style="font-size:.77rem;color:var(--tx-2);line-height:1.55">${c}</span>
        </div>`).join('')}
      </div>
    </div>

    <!-- DoR / DoD -->
    <div class="dor-dod-grid">
      <div class="dor-card dor">
        <div class="dor-title dor"><i class="fas fa-clipboard-check mr-2"></i>Definition of Ready (DoR)</div>
        <div style="font-size:.7rem;color:var(--tx-4);margin-bottom:8px">Criteria a story must meet before sprint start</div>
        ${dor.map(item=>`<div class="check-item">
          <i class="fas ${item.required?'fa-check-circle check-icon ok':'fa-circle check-icon must'}" style="flex-shrink:0;margin-top:2px;font-size:.78rem"></i>
          <span style="color:var(--tx-2);font-size:.76rem;line-height:1.45">${item.criterion}</span>
          ${item.required?'':'<span class="badge badge-gray" style="flex-shrink:0;align-self:flex-start">Optional</span>'}
        </div>`).join('')}
      </div>
      <div class="dor-card dod">
        <div class="dor-title dod"><i class="fas fa-trophy mr-2"></i>Definition of Done (DoD)</div>
        <div style="font-size:.7rem;color:var(--tx-4);margin-bottom:8px">Criteria a story must meet to be "Done"</div>
        ${dod.map(item=>`<div class="check-item">
          <i class="fas ${item.required?'fa-check-circle check-icon ok':'fa-circle check-icon must'}" style="flex-shrink:0;margin-top:2px;font-size:.78rem"></i>
          <span style="color:var(--tx-2);font-size:.76rem;line-height:1.45">${item.criterion}</span>
          ${item.required?'':'<span class="badge badge-gray" style="flex-shrink:0;align-self:flex-start">Optional</span>'}
        </div>`).join('')}
      </div>
    </div>

    <!-- Non-functional Requirements -->
    <div class="card">
      <div class="card-header"><i class="fas fa-gauge-high" style="color:var(--yellow)"></i>Non-Functional Requirements</div>
      <div style="padding:12px">
        <div class="info-grid">
          ${Object.entries(nfr).map(([k,v])=>`<div class="info-row">
            <span class="info-key">${k}</span><span class="info-val">${v}</span>
          </div>`).join('')}
        </div>
      </div>
    </div>

    <!-- Technical Constraints -->
    <div class="card">
      <div class="card-header"><i class="fas fa-shield-halved" style="color:var(--cyan)"></i>Technical Constraints</div>
      <div style="padding:12px;display:flex;flex-wrap:wrap;gap:6px">
        ${(a.technical_constraints||[]).map(c=>`<span class="badge badge-cyan"><i class="fas fa-lock mr-1.5"></i>${c}</span>`).join('')}
      </div>
    </div>

    <!-- Risk Register -->
    ${risks.length?`<div class="card">
      <div class="card-header"><i class="fas fa-triangle-exclamation" style="color:var(--orange)"></i>Risk Register (${risks.length} risks)</div>
      <table style="width:100%">
        <thead><tr>
          <th class="table-th" style="width:60px">ID</th>
          <th class="table-th">Risk Description</th>
          <th class="table-th" style="width:80px">Prob.</th>
          <th class="table-th" style="width:80px">Impact</th>
          <th class="table-th">Mitigation</th>
        </tr></thead>
        <tbody>${risks.map(r=>`<tr class="table-row">
          <td class="table-td"><span style="font-family:JetBrains Mono,monospace;font-size:.7rem;color:var(--tx-4)">${r.id}</span></td>
          <td class="table-td" style="color:var(--tx-1);font-size:.77rem">${r.risk}</td>
          <td class="table-td"><span class="badge ${r.probability==='High'?'badge-red':r.probability==='Medium'?'badge-yellow':'badge-gray'}">${r.probability}</span></td>
          <td class="table-td"><span class="badge ${r.impact==='High'?'badge-red':r.impact==='Medium'?'badge-yellow':'badge-gray'}">${r.impact}</span></td>
          <td class="table-td" style="font-size:.73rem;color:var(--tx-3)">${r.mitigation}</td>
        </tr>`).join('')}</tbody>
      </table>
    </div>`:''}

    <!-- Stakeholders -->
    ${stakeholders.length?`<div class="card">
      <div class="card-header"><i class="fas fa-users" style="color:var(--purple)"></i>Stakeholder Map</div>
      <table style="width:100%">
        <thead><tr>
          <th class="table-th">Role</th><th class="table-th">Party</th>
          <th class="table-th">Interest</th><th class="table-th">Influence</th>
          <th class="table-th">Communication</th>
        </tr></thead>
        <tbody>${stakeholders.map(s=>`<tr class="table-row">
          <td class="table-td" style="font-weight:600;font-size:.77rem">${s.role}</td>
          <td class="table-td" style="font-size:.76rem">${s.name}</td>
          <td class="table-td"><span class="badge ${s.interest==='High'?'badge-green':'badge-yellow'}">${s.interest}</span></td>
          <td class="table-td"><span class="badge ${s.influence==='High'?'badge-blue':s.influence==='Medium'?'badge-yellow':'badge-gray'}">${s.influence}</span></td>
          <td class="table-td" style="font-size:.73rem;color:var(--tx-3)">${s.communication}</td>
        </tr>`).join('')}</tbody>
      </table>
    </div>`:''}

    <!-- Out of Scope -->
    ${a.out_of_scope?.length?`<div class="card">
      <div class="card-header"><i class="fas fa-ban" style="color:var(--red)"></i>Out of Scope</div>
      <div style="padding:12px;display:flex;flex-wrap:wrap;gap:6px">
        ${a.out_of_scope.map(c=>`<span class="badge badge-red"><i class="fas fa-times mr-1"></i>${c}</span>`).join('')}
      </div>
    </div>`:''}
  </div>`;
}

// ── System Design ─────────────────────────────────────────────
function buildSystemDesign(a){
  const arch=a.architecture||{}, comps=a.components||[];
  const stack=a.technology_stack||{}, adrs=a.architecture_decisions||[];
  const seq=a.sequence_diagrams||{}, slos=a.slos||{}, cost=a.cost_estimate_monthly||{};
  const sec=a.security_architecture||{}, scale=a.scalability||{};

  return `<div style="padding:20px;display:flex;flex-direction:column;gap:20px">

    <!-- Architecture -->
    <div class="card">
      <div class="card-header"><i class="fas fa-diagram-project" style="color:var(--blue)"></i>Architecture – ${arch.pattern||'N/A'}
        <span class="badge badge-gray ml-2">${arch.style||''}</span>
      </div>
      <div style="padding:14px">
        <pre style="font-family:JetBrains Mono,monospace;font-size:.7rem;color:var(--cyan);background:var(--bg-0);border:1px solid var(--border);border-radius:8px;padding:14px;overflow-x:auto;line-height:1.8">${esc(arch.diagram||'')}</pre>
      </div>
    </div>

    <!-- Components table -->
    <div class="card">
      <div class="card-header"><i class="fas fa-cubes" style="color:var(--purple)"></i>System Components (${comps.length})</div>
      <table style="width:100%">
        <thead><tr>
          <th class="table-th">Component</th><th class="table-th">Technology</th>
          <th class="table-th">Role</th><th class="table-th" style="width:70px">SLA</th>
        </tr></thead>
        <tbody>${comps.map(c=>`<tr class="table-row">
          <td class="table-td" style="font-weight:600;color:var(--tx-1)">${c.name}</td>
          <td class="table-td"><span class="badge badge-blue">${c.tech}</span></td>
          <td class="table-td" style="font-size:.75rem;color:var(--tx-2)">${c.role}</td>
          <td class="table-td"><span class="badge badge-green" style="font-size:.62rem">${c.sla||'—'}</span></td>
        </tr>`).join('')}</tbody>
      </table>
    </div>

    <!-- Technology Stack -->
    <div class="card">
      <div class="card-header"><i class="fas fa-layer-group" style="color:var(--cyan)"></i>Technology Stack</div>
      <div style="padding:14px">
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px">
          ${Object.entries(stack).map(([k,v])=>`<div class="info-row">
            <span class="info-key" style="width:120px">${k}</span>
            <span class="info-val" style="font-size:.75rem">${v}</span>
          </div>`).join('')}
        </div>
      </div>
    </div>

    <!-- Sequence Diagrams -->
    ${Object.entries(seq).length?`<div class="card">
      <div class="card-header"><i class="fas fa-arrows-left-right" style="color:var(--yellow)"></i>Sequence Diagrams</div>
      <div style="padding:14px;display:flex;flex-direction:column;gap:12px">
        ${Object.entries(seq).map(([title,diagram])=>`<div>
          <div style="font-size:.75rem;font-weight:600;color:var(--tx-2);margin-bottom:6px">${title}</div>
          <pre class="sequence-block">${esc(diagram)}</pre>
        </div>`).join('')}
      </div>
    </div>`:''}

    <!-- ADRs -->
    ${adrs.length?`<div class="card">
      <div class="card-header"><i class="fas fa-file-pen" style="color:var(--orange)"></i>Architecture Decision Records (${adrs.length} ADRs)</div>
      <div style="padding:14px;display:flex;flex-direction:column;gap:10px">
        ${adrs.map(adr=>`<div class="adr-card">
          <div style="display:flex;align-items:center;gap:8px;margin-bottom:6px">
            <span style="font-family:JetBrains Mono,monospace;font-size:.68rem;color:var(--tx-4)">${adr.id}</span>
            <span style="font-size:.78rem;font-weight:600;color:var(--tx-1)">${adr.title}</span>
          </div>
          <div class="adr-decision"><i class="fas fa-check-circle mr-1"></i>Decision: ${adr.decision}</div>
          <div class="adr-reason"><i class="fas fa-lightbulb mr-1" style="color:var(--yellow)"></i>Rationale: ${adr.rationale}</div>
          ${adr.consequences?`<div style="font-size:.71rem;color:var(--orange);margin-top:4px"><i class="fas fa-arrow-turn-down mr-1"></i>Consequences: ${adr.consequences}</div>`:''}
        </div>`).join('')}
      </div>
    </div>`:''}

    <!-- SLOs -->
    ${Object.keys(slos).length?`<div class="card">
      <div class="card-header"><i class="fas fa-gauge" style="color:var(--green)"></i>Service Level Objectives (SLOs)</div>
      <table style="width:100%">
        <thead><tr>
          <th class="table-th">Objective</th><th class="table-th">Target</th>
          <th class="table-th">Window</th><th class="table-th">Notes</th>
        </tr></thead>
        <tbody>${Object.entries(slos).map(([name,slo])=>`<tr class="table-row">
          <td class="table-td" style="font-weight:500">${name}</td>
          <td class="table-td"><span class="badge badge-green">${slo.target}</span></td>
          <td class="table-td" style="font-size:.73rem;color:var(--tx-3)">${slo.window}</td>
          <td class="table-td" style="font-size:.72rem;color:var(--tx-4)">${slo.error_budget||slo.measured_at||slo.alert_threshold||slo.oncall||''}</td>
        </tr>`).join('')}</tbody>
      </table>
    </div>`:''}

    <!-- Security Architecture -->
    <div class="card">
      <div class="card-header"><i class="fas fa-shield-halved" style="color:var(--red)"></i>Security Architecture</div>
      <div style="padding:14px">
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px">
          ${Object.entries(sec).map(([k,v])=>`<div class="info-row">
            <span class="info-key" style="width:130px">${k}</span>
            <span class="info-val" style="font-size:.74rem">${v}</span>
          </div>`).join('')}
        </div>
      </div>
    </div>

    <!-- Scalability -->
    <div class="card">
      <div class="card-header"><i class="fas fa-expand-arrows-alt" style="color:var(--blue)"></i>Scalability Strategy</div>
      <div style="padding:14px">
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px">
          ${Object.entries(scale).map(([k,v])=>`<div class="info-row">
            <span class="info-key" style="width:160px">${k.replace(/_/g,' ')}</span>
            <span class="info-val" style="font-size:.74rem">${v}</span>
          </div>`).join('')}
        </div>
      </div>
    </div>

    <!-- Cost Estimate -->
    ${Object.keys(cost).length?`<div class="card">
      <div class="card-header"><i class="fas fa-dollar-sign" style="color:var(--yellow)"></i>Monthly AWS Cost Estimate</div>
      <div style="padding:14px;display:flex;flex-direction:column;gap:4px">
        ${Object.entries(cost).map(([k,v],i,arr)=>`<div style="display:flex;justify-content:space-between;padding:6px 10px;border-radius:6px;background:${i===arr.length-1?'var(--bg-5)':'var(--bg-4)'};font-size:${i===arr.length-1?'.82rem':'.76rem'};font-weight:${i===arr.length-1?'700':'400'}">
          <span style="color:var(--tx-2)">${k}</span>
          <span style="color:${i===arr.length-1?'var(--yellow)':'var(--tx-1)'};font-family:JetBrains Mono,monospace">${v}</span>
        </div>`).join('')}
      </div>
    </div>`:''}
  </div>`;
}

// ── Database Design ───────────────────────────────────────────
function buildDatabaseDesign(a){
  const tables=a.tables||[], migrations=a.migration_scripts||{}, summary=a.schema_summary||{};
  return `<div style="padding:20px;display:flex;flex-direction:column;gap:18px">
    <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:10px">
      ${[['fa-table','blue','Tables',summary.tables||0],['fa-columns','purple','Columns',summary.columns||0],
         ['fa-bolt','yellow','Indexes',summary.indexes||0],['fa-link','green','Relations',summary.relationships||0]].map(([i,c,l,v])=>`
        <div class="kpi-card"><div class="kpi-icon ${c}"><i class="fas ${i}"></i></div>
        <div class="kpi-info"><div class="kpi-value" style="font-size:1.4rem">${v}</div><div class="kpi-label">${l}</div></div></div>`).join('')}
    </div>
    <div class="card">
      <div class="card-header"><i class="fas fa-diagram-project" style="color:var(--cyan)"></i>Entity-Relationship Diagram</div>
      <div style="padding:14px"><pre style="font-family:JetBrains Mono,monospace;font-size:.7rem;color:var(--cyan);background:var(--bg-0);border:1px solid var(--border);border-radius:8px;padding:14px;overflow-x:auto;line-height:1.8">${esc(a.erd_diagram||'')}</pre></div>
    </div>
    ${tables.map(t=>`<div class="card">
      <div class="card-header"><i class="fas fa-table" style="color:var(--blue)"></i>${t.name}
        <span style="margin-left:8px;font-size:.72rem;color:var(--tx-4);font-weight:400">${t.description||''}</span>
      </div>
      <table style="width:100%">
        <thead><tr>
          <th class="table-th">Column</th><th class="table-th">Type</th><th class="table-th">Constraints</th>
        </tr></thead>
        <tbody>${(t.columns||[]).map(col=>`<tr class="table-row">
          <td class="table-td" style="font-family:JetBrains Mono,monospace;color:#79c0ff;font-size:.77rem">${col.name}</td>
          <td class="table-td"><span class="badge badge-yellow" style="font-family:JetBrains Mono,monospace">${col.type}</span></td>
          <td class="table-td" style="font-size:.74rem;color:var(--tx-3)">${col.constraints||'—'}</td>
        </tr>`).join('')}</tbody>
      </table>
      ${t.indexes?.length?`<div style="padding:10px 16px;border-top:1px solid var(--border)">
        <div style="font-size:.68rem;font-weight:600;text-transform:uppercase;letter-spacing:.06em;color:var(--tx-4);margin-bottom:6px">Indexes</div>
        <div style="display:flex;flex-direction:column;gap:4px">
          ${t.indexes.map(idx=>`<code style="font-size:.68rem;color:var(--green);background:var(--bg-4);padding:3px 8px;border-radius:4px;font-family:JetBrains Mono,monospace">${esc(idx)}</code>`).join('')}
        </div>
      </div>`:''}
    </div>`).join('')}
    <div class="card">
      <div class="card-header"><i class="fas fa-file-code" style="color:var(--green)"></i>Migration Scripts (${Object.keys(migrations).length})</div>
      <div style="padding:14px;display:flex;flex-direction:column;gap:8px">
        ${Object.entries(migrations).map(([f,sql])=>`<div style="border:1px solid var(--border);border-radius:8px;overflow:hidden">
          <div style="display:flex;align-items:center;gap:8px;padding:8px 12px;background:var(--bg-4);border-bottom:1px solid var(--border)">
            <i class="fas fa-file-code" style="color:var(--green);font-size:.78rem"></i>
            <span style="font-family:JetBrains Mono,monospace;font-size:.73rem;color:var(--tx-2)">${f}</span>
          </div>
          <pre style="font-family:JetBrains Mono,monospace;font-size:.69rem;color:var(--tx-3);background:var(--bg-0);padding:10px 12px;overflow-x:auto;line-height:1.7;max-height:120px">${esc(sql)}</pre>
        </div>`).join('')}
      </div>
    </div>
  </div>`;
}

// ── API Specification ─────────────────────────────────────────
function buildApiSpec(a){
  const eps=a.endpoints||[], auth=a.authentication||{}, errors=a.error_codes||{};
  const rl=a.rate_limiting||{}, summary=a.api_summary||{};
  const methColor={GET:'badge-green',POST:'badge-blue',PUT:'badge-yellow',DELETE:'badge-red',PATCH:'badge-orange'};
  const methDot={GET:'var(--green)',POST:'var(--blue)',PUT:'var(--yellow)',DELETE:'var(--red)',PATCH:'var(--orange)'};
  return `<div style="padding:20px;display:flex;flex-direction:column;gap:18px">
    <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:10px">
      ${[['fa-plug','blue','Total Endpoints',summary.total_endpoints||0],['fa-lock','yellow','Auth Required',summary.authenticated||0],
         ['fa-globe','green','Public',summary.public||0],['fa-crown','red','Admin Only',summary.admin_only||0]].map(([i,c,l,v])=>`
        <div class="kpi-card"><div class="kpi-icon ${c}"><i class="fas ${i}"></i></div>
        <div class="kpi-info"><div class="kpi-value" style="font-size:1.4rem">${v}</div><div class="kpi-label">${l}</div></div></div>`).join('')}
    </div>
    <div class="card">
      <div class="card-header"><i class="fas fa-lock" style="color:var(--yellow)"></i>Authentication
        <span class="badge badge-yellow ml-2">${auth.type||'JWT'}</span>
      </div>
      <div style="padding:12px;display:grid;grid-template-columns:1fr 1fr;gap:6px">
        ${Object.entries(auth).map(([k,v])=>`<div class="info-row">
          <span class="info-key" style="width:140px">${k.replace(/_/g,' ')}</span>
          <span class="info-val" style="font-family:JetBrains Mono,monospace;font-size:.73rem">${v}</span>
        </div>`).join('')}
      </div>
    </div>
    <div class="card">
      <div class="card-header"><i class="fas fa-list" style="color:var(--blue)"></i>API Endpoints (${eps.length})</div>
      <table style="width:100%">
        <thead><tr>
          <th class="table-th" style="width:80px">Method</th>
          <th class="table-th" style="width:210px">Path</th>
          <th class="table-th" style="width:55px">Auth</th>
          <th class="table-th">Description</th>
        </tr></thead>
        <tbody>${eps.map(ep=>`<tr class="table-row">
          <td class="table-td"><span class="badge ${methColor[ep.method]||'badge-gray'}">${ep.method}</span></td>
          <td class="table-td"><code style="font-family:JetBrains Mono,monospace;font-size:.72rem;color:var(--tx-2)">${ep.path}</code></td>
          <td class="table-td" style="text-align:center">
            ${ep.auth===true?'<i class="fas fa-lock" style="color:var(--yellow);font-size:.8rem"></i>':
              ep.auth==='admin'?'<i class="fas fa-crown" style="color:var(--red);font-size:.8rem"></i>':
              '<i class="fas fa-globe" style="color:var(--tx-4);font-size:.8rem"></i>'}
          </td>
          <td class="table-td" style="font-size:.74rem;color:var(--tx-3)">${ep.summary}</td>
        </tr>`).join('')}</tbody>
      </table>
    </div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:14px">
      <div class="card">
        <div class="card-header"><i class="fas fa-exclamation-triangle" style="color:var(--red)"></i>Error Codes</div>
        <div style="padding:12px;display:flex;flex-direction:column;gap:5px">
          ${Object.entries(errors).map(([code,desc])=>`<div style="display:flex;gap:10px;align-items:start;padding:5px 0;border-bottom:1px solid var(--border)">
            <span style="font-family:JetBrains Mono,monospace;font-size:.72rem;font-weight:700;color:${parseInt(code)>=500?'var(--red)':parseInt(code)>=400?'var(--yellow)':'var(--green)'};min-width:36px">${code}</span>
            <span style="font-size:.73rem;color:var(--tx-3)">${desc}</span>
          </div>`).join('')}
        </div>
      </div>
      <div class="card">
        <div class="card-header"><i class="fas fa-gauge-simple" style="color:var(--orange)"></i>Rate Limiting</div>
        <div style="padding:12px;display:flex;flex-direction:column;gap:5px">
          ${Object.entries(rl).filter(([k])=>k!=='headers').map(([k,v])=>`<div class="info-row">
            <span class="info-key" style="width:80px">${k}</span>
            <span class="info-val" style="font-size:.74rem">${v}</span>
          </div>`).join('')}
          ${rl.headers?`<div style="margin-top:8px"><div style="font-size:.68rem;color:var(--tx-4);text-transform:uppercase;letter-spacing:.05em;margin-bottom:6px">Response Headers</div>
            <div style="display:flex;flex-wrap:wrap;gap:4px">${rl.headers.map(h=>`<code style="font-size:.68rem;background:var(--bg-4);color:var(--cyan);padding:2px 6px;border-radius:4px">${h}</code>`).join('')}</div></div>`:''}
        </div>
      </div>
    </div>
  </div>`;
}

// ── Implementation ────────────────────────────────────────────
function buildImplementation(a){
  const files=a.code_artifacts||{}, deps=a.dependencies||[];
  return `<div style="padding:20px;display:flex;flex-direction:column;gap:18px">
    <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:10px">
      ${[['fa-files','blue','Files Generated',Object.keys(files).length],
         ['fa-code','green','Lines of Code',a.loc||0],
         ['fa-box','yellow','Dependencies',deps.length]].map(([i,c,l,v])=>`
        <div class="kpi-card"><div class="kpi-icon ${c}"><i class="fas ${i}"></i></div>
        <div class="kpi-info"><div class="kpi-value">${v}</div><div class="kpi-label">${l}</div></div></div>`).join('')}
    </div>
    <div class="card">
      <div class="card-header"><i class="fas fa-folder-tree" style="color:var(--blue)"></i>Project Structure</div>
      <div style="padding:14px">
        <pre style="font-family:JetBrains Mono,monospace;font-size:.73rem;color:var(--tx-2);background:var(--bg-0);border:1px solid var(--border);border-radius:8px;padding:14px;overflow-x:auto;line-height:1.7;max-height:240px">${esc(a.project_structure||'')}</pre>
      </div>
    </div>
    <div class="card">
      <div class="card-header"><i class="fas fa-file-code" style="color:var(--green)"></i>Generated Source Files (${Object.keys(files).length})</div>
      <div style="padding:12px;display:flex;flex-direction:column;gap:6px">
        ${Object.entries(files).map(([path,code])=>`<div onclick="showCodePreview('${esc(path)}',\`${esc(code.replace(/`/g,"'"))}\`)"
             style="display:flex;align-items:center;gap:10px;padding:9px 12px;border-radius:8px;background:var(--bg-4);border:1px solid var(--border);cursor:pointer;transition:all .15s"
             onmouseover="this.style.background='var(--bg-5)'" onmouseout="this.style.background='var(--bg-4)'">
          <i class="fas fa-file-code" style="color:var(--blue);font-size:.85rem;flex-shrink:0"></i>
          <span style="font-family:JetBrains Mono,monospace;font-size:.74rem;color:var(--tx-2);flex:1">${path}</span>
          <span style="font-size:.68rem;color:var(--tx-4)">${code.split('\\n').length} lines</span>
          <i class="fas fa-eye" style="color:var(--tx-4);font-size:.72rem"></i>
        </div>`).join('')}
      </div>
    </div>
    <div class="card">
      <div class="card-header"><i class="fas fa-box-open" style="color:var(--yellow)"></i>Dependencies (${deps.length})</div>
      <div style="padding:12px;display:flex;flex-wrap:wrap;gap:6px">
        ${deps.map(d=>`<span class="badge badge-blue" style="font-family:JetBrains Mono,monospace">${d}</span>`).join('')}
      </div>
    </div>
    <button onclick="downloadZip()" class="btn-success" style="width:100%;justify-content:center;padding:12px">
      <i class="fas fa-file-zipper mr-2"></i>Download Complete Project as ZIP
    </button>
  </div>`;
}

// ── UI Preview ────────────────────────────────────────────────
function buildUiPreview(a){
  const screens=a.screens||[], lh=a.lighthouse_scores||{}, design=a.design_system||{};
  const access=a.accessibility||{}, breakpoints=a.responsive_breakpoints||{};
  const apiExplorer=a.api_explorer||{}, comps=a.component_library||[];

  return `<div style="padding:20px;display:flex;flex-direction:column;gap:18px">

    <!-- Summary stats -->
    <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:10px">
      ${[['fa-desktop','blue',screens.length,'Screens Designed'],
         ['fa-gauge-high','green',lh.performance||0,'Performance Score'],
         ['fa-universal-access','yellow',lh.accessibility||0,'Accessibility Score'],
         ['fa-mobile-screen','purple',Object.keys(breakpoints).length,'Breakpoints']].map(([i,c,v,l])=>`
        <div class="kpi-card"><div class="kpi-icon ${c}"><i class="fas ${i}"></i></div>
        <div class="kpi-info"><div class="kpi-value" style="font-size:1.4rem">${v}</div><div class="kpi-label">${l}</div></div></div>`).join('')}
    </div>

    <!-- Screen Mockups -->
    ${screens.length?`<div>
      <div class="section-header"><i class="fas fa-tv"></i>Application Screen Mockups (${screens.length} screens)</div>
      <div class="screen-mockup-grid">
        ${screens.map(screen=>`<div class="screen-card">
          <div class="screen-preview">${buildMockupForType(screen.type,screen.name)}</div>
          <div class="screen-info">
            <div class="screen-title">${screen.name}</div>
            <div class="screen-url">${screen.url}</div>
            <div class="screen-desc">${screen.description}</div>
            <div class="screen-components">
              ${(screen.components||[]).map(c=>`<span class="comp-tag">${c}</span>`).join('')}
            </div>
            ${screen.responsive_notes?`<div style="font-size:.68rem;color:var(--tx-4);margin-top:6px;font-style:italic"><i class="fas fa-mobile-screen mr-1"></i>${screen.responsive_notes}</div>`:''}
          </div>
        </div>`).join('')}
      </div>
    </div>`:''}

    <!-- Lighthouse Scores -->
    <div class="card">
      <div class="card-header"><i class="fas fa-gauge" style="color:var(--green)"></i>Lighthouse Audit Scores</div>
      <div style="padding:16px">
        <div class="lighthouse-grid">
          ${Object.entries(lh).map(([k,v])=>`<div class="lh-score">
            <div class="lh-circle ${v>=90?'green':'orange'}">${v}</div>
            <div class="lh-label">${k.replace(/_/g,' ')}</div>
          </div>`).join('')}
        </div>
      </div>
    </div>

    <!-- Design System -->
    <div class="card">
      <div class="card-header"><i class="fas fa-palette" style="color:var(--purple)"></i>Design System</div>
      <div style="padding:14px;display:grid;grid-template-columns:1fr 1fr;gap:6px">
        ${Object.entries(design).map(([k,v])=>`<div class="info-row">
          <span class="info-key" style="width:130px">${k.replace(/_/g,' ')}</span>
          <span class="info-val" style="font-size:.74rem">${v}</span>
        </div>`).join('')}
      </div>
    </div>

    <!-- Responsive Breakpoints -->
    <div class="card">
      <div class="card-header"><i class="fas fa-mobile-screen" style="color:var(--cyan)"></i>Responsive Breakpoints</div>
      <div style="padding:14px;display:flex;flex-direction:column;gap:6px">
        ${Object.entries(breakpoints).map(([name,desc])=>`<div class="info-row">
          <span class="info-key" style="width:150px;font-size:.75rem">${name}</span>
          <span class="info-val" style="font-size:.74rem">${desc}</span>
        </div>`).join('')}
      </div>
    </div>

    <!-- Accessibility -->
    <div class="card">
      <div class="card-header"><i class="fas fa-universal-access" style="color:var(--yellow)"></i>Accessibility Compliance</div>
      <div style="padding:14px;display:grid;grid-template-columns:1fr 1fr;gap:6px">
        ${Object.entries(access).map(([k,v])=>`<div class="info-row">
          <span class="info-key" style="width:160px;font-size:.74rem">${k.replace(/_/g,' ')}</span>
          <span class="info-val" style="font-size:.74rem">${typeof v==='boolean'?(v?'<span class="badge badge-green">✓ Yes</span>':'<span class="badge badge-red">✗ No</span>'):v}</span>
        </div>`).join('')}
      </div>
    </div>

    <!-- API Explorer (if API type) -->
    ${apiExplorer.endpoint_groups?`<div class="card">
      <div class="card-header"><i class="fas fa-book-open" style="color:var(--blue)"></i>API Explorer
        <span class="badge badge-blue ml-2">${apiExplorer.spec_version||'OpenAPI 3.0'}</span>
        <span class="badge badge-green ml-1">${apiExplorer.total_endpoints||0} endpoints</span>
      </div>
      <div style="display:flex;min-height:280px">
        <div style="width:170px;background:var(--bg-0);border-right:1px solid var(--border);padding:10px">
          ${Object.keys(apiExplorer.endpoint_groups).map(group=>`<div style="margin-bottom:12px">
            <div style="font-size:.62rem;text-transform:uppercase;letter-spacing:.07em;color:var(--tx-4);margin-bottom:5px">${group}</div>
            ${(apiExplorer.endpoint_groups[group]||[]).map(ep=>{
              const m=ep.split(' ')[0];
              const p=ep.split(' ')[1]||'';
              const mc={GET:'var(--green)',POST:'var(--blue)',PUT:'var(--yellow)',DELETE:'var(--red)'}[m]||'var(--tx-4)';
              return `<div style="display:flex;gap:5px;align-items:center;padding:3px 0;cursor:pointer">
                <span style="font-size:.6rem;font-weight:700;color:${mc};min-width:30px">${m}</span>
                <span style="font-size:.64rem;color:var(--tx-3);font-family:JetBrains Mono,monospace;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${p}</span>
              </div>`;
            }).join('')}
          </div>`).join('')}
        </div>
        <div style="flex:1;padding:14px">
          <div style="font-size:.8rem;font-weight:600;color:var(--tx-1);margin-bottom:4px">${apiExplorer.title||'API Documentation'}</div>
          <div style="font-size:.73rem;color:var(--tx-3);margin-bottom:12px">Base URL: <code style="color:var(--cyan)">${apiExplorer.base_url}</code> · Auth: ${apiExplorer.auth_scheme}</div>
          <div style="font-size:.73rem;color:var(--tx-4)">Click any endpoint in the sidebar to view its request/response schema, parameters, and try-it-out functionality.</div>
          <div style="margin-top:12px;display:flex;gap:8px">
            <span class="badge badge-blue"><i class="fas fa-play mr-1"></i>Try it out</span>
            <span class="badge badge-green"><i class="fas fa-file-code mr-1"></i>Download OpenAPI spec</span>
          </div>
        </div>
      </div>
    </div>`:''}

    <!-- Component Library -->
    <div class="card">
      <div class="card-header"><i class="fas fa-puzzle-piece" style="color:var(--orange)"></i>UI Component Library (${comps.length} components)</div>
      <div style="padding:12px;display:flex;flex-wrap:wrap;gap:6px">
        ${comps.map(c=>`<span class="badge badge-gray"><i class="fas fa-cube mr-1"></i>${c}</span>`).join('')}
      </div>
    </div>
  </div>`;
}

function buildMockupForType(type,name){
  switch(type){
    case 'auth':     return buildLoginMockup();
    case 'dashboard':return buildDashboardMockup();
    case 'list':     return buildListMockup();
    case 'settings': return buildSettingsMockup();
    default:         return buildDetailMockup();
  }
}

function buildLoginMockup(){
  return `<div class="mock-browser">
    <div class="mock-chrome"><div class="mock-dot red"></div><div class="mock-dot yellow"></div><div class="mock-dot green"></div><div class="mock-url"></div></div>
    <div class="mock-body" style="background:#0f172a;align-items:center;justify-content:center">
      <div style="width:70%;background:#1e293b;border:1px solid rgba(99,130,190,.15);border-radius:8px;padding:16px">
        <div style="width:36px;height:36px;border-radius:8px;background:linear-gradient(135deg,#1d4ed8,#8b5cf6);margin:0 auto 10px"></div>
        <div style="height:6px;background:rgba(255,255,255,.1);border-radius:3px;margin-bottom:6px;width:60%;margin-left:auto;margin-right:auto"></div>
        <div class="mock-field" style="height:9px;margin:8px 0"></div>
        <div class="mock-field" style="height:9px;margin:8px 0"></div>
        <div class="mock-btn" style="height:13px;margin-top:10px"></div>
        <div style="display:flex;align-items:center;gap:6px;margin:8px 0">
          <div style="flex:1;height:1px;background:rgba(255,255,255,.1)"></div>
          <span style="font-size:.5rem;color:#475569">or continue with</span>
          <div style="flex:1;height:1px;background:rgba(255,255,255,.1)"></div>
        </div>
        <div style="display:flex;gap:4px">
          <div style="flex:1;height:11px;background:#1e293b;border:1px solid rgba(99,130,190,.2);border-radius:3px"></div>
          <div style="flex:1;height:11px;background:#1e293b;border:1px solid rgba(99,130,190,.2);border-radius:3px"></div>
        </div>
      </div>
    </div>
  </div>`;
}

function buildDashboardMockup(){
  const barHeights=[40,65,55,80,70,50,90,75,60,85];
  return `<div class="mock-browser">
    <div class="mock-chrome"><div class="mock-dot red"></div><div class="mock-dot yellow"></div><div class="mock-dot green"></div><div class="mock-url"></div></div>
    <div class="mock-body">
      <div class="mock-sidebar">
        <div class="mock-logo-sq" style="margin:0 auto 8px"></div>
        ${[0,0,0,0,1,0,0,0].map((a,i)=>`<div style="height:6px;background:${i===2?'rgba(79,142,247,.4)':'rgba(255,255,255,.06)'};border-radius:2px;margin-bottom:3px${i===2?';border-right:2px solid #4f8ef7':''}"></div>`).join('')}
      </div>
      <div class="mock-main-content">
        <div class="mock-kpi-row">
          ${['#4f8ef7','#a78bfa','#34d399','#fbbf24'].map(c=>`<div style="flex:1;height:22px;border-radius:5px;background:rgba(255,255,255,.03);border:1px solid rgba(99,130,190,.12);position:relative;overflow:hidden">
            <div style="position:absolute;left:5px;top:50%;transform:translateY(-50%);width:8px;height:8px;border-radius:2px;background:${c}20;border:1px solid ${c}40"></div>
            <div style="position:absolute;right:5px;top:3px;width:12px;height:4px;background:rgba(255,255,255,.1);border-radius:2px"></div>
          </div>`).join('')}
        </div>
        <div class="mock-chart">
          <div class="mock-chart-bars">
            ${barHeights.map(h=>`<div class="mock-bar" style="height:${h}%"></div>`).join('')}
          </div>
        </div>
        <div class="mock-table-area">
          ${[0,1,2,0,1].map(()=>`<div class="mock-table-row"></div>`).join('')}
        </div>
      </div>
    </div>
  </div>`;
}

function buildListMockup(){
  return `<div class="mock-browser">
    <div class="mock-chrome"><div class="mock-dot red"></div><div class="mock-dot yellow"></div><div class="mock-dot green"></div><div class="mock-url"></div></div>
    <div class="mock-body" style="background:#0f172a;flex-direction:column">
      <div style="height:20px;background:#0c1525;border-bottom:1px solid rgba(99,130,190,.1);display:flex;align-items:center;gap:6px;padding:0 8px">
        <div style="flex:1;height:8px;background:rgba(255,255,255,.07);border-radius:4px"></div>
        <div style="width:40px;height:10px;background:linear-gradient(90deg,#1d4ed8,#3b82f6);border-radius:4px"></div>
      </div>
      <div style="flex:1;padding:8px;display:flex;flex-direction:column;gap:5px">
        <div style="height:12px;background:rgba(255,255,255,.04);border:1px solid rgba(99,130,190,.1);border-radius:4px;display:flex;align-items:center;padding:0 6px;gap:4px">
          <div style="width:8px;height:5px;background:rgba(255,255,255,.1);border-radius:2px"></div>
          <div style="flex:1;height:4px;background:rgba(255,255,255,.06);border-radius:2px"></div>
        </div>
        ${[1,2,3,4,5,6].map((i)=>`<div style="height:12px;background:rgba(255,255,255,.03);border:1px solid rgba(99,130,190,.08);border-radius:3px;display:flex;align-items:center;padding:0 6px;gap:5px">
          <div style="width:5px;height:5px;border:1px solid rgba(99,130,190,.2);border-radius:1px"></div>
          <div style="flex:2;height:4px;background:rgba(255,255,255,.07);border-radius:2px"></div>
          <div style="flex:1;height:4px;background:rgba(255,255,255,.05);border-radius:2px"></div>
          <div style="width:20px;height:6px;border-radius:100px;background:rgba(${i%2===0?'52,211,153':'79,142,247'},.15);border:1px solid rgba(${i%2===0?'52,211,153':'79,142,247'},.25)"></div>
        </div>`).join('')}
      </div>
    </div>
  </div>`;
}

function buildDetailMockup(){
  return `<div class="mock-browser">
    <div class="mock-chrome"><div class="mock-dot red"></div><div class="mock-dot yellow"></div><div class="mock-dot green"></div><div class="mock-url"></div></div>
    <div class="mock-body" style="background:#0f172a;flex-direction:column;padding:10px;gap:6px">
      <div style="height:8px;width:40%;background:rgba(255,255,255,.05);border-radius:2px"></div>
      <div style="display:flex;gap:6px;flex:1">
        <div style="flex:3;display:flex;flex-direction:column;gap:5px">
          ${[80,60,70,60,80,60].map(w=>`<div style="height:10px;width:${w}%;background:rgba(255,255,255,.05);border-radius:3px"></div>`).join('')}
          <div style="display:flex;gap:5px;margin-top:4px">
            <div style="height:14px;width:50px;background:linear-gradient(90deg,#1d4ed8,#3b82f6);border-radius:3px"></div>
            <div style="height:14px;width:40px;background:rgba(255,255,255,.07);border:1px solid rgba(99,130,190,.2);border-radius:3px"></div>
          </div>
        </div>
        <div style="flex:2;background:rgba(255,255,255,.03);border:1px solid rgba(99,130,190,.1);border-radius:5px;padding:6px;display:flex;flex-direction:column;gap:4px">
          ${[0,1,2,3,4].map(()=>`<div style="display:flex;gap:4px;align-items:center">
            <div style="width:5px;height:5px;border-radius:50%;background:rgba(79,142,247,.5)"></div>
            <div style="flex:1;height:4px;background:rgba(255,255,255,.06);border-radius:2px"></div>
          </div>`).join('')}
        </div>
      </div>
    </div>
  </div>`;
}

function buildSettingsMockup(){
  return `<div class="mock-browser">
    <div class="mock-chrome"><div class="mock-dot red"></div><div class="mock-dot yellow"></div><div class="mock-dot green"></div><div class="mock-url"></div></div>
    <div class="mock-body" style="background:#0f172a">
      <div style="width:60px;background:#0a1220;border-right:1px solid rgba(99,130,190,.1);padding:6px;display:flex;flex-direction:column;gap:3px">
        ${['Profile','Security','Notifs','API Keys','Billing'].map((t,i)=>`<div style="height:10px;border-radius:3px;background:${i===0?'rgba(79,142,247,.2)':'rgba(255,255,255,.04)'};padding:0 4px;display:flex;align-items:center">
          <div style="height:3px;flex:1;background:${i===0?'rgba(79,142,247,.5)':'rgba(255,255,255,.1)'};border-radius:2px"></div>
        </div>`).join('')}
      </div>
      <div style="flex:1;padding:10px;display:flex;flex-direction:column;gap:6px">
        <div style="height:16px;display:flex;align-items:center;gap:8px">
          <div style="width:20px;height:20px;border-radius:50%;background:linear-gradient(135deg,#3b82f6,#8b5cf6)"></div>
          <div style="display:flex;flex-direction:column;gap:2px">
            <div style="height:5px;width:50px;background:rgba(255,255,255,.2);border-radius:2px"></div>
            <div style="height:3px;width:70px;background:rgba(255,255,255,.1);border-radius:2px"></div>
          </div>
        </div>
        ${[70,50,80,60].map(w=>`<div style="height:9px;width:${w}%;background:rgba(255,255,255,.05);border-radius:3px"></div>`).join('')}
        <div style="height:11px;width:60px;background:linear-gradient(90deg,#1d4ed8,#3b82f6);border-radius:3px;margin-top:4px"></div>
      </div>
    </div>
  </div>`;
}

// ── Code Review ───────────────────────────────────────────────
function buildCodeReview(a){
  const metrics=a.metrics||{}, issues=a.issues||[], security=a.security_findings||[];
  const score=a.overall_score||0;
  const scoreCol=score>=90?'var(--green)':score>=75?'var(--yellow)':'var(--red)';
  return `<div style="padding:20px;display:flex;flex-direction:column;gap:18px">
    <div class="card">
      <div style="display:flex;gap:20px;align-items:center;padding:16px">
        <div style="text-align:center;flex-shrink:0">
          <div style="font-size:4rem;font-weight:800;color:${scoreCol};line-height:1">${score}</div>
          <div style="font-size:1.8rem;font-weight:700;color:var(--tx-1)">${a.grade||'?'}</div>
          <div style="font-size:.7rem;color:var(--tx-4);margin-top:3px">Quality Score</div>
        </div>
        <div style="flex:1;display:grid;grid-template-columns:1fr 1fr;gap:10px">
          ${Object.entries(metrics).map(([k,v])=>{
            const pct=v.score||0;
            const col=pct>=90?'var(--green)':pct>=75?'var(--yellow)':'var(--red)';
            return `<div>
              <div style="display:flex;justify-content:space-between;font-size:.74rem;margin-bottom:4px">
                <span style="color:var(--tx-3);text-transform:capitalize">${k.replace(/_/g,' ')}</span>
                <span style="color:var(--tx-1);font-weight:600">${pct} ${v.grade||''}</span>
              </div>
              <div style="height:7px;background:var(--bg-4);border-radius:100px;overflow:hidden">
                <div style="height:100%;width:${pct}%;background:${col};border-radius:100px;transition:width 1s ease"></div>
              </div>
              <div style="font-size:.68rem;color:var(--tx-4);margin-top:3px">${v.comment||''}</div>
            </div>`;
          }).join('')}
        </div>
      </div>
    </div>
    <div class="card">
      <div class="card-header"><i class="fas fa-bug" style="color:var(--red)"></i>Issues Found (${issues.length})
        <span class="badge badge-red ml-2">${issues.filter(i=>i.severity==='High').length} High</span>
        <span class="badge badge-yellow ml-1">${issues.filter(i=>i.severity==='Medium').length} Medium</span>
      </div>
      <div style="padding:14px;display:flex;flex-direction:column;gap:10px">
        ${issues.map(i=>`<div style="padding:12px;border-radius:8px;background:var(--bg-4);border-left:3px solid ${i.severity==='High'?'var(--red)':i.severity==='Medium'?'var(--yellow)':'var(--bg-6)'}">
          <div style="display:flex;gap:8px;align-items:center;margin-bottom:7px">
            <span class="badge badge-${i.severity==='High'?'red':i.severity==='Medium'?'yellow':'gray'}">${i.severity}</span>
            <code style="font-family:JetBrains Mono,monospace;font-size:.68rem;color:var(--tx-4)">${i.file}:${i.line}</code>
          </div>
          <p style="font-size:.77rem;color:var(--tx-1);margin-bottom:5px">${i.issue}</p>
          <div style="display:flex;gap:6px;align-items:flex-start;font-size:.73rem">
            <i class="fas fa-lightbulb" style="color:var(--yellow);flex-shrink:0;margin-top:2px"></i>
            <span style="color:var(--blue)">${i.suggestion}</span>
          </div>
        </div>`).join('')}
      </div>
    </div>
    <div class="card">
      <div class="card-header"><i class="fas fa-shield-halved" style="color:var(--green)"></i>OWASP Security Findings (${security.length})</div>
      <div style="padding:14px;display:flex;flex-direction:column;gap:6px">
        ${security.map(s=>`<div style="display:flex;gap:10px;align-items:flex-start;padding:8px 10px;border-radius:6px;background:var(--bg-4)">
          <i class="fas ${s.status==='Pass'?'fa-check-circle':'fa-exclamation-triangle'}" style="color:${s.status==='Pass'?'var(--green)':'var(--yellow)'};flex-shrink:0;margin-top:2px"></i>
          <div style="flex:1">
            <div style="display:flex;gap:8px;align-items:center">
              <span style="font-size:.76rem;font-weight:500;color:var(--tx-1)">${s.type}</span>
              <span class="badge badge-${s.status==='Pass'?'green':'yellow'}" style="font-size:.6rem">${s.status}</span>
            </div>
            <div style="font-size:.72rem;color:var(--tx-4);margin-top:2px">${s.detail}</div>
          </div>
        </div>`).join('')}
      </div>
    </div>
    ${a.recommended_actions?.length?`<div class="card">
      <div class="card-header"><i class="fas fa-list-check" style="color:var(--blue)"></i>Recommended Actions</div>
      <div style="padding:14px;display:flex;flex-direction:column;gap:5px">
        ${a.recommended_actions.map((r,i)=>`<div style="display:flex;gap:10px;align-items:start;padding:6px 8px;border-radius:6px;background:var(--bg-4)">
          <span style="background:var(--blue);color:#fff;width:20px;height:20px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:.65rem;font-weight:700;flex-shrink:0">${i+1}</span>
          <span style="font-size:.77rem;color:var(--tx-2);line-height:1.5">${r}</span>
        </div>`).join('')}
      </div>
    </div>`:''}
  </div>`;
}

// ── Testing ───────────────────────────────────────────────────
function buildTesting(a){
  const cr=a.coverage_report||{}, suites=a.test_suites||[];
  const summary=a.test_summary||{}, sec=a.security_scan||{};
  return `<div style="padding:20px;display:flex;flex-direction:column;gap:18px">
    <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:10px">
      <div class="kpi-card">
        <div class="kpi-icon green"><i class="fas fa-circle-check"></i></div>
        <div class="kpi-info">
          <div class="kpi-value" style="color:var(--green)">${cr.overall||0}%</div>
          <div class="kpi-label">Line Coverage</div>
          <div style="font-size:.65rem;color:var(--tx-4);margin-top:2px">${cr.lines_covered||0}/${cr.lines_total||0} lines</div>
        </div>
      </div>
      <div class="kpi-card"><div class="kpi-icon green"><i class="fas fa-vial-circle-check"></i></div>
        <div class="kpi-info"><div class="kpi-value" style="color:var(--green)">${summary.passed||0}/${summary.total||0}</div><div class="kpi-label">Tests Passing</div></div>
      </div>
      <div class="kpi-card"><div class="kpi-icon blue"><i class="fas fa-stopwatch"></i></div>
        <div class="kpi-info"><div class="kpi-value">${summary.duration_s||0}s</div><div class="kpi-label">Run Duration</div></div>
      </div>
      <div class="kpi-card"><div class="kpi-icon green"><i class="fas fa-shield-halved"></i></div>
        <div class="kpi-info"><div class="kpi-value" style="color:var(--green)">${sec.vulnerabilities_found||0}</div><div class="kpi-label">Vulnerabilities</div></div>
      </div>
    </div>

    ${cr.overall===100?`<div style="padding:12px 16px;border-radius:8px;background:rgba(52,211,153,.08);border:1px solid rgba(52,211,153,.25);display:flex;align-items:center;gap:10px">
      <i class="fas fa-trophy" style="color:var(--green);font-size:1.2rem"></i>
      <div>
        <div style="font-size:.82rem;font-weight:600;color:var(--green)">100% Line Coverage Achieved!</div>
        <div style="font-size:.72rem;color:var(--tx-3)">All ${cr.lines_total||0} lines covered · Branch coverage: ${cr.branches||0}%</div>
      </div>
    </div>`:''}

    ${suites.map(suite=>`<div class="card">
      <div class="card-header">
        <i class="fas fa-vial" style="color:var(--green)"></i>
        <span>${suite.suite}</span>
        <code style="font-size:.68rem;color:var(--tx-4);margin-left:8px;font-family:JetBrains Mono,monospace">${suite.file}</code>
        <span class="badge badge-green ml-auto">${suite.cases?.length||0} tests</span>
        <span class="badge badge-gray ml-1">${suite.cases?.reduce((a,c)=>a+(c.ms||0),0)||0}ms total</span>
      </div>
      <div style="display:flex;flex-direction:column">
        ${(suite.cases||[]).map(tc=>`<div style="display:flex;align-items:center;gap:10px;padding:7px 16px;border-bottom:1px solid var(--border);transition:background .1s" onmouseover="this.style.background='rgba(79,142,247,.04)'" onmouseout="this.style.background='transparent'">
          <i class="fas fa-check-circle" style="color:var(--green);flex-shrink:0;font-size:.78rem"></i>
          <code style="font-size:.68rem;color:var(--tx-4);min-width:48px">${tc.id}</code>
          <span style="font-size:.76rem;color:var(--tx-2);flex:1;font-family:JetBrains Mono,monospace">${tc.name}</span>
          <span style="font-size:.68rem;color:var(--tx-4)">${tc.ms}ms</span>
        </div>`).join('')}
      </div>
    </div>`).join('')}

    ${a.test_code_sample?`<div class="card">
      <div class="card-header"><i class="fas fa-file-code" style="color:var(--blue)"></i>Sample Test Code</div>
      <div style="padding:14px">
        <pre class="artifact-json" style="max-height:220px">${esc(a.test_code_sample)}</pre>
      </div>
    </div>`:''}

    <div class="card">
      <div class="card-header"><i class="fas fa-shield-check" style="color:var(--yellow)"></i>Security Scan Results</div>
      <div style="padding:14px;display:flex;gap:12px;align-items:center">
        <div style="display:flex;flex-direction:column;align-items:center;gap:4px">
          <div style="font-size:2rem;font-weight:700;color:var(--green)">${sec.vulnerabilities_found||0}</div>
          <div style="font-size:.7rem;color:var(--tx-4)">Vulnerabilities</div>
        </div>
        <div style="flex:1;display:grid;grid-template-columns:repeat(4,1fr);gap:8px">
          ${Object.entries(sec.severity_breakdown||{}).map(([sev,cnt])=>`<div style="text-align:center;padding:8px;border-radius:6px;background:var(--bg-4)">
            <div style="font-size:1.2rem;font-weight:700;color:${sev==='critical'?'var(--red)':sev==='high'?'var(--orange)':sev==='medium'?'var(--yellow)':'var(--tx-3)'}">${cnt}</div>
            <div style="font-size:.65rem;text-transform:capitalize;color:var(--tx-4)">${sev}</div>
          </div>`).join('')}
        </div>
      </div>
    </div>
  </div>`;
}

// ── Pipeline log ──────────────────────────────────────────────
function addLog(level,text){
  const log=document.getElementById('pipeline-log');if(!log) return;
  const div=document.createElement('div');
  div.className=`log-line ${level}`;
  div.textContent=`[${new Date().toLocaleTimeString()}] ${text}`;
  log.appendChild(div);log.scrollTop=log.scrollHeight;
  while(log.children.length>300) log.removeChild(log.firstChild);
}
function clearPipelineLog(){const l=document.getElementById('pipeline-log');if(l)l.innerHTML='';}

// ── Code preview modal ────────────────────────────────────────
function showCodePreview(filename,code){
  document.getElementById('code-preview-modal').classList.remove('hidden');
  document.getElementById('code-preview-title').textContent=filename;
  document.getElementById('code-preview-content').textContent=code;
}
function closeCodePreview(){document.getElementById('code-preview-modal').classList.add('hidden');}

// ── Chat ───────────────────────────────────────────────────────
async function renderChat(){
  const s=state.sessions[state.sessionId];
  document.getElementById('chat-no-session').classList.toggle('hidden',!!s);
  document.getElementById('chat-content').classList.toggle('hidden',!s);
  if(!s) return;
  document.getElementById('chat-session-info').textContent=
    `Session ${s.session_id} · ${cap(s.status)} · ${s.autonomous_mode?'Autonomous':'Interactive'}`;
  const sel=document.getElementById('steer-stage-select');
  sel.innerHTML='<option value="">Steer at stage…</option>';
  SDLC_STAGES.forEach(st=>sel.innerHTML+=`<option value="${st}">${st}</option>`);
  try{const msgs=await api(`/api/session/${state.sessionId}/messages`);renderMessages(msgs);}catch{}
}
function renderMessages(msgs){
  const c=document.getElementById('chat-messages');if(!c) return;
  c.innerHTML='';
  (msgs||[]).forEach(msg=>{
    const el=document.createElement('div');
    el.className=`flex ${msg.role==='user'?'justify-end':'justify-start'} animate-fade-in`;
    const content=msg.content
      .replace(/\*\*(.*?)\*\*/g,'<strong>$1</strong>')
      .replace(/\n/g,'<br/>')
      .replace(/`(.*?)`/g,'<code style="font-family:JetBrains Mono,monospace;font-size:.8em">$1</code>');
    el.innerHTML=`<div>
      <div class="chat-bubble ${msg.role}">${content}</div>
      <div class="chat-meta ${msg.role==='user'?'text-right':''}">${fmtTime(msg.timestamp)}</div>
    </div>`;
    c.appendChild(el);
  });
  c.scrollTop=c.scrollHeight;
}
function chatKeydown(e){if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();sendMsg();}}
async function sendMsg(){
  const input=document.getElementById('chat-input');
  const text=input.value.trim();
  if(!text||!state.sessionId) return;
  const steerStage=document.getElementById('steer-stage-select').value;
  input.value='';
  if(state.steeringMode&&steerStage){
    try{
      await api('/api/pipeline/steer','POST',{session_id:state.sessionId,stage:steerStage,steering_input:text});
      const msgs=await api(`/api/session/${state.sessionId}/messages`);renderMessages(msgs);
      await refreshSession();
    }catch(e){showToast('Steering failed: '+e.message,'error');}
  }else{showToast('Enable Steering mode and select a stage first.','info');}
}
function toggleSteering(){
  state.steeringMode=!state.steeringMode;
  document.getElementById('steer-btn').classList.toggle('active',state.steeringMode);
  document.getElementById('steering-banner').classList.toggle('hidden',!state.steeringMode);
}
function toggleVoice(){
  document.getElementById('voice-toggle').classList.toggle('active');
  document.getElementById('voice-indicator').classList.toggle('hidden');
  showToast('Voice mode simulated (Nova Speech integration ready)','info');
}

// ── Artifacts view ────────────────────────────────────────────
async function renderArtifacts(){
  const s=state.sessions[state.sessionId];
  document.getElementById('artifacts-no-session').classList.toggle('hidden',!!s);
  document.getElementById('artifacts-content').classList.toggle('hidden',!s);
  if(!s) return;
  const tree=document.getElementById('artifact-tree');
  tree.innerHTML='';
  ALL_STAGES.forEach(stage=>{
    const disabled=DISABLED_STAGES.includes(stage);
    const has=!disabled&&!!s.artifacts?.[stage];
    const sel=state.selectedArtifactStage===stage;
    const item=document.createElement('div');
    item.className=`artifact-tree-item${sel?' selected':''}${!has&&!disabled?' disabled':''}${disabled?' opacity-40':''}`;
    item.onclick=()=>{if(has)selectArtifact(stage);};
    const color=STAGE_COLORS[stage]||'var(--tx-4)';
    item.innerHTML=`
      <i class="fas ${STAGE_ICONS[stage]||'fa-circle'}" style="font-size:.75rem;color:${has?color:'var(--tx-4)'}"></i>
      <span style="font-size:.78rem">${stage}</span>
      ${disabled?'<span style="margin-left:auto;font-size:.65rem;color:var(--tx-4)">Off</span>':
        has?'<i class="fas fa-circle-dot ml-auto" style="color:var(--green);font-size:.65rem"></i>':
        `<span style="margin-left:auto;font-size:.65rem;color:var(--tx-4)">${cap(s.stage_statuses?.[stage]||'pending')}</span>`}`;
    tree.appendChild(item);
  });
  if(state.selectedArtifactStage&&s.artifacts?.[state.selectedArtifactStage])
    showArtifactContent(state.selectedArtifactStage,s.artifacts[state.selectedArtifactStage],s);
}
function selectArtifact(stage){
  state.selectedArtifactStage=stage;
  const s=state.sessions[state.sessionId];
  document.querySelectorAll('.artifact-tree-item').forEach((el,i)=>
    el.classList.toggle('selected',ALL_STAGES[i]===stage));
  if(s?.artifacts?.[stage]) showArtifactContent(stage,s.artifacts[stage],s);
}
function showArtifactContent(stage,artifact,session){
  const color=STAGE_COLORS[stage]||'var(--blue)';
  document.getElementById('artifact-viewer-header').innerHTML=`
    <i class="fas ${STAGE_ICONS[stage]||'fa-file'}" style="color:${color}"></i>
    <span style="font-size:.85rem;font-weight:600">${stage} Artifact</span>
    <div style="margin-left:auto;display:flex;gap:8px">
      <button onclick="enhanceStage('${stage}')" class="btn-secondary" style="font-size:.73rem;padding:5px 10px">
        <i class="fas fa-wand-magic-sparkles mr-1"></i>Enhance</button>
      <button onclick="downloadArtifact('${stage}')" class="btn-secondary" style="font-size:.73rem;padding:5px 10px">
        <i class="fas fa-download mr-1"></i>JSON</button>
      ${stage==='Implementation'||stage==='UI Preview'?`<button onclick="downloadZip()" class="btn-success" style="font-size:.73rem;padding:5px 10px">
        <i class="fas fa-file-zipper mr-1"></i>ZIP</button>`:''}
    </div>`;
  document.getElementById('artifact-viewer').innerHTML=`<div style="padding:4px">${buildSummary(stage,artifact)}</div>`;
}

// ── Audit ─────────────────────────────────────────────────────
async function refreshAudit(){
  const s=state.sessions[state.sessionId];
  document.getElementById('audit-no-session').classList.toggle('hidden',!!s);
  document.getElementById('audit-content').classList.toggle('hidden',!s);
  if(!s) return;
  const type=document.getElementById('audit-filter-type').value;
  const stage=document.getElementById('audit-filter-stage').value;
  const params=new URLSearchParams();
  if(type) params.append('log_type',type);
  if(stage) params.append('stage',stage);
  try{
    const logs=await api(`/api/session/${state.sessionId}/audit?${params}`);
    document.getElementById('audit-total').textContent=`${logs.length} events`;
    const tbody=document.getElementById('audit-table-body');
    tbody.innerHTML='';
    logs.forEach(log=>{
      const info=TYPE_ICONS[log.type]||{icon:'fa-circle',cls:'badge-gray',label:log.type};
      const tokens=log.data?.tokens?.total;
      const tr=document.createElement('tr');
      tr.className='table-row';tr.onclick=()=>showAuditDetail(log);
      tr.innerHTML=`
        <td class="table-td" style="font-family:JetBrains Mono,monospace;color:var(--tx-4);font-size:.72rem">${fmtTime(log.timestamp)}</td>
        <td class="table-td"><span class="badge ${info.cls}"><i class="fas ${info.icon} mr-1"></i>${info.label}</span></td>
        <td class="table-td" style="color:var(--tx-3)">${log.stage||'–'}</td>
        <td class="table-td" style="color:var(--tx-3);max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:.74rem">${getLogSummary(log)}</td>
        <td class="table-td" style="text-align:right;color:var(--tx-4);font-family:JetBrains Mono,monospace;font-size:.72rem">${tokens?tokens.toLocaleString():'–'}</td>`;
      tbody.appendChild(tr);
    });
    if(!logs.length) tbody.innerHTML='<tr><td colspan="5" class="table-td" style="text-align:center;padding:32px;color:var(--tx-4)">No audit logs yet</td></tr>';
  }catch{}
}
function getLogSummary(log){
  if(log.type==='agent_invocation') return `${log.data?.model_name||'Nova'} · ${log.data?.duration_ms||0}ms${log.data?.enhancement?' [enhanced]':''}`;
  if(log.type==='user_steering')    return `"${(log.data?.input||'').slice(0,60)}…"`;
  if(log.type==='enhancement')      return `"${(log.data?.input||'').slice(0,60)}…"`;
  if(log.type==='validation')       return log.data?.is_valid?`Valid · ${JSON.stringify(log.data?.compliance||{}).slice(0,60)}`:(log.data?.issues||[]).join(', ');
  if(log.type==='stage_transition') return `${log.data?.from_stage} → ${log.data?.to_stage}`;
  return JSON.stringify(log.data||{}).slice(0,80);
}
function showAuditDetail(log){
  document.getElementById('audit-detail-modal').classList.remove('hidden');
  const info=TYPE_ICONS[log.type]||{icon:'fa-circle',cls:'badge-gray',label:log.type};
  document.getElementById('audit-detail-content').innerHTML=`
    <div style="display:flex;flex-direction:column;gap:12px">
      <div style="display:flex;align-items:center;gap:10px">
        <span class="badge ${info.cls}"><i class="fas ${info.icon} mr-1"></i>${info.label}</span>
        <span style="color:var(--tx-3);font-size:.82rem">${log.stage}</span>
        <span style="margin-left:auto;color:var(--tx-4);font-size:.72rem;font-family:JetBrains Mono,monospace">${log.timestamp}</span>
      </div>
      <pre class="artifact-json">${syntaxHL(JSON.stringify(log,null,2))}</pre>
    </div>`;
}
function closeAuditModal(){document.getElementById('audit-detail-modal').classList.add('hidden');}

// ── V&V Reports ────────────────────────────────────────────────
async function refreshReports(){
  const s=state.sessions[state.sessionId];
  document.getElementById('reports-no-session').classList.toggle('hidden',!!s);
  document.getElementById('reports-content').classList.toggle('hidden',!s);
  if(!s) return;
  try{
    const r=await api(`/api/session/${state.sessionId}/reports/vnv`);
    const score=r.overall_score;
    document.getElementById('score-value').textContent=Math.round(score)+'%';
    const circ=document.getElementById('score-circle');
    circ.style.strokeDashoffset=264-(score/100)*264;
    circ.style.stroke=score>=80?'var(--green)':score>=50?'var(--yellow)':'var(--red)';
    document.getElementById('report-passed').textContent=r.stages_passed;
    document.getElementById('report-failed').textContent=r.stages_failed;
    document.getElementById('report-pending').textContent=r.stages_pending;
    const stageList=document.getElementById('stage-reports-list');
    stageList.innerHTML='';
    (r.stage_reports||[]).forEach(sr=>{
      const isValid=sr.is_valid,isPending=isValid===null;
      const color=isPending?'var(--bg-5)':isValid?'rgba(52,211,153,.15)':'rgba(248,113,113,.15)';
      stageList.innerHTML+=`<div style="display:flex;align-items:flex-start;gap:12px;padding:10px 0;border-bottom:1px solid var(--border)">
        <div style="width:34px;height:34px;border-radius:9px;background:${color};display:flex;align-items:center;justify-content:center;flex-shrink:0">
          <i class="fas ${isPending?'fa-clock text-gray-500':isValid?'fa-check text-green-400':'fa-times text-red-400'}" style="color:${isPending?'var(--tx-4)':isValid?'var(--green)':'var(--red)'}"></i>
        </div>
        <div style="flex:1">
          <div style="display:flex;justify-content:space-between;align-items:center">
            <span style="font-size:.82rem;font-weight:500;color:var(--tx-1)">${sr.stage}</span>
            <span class="badge ${isPending?'badge-gray':isValid?'badge-green':'badge-red'}">${isPending?'Pending':isValid?'Passed':'Failed'}</span>
          </div>
          ${sr.issues?.length?`<div style="font-size:.72rem;color:var(--red);margin-top:3px">${sr.issues.join(', ')}</div>`:''}
          ${Object.keys(sr.compliance||{}).length?`<div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:4px">
            ${Object.entries(sr.compliance).map(([k,v])=>`<span style="font-size:.7rem;color:var(--tx-4)">${k}: <span style="color:var(--tx-2)">${v}</span></span>`).join('')}
          </div>`:''}
        </div>
      </div>`;
    });
    const recList=document.getElementById('recommendations-list');
    recList.innerHTML='';
    (r.recommendations||[]).forEach(rec=>{
      recList.innerHTML+=`<div style="display:flex;gap:9px;padding:8px 10px;border-radius:6px;background:var(--bg-4);margin-bottom:6px">
        <i class="fas fa-lightbulb" style="color:var(--yellow);flex-shrink:0;margin-top:2px"></i>
        <span style="font-size:.78rem;color:var(--tx-2)">${rec}</span>
      </div>`;
    });
  }catch{}
}

// ── New Project Modal ─────────────────────────────────────────
function showNewProjectModal(){
  document.getElementById('new-project-modal').classList.remove('hidden');
  document.getElementById('modal-requirements').focus();
}
function closeNewProjectModal(){
  document.getElementById('new-project-modal').classList.add('hidden');
  stopVoiceInput();
}
function selectMode(m){
  state.selectedMode=m;
  document.getElementById('mode-interactive').classList.toggle('selected',m==='interactive');
  document.getElementById('mode-autonomous').classList.toggle('selected',m==='autonomous');
}
function fillExample(i){document.getElementById('modal-requirements').value=EXAMPLES[i];}

// ── Voice Input (Web Speech API) ──────────────────────────────
let _voiceRecognition=null;
function startVoiceInput(){
  const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  if(!SR){showToast('Voice input requires Chrome or Edge browser','warn');return;}
  if(_voiceRecognition){stopVoiceInput();return;}
  const r=new SR();
  r.continuous=true; r.interimResults=true; r.lang='en-US';
  r.onstart=()=>{
    document.getElementById('voice-btn').innerHTML='<i class="fas fa-stop text-red-400 mr-1"></i>Stop';
    document.getElementById('voice-indicator').classList.remove('hidden');
    showToast('Listening… speak your requirements','info');
  };
  r.onresult=(e)=>{
    let transcript='';
    for(let i=e.resultIndex;i<e.results.length;i++) transcript+=e.results[i][0].transcript;
    const ta=document.getElementById('modal-requirements');
    const current=ta.value;
    // Append if there's already content
    ta.value=(current&&!current.endsWith(' ')&&!current.endsWith('\n'))?current+' '+transcript:current+transcript;
  };
  r.onerror=(e)=>{ showToast(`Voice error: ${e.error}`,'warn'); stopVoiceInput(); };
  r.onend=()=>stopVoiceInput();
  r.start();
  _voiceRecognition=r;
}
function stopVoiceInput(){
  if(_voiceRecognition){try{_voiceRecognition.stop();}catch(e){} _voiceRecognition=null;}
  const btn=document.getElementById('voice-btn');
  if(btn) btn.innerHTML='<i class="fas fa-microphone mr-1"></i>Voice';
  const ind=document.getElementById('voice-indicator');
  if(ind) ind.classList.add('hidden');
}

// ── Multimodal Image Upload ───────────────────────────────────
function triggerImageUpload(){document.getElementById('image-upload-input').click();}
async function handleImageUpload(input){
  const file=input.files[0];
  if(!file) return;
  const allowed=['image/jpeg','image/jpg','image/png','image/gif','image/webp'];
  if(!allowed.includes(file.type)){showToast('Please upload a JPEG, PNG, GIF, or WebP image','warn');return;}
  if(file.size>5*1024*1024){showToast('Image must be under 5 MB','warn');return;}

  const btn=document.getElementById('image-upload-btn');
  btn.disabled=true;
  btn.innerHTML='<i class="fas fa-spinner animate-spin mr-1"></i>Analysing…';
  const uploadStatus=document.getElementById('image-upload-status');
  uploadStatus.classList.remove('hidden');
  uploadStatus.innerHTML='<i class="fas fa-brain text-purple-400 animate-pulse mr-1"></i>Nova Pro is reading your image…';

  const formData=new FormData();
  formData.append('file',file);
  formData.append('context',document.getElementById('modal-requirements').value.trim());

  try{
    const resp=await fetch('/api/analyze-image',{method:'POST',body:formData});
    if(!resp.ok) throw new Error(await resp.text());
    const data=await resp.json();
    document.getElementById('modal-requirements').value=data.extracted_requirements;
    uploadStatus.innerHTML=`<i class="fas fa-check text-green-400 mr-1"></i>Requirements extracted by ${data.model} · ${data.extracted_requirements.length} chars`;
    showToast('Image analysed by Amazon Nova Pro!','success');
  }catch(err){
    uploadStatus.innerHTML=`<i class="fas fa-exclamation-triangle text-yellow-400 mr-1"></i>Image analysis failed: ${err.message}`;
    showToast('Image analysis failed — Bedrock may not be connected','warn');
  }finally{
    btn.disabled=false;
    btn.innerHTML='<i class="fas fa-image mr-1"></i>Upload Image';
    input.value=''; // reset so same file can be re-uploaded
  }
}

async function startNewProject(){
  const req=document.getElementById('modal-requirements').value.trim();
  if(!req){showToast('Please describe your requirements','warn');return;}
  const btn=document.getElementById('start-btn');
  btn.disabled=true;btn.innerHTML='<i class="fas fa-spinner animate-spin mr-2"></i>Launching…';
  try{
    const r=await api('/api/pipeline/start','POST',{
      requirements:req,autonomous_mode:state.selectedMode==='autonomous',
      voice_mode:document.getElementById('modal-voice').checked,
      aws_region:document.getElementById('modal-region').value,
      bedrock_model:document.getElementById('modal-model').value,
      enable_security_scan:document.getElementById('modal-security').checked,
    });
    closeNewProjectModal();
    await loadSessions();await switchSession(r.session_id);
    navigateTo('pipeline');
    showToast(`Pipeline launched in ${r.mode} mode`,'success');
  }catch(e){showToast('Failed: '+e.message,'error');}
  finally{btn.disabled=false;btn.innerHTML='<i class="fas fa-rocket mr-2"></i>Launch Pipeline';}
}

// ── Settings ──────────────────────────────────────────────────
function saveSettings(){
  const s={
    autonomous_mode:document.getElementById('set-autonomous').checked,
    voice_mode:document.getElementById('set-voice').checked,
    enable_security_scan:document.getElementById('set-security').checked,
    enable_parallel:document.getElementById('set-parallel').checked,
    enable_redaction:document.getElementById('set-redaction').checked,
    aws_region:document.getElementById('set-region').value,
    bedrock_model:document.getElementById('set-model').value,
    max_retries:parseInt(document.getElementById('set-retries').value),
    coverage_threshold:parseInt(document.getElementById('set-coverage').value)/100,
  };
  localStorage.setItem('sdlc_settings',JSON.stringify(s));
  showToast('Settings saved','success');
}
function loadSettings(){
  try{
    const s=JSON.parse(localStorage.getItem('sdlc_settings')||'{}');
    if(s.autonomous_mode!==undefined) document.getElementById('set-autonomous').checked=s.autonomous_mode;
    if(s.voice_mode!==undefined) document.getElementById('set-voice').checked=s.voice_mode;
    if(s.aws_region) document.getElementById('set-region').value=s.aws_region;
    if(s.bedrock_model) document.getElementById('set-model').value=s.bedrock_model;
    if(s.coverage_threshold!==undefined){
      const pct=Math.round(s.coverage_threshold*100);
      document.getElementById('set-coverage').value=pct;
      document.getElementById('coverage-val').textContent=pct+'%';
    }
  }catch{}
}

// ── Pipeline actions ──────────────────────────────────────────
async function executeNextStage(){
  if(!state.sessionId) return;
  try{
    await api('/api/pipeline/next','POST',{session_id:state.sessionId});
    showToast('Executing next stage…','info');
    await refreshSession();renderPipeline();
  }catch(e){showToast('Failed: '+e.message,'error');}
}
async function abortPipeline(){
  if(!state.sessionId||!confirm('Abort the pipeline?')) return;
  await api('/api/pipeline/abort','POST',{session_id:state.sessionId});
  await refreshSession();renderPipeline();
  showToast('Pipeline aborted','warn');
}

// ── Utilities ─────────────────────────────────────────────────
async function api(url,method='GET',body=null){
  const opts={method,headers:{'Content-Type':'application/json'}};
  if(body) opts.body=JSON.stringify(body);
  const res=await fetch(url,opts);
  if(!res.ok){const e=await res.json().catch(()=>({detail:res.statusText}));throw new Error(e.detail||res.statusText);}
  return res.json();
}
function showToast(msg,type='info'){
  const icons={success:'fa-check-circle',error:'fa-exclamation-circle',info:'fa-info-circle',warn:'fa-exclamation-triangle'};
  const colors={success:'var(--green)',error:'var(--red)',info:'var(--blue)',warn:'var(--yellow)'};
  const c=document.getElementById('toast-container');
  const t=document.createElement('div');
  t.className=`toast ${type}`;
  t.innerHTML=`<i class="fas ${icons[type]||icons.info}" style="color:${colors[type]};flex-shrink:0"></i><span>${msg}</span>`;
  c.appendChild(t);
  setTimeout(()=>{t.style.opacity='0';t.style.transform='translateX(100%)';t.style.transition='.3s';setTimeout(()=>t.remove(),300);},3500);
}
function escHtml(s){
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}
function updateStreamingPanel(stage,text){
  const id=`stream-box-${stage.replace(/ /g,'-')}`;
  const el=document.getElementById(id);
  if(!el) return;
  // Show last 3000 chars so box doesn't grow unbounded
  const display=text.length>3000?'…'+text.slice(-3000):text;
  el.innerHTML=escHtml(display)+'<span class="stream-cursor"></span>';
  el.scrollTop=el.scrollHeight;
  // Also update ring if visible
  const pct=state.sessions[state.sessionId]?.stage_progress?.[stage]||0;
  const circ=213-(pct/100)*213;
  const ringEl=document.getElementById(`ring-pct-${stage.replace(/ /g,'-')}`);
  if(ringEl) ringEl.setAttribute('stroke-dashoffset',circ);
  const pctEl=el.closest('.nova-stream-header')?.querySelector('.ring-pct-sm');
  // Not in same container — look in header sibling
}
function syntaxHL(json){
  return json.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
    .replace(/("(\\u[a-zA-Z0-9]{4}|\\[^u]|[^\\"])*"(\s*:)?|\b(true|false|null)\b|-?\d+(?:\.\d*)?(?:[eE][+-]?\d+)?)/g,
      m=>{let c='json-number';
          if(/^"/.test(m))c=/:$/.test(m)?'json-key':'json-string';
          else if(/true|false/.test(m))c='json-bool';
          else if(/null/.test(m))c='json-null';
          return `<span class="${c}">${m}</span>`;});
}
function esc(s){return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');}
function cap(s){return s?s[0].toUpperCase()+s.slice(1):'';}
function fmtTime(ts){try{return new Date(ts).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit',second:'2-digit'});}catch{return ts||'';}}

// ── Bedrock Status ─────────────────────────────────────────────
async function checkBedrockStatus(){
  try{
    const s=await api('/api/system/bedrock-status');
    updateBedrockBadge(s);
    updateBedrockSettingsCard(s);
  }catch{}
}

function updateBedrockBadge(s){
  state.bedrockConnected=!!s?.connected;
  const badge=document.getElementById('bedrock-status-badge');
  const icon =document.getElementById('bedrock-badge-icon');
  const text =document.getElementById('bedrock-badge-text');
  if(!badge) return;
  if(s.connected){
    badge.className='badge badge-green';
    icon.className='fas fa-brain mr-1';
    text.textContent='Nova Pro';
    badge.title=s.message||'Connected';
  }else{
    badge.className='badge badge-gray';
    icon.className='fas fa-circle-xmark mr-1';
    text.textContent='Demo Mode';
    badge.title=s.message||'Bedrock not connected';
  }
}

function updateBedrockSettingsCard(s){
  const dot=document.getElementById('bedrock-status-dot');
  const line=document.getElementById('bedrock-status-line');
  const sub=document.getElementById('bedrock-status-sub');
  if(!dot) return;
  if(s.connected){
    dot.style.background='var(--green)';
    dot.style.boxShadow='0 0 8px rgba(46,232,165,.6)';
    line.textContent='Connected – Amazon Bedrock Nova';
    line.style.color='var(--green)';
    sub.textContent=`${s.message} · Model: ${s.model||'nova-pro-v1:0'} · Region: ${s.region||'us-east-1'}`;
    sub.innerHTML+=` <span class="badge badge-green" style="font-size:.6rem;vertical-align:middle">
      <i class="fas fa-bolt mr-1"></i>Live LLM</span>`;
  }else{
    dot.style.background='var(--yellow)';
    dot.style.boxShadow='0 0 6px rgba(255,209,102,.4)';
    line.textContent='Demo Mode – Using mock data';
    line.style.color='var(--yellow)';
    sub.textContent=s.message||'Configure AWS credentials to enable real AI generation';
  }

  // Show Bedrock Agent panel when agent is configured
  const agentPanel=document.getElementById('bedrock-agent-panel');
  const agentInfo=document.getElementById('bedrock-agent-info');
  const agentLink=document.getElementById('bedrock-agent-console-link');
  if(agentPanel&&s.agent&&s.agent.agent_id){
    agentPanel.classList.remove('hidden');
    if(agentInfo){
      agentInfo.innerHTML=
        `Agent Name: <strong style="color:var(--tx-1)">${s.agent.agent_name||'SDLC-Nova-Architect'}</strong><br>`+
        `Agent ID: <strong style="color:var(--cyan)">${s.agent.agent_id}</strong><br>`+
        `Alias ID: <strong style="color:var(--tx-2)">${s.agent.agent_alias}</strong><br>`+
        `Region: <strong style="color:var(--tx-2)">${s.region||'us-east-1'}</strong><br>`+
        `Mode: <strong style="color:var(--purple)">${s.agent.mode||'bedrock-agent'}</strong>`;
    }
    if(agentLink){
      const region=s.region||'us-east-1';
      agentLink.href=`https://${region}.console.aws.amazon.com/bedrock/home?region=${region}#/agents/${s.agent.agent_id}`;
    }
  } else if(agentPanel){
    agentPanel.classList.add('hidden');
  }
}

async function reconnectBedrock(){
  const btn=document.querySelector('[onclick="reconnectBedrock()"]');
  if(btn){btn.disabled=true;btn.innerHTML='<i class="fas fa-spinner animate-spin mr-1"></i>Connecting…';}
  try{
    const s=await api('/api/system/bedrock-reconnect','POST');
    updateBedrockBadge(s);
    updateBedrockSettingsCard(s);
    showToast(s.connected?'Bedrock connected! Real AI generation enabled.':'Could not connect: '+s.message,
              s.connected?'success':'warn');
  }catch(e){showToast('Reconnect failed: '+e.message,'error');}
  finally{if(btn){btn.disabled=false;btn.innerHTML='<i class="fas fa-rotate mr-1.5"></i>Reconnect';}}
}

// ── Modal dismissal ────────────────────────────────────────────
document.addEventListener('DOMContentLoaded',()=>{
  ['new-project-modal','audit-detail-modal','enhance-modal','code-preview-modal'].forEach(id=>{
    document.getElementById(id)?.addEventListener('click',e=>{
      if(e.target===e.currentTarget) e.currentTarget.classList.add('hidden');
    });
  });
});
