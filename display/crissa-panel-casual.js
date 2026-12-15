/* THE CASUAL CLIPS ROW (build 29, part V; lib/crissa_casual_clips.py). On | Off in the Security lane. The row stays hidden
   unless /v1/casual-clips answers. A change goes to POST /v1/casual-clips and passes the same face check as the rest of Security. */
(function(){
"use strict";
function $(i){return document.getElementById(i);}
var D=null;
function say(t,bad){ try{ if(typeof toast==="function") toast(t,!!bad); }catch(e){} }
function draw(){
  var row=$("casualRow"); if(!row) return;
  if(!D||!D.ok){ row.hidden=true; return; }
  row.hidden=false;
  var on=$("bCasualOn"), off=$("bCasualOff");
  on.setAttribute("aria-pressed", D.on?"true":"false"); on.classList.toggle("lit", !!D.on);
  off.setAttribute("aria-pressed", D.on?"false":"true"); off.classList.toggle("lit", !D.on);
  on.title=off.title=D.hover||on.title;
  $("dCasual").className="pip";
  $("vCasual").textContent=D.on?"":"never play";
}
function load(){
  return fetch("/v1/casual-clips",{cache:"no-store"}).then(function(r){return r.ok?r.json():null;}).then(function(j){ D=j; draw(); }).catch(function(){ D=null; draw(); });
}
function choose(v){
  fetch("/v1/casual-clips",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({on:v})})
    .then(function(r){return r.json();})
    .then(function(j){ if(j && j.ok!==false && typeof j.on==="boolean"){ D=j; draw(); } else say((j&&(j.note||j.error))||"not changed", true); load(); })
    .catch(function(){ say("the panel did not answer", true); });
}
$("bCasualOn").addEventListener("click", function(){ if(D&&!D.on) choose(true); });
$("bCasualOff").addEventListener("click", function(){ if(D&&D.on) choose(false); });
load(); setInterval(load, 15000);
})();
