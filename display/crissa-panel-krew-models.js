/* THE KREW MODEL BOX (the Kit tab, under the brain card). The big language models in this computer's Hugging Face hub (weights of 5 GB or more).
   A text model whose weights fit on the card as the language model on port 8005 is bright. One that is in the hub
   and does not fit is dim. The line on a row is the card memory a switch needs or gives back. Pull, the first time
   a model is not on disk, runs the pull script (it installs the Hugging Face library on that first press).
   When CRISSA_KREW_VRAM_FIT is on, this card is self-contained for Crew: lane controls, live VRAM fit badges,
   Ops KV shrink/restore with in-page confirmation, and computed dual-mode cards. */
(function(){
"use strict";
var K=null, pt=null, lastNote="", lastSig="", vramNote="", vramBusy=false, confirmAction=null;
var crewFlagsOpen=false, crewFlagsBusy=false, crewFlagsData=null, crewFlagsDraft={}, crewFlagsMsg="";
var crewReadmeState=null, crewDevOn=false, crewDevState=null, crewDevDraft={}, crewDevKind="";
/* Where the list was scrolled to survives anything that rebuilds or moves it (the panel's 5 s redraw, the 3 s read while a pull
   runs): the top is read before and put back after, and a read that brought nothing new draws nothing. */
var savedTop=0;     /* the person's own scroll, kept as it happens: a list taken out of the page forgets where it was */
function listTop(){ return savedTop; }
function putTop(t){ var l=BOX&&BOX.querySelector&&BOX.querySelector(".list"); if(l&&t) l.scrollTop=t; }
function el(t,c,x){var e=document.createElement(t); if(c) e.className=c; if(x!=null) e.textContent=x; return e;}
function gib(n){ if(n==null||!isFinite(Number(n))) return "?"; var v=Number(n); return Math.abs(v)>=10?v.toFixed(0):v.toFixed(1); }
var css=el("style"); css.textContent=
"#krewModels{margin:.4rem 0 .7rem;padding:.7rem .9rem;border:1px solid rgba(255,255,255,.08);border-radius:12px;background:rgba(255,255,255,.025);font:14px/1.4 system-ui,sans-serif;color:#e6e8ec;max-width:46rem}"+
"#krewModels h2{font-size:15px;margin:0 0 .35rem}#krewModels .sub{color:#8b93a3;font-size:12px;margin:0 0 .45rem}"+
"#krewModels .list{max-height:18rem;overflow:auto;border:1px solid #262a33;border-radius:10px}"+
"#krewModels .row{display:flex;gap:.6rem;align-items:center;flex-wrap:wrap;width:100%;text-align:left;padding:6px 10px;border:0;border-bottom:1px solid #1b222a;background:transparent;color:#e6e8ec;cursor:pointer;font:inherit}"+
"#krewModels .row:last-child{border-bottom:0}#krewModels .row .nm{flex:1;min-width:10rem}#krewModels .row .sw{color:#8b93a3;font-size:12px}"+
"#krewModels .row.fit{background:#1c2a22}#krewModels .row.fit .nm{color:#d7f5e4}#krewModels .row.on{background:#24324a}"+
"#krewModels .row.dim{opacity:.45}#krewModels .row.pt{outline:2px solid #6aa8ff;outline-offset:-2px}"+
"#krewModels .status{display:flex;gap:.5rem;align-items:center;flex-wrap:wrap;margin-top:.5rem}"+
"#krewModels .key{background:#1f2430;color:#e6e8ec;border:1px solid #262a33;border-radius:8px;padding:2px 10px;cursor:pointer;font-size:12px}#krewModels .key[disabled]{opacity:.45;cursor:not-allowed}"+
"#krewModels .key.lit{background:#24324a;border-color:#4b6fa8}"+
"#krewModels .pill{font-size:12px;padding:2px 8px;border-radius:99px;border:1px solid #262a33;color:#8b93a3}"+
"#krewModels .pill.g{color:#3fbf7f;border-color:#2a5a41}#krewModels .pill.a{color:#d9a441;border-color:#6b5220}#krewModels .pill.m{color:#8b93a3}"+
"#krewModels .fitBadge{font-size:11px;padding:1px 7px;border-radius:99px;border:1px solid #262a33;white-space:nowrap}"+
"#krewModels .fitBadge.fits_now{color:#3fbf7f;border-color:#2a5a41;background:rgba(63,191,127,.08)}"+
"#krewModels .fitBadge.fits_with_ops_shrink{color:#d9a441;border-color:#6b5220;background:rgba(217,164,65,.08)}"+
"#krewModels .fitBadge.share_only,#krewModels .fitBadge.unknown{color:#8b93a3}"+
"#krewModels .kvBar{display:flex;align-items:center;gap:.45rem;flex-wrap:wrap;margin:0 0 .5rem;padding:.4rem .5rem;border:1px solid #262a33;border-radius:8px;background:#111419;font-size:12px}"+
"#krewModels .kvBanner{display:flex;align-items:center;gap:.5rem;flex-wrap:wrap;margin:0 0 .5rem;padding:.45rem .6rem;border:1px solid #6b5220;border-radius:8px;background:rgba(217,164,65,.08);font-size:12px}"+
"#krewModels .kvConfirm{margin:.5rem 0;padding:.55rem .65rem;border:1px solid #6b5220;border-radius:8px;background:#15181e;font-size:12px;display:flex;flex-direction:column;gap:.35rem}"+
"#krewModels .kvConfirm .acts{display:flex;gap:.45rem;flex-wrap:wrap;align-items:center}"+
"#krewModels .kvDual{margin-top:.65rem;padding-top:.55rem;border-top:1px solid #262a33}"+
"#krewModels .kvDualCard{margin:.35rem 0;padding:.5rem .6rem;border:1px solid #262a33;border-radius:8px;background:#111419;display:flex;flex-direction:column;gap:.25rem;font-size:12px}"+
"#krewModels .kvDualHead{display:flex;align-items:center;gap:.45rem;flex-wrap:wrap}"+
"#krewModels .kvGrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(12rem,1fr));gap:.35rem .55rem;margin:.35rem 0}"+
"#krewModels label.fld{display:flex;flex-direction:column;gap:.15rem;color:#8b93a3;font-size:11px}"+
"#krewModels input,#krewModels select,#krewModels textarea{background:#15171c;color:#e6e8ec;border:1px solid #262a33;border-radius:6px;padding:3px 6px;font:inherit}"+
"#krewModels textarea{width:100%;min-height:8rem;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:11px;box-sizing:border-box}"+
"#krewModels .kvDrawer{margin:0 0 .5rem;padding:.5rem;border:1px solid #262a33;border-radius:8px;background:#111419;max-height:16rem;overflow:auto}"+
"#krewModels .kvDrawer pre{margin:.3rem 0 0;white-space:pre-wrap;word-break:break-word;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:11px;color:#d6dae2}"+
"#krewModels .rofile{margin:.3rem 0;padding:.35rem;border:1px solid #1f2430;border-radius:6px;color:#8b93a3}"+
"#krewModels .rofile pre{margin:.2rem 0 0;white-space:pre-wrap;word-break:break-word;max-height:7rem;overflow:auto;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:11px;color:#aeb6c4}";
document.head.appendChild(css);
var KIT="krew", BOX=null;
function box(){ if(!BOX){ BOX=document.getElementById("krewModels")||el("section"); BOX.id="krewModels"; } return BOX; }
function v2tab(){ var b=document.querySelector('#v2tabs [aria-selected="true"]'); return b?b.getAttribute("data-tab"):null; }
function krewPresent(){ var n=document.querySelector('#v2root .v2note[data-state]'); return !n || n.getAttribute("data-state")==="ok"; }
function place(){
  var b=box(), root=document.getElementById("v2root");
  if(!root){ if(!b.parentNode) document.body.appendChild(b); return; }
  if(v2tab()!==KIT || !krewPresent()){ if(b.parentNode) b.parentNode.removeChild(b); return; }
  var brain=document.getElementById("brainCard"), bar=document.getElementById("v2tabs");
  var at=brain&&brain.parentNode===root?brain.nextSibling:(bar&&bar.parentNode===root?bar.nextSibling:root.firstChild);
  if(b.parentNode!==root||b.previousSibling!==(brain&&brain.parentNode===root?brain:bar)){ var t=listTop(); root.insertBefore(b,at); putTop(t); }
}
if(window.MutationObserver) new MutationObserver(function(){ place(); }).observe(document.body||document.documentElement,{childList:true,subtree:true});
function ask(q,yes){ var st=document.getElementById("krewStatus"); if(!st) return; st.textContent="";
  st.appendChild(el("span","sub",q));
  var y=el("button","key","use"); y.type="button"; y.onclick=yes;
  var n=el("button","key","cancel"); n.type="button"; n.onclick=function(){ draw(); };
  st.appendChild(y); st.appendChild(n); }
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
function loadCrewFlags(){
  fetch("/v1/brain/flags?lane=crew",{cache:"no-store"})
    .then(function(r){ return r.json(); })
    .then(function(j){ crewFlagsData=j||{ok:false,error:"Unavailable"}; draw(); })
    .catch(function(e){ crewFlagsData={ok:false,error:String(e)}; draw(); });
}
function openCrewReadme(){
  crewReadmeState={ok:false,model:"crew",error:"Reading README…"}; draw();
  fetch("/v1/brain/readme?lane=crew",{cache:"no-store"})
    .then(function(r){ return r.json(); })
    .then(function(j){ crewReadmeState=j||{ok:false,error:"Unavailable"}; draw(); })
    .catch(function(e){ crewReadmeState={ok:false,error:String(e)}; draw(); });
}
function loadCrewDev(){
  crewDevState=null;
  fetch("/v1/brain/dev?lane=crew",{cache:"no-store"})
    .then(function(r){ return r.json(); })
    .then(function(j){ crewDevState=j||{ok:false,note:"Unavailable"}; draw(); })
    .catch(function(e){ crewDevState={ok:false,note:String(e)}; draw(); });
}
function renderCrewControls(b,vf){
  if(!(vf&&vf.brain_flags_on)) return;
  var bar=el("div","kvBar"); bar.setAttribute("data-crew-controls","1");
  var badge=el("button","key lit","Crew"); badge.type="button";
  badge.setAttribute("data-lane-btn","crew");
  badge.setAttribute("aria-pressed","true");
  badge.title="Crew lane controls (self-contained on the Krew tab)";
  bar.appendChild(badge);
  var rmBtn=el("button","key","Model README"); rmBtn.type="button"; rmBtn.setAttribute("data-readme-btn","crew");
  rmBtn.onclick=function(){ openCrewReadme(); };
  bar.appendChild(rmBtn);
  var flBtn=el("button","key"+(crewFlagsOpen?" lit":""),crewFlagsOpen?"Crew Flags (Easy): Open":"Crew Flags (Easy)");
  flBtn.type="button"; flBtn.setAttribute("data-crew-flags-toggle","1");
  flBtn.onclick=function(){ crewFlagsOpen=!crewFlagsOpen; if(crewFlagsOpen&&!crewFlagsData) loadCrewFlags(); draw(); };
  bar.appendChild(flBtn);
  var dvBtn=el("button","key"+(crewDevOn?" lit":""),crewDevOn?"Dev Mode: On":"Dev Mode");
  dvBtn.type="button"; dvBtn.setAttribute("data-crew-dev-toggle","1");
  dvBtn.title="Explicit opt-in Dev Mode for inspecting read-only files and editing user-owned Crew overrides (face-gated)";
  dvBtn.onclick=function(){ crewDevOn=!crewDevOn; if(crewDevOn) loadCrewDev(); draw(); };
  bar.appendChild(dvBtn);
  b.appendChild(bar);
  if(crewReadmeState){
    var rd=el("div","kvDrawer"); rd.setAttribute("role","region"); rd.setAttribute("aria-label","Crew Model README");
    var dh=el("div","kvDualHead");
    dh.appendChild(el("strong",null,(crewReadmeState.model||"Crew")+" README (read-only)"));
    var cl=el("button","key","Close"); cl.type="button"; cl.onclick=function(){ crewReadmeState=null; draw(); };
    dh.appendChild(cl); rd.appendChild(dh);
    rd.appendChild(el("pre",null,crewReadmeState.ok?(crewReadmeState.text||""):(crewReadmeState.error||"Unavailable")));
    b.appendChild(rd);
  }
  if(crewFlagsOpen){
    var fd=el("div","kvDrawer"); fd.setAttribute("data-crew-flags-form","1");
    var flags=(crewFlagsData&&crewFlagsData.flags)||{};
    var grid=el("div","kvGrid");
    function mkSel(key,lbl,opts,curVal){
      var lb=el("label","fld",lbl); var s=el("select"); s.setAttribute("data-crew-flag",key);
      var dv=Object.prototype.hasOwnProperty.call(crewFlagsDraft,key)?crewFlagsDraft[key]:curVal;
      opts.forEach(function(o){ var op=el("option",null,o[1]); op.value=o[0]; if(String(dv)===o[0]) op.selected=true; s.appendChild(op); });
      s.onchange=function(){ crewFlagsDraft[key]=s.value; };
      lb.appendChild(s); grid.appendChild(lb); return s;
    }
    function mkNum(key,lbl,curVal,min,max,step){
      var lb=el("label","fld",lbl); var inp=el("input"); inp.type="number"; inp.min=String(min); inp.max=String(max);
      inp.step=String(step); inp.setAttribute("data-crew-flag",key); inp.placeholder="default";
      var fb=(curVal!=null&&curVal!=="")?String(curVal):"";
      inp.value=Object.prototype.hasOwnProperty.call(crewFlagsDraft,key)?crewFlagsDraft[key]:fb;
      inp.oninput=function(){ crewFlagsDraft[key]=inp.value; };
      lb.appendChild(inp); grid.appendChild(lb); return inp;
    }
    var fEffort=mkSel("reasoning_effort","Reasoning effort",[["","default"],["low","low"],["medium","medium"],["high","high"],["xhigh","xhigh"]],flags.reasoning_effort||"");
    var fThink=mkSel("enable_thinking","Enable thinking",[["","default"],["true","on"],["false","off"]],flags.enable_thinking===true?"true":(flags.enable_thinking===false?"false":""));
    var fBudget=mkNum("thinking_budget","Thinking budget (0..32768)",flags.thinking_budget,0,32768,1);
    var fSeqs=mkNum("max_num_seqs","Max concurrent sequences (1..256)",flags.max_num_seqs,1,256,1);
    var fCtx=mkNum("context_length","Context length (2048..1048576)",flags.context_length,2048,1048576,512);
    var fGpu=mkNum("gpu_memory_utilization","GPU memory utilization (0.10..0.98)",flags.gpu_memory_utilization,0.10,0.98,0.01);
    fd.appendChild(grid);
    var ar=el("div","kvDualHead");
    var ab=el("button","key","Apply & test (auto-rollback)"); ab.type="button"; ab.disabled=crewFlagsBusy; ab.setAttribute("data-crew-apply-flags","1");
    ab.onclick=function(){
      if(crewFlagsBusy) return;
      var pb=parseStrictInt(fBudget.value,"Thinking budget",0,32768); if(!pb.ok){ crewFlagsMsg=pb.error; draw(); return; }
      var ps=parseStrictInt(fSeqs.value,"Max concurrent sequences",1,256); if(!ps.ok){ crewFlagsMsg=ps.error; draw(); return; }
      var pc=parseStrictInt(fCtx.value,"Context length",2048,1048576); if(!pc.ok){ crewFlagsMsg=pc.error; draw(); return; }
      var pg=parseStrictFloat(fGpu.value,"GPU memory utilization",0.10,0.98); if(!pg.ok){ crewFlagsMsg=pg.error; draw(); return; }
      var patch={reasoning_effort:fEffort.value,enable_thinking:fThink.value===""?null:(fThink.value==="true"),
        thinking_budget:pb.value,max_num_seqs:ps.value,context_length:pc.value,gpu_memory_utilization:pg.value};
      crewFlagsBusy=true; ab.disabled=true; crewFlagsMsg="Applying and testing…"; draw();
      fetch("/v1/brain/flags",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({lane:"crew",flags:patch})})
        .then(function(r){ return r.json(); })
        .then(function(j){
          crewFlagsBusy=false;
          if(j&&j.ok){ crewFlagsDraft={}; crewFlagsMsg="Applied and passed for crew."; loadCrewFlags(); load(); }
          else if(j&&j.rolled_back){ crewFlagsMsg="Failed test — rolled back automatically: "+(j.error||""); loadCrewFlags(); }
          else { crewFlagsMsg=(j&&(j.error||j.note))||"Refused"; draw(); }
        }).catch(function(e){ crewFlagsBusy=false; crewFlagsMsg=String(e); draw(); });
    };
    ar.appendChild(ab);
    if(crewFlagsMsg) ar.appendChild(el("span","sub",crewFlagsMsg));
    fd.appendChild(ar);
    b.appendChild(fd);
  }
  if(crewDevOn){
    var dv=el("div","kvDrawer"); dv.setAttribute("data-crew-dev-box","1");
    dv.appendChild(el("div","sub",(crewDevState&&crewDevState.note)||"Loading Crew Dev Mode files…"));
    if(crewDevState&&crewDevState.ok){
      (crewDevState.read_only_files||[]).forEach(function(rf){
        var rb=el("div","rofile");
        rb.appendChild(el("div",null,(rf.label||rf.kind)+" — "+rf.path+" (read-only)"));
        if(rf.exists&&rf.content) rb.appendChild(el("pre",null,rf.content));
        dv.appendChild(rb);
      });
      var edFiles=crewDevState.editable_files||[];
      if(edFiles.length){
        var esel=el("select"); var pKind=crewDevKind||edFiles[0].kind; var pIdx=0;
        edFiles.forEach(function(ef,ix){ var op=el("option",null,ef.label||ef.kind); op.value=ef.kind; if(ef.kind===pKind){ op.selected=true; pIdx=ix; } esel.appendChild(op); });
        pKind=edFiles[pIdx].kind;
        var ta=el("textarea"); ta.setAttribute("data-crew-dev-ta","1"); ta.value=Object.prototype.hasOwnProperty.call(crewDevDraft,pKind)?crewDevDraft[pKind]:(edFiles[pIdx].content||"");
        ta.oninput=function(){ crewDevDraft[esel.value]=ta.value; };
        esel.onchange=function(){ crewDevKind=esel.value; var f=edFiles[esel.selectedIndex]; ta.value=Object.prototype.hasOwnProperty.call(crewDevDraft,esel.value)?crewDevDraft[esel.value]:((f&&f.content)||""); };
        var dRow=el("div","kvDualHead"); dRow.appendChild(esel);
        var sb=el("button","key","Save & test override"); sb.type="button";
        sb.onclick=function(){
          var ak=esel.value, txt=ta.value; crewFlagsMsg="Saving Crew override and testing…"; draw();
          fetch("/v1/brain/dev",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({lane:"crew",kind:ak,content:txt})})
            .then(function(r){ return r.json(); })
            .then(function(j){
              if(j&&j.ok){ delete crewDevDraft[ak]; crewFlagsMsg="Crew override saved and passed."; loadCrewDev(); }
              else if(j&&j.rolled_back){ crewFlagsMsg="Crew override failed test — rolled back: "+(j.error||""); loadCrewDev(); }
              else { crewFlagsMsg=(j&&(j.error||j.note))||"Refused"; draw(); }
            }).catch(function(e){ crewFlagsMsg=String(e); draw(); });
        };
        dRow.appendChild(sb); dv.appendChild(dRow); dv.appendChild(ta);
      }
    }
    b.appendChild(dv);
  }
}
function postVramAction(payload){
  if(vramBusy) return;
  vramBusy=true; vramNote="Applying VRAM action…"; draw();
  fetch("/v1/krew-vram-action",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)})
    .then(function(r){ return r.json().then(function(j){ return {code:r.status,j:j}; }); })
    .then(function(res){
      vramBusy=false; confirmAction=null;
      var j=res.j||{};
      if(j.ok){
        if(payload.action==="restore_ops_full") vramNote="Ops restored to its previous VRAM share.";
        else if(payload.action==="dual_mode") vramNote="Dual mode configured."+(j.ops_swap_note?(" "+j.ops_swap_note):"");
        else vramNote="Ops KV shrunk and Crew choice updated.";
        lastSig=""; load();
      } else {
        vramNote=(j.error||j.note||"Action refused")+((j.rolled_back)?" (rolled back)":"");
        draw();
      }
    }).catch(function(e){ vramBusy=false; vramNote=String(e); draw(); });
}
function renderConfirmCard(parent){
  if(!confirmAction) return;
  var card=el("div","kvConfirm"); card.setAttribute("data-vram-confirm",confirmAction.action||"");
  card.appendChild(el("strong",null,confirmAction.title||"Confirm Ops restart"));
  if(confirmAction.detail) card.appendChild(el("div",null,confirmAction.detail));
  if(confirmAction.tight) card.appendChild(el("div","pill a","Tight headroom warning: less than 5 GiB left beside drawn face."));
  card.appendChild(el("div","sub",confirmAction.warning||"Restarts Ops (~2-3 min, pauses talk)."));
  var acts=el("div","acts");
  var yes=el("button","key","Confirm & Apply"); yes.type="button"; yes.disabled=vramBusy; yes.setAttribute("data-vram-confirm-yes","1");
  yes.onclick=function(){ postVramAction(confirmAction.payload); };
  var no=el("button","key","Cancel"); no.type="button"; no.disabled=vramBusy; no.setAttribute("data-vram-confirm-no","1");
  no.onclick=function(){ confirmAction=null; draw(); };
  acts.appendChild(yes); acts.appendChild(no); card.appendChild(acts);
  parent.appendChild(card);
}
function renderRestoreBanner(b,vf){
  if(!(vf&&vf.ops_shrunk)) return;
  var bn=el("div","kvBanner"); bn.setAttribute("data-restore-ops-banner","1");
  var tgt=(vf.target_ops_share!=null)?(" (Ops capped at share "+vf.target_ops_share+")"):"";
  bn.appendChild(el("span",null,"Ops KV pool is currently shrunk"+tgt+"."));
  var rb=el("button","key","Restore Ops full VRAM"); rb.type="button"; rb.disabled=vramBusy; rb.setAttribute("data-restore-ops","1");
  rb.onclick=function(){
    confirmAction={
      action:"restore_ops_full",
      title:"Restore Ops full VRAM?",
      detail:"Restores Ops to "+(vf.prior_ops_frac!=null?("share "+vf.prior_ops_frac):"its greedy default")+". Stop Crew first if it is running.",
      warning:"Restarts Ops (~2-3 min, pauses talk) to restore its previous VRAM pool.",
      tight:false,
      payload:{action:"restore_ops_full",confirm:true}
    };
    draw();
  };
  bn.appendChild(rb);
  b.appendChild(bn);
}
function fitBadgeLabel(fit){
  if(!fit) return "";
  if(fit.status==="fits_now") return "Fits now · ~"+gib(fit.headroom_gib)+" GiB headroom";
  if(fit.status==="fits_with_ops_shrink") return "Fits with Ops KV shrink · frees ~"+gib(fit.ops_reclaimable_gib)+" GiB";
  if(fit.status==="share_only") return "Share Ops";
  return "Unknown";
}
function renderDualModes(b,vf){
  var list=(vf&&vf.dual_modes)||[]; if(!list.length) return;
  var sec=el("div","kvDual"); sec.setAttribute("data-dual-modes","1");
  sec.appendChild(el("div","sub","Dual-Mode Solutions (Ops + Crew)"));
  list.forEach(function(dm){
    var card=el("div","kvDualCard"); card.setAttribute("data-dual-id",dm.id||"");
    var hd=el("div","kvDualHead");
    hd.appendChild(el("strong",null,dm.label||dm.id||""));
    var stCls=dm.status==="fits_measured"?"g":(dm.status==="fits_with_kv_trim"?"a":"m");
    hd.appendChild(el("span","pill "+stCls,(dm.status||"unknown").replace(/_/g," ")));
    if(dm.measured_dual===false) hd.appendChild(el("span","pill a","computed (not yet card-benchmarked)"));
    if(dm.estimated_kv_trim) hd.appendChild(el("span","pill a","KV-trim estimate"));
    card.appendChild(hd);
    if(dm.summary) card.appendChild(el("div",null,dm.summary));
    if(dm.honesty_note) card.appendChild(el("div","sub",dm.honesty_note));
    var canSetup=dm.installed&&(dm.status==="fits_measured"||dm.status==="fits_with_kv_trim");
    if(!dm.installed){
      card.appendChild(el("div","sub","Weights not installed on this computer yet."));
    } else if(canSetup){
      var dmNotCapable=!!(vf&&vf.world&&vf.world.ops_shrink_capable===false);
      var sb=el("button","key","Set up Dual Mode"); sb.type="button"; sb.disabled=vramBusy||dmNotCapable; sb.setAttribute("data-dual-setup",dm.id||"");
      sb.title=dmNotCapable?(vf.world.ops_shrink_note||"Ops cannot be shrunk in place."):"";
      sb.onclick=function(){
        confirmAction={
          action:"dual_mode",
          title:"Set up "+dm.label+"?",
          detail:"Sets Ops and Crew VRAM share to "+dm.target_share+" (~"+gib(dm.target_per_lane_gib)+" GiB per lane, ~"+gib(dm.headroom_gib)+" GiB headroom)."+(dm.estimated_kv_trim?" Trimmed KV figure is an estimate.":""),
          warning:dm.warning||"Restarts Ops (~2-3 min, pauses talk) to cap its KV pool.",
          tight:(dm.face_gib>0&&dm.headroom_gib!=null&&dm.headroom_gib<5),
          payload:{action:"dual_mode",pair_id:dm.id,confirm:true}
        };
        draw();
      };
      var row=el("div","kvDualHead"); row.appendChild(sb);
      if(dmNotCapable&&vf.world.ops_shrink_note) row.appendChild(el("span","sub",vf.world.ops_shrink_note));
      card.appendChild(row);
    }
    sec.appendChild(card);
  });
  b.appendChild(sec);
}
function draw(){
  var prevFocus=document.activeElement;
  var focusKey=(prevFocus&&prevFocus.getAttribute)?(prevFocus.getAttribute("data-crew-flag")||(prevFocus.getAttribute("data-crew-dev-ta")?"__crew_dev_ta__":"")):"";
  var focusStart=null, focusEnd=null;
  if(focusKey&&prevFocus&&typeof prevFocus.selectionStart==="number"){ try{ focusStart=prevFocus.selectionStart; focusEnd=prevFocus.selectionEnd; }catch(e){} }
  var b=box(); place(); var top=listTop(); b.textContent="";
  var h=el("h2",null,"Krew model"); b.appendChild(h);
  if(!K||K.ok===false){ b.appendChild(el("div","sub",(K&&K.error)?K.error:"reading the hub…")); return; }
  var vf=(K.vram_fit&&K.vram_fit.on)?K.vram_fit:null;
  var gpu=K.gpu||{};
  var freeLine=(vf&&vf.world&&vf.world.card_read)
    ?("card "+vf.world.free_gib+" GiB free")
    :(gpu.read?("card "+gpu.free_gb+" GB free"):"card memory unread");
  var sub=el("div","sub","port "+K.port+" · "+freeLine);
  sub.title=K.hover||""; b.appendChild(sub);
  if(vf){
    renderCrewControls(b,vf);
    renderRestoreBanner(b,vf);
    if(vf.world&&vf.world.ops_shrink_capable===false&&vf.world.ops_shrink_note){
      var sn=el("div","kvBanner"); sn.setAttribute("data-ops-shrink-note","1");
      sn.appendChild(el("span",null,vf.world.ops_shrink_note));
      b.appendChild(sn);
    }
    if(vramNote){ var vn=el("div","sub",vramNote); vn.setAttribute("data-vram-note","1"); b.appendChild(vn); }
    renderConfirmCard(b);
  }
  var list=el("div","list"); list.setAttribute("role","listbox"); list.addEventListener("scroll",function(){ if(list.isConnected) savedTop=list.scrollTop; });
  var rows=K.models||[];
  if(!rows.length){ b.appendChild(el("div","sub","no models in this computer's Hugging Face hub")); }
  if(pt==null||!rows.some(function(r){return r.path===pt;})) pt=(rows[0]&&rows[0].path)||null;
  rows.forEach(function(r){
    var fit=vf?(r.vram_fit||(vf.rows&&vf.rows[r.path])||null):null;
    var isFit=fit?(fit.status==="fits_now"):!!r.fit;
    var cls="row"+(r.in_use?" on":isFit?" fit":" dim")+(pt===r.path?" pt":"");
    var btn=el("button",cls); btn.type="button"; btn.title=(fit&&fit.summary)?(fit.summary+" · "+(r.hover||"")):(r.hover||""); btn.setAttribute("data-krew",r.path);
    btn.setAttribute("role","option"); btn.setAttribute("aria-selected",pt===r.path?"true":"false");
    btn.appendChild(el("span","nm",r.label));
    if(fit){
      var bd=el("span","fitBadge "+fit.status,fitBadgeLabel(fit));
      bd.setAttribute("data-fit-status",fit.status);
      btn.appendChild(bd);
    }
    btn.appendChild(el("span","sw",r.in_use?"on this port":(r.swap&&r.swap.text)||""));
    btn.onclick=function(){ pt=r.path; draw(); };
    list.appendChild(btn);
  });
  b.appendChild(list); putTop(top);
  if(K.hidden_small>0){ var hs=el("div","sub",K.hidden_small+" smaller models not shown");
    hs.title=K.hidden_hover||""; b.appendChild(hs); }
  var st=el("div","status"); st.id="krewStatus"; b.appendChild(st);
  var pull=K.pull||{};
  if(pull.phase==="pulling"||pull.phase==="install"){ st.appendChild(el("span","pill",pull.phase==="install"?"installing the downloader":"pulling")); st.appendChild(el("span","sub",pull.note||pull.repo||"")); if(vf) renderDualModes(b,vf); return; }
  if(pull.phase==="failed"){ var bad=el("span","pill",pull.note||"the pull failed"); bad.title=pull.note||""; st.appendChild(bad); }
  if(pull.phase==="done"&&pull.note){ st.appendChild(el("span","sub",pull.note)); }
  if(lastNote){ st.appendChild(el("span","sub",lastNote)); }
  var r=rows.filter(function(x){return x.path===pt;})[0];
  if(r){
    var selFit=vf?(r.vram_fit||(vf.rows&&vf.rows[r.path])||null):null;
    if(r.in_use){ st.appendChild(el("span","pill","on port "+K.port)); }
    else if(!r.present&&r.repo){
      var pb=el("button","key","Pull"); pb.type="button"; pb.title="The first press installs the Hugging Face library if this computer does not have it, then downloads "+r.repo+" into this user's hub. The lane is not started."+(r.source?" From: "+r.source+(K.source_tool?" The library: "+K.source_tool:""):"");
      pb.onclick=function(){ post({pull:r.repo}); }; st.appendChild(pb);
      st.appendChild(el("span","sub",r.why||"not on this computer yet"));
      if(r.source){ var fr=el("div","sub"); fr.setAttribute("data-source","1"); fr.style.cssText="flex-basis:100%;word-break:break-all;user-select:text"; fr.appendChild(document.createTextNode("From: "));
        var fa=el("a",null,r.source); fa.href=r.source; fa.target="_blank"; fa.rel="noopener"; fr.appendChild(fa);
        if(K.source_tool){ fr.appendChild(document.createTextNode(" (the first press also installs ")); var ft=el("a",null,K.source_tool); ft.href=K.source_tool; ft.target="_blank"; ft.rel="noopener"; fr.appendChild(ft); fr.appendChild(document.createTextNode(")")); }
        st.appendChild(fr); }
    } else if(selFit&&selFit.status==="fits_with_ops_shrink"&&selFit.fix){
      var fx=selFit.fix;
      var notCapable=!!(vf&&vf.world&&vf.world.ops_shrink_capable===false);
      var fb=el("button","key",fx.label||"Shrink Ops KV & Select"); fb.type="button"; fb.disabled=vramBusy||notCapable; fb.setAttribute("data-shrink-ops","1");
      fb.title=notCapable?(vf.world.ops_shrink_note||"Ops cannot be shrunk in place."):(fx.warning||"");
      fb.onclick=function(){
        confirmAction={
          action:"shrink_ops_and_use",
          title:"Shrink Ops KV & Select "+r.label+"?",
          detail:"Ops "+gib(fx.ops_before_gib)+" GiB -> "+gib(fx.ops_after_gib)+" GiB (frees ~"+gib(fx.reclaim_gib)+" GiB, target share "+fx.target_ops_share+"). Leaving ~"+gib(selFit.headroom_gib)+" GiB headroom."+(notCapable&&vf.world.ops_shrink_note?(" "+vf.world.ops_shrink_note):""),
          warning:fx.warning||"Restarts Ops (~2-3 min, pauses talk) to cap its KV pool and free room for Crew.",
          tight:!!selFit.tight_headroom,
          payload:{action:"shrink_ops_and_use",confirm:true,target_ops_share:fx.target_ops_share,crew_path:r.path}
        };
        draw();
      };
      st.appendChild(fb);
      st.appendChild(el("span","sub",notCapable?(vf.world.ops_shrink_note||selFit.summary||""):(selFit.summary||"")));
    } else if(selFit&&selFit.status==="share_only"){
      var sd=el("span","pill m","Share Ops"); sd.title=selFit.summary||""; st.appendChild(sd);
      st.appendChild(el("span","sub",selFit.summary||""));
    } else if(!selFit&&r.dim){
      var d=el("span","pill",r.swap&&r.swap.text||"dim"); d.title=r.why||""; st.appendChild(d); st.appendChild(el("span","sub",r.why||""));
    } else {
      var sw=el("button","key","use"); sw.type="button"; sw.title=r.swap&&r.swap.hover||"";
      sw.onclick=function(){ ask("Use "+r.label+" on port "+K.port+"? "+((r.swap&&r.swap.text)||"")+". The lane is not restarted.",function(){ post({use:r.path}); }); };
      st.appendChild(sw); st.appendChild(el("span","sub",selFit?selFit.summary:((r.swap&&r.swap.text)||"")));
    }
  }
  if(vf) renderDualModes(b,vf);
  if(focusKey){
    var target=focusKey==="__crew_dev_ta__"?b.querySelector('[data-crew-dev-ta="1"]'):b.querySelector('[data-crew-flag="'+focusKey+'"]');
    if(target){ try{ target.focus(); if(focusStart!=null&&typeof target.setSelectionRange==="function") target.setSelectionRange(focusStart,focusEnd); }catch(e){} }
  }
}
function post(body){
  fetch("/v1/krew-models",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}).then(function(r){return r.json();}).then(function(j){
    if(j&&j.ok){ lastNote=(j.choice&&j.choice.note)||""; load(); if(body.pull) watch(); } else { var st=document.getElementById("krewStatus"); if(st) st.appendChild(el("span","pill",(j&&j.error)||"refused")); }
  }).catch(function(e){ var st=document.getElementById("krewStatus"); if(st) st.appendChild(el("span","pill",String(e))); });
}
var poll=null;
function load(){ return fetch("/v1/krew-models",{cache:"no-store"}).then(function(r){ if(!r.ok) throw new Error("the panel has no krew model route yet"); return r.json(); }).then(function(j){ var sig=JSON.stringify(j); if(sig===lastSig&&BOX&&BOX.firstChild){ place(); return; } lastSig=sig; K=j; draw(); }).catch(function(e){ K={ok:false,error:String(e)}; draw(); }); }
function watch(){ if(poll) return; poll=setInterval(function(){ load().then(function(){ var p=K&&K.pull&&K.pull.phase; if(p!=="pulling"&&p!=="install"){ clearInterval(poll); poll=null; } }); },3000); }
function boot(){ load().then(function(){ var p=K&&K.pull&&K.pull.phase; if(p==="pulling"||p==="install") watch(); }); }
if(document.readyState==="loading") document.addEventListener("DOMContentLoaded",boot); else boot();
})();
