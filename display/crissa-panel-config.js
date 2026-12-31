/* CENTRALIZED SWITCH CONFIG EDITOR (Build 32 §5, CRISSA_CONFIG_PANEL=1).
   Mounts cleanly only when GET /v1/tuning answers 200; does nothing when 404.
   Renders:
     1. Pending Crissa Proposals banner with privacy badges and Approve & Apply / Dismiss.
     2. Easy Mode curated toggles with privacy badges and 1-click Undo.
     3. Opt-in Dev Mode (#bConfigDevMode) searchable inspector and validated editor.
   Strictly DOM node creation and textContent (no raw HTML injection, neutral pronouns only). */
(function(){
"use strict";

var CSS = "" +
"#configCard{margin:.5rem 0 .8rem;padding:.75rem .95rem;border:1px solid rgba(255,255,255,.08);border-radius:12px;background:rgba(255,255,255,.025);font:13px/1.4 system-ui,sans-serif;color:#e6e8ec;max-width:60rem}" +
"#configCard .cfg-head{display:flex;align-items:center;gap:.5rem;flex-wrap:wrap;margin-bottom:.55rem}" +
"#configCard h2{font-size:15px;margin:0;flex:1;min-width:12rem}" +
"#configCard .cfg-btn{background:#1f2430;color:#e6e8ec;border:1px solid #262a33;border-radius:8px;padding:3px 10px;cursor:pointer;font:inherit;font-size:12px}" +
"#configCard .cfg-btn.pri{background:#24324a;border-color:#446491}" +
"#configCard .cfg-btn.danger{border-color:#6b3535;color:#f0a8a8}" +
"#configCard .cfg-btn[disabled]{opacity:.45;cursor:not-allowed}" +
"#configCard .cfg-prop-box{margin:0 0 .7rem;padding:.55rem .7rem;border:1px solid #594b28;border-radius:10px;background:rgba(217,164,65,.08)}" +
"#configCard .cfg-prop-title{font-weight:600;color:#e8c468;margin-bottom:.35rem}" +
"#configCard .cfg-prop-row{display:flex;flex-direction:column;gap:.25rem;padding:.4rem 0;border-top:1px solid rgba(255,255,255,.08)}" +
"#configCard .cfg-prop-row:first-of-type{border-top:0;padding-top:.1rem}" +
"#configCard .cfg-badges{display:flex;flex-wrap:wrap;gap:.3rem;align-items:center}" +
"#configCard .cfg-badge{font-size:11px;padding:1px 7px;border-radius:99px;border:1px solid #2d3340;color:#a8b0c0;background:rgba(255,255,255,.03)}" +
"#configCard .cfg-badge.priv{border-color:#7a4b2a;color:#f0b67d}" +
"#configCard .cfg-badge.office{border-color:#3a527a;color:#9fc0f0}" +
"#configCard .cfg-badge.ovr{border-color:#356b50;color:#78d9a4}" +
"#configCard .cfg-easy-list{display:flex;flex-direction:column;gap:.4rem}" +
"#configCard .cfg-row{display:flex;align-items:center;gap:.6rem;flex-wrap:wrap;padding:.42rem .55rem;border:1px solid #262a33;border-radius:9px;background:rgba(0,0,0,.15)}" +
"#configCard .cfg-row-main{flex:1;min-width:14rem;display:flex;flex-direction:column;gap:.18rem}" +
"#configCard .cfg-label{font-weight:600;font-size:13px}" +
"#configCard .cfg-sub{color:#8b93a3;font-size:11px}" +
"#configCard .cfg-dev{margin-top:.75rem;padding-top:.6rem;border-top:1px solid #262a33}" +
"#configCard .cfg-tools{display:flex;gap:.5rem;flex-wrap:wrap;align-items:center;margin-bottom:.5rem}" +
"#configCard input[type=search],#configCard input[type=text]{background:#15171c;color:#e6e8ec;border:1px solid #262a33;border-radius:6px;padding:3px 7px;font:inherit;font-size:12px}" +
"#configCard input[type=search]{flex:1;min-width:14rem}" +
"#configCard .cfg-dev-list{display:flex;flex-direction:column;gap:.35rem;max-height:26rem;overflow:auto}" +
"#configCard .cfg-edit{display:flex;gap:.35rem;align-items:center;flex-wrap:wrap}" +
"#configCard .cfg-edit input[type=text]{width:10rem;font-family:ui-monospace,Menlo,Consolas,monospace}" +
"#configCard .cfg-msg{font-size:12px;color:#9fb7d8;margin-top:.45rem}" +
"#configCard .cfg-msg.bad{color:#f08c8c}";

var host = null;
var state = {
  data: null,
  devOpen: false,
  search: "",
  diffOnly: false,
  drafts: {},
  msg: "",
  msgBad: false
};

function el(tag, cls, txt){
  var node = document.createElement(tag);
  if(cls) node.className = cls;
  if(txt !== undefined && txt !== null) node.textContent = String(txt);
  return node;
}

function say(txt, bad){
  state.msg = txt || "";
  state.msgBad = !!bad;
  try{
    if(typeof toast === "function") toast(txt, !!bad);
  }catch(e){}
}

function injectStyle(){
  if(document.getElementById("configCardStyle")) return;
  var st = document.createElement("style");
  st.id = "configCardStyle";
  st.textContent = CSS;
  document.head.appendChild(st);
}

function addBadges(container, item){
  var scope = item.privacy_scope || {};
  if(scope.senses_room) container.appendChild(el("span", "cfg-badge priv", "Senses room"));
  if(scope.office === "paused_with_document") container.appendChild(el("span", "cfg-badge office", "Paused with Office doc"));
  else if(scope.office === "needs_yes") container.appendChild(el("span", "cfg-badge office", "Needs yes in Office"));
  if(scope.calls_out) container.appendChild(el("span", "cfg-badge priv", "Calls out"));
  if(item.high_privilege || scope.high_privilege) container.appendChild(el("span", "cfg-badge priv", "High privilege"));
  if(item.overridden) container.appendChild(el("span", "cfg-badge ovr", "Custom override"));
}

function captureFocus(){
  var a = document.activeElement;
  if(!a || !host || !host.contains(a)) return null;
  return {
    id: a.id || "",
    key: a.getAttribute("data-cfg-key") || "",
    selStart: typeof a.selectionStart === "number" ? a.selectionStart : null,
    selEnd: typeof a.selectionEnd === "number" ? a.selectionEnd : null
  };
}

function restoreFocus(snap){
  if(!snap || !host) return;
  var target = null;
  if(snap.id) target = document.getElementById(snap.id);
  else if(snap.key) target = host.querySelector('[data-cfg-key="' + snap.key.replace(/"/g, "") + '"]');
  if(!target) return;
  try{
    target.focus();
    if(snap.selStart !== null && typeof target.setSelectionRange === "function"){
      target.setSelectionRange(snap.selStart, snap.selEnd === null ? snap.selStart : snap.selEnd);
    }
  }catch(e){}
}

function postTuning(body){
  return fetch("/v1/tuning", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(body)
  }).then(function(r){
    return r.json().then(function(j){ return {ok: r.ok, status: r.status, body: j}; });
  });
}

function refresh(){
  return fetch("/v1/tuning", {cache: "no-store"})
    .then(function(r){ return r.ok ? r.json() : null; })
    .then(function(j){
      if(!j || !j.ok){
        if(host) host.hidden = true;
        return;
      }
      state.data = j;
      if(host) host.hidden = false;
      render();
    })
    .catch(function(){
      if(host) host.hidden = true;
    });
}

function runAction(body, okFallback){
  postTuning(body).then(function(res){
    var j = res.body || {};
    if(j.ok){
      if(body.action === "set" || body.action === "reset"){
        delete state.drafts[body.key];
      }
      say(j.note || okFallback || "Saved.", false);
      refresh();
    }else if(j.face === "refused"){
      say(j.error || "Face check required before changing this setting.", true);
      render();
    }else{
      say(j.error || "Change refused.", true);
      refresh();
    }
  }).catch(function(){
    say("Control Panel did not answer.", true);
    render();
  });
}

function renderProposals(root, proposals){
  if(!proposals || !proposals.length) return;
  var box = el("div", "cfg-prop-box");
  box.appendChild(el("div", "cfg-prop-title", "Pending Crissa Proposals (" + proposals.length + ")"));
  proposals.forEach(function(p){
    var row = el("div", "cfg-prop-row");
    row.appendChild(el("div", "cfg-label", p.key + ": " + p.old_value + " -> " + p.new_value));
    var badges = el("div", "cfg-badges");
    addBadges(badges, p);
    badges.appendChild(el("span", "cfg-badge", (p.owning_unit || "crissa-bridge") + " (Brain stays running)"));
    row.appendChild(badges);
    if(p.reason) row.appendChild(el("div", "cfg-sub", "Reason: " + p.reason));
    var acts = el("div", "cfg-edit");
    var okBtn = el("button", "cfg-btn pri", "Approve & Apply");
    okBtn.type = "button";
    okBtn.addEventListener("click", function(){
      runAction({action: "approve", proposal_id: p.proposal_id}, "Proposal applied.");
    });
    var noBtn = el("button", "cfg-btn danger", "Dismiss");
    noBtn.type = "button";
    noBtn.addEventListener("click", function(){
      runAction({action: "reject", proposal_id: p.proposal_id}, "Proposal dismissed.");
    });
    acts.appendChild(okBtn);
    acts.appendChild(noBtn);
    row.appendChild(acts);
    box.appendChild(row);
  });
  root.appendChild(box);
}

function renderEasy(root, easy){
  var list = el("div", "cfg-easy-list");
  (easy || []).forEach(function(item){
    var row = el("div", "cfg-row");
    var main = el("div", "cfg-row-main");
    main.appendChild(el("div", "cfg-label", item.label || item.key));
    var badges = el("div", "cfg-badges");
    addBadges(badges, item);
    badges.appendChild(el("span", "cfg-badge", item.owning_unit + " (Brain stays running)"));
    main.appendChild(badges);
    if(item.description) main.appendChild(el("div", "cfg-sub", item.description));
    row.appendChild(main);

    var isOn = String(item.value) === "1";
    var btn = el("button", "cfg-btn" + (isOn ? " pri" : ""), isOn ? "On — Turn off" : "Off — Turn on");
    btn.type = "button";
    btn.setAttribute("aria-pressed", isOn ? "true" : "false");
    btn.addEventListener("click", function(){
      runAction({action: "set", key: item.key, value: isOn ? "0" : "1"}, item.label + " updated.");
    });
    row.appendChild(btn);
    list.appendChild(row);
  });
  root.appendChild(list);
}

function renderDev(root, items){
  var wrap = el("div", "cfg-dev");
  var tools = el("div", "cfg-tools");

  var search = el("input");
  search.type = "search";
  search.id = "cfgDevSearch";
  search.placeholder = "Search switches by key or description...";
  search.value = state.search;
  search.setAttribute("aria-label", "Search switches");
  search.addEventListener("input", function(){
    state.search = search.value;
    render();
  });
  tools.appendChild(search);

  var diffLbl = el("label", "cfg-sub");
  var diffChk = el("input");
  diffChk.type = "checkbox";
  diffChk.id = "cfgDevDiffOnly";
  diffChk.checked = state.diffOnly;
  diffChk.addEventListener("change", function(){
    state.diffOnly = !!diffChk.checked;
    render();
  });
  diffLbl.appendChild(diffChk);
  diffLbl.appendChild(document.createTextNode(" Overrides only"));
  tools.appendChild(diffLbl);
  wrap.appendChild(tools);

  var q = state.search.trim().toLowerCase();
  var filtered = (items || []).filter(function(it){
    if(state.diffOnly && !it.overridden) return false;
    if(!q) return true;
    return (
      String(it.key || "").toLowerCase().indexOf(q) !== -1 ||
      String(it.description || "").toLowerCase().indexOf(q) !== -1 ||
      String(it.owning_unit || "").toLowerCase().indexOf(q) !== -1
    );
  });

  var list = el("div", "cfg-dev-list");
  if(!filtered.length){
    list.appendChild(el("div", "cfg-sub", "No switches match the current filter."));
  }else{
    filtered.forEach(function(it){
      var row = el("div", "cfg-row");
      var main = el("div", "cfg-row-main");
      main.appendChild(el("div", "cfg-label", it.key));
      var meta = el("div", "cfg-badges");
      addBadges(meta, it);
      meta.appendChild(el("span", "cfg-badge", "default: " + it.default_value));
      meta.appendChild(el("span", "cfg-badge", "live: " + it.value));
      meta.appendChild(el("span", "cfg-badge", it.owning_unit));
      main.appendChild(meta);
      if(it.description) main.appendChild(el("div", "cfg-sub", it.description));
      row.appendChild(main);

      var ed = el("div", "cfg-edit");
      var inp = el("input");
      inp.type = "text";
      inp.setAttribute("data-cfg-key", it.key);
      inp.setAttribute("aria-label", it.key);
      inp.value = Object.prototype.hasOwnProperty.call(state.drafts, it.key) ? state.drafts[it.key] : it.value;
      inp.addEventListener("input", function(){
        state.drafts[it.key] = inp.value;
      });
      ed.appendChild(inp);

      var saveBtn = el("button", "cfg-btn pri", "Save");
      saveBtn.type = "button";
      saveBtn.addEventListener("click", function(){
        runAction({action: "set", key: it.key, value: inp.value}, it.key + " updated.");
      });
      ed.appendChild(saveBtn);

      if(it.overridden){
        var rstBtn = el("button", "cfg-btn", "Reset");
        rstBtn.type = "button";
        rstBtn.addEventListener("click", function(){
          runAction({action: "reset", key: it.key}, it.key + " reset to default.");
        });
        ed.appendChild(rstBtn);
      }
      row.appendChild(ed);
      list.appendChild(row);
    });
  }
  wrap.appendChild(list);
  root.appendChild(wrap);
}

function render(){
  if(!host || !state.data) return;
  var snap = captureFocus();
  host.textContent = "";

  var head = el("div", "cfg-head");
  head.appendChild(el("h2", "", "Switch Config"));

  if(state.data.can_undo){
    var undoBtn = el("button", "cfg-btn", "Undo last change");
    undoBtn.type = "button";
    undoBtn.id = "bConfigUndo";
    undoBtn.addEventListener("click", function(){
      runAction({action: "undo"}, "Restored previous settings.");
    });
    head.appendChild(undoBtn);
  }

  var devBtn = el("button", "cfg-btn" + (state.devOpen ? " pri" : ""), state.devOpen ? "Hide Dev editor" : "Dev editor");
  devBtn.type = "button";
  devBtn.id = "bConfigDevMode";
  devBtn.setAttribute("aria-pressed", state.devOpen ? "true" : "false");
  devBtn.addEventListener("click", function(){
    state.devOpen = !state.devOpen;
    render();
  });
  head.appendChild(devBtn);
  host.appendChild(head);

  renderProposals(host, state.data.proposals || []);
  renderEasy(host, state.data.easy || []);
  if(state.devOpen) renderDev(host, state.data.items || []);
  if(state.msg) host.appendChild(el("div", "cfg-msg" + (state.msgBad ? " bad" : ""), state.msg));

  restoreFocus(snap);
}

function start(){
  injectStyle();
  host = document.getElementById("configCard");
  if(!host){
    host = el("section");
    host.id = "configCard";
    host.hidden = true;
    var anchor = document.getElementById("toolsLane") || document.getElementById("brainCard") || document.getElementById("security");
    if(anchor && anchor.parentNode) anchor.parentNode.insertBefore(host, anchor.nextSibling);
    else document.body.appendChild(host);
  }
  refresh();
}

if(document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
else start();
})();
