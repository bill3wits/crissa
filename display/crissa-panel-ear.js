/* THE FASTER EAR'S KEY (build 28, plan A12; lib/crissa_ear_pull.py). Injected by the server only while the new ear is on
   offer or being pulled (an install made before 1.0.28 that still hears with the older files). One line and one key; the
   hover carries the rest. A press pulls and checks the files; nothing else changes and nothing is restarted. */
(function(){
"use strict";
var E=null, poll=null;
function $(i){return document.getElementById(i);}
function el(t,c,x){var e=document.createElement(t); if(c) e.className=c; if(x!=null) e.textContent=x; return e;}
var css=el("style"); css.textContent=
"#earCard{margin:.4rem 0 .7rem;padding:.55rem .9rem;border:1px solid rgba(255,255,255,.08);border-radius:12px;background:rgba(255,255,255,.025);font:14px/1.4 system-ui,sans-serif;color:#e6e8ec;max-width:46rem;display:flex;align-items:center;gap:.7rem;flex-wrap:wrap}"+
"#earCard .key{background:#1f2430;color:#e6e8ec;border:1px solid #262a33;border-radius:8px;padding:2px 12px;cursor:pointer;font-size:13px}#earCard .key[disabled]{opacity:.45;cursor:not-allowed}"+
"#earCard .sub{color:#8b93a3;font-size:12px}#earCard .bad{color:#d9534f;font-size:12px}"+
"#earCard .from{flex-basis:100%;color:#8b93a3;font-size:12px;word-break:break-all;user-select:text}#earCard .from a{color:#9fb7d8}";
document.head.appendChild(css);
function card(){ var c=$("earCard"); if(!c){ c=el("section"); c.id="earCard"; var h=document.querySelector("header.crown")||document.body.firstChild;
  if(h&&h.parentNode) h.parentNode.insertBefore(c,h.nextSibling); else document.body.appendChild(c);} return c; }
function draw(){
  var c=card(); c.textContent=""; if(!E||!(E.available||E.state==="failed")){ c.style.display="none"; return; } c.style.display="";
  var pulling=E.state==="pulling";
  var tip=(E.hover||"")+(E.source?" From: "+E.source:"");   /* CRISSA_PULL_SOURCE_LINE: the address, text and a link; nothing here fetches it */
  c.title=tip;
  c.appendChild(el("span","",pulling?E.line:(E.line||"The faster ear")));
  if(!pulling){ var b=el("button","key","Pull"); b.title=tip; b.onclick=press; c.appendChild(b); }
  else c.appendChild(el("span","sub",(E.pct||0).toFixed(0)+"%"));
  if(E.error) c.appendChild(el("span","bad",E.error));
  if(E.source){ var f=el("div","from"); f.setAttribute("data-source","1"); f.appendChild(document.createTextNode("From: "));
    var a=el("a",null,E.source); a.href=E.source; a.target="_blank"; a.rel="noopener"; f.appendChild(a); c.appendChild(f); }
}
function press(){
  fetch("/v1/ear",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({pull:true})}).then(function(r){return r.json();}).then(function(j){
    if(j&&j.error){ E=Object.assign({},E,{error:j.error}); draw(); } else load(); }).catch(function(){ load(); });
}
function load(){ return fetch("/v1/ear",{cache:"no-store"}).then(function(r){return r.json();}).then(function(j){ E=j; draw();
  if(poll){clearTimeout(poll); poll=null;} if(E&&E.state==="pulling") poll=setTimeout(load,2000); }).catch(function(){}); }
load();
})();
