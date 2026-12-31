/* THE PANEL'S SECOND LOOK (build 26, round 3). Injected by the server only when CRISSA_PANEL_V2 is on.
   Header, the lamp (small), TABS (Core, Crissa Kit, Krew, Other, Settings), the clean list, a tiny map of the flow.
   A left click on a row opens THE BOX IN THE PAGE at once: Logs | Script | Restart | Diagram. A "pop out" key inside the
   box (that click is the user gesture) moves it to Picture-in-Picture or a pop-up; if refused it stays and says so.
   Everything is drawn from GET /v1/panel-v2; the box reads /v1/journal and /v1/script and posts the old page's own
   /v1/action restart, then follows /v1/restart-report. Words: almost none; the hover carries them. Type and spacing: the menu mock. */
(function(){
"use strict";
var V=null, tab="core", sel=null, hov=null, boxUnit=null, boxHome=null, boxView="logs", boxMsg="", boxTool=null, host="page", outWin=null, seq=0;
function $(i){return document.getElementById(i);}
function el(t,c,x){var e=document.createElement(t); if(c) e.className=c; if(x!=null) e.textContent=x; return e;}
var NS="http://www.w3.org/2000/svg";
var IC={mic:"M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM6 11a6 6 0 0 0 12 0M12 17v4",camera:"M4 8h3l2-3h6l2 3h3v11H4zM12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",face:"M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9 10v1M15 10v1M8.5 15c2 2 5 2 7 0",ear:"M7 10a5 5 0 0 1 10 0c0 3-3 4-3 7a3 3 0 0 1-6 0M10 10a2 2 0 0 1 4 0",eye:"M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",text:"M4 6h16M4 12h10M4 18h14",shield:"M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z",brain:"M9 4a3 3 0 0 0-3 3 3 3 0 0 0-2 3 3 3 0 0 0 1 4 3 3 0 0 0 4 4h1V4zM15 4a3 3 0 0 1 3 3 3 3 0 0 1 2 3 3 3 0 0 1-1 4 3 3 0 0 1-4 4h-1V4",speaker:"M4 9h4l5-4v14l-5-4H4zM16 9a4 4 0 0 1 0 6M18.5 6.5a8 8 0 0 1 0 11",check:"M5 12l4 4 10-10",lips:"M3 12c3-4 6-4 9-2 3-2 6-2 9 2-3 5-6 6-9 6s-6-1-9-6zM3 12h18","face-card":"M4 5h16v14H4zM9 11a3 3 0 1 0 6 0 3 3 0 0 0-6 0M7 18c1-3 9-3 10 0",brush:"M4 20c4 0 5-2 5-4l9-9-3-3-9 9c-2 0-4 1-4 4zM15 5l4 4",tiles:"M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",home:"M4 11l8-7 8 7v9H4zM10 20v-6h4v6",screen:"M3 5h18v12H3zM8 21h8M12 17v4",id:"M3 6h18v12H3zM7 10h4M7 14h6M15 10h3v4h-3z",panel:"M4 5h16v14H4zM4 9h16M8 13h8",power:"M12 3v8M7 6a8 8 0 1 0 10 0",book:"M4 5h6a2 2 0 0 1 2 2v12a2 2 0 0 0-2-2H4zM20 5h-6a2 2 0 0 0-2 2v12a2 2 0 0 1 2-2h6z",krew:"M12 3v14M6 11a6 6 0 0 0 12 0M9 7h6M5 17a7 4 0 0 0 14 0",render:"M12 3a9 9 0 1 0 0 18c2 0 2-2 1-3s0-3 2-3h3a3 3 0 0 0 3-3 9 9 0 0 0-9-9z",tool:"M14 6a4 4 0 0 0 4 5l-9 9a2 2 0 0 1-3-3l9-9a4 4 0 0 0-1-2z",search:"M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l5 5",pin:"M12 3l4 5-2 3v4l-2 3-2-3v-4L8 8z",page:"M6 3h9l4 4v14H6zM14 3v5h5",globe:"M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18",scroll:"M7 4h11v13a3 3 0 0 1-3 3H6a3 3 0 0 0 3-3V4z",image:"M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4",people:"M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM3 20c0-4 3-6 6-6s6 2 6 6M17 11a2.5 2.5 0 1 0 0-5M17 14c3 0 4 2 4 5",toolbox:"M4 8h16v11H4zM9 8V5h6v3M4 13h16",more:"M5 12h.01M12 12h.01M19 12h.01",dot:"M12 12h.01",gear:"M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1",popout:"M14 4h6v6M20 4l-9 9M18 14v6H4V6h6",close:"M6 6l12 12M18 6L6 18",pause:"M8 5v14M16 5v14",play:"M7 4l13 8-13 8z",term:"M4 5h16v14H4zM7 10l3 2-3 2M12 15h5",refresh:"M20 11a8 8 0 1 0-2 6M20 4v7h-7",back:"M10 6l-6 6 6 6M4 12h16",info:"M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 11v6M12 8h.01"};
function icon(n,sz){var s=document.createElementNS(NS,"svg"); s.setAttribute("viewBox","0 0 24 24"); s.setAttribute("width",sz||16); s.setAttribute("height",sz||16); s.setAttribute("class","v2i");
  var p=document.createElementNS(NS,"path"); p.setAttribute("d",IC[n]||IC.dot); s.appendChild(p); return s;}
function ibtn(n,title,fn,cls){var b=el("button","v2ib"+(cls?" "+cls:"")); b.type="button"; b.title=title; b.setAttribute("aria-label",title); b.appendChild(icon(n)); if(fn) b.onclick=fn; return b;}
var css=document.createElement("style"); css.textContent=
".v2i{stroke:#b8c6d4;fill:none;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round;flex:none}"+
"#v2top{display:flex;gap:1rem;align-items:center}#v2top .master-lamp{flex:0 1 26rem;padding:.4rem .8rem}#v2top .master-word{font-size:1.5rem}#v2top .master-asks,#v2top .master-sub{font-size:.78rem}"+
"#v2settings{display:flex;flex-direction:column;gap:1.05rem}#v2settings[hidden]{display:none}"+
"body.v2two.v2set #v2dock{display:none!important}"+
"#v2main{display:flex;gap:0;align-items:flex-start;font-size:calc(var(--v2px,14)*1px)}#v2left{flex:1 1 auto;min-width:0}#v2dock{flex:0 0 auto;position:sticky;top:.6rem;display:none;align-self:flex-start;padding-left:10px;position:sticky}#v2grip{position:absolute;left:0;top:0;bottom:0;width:8px;cursor:col-resize;border-radius:4px}#v2grip:hover{background:#33506b}"+
"#v2root{font:1em system-ui,sans-serif;color:#e8ecf0;margin:.2rem 0 .8rem}#v2tabs{display:flex;gap:.35rem;align-items:center;flex-wrap:wrap;margin-bottom:.6rem}"+
".v2tab{display:flex;align-items:center;gap:.45rem;background:#1b222a;color:#9fb0c0;border:1px solid #2c3640;border-radius:8px;padding:.35rem .8rem;cursor:pointer;font:inherit}.v2tab[aria-selected=true]{background:#33506b;color:#fff;border-color:#33506b}.v2tab[aria-selected=true] .v2i{stroke:#fff}"+
".v2note{color:#9fb0c0;font-size:.85em;margin:.3rem 0 .5rem}.v2dep{display:inline-block;border:1px solid #2c3640;border-radius:8px;padding:.1rem .5rem;margin:0 .3rem .3rem 0;font-size:.85em;color:#9fb0c0}.v2dep.shared{border-color:#2f7d5b;color:#e8ecf0}"+
".v2dl{margin:0 .4rem .4rem 0}.v2dl[disabled]{opacity:.5}.v2dline{color:#9fb0c0;font-size:.85em;margin:0 0 .4rem}"+
".v2row{display:flex;align-items:center;gap:10px;padding:7px 12px;min-height:34px;border-bottom:1px solid #1b222a;cursor:pointer;border-radius:8px}.v2row:hover,.v2row.sel{background:#1b222a}"+
".v2lamp{width:9px;height:9px;border-radius:50%;background:#44505c;flex:none}.v2lamp.ok{background:#4fd18b}.v2lamp.warn{background:#e9a63f}.v2lamp.bad{background:#dc5a4c}.v2lamp.tool{background:transparent;border:1.5px solid #5b6b7a}"+
".v2nm{flex:1;color:#e8ecf0}.v2row.dark .v2nm{color:#7f90a0}.v2sh{color:#4fd18b;font-size:.8em}.v2more{color:#9fb0c0;padding:.4rem .8rem;cursor:pointer;display:flex;gap:.4rem;align-items:center}"+
".v2knwrap{display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding:0 12px 6px 40px;font-size:.8em}"+
".v2knbadge{background:#473517;color:#f5c56c;border:1px solid #7d5b20;border-radius:6px;padding:1px 6px;font-weight:600}"+
".v2knbadge.busy{background:#1b364d;color:#8cc8ff;border-color:#2d5d85}"+
".v2knbtn{background:#1b222a;color:#e8ecf0;border:1px solid #2c3640;border-radius:6px;padding:2px 8px;cursor:pointer;font:inherit}.v2knbtn:hover{background:#26303a}.v2knbtn[disabled]{opacity:.5;cursor:default}"+
".v2knnote{color:#9fb0c0}"+
".v2ib{width:28px;height:28px;border-radius:8px;background:#1b222a;border:0;display:grid;place-items:center;cursor:pointer;padding:0}.v2ib:hover{background:#26303a}.v2ib.on{background:#33506b}"+
"#v2tip{position:fixed;z-index:90;max-width:26rem;background:#12171c;border:1px solid #2c3640;border-radius:10px;padding:.5rem .7rem;color:#e8ecf0;font:.85em system-ui,sans-serif;pointer-events:none;display:none}#v2tip b{display:block;font-size:.92em}#v2tip code{color:#9fb0c0}"+
"#v2box{font-size:calc(var(--v2px,14)*1px);position:fixed;z-index:80;right:2rem;top:5rem;width:38rem;max-width:94vw;background:#12171c;border:1px solid #2c3640;border-radius:14px;box-shadow:0 8px 30px #000;display:none;font:1em system-ui,sans-serif;color:#e8ecf0}#v2box.wide{width:min(66rem,94vw)}"+
"#v2box header{display:flex;gap:6px;align-items:center;padding:8px 12px;cursor:move;border-bottom:1px solid #26303a}#v2box header b{font-weight:600}#v2box header .sp{flex:1}"+
"#v2box pre{margin:0;padding:10px 12px;max-height:22rem;overflow:auto;font:.88em ui-monospace,monospace;white-space:pre-wrap;word-break:break-word;color:#cdd7e0}"+
"#v2box .v2seg{display:flex;background:#1b222a;border-radius:8px;padding:2px;margin:8px 12px 0}.v2v{flex:1;background:none;border:0;color:#9fb0c0;padding:4px 0;border-radius:6px;cursor:pointer;font:inherit;font-size:.92em}.v2v[aria-selected=true]{background:#33506b;color:#fff}"+
"#v2box .v2line{padding:4px 12px;color:#9fb0c0;font-size:.85em}#v2box .v2acts{display:flex;gap:6px;align-items:center;padding:6px 12px}.v2btn{background:#1b222a;border:0;border-radius:8px;padding:5px 12px;color:#e8ecf0;cursor:pointer;font:inherit;font-size:.92em}.v2btn:hover{background:#26303a}"+
"#v2box .v2fh{padding:6px 12px 0;font-weight:600}#v2box .v2fh small{color:#7f90a0;font-weight:400}.v2flow{overflow:auto;padding:8px}"+
"#v2box.outside{position:static;width:auto;max-width:none;box-shadow:none;border:0;border-radius:0;display:block}#v2box.outside header{cursor:default}"+
"#v2mini{margin-left:auto;display:block}"+
/* 12-05 two fixed columns (CRISSA_PANEL_TWO_COLUMNS): the boxes keep two columns and grow down; the log box takes the width left */
"body.v2two #v2left{flex:0 0 auto;width:calc(2*19em + .9em);max-width:100%}body.v2two #v2dock{flex:1 1 auto;min-width:24rem}@media (max-width:1099px){body.v2two #v2left{flex:1 1 auto;width:auto}}"+
".v2grid.v2two{display:grid;grid-template-columns:19em 19em;gap:.9em;align-items:start}.v2col,.v2grp{display:flex;flex-direction:column;gap:.9em;min-width:0}.v2grp.lab{border:1px solid rgba(255,255,255,.06);border-radius:16px;padding:.5em}.v2grp h2{margin:.1em .3em 0;font:600 .72em system-ui,sans-serif;letter-spacing:.16em;text-transform:uppercase;color:#5f7182}"+
"body.v2two #v2tabs{gap:.25rem;flex-wrap:nowrap}body.v2two .v2tab{padding:.35rem .55rem}body.v2two .v2sz{padding:0 .5em}"+
"header.crown #v2mini{order:99;margin-left:.9em;flex:0 0 auto;align-self:center;cursor:pointer}header.crown:not(:has(#brainFree:not([hidden]))) #v2mini{margin-left:auto}"+
".v2grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(19em,1fr));gap:.9em;align-items:start}.v2sec{background:rgba(255,255,255,.028);border:1px solid rgba(255,255,255,.04);border-radius:14px;padding:.5em .6em .6em}.v2sec h3{margin:.1em .3em .4em;font:600 .78em system-ui,sans-serif;letter-spacing:.12em;text-transform:uppercase;color:#7f90a0;display:flex;gap:.5em;align-items:center}"+
".v2sec .v2row{border-bottom:0}.v2sz{font:inherit;width:auto;padding:0 .7em}"+
"#v2box.docked{position:static;width:100%;max-width:none;height:calc(100vh - 1.4rem);display:flex;flex-direction:column;box-shadow:none}#v2box.docked{overflow:hidden}#v2box.docked .v2body{flex:1 1 auto;min-height:0;display:flex;flex-direction:column;overflow:hidden}#v2box.docked .v2body>*{flex:0 0 auto}#v2box.docked .v2body>pre,#v2box.docked .v2body>.v2flow{flex:1 1 auto;max-height:none;min-height:0;overflow:auto}#v2box pre{scrollbar-width:auto;scrollbar-color:#5b6b7a #171d23}#v2box.docked.wide{width:100%}"+
".v2live{display:inline-flex;align-items:center;gap:.4em;color:#9fb0c0;font-size:.85em;margin-left:.4em}.v2live i{width:.6em;height:.6em;border-radius:50%;background:#4fd18b;display:inline-block}.v2live.paused i{background:#5b6b7a}.v2live.err i{background:#dc5a4c}.v2live:not(.paused):not(.err) i{animation:v2pulse 1.4s ease-in-out infinite}@keyframes v2pulse{50%{opacity:.3}}"+
"#v2box.outside{font-size:18px}#v2box.outside pre{max-height:none;height:calc(100vh - 11em);font-size:1em}";
document.head.appendChild(css);
var tip=el("div"); tip.id="v2tip"; document.body.appendChild(tip);
function showTip(it,ev){ if(!it||!it.hover){tip.style.display="none";return;} tip.textContent="";
  tip.appendChild(el("b",null,it.hover.name)); tip.appendChild(el("div",null,it.hover.sentence));
  if(it.hover.internal) tip.appendChild(el("div",null,"Internal name: "+it.hover.internal));
  if(it.hover.also&&it.hover.also.length) tip.appendChild(el("div",null,"also: "+it.hover.also.join(", ")));
  [it.hover.file,it.hover.unit_file].forEach(function(f){ if(f){var c=el("div"); c.appendChild(el("code",null,f)); tip.appendChild(c);} });
  tip.style.display="block"; tip.style.left=Math.min(window.innerWidth-420,ev.clientX+14)+"px"; tip.style.top=(ev.clientY+14)+"px"; }
function item(u){ if(!V||!u) return null; for(var i=0;i<V.tabs.length;i++){var its=V.tabs[i].items;for(var j=0;j<its.length;j++){ if(its[j].unit===u) return its[j]; var a=its[j].also||[]; for(var k=0;k<a.length;k++) if(a[k].unit===u) return its[j]; }} return null; }
function lampOf(it){ if(it.kind==="tool") return "tool"; var h=it.health; return h==="ok"?"ok":(h==="bad"?"bad":(h==="warn"?"warn":"")); }
/* THE FLOW: one drawing for the box (labels, hovers, clicks) and the tab bar (tiny, no words). Columns left to right in the
   round-trip order, a box per station with its lamp colour, lines between them; the chosen station is lit and its path is bold. */
var COL={ok:"#4fd18b",warn:"#e9a63f",bad:"#dc5a4c","":"#5b6b7a",off:"#5b6b7a"}, RANK={bad:3,warn:2,ok:1,"":0,off:0};
function stInfo(){ var info={}; V.tabs.forEach(function(t){ t.items.forEach(function(it){ if(it.kind!=="service") return; var o=info[it.station]; if(!o) o=info[it.station]={health:"",item:it,n:0}; o.n++; if(RANK[it.health||""]>RANK[o.health]) o.health=it.health||""; }); });
  /* fault (d) 12-05: a station with no unit of its own wears its lamp_from, a lamp the server read, or is ABSENT */
  var L=V.lamps||{}; V.stations.forEach(function(st){ if(info[st.id]) return;
    if(st.lamp_from&&info[st.lamp_from]) info[st.id]={health:info[st.lamp_from].health,item:{hover:{}},n:0};
    else if(L[st.id]) info[st.id]={health:L[st.id],item:{hover:{}},n:0};
    else info[st.id]={health:"",item:{hover:{}},n:0,absent:true}; });
  return info; }
function stOf(u){ if(!u) return null; if(u.indexOf("st:")===0) return u.slice(3); var it=item(u); return it?it.station:null; }
function pathSet(id){ var up={},down={},E=V.edges||[]; (function w(x,seen,dir){ E.forEach(function(e){ if(dir==="up"&&e[1]===x&&!seen[e[0]]){seen[e[0]]=1;w(e[0],seen,dir);} if(dir==="down"&&e[0]===x&&!seen[e[1]]){seen[e[1]]=1;w(e[1],seen,dir);} }); })(id,up,"up"); (function w(x,seen,dir){ E.forEach(function(e){ if(e[0]===x&&!seen[e[1]]){seen[e[1]]=1;w(e[1],seen,dir);} }); })(id,down,"down"); var all={}; all[id]=1; Object.keys(up).forEach(function(k){all[k]=1;}); Object.keys(down).forEach(function(k){all[k]=1;}); return all; }
function flow(opt){ /* opt: {mini:bool, lit:stationId|null, onclick:fn(stationId)} */
  var mini=!!opt.mini, info=stInfo(), cols=V.columns||[], W=mini?15:150, BW=mini?10:124, BH=mini?6:38, GY=mini?8:54, X0=mini?3:8, Y0=mini?3:30;
  var pos={}, nrow={}; cols.forEach(function(c,ci){ nrow[c.id]=0; });
  V.stations.forEach(function(st){ if(!st.col||!(st.col in nrow)) return; var ci=cols.map(function(c){return c.id;}).indexOf(st.col); pos[st.id]=[X0+ci*W,Y0+nrow[st.col]*GY]; nrow[st.col]++; });
  var maxr=Math.max.apply(null,Object.keys(nrow).map(function(k){return nrow[k];}).concat([1]));
  var sup=V.stations.filter(function(s){return !s.col&&s.path==="support"&&s.tab!=="other";}); var supY=Y0+maxr*GY+(mini?2:22);
  sup.forEach(function(st,i){ pos[st.id]=[X0+i*(mini?13:W),supY]; });
  var wd=Math.max(X0*2+cols.length*W, X0*2+sup.length*(mini?13:W*1.5)), ht=supY+BH+(mini?3:16);
  var s=document.createElementNS(NS,"svg"); s.setAttribute("width",wd-(mini?0:20)); s.setAttribute("height",ht); s.setAttribute("viewBox","0 0 "+wd+" "+ht); if(mini){s.setAttribute("id","v2mini"); s.setAttribute("aria-label","where it sits in the flow");} else { s.setAttribute("id","v2diagram"); s.removeAttribute("width"); s.removeAttribute("height"); s.style.cssText="width:100%;height:auto;max-width:"+Math.round(wd*2.2)+"px"; }
  var on=opt.lit?pathSet(opt.lit):null;
  if(!mini){ cols.forEach(function(c,ci){ var r=document.createElementNS(NS,"rect"); r.setAttribute("x",X0+ci*W-7); r.setAttribute("y",2); r.setAttribute("width",BW+14); r.setAttribute("height",Y0+maxr*GY-GY+BH+14); r.setAttribute("rx",12); r.setAttribute("fill","rgba(255,255,255,.03)"); r.setAttribute("data-panel",c.id); s.appendChild(r); });
    if(sup.length){ var r2=document.createElementNS(NS,"rect"); r2.setAttribute("x",X0-7); r2.setAttribute("y",supY-20); r2.setAttribute("width",sup.length*W*1.5-W*.5+14); r2.setAttribute("height",BH+28); r2.setAttribute("rx",12); r2.setAttribute("fill","rgba(255,255,255,.03)"); s.appendChild(r2); var t2=document.createElementNS(NS,"text"); t2.setAttribute("x",X0); t2.setAttribute("y",supY-7); t2.setAttribute("fill","#7f90a0"); t2.setAttribute("font-size","10"); t2.setAttribute("letter-spacing",".06em"); t2.textContent="HOUSEKEEPING"; s.appendChild(t2); } }
  if(!mini) cols.forEach(function(c,ci){ var t=document.createElementNS(NS,"text"); t.setAttribute("x",X0+ci*W); t.setAttribute("y",16); t.setAttribute("fill","#7f90a0"); t.setAttribute("font-size","11"); t.setAttribute("letter-spacing",".06em"); t.textContent=c.title.toUpperCase(); s.appendChild(t); });
  var defs=document.createElementNS(NS,"defs"); defs.innerHTML='<marker id="a'+(mini?"m":"b")+'" viewBox="0 0 6 6" refX="5" refY="3" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0L6 3L0 6z" fill="#7f90a0"/></marker>'; if(!mini) s.appendChild(defs);
  (V.edges||[]).forEach(function(e){ var a=pos[e[0]],b=pos[e[1]]; if(!a||!b) return; var same=a[0]===b[0], far=same&&Math.abs(b[1]-a[1])>GY*1.5, d;
    if(far){ var ya=a[1]+BH/2,yb=b[1]+BH/2,xr=a[0]+BW,o=mini?5:26; d="M"+xr+" "+ya+"C"+(xr+o)+" "+ya+" "+(xr+o)+" "+yb+" "+xr+" "+yb; }
    else if(same){ var down=b[1]>a[1]; d="M"+(a[0]+BW/2)+" "+(down?a[1]+BH:a[1])+"L"+(b[0]+BW/2)+" "+(down?b[1]:b[1]+BH); }
    else { var x1=a[0]+BW,y1=a[1]+BH/2,x2=b[0],y2=b[1]+BH/2,mx=(x1+x2)/2; d="M"+x1+" "+y1+"C"+mx+" "+y1+" "+mx+" "+y2+" "+x2+" "+y2; }
    var p=document.createElementNS(NS,"path"); p.setAttribute("d",d); p.setAttribute("fill","none");
    var hot=on&&on[e[0]]&&on[e[1]]; p.setAttribute("stroke",hot?"#e8ecf0":"#33404c"); p.setAttribute("stroke-width",hot?(mini?1.2:2):(mini?.6:1)); if(!mini) p.setAttribute("marker-end","url(#ab)"); s.appendChild(p); });
  V.stations.forEach(function(st){ var q=pos[st.id]; if(!q) return; var inf=info[st.id], h=inf?inf.health:"", lit=opt.lit===st.id, dim=on&&!on[st.id];
    var g=document.createElementNS(NS,"g"); g.setAttribute("data-st",st.id); g.setAttribute("opacity",dim?".45":"1"); if(opt.onclick) g.style.cursor="pointer";
    var r=document.createElementNS(NS,"rect"); r.setAttribute("x",q[0]); r.setAttribute("y",q[1]); r.setAttribute("width",BW); r.setAttribute("height",BH); r.setAttribute("rx",mini?1.5:8); r.setAttribute("fill",lit?"#33506b":(mini?COL[h]:"#1b222a")); r.setAttribute("stroke",lit?"#fff":COL[h]); r.setAttribute("stroke-width",lit?(mini?1.2:2.2):(mini?.6:1.3)); r.setAttribute("data-lit",lit?"1":"0"); if(inf&&inf.absent){ r.setAttribute("stroke-dasharray",mini?"1 1":"4 3"); g.setAttribute("opacity",".5"); } g.appendChild(r);
    if(!mini){ var d=document.createElementNS(NS,"circle"); d.setAttribute("cx",q[0]+12); d.setAttribute("cy",q[1]+BH/2); d.setAttribute("r",4); d.setAttribute("fill",COL[h]); g.appendChild(d);
      var t=document.createElementNS(NS,"text"); t.setAttribute("x",q[0]+24); t.setAttribute("y",q[1]+BH/2+4); t.setAttribute("fill","#e8ecf0"); t.setAttribute("font-size","12"); t.textContent=st.title; g.appendChild(t); }
    var ti=document.createElementNS(NS,"title"); ti.textContent=st.full+((inf&&inf.absent)?" (not in this kit)":"")+" - "+st.sentence+((inf&&inf.item.hover.file)?"\n"+inf.item.hover.file:(st.file?"\n"+st.file:"")); g.appendChild(ti);
    if(opt.onclick) g.addEventListener("click",function(){ opt.onclick(st.id); }); s.appendChild(g); });
  return s; }
function litStation(){ return stOf(hov)||stOf(sel); }
/* TYPE SIZE (scales with the window, an A- / A+ key remembered) and THE DOCK (a wide window: the box sits at the right) */
function ls(k,d){ try{ var v=localStorage.getItem(k); return v==null?d:v; }catch(e){ return d; } }
function lset(k,v){ try{ localStorage.setItem(k,String(v)); }catch(e){} }
function applySize(){ var base=Math.max(13,Math.min(17,Math.round(12+window.innerWidth/860))), d=parseInt(ls("v2fs","0"),10)||0; document.documentElement.style.setProperty("--v2px",Math.max(11,Math.min(22,base+d))); }
function two(){ return !!(V&&V.layout&&V.layout.two_columns); }
function wideNow(){ return window.innerWidth>=1100&&!!$("v2dock"); }
function dockW(){ var w=parseInt(ls("v2dockw","0"),10); if(!w) w=Math.round(window.innerWidth*0.4); return Math.max(320,Math.min(Math.round(window.innerWidth*0.7),w)); }
function shown(){ var d=box.style.display; return d==="block"||d==="flex"; }
/* 12-05: the docked box ends inside the window: its height is what is left below its own top (the dock is sticky) */
function fitDock(){ var dock=$("v2dock"); if(!dock||!box.classList.contains("docked")) return; var t=Math.max(dock.getBoundingClientRect().top,9.6); box.style.height=Math.max(200,Math.floor(innerHeight-t-10))+"px"; }
window.addEventListener("scroll",fitDock,{passive:true});
function applyDock(){ var dock=$("v2dock"); if(!dock) return;
  if(host==="page"&&shown()&&wideNow()){ dock.style.display="block"; dock.style.width=two()?"":dockW()+"px"; if(box.parentNode!==dock) dock.appendChild(box); box.classList.add("docked"); box.style.cssText="display:flex"; fitDock(); }
  else if(host==="page"){ var was=box.classList.contains("docked"); if(box.parentNode===dock) document.body.appendChild(box); box.classList.remove("docked"); if(was) box.style.cssText=shown()?"display:block":"display:none"; dock.style.display="none"; if(atHome){ box.style.display="none"; boxUnit=null; atHome=false; } }
  else dock.style.display="none"; }
window.addEventListener("resize",function(){ applySize(); applyDock(); homeBox(); });
/* the tab bar */
var LEGEND="green = running and answering · amber = needs a look or has restarted · red = asks for a hand · grey = not running or unknown · hollow = a tool, no lamp";
var legendOpen=false;   /* b28 E4: the key had a hover only; a tap (touch, or no hover) shows the same words under the bar */
function render(){
  var root=$("v2root"); if(!root||!V) return; root.textContent="";
  var bar=el("div"); bar.id="v2tabs"; bar.setAttribute("role","tablist");
  V.tabs.forEach(function(t){ if(t.state==="empty") return; var b=el("button","v2tab"); b.type="button"; b.appendChild(icon(t.icon)); b.appendChild(document.createTextNode(t.title)); b.setAttribute("role","tab"); b.setAttribute("data-tab",t.id); b.setAttribute("aria-selected",t.id===tab?"true":"false"); b.title=t.sentence; b.onclick=function(){tab=t.id;render();}; bar.appendChild(b);});
  var sb=el("button","v2tab"); sb.type="button"; sb.appendChild(icon("gear")); sb.setAttribute("role","tab"); sb.setAttribute("data-tab","settings"); sb.title="Settings: ears and mouth, who and what was refused, the graphics card, the power keys and the old unit list"; sb.setAttribute("aria-selected",tab==="settings"?"true":"false"); sb.onclick=function(){tab="settings";render();}; bar.appendChild(sb);
  var lg=ibtn("info",LEGEND,function(){ legendOpen=!legendOpen; render(); }); lg.setAttribute("data-legend","1"); lg.setAttribute("aria-pressed",String(legendOpen)); bar.appendChild(lg);
  var am=el("button","v2ib v2sz","A\u2212"); am.type="button"; am.title="smaller type"; am.setAttribute("data-size","-"); am.onclick=function(){ lset("v2fs",(parseInt(ls("v2fs","0"),10)||0)-1); applySize(); }; var ap=el("button","v2ib v2sz","A+"); ap.type="button"; ap.title="bigger type"; ap.setAttribute("data-size","+"); ap.onclick=function(){ lset("v2fs",(parseInt(ls("v2fs","0"),10)||0)+1); applySize(); }; bar.appendChild(am); bar.appendChild(ap);
  var mm=flow({mini:true,lit:litStation(),onclick:function(id){ var inf=stInfo()[id]; openBox((inf&&inf.item.unit)?inf.item.unit:"st:"+id,"diagram"); }}); if(two()) miniHome(mm); else bar.appendChild(mm); root.appendChild(bar);
  if(legendOpen){ var ln=el("div","v2note",LEGEND); ln.setAttribute("data-legend-note","1"); root.appendChild(ln); }
  var S=$("v2settings"); if(S) S.hidden=tab!=="settings";
  document.body.classList.toggle("v2set",tab==="settings"&&two()&&!(V.layout&&V.layout.settings_on_top===false)); applyDock();   /* part W: Settings on the first screen (two-column look) */
  if(tab==="settings") return;
  var T=V.tabs.filter(function(t){return t.id===tab;})[0]; if(!T){tab="core";return render();}
  var note=el("div","v2note",T.state==="ok"?T.sentence:(T.state==="hidden"?"hidden (Show Krew is off)":"not loaded")); note.setAttribute("data-state",T.state); root.appendChild(note);
  if(T.pack&&T.pack.line){ var pk=el("div","v2note",T.pack.line); pk.setAttribute("data-pack-state",T.pack.state); root.appendChild(pk); }
  (T.plugins||[]).forEach(function(g){ var pr=el("div","v2note",g.line); pr.setAttribute("data-plugin",g.id); root.appendChild(pr); });
  if(T.page){ var pg=el("a","v2tab","Open the "+(T.title||"Render")+" page"); pg.href=T.page; pg.target="_blank"; pg.rel="noopener"; pg.title=T.sentence||""; pg.style.textDecoration="none"; pg.setAttribute("data-page",T.id); root.appendChild(pg); }
  packDownloads(root,T);
  brainFollow(root,T);
  if(T.depends&&T.depends.length){var dd=el("div"); T.depends.forEach(function(d){var s=el("span","v2dep"+(d.shared?" shared":""),d.title+(d.shared?" · shared":"")); s.title=d.full+(d.shared?" - one of the core services this tab surfs on":""); dd.appendChild(s);}); root.appendChild(dd);}
  var main=T.items.filter(function(i){return !i.more;}), more=T.items.filter(function(i){return i.more;});
  if(T.id==="core"){ var grid=el("div","v2grid"+(two()?" v2two":"")); grid.id="v2grid"; var secs=(V.columns||[]).concat([{id:"keep",title:"Housekeeping"}]), made={}, order=[];
    secs.forEach(function(c){ var its=main.filter(function(i){return i.col===c.id;}); if(!its.length) return; var sec=el("section","v2sec"); sec.setAttribute("data-sec",c.id); var h3=el("h3",null,c.title); sec.appendChild(h3); its.forEach(function(it){ addRow(sec,it); }); made[c.id]=sec; order.push(c.id); });
    var rest=main.filter(function(i){return !i.col;}); if(rest.length){ var sec2=el("section","v2sec"); sec2.setAttribute("data-sec","other"); sec2.appendChild(el("h3",null,"Other")); rest.forEach(function(it){ addRow(sec2,it); }); made.other=sec2; order.push("other"); }
    if(two()) twoCols(grid,made,order); else order.forEach(function(id){ grid.appendChild(made[id]); });
    root.appendChild(grid); }
  else main.forEach(function(it){ addRow(root,it); });
  moreFold(root,more,tab,addRow);
}
/* b28 E4: the page is redrawn every 5 s; a fold the person opened stays open (its state is kept per tab), and a poll whose answer
   is the same as the last one draws nothing (sameAsLast), so a control is never rebuilt under a hand for no reason. */
var openFolds={};
function moreFold(root,more,key,addRow){
  if(!more.length) return;
  var mf=el("div","v2more"); mf.appendChild(icon("more")); mf.appendChild(document.createTextNode("more ("+more.length+")")); mf.setAttribute("data-fold","more");
  var mb=el("div"); mb.hidden=!openFolds[key]; mf.onclick=function(){ mb.hidden=!mb.hidden; openFolds[key]=!mb.hidden; };
  root.appendChild(mf); root.appendChild(mb); more.forEach(function(it){ addRow(mb,it); });
}
var lastSig="", lastTab=null;
function sameAsLast(d){ var s=JSON.stringify(d), same=(s===lastSig&&tab===lastTab); lastSig=s; lastTab=tab; return same; }
/* Download Crissa Tools or Krew from the public repo. The button is on the tab even when that pack is not loaded. */
var dlState={};
function packDownloads(root,T){
  var list=T.downloads||[]; if(!list.length) return;
  var bar=el("div");
  list.forEach(function(d){
    var st=dlState[d.id]||(dlState[d.id]={busy:false,text:d.pinned===false?(d.reason||""):""});
    var b=el("button","v2tab v2dl","Download "+d.title); b.type="button"; b.title=(d.sentence||d.repo)+(d.source?" From: "+d.source:""); b.setAttribute("data-download",d.id);
    b.disabled=!!st.busy;
    var line=el("div","v2dline",st.text||""); line.setAttribute("data-download-line",d.id);
    b.onclick=function(){
      if(st.busy) return;
      st.busy=true; st.text="Asking "+d.repo+"…";
      b.disabled=true; line.textContent=st.text;
      fetch("/v1/pack-download",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:d.id})}).then(function(r){return r.json();}).then(function(o){
        st.text=(o&&(o.line||o.error||o.note))||"done"; st.busy=false;
        var curB=document.querySelector('[data-download="'+d.id+'"]'), curL=document.querySelector('[data-download-line="'+d.id+'"]');
        if(curL) curL.textContent=st.text; if(curB) curB.disabled=false;
      }).catch(function(e){
        st.text=String(e&&e.message||e); st.busy=false;
        var curB=document.querySelector('[data-download="'+d.id+'"]'), curL=document.querySelector('[data-download-line="'+d.id+'"]');
        if(curL) curL.textContent=st.text; if(curB) curB.disabled=false;
      });
    };
    bar.appendChild(b); bar.appendChild(line);
    if(d.source){ var fr=el("div","v2dline"); fr.setAttribute("data-source",d.id); fr.appendChild(document.createTextNode("From: "));   /* CRISSA_PULL_SOURCE_LINE */
      var fa=el("a",null,d.source); fa.href=d.source; fa.target="_blank"; fa.rel="noopener"; fr.appendChild(fa); bar.appendChild(fr); }
  });
  root.appendChild(bar);
}
/* Core names the Ops and Crew loads. A pack's tab says which it uses. Crissa's toolkit shows neither. */
var krewNoted=false;
/* C6: what the card allows for a pack with its own brain: the decision's sentence, a Start key (the pack's button: it decides,
   starts the brain only when there is room, and starts the board) and Check again (asks again, starts nothing). No chooser. */
function packDecision(root,d){
  if(!d||!d.take) return;
  var box=el("div","v2note"); box.setAttribute("data-pack-decision",d.take); box.setAttribute("data-pack-id",d.id||"");
  var say=el("span",null,d.why||""); box.appendChild(say);
  function post(url,done){
    return fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:d.id})})
      .then(function(r){return r.json();}).then(done).catch(function(e){ say.textContent=String(e&&e.message||e); });
  }
  var go=el("button","v2tab v2dl","Start "+(d.name||"the pack")); go.type="button"; go.setAttribute("data-pack-press",d.id||"");
  go.title="Starts the pack. It uses its own brain when there is room on the card, else the brain already running.";
  go.onclick=function(){ go.disabled=true; say.textContent="…"; post("/v1/pack-press",function(o){ say.textContent=(o&&(o.line||o.error))||"done"; go.disabled=false; }); };
  var again=el("button","v2tab v2dl","Check again"); again.type="button"; again.setAttribute("data-pack-check",d.id||"");
  again.title="Asks the card again. Starts nothing.";
  again.onclick=function(){ post("/v1/pack-check",function(o){ say.textContent=(o&&(o.why||o.error))||""; }); };
  box.appendChild(document.createTextNode(" ")); box.appendChild(go); box.appendChild(again); root.appendChild(box);
}
function brainName(s){ return s==="ops"?"Ops":(s==="crew"?"Crew":s); }
function brainRole(s){ var r=(V&&V.brain_roles)||{}; return r[s]||""; }
function brainChip(service, hover, text){
  var s=el("span","v2dep", text||brainName(service));
  s.title=hover||brainRole(service)||text||"";
  s.setAttribute("data-brain-name",service);
  if(service==="ops"||service==="crew"){
    s.style.cursor="pointer";
    s.onclick=function(){
      if(typeof document==="undefined"||!document.querySelector) return;
      var btn=document.querySelector('[data-lane-btn="'+service+'"]');
      if(btn){ try{ btn.click(); }catch(e){} }
      else if(service==="crew"){
        var kt=document.querySelector('[data-tab="krew"]');
        if(kt){ try{ kt.click(); }catch(e){} }
        var kh=document.getElementById("krewModels");
        if(kh&&kh.scrollIntoView){ try{ kh.scrollIntoView({behavior:"smooth",block:"nearest"}); }catch(e){} }
        return;
      }
      var host=document.getElementById("brainLanes")||document.getElementById("brainCard");
      if(host&&host.scrollIntoView){ try{ host.scrollIntoView({behavior:"smooth",block:"nearest"}); }catch(e){} }
    };
  }
  return s;
}
function krewPopup(text){
  if(krewNoted||!text) return;
  krewNoted=true;
  /* a note in front of the page, never a curtain over it: the tabs and rows under it stay clickable, a press anywhere else or Esc closes it */
  var dim=el("div"); dim.setAttribute("data-brain-popup","1");
  dim.style.cssText="position:fixed;left:0;right:0;bottom:0;z-index:90;display:flex;justify-content:center;pointer-events:none";
  var card=el("div","v2note"); card.style.cssText="pointer-events:auto;max-width:28rem;margin:16px;padding:16px;background:#151c24;border:1px solid #2c3640;border-radius:10px;color:#e8ecf0;box-shadow:0 12px 32px rgba(0,0,0,.6)";
  card.appendChild(document.createTextNode(text));
  function shut(){ document.removeEventListener("pointerdown",away,true); document.removeEventListener("keydown",esc,true); if(dim.parentNode) dim.parentNode.removeChild(dim); }
  function away(e){ if(!card.contains(e.target)) shut(); }
  function esc(e){ if(e.key==="Escape") shut(); }
  var go=el("button","v2tab","OK"); go.type="button"; go.setAttribute("data-brain-popup","ok");
  go.onclick=shut;
  card.appendChild(document.createElement("br")); card.appendChild(go);
  dim.appendChild(card); document.body.appendChild(dim);
  setTimeout(function(){ document.addEventListener("pointerdown",away,true); document.addEventListener("keydown",esc,true); },0);
}
function brainFollow(root,T){
  if(T.assign&&T.assign.length){
    var a=el("div","v2note");
    a.setAttribute("data-brain-assign", T.assign.map(function(x){return x.service;}).join(" "));
    T.assign.forEach(function(x,i){
      if(i) a.appendChild(document.createTextNode(i===T.assign.length-1?" and ":", "));
      a.appendChild(brainChip(x.service, x.hover));
    });
    a.appendChild(document.createTextNode(T.assign.length===1?" gets its model on this page. The port stays with the service.":" get their model on this page. The port stays with the service."));
    root.appendChild(a);
  }
  var b=T.brain; if(!b) return;
  if(b.ride==="ops"){
    var ride=el("div","v2note");
    ride.setAttribute("data-brain-ride","ops");
    ride.appendChild(document.createTextNode(b.line||"Uses Ops, the same connection as Crissa."));
    root.appendChild(ride); return;
  }
  if(b.follow==="crew"){
    var fl=el("div","v2note");
    fl.setAttribute("data-brain-follow","crew");
    fl.setAttribute("data-brain-using", b.using||"crissa");
    if(b.state){
      /* the words are computed from what answers (lib/crissa_brain_state.py), never fixed */
      fl.setAttribute("data-brain-state", b.state);
      fl.setAttribute("data-brain-primary", b.primary||"");
      fl.setAttribute("data-brain-backup", b.backup||"");
      if(b.state==="crew_chain" && b.primary && b.backup){
        fl.appendChild(document.createTextNode("Primary "));
        fl.appendChild(brainChip(b.primary));
        fl.appendChild(document.createTextNode(", backup "));
        fl.appendChild(brainChip(b.backup));
        fl.appendChild(document.createTextNode("."));
      } else {
        fl.appendChild(document.createTextNode(b.line||""));
      }
      root.appendChild(fl);
      packDecision(root,b.decision);
      if(b.popup) krewPopup(b.popup);
      return;
    }
    var rest=b.line||"";
    if(b.using==="crew" && b.primary){
      fl.setAttribute("data-brain-primary", b.primary);
      fl.setAttribute("data-brain-backup", b.backup||"");
      fl.appendChild(document.createTextNode("Primary "));
      fl.appendChild(brainChip(b.primary));
      if(b.model) fl.appendChild(document.createTextNode(" ("+b.model+")"));
      fl.appendChild(document.createTextNode(", backup "));
      fl.appendChild(brainChip(b.backup));
      fl.appendChild(document.createTextNode(". "));
      rest=rest.replace(/^Primary\s+\S+(?:\s*\([^)]*\))?,\s*backup\s+\S+\.\s*/i, "");
    }
    fl.appendChild(document.createTextNode(rest));
    root.appendChild(fl);
    packDecision(root,b.decision);
    if(b.popup) krewPopup(b.popup);
    return;
  }
  if(!b.service) return;
  var line=el("div","v2note");
  line.setAttribute("data-brain-service", b.service);
  line.setAttribute("data-brain-fallback", b.fallback||"");
  line.appendChild(document.createTextNode("Follows "));
  line.appendChild(brainChip(b.service));
  line.appendChild(document.createTextNode(", or "));
  line.appendChild(brainChip(b.fallback));
  line.appendChild(document.createTextNode(". The model is the one assigned on the home page."));
  root.appendChild(line);
}
/* 12-05 two fixed columns: the config's groups keep the order (left: hear, know who, think, housekeeping; right: speak,
   draw, show); a box no group names goes last in the left column, so nothing is ever dropped. V.layout.labels brings
   the group headings and frames back. */
function twoCols(grid,made,order){ var used={}, cols={};
  [1,2].forEach(function(n){ var c=el("div","v2col"); c.setAttribute("data-col",n); cols[n]=c; grid.appendChild(c); });
  (V.layout.groups||[]).forEach(function(g){ var have=(g.boxes||[]).filter(function(b){ return made[b]&&!used[b]; }); if(!have.length) return;
    var gd=el("div","v2grp"+(V.layout.labels?" lab":"")); gd.setAttribute("data-grp",g.id);
    if(V.layout.labels){ gd.appendChild(el("h2",null,g.title)); if(have.length===1){ var h=made[have[0]].querySelector("h3"); if(h) h.hidden=true; } }
    have.forEach(function(b){ used[b]=1; gd.appendChild(made[b]); }); (cols[g.col]||cols[1]).appendChild(gd); });
  order.forEach(function(id){ if(!used[id]) cols[1].appendChild(made[id]); }); }
/* the small flow sits in the title row, beside the free-room line; the newest copy replaces the old */
function miniHome(mm){ var h=document.querySelector(".panel.deck header.crown")||document.querySelector("header.crown"); if(!h){ var b=$("v2tabs"); if(b) b.appendChild(mm); return; } var old=h.querySelector("#v2mini"); if(old) old.remove(); h.appendChild(mm); }
/* nothing open on a wide window = the home view: the bridge's Diagram (the config's layout.home) */
var atHome=false; var userClosed=false;   /* userClosed: the person pressed the box's X; nothing re-opens a box by itself until a press opens one */   /* the home view was opened by itself: on a narrow window it goes away rather than float over the list */
function homeBox(){ if(userClosed||!two()||host!=="page"||!wideNow()||shown()||!V.layout.home||!V.layout.home.station) return; var h=V.layout.home, inf=stInfo()[h.station]; openBox((inf&&inf.item&&inf.item.unit)?inf.item.unit:"st:"+h.station,h.view||"diagram"); atHome=true; }
function addRow(root,it){ var r=el("div","v2row"+(sel===(it.unit||("tool:"+it.station))?" sel":"")+(it.dark?" dark":"")); r.setAttribute("data-unit",it.unit||("tool:"+it.station)); r.setAttribute("data-kind",it.kind);
  r.appendChild(el("span","v2lamp "+lampOf(it))); r.appendChild(icon(it.icon,18)); r.appendChild(el("span","v2nm",it.shown||it.short));
  if(it.shared&&it.shared.length) r.appendChild(el("span","v2sh","shared"));
  if(it.kind==="service"){ r.appendChild(ibtn("more","logs, script, restart, diagram",function(e){e.stopPropagation();sel=it.unit;openBox(it.unit,"logs");},"v2go")); }
  else if(it.kind==="tool"){ r.appendChild(ibtn("more","what it is, its calls in the log, the service it runs in",function(e){e.stopPropagation();sel="tool:"+it.station;openTool(it);render();},"v2go")); }
  r.onmouseenter=function(e){hov=it.unit||null;showTip(it,e);}; r.onmousemove=function(e){showTip(it,e);}; r.onmouseleave=function(){hov=null;tip.style.display="none";};
  /* a plain left click opens the box in the page at once; a right-click does the same */
  r.onclick=function(){ sel=it.unit||("tool:"+it.station); if(it.kind==="service"){ openBox(it.unit,"logs"); } else if(it.kind==="tool"){ openTool(it); } render(); };
  r.oncontextmenu=function(e){ if(it.kind==="tool"){ e.preventDefault(); sel="tool:"+it.station; openTool(it); return; } if(it.kind!=="service") return; e.preventDefault(); sel=it.unit; openBox(it.unit,"logs"); };
  root.appendChild(r);
  if(it.station==="knowledge"&&(it.knowledge_actions||it.knowledge_status)){ addKnowledgeControls(root,it.knowledge_status||{}); } }
function addKnowledgeControls(root,ks){
  var wrap=el("div","v2knwrap"); wrap.setAttribute("data-kn-controls","1");
  var badgeText="";
  if(ks.busy) badgeText="Refreshing\u2026";
  else if(ks.newer_tag) badgeText="Newer docs: "+ks.newer_tag;
  else if(ks.stale_release||ks.stale_release_skipped) badgeText="Release docs pending";
  else if(ks.models_changed) badgeText="Models changed";
  else if(ks.stale) badgeText="Docs stale";
  if(badgeText){ var b=el("span","v2knbadge"+(ks.busy?" busy":""),badgeText); b.setAttribute("data-kn-badge","1"); wrap.appendChild(b); }
  var note=el("span","v2knnote",""); note.setAttribute("data-kn-note","1");
  function trigger(mode,btn){
    btn.disabled=true; note.textContent=mode==="pull"?"Pulling docs\u2026":"Refreshing docs DB\u2026";
    fetch("/v1/knowledge/refresh",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({mode:mode})})
      .then(function(resp){ return resp.json().then(function(o){ return {status:resp.status,data:o}; }); })
      .then(function(res){
        var o=res.data||{};
        if(res.status===409||o.busy) note.textContent="Refresh already running.";
        else if(res.status>=400||o.ok===false) note.textContent=(o.error||("Failed ("+res.status+")"));
        else note.textContent=mode==="pull"?"Docs pull started.":"Docs refresh started.";
        btn.disabled=false;
      }).catch(function(e){ note.textContent="Could not reach panel: "+(e&&e.message||e); btn.disabled=false; });
  }
  var rb=el("button","v2knbtn","Refresh docs DB"); rb.type="button"; rb.setAttribute("data-kn-action","refresh");
  rb.title="Re-index local kit docs and active model READMEs now.";
  rb.onclick=function(e){ e.stopPropagation(); trigger("refresh",rb); };
  wrap.appendChild(rb);
  if(ks.newer_tag||ks.stale_release||ks.stale_release_skipped||ks.stale){
    var pb=el("button","v2knbtn","Pull & update docs"); pb.type="button"; pb.setAttribute("data-kn-action","pull");
    pb.title="Check release docs and re-index kit and active model READMEs now.";
    pb.onclick=function(e){ e.stopPropagation(); trigger("pull",pb); };
    wrap.appendChild(pb);
  }
  wrap.appendChild(note);
  root.appendChild(wrap);
}
/* THE BOX: in the page by default */
var box=el("div"); box.id="v2box"; document.body.appendChild(box);
(function(){var dx=0,dy=0,drag=false; box.addEventListener("mousedown",function(e){ if(host==="page"&&!box.classList.contains("docked")&&e.target.closest&&e.target.closest("header")&&!e.target.closest("button")){drag=true;var r=box.getBoundingClientRect();dx=e.clientX-r.left;dy=e.clientY-r.top;e.preventDefault();}});
 window.addEventListener("mousemove",function(e){ if(!drag) return; box.style.left=Math.max(0,Math.min(window.innerWidth-60,e.clientX-dx))+"px"; box.style.top=Math.max(0,Math.min(window.innerHeight-40,e.clientY-dy))+"px"; box.style.right="auto";});
 window.addEventListener("mouseup",function(){drag=false;});})();
function j(url,opt){return fetch(url,Object.assign({cache:"no-store"},opt||{})).then(function(r){ if(!r.ok) throw new Error(url.split("?")[0]+" answered "+r.status); return r.json(); });}
var OUTCSS=":root{color-scheme:dark}body{margin:0;background:#12171c}";
function toOutside(w){ outWin=w; var d=w.document; var st=d.createElement("style"); st.textContent=OUTCSS+css.textContent; d.head.appendChild(st); d.title="Control Panel"; d.body.appendChild(box); box.classList.add("outside"); box.style.cssText="display:block"; }
function backInPage(){ if(host!=="page"){ box.classList.remove("outside"); document.body.appendChild(box); host="page"; box.style.cssText=""; } outWin=null; }
function reDock(){ box.style.display="block"; applyDock(); }
function popOut(){
  if(host!=="page"){ var w0=outWin; backInPage(); reDock(); try{ if(w0&&!w0.closed) w0.close(); }catch(e){} paintBox(); return; }
  function done(w,kind){ host=kind; box.classList.remove("docked"); toOutside(w); applyDock(); boxMsg=""; paintBox(); }
  function fail(why){ boxMsg="pop out refused ("+why+"): the box stays in the page"; paintBox(); }
  function tryPopup(why){ var w=null; try{ w=window.open("","v2box","popup=yes,width=640,height=560"); }catch(e){} if(w&&!w.closed) done(w,"popup"); else fail(why||"pop-ups are blocked"); }
  if(window.documentPictureInPicture){ window.documentPictureInPicture.requestWindow({width:640,height:560}).then(function(w){ done(w,"pip"); w.addEventListener("pagehide",function(){ backInPage(); reDock(); paintBox(); }); }).catch(function(e){ tryPopup("picture-in-picture: "+(e&&e.name||"no")); }); }
  else tryPopup("");
}
function popOutOnly(){ if(host==="page") popOut(); }   /* the key that says Browser only opens the window; the header's key is the way back */
setInterval(function(){ if(host==="popup"&&outWin&&outWin.closed){ backInPage(); reDock(); paintBox(); } },1000);
var TOOLRE={web:"web_(read|search)",skills:"\\bskills?\\b",creative:"creative",todo:"\\btodo\\b",display:"display",read_source:"read_source",recall:"\\brecall\\b",remember:"\\bremember\\b"};
function openTool(it){ var h=null; V.tabs.forEach(function(t){ t.items.forEach(function(x){ if(x.kind==="service"&&x.unit&&(it.depends||[]).indexOf(x.station)>=0&&(!h||x.station==="bridge")) h=x; }); });
  if(!h){ /* no dead row (12-05): its service is not on this machine, so the box opens on the flow at that station and says so */
    var dep=(it.depends||[])[0]||it.station; openBox("st:"+dep,"diagram");
    boxMsg=it.short+" is one of the agent's tools"+(it.dark?" (switched off in this build)":"")+": "+((it.hover&&it.hover.sentence)||"")+" It runs inside "+dep+", which is not on this machine, so it has no log here.";
    paintBox(); return true; }
  openBox(h.unit,"logs");
  boxTool={unit:h.unit,name:it.short,re:new RegExp(TOOLRE[it.station]||it.station,"i")};
  boxMsg=it.short+" is one of the agent's tools"+(it.dark?" (switched off in this build)":"")+": "+((it.hover&&it.hover.sentence)||"")+" It runs inside "+h.short+((it.hover&&it.hover.file)?" ("+it.hover.file+")":"")+". Needs: "+(it.depends||[]).join(", ")+". The log shows only this tool\u2019s calls.";
  paintBox(); return true; }
function openBox(u,view){ userClosed=false; var keep=(shown()&&!atHome)?boxView:""; atHome=false; boxHome=u; boxUnit=u; boxView=keep||view||"logs"; boxMsg=""; boxTool=null; box.style.display="block"; applyDock(); paintBox(); }
function closePress(){ userClosed=true; closeBox(); }
function closeBox(){ var w=outWin; backInPage(); box.style.display="none"; boxUnit=null; seq++; applyDock(); try{ if(w&&!w.closed) w.close(); }catch(e){} if(!unloading) homeBox(); }
var unloading=false; function bye(){ unloading=true; closeBox(); } window.addEventListener("pagehide",bye); window.addEventListener("beforeunload",bye);
function paintBox(){
  if(!boxUnit) return; var my=++seq; box.textContent=""; box.classList.toggle("wide",boxView==="diagram");
  var prim=item(boxHome)||item(boxUnit), it=item(boxUnit)||prim, st0=stOf(boxUnit), S=V&&V.stations.filter(function(s){return s.id===st0;})[0];
  var name=(it&&it.hover.name)||(S&&S.full)||boxUnit;
  var h=el("header"); h.appendChild(el("b",null,name)); h.appendChild(el("span","v2note",boxUnit.indexOf("st:")===0?"":boxUnit)); h.appendChild(el("span","sp"));
  h.appendChild(ibtn(host==="page"?"popout":"back",host==="page"?"pop out to its own window":"back into the page",popOut)); h.appendChild(ibtn("close","close",closePress)); box.appendChild(h);
  if(boxMsg){ box.appendChild(el("div","v2line",boxMsg)); }
  if(prim&&prim.also&&prim.also.length){ var als=prim.also.filter(function(a){return a.unit.indexOf("build:")!==0;}).map(function(a){return a.unit;}); if(als.length){ var al=el("div","v2seg"); [prim.unit].concat(als).forEach(function(un){ var ab=el("button","v2v",un.replace(/^(crissa-|crissa-)/,"")); ab.type="button"; ab.setAttribute("data-also",un); ab.setAttribute("aria-selected",un===boxUnit?"true":"false"); ab.onclick=function(){boxUnit=un;paintBox();}; al.appendChild(ab);}); box.appendChild(al); } }
  var vb=el("div","v2seg"); [["logs","Logs"],["script","Script"],["restart","Restart"],["diagram","Diagram"]].filter(function(p){ return !(it&&it.brain_log)||p[0]==="logs"||(it.brain_inspect&&(p[0]==="script"||p[0]==="diagram")); }).forEach(function(p){ var b=el("button","v2v",p[1]); b.type="button"; b.setAttribute("data-view",p[0]); b.setAttribute("aria-selected",boxView===p[0]?"true":"false"); b.onclick=function(){boxView=p[0];paintBox();}; vb.appendChild(b);}); box.appendChild(vb);
  var body=el("div","v2body"); box.appendChild(body); var u=boxUnit.indexOf("st:")===0?"":boxUnit;
  var res=el("div","v2line"); res.id="v2result";
  function rbtn(){ var b=el("button","v2btn","Restart"); b.type="button"; b.setAttribute("data-v2","restart"); b.onclick=function(){restart(u,res);}; return b; }
  function err(pre,what,e){ pre.textContent="could not read "+what+": "+(e&&e.message||e); }
  if(boxView==="logs"){
    var a=el("div","v2acts"), st={lines:[],end:null,kind:"poll",paused:false,n:0};
    var lamp=el("span","v2live"); lamp.setAttribute("data-live","1"); lamp.appendChild(el("i")); var lt=el("span",null,"live"); lamp.appendChild(lt);
    function lampSet(cls,txt){ lamp.className="v2live"+(cls?" "+cls:""); lt.textContent=txt; }
    var pb=ibtn("pause","pause the live log",null); pb.setAttribute("data-v2","pause");
    pb.onclick=function(){ st.paused=!st.paused; pb.replaceChild(icon(st.paused?"play":"pause"),pb.firstChild); pb.title=st.paused?"resume the live log":"pause the live log"; if(st.paused) lampSet("paused","paused"); else { lampSet("","live"); tick(); } };
    a.appendChild(lamp); a.appendChild(pb); a.appendChild(ibtn("refresh","reload the log",function(){paintBox();}));
    if(boxTool&&boxTool.unit===u){ var fb=el("button","v2btn","only "+boxTool.name+" \u2715"); fb.type="button"; fb.setAttribute("data-v2","toolfilter"); fb.title="show every line of this log"; fb.onclick=function(){ boxTool=null; boxMsg=""; paintBox(); }; a.appendChild(fb); }
    var bl=!!(it&&it.brain_log);   /* the brain tile: no Restart (the server owns it) and no CLI (a terminal would skip the Office rule) */
    if(u){ if(!bl) a.appendChild(rbtn());
      var bb=el("button","v2btn"); bb.type="button"; bb.setAttribute("data-v2","browser"); bb.title="the live log in its own browser window, large type"; bb.appendChild(icon("globe",15)); bb.appendChild(document.createTextNode(" Browser")); bb.onclick=popOutOnly; a.appendChild(bb);
      var cb=el("button","v2btn"); cb.type="button"; cb.setAttribute("data-v2","cli"); cb.title="a terminal window on this desktop following the same log (or the command, copied, if none can open)"; cb.appendChild(icon("term",15)); cb.appendChild(document.createTextNode(" CLI")); cb.onclick=function(){ cliOpen(u,res); }; if(!bl) a.appendChild(cb); }
    body.appendChild(a); body.appendChild(res);
    var info=el("div","v2line","\u2026"); body.appendChild(info); var pre=el("pre",null,"\u2026"); pre.id="v2log"; body.appendChild(pre);
    function alive(){ return my===seq&&boxUnit&&shown(); }
    function keep(ls){ return (boxTool&&boxTool.unit===u)?(ls||[]).filter(function(x){return boxTool.re.test(x);}):(ls||[]); }
    function add(ls){ ls=keep(ls); if(!ls.length) return; if(!st.lines.length) pre.textContent=""; var bot=pre.scrollTop+pre.clientHeight>=pre.scrollHeight-24; st.lines=st.lines.concat(ls); if(st.lines.length>3000){ st.lines=st.lines.slice(-2000); pre.textContent=st.lines.join("\n"); } else pre.appendChild(document.createTextNode((pre.textContent?"\n":"")+ls.join("\n"))); if(bot) pre.scrollTop=pre.scrollHeight; }
    function tick(){ if(!alive()||st.paused) return; clearTimeout(st.t);
      var next=function(){ st.t=setTimeout(tick,1000); };
      if(st.kind==="file"){ j("/v1/log-follow?unit="+encodeURIComponent(u)+"&after="+st.end).then(function(d){ if(!alive()) return; if(d.reset){ pre.textContent=""; st.lines=[]; } add(d.lines); st.end=d.end; if(!st.paused) lampSet("","live"); next(); }).catch(function(e){ if(!alive()) return; lampSet("err","offline: "+(e&&e.message||e)); next(); }); }
      else { j("/v1/journal?unit="+encodeURIComponent(u)+"&lines=100").then(function(d){ if(!alive()) return; var nl=(d&&d.lines)||[], last=st.lines[st.lines.length-1], ix=last==null?-1:nl.lastIndexOf(last); add(ix>=0?nl.slice(ix+1):(st.lines.length?nl.filter(function(x){return st.lines.indexOf(x)<0;}):nl)); if(!st.paused) lampSet("","live"); next(); }).catch(function(e){ if(!alive()) return; lampSet("err","offline: "+(e&&e.message||e)); next(); }); } }
    if(!u) pre.textContent="Pick a service.";
    else j("/v1/journal?unit="+encodeURIComponent(u)+"&lines="+((boxTool&&boxTool.unit===u)?3000:300)).then(function(d){ if(my!==seq) return; if(d&&d.lines&&d.lines.length){ var kl=keep(d.lines), tf=boxTool&&boxTool.unit===u; pre.textContent=kl.length?kl.join("\n"):("No "+boxTool.name+" call in the last "+d.lines.length+" lines of this log. A new call appears here as it is made."); st.lines=kl.slice(); info.textContent=(d.file||(d.unit||"journal"))+" \u00b7 "+(tf?(kl.length+" "+boxTool.name+" lines of the last "+d.lines.length):("last "+d.lines.length+" lines"))+", following live, newest at the bottom"; pre.scrollTop=pre.scrollHeight; if(d.file&&typeof d.end==="number"){ st.kind="file"; st.end=d.end; } } else { pre.textContent=(d&&(d.error||d.note))||"Nothing recorded yet."; info.textContent=""; st.kind=(d&&typeof d.end==="number")?"file":"poll"; if(st.kind==="file") st.end=d.end; } st.t=setTimeout(tick,1000); }).catch(function(e){ err(pre,"/v1/journal",e); info.textContent=""; lampSet("err","offline"); });
  } else if(boxView==="script"){
    var a2=el("div","v2acts"); if(u&&!(it&&it.brain_log)) a2.appendChild(rbtn()); body.appendChild(a2); body.appendChild(res);
    var fh=el("div","v2fh","…"); fh.id="v2file"; body.appendChild(fh); var pr=el("pre",null,"…"); pr.id="v2script"; body.appendChild(pr);
    if(!u) pr.textContent="Pick a service.";
    else j("/v1/script?unit="+encodeURIComponent(u)).then(function(d){ if(my!==seq) return; var CAP=40000, t=(d&&d.text)||"", file=(d&&d.script)||"";
      fh.textContent=""; fh.appendChild(document.createTextNode(file?file.split("/").pop():"no script of this install's own")); if(file){ fh.appendChild(el("small",null,"  "+file)); }
      var out=""; if(d&&d.unit_file) out+="\u2500\u2500 unit file \u2500\u2500\n"+d.unit_file+"\n\n";
      if(t){ out+="\u2500\u2500 "+(file?file.split("/").pop():"script")+" \u2500\u2500\n"+t.slice(0,CAP); if(t.length>CAP) out+="\n\n\u2026 showing the first "+CAP+" of "+t.length+" characters; the rest is in the file above"; }
      else out+=((d&&(d.why||d.error))||"")+"\n"+((d&&d.exec)||[]).join(" ");
      pr.textContent=out; }).catch(function(e){ fh.textContent=""; err(pr,"/v1/script",e); });
  } else if(boxView==="restart"){
    body.appendChild(el("div","v2line","Restart asks first.")); var a3=el("div","v2acts"); if(u) a3.appendChild(rbtn()); body.appendChild(a3); body.appendChild(res);
  } else {
    var wrap=el("div","v2flow"); body.appendChild(wrap);
    if(!V) { wrap.textContent="the panel has not answered yet"; } else {
      wrap.appendChild(flow({mini:false,lit:stOf(boxUnit),onclick:function(id){ var inf=stInfo()[id]; boxUnit=(inf&&inf.item.unit)?inf.item.unit:"st:"+id; boxHome=boxUnit; paintBox(); }}));
    }
  }
}
function copyText(t){ function fb(){ try{ var ta=document.createElement("textarea"); ta.value=t; ta.style.position="fixed"; ta.style.opacity="0"; document.body.appendChild(ta); ta.select(); var ok=document.execCommand("copy"); ta.remove(); return ok; }catch(e){ return false; } }
  if(navigator.clipboard&&navigator.clipboard.writeText) return navigator.clipboard.writeText(t).then(function(){return true;},function(){return fb();}); return Promise.resolve(fb()); }
function cliOpen(u,res){
  function copyCmd(cmd,why){ copyText(cmd).then(function(ok){ res.textContent=(why?why+" ":"")+(ok?"Command copied: ":"Command: ")+cmd; }); }
  if(V&&V.cli&&V.cli.program){ res.textContent="opening a terminal\u2026";
    fetch("/v1/log-terminal",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({unit:u})}).then(function(r){return r.json();}).then(function(d){ if(d&&d.started) res.textContent="Terminal opened ("+(d.terminal||"")+"), following the same log."; else if(d&&d.command) copyCmd(d.command,(d.error||"")+" "); else res.textContent=(d&&(d.note||d.error))||"could not open a terminal"; }).catch(function(e){ res.textContent="the panel did not answer: "+(e&&e.message||e); }); }
  else j("/v1/log-command?unit="+encodeURIComponent(u)).then(function(d){ copyCmd(d.command,"No terminal program here."); }).catch(function(e){ res.textContent="could not build the command: "+(e&&e.message||e); }); }
function restart(u,res){ if(!window.confirm("Restart "+u+"?")) return Promise.resolve();
  res.textContent="asking…";
  return fetch("/v1/action",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"restart",unit:u})}).then(function(r){return r.json();}).then(function(d){
    res.textContent=(d&&(d.note||d.error))||(d&&d.ok?"asked":"not done");
    if(d&&d.ok&&d.job){ var n=0; (function poll(){ j("/v1/restart-report?job="+encodeURIComponent(d.job)).then(function(r){ if(r&&r.state==="done"){ res.textContent=r.note||(r.ok?"done":"failed"); return; } if(n++<60) setTimeout(poll,1000); }).catch(function(e){ res.textContent="could not read the restart report: "+e.message; }); })(); }
  }).catch(function(e){ res.textContent="the panel did not answer: "+(e&&e.message||e); }); }
/* THE NEW LOOK IS THE TOP OF THE PAGE: header, the lamp (small), the tabs and the list. Everything else of the old page is
   MOVED (ids and handlers untouched) into the Settings tab. */
function layout(){
  if($("v2root")) return; var deck=document.querySelector(".panel.deck"); if(!deck){ var r0=el("div"); r0.id="v2root"; document.body.appendChild(r0); return; }
  var head=deck.querySelector("header.crown"), top=el("div"); top.id="v2top"; var root=el("div"); root.id="v2root"; var set=el("div"); set.id="v2settings"; set.hidden=true;
  var lamp=$("masterLamp"); if(lamp) top.appendChild(lamp);
  Array.prototype.slice.call(deck.children).forEach(function(c){ if(c!==head) set.appendChild(c); });
  var main=el("div"); main.id="v2main"; var left=el("div"); left.id="v2left"; left.appendChild(root); var dock=el("div"); dock.id="v2dock"; main.appendChild(left); main.appendChild(dock);
  if(!two()){ var grip=el("div"); grip.id="v2grip"; grip.title="drag to resize"; dock.appendChild(grip);   /* two columns: no grip, the box takes the width left */
    var gd=false; grip.addEventListener("mousedown",function(e){ gd=true; e.preventDefault(); }); window.addEventListener("mousemove",function(e){ if(!gd) return; lset("v2dockw",Math.round(window.innerWidth-e.clientX-18)); applyDock(); }); window.addEventListener("mouseup",function(){ gd=false; }); }
  deck.appendChild(top); deck.appendChild(main); deck.appendChild(set); applySize();
}
applySize();
// A link of the Wall's menu names a place on the page (#skin: Choose skin, #updBox: Updates; both live in the Settings tab) or a
// tab by its id (#render): the first load opens THAT tab, not the first one. "" = the link names none.
function tabFromHash(h,tabs){ var k=String(h||"").replace(/^#/,""); if(k==="skin"||k==="updBox") return "settings"; for(var i=0;i<(tabs||[]).length;i++){ if(tabs[i].id===k) return k; } return ""; }
var hashDone=false;
function load(){ j("/v1/panel-v2").then(function(d){ if(!d||!d.ok) return; V=d; if(!hashDone){ hashDone=true; var ht=tabFromHash(location.hash,V.tabs); if(ht) tab=ht; } document.body.classList.add("v2"); document.body.classList.toggle("v2two",two()); layout(); if(!sameAsLast(d)) render(); homeBox(); if(boxUnit&&box.style.display==="block"&&boxView==="diagram") paintBox(); }).catch(function(e){ var r=$("v2root"); if(r&&!V) r.textContent="the panel's second look could not load: "+e.message; }); }
load(); setInterval(load,5000);
})();
