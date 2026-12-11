/* THE VOICE LINE (build 28, lander 3; lib/crissa_panel_voice.py). Up to three plain lines from the ear: the agent's voice
   prints, the interrupt level and the room. One key (its label comes from the server), only when the prints are stale or missing.
   Rides on the one panel page, so both looks carry it. Hidden while the ear does not answer. Advice only. */
(function(){
"use strict";
var D=null, timer=null;
function $(i){return document.getElementById(i);}
function el(t,c,x){var e=document.createElement(t); if(c) e.className=c; if(x!=null) e.textContent=x; return e;}
var css=el("style"); css.textContent=
"#voiceLine{margin:.4rem 0 .7rem;padding:.55rem .9rem;border:1px solid rgba(255,255,255,.08);border-radius:12px;background:rgba(255,255,255,.025);font:14px/1.5 system-ui,sans-serif;color:#e6e8ec;max-width:46rem}"+
"#voiceLine .row{display:flex;align-items:center;gap:.7rem;flex-wrap:wrap}#voiceLine .warn{color:#e0b341}#voiceLine .ok{color:#8bc48a}#voiceLine .none{color:#8b93a3}"+
"#voiceLine .key{background:#1f2430;color:#e6e8ec;border:1px solid #262a33;border-radius:8px;padding:2px 12px;cursor:pointer;font-size:13px}#voiceLine .key[disabled]{opacity:.45;cursor:not-allowed}"+
"#voiceLine .bad{color:#d9534f;font-size:12px}";
document.head.appendChild(css);
function card(){ var c=$("voiceLine"); if(!c){ c=el("section"); c.id="voiceLine"; var h=document.querySelector("header.crown")||document.body.firstChild;
  if(h&&h.parentNode) h.parentNode.insertBefore(c,h.nextSibling); else document.body.appendChild(c);} return c; }
function draw(){
  var c=card(); c.textContent="";
  if(!D||!D.available||!D.lines||!D.lines.length){ c.style.display="none"; return; }
  c.style.display="";
  D.lines.forEach(function(l){
    var r=el("div","row"); r.appendChild(el("span",l.level||"none",l.text));
    if(l.action){ var b=el("button","key",l.action.label); b.onclick=function(){ press(l.action.id,b); }; r.appendChild(b); }
    c.appendChild(r);
  });
  if(D.error) c.appendChild(el("div","bad",D.error));
}
function press(id,b){
  if(b) b.disabled=true;
  fetch("/v1/voice-line",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:id})}).then(function(r){return r.json();}).then(function(j){
    if(j&&j.error){ D=Object.assign({},D,{error:j.error}); draw(); } else load(); }).catch(function(){ load(); });
}
function load(){ return fetch("/v1/voice-line",{cache:"no-store"}).then(function(r){return r.json();}).then(function(j){ D=j; draw(); }).catch(function(){}); }
load(); timer=setInterval(load,10000);
})();
