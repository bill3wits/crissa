/* THE TOOLS SECTION (build 31, slice 1; lib/crissa_tools_panel.py). One row per password tool (Mail). One step: the account and the
   password go in together and ONE button, 'Turn on', saves the password AND turns the tool on (Enter in the password box is the same).
   Saved: the row says 'saved' with Turn on / Turn off, Replace password and Remove. WRITE-ONLY: the page never receives the password
   back; the box and the pasted value are cleared the moment it is sent. Served only while CRISSA_PANEL_TOOLS=1. */
(function(){
"use strict";
var host=null;
function say(t,bad){ try{ if(typeof toast==="function") toast(t,!!bad); }catch(e){} }
function el(tag,cls,txt){ var e=document.createElement(tag); if(cls) e.className=cls; if(txt!=null) e.textContent=txt; return e; }
function post(body){
  return fetch("/v1/tools",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)})
    .then(function(r){return r.json();});
}
function load(){
  return fetch("/v1/tools",{cache:"no-store"}).then(function(r){return r.ok?r.json():null;}).then(draw).catch(function(){ draw(null); });
}
function row(t){
  var d=el("div","keys"); d.title=t.hover||"";
  d.appendChild(el("i","pip"+(t.on?" ok":"")));
  d.appendChild(el("span","k",t.title));
  var v=el("span","v wrap"); d.appendChild(v);
  var acct=null, pw=null, imap=null, smtp=null, copy=null, status=el("span","tip-line","");
  function field(label,val,ph,cls){ var i=el("input"); i.type="text"; i.autocomplete="off"; i.spellcheck=false; i.value=val||""; i.placeholder=ph||label;
    i.setAttribute("aria-label",label); i.title=label; if(cls) i.className=cls; return i; }
  function btn(label,fn,title){ var b=el("button","key small",label); b.type="button"; if(title) b.title=title; b.addEventListener("click",fn); v.appendChild(b); return b; }
  function send(action){
    var body={tool:t.id,action:action};
    if(acct) body.account=acct.value.trim();
    if(pw){ body.secret=pw.value; }
    if(imap){ body.imap_host=imap.value.trim(); body.smtp_host=smtp.value.trim(); body.copy_to=copy.value.trim(); }
    post(body).then(function(j){
      if(pw){ pw.value=""; }                       /* the password leaves the page at once */
      body.secret="";
      if(j&&j.ok){ draw(j); say(action==="turn_off"?t.title+" is off":action==="remove"?t.title+" password removed":t.title+" is on"); }
      else say((j&&j.error)||"not saved",true);
    }).catch(function(){ if(pw) pw.value=""; say("the panel did not answer",true); });
  }
  function entry(){
    acct=el("input"); acct.type="email"; acct.autocomplete="off"; acct.spellcheck=false;
    acct.value=t.account||t.default_account||""; acct.setAttribute("aria-label",t.account_label); acct.title=t.account_label;
    acct.placeholder=t.account_label;
    pw=el("input"); pw.type="password"; pw.autocomplete="new-password"; pw.spellcheck=false;
    pw.setAttribute("aria-label",t.secret_label); pw.title=t.secret_label; pw.placeholder=t.secret_label;
    pw.size=34;
    pw.addEventListener("keydown",function(e){ if(e.key==="Enter"){ e.preventDefault(); send("turn_on"); } });
    v.appendChild(acct); v.appendChild(pw);
    if(t.imap_label){                                /* b30 12-23: the mail servers and the owner's hidden copy, three plain fields */
      imap=field(t.imap_label,t.imap_host,t.default_imap); smtp=field(t.smtp_label,t.smtp_host,t.default_smtp);
      copy=field(t.copy_label,t.copy_to,t.copy_label);
      v.appendChild(imap); v.appendChild(smtp); v.appendChild(copy);
    }
    btn("Paste",function(){
      var f=function(txt){ pw.value=txt||""; pw.focus(); txt=""; };
      try{ if(navigator.clipboard&&navigator.clipboard.readText){ navigator.clipboard.readText().then(f,function(){ pw.focus(); say("press Ctrl+V in the password box"); }); return; } }catch(e){}
      pw.focus(); say("press Ctrl+V in the password box");
    },"Paste the password from the clipboard into the box");
    btn("Turn on",function(){ send("turn_on"); },"Saves the password and turns "+t.title+" on, in one step");
  }
  if(!t.saved){ entry(); }
  else{
    v.appendChild(el("span","readout","saved •••••••• "+(t.account||"")));
    if(t.on) btn("Turn off",function(){ send("turn_off"); }); else btn("Turn on",function(){ send("turn_on"); });
    btn("Replace password",function(){ v.textContent=""; entry(); },"Type or paste a new password for this account");
    btn("Remove",function(){ send("remove"); },"Forgets the saved password and turns "+t.title+" off");
  }
  v.appendChild(status);
  if(t.id==="mail" && t.saved){
    function key(label,title,fn){ var b=el("button","key small",label); b.type="button"; b.title=title||""; b.addEventListener("click",fn); v.appendChild(b); return b; }
    function sendAct(action,okmsg){ post({tool:t.id,action:action}).then(function(j){
      if(j&&j.ok){ draw(j); say(j.note||okmsg); } else say((j&&(j.error||(j.face&&"The camera could not see you")))||"not done",true);
    }).catch(function(){ say("the panel did not answer",true); }); }
    if(t.watch){                                    /* b30 12-23: the watch, the round's offer and the round's own keys */
      v.appendChild(el("span","readout",t.watch.label)); key(t.watch.key,t.watch.hover,function(){ sendAct(t.watch.on?"watch_off":"watch_on","Done."); });
    }
    if(t.round_permit){
      v.appendChild(el("span","readout",t.round_permit.label)); key(t.round_permit.key,t.round_permit.hover,function(){ sendAct(t.round_permit.on?"round_permit_off":"round_permit_on","Done."); });
    }
    if(t.on){
      key("Start a mail round",t.round_start_hover,function(){ sendAct("round_start","Mail round started."); });
      if(t.round_open) key("End the round",t.round_end_hover,function(){ sendAct("round_end","Mail round ended."); });
    }
    btn("Check for new mail now",function(){ post({tool:t.id,action:"check_now"}).then(function(j){
      if(j&&j.ok){ say(j.note||"Asked Crissa to check the mail."); } else say((j&&j.error)||"not sent",true);
    }).catch(function(){ say("the panel did not answer",true); }); },
      "One look, by this press: asks "+(t.look_host||t.default_imap)+" what came in since the last look. Who wrote and the subject lines are read. Nothing is sent.");
    if(t.pending&&t.pending.length){
      var box=el("div","drafts"); box.appendChild(el("div","legend","Drafts waiting for your yes"));
      t.pending.forEach(function(p){
        var r=el("div","draft");
        r.appendChild(el("div","readout","To: "+p.to));
        if(p.copy_to) r.appendChild(el("div","readout","A hidden copy goes to: "+p.copy_to));
        r.appendChild(el("div","readout","Subject: "+p.subject));
        var b=el("pre","readout",p.body); b.style.whiteSpace="pre-wrap"; r.appendChild(b);
        function act(action,okmsg){ post({tool:t.id,action:action,draft_id:p.id}).then(function(j){
          if(j&&j.ok){ draw(j); say(j.note||okmsg); } else say((j&&(j.error||(j.face&&"The camera could not see you")))||"not done",true);
        }).catch(function(){ say("the panel did not answer",true); }); }
        if(t.send_yes){ var k=el("button","key small","Send this draft"); k.type="button";
          k.title="Your yes for this one draft: good for 10 minutes and for one send. The camera checks that it is you. The mail leaves through "+(t.send_host||t.default_smtp)+".";
          k.addEventListener("click",function(){ act("send_yes","Yes recorded."); }); r.appendChild(k); }
        var x=el("button","key small","Discard"); x.type="button";
        x.title="Forgets this draft here. The copy in the mailbox's Drafts folder stays.";
        x.addEventListener("click",function(){ act("discard","Draft discarded here."); }); r.appendChild(x);
        box.appendChild(r);
      });
      d.appendChild(box);
    }
  }
  return d;
}
function draw(j){
  if(!host) return;
  host.textContent="";
  host.appendChild(el("div","legend","Tools"));
  if(!j||!j.ok){ host.hidden=true; return; }
  host.hidden=false;
  j.tools.forEach(function(t){ host.appendChild(row(t)); });
}
function start(){
  var after=document.getElementById("security");
  host=el("div","lane"); host.id="toolsLane"; host.hidden=true;
  if(after&&after.parentNode) after.parentNode.insertBefore(host,after.nextSibling); else document.body.appendChild(host);
  load();
}
if(document.readyState==="loading") document.addEventListener("DOMContentLoaded",start); else start();
})();
