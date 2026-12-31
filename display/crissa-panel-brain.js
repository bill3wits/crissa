/* THE BRAIN CARD AND THE FREE ROOM (build 26, slices a + c; lib/crissa_panel_brain.py). Injected by the server only when
   CRISSA_PANEL_BRAIN is on. One either / or control (the lit segment is in use), one status line for the pointed-at choice
   (its card figure = the change from the brain in use, measured; "unknown" otherwise), switch / Pull, Custom = the brains
   already on this computer. Top right: "card N GB free · disk N GB free", read when the page is drawn. Few words; the hover
   carries them (the menu mock's vocabulary). Nothing here says her or she: the worn agent's name, or "the agent". */
(function(){
"use strict";
var B=null, pt=null, poll=null, laneSel="ops", brainDevOn=false, readmeState=null, devState=null, laneMsg="", easyDraft={}, devDraft={}, devKindSel={}, regMsg="", regDelConfirm=null;
function $(i){return document.getElementById(i);}
function el(t,c,x){var e=document.createElement(t); if(c) e.className=c; if(x!=null) e.textContent=x; return e;}
var css=el("style"); css.textContent=
"#brainCard{margin:.4rem 0 .7rem;padding:.7rem .9rem;border:1px solid rgba(255,255,255,.08);border-radius:12px;background:rgba(255,255,255,.025);font:14px/1.4 system-ui,sans-serif;color:#e6e8ec;max-width:46rem}"+
"#brainCard h2{font-size:15px;margin:0 0 .55rem;display:flex;align-items:center;gap:.5rem}"+
"#brainCard .lamp{width:9px;height:9px;border-radius:50%;background:#5b6b7a;display:inline-block}#brainCard .lamp.ok{background:#3fbf7f}#brainCard .lamp.warn{background:#d9a441}#brainCard .lamp.bad{background:#d9534f}"+
"#brainCard .seg{display:flex;border:1px solid #262a33;border-radius:10px;overflow:hidden}"+
"#brainCard .seg button{flex:1;text-align:center;padding:7px 6px;color:#8b93a3;background:transparent;border:0;border-left:1px solid #262a33;cursor:pointer;font:inherit}#brainCard .seg button:first-child{border-left:0}"+
"#brainCard .seg button.lit{background:#24324a;color:#e6e8ec}#brainCard .seg button.pt{outline:2px solid #6aa8ff;outline-offset:-2px;color:#e6e8ec}#brainCard .seg button.off{opacity:.5}"+
"#brainCard .status{display:flex;align-items:center;gap:.6rem;margin:.55rem .1rem .1rem;flex-wrap:wrap}"+
"#brainCard .pill{font-size:12px;padding:2px 8px;border-radius:99px;border:1px solid #262a33;color:#8b93a3}#brainCard .pill.g{color:#3fbf7f}#brainCard .pill.a{color:#d9a441}#brainCard .pill.r{color:#d9534f}"+
"#brainCard .key{background:#1f2430;color:#e6e8ec;border:1px solid #262a33;border-radius:8px;padding:2px 10px;cursor:pointer;font-size:12px}#brainCard .key[disabled]{opacity:.45;cursor:not-allowed}"+
"#brainCard .sub{color:#8b93a3;font-size:12px}#brainCustom{margin-top:.5rem}#brainCustom select{background:#15171c;color:#e6e8ec;border:1px solid #262a33;border-radius:8px;padding:3px 6px;font:inherit;max-width:100%}"+
"#brainCard .from{flex-basis:100%;color:#8b93a3;font-size:12px;word-break:break-all;user-select:text}#brainCard .from a{color:#9fb7d8}"+
"#brainCard .why{flex-basis:100%;color:#8b93a3;font-size:12px}"+
"#brainRoads{margin-top:.6rem;padding-top:.45rem;border-top:1px solid #262a33;color:#8b93a3;font-size:12px}"+
"#brainRoads .cmd{font-family:ui-monospace,Menlo,Consolas,monospace;color:#b9c0cc;word-break:break-all;user-select:text}"+
"#brainRoads ol{margin:.15rem 0 0 1.3rem;padding:0}#brainWould{margin-top:.35rem}"+
"#brainLanes{margin-top:.6rem;padding-top:.55rem;border-top:1px solid #262a33;font-size:12px}"+
"#brainLanes .lhead{display:flex;align-items:center;gap:.45rem;flex-wrap:wrap;margin-bottom:.45rem}"+
"#brainLanes .lgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(13rem,1fr));gap:.4rem .6rem;margin:.45rem 0}"+
"#brainLanes label.fld{display:flex;flex-direction:column;gap:.15rem;color:#8b93a3;font-size:11px}"+
"#brainLanes input,#brainLanes select,#brainLanes textarea{background:#15171c;color:#e6e8ec;border:1px solid #262a33;border-radius:6px;padding:3px 6px;font:inherit}"+
"#brainLanes textarea{width:100%;min-height:9rem;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:11px;box-sizing:border-box}"+
"#brainReadmeDrawer{margin-top:.5rem;padding:.55rem;border:1px solid #262a33;border-radius:8px;background:#111419;max-height:18rem;overflow:auto}"+
"#brainReadmeDrawer pre{margin:.35rem 0 0;white-space:pre-wrap;word-break:break-word;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:11px;color:#d6dae2}"+
"#brainDevBox{margin-top:.5rem;padding:.55rem;border:1px solid #262a33;border-radius:8px;background:#111419}"+
"#brainDevBox .rofile{margin:.35rem 0;padding:.35rem;border:1px solid #1f2430;border-radius:6px;color:#8b93a3}"+
"#brainDevBox .rofile pre{margin:.25rem 0 0;white-space:pre-wrap;word-break:break-word;max-height:8rem;overflow:auto;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:11px;color:#aeb6c4}"+
"#brainRegistry{margin-top:.6rem;padding-top:.55rem;border-top:1px solid #262a33;font-size:12px}"+
"#brainRegistry .rhead{display:flex;align-items:center;gap:.45rem;margin-bottom:.35rem}"+
"#brainRegistry .rrow{display:flex;align-items:center;gap:.45rem;flex-wrap:wrap;padding:.35rem .45rem;margin:.25rem 0;border:1px solid #262a33;border-radius:8px;background:#111419}"+
"#brainRegistry .rname{font-weight:600;color:#e6e8ec}"+
"#brainRegistry .rask{flex-basis:100%;display:flex;align-items:center;gap:.45rem;flex-wrap:wrap;margin-top:.2rem}"+
"#brainFree{margin-left:auto;color:#8b93a3;font-size:12px;align-self:center;cursor:help}";
document.head.appendChild(css);
function gb(n){ return Math.abs(n)>=10?n.toFixed(0):n.toFixed(1); }
var PHASE={measuring:["working","a"],waiting:["waiting for a quiet moment","a"],switching:["switching","a"],testing:["testing","a"],
  putting_back:["putting the old one back","a"],passed:["switched · tested ✓","g"],put_back:["failed its test · put back ✓","r"],
  put_back_down:["failed its test · the old one did not come back","r"],
  interrupted:["stopped unexpectedly · which brain serves is not known","r"],not_switched:["not switched","r"]};
var HOVER_SWITCH="Switches at the next quiet moment, then checks that the new brain is the one answering and tests it: it answers, uses a tool, both side asks answer, and it keeps its speed. If the check or the test fails, the old brain comes back by itself. The agent is quiet meanwhile.";
/* THE BRAIN REALLY SERVING AND THE START ROAD (build 31, lib/crissa_brain_serving.py, crissa_panel_brain.road_refusal). B.serving = one line
   under the title: the model folder the server runs, "unknown" when it cannot be told, or that no brain answers; its hover says where it was read.
   B.road.ok === false = no way to start another brain from here: every switch key is greyed and disabled and ONE line says why, before any press. */
function servingLine(card){ var sv=B&&B.serving; if(!sv||!sv.line) return; var d=el("div","sub",sv.line); d.title=sv.hover||""; d.setAttribute("data-serving",sv.state||""); d.style.margin="0 .1rem .5rem"; card.appendChild(d); }
/* THE STORED START AND STOP PAIRS (build 31, lib/crissa_brain_roads.py; CRISSA_BRAIN_SWAP_ROAD report | 1 | 0). B.roads = a read-out row under the
   status: one line per brain with its start and stop command as stored on this computer, which brain a boot starts, and for the pointed-at brain
   what a press runs (or, at report, WOULD run), command by command. Text only (textContent): nothing here runs, writes or posts a command.
   A brain's own road (c.road, set when the stored pairs are the road) wins over the card's general one (B.road). */
function roadOf(c){ return (c&&c.road)?c.road:((B&&B.road)||null); }
function noRoad(c){ var r=roadOf(c); return !!(r&&r.ok===false); }
function roadKey(b,c){ if(!noRoad(c)) return false; b.disabled=true; b.title=roadOf(c).why||""; b.setAttribute("data-noroad","1"); return true; }
function roadLine(st,c){ if(!noRoad(c)) return; var d=el("div","why",roadOf(c).why||""); d.setAttribute("data-noroad","line"); st.appendChild(d); }
function drawWould(id){ var w=$("brainWould"); if(!w) return; w.textContent=""; var R=B&&B.roads, p=(R&&R.would&&id)?R.would[id]:null;
  w.hidden=!(p&&p.head)||running(); if(w.hidden) return; w.setAttribute("data-roads-would",id); w.appendChild(el("div","sub",p.head));
  var ol=el("ol"); (p.ok?(p.lines||[]):[p.why||""]).forEach(function(t){ ol.appendChild(el("li","cmd",t)); }); w.appendChild(ol); }
function roadsRow(card,id){ var R=B&&B.roads; if(!R) return; var d=el("div"); d.id="brainRoads"; d.setAttribute("data-roads",R.mode||""); d.title=R.hover||"";
  d.appendChild(el("div","sub",R.line||""));
  (R.rows||[]).forEach(function(x){ var r=el("div","cmd",x.line||""); r.setAttribute("data-roads-row",x.key||""); if(x.boot) r.title="The stored boot brain"; d.appendChild(r); });
  (R.problems||[]).forEach(function(t){ var q=el("div","sub",t); q.setAttribute("data-roads-problem","1"); d.appendChild(q); });
  if(R.boot&&R.boot.line){ var b=el("div","sub",R.boot.line); b.title=R.boot.hover||""; b.setAttribute("data-roads-boot",R.boot.key||""); d.appendChild(b); }
  var w=el("div"); w.id="brainWould"; w.hidden=true; d.appendChild(w); card.appendChild(d); drawWould(id); }
/* WHERE THE CARD SITS (build 27): Core holds the Ops and Crew loads, so with the second look (#v2root) the brain card
   heads the "Core" tab's view right under the tab bar; on any other tab it is off the page. V2 redraws its view every
   few seconds (root.textContent=""), so a watcher puts the card back after each redraw, before the frame is painted.
   Without the second look it sits after the header, as before. The free-room line stays in the header (top right). */
var KIT_TAB="core", CARD=null;
function card(){ if(!CARD){ CARD=$("brainCard")||el("section"); CARD.id="brainCard"; } return CARD; }
function v2tab(){ var b=document.querySelector('#v2tabs [aria-selected="true"]'); return b?b.getAttribute("data-tab"):null; }
function place(){
  var c=card(), root=$("v2root"), head=document.querySelector(".panel.deck header.crown")||document.querySelector("header.crown");
  if(root){
    if(v2tab()===KIT_TAB){ var bar=$("v2tabs"), at=(bar&&bar.parentNode===root)?bar.nextSibling:root.firstChild;
      if(c.parentNode!==root||(bar&&c.previousSibling!==bar)) root.insertBefore(c,at); }
    else if(c.parentNode) c.parentNode.removeChild(c);
  } else if(!c.parentNode||($("v2settings")&&$("v2settings").contains(c))){
    var deck=document.querySelector(".panel.deck")||document.body;
    if(head&&head.parentNode===deck) head.insertAdjacentElement("afterend",c); else deck.insertBefore(c,deck.firstChild); }
  var fr=$("brainFree"); if(!fr){ fr=el("span"); fr.id="brainFree"; }
  if(head&&fr.parentNode!==head) head.appendChild(fr); else if(!head&&!fr.parentNode) c.appendChild(fr);
}
function mount(){ place(); return card(); }
if(window.MutationObserver) new MutationObserver(function(){ place(); }).observe(document.body||document.documentElement,{childList:true,subtree:true});
/* THE ASK (owed in slice e, done 12-05: no browser dialog). The panel had no in-page ask of its own (every ask in it is the
   browser's own dialog), so this one is drawn in the card's status line in the panel's key style: the question, "switch"
   and "cancel"; the detail is in the hover. Nothing is posted until "switch" is pressed. */
function ask(q,yes){ var st=$("brainStatus"); if(!st) return; st.textContent=""; var w=el("span","sub",q); w.title=HOVER_SWITCH; w.setAttribute("data-ask","q"); st.appendChild(w);
  var y=el("button","key","switch"); y.type="button"; y.title=HOVER_SWITCH; y.setAttribute("data-ask","yes"); y.onclick=function(){ yes(); };
  var n=el("button","key","cancel"); n.type="button"; n.title="Nothing changes"; n.setAttribute("data-ask","no"); n.onclick=function(){ draw(); };
  st.appendChild(y); st.appendChild(n); try{ y.focus(); }catch(e){} }
/* THE ADDRESS A PULL FETCHES FROM (build 30, CRISSA_PULL_SOURCE_LINE): "From:" and the whole address, selectable and a link; text only, nothing here fetches it. */
function srcLine(p){ if(!p||!p.source) return null; var d=el("div","from"); d.setAttribute("data-source","1"); d.appendChild(document.createTextNode("From: "));
  var a=el("a",null,p.source); a.href=p.source; a.target="_blank"; a.rel="noopener"; d.appendChild(a); return d; }
function withSrc(t,p){ return (t||"")+((p&&p.source)?(t?" ":"")+"From: "+p.source:""); }
function pulling(){ return !!(B&&B.choices&&B.choices.some(function(c){ return c.pull&&c.pull.state==="pulling"; })); }
/* THE PULL KEY (build 28, plan C2): the licence is shown BEFORE the press (a link to its text); a row with a use restriction also
   needs the tick. Nothing is switched or started by a pull: when the folder is whole, the card offers its switch key. */
function pullAsk(c,p){ var st=$("brainStatus"); if(!st) return; st.textContent="";
  var q=el("span","sub","Pull "+c.label+" ("+p.size_gb+" GB)? Licence: "+p.license+"."); q.setAttribute("data-ask","q"); q.title=p.why||""; st.appendChild(q);
  if(p.license_text){ var a=el("a",null," text"); a.href=p.license_text; a.target="_blank"; a.rel="noopener"; st.appendChild(a); }
  var cb=null; if(p.use_restriction){ var lb=el("label","sub","I accept the licence: "); cb=el("input"); cb.type="checkbox"; cb.setAttribute("data-licence","1"); lb.appendChild(cb); st.appendChild(lb); }
  var y=el("button","key","pull"); y.type="button"; y.setAttribute("data-ask","yes"); y.title="Downloads the tested files. Nothing is switched or started."; if(cb){ y.disabled=true; cb.onchange=function(){ y.disabled=!cb.checked; }; }
  y.onclick=function(){ postPull(c.id,!cb||cb.checked); };
  var n=el("button","key","cancel"); n.type="button"; n.setAttribute("data-ask","no"); n.title="Nothing is downloaded"; n.onclick=function(){ draw(); };
  st.appendChild(y); st.appendChild(n); var sa=srcLine(p); if(sa) st.appendChild(sa); try{ y.focus(); }catch(e){} }
function postPull(id,lic){
  fetch("/v1/brain",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({pull:id,licence:!!lic})}).then(function(r){return r.json();}).then(function(j){
    if(j&&j.ok){ load().then(function(){ watch(); }); } else { draw(); msg((j&&(j.error||j.note||j.why))||"refused"); }
  }).catch(function(e){ msg(String(e)); }); }
function running(){ var p=B&&B.switch&&B.switch.phase; return ["measuring","waiting","switching","testing","putting_back"].indexOf(p)>=0; }
function parseStrictInt(raw,lbl,min,max){
  var s=String(raw==null?"":raw).trim();
  if(s==="") return {ok:true,value:null};
  if(!/^-?\d+$/.test(s)) return {ok:false,error:lbl+" must be a whole number."};
  var n=Number(s);
  if(!Number.isFinite(n)||n<min||n>max) return {ok:false,error:lbl+" must be between "+min+" and "+max+"."};
  return {ok:true,value:n};
}
function parseStrictFloat(raw,lbl,min,max){
  var s=String(raw==null?"":raw).trim();
  if(s==="") return {ok:true,value:null};
  var n=Number(s);
  if(!Number.isFinite(n)) return {ok:false,error:lbl+" must be a finite number."};
  if(n<min||n>max) return {ok:false,error:lbl+" must be between "+min+" and "+max+"."};
  return {ok:true,value:n};
}
function _draftFor(ln){ if(!easyDraft[ln]) easyDraft[ln]={}; return easyDraft[ln]; }
function laneControls(card){
  if(!(B&&B.brain_flags_on)) return;
  var prevFocus=document.activeElement;
  var focusKey=prevFocus&&prevFocus.getAttribute?(prevFocus.getAttribute("data-flag")||(prevFocus.getAttribute("data-dev-content")?"__dev_ta__":"")):"";
  var focusStart=null, focusEnd=null;
  if(focusKey&&prevFocus&&typeof prevFocus.selectionStart==="number"){ try{ focusStart=prevFocus.selectionStart; focusEnd=prevFocus.selectionEnd; }catch(e){} }
  var splitOn=!!(B&&B.krew_vram_fit_on);
  if(splitOn) laneSel="ops";
  var laneList=splitOn?["ops"]:["ops","crew"];
  var sec=el("div"); sec.id="brainLanes";
  var head=el("div","lhead");
  head.appendChild(el("span","sub",splitOn?"Lane:":"Lanes:"));
  laneList.forEach(function(ln){
    var info=ln==="ops"?(B.ops_lane||{}):(B.crew_lane||{});
    var lb=(ln==="ops"?"Ops":"Crew")+(info.model?(" ("+String(info.model).split("/").pop()+")"):"");
    var b=el("button","key"+(laneSel===ln?" lit":""),lb); b.type="button";
    b.setAttribute("data-lane-btn",ln);
    b.setAttribute("aria-pressed",laneSel===ln?"true":"false");
    b.onclick=function(){ laneSel=ln; readmeState=null; devState=null; laneMsg=""; if(brainDevOn) loadDev(laneSel); draw(); };
    head.appendChild(b);
  });
  var rmBtn=el("button","key","Model README"); rmBtn.type="button"; rmBtn.setAttribute("data-readme-btn",laneSel);
  rmBtn.title="Open the active "+laneSel+" model README.md (read-only)";
  rmBtn.onclick=function(){ openReadme(laneSel); };
  head.appendChild(rmBtn);
  var dvBtn=el("button","key"+(brainDevOn?" lit":""),brainDevOn?"Dev Mode: On":"Dev Mode");
  dvBtn.type="button"; dvBtn.id="bBrainDevMode";
  dvBtn.setAttribute("aria-pressed",brainDevOn?"true":"false");
  dvBtn.title="Explicit opt-in Dev Mode for inspecting read-only files and editing user-owned overrides (face-gated)";
  dvBtn.onclick=function(){ brainDevOn=!brainDevOn; if(brainDevOn) loadDev(laneSel); draw(); };
  head.appendChild(dvBtn);
  sec.appendChild(head);
  var hint=el("div","sub",laneSel==="crew"
    ?"Crew (:8005) is the second brain for Krew. Start it on the Krew tab — it checks live free GPU memory against the card table and shares Ops automatically when there is not room."
    :(splitOn?"Ops (:8000) is the main local brain. Tuning memory fraction or context size here applies to Ops with automatic rollback on failure. Crew controls live on the Krew tab."
      :"Ops (:8000) is the main local brain. Tuning memory fraction or context size here applies to Ops with automatic rollback on failure."));
  hint.setAttribute("data-lane-hint",laneSel);
  hint.style.marginTop="4px";
  sec.appendChild(hint);
  var curInfo=laneSel==="ops"?(B.ops_lane||{}):(B.crew_lane||{});
  var flags=(curInfo&&curInfo.flags)||{};
  var dr=_draftFor(laneSel);
  function valOf(key,fb){ return Object.prototype.hasOwnProperty.call(dr,key)?dr[key]:fb; }
  var grid=el("div","lgrid");
  function mkSel(key,lbl,opts,curVal){
    var lb=el("label","fld",lbl); var s=el("select"); s.setAttribute("data-flag",key);
    var dv=valOf(key,curVal);
    opts.forEach(function(o){ var op=el("option",null,o[1]); op.value=o[0]; if(String(dv)===(o[0])) op.selected=true; s.appendChild(op); });
    s.onchange=function(){ _draftFor(laneSel)[key]=s.value; };
    lb.appendChild(s); grid.appendChild(lb); return s;
  }
  function mkNum(key,lbl,curVal,min,max,step){
    var lb=el("label","fld",lbl); var inp=el("input"); inp.type="number"; inp.min=String(min); inp.max=String(max);
    inp.step=String(step); inp.setAttribute("data-flag",key); inp.placeholder="default";
    var fb=(curVal!=null&&curVal!=="")?String(curVal):"";
    inp.value=valOf(key,fb);
    inp.oninput=function(){ _draftFor(laneSel)[key]=inp.value; };
    lb.appendChild(inp); grid.appendChild(lb); return inp;
  }
  var fEffort=mkSel("reasoning_effort","Reasoning effort",[["","default"],["low","low"],["medium","medium"],["high","high"],["xhigh","xhigh"]],flags.reasoning_effort||"");
  var fThink=mkSel("enable_thinking","Enable thinking",[["","default"],["true","on"],["false","off"]],flags.enable_thinking===true?"true":(flags.enable_thinking===false?"false":""));
  var fBudget=mkNum("thinking_budget","Thinking budget (0..32768)",flags.thinking_budget,0,32768,1);
  var fSeqs=mkNum("max_num_seqs","Max concurrent sequences (1..256)",flags.max_num_seqs,1,256,1);
  var fCtx=mkNum("context_length","Context length (2048..1048576)",flags.context_length,2048,1048576,512);
  var fGpu=mkNum("gpu_memory_utilization","GPU memory utilization (0.10..0.98)",flags.gpu_memory_utilization,0.10,0.98,0.01);
  sec.appendChild(grid);
  var actRow=el("div","lhead");
  var applyBtn=el("button","key","Apply & test (auto-rollback)"); applyBtn.type="button"; applyBtn.setAttribute("data-apply-flags",laneSel);
  applyBtn.title="Saves validated Easy-mode flags, runs swap/test, and automatically restores previous flags on failure.";
  applyBtn.onclick=function(){
    var pb=parseStrictInt(fBudget.value,"Thinking budget",0,32768);
    if(!pb.ok){ laneMsg=pb.error; draw(); return; }
    var ps=parseStrictInt(fSeqs.value,"Max concurrent sequences",1,256);
    if(!ps.ok){ laneMsg=ps.error; draw(); return; }
    var pc=parseStrictInt(fCtx.value,"Context length",2048,1048576);
    if(!pc.ok){ laneMsg=pc.error; draw(); return; }
    var pg=parseStrictFloat(fGpu.value,"GPU memory utilization",0.10,0.98);
    if(!pg.ok){ laneMsg=pg.error; draw(); return; }
    var patch={
      reasoning_effort:fEffort.value,
      enable_thinking:fThink.value===""?null:(fThink.value==="true"),
      thinking_budget:pb.value,
      max_num_seqs:ps.value,
      context_length:pc.value,
      gpu_memory_utilization:pg.value
    };
    applyBtn.disabled=true; laneMsg="Applying and testing…"; draw();
    fetch("/v1/brain/flags",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({lane:laneSel,flags:patch})})
      .then(function(r){ return r.json(); })
      .then(function(j){
        if(j&&j.ok){ delete easyDraft[laneSel]; laneMsg="Applied and passed for "+laneSel+"."; load(); }
        else if(j&&j.rolled_back){ laneMsg="Failed test — rolled back automatically: "+(j.error||""); load(); }
        else { laneMsg=(j&&(j.error||j.note))||"Refused"; draw(); }
      }).catch(function(e){ laneMsg=String(e); draw(); });
  };
  actRow.appendChild(applyBtn);
  if(laneMsg){ var ms=el("span","sub",laneMsg); ms.setAttribute("data-lane-msg","1"); actRow.appendChild(ms); }
  sec.appendChild(actRow);
  if(readmeState){
    var rd=el("div"); rd.id="brainReadmeDrawer"; rd.setAttribute("role","region"); rd.setAttribute("aria-label","Model README");
    var dh=el("div","lhead");
    dh.appendChild(el("strong",null,(readmeState.model||laneSel)+" README (read-only)"));
    var cl=el("button","key","Close"); cl.type="button"; cl.onclick=function(){ readmeState=null; draw(); };
    dh.appendChild(cl); rd.appendChild(dh);
    var rp=el("pre",null,readmeState.ok?(readmeState.text||""):(readmeState.error||"Unavailable"));
    rd.appendChild(rp); sec.appendChild(rd);
  }
  if(brainDevOn){
    var dv=el("div"); dv.id="brainDevBox";
    dv.appendChild(el("div","sub",(devState&&devState.note)||"Loading Dev Mode files…"));
    if(devState&&devState.ok){
      (devState.read_only_files||[]).forEach(function(rf){
        var rb=el("div","rofile");
        rb.appendChild(el("div",null,(rf.label||rf.kind)+" — "+rf.path+" (read-only)"));
        if(rf.exists&&rf.content) rb.appendChild(el("pre",null,rf.content));
        dv.appendChild(rb);
      });
      var edFiles=devState.editable_files||[];
      if(edFiles.length){
        var esel=el("select"); esel.setAttribute("data-dev-kind","1");
        var pickedKind=devKindSel[laneSel]||edFiles[0].kind;
        var pickedIdx=0;
        edFiles.forEach(function(ef,ix){ var op=el("option",null,ef.label||ef.kind); op.value=ef.kind; if(ef.kind===pickedKind){ op.selected=true; pickedIdx=ix; } esel.appendChild(op); });
        pickedKind=edFiles[pickedIdx].kind;
        var dkey=laneSel+":"+pickedKind;
        var ta=el("textarea"); ta.setAttribute("data-dev-content","1");
        ta.value=Object.prototype.hasOwnProperty.call(devDraft,dkey)?devDraft[dkey]:(edFiles[pickedIdx].content||"");
        ta.oninput=function(){ devDraft[laneSel+":"+esel.value]=ta.value; };
        esel.onchange=function(){
          devKindSel[laneSel]=esel.value;
          var f=edFiles[esel.selectedIndex];
          var nk=laneSel+":"+esel.value;
          ta.value=Object.prototype.hasOwnProperty.call(devDraft,nk)?devDraft[nk]:((f&&f.content)||"");
        };
        var dRow=el("div","lhead"); dRow.appendChild(esel);
        var saveBtn=el("button","key","Save & test override"); saveBtn.type="button"; saveBtn.setAttribute("data-dev-save","1");
        saveBtn.onclick=function(){
          var activeKind=esel.value, activeKey=laneSel+":"+activeKind, activeText=ta.value;
          laneMsg="Saving override and testing…"; draw();
          fetch("/v1/brain/dev",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({lane:laneSel,kind:activeKind,content:activeText})})
            .then(function(r){ return r.json(); })
            .then(function(j){
              if(j&&j.ok){ delete devDraft[activeKey]; laneMsg="Dev override saved and passed."; loadDev(laneSel); }
              else if(j&&j.rolled_back){ laneMsg="Dev override failed test — rolled back: "+(j.error||""); loadDev(laneSel); }
              else { laneMsg=(j&&(j.error||j.note))||"Refused"; draw(); }
            }).catch(function(e){ laneMsg=String(e); draw(); });
        };
        dRow.appendChild(saveBtn); dv.appendChild(dRow); dv.appendChild(ta);
      }
    }
    sec.appendChild(dv);
  }
  card.appendChild(sec);
  if(focusKey){
    var target=focusKey==="__dev_ta__"?sec.querySelector('[data-dev-content="1"]'):sec.querySelector('[data-flag="'+focusKey+'"]');
    if(target){ try{ target.focus(); if(focusStart!=null&&typeof target.setSelectionRange==="function") target.setSelectionRange(focusStart,focusEnd); }catch(e){} }
  }
}
function openReadme(ln){
  readmeState={ok:false,model:ln,error:"Reading README…"}; draw();
  fetch("/v1/brain/readme?lane="+encodeURIComponent(ln),{cache:"no-store"})
    .then(function(r){ return r.json(); })
    .then(function(j){ readmeState=j||{ok:false,error:"Unavailable"}; draw(); })
    .catch(function(e){ readmeState={ok:false,error:String(e)}; draw(); });
}
function loadDev(ln){
  devState=null;
  fetch("/v1/brain/dev?lane="+encodeURIComponent(ln),{cache:"no-store"})
    .then(function(r){ return r.json(); })
    .then(function(j){ devState=j||{ok:false,note:"Unavailable"}; draw(); })
    .catch(function(e){ devState={ok:false,note:String(e)}; draw(); });
}
function postRegistry(payload,onDone){
  regMsg="Working…"; draw();
  fetch("/v1/brain/registry",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)})
    .then(function(r){ return r.json(); })
    .then(function(j){
      if(j&&j.ok){
        regDelConfirm=null;
        regMsg=onDone?onDone(j):"Done.";
        load();
      } else if(j&&j.rolled_back){
        regMsg="Qualification failed — rolled back: "+(j.error||"");
        load();
      } else {
        regMsg=(j&&(j.error||j.note))||"Refused";
        draw();
      }
    }).catch(function(e){ regMsg=String(e); draw(); });
}
function registrySection(card){
  if(!(B&&B.registry_on&&B.registry)) return;
  var sec=el("div"); sec.id="brainRegistry"; sec.setAttribute("data-registry","1");
  var hd=el("div","rhead");
  hd.appendChild(el("strong",null,"Model Registry"));
  if(regMsg){ var rm=el("span","sub",regMsg); rm.setAttribute("data-reg-msg","1"); hd.appendChild(rm); }
  sec.appendChild(hd);
  var rows=(B.registry.entries)||[];
  var stCls={"tested-default":"g","verified":"g","candidate":"a","failed":"r","retired":""};
  rows.forEach(function(r){
    var row=el("div","rrow"); row.setAttribute("data-reg-id",r.id||"");
    row.appendChild(el("span","rname",r.label||r.id||""));
    var badge=el("span","pill "+(stCls[r.status]||""),r.status||"unknown");
    badge.setAttribute("data-reg-status",r.status||""); row.appendChild(badge);
    if(r.active){ var ac=el("span","pill g","active"); row.appendChild(ac); }
    if(r.promoted){ var pr=el("span","pill g","Promoted"); pr.setAttribute("data-reg-promoted",r.id||""); row.appendChild(pr); }
    var licTxt="Licence: "+(r.licence||"none")+(r.use_restriction_accepted?" ✓":(r.use_restriction?" (tick needed)":""));
    row.appendChild(el("span","sub",licTxt));
    var sz=(r.size_gb!=null)?(gb(Number(r.size_gb))+" GB"):"unknown";
    row.appendChild(el("span","sub",sz));
    if(!r.read_only){
      if(r.status==="candidate"||r.status==="failed"){
        var qb=el("button","key","Qualify"); qb.type="button"; qb.setAttribute("data-reg-qualify",r.id);
        qb.onclick=function(){ postRegistry({action:"qualify",id:r.id},function(){ return "Verified "+r.id+"."; }); };
        row.appendChild(qb);
      }
      if(r.status==="verified"&&!r.promoted){
        var repCandidates=rows.filter(function(x){ return !x.read_only&&x.id!==r.id&&x.status!=="retired"; });
        var repSel=null;
        if(repCandidates.length){
          repSel=el("select"); repSel.setAttribute("data-reg-replace",r.id);
          repSel.title="Optionally retire another user entry when promoting";
          var noneOp=el("option",null,"Keep others"); noneOp.value=""; repSel.appendChild(noneOp);
          repCandidates.forEach(function(x){ var op=el("option",null,"Replace "+x.id); op.value=x.id; repSel.appendChild(op); });
          row.appendChild(repSel);
        }
        var pb=el("button","key","Promote"); pb.type="button"; pb.setAttribute("data-reg-promote",r.id);
        pb.onclick=function(){
          var pl={action:"promote",id:r.id};
          if(repSel&&repSel.value) pl.replace_id=repSel.value;
          postRegistry(pl,function(j){ return "Promoted "+r.id+(j&&j.replaced?(" (retired "+j.replaced+")"):"")+"."; });
        };
        row.appendChild(pb);
      }
      if(r.status!=="retired"){
        var rb=el("button","key","Retire"); rb.type="button"; rb.setAttribute("data-reg-retire",r.id);
        rb.onclick=function(){ postRegistry({action:"retire",id:r.id},function(){ return "Retired "+r.id+" (weights kept)."; }); };
        row.appendChild(rb);
      }
      if(!r.active){
        var db=el("button","key","Delete"); db.type="button"; db.setAttribute("data-reg-delete",r.id);
        db.onclick=function(){ regDelConfirm={id:r.id,gb:r.size_gb||0}; draw(); };
        row.appendChild(db);
      }
      if(regDelConfirm&&regDelConfirm.id===r.id){
        var askBox=el("div","rask"); askBox.setAttribute("data-reg-del-confirm",r.id);
        askBox.appendChild(el("span","sub","Delete "+r.id+" weights and free "+gb(Number(regDelConfirm.gb||0))+" GB?"));
        var yes=el("button","key","Confirm delete"); yes.type="button"; yes.setAttribute("data-reg-del-yes",r.id);
        yes.onclick=function(){ postRegistry({action:"delete",id:r.id,confirm_delete:true,confirm_id:r.id},function(j){ return "Deleted "+r.id+" (freed "+gb(Number(j.freed_gb||0))+" GB)."; }); };
        var no=el("button","key","Cancel"); no.type="button"; no.onclick=function(){ regDelConfirm=null; draw(); };
        askBox.appendChild(yes); askBox.appendChild(no);
        row.appendChild(askBox);
      }
    }
    sec.appendChild(row);
  });
  card.appendChild(sec);
}
function draw(){
  var card=mount(); card.textContent="";
  var fr=$("brainFree"), f=(B&&B.free)||{}; fr.textContent=f.line||""; fr.title=f.hover||"Read when this page is drawn"; fr.hidden=!f.line;
  if(!B||B.ok===false){ var h0=el("h2"); h0.appendChild(el("span","lamp")); h0.appendChild(document.createTextNode("Brain")); card.appendChild(h0); card.appendChild(el("div","sub",(B&&B.error)?"cannot read: "+B.error:"reading…")); return; }
  var h=el("h2"), lamp=el("span","lamp "+(running()?"warn":(B.running?"ok":"bad")));
  if(B.serving&&!running()) lamp.className="lamp "+(B.serving.state==="serving"?"ok":(B.serving.state==="down"?"bad":"warn"));
  lamp.title=(B.serving&&B.serving.line)?B.serving.line:(B.running?("In use: "+(B.model||"")):"No brain answers"); h.appendChild(lamp); h.appendChild(document.createTextNode("Brain")); card.appendChild(h);
  servingLine(card);
  var seg=el("div","seg"); seg.title=(B.hover||"")+((B.switch&&B.switch.note)?" "+B.switch.note:""); seg.setAttribute("role","radiogroup");
  var ids=B.choices.map(function(c){return c.id;}); if(pt==null||(ids.indexOf(pt)<0&&pt!=="custom")) pt=B.in_use||ids[0];
  B.choices.forEach(function(c){ var b=el("button",(c.state==="in_use"?"lit":"")+(pt===c.id&&c.state!=="in_use"?" pt":"")+(c.state==="off"?" off":""),c.label);
    b.type="button"; b.title=c.hover; b.setAttribute("data-brain",c.id); b.setAttribute("role","radio"); b.setAttribute("aria-checked",c.state==="in_use"?"true":"false");
    if(B.picker===false){ b.disabled=true; b.className+=" off"; } else b.onclick=function(){ pt=c.id; draw(); }; seg.appendChild(b); });
  var cu=el("button",(B.in_use==="custom"?"lit":"")+(pt==="custom"&&B.in_use!=="custom"?" pt":""),"Custom ▾"); cu.type="button"; cu.setAttribute("data-brain","custom");
  cu.title=B.custom.length?"The brains already on this computer: "+B.custom.map(function(x){return x.label;}).join(", "):"No other brain on this computer";
  if(B.picker===false){ cu.disabled=true; cu.className+=" off"; } else cu.onclick=function(){ pt="custom"; draw(); }; seg.appendChild(cu); card.appendChild(seg);
  var st=el("div","status"); st.id="brainStatus"; card.appendChild(st);
  roadsRow(card,(pt==="custom")?(B.custom.length?"custom:"+B.custom[0].path:""):pt);
  laneControls(card);
  registrySection(card);
  if(B.picker===false){ var nl=el("span","sub",B.nopicker||""); nl.setAttribute("data-nopicker","1"); nl.title=B.hover||""; st.appendChild(nl);
    var sv=B.served||{}; var sl=el("span","sub",sv.line||""); sl.setAttribute("data-served","1"); sl.title=sv.hover||""; if(!(B.serving&&B.serving.line)){ st.appendChild(document.createElement("br")); st.appendChild(sl); } return; }
  if(running()||(B.switch&&PHASE[B.switch.phase]&&B.switch.target)){ var ph=PHASE[B.switch.phase]; var sp=el("span","pill "+ph[1],ph[0]); sp.setAttribute("data-phase",B.switch.phase);
    var why=[B.switch.target]; if(B.switch.why) why.push(B.switch.why); var ck=B.switch.checks||{}; var bad=Object.keys(ck).filter(function(k){return !ck[k];}); if(bad.length) why.push("failed: "+bad.join(", ").replace(/_/g," "));
    if(B.switch.tok_s) why.push(B.switch.tok_s+" tokens a second"); (B.switch.ran||[]).forEach(function(r){ why.push("ran: "+r.command+" (exit "+r.exit+")"); }); if(B.switch.age_s!=null&&!running()) why.push(B.switch.age_s<90?"just now":Math.round(B.switch.age_s/60)+" min ago"); sp.title=why.join(" · "); st.appendChild(sp);
    if(!running()){ var x=el("button","key","✕"); x.type="button"; x.title="hide"; x.onclick=function(){ B.switch={}; draw(); }; st.appendChild(x);
      if(B.switch.why&&B.switch.phase!=="passed"){ var wy=el("div","why",B.switch.why); wy.setAttribute("data-why","1"); st.appendChild(wy); } }
    if(running()){
      if(["switching","testing","putting_back"].indexOf(B.switch.phase)>=0 && B.roads&&B.roads.during&&B.roads.during.line){
        var dl=el("div","why",B.roads.during.line); dl.setAttribute("data-during","1"); st.appendChild(dl);
      }
      return; } }
  if(pt==="custom"){ var box=el("div"); box.id="brainCustom"; if(!B.custom.length){ st.appendChild(el("span","sub","none on this computer")); return; }
    var sel=el("select"); sel.title="The brains already on this computer. Nothing is downloaded."; B.custom.forEach(function(x){ var o=el("option",null,x.label+(x.in_use?" (in use)":"")); o.value=x.path; o.title=x.hover; sel.appendChild(o); });
    var go=el("button","key","switch"); go.type="button"; go.title=HOVER_SWITCH; go.setAttribute("data-switch","custom");
    var why0=null, setRoad=function(){ var x=B.custom[sel.selectedIndex]; go.disabled=false; go.title=HOVER_SWITCH; go.removeAttribute("data-noroad"); go.onclick=null; if(why0&&why0.parentNode) why0.parentNode.removeChild(why0);
      if(!roadKey(go,x)) go.onclick=function(){ if(x.in_use) return; ask("Switch to "+x.label+"?",function(){ post({custom:x.path}); }); };
      roadLine(st,x); why0=st.querySelector('[data-noroad="line"]'); drawWould("custom:"+x.path); };
    sel.onchange=setRoad; st.appendChild(sel); st.appendChild(go); setRoad(); return; }
  var c=B.choices.filter(function(x){return x.id===pt;})[0]; if(!c) return;
  if(c.tested&&c.tested.line){ var tl=el("span","sub",c.tested.line); tl.setAttribute("data-tested",c.tested.state||""); st.appendChild(tl); }
  if(c.proven_for&&c.proven_for.line){ var pf=el("span","sub",c.proven_for.line); pf.setAttribute("data-proven-for",c.id); st.appendChild(pf); }
  if(c.offered===false){ var no=el("span","sub","Not offered: shown on this computer only."); no.setAttribute("data-offered","0"); st.appendChild(no); }
  if(c.state==="in_use"){ st.appendChild(el("span","pill g","in use")); return; }
  if(c.state==="off"){ var o=el("span","pill","off here"); o.title=c.refused; st.appendChild(o); return; }
  if(c.state==="absent"){ var pu=c.pull||{}, pb=el("button","key","Pull"); pb.type="button"; pb.disabled=!pu.ok; pb.title=withSrc(pu.why,pu); pb.setAttribute("data-pull",c.id);
    if(pu.state==="pulling"){ var pp=el("span","pill a","pulling"); pp.title=pu.why||""; st.appendChild(pp); var pl=el("span","sub",pu.line||""); pl.setAttribute("data-pullline",c.id); st.appendChild(pl); var s1=srcLine(pu); if(s1) st.appendChild(s1); watch(); return; }
    pb.onclick=function(){ pullAsk(c,pu); }; st.appendChild(pb); st.appendChild(el("span","sub","not on this computer"));
    if(pu.last_error){ var pe=el("span","pill r","pull stopped"); pe.title=pu.last_error+" Pull again resumes it."; pe.setAttribute("data-pullerr",c.id); st.appendChild(pe); }
    var s2=srcLine(pu); if(s2) st.appendChild(s2);
    return; }
  var fp=el("span","pill"+(c.fit&&c.fit.card_gb!=null?(c.fit.card_gb<=((f.card_gb!=null)?f.card_gb:Infinity)?" g":" r"):""),(c.fit&&c.fit.text)||"card: unknown"); fp.title=(c.fit&&c.fit.hover)||""; fp.setAttribute("data-fit",c.id); st.appendChild(fp);
  if(c.disk_gb!=null){ var dk=el("span","sub",gb(c.disk_gb)+" GB on disk"); dk.title="Its folder's size. Both brains stay on disk so the switch back is quick."; st.appendChild(dk); }
  var sw=el("button","key","switch"); sw.type="button"; sw.title=HOVER_SWITCH; sw.setAttribute("data-switch",c.id);
  if(!roadKey(sw,c)) sw.onclick=function(){ ask("Switch to "+c.label+"?"+((c.proven_for&&c.proven_for.line)?" "+c.proven_for.line:""),function(){ post({choice:c.id}); }); }; st.appendChild(sw);
  if(B.pair&&B.pair.ok===false){ var pw=el("span","pill r","!"); pw.title=B.pair.why; st.appendChild(pw); }
  roadLine(st,c);
}
function msg(t){ var st=$("brainStatus"); if(!st) return; var m=el("span","pill r",t.length>60?t.slice(0,57)+"…":t); m.title=t; m.setAttribute("data-brainmsg","1"); st.appendChild(m); }
function post(body){
  fetch("/v1/brain",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}).then(function(r){return r.json();}).then(function(j){
    if(j&&j.ok){ B.switch=j.switch||{}; draw(); watch(); } else { draw(); msg((j&&(j.error||j.note||j.why))||"refused"); }
  }).catch(function(e){ msg(String(e)); }); }
function load(){ return fetch("/v1/brain",{cache:"no-store"}).then(function(r){return r.json();}).then(function(j){ B=j; draw(); }).catch(function(e){ B={ok:false,error:String(e)}; draw(); }); }
function watch(){ if(poll) return; poll=setInterval(function(){ load().then(function(){ if(!running()&&!pulling()){ clearInterval(poll); poll=null; } }); },3000); }
if(document.readyState==="loading") document.addEventListener("DOMContentLoaded",function(){ load().then(function(){ if(running()||pulling()) watch(); }); });
else load().then(function(){ if(running()||pulling()) watch(); });
})();
