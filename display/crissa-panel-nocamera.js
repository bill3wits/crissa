/* THE NO-CAMERA EXPORT ROW (12-27, S86; lib/crissa_export_no_camera.py, CRISSA_EXPORT_NO_CAMERA). Two choices (the login password once a
   session | a voice match only), the acting state in words, and the box that takes the login password, labelled with the account and
   what it is for. Every word comes from GET /v1/no-camera-export. Greyed with its reason while a camera answers. A choice goes to
   POST /v1/no-camera-export {choice}; the password goes to the same route {password}, is cleared from the box at once and is never kept here. */
(function(){
"use strict";
function $(i){return document.getElementById(i);}
var D=null;
function say(t,bad){ try{ if(typeof toast==="function") toast(t,!!bad); }catch(e){} }
function draw(){
  var row=$("noCamRow"), pw=$("noCamPw"); if(!row) return;
  if(!D||!D.ok){ row.hidden=true; pw.hidden=true; return; }
  row.hidden=false;
  $("vNoCamTitle").textContent=D.title;
  var keys={password:$("bNoCamPassword"), voice:$("bNoCamVoice")};
  (D.choices||[]).forEach(function(c){
    var b=keys[c.choice]; if(!b) return;
    b.textContent=c.label; b.title=c.hover;
    var lit=(D.acting===c.choice);
    b.setAttribute("aria-pressed", lit?"true":"false"); b.classList.toggle("lit", lit);
    b.disabled=!!D.greyed || !!D.killed;
    if(D.greyed) b.setAttribute("aria-disabled","true"); else b.removeAttribute("aria-disabled");
  });
  $("vNoCam").textContent=D.greyed ? D.reason : D.state;
  $("dNoCam").className="pip"+((D.acting==="password"||D.acting==="voice")&&!D.greyed?" ok":"");
  var ask=!D.greyed && !D.killed;                 /* the box is always there while the machine has no camera: a choice needs the password too */
  pw.hidden=!ask;
  if(ask){
    $("vNoCamPwLabel").textContent=D.password_box.label+" "+D.pick_note+(D.proven?" The password was given this session.":"");
    $("bNoCamPwGive").disabled=!(D.acting==="password"||D.acting==="voice");
    $("bNoCamClear").disabled=!D.choice;
  }
}
function load(){
  return fetch("/v1/no-camera-export",{cache:"no-store"}).then(function(r){return r.ok?r.json():null;}).then(function(j){ D=j; draw(); }).catch(function(){ D=null; draw(); });
}
function post(body, after){
  return fetch("/v1/no-camera-export",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)})
    .then(function(r){return r.json();})
    .then(function(j){ after(j); load(); })
    .catch(function(){ say("the panel did not answer", true); });
}
function choose(c){
  var box=$("iNoCamPw"), secret=box.value; box.value="";
  if(!secret){ say("Type this computer's login password first: changing this row needs it.", true); return; }
  post({choice:c, password:secret}, function(j){ secret=""; if(j && j.ok){ D=j; draw(); } else say((j&&(j.note||j.error))||"not changed", true); });
}
$("bNoCamPassword").addEventListener("click", function(){ if(D&&!D.greyed&&D.acting!=="password") choose("password"); });
$("bNoCamVoice").addEventListener("click", function(){ if(D&&!D.greyed&&D.acting!=="voice") choose("voice"); });
$("bNoCamClear").addEventListener("click", function(){ if(D&&!D.greyed&&D.choice) choose(""); });
$("bNoCamPwGive").addEventListener("click", function(){
  var box=$("iNoCamPw"), secret=box.value; box.value="";
  if(!secret){ say("Type this computer's login password.", true); return; }
  post({password:secret}, function(j){ secret=""; say(j&&j.ok ? "The password was accepted for this session." : ((j&&(j.note||j.error))||"That password was not accepted."), !(j&&j.ok)); });
});
load(); setInterval(load, 15000);
})();
