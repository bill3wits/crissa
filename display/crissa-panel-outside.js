/* THE OUTSIDE READS ROW (b30 12-23; lib/crissa_outside_reads.py, lib/crissa_egress.py). Three keys in the Security lane: Weather,
   Release news and Headline. One press flips one; the same key switches it off. Each key's hover is the server's own words (the whole address,
   what is sent, that it keeps running until switched off). The row stays hidden unless /v1/outside-reads answers. A change goes
   to POST /v1/outside-reads and passes the same face check as the rest of Security. */
(function(){
"use strict";
function $(i){return document.getElementById(i);}
var D=null;
var IDS={weather:"bOutWeather", release_news:"bOutRelease", headline:"bOutHeadline"};
function say(t,bad){ try{ if(typeof toast==="function") toast(t,!!bad); }catch(e){} }
function draw(){
  var row=$("outsideRow"); if(!row) return;
  if(!D||!D.ok||!D.rows){ row.hidden=true; return; }
  row.hidden=false;
  D.rows.forEach(function(r){
    var b=$(IDS[r.name]); if(!b) return;
    b.textContent=r.text; b.title=r.hover||b.title;
    b.setAttribute("aria-pressed", r.on?"true":"false"); b.classList.toggle("lit", !!r.on);
    b.disabled=!!r.disabled;
  });
  $("dOutside").className="pip";
  $("vOutside").textContent=D.state||"";
}
function load(){
  return fetch("/v1/outside-reads",{cache:"no-store"}).then(function(r){return r.ok?r.json():null;}).then(function(j){ D=j; draw(); }).catch(function(){ D=null; draw(); });
}
function press(name){
  var cur=null; ((D&&D.rows)||[]).forEach(function(r){ if(r.name===name) cur=r; });
  if(!cur) return;
  fetch("/v1/outside-reads",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({name:name,on:!cur.on})})
    .then(function(r){return r.json();})
    .then(function(j){ if(j && j.ok!==false && j.rows){ D=j; draw(); } else say((j&&(j.note||j.error))||"not changed", true); load(); })
    .catch(function(){ say("the panel did not answer", true); });
}
Object.keys(IDS).forEach(function(n){ var b=$(IDS[n]); if(b) b.addEventListener("click", function(){ press(n); }); });
load(); setInterval(load, 15000);
})();
