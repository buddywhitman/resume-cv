"""The Hiring Index chart on /index: one wide card, zoom, pan and a point-in-time readout.

Server-rendered first (a static SVG of the whole series, so the page has a chart with no script and
for crawlers), then index_chart.js-in-a-string takes over the same box:

  * wheel or pinch to zoom around the pointer, drag or arrow keys to pan, double-click to reset;
  * range buttons (1M, 3M, 6M, 1Y, All), like a trading terminal;
  * crosshair with a card for the day under the pointer: date, index, open roles, change since
    the first day in view; the header reads the same day, and falls back to the latest;
  * the y axis re-fits to what is in view, with the base-100 line drawn when it is in range.

No library: the page has no other chart, and a 2 kB script beats a 200 kB one on a phone.
"""
import json
from html import escape as _e

RANGES = (("1M", 30), ("3M", 91), ("6M", 182), ("1Y", 365), ("All", 0))


def static_svg(points: list, w: int = 1200, h: int = 320) -> str:
    vals = [p["index"] for p in points]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    pad = ((hi - lo) or 1.0) * 0.08
    lo, hi = lo - pad, hi + pad
    xs = [i * (w - 60) / (len(vals) - 1) + 8 for i in range(len(vals))]
    ys = [h - 28 - (v - lo) / (hi - lo) * (h - 44) for v in vals]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    area = f"M{xs[0]:.1f},{h-28} L" + " L".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys)) + f" L{xs[-1]:.1f},{h-28} Z"
    return (f'<svg class="ixh-svg" viewBox="0 0 {w} {h}" preserveAspectRatio="none" role="img" '
            f'aria-label="Hiring Index, {_e(str(points[0]["d"]))} to {_e(str(points[-1]["d"]))}: '
            f'{vals[0]:.1f} to {vals[-1]:.1f}">'
            f'<path d="{area}" class="ixh-area"/><polyline points="{line}" class="ixh-line" fill="none"/></svg>')


def render(series: list, latest_level=None) -> str:
    pts = [{"d": str(p["d"]), "i": round(float(p["index"]), 2),
            "l": (int(p["level"]) if p.get("level") is not None else None)} for p in series if p.get("index") is not None]
    if not pts:
        return ""
    last = pts[-1]
    btns = "".join(f'<button type="button" data-r="{n}" aria-pressed="{"true" if lbl == "All" else "false"}">{lbl}</button>'
                   for lbl, n in RANGES)
    roles = f"{last['l']:,} open roles on the same employers" if last.get("l") else ""
    return f"""<section class="ixh" id="ixHero" data-series='{_e(json.dumps(pts, separators=(",", ":")))}'>
<header class="ixh-head">
<div><b class="ixh-val" id="ixhVal">{last['i']:.1f}</b> <span class="ixh-chg" id="ixhChg"></span>
<p class="ixh-sub"><span id="ixhDate">{_e(last['d'])}</span> · Hiring Index, base 100<span id="ixhRoles">{(' · ' + roles) if roles else ''}</span></p></div>
<div class="ixh-ranges" role="group" aria-label="Range">{btns}</div>
</header>
<div class="ixh-plot" id="ixhPlot" tabindex="0" aria-label="Hiring Index chart. Arrow keys pan, plus and minus zoom, zero resets.">
{static_svg(series)}
<div class="ixh-tip" id="ixhTip" hidden></div>
</div>
<p class="ixh-help">Scroll or pinch to zoom, drag to pan, double-click to reset.</p>
</section>"""


CSS = """
.ixh{border:var(--bd);background:var(--surface);border-radius:14px;padding:14px 16px 10px;margin:0 0 12px}
.ixh-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap}
.ixh-val{font-family:'Bricolage Grotesque',sans-serif;font-size:40px;line-height:1;font-variant-numeric:tabular-nums}
.ixh-chg{font-size:16px;font-weight:700;font-variant-numeric:tabular-nums;margin-left:6px}
.ixh-chg.up{color:var(--up)}.ixh-chg.dn{color:var(--dn)}
.ixh-sub{margin:6px 0 0;font-size:13px;color:var(--muted)}
.ixh-ranges{display:inline-flex;border:var(--bd);border-radius:10px;overflow:hidden;flex:none}
.ixh-ranges button{font:inherit;font-size:13px;font-weight:700;padding:7px 12px;min-height:36px;border:0;background:transparent;color:var(--text);cursor:pointer}
.ixh-ranges button+button{border-left:var(--bd)}
.ixh-ranges button[aria-pressed=true]{background:var(--text);color:var(--bg)}
.ixh-plot{position:relative;height:clamp(220px,38vh,420px);margin-top:10px;touch-action:pan-y;cursor:crosshair;outline:none;user-select:none;-webkit-user-select:none}
.ixh-plot:focus-visible{box-shadow:0 0 0 3px var(--accent,#0B5FFF);border-radius:8px}
.ixh-plot.drag{cursor:grabbing}
.ixh-svg{display:block;width:100%;height:100%;overflow:visible;color:var(--accent,#0B5FFF)}
.ixh-line{stroke:currentColor;stroke-width:2.25;fill:none;vector-effect:non-scaling-stroke}
.ixh-area{fill:currentColor;opacity:.12}
.ixh-grid{stroke:var(--muted);opacity:.2;stroke-width:1;shape-rendering:crispEdges}
.ixh-base{stroke:var(--muted);stroke-width:1;stroke-dasharray:4 4;opacity:.7}
.ixh-ax{fill:var(--muted);font-size:11px;font-variant-numeric:tabular-nums}
.ixh-x{stroke:var(--text);stroke-width:1;stroke-dasharray:3 3;opacity:.55;shape-rendering:crispEdges}
.ixh-dot{fill:currentColor;stroke:var(--surface);stroke-width:2}
.ixh-tip{position:absolute;top:8px;pointer-events:none;background:var(--bg);color:var(--text);border:var(--bd);border-radius:10px;
  padding:8px 10px;font-size:13px;line-height:1.35;box-shadow:0 6px 20px rgba(0,0,0,.18);white-space:nowrap;z-index:2}
.ixh-tip b{font-size:16px;font-variant-numeric:tabular-nums}.ixh-tip small{display:block;color:var(--muted);font-size:12px}
.ixh-tip .up{color:var(--up)}.ixh-tip .dn{color:var(--dn)}
.ixh-help{margin:6px 0 0;font-size:12px;color:var(--muted)}
@media(hover:none){.ixh-help{display:none}}
@media(max-width:640px){.ixh{padding:12px 12px 8px}.ixh-val{font-size:32px}.ixh-ranges{width:100%}.ixh-ranges button{flex:1}}
"""

JS = r"""
(function(){var host=document.getElementById('ixHero');if(!host)return;
var P;try{P=JSON.parse(host.getAttribute('data-series'))}catch(e){return}if(!P||P.length<2)return;
var NS='http://www.w3.org/2000/svg',plot=document.getElementById('ixhPlot'),tip=document.getElementById('ixhTip');
var T=P.map(function(p){return Date.parse(p.d+'T00:00:00Z')}),T0=T[0],T1=T[T.length-1],DAY=864e5,MINSPAN=7*DAY;
var v0=T0,v1=T1,hov=-1,W=0,H=0,svg=null,ML=8,MR=48,MT=10,MB=24,used={};
function track(a){if(used[a])return;used[a]=1;try{window.posthog&&posthog.capture('index_chart_used',{action:a})}catch(e){}}
function el(n,a,p){var e=document.createElementNS(NS,n);for(var k in a)e.setAttribute(k,a[k]);if(p)p.appendChild(e);return e}
function clamp(){var s=v1-v0,full=T1-T0;if(s>=full){v0=T0;v1=T1;return}if(s<MINSPAN){var c=(v0+v1)/2;v0=c-MINSPAN/2;v1=c+MINSPAN/2;s=MINSPAN}
 if(v0<T0){v0=T0;v1=T0+s}if(v1>T1){v1=T1;v0=T1-s}}
function fmtD(t,long){var d=new Date(t);return d.toLocaleDateString(undefined,long?{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'}:{day:'numeric',month:'short',timeZone:'UTC'})}
function sgn(x){return (x>0?'+':'')+x.toFixed(1)+'%'}
function vis(){var a=0,b=T.length-1;while(a<b&&T[a+1]<v0)a++;while(b>a&&T[b-1]>v1)b--;return [a,b]}
function niceTicks(lo,hi,n){var span=hi-lo||1,step=Math.pow(10,Math.floor(Math.log10(span/n))),e=span/n/step;step*=e>=5?10:e>=2?5:e>=1?2:1;
 var out=[];for(var v=Math.ceil(lo/step)*step;v<=hi+1e-9;v+=step)out.push(+v.toFixed(6));return out}
function draw(){W=plot.clientWidth;H=plot.clientHeight;if(!W||!H)return;
 if(svg)svg.remove();svg=el('svg',{'class':'ixh-svg',viewBox:'0 0 '+W+' '+H,role:'img','aria-label':'Hiring Index from '+fmtD(v0,1)+' to '+fmtD(v1,1)});
 plot.insertBefore(svg,tip);
 var r=vis(),a=r[0],b=r[1],lo=1e9,hi=-1e9;for(var i=a;i<=b;i++){lo=Math.min(lo,P[i].i);hi=Math.max(hi,P[i].i)}
 var pad=(hi-lo||1)*.1;lo-=pad;hi+=pad;var pw=W-ML-MR,ph=H-MT-MB;
 function X(t){return ML+(t-v0)/(v1-v0||1)*pw}function Y(v){return MT+(hi-v)/(hi-lo)*ph}
 niceTicks(lo,hi,4).forEach(function(v){var y=Y(v);el('line',{'class':'ixh-grid',x1:ML,x2:W-MR,y1:y,y2:y},svg);
  var t=el('text',{'class':'ixh-ax',x:W-MR+6,y:y+4},svg);t.textContent=v.toFixed(v%1?1:0)});
 if(lo<100&&hi>100)el('line',{'class':'ixh-base',x1:ML,x2:W-MR,y1:Y(100),y2:Y(100)},svg);
 var nx=Math.max(2,Math.floor(pw/110)),span=v1-v0;for(var k=0;k<=nx;k++){var t=v0+span*k/nx,x=X(t);
  var tx=el('text',{'class':'ixh-ax',x:x,y:H-6,'text-anchor':k===0?'start':k===nx?'end':'middle'},svg);tx.textContent=fmtD(t,span>300*DAY)}
 var d='',ar='';for(var j=Math.max(0,a-1);j<=Math.min(P.length-1,b+1);j++){var px=X(T[j]).toFixed(1),py=Y(P[j].i).toFixed(1);d+=(d?'L':'M')+px+','+py}
 var x0=X(T[Math.max(0,a-1)]).toFixed(1),x1=X(T[Math.min(P.length-1,b+1)]).toFixed(1);
 var cp=el('clipPath',{id:'ixhClip'},el('defs',{},svg));el('rect',{x:ML,y:0,width:pw,height:H},cp);
 var g=el('g',{'clip-path':'url(#ixhClip)'},svg);
 el('path',{'class':'ixh-area',d:d+'L'+x1+','+(MT+ph)+'L'+x0+','+(MT+ph)+'Z'},g);el('path',{'class':'ixh-line',d:d},g);
 var first=P[a].i,shown=hov>=0?hov:b,chg=(P[shown].i/first-1)*100;
 document.getElementById('ixhVal').textContent=P[shown].i.toFixed(1);
 var c=document.getElementById('ixhChg');c.textContent=sgn(chg)+' in view';c.className='ixh-chg '+(chg>0?'up':chg<0?'dn':'');
 document.getElementById('ixhDate').textContent=fmtD(T[shown],1);
 document.getElementById('ixhRoles').textContent=P[shown].l?' · '+P[shown].l.toLocaleString()+' open roles on the same employers':'';
 if(hov>=0&&hov>=a&&hov<=b){var hx=X(T[hov]),hy=Y(P[hov].i);
  el('line',{'class':'ixh-x',x1:hx,x2:hx,y1:MT,y2:MT+ph},svg);el('line',{'class':'ixh-x',x1:ML,x2:W-MR,y1:hy,y2:hy},svg);el('circle',{'class':'ixh-dot',cx:hx,cy:hy,r:4.5},svg);
  var prev=hov>0?(P[hov].i/P[hov-1].i-1)*100:null;
  tip.innerHTML='<small>'+fmtD(T[hov],1)+'</small><b>'+P[hov].i.toFixed(1)+'</b>'+(P[hov].l?' <span>'+P[hov].l.toLocaleString()+' roles</span>':'')+
   '<small>'+(prev===null?'':'<span class="'+(prev>0?'up':prev<0?'dn':'')+'">'+sgn(prev)+'</span> on the day · ')+'<span class="'+(chg>0?'up':chg<0?'dn':'')+'">'+sgn(chg)+'</span> since '+fmtD(T[a])+'</small>';
  tip.hidden=false;var tw=tip.offsetWidth;tip.style.left=Math.max(0,Math.min(W-tw,hx+(hx>W/2?-tw-14:14)))+'px'}else tip.hidden=true}
function nearest(clientX){var r=plot.getBoundingClientRect(),t=v0+(clientX-r.left-ML)/(W-ML-MR)*(v1-v0),best=0,bd=1e18;
 for(var i=0;i<T.length;i++){var d=Math.abs(T[i]-t);if(d<bd){bd=d;best=i}}return best}
function tAt(clientX){var r=plot.getBoundingClientRect();return v0+(clientX-r.left-ML)/(W-ML-MR)*(v1-v0)}
function zoom(f,at){var s=(v1-v0)*f,p=(at-v0)/(v1-v0||1);v0=at-s*p;v1=v0+s;clamp();setRange(null);draw()}
function setRange(n){[].forEach.call(host.querySelectorAll('.ixh-ranges button'),function(b){b.setAttribute('aria-pressed',n!==null&&+b.dataset.r===n?'true':'false')})}
host.querySelector('.ixh-ranges').addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;var n=+b.dataset.r;
 v1=T1;v0=n?T1-n*DAY:T0;clamp();setRange(n);hov=-1;draw();track('range_'+b.textContent)});
plot.addEventListener('wheel',function(e){if(!(e.ctrlKey||e.metaKey||Math.abs(e.deltaY)>Math.abs(e.deltaX)))return;e.preventDefault();
 zoom(Math.exp(e.deltaY*.0015),tAt(e.clientX));track('zoom')},{passive:false});
var ptrs={},drag=null,pinch=null;
plot.addEventListener('pointerdown',function(e){ptrs[e.pointerId]=e.clientX;plot.setPointerCapture(e.pointerId);var ids=Object.keys(ptrs);
 if(ids.length===2){pinch={d:Math.abs(ptrs[ids[0]]-ptrs[ids[1]])||1,a:v0,b:v1,c:tAt((ptrs[ids[0]]+ptrs[ids[1]])/2)};drag=null}
 else drag={x:e.clientX,a:v0,b:v1,moved:false,type:e.pointerType}});
plot.addEventListener('pointermove',function(e){if(e.pointerId in ptrs)ptrs[e.pointerId]=e.clientX;var ids=Object.keys(ptrs);
 if(pinch&&ids.length===2){var d=Math.abs(ptrs[ids[0]]-ptrs[ids[1]])||1,f=pinch.d/d,s=(pinch.b-pinch.a)*f,p=(pinch.c-pinch.a)/(pinch.b-pinch.a);
  v0=pinch.c-s*p;v1=v0+s;clamp();setRange(null);hov=-1;draw();track('pinch');return}
 if(drag){var dx=e.clientX-drag.x;if(Math.abs(dx)>4&&(drag.type==='mouse'||drag.moved||Math.abs(dx)>10)){drag.moved=true;plot.classList.add('drag');
  var dt=-dx/(W-ML-MR)*(drag.b-drag.a);v0=drag.a+dt;v1=drag.b+dt;clamp();setRange(null);hov=-1;draw();track('pan');return}}
 hov=nearest(e.clientX);draw();track('hover')});
function up(e){delete ptrs[e.pointerId];if(Object.keys(ptrs).length<2)pinch=null;
 if(drag&&!drag.moved&&e.pointerType!=='mouse'){hov=nearest(e.clientX);draw()}drag=null;plot.classList.remove('drag')}
plot.addEventListener('pointerup',up);plot.addEventListener('pointercancel',up);
plot.addEventListener('pointerleave',function(e){if(e.pointerType==='mouse'&&!drag){hov=-1;draw()}});
plot.addEventListener('dblclick',function(){v0=T0;v1=T1;setRange(0);hov=-1;draw();track('reset')});
plot.addEventListener('keydown',function(e){var s=v1-v0,k=e.key;
 if(k==='ArrowLeft'||k==='ArrowRight'){var dt=(k==='ArrowLeft'?-1:1)*s*.1;v0+=dt;v1+=dt;clamp()}
 else if(k==='+'||k==='=')return zoom(.8,(v0+v1)/2),track('key_zoom'),e.preventDefault();
 else if(k==='-'||k==='_')return zoom(1.25,(v0+v1)/2),track('key_zoom'),e.preventDefault();
 else if(k==='0'){v0=T0;v1=T1;setRange(0)}else return;e.preventDefault();setRange(null);draw();track('key_pan')});
var rq=0;function later(){cancelAnimationFrame(rq);rq=requestAnimationFrame(draw)}
if(window.ResizeObserver)new ResizeObserver(later).observe(plot);else window.addEventListener('resize',later);
var old=plot.querySelector('svg');if(old)old.remove();draw();
})();
"""
