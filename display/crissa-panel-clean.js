/* CLEAN HOUSE (build 28, part B4; lib/crissa_panel_clean.py). Injected by the server only when CRISSA_PANEL_CLEAN_HOUSE is on.
   One card on the Crissa Kit tab: the room that can be given back, a row per thing with a tick, its size and a hover that says
   what it is and why a kept row is kept, one key "Free the ticked room" that asks once in the card (no browser dialog), then
   the freed total. Models are listed last, under a fold, unticked: only a tick on that very row removes one. Nothing here
   runs by itself. Nothing here says her or she. */
(function(){
"use strict";
var D=null, msgTxt="", busy=false, KIT_TAB="kit", CARD=null;
function $(i){return document.getElementById(i);}
function el(t,c,x){var e=document.createElement(t); if(c) e.className=c; if(x!=null) e.textContent=x; return e;}
var css=el("style"); css.textContent=
"#cleanCard{margin:.4rem 0 .7rem;padding:.7rem .9rem;border:1px solid rgba(255,255,255,.08);border-radius:12px;background:rgba(255,255,255,.025);font:14px/1.4 system-ui,sans-serif;color:#e6e8ec;max-width:46rem}"+
"#cleanCard h2{font-size:15px;margin:0 0 .45rem;display:flex;align-items:center;gap:.5rem}"+
"#cleanCard .sub{color:#8b93a3;font-size:12px}#cleanCard .row{display:flex;align-items:center;gap:.5rem;padding:2px 0}#cleanCard .row .t{flex:1}#cleanCard .row .z{color:#8b93a3;font-size:12px}"+
"#cleanCard .row.kept{opacity:.55}#cleanCard .key{background:#1f2430;color:#e6e8ec;border:1px solid #262a33;border-radius:8px;padding:3px 10px;cursor:pointer;font-size:12px}#cleanCard .key[disabled]{opacity:.45;cursor:not-allowed}"+
"#cleanCard details{margin-top:.5rem}#cleanCard summary{cursor:pointer;color:#8b93a3;font-size:13px}#cleanCard .bar{display:flex;align-items:center;gap:.6rem;margin-top:.55rem;flex-wrap:wrap}";
document.head.appendChild(css);
function card(){ if(!CARD){ CARD=$("cleanCard")||el("section"); CARD.id="cleanCard"; } return CARD; }
function v2tab(){ var b=document.querySelector('#v2tabs [aria-selected="true"]'); return b?b.getAttribute("data-tab"):null; }
function place(){
  var c=card(), root=$("v2root");
  if(root){
    if(v2tab()===KIT_TAB){ var bar=$("v2tabs"), at=(bar&&bar.parentNode===root)?bar.nextSibling:root.firstChild;
      if(c.parentNode!==root||(bar&&c.previousSibling!==bar)) root.insertBefore(c,at); }
    else if(c.parentNode) c.parentNode.removeChild(c);
  } else if(!c.parentNode){ var deck=document.querySelector(".panel.deck")||document.body; deck.appendChild(c); }
}
if(window.MutationObserver) new MutationObserver(function(){ place(); }).observe(document.body||document.documentElement,{childList:true,subtree:true});
function gb(n){ return n>=1e8?(n/1e9).toFixed(1)+" GB":(n>=1e6?Math.round(n/1e6)+" MB":Math.max(1,Math.round(n/1e3))+" KB"); }
function ticked(model){ var out=[]; var q=card().querySelectorAll('input[type=checkbox][data-id]'); for(var i=0;i<q.length;i++){
  if(q[i].checked&&(q[i].getAttribute("data-model")==="1")===model) out.push(q[i].getAttribute("data-id")); } return out; }
function sizeOf(ids){ var t=0; (D.rows||[]).forEach(function(x){ if(ids.indexOf(x.id)>=0) t+=x.bytes; }); return t; }
function rowEl(x,model){
  var r=el("label","row"+(x.removable?"":" kept")); r.title=x.hover||""; r.setAttribute("data-row",x.id);
  var cb=el("input"); cb.type="checkbox"; cb.setAttribute("data-id",x.id); cb.setAttribute("data-model",model?"1":"0");
  cb.checked=!model&&!!x.tick; cb.disabled=!x.removable||busy; cb.onchange=function(){ msgTxt=""; sumLine(); };
  r.appendChild(cb); r.appendChild(el("span","t",x.title)); r.appendChild(el("span","z",x.size)); return r; }
function sumLine(){ var s=$("cleanSum"); if(!s||!D) return; var a=ticked(false), m=ticked(true), t=sizeOf(a)+sizeOf(m);
  s.textContent=(a.length+m.length)?((a.length+m.length)+" ticked · "+gb(t)):"Nothing ticked"; var k=$("cleanGo"); if(k) k.disabled=busy||!(a.length+m.length); }
function draw(){
  var c=card(); place(); c.textContent="";
  var h=el("h2"); h.appendChild(document.createTextNode("Clean House")); c.appendChild(h);
  if(!D||D.ok===false){ c.appendChild(el("div","sub",(D&&D.error)?"cannot read: "+D.error:"reading…")); return; }
  var rows=D.rows||[], norm=rows.filter(function(x){return x.kind!=="model";}), models=rows.filter(function(x){return x.kind==="model";});
  var head=el("div","sub",D.freeable>0?(D.freeable_text+" can be freed"):"Nothing to clean"); head.id="cleanHead"; head.title="Older versions, unfinished downloads, older update files and old logs. Models are listed last and never ticked for you."; c.appendChild(head);
  norm.forEach(function(x){ c.appendChild(rowEl(x,false)); });
  if(models.length){ var f=el("details"); f.id="cleanModels"; var sm=el("summary",null,"Models ("+models.length+")"); sm.title="Model files on this computer, with their sizes. A model is removed only when its own box is ticked, and one in use cannot be ticked."; f.appendChild(sm);
    models.forEach(function(x){ f.appendChild(rowEl(x,true)); }); c.appendChild(f); }
  var bar=el("div","bar"); var go=el("button","key","Free the ticked room"); go.type="button"; go.id="cleanGo"; go.title="Asks once, then removes the ticked things."; go.onclick=ask; bar.appendChild(go);
  var sum=el("span","sub"); sum.id="cleanSum"; bar.appendChild(sum); var m=el("span","sub",msgTxt); m.id="cleanMsg"; bar.appendChild(m); c.appendChild(bar); sumLine(); }
function ask(){
  var a=ticked(false), m=ticked(true), n=a.length+m.length; if(!n) return; var t=sizeOf(a)+sizeOf(m); var bar=card().querySelector(".bar"); bar.textContent="";
  var q=el("span","sub","Remove "+n+" thing"+(n===1?"":"s")+", "+gb(t)+"?"); q.setAttribute("data-ask","q"); bar.appendChild(q);
  var y=el("button","key","remove"); y.type="button"; y.setAttribute("data-ask","yes"); y.onclick=function(){ go(a,m); };
  var no=el("button","key","cancel"); no.type="button"; no.setAttribute("data-ask","no"); no.onclick=function(){ draw(); };
  bar.appendChild(y); bar.appendChild(no); try{ no.focus(); }catch(e){} }
function go(a,m){
  busy=true; fetch("/v1/clean",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"clean_remove",ids:a,model_ids:m,confirm:true})})
  .then(function(r){return r.json();}).then(function(j){ busy=false;
    if(j&&j.ok){ D=j; var bad=(j.lines||[]).filter(function(l){return !l.ok;}).length; msgTxt="Freed "+(j.freed_text||gb(j.freed||0))+(bad?" · "+bad+" kept":""); }
    else msgTxt=(j&&j.error)||"Nothing was removed"; draw(); })
  .catch(function(e){ busy=false; msgTxt=String(e); draw(); }); }
function load(){ return fetch("/v1/clean",{cache:"no-store"}).then(function(r){return r.json();}).then(function(j){ D=j; draw(); }).catch(function(e){ D={ok:false,error:String(e)}; draw(); }); }
if(document.readyState==="loading") document.addEventListener("DOMContentLoaded",load); else load();
})();
