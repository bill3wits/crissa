/* THE PRIVACY ROW (build 29, part Q, slice A; lib/crissa_privacy_mode.py). Home | Office, Custom greyed, and the list of
   what went out. Served only while CRISSA_PRIVACY_MODE=1; the row stays hidden unless /v1/privacy answers. A change goes to
   POST /v1/privacy and passes the same face check as the rest of Security. Office stays greyed with its reason in the hover. */
(function(){
"use strict";
function $(i){return document.getElementById(i);}
var D=null;
function say(t,bad){ try{ if(typeof toast==="function") toast(t,!!bad); }catch(e){} }
function draw(){
  /* b30 12-18 (review S1): On only when the check really refuses; a switch set to report says Watching only */
  function ruleWord(rule,key){ var en=(D.enforcement||{})[key]; if(!rule||en==="off") return "Off"; return en==="on"?"On":"Watching only"; }
  var row=$("privacyRow"); if(!row) return;
  if(!D||!D.ok){ row.hidden=true; $("privCustom").hidden=true; $("privOut").hidden=true; return; }
  row.hidden=false; $("privCustom").hidden=false; $("privOut").hidden=false;
  var h=$("bPrivHome"), o=$("bPrivOffice"), m=D.mode;
  h.setAttribute("aria-pressed", m==="home"?"true":"false"); h.classList.toggle("lit", m==="home");
  o.setAttribute("aria-pressed", m==="office"?"true":"false"); o.classList.toggle("lit", m==="office");
  h.title=D.hover.home;
  if(D.office_ok){ o.disabled=false; o.removeAttribute("aria-disabled"); o.title=D.hover.office; }
  else { o.disabled=(m!=="office"); if(o.disabled) o.setAttribute("aria-disabled","true"); o.title=D.office_reason||D.hover.office; }
  $("bPrivCustom").title=D.hover.custom;
  $("bPrivSecureDocs").title=D.hover.secure_documents; $("bPrivWhoYes").title=D.hover.who_says_yes;
  $("bPrivSecureDocs").textContent="Secure documents: "+(D.custom.secure_documents?"On":"Off");
  $("bPrivWhoYes").textContent="Who says yes: "+D.custom.who_says_yes;
  /* b30 12-17: the two document rules, as the mode sets them (lib/crissa_privacy_mode.rules) */
  if($("bPrivRoom")){ $("bPrivRoom").title=D.hover.secure_room||""; $("bPrivRoom").textContent="Secure room for documents: "+(ruleWord(D.custom.secure_room,"secure_room")); }
  if($("bPrivExportFace")){ $("bPrivExportFace").title=D.hover.fresh_face_exports||""; $("bPrivExportFace").textContent="Fresh face for exports: "+(ruleWord(D.custom.fresh_face_exports,"fresh_face_exports")); }
  /* b30 12-18 R8: the over-line audio ring: how many clips are kept (none older than 24 h) and the clear button */
  var tc=D.talkover_clips||{}, cl=$("privClips");
  if(cl){ cl.hidden=!(tc.on||tc.count>0);
    if(!cl.hidden){ $("bPrivClips").textContent="Talk-over clips kept: "+(tc.count||0)+", last "+(tc.hours||24)+" h"; $("bPrivClipsClear").disabled=!(tc.count>0); } }
  $("vPriv").textContent = D.locked ? "documents open: outside tools paused" : (!D.office_ok && m!=="office" ? D.office_reason : "");
  $("dPriv").className="pip"+(D.locked?" warn":(m==="office"?" ok":""));
  $("privOut").querySelector("summary").title=D.hover.outside;
  var list=$("privOutList"); list.textContent="";
  if(!D.outside||!D.outside.length){ list.textContent="nothing yet"; return; }
  D.outside.forEach(function(r){
    var d=document.createElement("div");
    d.textContent=[r.ts||"", r.words||"", "to "+(r.where_to||"?"), r.mode||"", r.outcome||""].join(" · ");
    list.appendChild(d);
  });
}
function load(){
  return fetch("/v1/privacy",{cache:"no-store"}).then(function(r){return r.ok?r.json():null;}).then(function(j){ D=j; draw(); }).catch(function(){ D=null; draw(); });
}
function choose(m){
  fetch("/v1/privacy",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({mode:m})})
    .then(function(r){return r.json();})
    .then(function(j){ if(j && j.ok!==false && j.mode){ D=j; draw(); } else say((j&&(j.note||j.error))||"not changed", true); load(); })
    .catch(function(){ say("the panel did not answer", true); });
}
/* Custom is not built: its click offers the one thing a person can do about it, the address copied (his 12-13). */
function copyOld(t){ try{ var a=document.createElement("textarea"); a.value=t; a.setAttribute("readonly",""); a.style.position="fixed"; a.style.opacity="0";
  document.body.appendChild(a); a.select(); var ok=document.execCommand("copy"); document.body.removeChild(a); return !!ok; }catch(e){ return false; } }
function copyText(t){
  try{ if(navigator.clipboard&&navigator.clipboard.writeText) return navigator.clipboard.writeText(t).then(function(){return true;}, function(){return copyOld(t);}); }catch(e){}
  return Promise.resolve(copyOld(t));
}
$("bPrivCustom").addEventListener("click", function(){
  var mail=(D&&D.enquiry_email)||""; if(!mail) return;
  copyText(mail).then(function(ok){ var t=ok?("copied: "+mail):("email: "+mail); $("vPriv").textContent=t; say(t, false); });
});
if($("bPrivClipsClear")) $("bPrivClipsClear").addEventListener("click", function(){
  fetch("/v1/privacy",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({clear_talkover_clips:true})})
    .then(function(r){return r.json();}).then(function(j){ if(j&&j.ok){ D=j; draw(); say("talk-over clips cleared", false); } else say("not cleared", true); })
    .catch(function(){ say("the panel did not answer", true); });
});
$("bPrivHome").addEventListener("click", function(){ if(D&&D.mode!=="home") choose("home"); });
$("bPrivOffice").addEventListener("click", function(){ if(D&&D.mode!=="office"&&D.office_ok) choose("office"); });
load(); setInterval(load, 15000);
})();
