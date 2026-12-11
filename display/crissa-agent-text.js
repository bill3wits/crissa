/* agent-text:begin (display/crissa-agent-text.js is the canonical copy; tests/test_agent_text_pages_20261108.py pins the inline copies byte for byte) */
window.agentText = (function () {
  var OBJ = /\bher\b(?=\s*(?:[.,;:!?)\]]|$)|(?=\s+(?:to|again|back|first|in|on|at|for|if|and|or|but|so|with|from|about|as|up|down|out|off|then|than|before|after|when|while|by|is|are|was|can|will|listening|speaking|know)\b))/gi;
  var rec = null, saved = new WeakMap(), obs = null, busy = false;
  var SKIP = "SCRIPT,STYLE,TEXTAREA,INPUT,SELECT,OPTION";
  var KEEP = "[data-avatar-tile],[data-avatar-head],[data-agent-keep]";
  function cap(w, like) { return /^[A-Z]/.test(like) ? w.charAt(0).toUpperCase() + w.slice(1) : w; }
  function conv(s, r) {
    r = r === undefined ? rec : r;
    if (!r || typeof s !== "string" || !s) return s;
    var p = r.pronoun || {}, subj = p.subject || "she", obj = p.object || "her", poss = p.possessive || "her";
    return s.replace(/\bCrissa\b(?!\s+(?:Kit|Tools|launcher|\d))/g, function () { return r.name; })
      .replace(/\bherself\b/gi, function (m) { return cap(obj + "self", m); })
      .replace(/\bhers\b/gi, function (m) { return cap(/s$/.test(poss) ? poss : poss + "s", m); })
      .replace(/\bshe\b/gi, function (m) { return cap(subj, m); })
      .replace(OBJ, function (m) { return cap(obj, m); })
      .replace(/\bher\b/gi, function (m) { return cap(poss, m); });
  }
  function textNode(n) {
    var cur = n.nodeValue, e = saved.get(n);
    var orig = (e && cur === e.c) ? e.o : cur;          // the page wrote a new value since we converted: that is the new original
    if (!rec) { if (e) { if (cur === e.c) n.nodeValue = e.o; saved["delete"](n); } return; }
    var want = conv(orig, rec);
    if (want !== cur) { saved.set(n, { o: orig, c: want }); n.nodeValue = want; }
    else if (e && want === orig) saved["delete"](n);
  }
  function attrs(el) {
    ["title", "placeholder", "aria-label"].forEach(function (a) {
      var k = "data-at-" + a;
      if (!el.hasAttribute(a) && !el.hasAttribute(k)) return;
      var orig = el.hasAttribute(k) ? el.getAttribute(k) : el.getAttribute(a);
      if (!rec) { if (el.hasAttribute(k)) { el.setAttribute(a, orig); el.removeAttribute(k); } return; }
      if (!el.hasAttribute(k)) el.setAttribute(k, orig);
      el.setAttribute(a, conv(orig, rec));
    });
  }
  function walk(root) {
    if (!root || (root.nodeType === 1 && (root.matches(SKIP) || root.closest(KEEP)))) return;
    if (root.nodeType === 3) { textNode(root); return; }
    if (root.nodeType !== 1) return;
    attrs(root);
    for (var c = root.firstChild; c; c = c.nextSibling) walk(c);
  }
  function apply(root) {
    busy = true;
    try { walk(root || document.body); if (!root) { var t = document.querySelector("title"); if (t) walk(t.firstChild || t); } }
    finally { busy = false; }
  }
  function watch() {
    if (obs || !window.MutationObserver) return;
    obs = new MutationObserver(function (list) {
      if (busy) return;
      busy = true;
      try { list.forEach(function (m) {
        if (m.type === "characterData") textNode(m.target);
        else m.addedNodes.forEach(function (n) { walk(n); });
      }); } finally { busy = false; }
    });
    obs.observe(document.body, { childList: true, subtree: true, characterData: true });
  }
  function set(r) {
    var next = (r && r.name && r.name !== "Crissa") ? r : null;
    if (JSON.stringify(next) === JSON.stringify(rec)) return;
    rec = next; apply(); if (rec) watch();
  }
  return { set: set, text: conv };
})();
/* agent-text:end */
