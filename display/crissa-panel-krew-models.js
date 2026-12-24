/* THE KREW MODEL BOX (the Kit tab, under the brain card). The big language models in this computer's Hugging Face hub (weights of 5 GB or more).
   A text model whose weights fit on the card as the language model on port 8005 is bright. One that is in the hub
   and does not fit is dim. The line on a row is the card memory a switch needs or gives back. Pull, the first time
   a model is not on disk, runs the pull script (it installs the Hugging Face library on that first press). */
(function(){
"use strict";
var K=null, pt=null, lastNote="", lastSig="";
/* Where the list was scrolled to survives anything that rebuilds or moves it (the panel's 5 s redraw, the 3 s read while a pull
   runs): the top is read before and put back after, and a read that brought nothing new draws nothing. */
var savedTop=0;     /* the person's own scroll, kept as it happens: a list taken out of the page forgets where it was */
function listTop(){ return savedTop; }
function putTop(t){ var l=BOX&&BOX.querySelector&&BOX.querySelector(".list"); if(l&&t) l.scrollTop=t; }
function el(t,c,x){var e=document.createElement(t); if(c) e.className=c; if(x!=null) e.textContent=x; return e;}
var css=el("style"); css.textContent=
"#krewModels{margin:.4rem 0 .7rem;padding:.7rem .9rem;border:1px solid rgba(255,255,255,.08);border-radius:12px;background:rgba(255,255,255,.025);font:14px/1.4 system-ui,sans-serif;color:#e6e8ec;max-width:46rem}"+
"#krewModels h2{font-size:15px;margin:0 0 .35rem}#krewModels .sub{color:#8b93a3;font-size:12px;margin:0 0 .45rem}"+
"#krewModels .list{max-height:18rem;overflow:auto;border:1px solid #262a33;border-radius:10px}"+
"#krewModels .row{display:flex;gap:.6rem;align-items:center;width:100%;text-align:left;padding:6px 10px;border:0;border-bottom:1px solid #1b222a;background:transparent;color:#e6e8ec;cursor:pointer;font:inherit}"+
"#krewModels .row:last-child{border-bottom:0}#krewModels .row .nm{flex:1}#krewModels .row .sw{color:#8b93a3;font-size:12px}"+
"#krewModels .row.fit{background:#1c2a22}#krewModels .row.fit .nm{color:#d7f5e4}#krewModels .row.on{background:#24324a}"+
"#krewModels .row.dim{opacity:.45}#krewModels .row.pt{outline:2px solid #6aa8ff;outline-offset:-2px}"+
"#krewModels .status{display:flex;gap:.5rem;align-items:center;flex-wrap:wrap;margin-top:.5rem}"+
"#krewModels .key{background:#1f2430;color:#e6e8ec;border:1px solid #262a33;border-radius:8px;padding:2px 10px;cursor:pointer;font-size:12px}#krewModels .key[disabled]{opacity:.45;cursor:not-allowed}"+
"#krewModels .pill{font-size:12px;padding:2px 8px;border-radius:99px;border:1px solid #262a33;color:#8b93a3}";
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
function draw(){
  var b=box(); place(); var top=listTop(); b.textContent="";
  var h=el("h2",null,"Krew model"); b.appendChild(h);
  if(!K||K.ok===false){ b.appendChild(el("div","sub",(K&&K.error)?K.error:"reading the hub…")); return; }
  var gpu=K.gpu||{};
  var sub=el("div","sub","port "+K.port+" · "+(gpu.read?("card "+gpu.free_gb+" GB free"):"card memory unread"));
  sub.title=K.hover||""; b.appendChild(sub);
  var list=el("div","list"); list.setAttribute("role","listbox"); list.addEventListener("scroll",function(){ if(list.isConnected) savedTop=list.scrollTop; });
  var rows=K.models||[];
  if(!rows.length){ b.appendChild(el("div","sub","no models in this computer's Hugging Face hub")); }
  if(pt==null||!rows.some(function(r){return r.path===pt;})) pt=(rows[0]&&rows[0].path)||null;
  rows.forEach(function(r){
    var cls="row"+(r.in_use?" on":r.fit?" fit":" dim")+(pt===r.path?" pt":"");
    var btn=el("button",cls); btn.type="button"; btn.title=r.hover||""; btn.setAttribute("data-krew",r.path);
    btn.setAttribute("role","option"); btn.setAttribute("aria-selected",pt===r.path?"true":"false");
    btn.appendChild(el("span","nm",r.label));
    btn.appendChild(el("span","sw",r.in_use?"on this port":(r.swap&&r.swap.text)||""));
    btn.onclick=function(){ pt=r.path; draw(); };
    list.appendChild(btn);
  });
  b.appendChild(list); putTop(top);
  if(K.hidden_small>0){ var hs=el("div","sub",K.hidden_small+" smaller models not shown");
    hs.title=K.hidden_hover||""; b.appendChild(hs); }
  var st=el("div","status"); st.id="krewStatus"; b.appendChild(st);
  var pull=K.pull||{};
  if(pull.phase==="pulling"||pull.phase==="install"){ st.appendChild(el("span","pill",pull.phase==="install"?"installing the downloader":"pulling")); st.appendChild(el("span","sub",pull.note||pull.repo||"")); return; }
  if(pull.phase==="failed"){ var bad=el("span","pill",pull.note||"the pull failed"); bad.title=pull.note||""; st.appendChild(bad); }
  if(pull.phase==="done"&&pull.note){ st.appendChild(el("span","sub",pull.note)); }
  if(lastNote){ st.appendChild(el("span","sub",lastNote)); }
  var r=rows.filter(function(x){return x.path===pt;})[0]; if(!r) return;
  if(r.in_use){ st.appendChild(el("span","pill","on port "+K.port)); return; }
  if(!r.present&&r.repo){ var pb=el("button","key","Pull"); pb.type="button"; pb.title="The first press installs the Hugging Face library if this computer does not have it, then downloads "+r.repo+" into this user's hub. The lane is not started."+(r.source?" From: "+r.source+(K.source_tool?" The library: "+K.source_tool:""):"");
    pb.onclick=function(){ post({pull:r.repo}); }; st.appendChild(pb);
    st.appendChild(el("span","sub",r.why||"not on this computer yet"));
    if(r.source){ var fr=el("div","sub"); fr.setAttribute("data-source","1"); fr.style.cssText="flex-basis:100%;word-break:break-all;user-select:text"; fr.appendChild(document.createTextNode("From: "));
      var fa=el("a",null,r.source); fa.href=r.source; fa.target="_blank"; fa.rel="noopener"; fr.appendChild(fa);
      if(K.source_tool){ fr.appendChild(document.createTextNode(" (the first press also installs ")); var ft=el("a",null,K.source_tool); ft.href=K.source_tool; ft.target="_blank"; ft.rel="noopener"; fr.appendChild(ft); fr.appendChild(document.createTextNode(")")); }
      st.appendChild(fr); }
    return; }
  if(r.dim){ var d=el("span","pill",r.swap&&r.swap.text||"dim"); d.title=r.why||""; st.appendChild(d); st.appendChild(el("span","sub",r.why||"")); return; }
  var sw=el("button","key","use"); sw.type="button"; sw.title=r.swap&&r.swap.hover||"";
  sw.onclick=function(){ ask("Use "+r.label+" on port "+K.port+"? "+((r.swap&&r.swap.text)||"")+". The lane is not restarted.",function(){ post({use:r.path}); }); };
  st.appendChild(sw); st.appendChild(el("span","sub",(r.swap&&r.swap.text)||""));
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
