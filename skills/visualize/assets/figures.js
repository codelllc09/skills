/* Compact optional figure API for authored fragments. No network dependencies. */
(() => {
  "use strict";
  const esc = v => String(v ?? "").replace(/[&<>"']/g, s => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[s]));
  const tone = i => 'var(--viz-series-' + (i%6+1) + ')';
  const finite = Number.isFinite;
  const scientific = v=>v.toExponential(3).replace(/\.?0+e/, 'e').replace('e+','e');
  const num = (v,k=2) => !finite(v)?'—':v!==0&&Math.abs(v)<10**-k?scientific(v):
    v.toLocaleString(document.documentElement.lang||undefined,{maximumFractionDigits:k});
  const ruler=document.createElement('canvas').getContext('2d');
  const face=getComputedStyle(document.body).fontFamily;
  const measure=(s,size)=>{ruler.font=size+'px '+face;return ruler.measureText(String(s)).width};
  const shorter=(s,max,size)=>{
    if(measure(s,size)<=max)return s;
    const glyphs=Array.from(s);
    let lo=0,hi=glyphs.length;
    const label=n=>glyphs.slice(0,Math.ceil(n/2)).join('')+'…'+(n>=2?glyphs.slice(-Math.floor(n/2)).join(''):'');
    while(lo+1<hi){let mid=(lo+hi)>>1;if(measure(label(mid),size)<=max)lo=mid;else hi=mid}
    return label(lo);
  };
  const zh = /^zh/i.test(document.documentElement.lang);
  const hant = /Hant|TW|HK/i.test(document.documentElement.lang);
  const tr = (a,b,c) => !zh ? c : hant ? a : b;
  const noData = tr('缺測','缺测','N/A');
  const $ = (name, cls='', text) => {
    const e = document.createElement(name);
    e.className=cls;
    if(text!=null)e.textContent=text;
    return e;
  };
  const dot = i=>'<i class="vf-dot" style="--tone:'+tone(i)+'"></i>';
  // One 10 × 10 silhouette for the legend, live values and SVG points.
  const markerPaths=[null,'M5 0 10 5 5 10 0 5Z','M1 1H9V9H1Z','M5 0 10 9H0Z','M0 1H10L5 10Z','M0 5 2.5 1H7.5L10 5 7.5 9H2.5Z'];
  function lineMarker(index,color=tone(index)){
    const el=$('i','vf-dot'),path=markerPaths[index%6];
    el.style.setProperty('--tone',color);
    if(path){
      el.style.borderRadius='0';
      el.style.clipPath='path("'+path+'")';
    }
    return el;
  }
  function values(rows) {
    const node=$('dl','vf-values');
    node.setAttribute('aria-live','polite');
    for (const [k,v,i,color,dash,symbol] of rows) {
      const cell=$('div'), label=$('dt','',k);
      if(Number.isInteger(i)){
        const marker=lineMarker(symbol??0,color||tone(i));
        if(dash)marker.classList.add('vf-dashed');
        label.prepend(marker);
      }
      cell.append(label,$('dd','',v??noData));
      node.append(cell);
    }
    return node;
  }
  const svg = (width,height,body,label) => {
    const e=document.createElementNS('http://www.w3.org/2000/svg','svg');
    e.setAttribute('viewBox','0 0 '+width+' '+height);
    e.setAttribute('width',width); e.setAttribute('height',height);
    e.setAttribute('class','vf-svg'); e.setAttribute('role','img'); e.setAttribute('aria-label',label);
    e.innerHTML=body;
    return e;
  };
  const text = (x,y,s,anchor='middle',cls='')=>'<text x="'+x+'" y="'+y+'" text-anchor="'+anchor+'" class="'+cls+'">'+esc(s)+'</text>';
  const frame = (cfg,host) => {
    const root=$('section','vf'), title=$('header','vf-intro'), controls=$('div','vf-controls'), out=$('div','vf-out');
    if(cfg.title){
      title.append($('h1','',cfg.title));
      if(!document.querySelector('.vf'))document.title=cfg.title;
    }
    const takeaway=typeof cfg.takeaway==='string'?cfg.takeaway.trim():'';
    if(takeaway&&takeaway!==String(cfg.title??'').trim())title.append($('p','vf-summary',takeaway));
    if(cfg.note)title.append($('p','',cfg.note));
    if(title.childElementCount)root.append(title);
    root.append(controls,out);
    if(typeof host==='string')host=document.querySelector(host);
    (host || document.body).append(root);
    return {root,controls,out};
  };
  // Redraw only on real width changes. Relayout during a callback must not trigger a resize loop.
  const observe = (el,draw)=>{
    let previous=0;
    const resize=()=>{const w=el.clientWidth;if(w>0 && w!==previous){previous=w;draw(w)}};
    const ro=new ResizeObserver(resize);
    ro.observe(el);resize();return ()=>ro.disconnect();
  };
  function split(rows) {
    const wrap=$('div'), strip=$('div','vf-strip'), key=$('div','vf-key');
    if(rows.some(r=>!finite(r[1])||r[1]<0))throw Error('split: use finite non-negative values');
    rows.forEach(([k,v,formatted],i)=>{
      const seg=$('span');seg.style.background=tone(i);seg.style.flex=String(v)+' 1 0%';
      const item=$('span');item.innerHTML=dot(i)+esc(k)+' <bdi>'+esc(formatted??num(v))+'</bdi>';
      strip.append(seg);key.append(item);
    });
    wrap.append(strip,key);return wrap;
  }
  // Numeric plots use true x coordinates. A null point terminates a segment.
  function expandCurve(s,domain){
    if(Array.isArray(s.points))return s;
    if(typeof s.fn!=='function')throw Error('plot: each series needs points or fn');
    const [lo,hi]=s.domain||domain||[0,1], n=s.samples??120;
    if(!finite(lo)||!finite(hi)||!Number.isInteger(n)||n<1||n>8192)
      throw Error('plot: use finite domain and 1–8192 samples');
    const points=Array.from({length:n+1},(_,i)=>{
      const u=i===n?hi:lo+(hi-lo)*i/n, v=s.fn(u);
      return Array.isArray(v)?v:[u,v];
    });
    // Dense analytic curves remain continuous. Point-only series and sparse samples keep dots.
    return {...s,points,dots:s.dots==='all'||(s.dots&&n<=32)};
  }
  // Choose important values first, then fit the remaining tick labels without overlap.
  const fitTicks=(items,gap)=>{
    const chosen=[];
    for(const t of items.sort((a,b)=>b.priority-a.priority)){
      if(!chosen.some(u=>Math.abs(t.px-u.px)<(t.len+u.len)/2+gap))chosen.push(t);
    }
    return chosen.sort((a,b)=>a.px-b.px);
  };
  function plot(w, cfg) {
    const schematic=cfg.axes===false||cfg.schematic;
    const grid=cfg.grid===true?1:cfg.grid;
    const series=(cfg.series||[]).map(s=>expandCurve(s,cfg.x));
    if(cfg.mark!=null){
      if(!Array.isArray(cfg.mark)||!finite(cfg.mark[0])||!finite(cfg.mark[1]))
        throw Error('plot: mark must be [x, y, optional label]');
      series.push({points:[cfg.mark],color:cfg.markColor||tone(1),symbol:cfg.markSymbol,radius:6.5,line:false,highlight:true});
    }
    const xy=series.flatMap(s=>s.points).filter(p=>p && finite(p[0]) && finite(p[1]));
    if(!xy.length)return $('p','vf-note',noData);
    const extent=(dim,extra=[])=>{
      let a=Infinity,b=-Infinity;
      for(const p of xy){a=Math.min(a,p[dim]);b=Math.max(b,p[dim]);}
      for(const v of extra)if(finite(v)){a=Math.min(a,v);b=Math.max(b,v)}
      return a===b?[a-1,b+1]:[a,b];
    };
    const xd=cfg.x||extent(0), yd=cfg.y||extent(1,[cfg.target]);
    const ticks=(a,b,n)=>{
      const step=(b-a)/n, pow=10**Math.floor(Math.log10(step)), unit=([1,2,2.5,5,10].find(x=>x*pow>=step)??10)*pow;
      const arr=[];
      const start=Math.ceil(a/unit-1e-8);
      for(let k=0;k<30 && start+k<=Math.floor(b/unit+1e-8);k++)arr.push(+((start+k)*unit).toPrecision(13));
      return arr.length<2?[...new Set([a,...arr,b])]:arr;
    };
    if(![...xd,...yd].every(finite)||xd[1]<=xd[0]||yd[1]<=yd[0])throw Error('plot: invalid domain');
    const blendTicks=(t,priority,[lo,hi])=>[...new Set(t.concat((priority||[]).filter(v=>finite(v)&&v>=lo&&v<=hi)))].sort((a,b)=>a-b);
    const uniform=([a,b])=>{
      if(!finite(grid)||grid<=0||(b-a)/grid>80)return null;
      const first=Math.ceil(a/grid-1e-8),last=Math.floor(b/grid+1e-8);
      return Array.from({length:Math.max(0,last-first+1)},(_,i)=>+((first+i)*grid).toPrecision(12));
    };
    const axisSize=cfg.axisSize??11.5, valueSize=cfg.axisSize??12;
    let yt=schematic?[]:blendTicks(cfg.yTicks||uniform(yd)||ticks(...yd,cfg.tickCount??5),cfg.yPriority,yd);
    const precision=Math.max(4,Math.min(12,2-Math.floor(Math.log10(yd[1]-yd[0]))));
    const yFmt=cfg.yFormat||(v=>{
      const s=num(v,precision), withUnit=s+(cfg.unit||'');
      return measure(withUnit,valueSize)<w*.40-12?withUnit:measure(s,valueSize)<w*.40-12?s:scientific(v);
    });
    const labelWidths=[...yt, ...(finite(cfg.target)?[cfg.target]:[])].map(t=>measure(yFmt(t),valueSize)+13);
    const left=schematic?(cfg.minLeft??26):Math.min(w*.42,Math.max(30,cfg.minLeft||0,...labelWidths));
    const top=schematic||cfg.pointText?30:18,right=cfg.right||(schematic?26:20),bottom=schematic?28:35,iw=Math.max(12,w-left-right);
    let ih=(cfg.height || (grid?Math.min(490,iw+top+bottom):Math.min(332,Math.max(235,w*.42))))-top-bottom;
    let innerW=iw, x0=left;
    if(cfg.equal){
      const scale=Math.min(iw/(xd[1]-xd[0]),ih/(yd[1]-yd[0]));
      innerW=scale*(xd[1]-xd[0]);x0+=(iw-innerW)/2;ih=scale*(yd[1]-yd[0]);
    }
    const X=x=>x0+(x-xd[0])/(xd[1]-xd[0])*innerW, Y=y=>top+ih-(y-yd[0])/(yd[1]-yd[0])*ih;
    const base=Y(yd[0]);
    const layer=key=>{
      if(cfg[key]==null)return '';
      const value=cfg[key](X,Y);
      if(typeof value!=='string')throw Error('plot: '+key+'(X,Y) must return an SVG string, or return "" for an empty layer');
      return value;
    };
    let html=layer('under');
    if(finite(cfg.target)){
      const y=Y(cfg.target);
      yt=yt.filter(t=>Math.abs(Y(t)-y)>17);
      html+='<path d="M'+x0+' '+y+'h'+innerW+'" stroke="currentColor" stroke-dasharray="4 4" opacity=".68"/>'+text(x0-7,y+4,yFmt(cfg.target),'end');
    }
    if(grid&&!schematic)for(const v of yt)html+='<path d="M'+x0+' '+Y(v)+'h'+innerW+'" class="vf-guide"/>';
    for(const {y,priority} of fitTicks(yt.map(y=>({y,px:Y(y),len:valueSize,priority:cfg.yPriority?.includes(y)?2:0})),5)){
      html+=(grid?'':'<path d="M'+x0+' '+Y(y)+'h'+innerW+'" class="vf-guide"/>')+text(x0-7,Y(y)+4,yFmt(y),'end',priority?'vf-key-tick':'vf-axis');
    }
    const xt=schematic?[]:blendTicks(cfg.xTicks||uniform(xd)||ticks(...xd,Math.max(2,Math.floor(innerW/65))),cfg.xPriority,xd);
    if(grid&&!schematic){
      for(const v of xt)html+='<path d="M'+X(v)+' '+top+'v'+ih+'" class="vf-guide"/>';
    }
    const xFmt=cfg.xFormat||(v=>num(v,4));
    const limit=Math.max(30,Math.min(160,w/(xt.length>1?2.4:1.1)));
    // Protect both ends on dense or long axes. The selector retains the full labels.
    const positions=xt.map((x,i)=>{
      const full=String(xFmt(x)),label=shorter(full,limit,axisSize),len=measure(label,axisSize)+2;
      const priority=cfg.xPriority?.includes(x)?3:x===cfg.focus?2:i===0||i===xt.length-1?1:0;
      return {label,full,len,px:Math.max(len/2+2,Math.min(w-len/2-2,X(x))),priority};
    });
    for(const {px,label,full,priority} of fitTicks(positions,7)){
      html+='<text class="'+(priority>1?'vf-axis vf-key-tick':'vf-axis')+'" x="'+px+'" y="'+(base+23)+'" text-anchor="middle" aria-label="'+esc(full)+'">'+esc(label)+'</text>';
    }
    if(finite(cfg.focus))html+='<path d="M'+X(cfg.focus)+' '+top+'v'+ih+'" stroke="currentColor" opacity=".32" stroke-dasharray="3 3"/>';
    const tagged=[];
    series.forEach((s,i)=>{
      const col=esc(s.color||tone(i));
      let d='',marks='',open=false;
      for(const [j,p] of s.points.entries()){
        if(!p||!finite(p[0])||!finite(p[1])){open=false;continue;}
        const [x,y]=p,a=X(x),b=Y(y);
        d+=(!open?'M':s.step?'H':'L')+a.toFixed(2)+(open&&s.step?'V':' ')+b.toFixed(2);
        open=true;
        const tag=p[2]??(typeof s.labels==='string'?s.labels+j:s.labels?.[j]);
        if(s.dots||s.line===false||x===cfg.focus||p.isolated||tag!=null){
          const r=finite(s.radius)?s.radius:x===cfg.focus?5:3.7;
          if(tag!=null){
            const item=[a,b,tag,r];
            if(s.highlight)tagged.unshift(item);
            else tagged.push(item);
          }
          if(s.highlight)marks+='<circle class="vf-focus" cx="'+a+'" cy="'+b+'" r="'+(r+5)+'" fill="'+col+'" opacity=".18"/>';
          const shape=markerPaths[s.symbol%6];
          const point=shape?'<path d="'+shape+'" transform="translate('+a+' '+b+') scale('+r/4+') translate(-5 -5)" vector-effect="non-scaling-stroke" stroke-linejoin="round"'
            :'<circle cx="'+a+'" cy="'+b+'" r="'+r+'"';
          marks+=point+' fill="'+col+'" stroke="var(--background)" stroke-width="1.2"/>';
        }
      }
      if(s.closed)d+='Z';
      if(s.line!==false)html+='<path data-series="'+esc(s.name||'')+'" d="'+d+'" fill="'+esc(s.fill||'none')+'" fill-opacity="'+(finite(s.fillOpacity)?s.fillOpacity:.14)+'" stroke="'+col+'" opacity="'+(finite(s.opacity)?s.opacity:1)+'" stroke-width="'+(finite(s.width)?s.width:2.3)+'" stroke-linecap="round" stroke-linejoin="round"'+(s.dash?' stroke-dasharray="6 4"':'')+'/>';
      html+=marks;
    });
    const occupied=tagged.map(([x,y,,r])=>[x,y,r+2,r+2]);
    // For a two-curve readout keep labels away from the polylines, including intervening segments.
    const obstacles=[];
    if(cfg.avoidSeries)for(const s of series){
      let prev;
      for(const p of s.points){
        if(!p||!finite(p[0])||!finite(p[1])){prev=null;continue}
        const point=[X(p[0]),Y(p[1])];
        if(prev)obstacles.push(prev[0]<=point[0]?[...prev,...point]:[...point,...prev]);
        prev=point;
      }
    }
    const crosses=(cx,cy,hw)=>obstacles.some(([l,a,r,b])=>{
      if(r<cx-hw-4||l>cx+hw+4)return false;
      const segment=x=>r===l?b:a+(b-a)*Math.min(1,Math.max(0,(x-l)/(r-l)));
      const u=l===r?a:segment(cx-hw-4),v=segment(cx+hw+4);
      return Math.min(u,v)<cy+14&&Math.max(u,v)>cy-14;
    });
    if(tagged.length<=100)for(const [x,y,name,r] of tagged){
      const clearance=tagged.reduce((max,[u,v,,size])=>Math.hypot(u-x,v-y)<1?Math.max(max,size):max,r);
      const hw=measure(name,valueSize)/2+3,dx=hw+clearance+4,dy=clearance+valueSize;
      const fitX=Math.max(left-2+hw,Math.min(w-hw-1,x));
      const first=cfg.pointText?[[fitX,y-dy],[fitX,y+dy]]:[];
      if(cfg.avoidSeries)for(const k of [9,18,27,36,45,54]){
        // A short lateral shift is sufficient when the two slopes have quite different magnitudes.
        for(const u of [fitX,fitX-hw*.27,fitX+hw*.27])first.push([u,y-dy-k],[u,y+dy+k]);
      }
      const candidates=[...first,[x,y-dy],[x+dx,y],[x-dx,y],[x,y+dy],[x+dx,y-dy],[x-dx,y+dy],[x-dx,y-dy],[x+dx,y+dy]];
      const legal=([cx,cy])=>cx-hw>=(schematic?1:left-2)&&cx+hw<=w&&cy>=7&&cy<=base+(schematic?18:5)&&
        !occupied.some(([a,b,w,h])=>Math.abs(a-cx)<w+hw&&Math.abs(b-cy)<h+8);
      const place=candidates.find(c=>legal(c)&&!crosses(...c,hw))||candidates.find(legal);
      if(place){
        const [cx,cy]=place;
        html+=text(cx,cy+4,name,'middle','vf-point-label');occupied.push([cx,cy,hw,8]);
      }
    }
    html+=layer('over');
    const node=svg(w,Math.ceil(base+bottom),html,cfg.label||cfg.title||tr('圖表','图表','Chart'));
    node.X=X; node.Y=Y;
    node.xAt=(clientX,clientY=0)=>{
      // Host padding, fit-to-width and CSS transforms can all rescale an SVG.
      const m=node.getScreenCTM();
      if(!m||m.a*m.d===m.b*m.c)return NaN;
      const u=new DOMPoint(clientX,clientY).matrixTransform(m.inverse()).x;
      return xd[0]+(u-x0)/innerW*(xd[1]-xd[0]);
    };
    return node;
  }
  // Dragging is an optional second input for the existing keyboard-accessible sliders.
  function addHandles(el,handles,cfg,state,out,update){
    if(!el.X||!handles?.length)return;
    const {X,Y}=el, x0=X(0),y0=Y(0), dx=X(1)-x0,dy=Y(1)-y0;
    const slider=k=>typeof k==='string'&&Object.hasOwn(cfg.controls||{},k)&&finite(cfg.controls[k][1]);
    const value=k=>slider(k)?state[k]:k;
    const ns='http://www.w3.org/2000/svg';
    function part(name,attrs,host){
      const n=document.createElementNS(ns,name);
      for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);
      host.append(n);
      return n;
    }
    handles.forEach((h,i)=>{
      const polar=h.angle!=null, [ox,oy]=h.origin||[0,0];
      if(polar?!slider(h.angle):!slider(h.x)&&!slider(h.y))
        throw Error('handles: use a range control key for angle, x or y');
      const radius=h.radius??44/Math.max(Math.abs(dx),Math.abs(dy));
      const a=state[h.angle]*Math.PI/180;
      const x=polar?ox+radius*Math.cos(a):value(h.x), y=polar?oy+radius*Math.sin(a):value(h.y);
      if(!finite(x)||!finite(y)||polar&&(!finite(radius)||radius<=0))
        throw Error('handles: give finite coordinates and a positive radius');
      const group=part('g',{class:'vf-handle','aria-hidden':'true',color:h.color||tone(i)},el);
      const cx=X(x),cy=Y(y);
      if(polar)part('line',{x1:X(ox),y1:Y(oy),x2:cx,y2:cy,stroke:'currentColor','stroke-width':2.5,'stroke-linecap':'round'},group);
      part('circle',{cx,cy,r:7,fill:'currentColor',stroke:'var(--background)','stroke-width':2},group);
      part('circle',{cx,cy,r:2.5,fill:'var(--background)'},group);
      const hit=part('circle',{cx,cy,r:22,fill:'transparent'},group);
      hit.style.cssText='cursor:grab;touch-action:none';
      // Some touch browsers arbitrate panning on the containing SVG. Reserve only the handle.
      hit.addEventListener('touchstart',ev=>{if(ev.cancelable)ev.preventDefault()},{passive:false});
      hit.onpointerdown=e=>{
        if(e.button!==0||!e.isPrimary||out.hasAttribute('data-vf-drag'))return;
        const ctm=el.getScreenCTM();
        if(!ctm)return;
        e.preventDefault();
        const inverse=ctm.inverse(),id=e.pointerId;
        // out stays mounted while the individual SVG is replaced on every update.
        out.setPointerCapture(id);
        out.setAttribute('data-vf-drag','');
        function move(ev){
          if(ev.pointerId!==id)return;
          const p=new DOMPoint(ev.clientX,ev.clientY).matrixTransform(inverse);
          const u=(p.x-x0)/dx, v=(p.y-y0)/dy;
          if(polar){
            if(Math.hypot(p.x-X(ox),p.y-Y(oy))<3)return;
            const raw=Math.atan2(v-oy,u-ox)*180/Math.PI;
            const [,min,max]=cfg.controls[h.angle];
            const mid=max-min<=360?(min+max)/2:state[h.angle];
            state[h.angle]=raw+360*Math.round((mid-raw)/360);
          }else{
            if(slider(h.x))state[h.x]=u;
            if(slider(h.y))state[h.y]=v;
          }
          update();
        }
        function end(ev){
          if(ev.pointerId!==id)return;
          out.removeAttribute('data-vf-drag');
          out.removeEventListener('pointermove',move);
          for(const event of ['pointerup','pointercancel','lostpointercapture'])out.removeEventListener(event,end);
        }
        out.addEventListener('pointermove',move);
        for(const event of ['pointerup','pointercancel','lostpointercapture'])out.addEventListener(event,end);
      };
    });
  }
  // Numeric hours can cross midnight in either direction. Dates are civil dates, independent of browser timezone.
  function clock(hours,day){
    const minutes=Math.round(hours*60);
    if(!finite(hours)||!Number.isSafeInteger(minutes))throw Error('clock: hours must be a finite number');
    const minute=(minutes%1440+1440)%1440,days=Math.floor(minutes/1440);
    const pad=n=>String(n).padStart(2,'0');
    const result={hour:minute/60,time:pad(Math.floor(minute/60))+':'+pad(minute%60),days};
    if(day!=null){
      const date=new Date(day+'T00:00:00Z');
      if(!finite(+date)||date.toISOString().slice(0,10)!==day)throw Error('clock: day must be a valid YYYY-MM-DD date');
      date.setUTCDate(date.getUTCDate()+days);
      result.date=date.toISOString().slice(0,10);
    }
    return result;
  }
  // Reusable indexed strip for discrete states. Display positions always keep the original indices.
  function cells(width,data,cfg={}){
    if(!Array.isArray(data)||!data.length)throw Error('cells: provide a non-empty array');
    const [lo,hi]=cfg.range??[0,data.length-1];
    const marked=new Set(Array.isArray(cfg.mark)?cfg.mark:[cfg.mark]);
    const row=$('ol','vf-cells');
    const glyphWidth=Math.max(28,Math.min(122,Math.ceil(Math.max(...data.slice(0,512).map(d=>measure(d??'—',14))))+11));
    const room=Math.max(1,Math.floor((width+3)/(glyphWidth+3)));
    const columns=Math.ceil(data.length/Math.ceil(data.length/room));
    row.style.gridTemplateColumns='repeat('+columns+',minmax(0,1fr))';
    for(const [i,v] of data.entries()){
      const cell=$('li');
      const key=cfg.tags?.[i];
      if(cfg.index!==false)cell.append($('small','',i+(cfg.start??0)));
      cell.append($('strong','',v??'—'));
      if(key!=null)cell.append($('span','',key));
      if(i<lo||i>hi)cell.classList.add('is-muted');
      else if(cfg.muted?.includes(i))cell.classList.add('is-faded');
      if(marked.has(i)){cell.classList.add('is-marked');cell.setAttribute('aria-current','true')}
      row.append(cell);
    }
    return row;
  }
  // Playback reuses the same scrubber or step controls. It never starts by itself.
  function playback(container,settings,atEnd,advance,reset){
    const ms=Math.max(50,Number(settings?.interval)||240);
    const dirs=settings?.reverse&&settings?.key?[-1,1]:[1];
    let timer=null, direction=1;
    const buttons=dirs.map(dir=>{
      const el=$('button','btn btn-sm vf-play');
      el.type='button';el.dataset.direction=String(dir);
      el.onclick=()=>{
        const pausing=timer!=null&&direction===dir;
        stop();
        if(pausing)return;
        direction=dir;
        if(atEnd(dir))reset(dir);
        el.textContent=tr('暫停','暂停','Pause');el.setAttribute('aria-pressed','true');
        timer=setTimeout(tick,ms);
      };
      container.append(el);return el;
    });
    function stop(){
      clearTimeout(timer);timer=null;
      buttons.forEach((el,i)=>{
        el.textContent=dirs[i]<0?tr('倒放','倒放','Reverse'):tr('播放','播放','Play');
        el.setAttribute('aria-pressed','false');
      });
    }
    function tick(){
      if(!container.isConnected||document.hidden)return stop();
      if(atEnd(direction)){
        if(!settings?.loop)return stop();
        reset(direction);
      }else advance(direction);
      if(atEnd(direction)&&!settings?.loop)return stop();
      timer=setTimeout(tick,ms);
    }
    const click=e=>{if(!buttons.includes(e.target))stop()};
    stop();
    container.addEventListener('input',stop);
    container.addEventListener('click',click);
    stop.dispose=()=>{stop();container.removeEventListener('input',stop);container.removeEventListener('click',click)};
    return stop;
  }
  // SVG for a domain-specific sketch. All coordinates are in user units; glyphs and strokes stay readable on phones.
  // Measure at the final scale. Keep labels anchored to a shape fixed, and nudge
  // other labels only when they cross an edge or another label. No glyph shrinking.
  function settleLabels(el, labels, box, scale) {
    if(!el.isConnected || !labels.length || labels.length>160)return;
    const [x,y,w,h]=box, pad=1.5/scale;
    const boxes=labels.filter(([n])=>n.parentNode===el && !n.hasAttribute('transform') &&
      !n.hasAttribute('dx') && !n.hasAttribute('dy')).map(([n,fixed])=>{
        const r=n.getBBox();
        return {n,fixed,x:r.x,y:r.y,w:r.width,h:r.height};
      }).filter(r=>r.h>0&&r.w>0).sort((a,b)=>Number(b.fixed)-Number(a.fixed));
    const placed=[],moves=[];
    for(const r of boxes){
      if(r.fixed||r.w+2*pad>w||r.h+2*pad>h){placed.push(r);continue}
      const left=Math.min(x+w-r.w-pad,Math.max(x+pad,r.x));
      const top=Math.min(y+h-r.h-pad,Math.max(y+pad,r.y));
      const nearby=placed.filter(q=>q.x+q.w>left-pad&&q.x<left+r.w+pad&&q.y+q.h>top-pad&&q.y<top+r.h+pad);
      let a=left,b=top;
      if(nearby.length){
        const choices=[];
        for(const q of nearby){
          choices.push([left,q.y-r.h-pad],[left,q.y+q.h+pad],[q.x-r.w-pad,top],[q.x+q.w+pad,top]);
        }
        let best=Math.min(r.h*.96,20/scale);
        for(const [u,v] of choices){
          const d=Math.hypot(u-left,v-top);
          if(d>best||u<x+pad||v<y+pad||u+r.w>x+w-pad||v+r.h>y+h-pad)continue;
          if(placed.some(q=>q.x+q.w>u+pad/2&&q.x<u+r.w-pad/2&&q.y+q.h>v+pad/2&&q.y<v+r.h-pad/2))continue;
          best=d;a=u;b=v;
        }
      }
      if(a!==r.x||b!==r.y)moves.push([r.n,a-r.x,b-r.y]);
      placed.push({...r,x:a,y:b});
    }
    for(const [n,dx,dy] of moves){
      if(dx)n.setAttribute('dx',dx);
      if(dy)n.setAttribute('dy',dy);
    }
    const gap=2/scale;
    let collisions=0;
    for(let i=0;i<placed.length;i++){
      const a=placed[i];
      for(let j=0;j<i;j++){
        const b=placed[j];
        if(Math.min(a.x+a.w,b.x+b.w)-Math.max(a.x,b.x)>gap &&
           Math.min(a.y+a.h,b.y+b.h)-Math.max(a.y,b.y)>gap)collisions++;
      }
    }
    return collisions;
  }
  // Screen coordinates, degrees. Pick a branch by geometry, never by a previous frame.
  const radians=Math.PI/180;
  function displacement(a,b){
    if(![a,b].every(p=>Array.isArray(p)&&p.length===2&&finite(p[0])&&finite(p[1])))
      throw Error('geometry: use points [x, y]');
    return [b[0]-a[0],b[1]-a[1]];
  }
  function bearing(a,b,near=0){
    const [x,y]=displacement(a,b);
    if(!finite(near))throw Error('bearing: expected a finite reference angle');
    if(!x&&!y)return null;
    const angle=Math.atan2(y,x)/radians;
    return angle+360*Math.round((near-angle)/360);
  }
  function validLink(r,side=1){
    if(!finite(r)||r<0||(side!==1&&side!==-1))
      throw Error('geometry: expected a nonnegative length and side +1 or -1');
  }
  function remaining(r,v){
    const q=(r-Math.abs(v))*(r+Math.abs(v));
    const eps=64*Number.EPSILON*Math.max(r*r,v*v);
    return q < -eps?null:q<=eps?0:Math.sqrt(q);
  }
  function joint(a,r,b,s,side=1){
    validLink(r,side);validLink(s);
    const [x,y]=displacement(a,b),d=Math.hypot(x,y);
    if(!d)return !r&&!s?a.slice():null;
    const eps=32*Number.EPSILON*Math.max(r,s,d);
    if(d>r+s+eps||d<Math.abs(r-s)-eps)return null;
    const u=(d+(r-s)*(r+s)/d)/2;
    const h=Math.abs(d-r-s)<=eps||Math.abs(d-Math.abs(r-s))<=eps?0:remaining(r,u);
    if(h===null)return null;
    return [a[0]+(u*x-side*h*y)/d,a[1]+(u*y+side*h*x)/d];
  }
  function slide(a,r,o,degrees,side=1){
    validLink(r,side);
    if(!finite(degrees))throw Error('slide: expected a rail angle in degrees');
    const [x,y]=displacement(o,a),c=Math.cos(degrees*radians),s=Math.sin(degrees*radians);
    const h=remaining(r,c*y-s*x);
    if(h===null)return null;
    const z=c*x+s*y+side*h;
    return [o[0]+z*c,o[1]+z*s];
  }
  function sweep(a,r,b,t){
    const axis=bearing(a,b),d=Math.hypot(...displacement(a,b));
    if(!finite(t)||!finite(r)||!(r>0&&r<d))
      throw Error('sweep: expected a positive radius shorter than the distance between pivots, and a phase in degrees');
    const u=t*radians,x=r*Math.cos(u),y=r*Math.sin(u);
    const phi=axis*radians,c=Math.cos(phi),s=Math.sin(phi);
    const p=[a[0]+x*c-y*s,a[1]+x*s+y*c];
    // Relative to B->A, continuous when passing the atan2 branch cut.
    const offset=Math.atan2(-y,d-x)/radians,limit=Math.asin(r/d)/radians;
    const tangent=Math.sqrt((d-r)*(d+r));
    return {p,offset,limit,reach:Math.hypot(d-x,y),tangent,near:x>=r*r/d-16*Number.EPSILON*r};
  }
  let maskSerial=0;
  function paper(available,w,h,opts,out){
    if(!(finite(w)&&w>0&&finite(h)&&h>0))throw Error('paper: supply a positive width and height');
    const box=opts.view||[0,0,w,h];
    if(box.length!==4||!box.every(finite)||box[2]<=0||box[3]<=0)throw Error('paper: view is [x, y, width, height]');
    const W=Math.min(available, (opts.maxHeight||600)*w/h),H=W*h/w;
    const scale=Math.min(W/box[2],H/box[3]);
    const e=svg(W,H,'',opts.label||tr('圖解','图解','Diagram'));
    e.classList.add('vf-paper');e.style.width=W+'px';
    e.setAttribute('viewBox',box.join(' '));e.style.overflow='hidden';
    if(opts.background)e.style.background=opts.background;
    const color=opts.ink||'var(--foreground)',accent=opts.accent||tone(0);
    let group=e,cutting=false;
    const make=(tag,attrs={},parent=group)=>{
      const n=document.createElementNS(e.namespaceURI,tag);
      for(const [k,v] of Object.entries(attrs)){
        if(typeof v==='number'&&!finite(v))throw Error('paper: invalid '+k);
        if(v!=null)n.setAttribute(k,String(v));
      }
      parent.append(n);
      return n;
    };
    function style(options,solid=false){
      return typeof options==='string'?(solid?{fill:options,stroke:'none'}:{stroke:options}):(options||{});
    }
    function shape(tag,attrs,s){
      if(cutting){
        const line=tag==='line';
        return make(tag,{...attrs,fill:line?'none':'black',stroke:line?'black':'none','stroke-width':line?(s.width??1.8):0});
      }
      const stroke=s.stroke??(tag==='text'?'none':accent);
      const solid=tag==='text'?color:'none';
      const fill=tag==='text' && s.fill==='var(--muted)'?'var(--muted-foreground)':s.fill??solid;
      const n=make(tag,{...attrs,fill,stroke,opacity:s.opacity,
        'stroke-width':s.width??1.8,'stroke-dasharray':s.dash===true?'6 4':s.dash||null,
        'stroke-linejoin':'round','stroke-linecap':'round','vector-effect':'non-scaling-stroke'});
      if(s.title)make('title',{},n).textContent=s.title;
      if(typeof s.click==='function'){
        e.setAttribute('role','group');
        n.setAttribute('role','button');n.setAttribute('tabindex','0');n.dataset.vizProbe='shape';
        n.setAttribute('aria-label',s.label||s.title||s.text||tag);
        n.style.cursor='pointer';
        if(s.active!=null)n.setAttribute('aria-pressed',!!s.active);
        n.addEventListener('click',event=>{event.stopPropagation();s.click(event)});
        n.addEventListener('keydown',event=>{
          if(['Enter',' '].includes(event.key)){event.preventDefault();s.click(event)}
        });
      }
      return n;
    }
    let strokes=[],rings=[],centers=new Map();
    const labels=[];
    const centerKey=(x,y)=>Math.round(x*scale*2)+'/'+Math.round(y*scale*2);
    const remember=(tag,attrs,s)=>{
      const disk=tag==='circle',x=disk?attrs.cx:attrs.x+attrs.width/2,y=disk?attrs.cy:attrs.y+attrs.height/2;
      centers.set(centerKey(x,y),disk?[attrs.r*1.62,attrs.r*1.54]:[attrs.width*.93,attrs.height*.9]);
      if(disk)rings.push(attrs);
      return shape(tag,attrs,style(s,true));
    };
    function segment(x1,y1,x2,y2,s,arrow){
      const st=style(s);
      const n=shape('line',{x1,y1,x2,y2},st);
      const item={x1,y1,x2,y2,st,n};
      strokes.push(item);
      if(arrow){
        if(x1===x2&&y1===y2)throw Error('paper: arrow needs distinct endpoints');
        item.tip=make('path',{'pointer-events':'none',fill:st.stroke||accent,opacity:st.opacity});
      }
      return n;
    }
    // Score a few sites from the destination back toward the middle. Keep arrowheads off nearby crossings and nodes.
    function settle(){
      const cap=strokes.length+rings.length<=240;
      const pointLine=(x,y,{x1,y1,x2,y2})=>{
        const dx=x2-x1,dy=y2-y1;
        const u=Math.max(0,Math.min(1,((x-x1)*dx+(y-y1)*dy)/(dx*dx+dy*dy||1)));
        return Math.hypot(x-x1-u*dx,y-y1-u*dy);
      };
      for(const item of strokes){
        if(!item.tip)continue;
        const {x1,y1,x2,y2,st,n,tip}=item;
        const L=Math.hypot(x2-x1,y2-y1),u=(x2-x1)/L,v=(y2-y1)/L;
        const r=Math.min((st.tip||10)/scale,L*.32);
        let loc=1,best=-Infinity;
        if(st.at!=null){
          if(!finite(st.at)||st.at<=0||st.at>1)throw Error('paper: arrow at must be in (0, 1]');
          loc=st.at;
        }else if(cap){
          for(const t of [1,.91,.83,.75,.67,.59,.51,.43,.35]){
            if(t*L<r)continue;
            const x=x1+u*(L*t-r*.52),y=y1+v*(L*t-r*.52);
            let space=r*1.1;
            for(const other of strokes)if(item!==other)space=Math.min(space,pointLine(x,y,other));
            for(const c of rings){
              const edge=Math.hypot(x-c.cx,y-c.cy)-c.r;
              const enters=Math.hypot(x1-c.cx,y1-c.cy)>c.r&&Math.hypot(x2-c.cx,y2-c.cy)<=c.r;
              space=Math.min(space,enters?edge:Math.abs(edge));
            }
            const score=space/r+.35*t;
            if(score>best){loc=t;best=score}
            if(space>r)break;
          }
        }
        const a=x1+u*L*loc,b=y1+v*L*loc;
        const length=Math.min(r,loc*L),x=a-u*length,y=b-v*length;
        if(loc===1){
          n.setAttribute('x2',x+u*length*.2);n.setAttribute('y2',y+v*length*.2);
        }
        tip.setAttribute('d','M'+a+' '+b+'L'+(x-v*length*.46)+' '+(y+u*length*.46)+'L'+(x+v*length*.46)+' '+(y-u*length*.46)+'Z');
      }
    }
    if(typeof opts.drag==='function'){
      // Capture on the stable parent, so replacing the drawing during input does not interrupt a gesture.
      e.style.touchAction='none';e.style.cursor='crosshair';
      e.addEventListener('pointerdown',ev=>{
        if(!ev.isPrimary||ev.button!==0||ev.target.closest('[role=button]'))return;
        const inv=e.getScreenCTM().inverse(),id=ev.pointerId;
        const paint=p=>{
          if(p.pointerId!==id)return;
          const point=new DOMPoint(p.clientX,p.clientY).matrixTransform(inv);
          opts.drag(point.x,point.y,p);
        };
        const release=p=>{
          if(p.pointerId!==id)return;
          out.removeEventListener('pointermove',paint);
          out.removeEventListener('pointerup',finish);
          out.removeEventListener('pointercancel',release);
          out.removeEventListener('lostpointercapture',release);
        };
        const finish=p=>{release(p);paint(p)};
        out.setPointerCapture(id);
        out.addEventListener('pointermove',paint);
        out.addEventListener('pointerup',finish);
        out.addEventListener('pointercancel',release);
        out.addEventListener('lostpointercapture',release);
        paint(ev);
      });
    }
    // If full-size labels cannot fit at phone width, preserve the coordinate
    // system and let this drawing alone scroll. Never move a fixed anchor.
    function layoutText(){
      if(opts.layout===false||!labels.length)return;
      const clean=labels.filter(([n])=>n.parentNode===e&&!['dx','dy','transform'].some(a=>n.hasAttribute(a)));
      const first=settleLabels(e,labels,box,scale);
      if(!first || W>=720 || opts.drag || opts.view || opts.scroll===false || clean.length!==labels.length)return;
      const sizes=clean.map(([n])=>+n.getAttribute('font-size'));
      let previous=first,chosen=1;
      function resize(factor){
        e.style.width=W*factor+'px';e.setAttribute('width',W*factor);e.setAttribute('height',H*factor);
        clean.forEach(([n],i)=>{
          n.removeAttribute('dx');n.removeAttribute('dy');
          n.setAttribute('font-size',sizes[i]/factor);
        });
        return settleLabels(e,labels,box,scale*factor);
      }
      for(const width of [Math.max(W*1.24,394),Math.max(W*1.48,530),Math.max(W*1.75,710),890]){
        if(width<=W||width>940||H*width/W>950)continue;
        const current=resize(width/W);
        if(current<previous){chosen=width/W;previous=current}
        if(!current)break;
      }
      resize(chosen);
      if(chosen===1)return;
      const wrap=$('div','vf-paper-scroll'),port=$('div','vf-paper-port');
      const hint=tr('左右捲動查看完整圖','左右滚动查看完整图','Scroll horizontally for the full diagram');
      port.tabIndex=0;port.setAttribute('role','region');port.setAttribute('aria-label',hint);
      e.replaceWith(wrap);port.append(e);wrap.append($('small','vf-paper-guide',hint),port);
    }
    const polar=(cx,cy,r,degrees)=>{
      if(![cx,cy,r,degrees].every(finite))throw Error('polar: use finite coordinates and degrees');
      const a=degrees*Math.PI/180;
      return [cx+r*Math.cos(a),cy+r*Math.sin(a)];
    };
    // Draw a part in local coordinates. Keep label fitting and arrow placement local too.
    function within(parent,paint,mask=false){
      if(typeof paint!=='function')throw Error('paper: expected a drawing callback');
      const outer=[group,cutting,strokes,rings,centers];
      group=parent;cutting=cutting||mask;strokes=[];rings=[];centers=new Map();
      try{paint(api);if(!cutting)settle()}
      finally{[group,cutting,strokes,rings,centers]=outer}
      return parent;
    }
    const api={
      polar,bearing,joint,slide,sweep,
      trace:(fn,start,end,s={})=>{
        const n=s?.steps??160;
        if(typeof fn!=='function'||!finite(start)||!finite(end)||!Number.isInteger(n)||n<1||n>4096)
          throw Error('trace: expected a function, finite endpoints and 1 to 4096 steps');
        let move=true;
        const path=[];
        for(let i=0;i<=(start===end?0:n);i++){
          const t=i===0?start:i===n?end:start+(end-start)*i/n;
          const p=fn(t);
          if(p===null){move=true;continue}
          if(!Array.isArray(p)||p.length!==2||!p.every(finite))
            throw Error('trace: expected [x,y] or null at '+t);
          path.push((move?'M':'L')+p[0]+' '+p[1]);
          move=false;
        }
        return path.length?shape('path',{d:path.join(' ')},style(s)):null;
      },
      turn:(cx,cy,deg,paint)=>{
        if(![cx,cy,deg].every(finite))throw Error('turn: expected x, y, degrees, callback');
        return within(make('g',{transform:'translate('+cx+' '+cy+') rotate('+deg+')'}),paint);
      },
      arc:(cx,cy,r,start,end,s={})=>{
        const span=end-start;
        if(!(r>0)||!finite(span)||Math.abs(span)>360)throw Error('arc: expected positive radius and a sweep within one turn');
        const point=a=>polar(cx,cy,r,a).join(' ');
        let path='M'+point(start);
        const count=Math.ceil(Math.abs(span)/180);
        for(let i=1;i<=count;i++)path+='A'+r+' '+r+' 0 0 '+Number(span>0)+' '+point(start+span*i/count);
        if(s.sector)path+='L'+cx+' '+cy+'Z';
        return shape('path',{d:path},style(s));
      },
      cut:(body,holes)=>{
        if(cutting)throw Error('cut: nested removal is not supported');
        const id='vf-cut-'+(++maskSerial);
        const span=4*Math.max(w,h,Math.abs(box[0]),Math.abs(box[1]),box[2],box[3]);
        const frame={x:-span,y:-span,width:2*span,height:2*span};
        const mask=make('mask',{id,maskUnits:'userSpaceOnUse',...frame},make('defs'));
        make('rect',{...frame,fill:'white'},mask);
        within(mask,holes,true);
        return within(make('g',{mask:'url(#'+id+')'}),body);
      },
      svg:e,scale,settle,
      layout:layoutText,
      line:(x1,y1,x2,y2,s)=>segment(x1,y1,x2,y2,s,false),
      // Two-ended measurement in drawing coordinates; text and arrowheads keep screen size.
      dim:(x1,y1,x2,y2,label,styleOpts={})=>{
        if(![x1,y1,x2,y2].every(finite))throw Error('dim: use numeric endpoints');
        const len=Math.hypot(x2-x1,y2-y1);
        if(!len)throw Error('dim: endpoints must be distinct');
        const dx=(x2-x1)/len,dy=(y2-y1)/len;
        const ink=styleOpts.stroke||color;
        const spec={width:1.25,stroke:ink,at:1,tip:7,...styleOpts};
        const u=(x1+x2)/2,v=(y1+y2)/2;
        segment(u,v,x1,y1,spec,true);
        segment(u,v,x2,y2,spec,true);
        const size=styleOpts.size||13;
        const msg=String(label??num(len));
        const half=(measure(msg,size)+10)/(2*scale);
        const vertical=Math.abs(dy)>.7;
        const side=styleOpts.side===-1?-1:1;
        const px=Math.max(box[0]+half,Math.min(box[0]+box[2]-half,u+(vertical?side*half:0)));
        const py=Math.max(box[1]+10/scale,Math.min(box[1]+box[3]-10/scale,v-(vertical?0:side*12/scale)));
        const labelNode=shape('text',{x:px,y:py,'text-anchor':'middle','dominant-baseline':'central',
          'font-size':size/scale,'font-weight':600,'paint-order':'stroke'},
          {fill:ink,stroke:opts.background||'var(--background)',width:4});
        labelNode.textContent=msg;labels.push([labelNode,false]);return labelNode;
      },
      arrow:(x1,y1,x2,y2,s)=>segment(x1,y1,x2,y2,s,true),
      circle:(cx,cy,r,s)=>remember('circle',{cx,cy,r},s),
      rect:(x,y,width,height,s)=>remember('rect',{x,y,width,height,rx:s?.rx},s),
      path:(d,s)=>shape('path',{d},style(s)),
      polygon:(points,s)=>shape('polygon',{points:points.map(p=>p.join(',')).join(' ')},style(s,true)),
      text:(x,y,t,s)=>{
        const st=style(s,true);
        let size=st.size??13;
        // A centered label and the shape just drawn share a position, but text uses screen pixels.
        const region=centers.get(centerKey(x,y));
        if(st.fit!==false&&region&&(st.anchor??'middle')==='middle'){
          const [cw,ch]=region.map(v=>v*scale);
          const limit=Math.min(ch,(cw-2)*size/Math.max(1,measure(t,size)));
          size=Math.min(size,Math.max(10,Math.floor(limit*2)/2));
        }
        const n=shape('text',{x,y,'font-size':size/scale,'font-weight':st.weight??500,
          'text-anchor':st.anchor||'middle','dominant-baseline':'central'},{...st,text:String(t)});
        n.textContent=t;
        if(group===e)labels.push([n,!!region||st.fixed||st.fit===false||!!st.click]);
        if(!st.click)n.setAttribute('pointer-events','none');
        return n;
      }
    };
    return api;
  }

  // Keep table data as text. The original index follows its record through sorting.
  function dataTable(headers,rows,opts={},memory={}){
    if(!Array.isArray(headers)||!headers.length||!Array.isArray(rows)||rows.some(r=>!Array.isArray(r)||r.length!==headers.length))
      throw Error('table: expected a header list and equally sized rows');
    const box=$('div','vf-table-box'),table=$('table','vf-table');
    const hint=$('span','vf-table-hint');
    hint.hidden=true;
    if(opts.caption)table.createCaption().textContent=opts.caption;
    // Scrolling is only discoverable after layout on platforms that hide scrollbars.
    const scrollHint=()=>{
      if(!box.isConnected)return;
      hint.remove();
      if(!opts.caption)table.deleteCaption();
      const x=box.scrollWidth>box.clientWidth+1,y=box.scrollHeight>box.clientHeight+1;
      if(!x&&!y){box.removeAttribute('tabindex');return}
      box.tabIndex=0;
      hint.textContent=x&&y?tr('雙向捲動查看更多','双向滚动查看更多','Scroll for more'):
        x?tr('左右捲動查看更多欄','左右滚动查看更多列','Scroll for more columns'):
          tr('上下捲動查看更多列','上下滚动查看更多行','Scroll for more rows');
      hint.hidden=false;
      table.createCaption().append(hint);
    };
    const head=table.createTHead().insertRow(),body=table.createTBody();
    const key=JSON.stringify(headers);
    if(headers.length>=5 || headers.some(h=>/[a-z]{9}/i.test(h)))table.classList.add('vf-compact-records');
    if(memory.key!==key||!opts.sort)Object.assign(memory,{key,by:-1,direction:1});
    let {by,direction}=memory;
    const size=opts.pageSize;
    if(size!=null&&(!Number.isInteger(size)||size<1))throw Error('table: pageSize must be a positive integer');
    const searchable=!!opts.search, facet=opts.filters;
    const tools=$('div','vf-find'), tally=$('span','vf-match-count'), fields=[];
    const terms=s=>String(s??'').normalize('NFKC').toLocaleLowerCase();
    const indexed=searchable?rows.map(row=>terms(row.join(' '))):[];
    const marker=JSON.stringify(opts.pageKey);
    const scope=JSON.stringify([key,marker,searchable,facet]);
    if(memory.scope!==scope)Object.assign(memory,{scope,page:1,query:'',picks:{}});
    const refresh=()=>{memory.page=1;box.scrollTop=0;draw()};
    function addField(field,label) {
      const wrap=$('label');
      wrap.append($('span','',label),field);tools.append(wrap);fields.push(field);
    }
    const input=$('input','form-control');
    if(searchable){
      input.type='search';input.value=memory.query;input.autocomplete='off';
      input.oninput=()=>{memory.query=input.value;refresh()};
      addField(input,tr('搜尋全部欄位','搜索全部字段','Search all fields'));
    }
    const filters=facet===true?headers.map((_,k)=>k):facet||[];
    if(!Array.isArray(filters)||filters.some(i=>!Number.isInteger(i)||i<0||i>=headers.length))
      throw Error('table: filters must be true or a list of column indices');
    for(const k of new Set(filters)){
      const items=[...new Set(rows.map(row=>String(row[k]??'')).filter(Boolean))];
      if(facet===true && (items.length<2||items.length>Math.min(10,rows.length/2)||items.some(v=>v.length>28))){
        delete memory.picks[k];continue;
      }
      if(!items.includes(memory.picks[k]))delete memory.picks[k];
      const select=$('select','form-select');
      select.add(new Option(tr('全部','全部','All'),''));
      for(const item of items)select.add(new Option(item,item));
      select.value=memory.picks[k]||'';
      select.onchange=()=>{memory.picks[k]=select.value;refresh()};
      addField(select,headers[k]);
    }
    const filterable=!!fields.length;
    const clear=$('button','btn',tr('清除','清除','Clear'));
    if(filterable){
      table.classList.add('vf-records');
      tally.setAttribute('role','status');
      clear.type='button';
      clear.onclick=()=>{
        fields.forEach(field=>{field.value=''});
        Object.assign(memory,{query:'',picks:{}});
        refresh();fields[0].focus({preventScroll:true});
      };
      tools.append(clear,tally);
    }
    const nav=$('div','vf-table-pages');
    let pages=1;
    if(!memory.page||marker!==memory.marker)Object.assign(memory,{page:1,marker});
    const prev=$('button','','←'),next=$('button','','→'),caption=$('span');
    prev.type=next.type='button';
    prev.setAttribute('aria-label',tr('上一頁','上一页','Previous page'));
    next.setAttribute('aria-label',tr('下一頁','下一页','Next page'));
    caption.setAttribute('aria-live','polite');
    const turn=delta=>{
      memory.page+=delta;
      draw();
      if(prev.disabled)next.focus({preventScroll:true});
      else if(next.disabled)prev.focus({preventScroll:true});
    };
    prev.onclick=()=>turn(-1);next.onclick=()=>turn(1);
    const buttons=[];
    const compare=new Intl.Collator(document.documentElement.lang||undefined,{numeric:true,sensitivity:'base'});
    const draw=()=>{
      const query=searchable?terms(memory.query).trim().split(/\s+/u).filter(Boolean):[];
      const picks=filterable?Object.entries(memory.picks).filter(([,v])=>v):[];
      const numbers=rows.map((_,i)=>i).filter(i=>
        query.every(s=>indexed[i].includes(s))&&picks.every(([k,v])=>String(rows[i][k]??'')===v));
      pages=size?Math.max(1,Math.ceil(numbers.length/size)):1;
      memory.page=Math.max(1,Math.min(memory.page,pages));
      nav.hidden=pages<=1;
      if(filterable){
        clear.disabled=!memory.query&&!picks.length;
        tally.textContent=numbers.length+' / '+rows.length;
      }
      if(by>=0){
        const numeric=v=>typeof v==='number'?v:Number(String(v).replace(/[,％%]/g,''));
        numbers.sort((i,j)=>{
          const a=rows[i][by],b=rows[j][by];
          if(a==null||b==null)return Number(a==null)-Number(b==null);
          const x=numeric(a),y=numeric(b);
          return (finite(x)&&finite(y)?x-y:compare.compare(a,b))*direction;
        });
      }
      body.replaceChildren();
      if(pages>1){
        caption.textContent=memory.page+' / '+pages;
        prev.disabled=memory.page<=1;next.disabled=memory.page>=pages;
        box.scrollTop=0;
      }
      const shown=pages>1?numbers.slice((memory.page-1)*size,memory.page*size):numbers;
      if(!numbers.length&&filterable){
        const empty=body.insertRow().insertCell();
        empty.colSpan=headers.length;empty.textContent=tr('沒有相符項目','没有匹配项','No matches');
      }
      shown.forEach(i=>{
        const tr=body.insertRow();
        const active=i===opts.index;
        rows[i].forEach((v,k)=>{
          const cell=tr.insertCell();
          if(filterable||table.classList.contains('vf-compact-records'))cell.dataset.field=headers[k];
          if(filterable && String(v??'').length>24)cell.classList.add('vf-long-value');
          if(!k&&typeof opts.select==='function'){
            const b=$('button','',v??noData);b.type='button';
            b.setAttribute('aria-pressed',String(active));
            b.onclick=ev=>{ev.stopPropagation();opts.select(i,rows[i])};
            tr.onclick=()=>opts.select(i,rows[i]);tr.dataset.action='select';
            cell.append(b);
          }else cell.textContent=v??noData;
        });
        if(active)tr.className='is-chosen';
      });
      buttons.forEach((b,i)=>{
        const sel=by===i;
        b.parentElement.setAttribute('aria-sort',sel?(direction===1?'ascending':'descending'):'none');
        b.textContent=headers[i]+(sel?(direction===1?' ↑':' ↓'):'');
      });
      scrollHint();
    };
    headers.forEach((h,i)=>{
      const th=$('th');th.scope='col';head.append(th);
      if(!opts.sort){th.textContent=h;return}
      const b=$('button','',h);b.type='button';th.append(b);buttons.push(b);
      b.onclick=()=>{direction=by===i?-direction:1;by=i;Object.assign(memory,{by,direction,page:1});draw()};
    });
    box.refreshHint=scrollHint;
    box.append(table);draw();
    if(opts.maxHeight){box.style.maxHeight=opts.maxHeight+'px';box.tabIndex=0}
    if(pages<=1&&!filterable)return box;
    const outer=$('div');
    if(filterable)outer.append(tools);
    nav.append(prev,caption,next);outer.append(box,nav);
    return outer;
  }

  // Multiple panels use one numeric control and identical horizontal scales.
  function readCursor(el,key,cfg,state,out,update){
    const spec=cfg.controls?.[key];
    if(!spec||!finite(spec[1])||!el.X)throw Error('cursor: use the key of a numeric control');
    const X=el.X, at=X(state[key]);
    const strip=svgElement('rect',{x:at-15,y:0,width:30,height:el.getAttribute('height'),fill:'transparent','aria-hidden':'true'});
    function svgElement(tag,attrs){
      const n=document.createElementNS(el.namespaceURI,tag);
      for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));
      el.append(n);return n;
    }
    strip.style.touchAction='none';el.style.cursor='ew-resize';el.style.touchAction='pan-y';
    strip.addEventListener('touchstart',ev=>{if(ev.cancelable)ev.preventDefault()},{passive:false});
    el.addEventListener('pointerdown',ev=>{
      if(!ev.isPrimary||ev.button!==0||ev.target.closest('.vf-handle'))return;
      const inv=el.getScreenCTM().inverse(),id=ev.pointerId,x0=X(spec[1]),dx=X(spec[2])-x0;
      function move(p){
        if(p.pointerId!==id)return;
        const x=new DOMPoint(p.clientX,p.clientY).matrixTransform(inv).x;
        state[key]=Math.max(spec[1],Math.min(spec[2],spec[1]+(x-x0)/dx*(spec[2]-spec[1])));
        update();
      }
      function release(p){
        if(p.pointerId!==id)return;
        out.removeEventListener('pointermove',move);
        out.removeEventListener('pointerup',finish);
        out.removeEventListener('pointercancel',release);
        out.removeEventListener('lostpointercapture',release);
      }
      function finish(p){release(p);move(p)}
      out.setPointerCapture(id);
      out.addEventListener('pointermove',move);
      out.addEventListener('pointerup',finish);
      out.addEventListener('pointercancel',release);
      out.addEventListener('lostpointercapture',release);
      move(ev);
    });
  }
  function traces(width,opts,cfg,state,out,update){
    const {cursor,series,precision=2}=opts;
    const control=cfg.controls?.[cursor];
    if(!control||!finite(control[1])||!finite(control[2])||control[2]<=control[1]||
       !series?.length||!series.every(s=>typeof s.fn==='function')||!Number.isInteger(precision)||precision<0||precision>10)
      throw Error('traces: give a cursor slider key, one fn per series and 0–10 decimal places');
    const x=[control[1],control[2]],focus=state[cursor];
    const cards=$('div','vf-traces');
    const values=series.map((s,i)=>{
      const y=s.fn(focus);
      if(y!=null&&!finite(y))throw Error('traces: each fn needs to return a finite value or null');
      const value=y==null?noData:opts.format?opts.format(y,i):(Math.abs(y)<.5*Math.pow(10,-precision)?0:y).toFixed(precision)+(s.unit??opts.unit??'');
      const color=s.color||tone(i);
      const heading=$('header'),title=$('strong','',s.name??String(i+1));
      title.style.color=color;heading.append(title,$('span','',value));
      const row=$('div','vf-trace');
      const item={samples:opts.samples??480,...s,color},point={points:finite(y)?[[focus,y]]:[],color,radius:4.5,line:false};
      const graph={x,y:s.y||opts.y,focus,series:[item,point],height:opts.height||136,
        title:s.name||cfg.title,xTicks:opts.xTicks,xFormat:opts.xFormat,
        yTicks:s.yTicks||opts.yTicks,yFormat:s.yFormat||opts.yFormat};
      return {row,heading,graph};
    });
    // Calibrate the gutter once per panel, allowing different vertical ranges.
    const rendered=values.map(({graph})=>plot(width,graph));
    const gutter=Math.max(...rendered.map(g=>g.X?g.X(x[0]):0));
    values.forEach(({row,heading,graph},i)=>{
      const original=rendered[i];
      const el=original.X&&Math.abs(original.X(x[0])-gutter)<.01?original:plot(width,{...graph,minLeft:gutter});
      if(el.X)readCursor(el,cursor,cfg,state,out,update);
      row.append(heading,el);cards.append(row);
    });
    return cards;
  }

  // Small multiples in one Cartesian coordinate system. Keep values in domain units.
  function profiles(width,config,out){
    const {items,unit=''}=config;
    if(!Array.isArray(items)||!items.length)throw Error('profiles: supply items');
    let minX=Infinity,minY=Infinity,maxX=-Infinity,maxY=-Infinity;
    for(const {points,level} of items){
      if(!Array.isArray(points)||points.length<3||level!=null&&!finite(level))throw Error('profiles: supply polygons and optional numeric levels');
      for(const [x,y] of points){
        if(!finite(x)||!finite(y))throw Error('profiles: expected [x,y]');
        minX=Math.min(x,minX);maxX=Math.max(x,maxX);
        minY=Math.min(y,minY);maxY=Math.max(y,maxY);
      }
    }
    const dx=maxX-minX,dy=maxY-minY;
    if(!(dx>0&&dy>0))throw Error('profiles: a nonempty coordinate range is required');
    if(config.minWidth!=null&&(!finite(config.minWidth)||config.minWidth<=0))throw Error('profiles: minWidth must be positive');
    const n=items.length, gap=width>500?18:8;
    const columns=Math.min(n,Math.max(1,Math.floor((width+gap)/((config.minWidth??88)+gap))));
    const W=Math.floor((width-gap*(columns-1))/columns);
    const ratio=Math.min(Math.max(1,W-15)/dx,Math.min(325,Math.max(145,W*1.35))/dy);
    const H=Math.max(46,Math.ceil(dy*ratio+18)),X=x=>W/2+(x-(minX+maxX)/2)*ratio;
    const Y=y=>H-9-(y-minY)*ratio;
    const base=$('div','vf-profiles');
    base.style.gridTemplateColumns='repeat('+columns+',minmax(0,1fr))';base.style.gap='10px '+gap+'px';
    const ink='var(--foreground)';
    items.forEach(({name,points,level,stats,fill,stroke},k)=>{
      const title=String(name??k+1);
      const block=$('figure'),caption=$('figcaption','',title);
      const surface=level==null?'':tr('水平線','水平线','Level')+' '+num(level)+unit;
      const d=paper(W,W,H,{label:[title,surface].filter(Boolean).join(' · ')},base);
      const hull=points.map(([x,y])=>[X(x),Y(y)]);
      const h=d.polygon(hull,{stroke:'none',fill:'var(--muted)'});
      h.dataset.profile='outline';
      if(level!=null&&level>minY){
        const liquid=fill||tone(0),clip=Math.max(minY,Math.min(maxY,level)),top=Y(clip);
        const intersections=[],polygon=[];
        let a=hull.at(-1);
        for(const b of hull){
          const inside=b[1]>=top;
          if((a[1]>=top)!==inside){
            const t=(top-a[1])/(b[1]-a[1]),x=a[0]+t*(b[0]-a[0]);
            polygon.push([x,top]);intersections.push(x);
          }
          if(inside)polygon.push(b);
          a=b;
        }
        if(polygon.length>=3&&polygon.some(p=>p[1]>top)){
          const body=d.polygon(polygon,{fill:liquid,stroke:'none',opacity:.7});
          body.dataset.profile='fill';
          intersections.sort((a,b)=>a-b);
          for(let i=0;i<intersections.length-1;i+=2){
            if(intersections[i+1]-intersections[i]>.1)d.line(intersections[i],top,intersections[i+1],top,{stroke:liquid,width:2.1});
          }
        }
      }
      d.polygon(hull,{fill:'none',stroke:stroke||ink,width:1.55});
      block.append(caption,d.svg);
      if(stats?.length)block.append(values(stats));
      base.append(block);
    });
    out.append(base);
    return base;
  }

  // Opt in with a stable name. Serialize only control values, never arbitrary scene data.
  function sceneMemory(cfg,state,controls) {
    if (!cfg.remember) return null;
    const entries=Object.entries(cfg.controls||{});
    if (typeof cfg.remember!=='string' || !entries.length)
      throw Error('scene: remember requires a distinct name and controls');
    const key='visualize:scene:'+location.pathname+location.search+'#'+cfg.remember;
    const schema=entries.map(([k,def])=>[k,def.slice(0,5)]);
    const read=()=>({schema,values:entries.map(([k])=>state[k])});
    const initial=JSON.stringify(read());
    const valid=(v,[,a,b,n,step])=>{
      if (!Array.isArray(a)) return finite(v) && v>=a && v<=b;
      const ok=i=>Number.isInteger(i)&&i>=0&&i<a.length;
      return !Array.isArray(b)?ok(v):Array.isArray(v)&&v.every(ok)&&new Set(v).size===v.length&&
        v.length<=(n??a.length)&&v.length>=(step??0);
    };
    const unavailable=()=>{
      if (controls.querySelector('.vf-save-error')) return;
      const status=$('span','vf-note vf-save-error',tr('無法儲存，僅保留至關閉頁面。','无法保存，仅保留至关闭页面。','Storage unavailable. Changes last until this page closes.'));
      status.setAttribute('role','status');controls.append(status);
    };
    try {
      const raw=localStorage.getItem(key);
      if (raw && raw.length<=16384) {
        let old;
        try {old=JSON.parse(raw)} catch {}
        if (Array.isArray(old?.values) && JSON.stringify(old.schema)===JSON.stringify(schema) &&
            old.values.length===entries.length && old.values.every((v,i)=>valid(v,entries[i][1])))
          entries.forEach(([k],i)=>{state[k]=old.values[i]});
      }
    } catch { unavailable() }
    return ()=>{
      try {
        const data=JSON.stringify(read());
        if (data===initial) localStorage.removeItem(key);
        else if (data.length<=16384) localStorage.setItem(key,data);
        else unavailable();
      } catch { unavailable() }
    };
  }

  function nextTick(value,lo,hi,step,dir){
    const tick=(value-lo)/step;
    const next=dir>0?Math.floor(tick+1e-8)+1:Math.ceil(tick-1e-8)-1;
    return Math.min(hi,Math.max(lo,lo+next*step));
  }
  // Keep the full-width track. All other input paths feed the same native range.
  function precisionSlider(label,input,clockEntry){
    const wrap=$('div','vf-slider'),adjust=$('div','vf-adjust'),output=$('output');
    const lo=+input.min;
    let step=+input.step,hi,last;
    const reading=$('button','vf-reading'),status=$('small','vf-range-status');
    status.setAttribute('role','status');
    wrap.setAttribute('role','group');wrap.setAttribute('aria-label',label);
    input.setAttribute('aria-label',label);input.dataset.vizProbe='range';
    reading.type='button';reading.append(output);
    reading.title=tr('點選讀值直接輸入','点击读值直接输入','Click to enter a value');
    function set(value){
      if(input.disabled||value===input.valueAsNumber)return;
      input.value=value;
      input.dispatchEvent(new Event('input',{bubbles:true}));
    }
    function nudge(dir,name){
      const btn=$('button','vf-nudge',dir>0?'+':'−');
      btn.type='button';btn.setAttribute('aria-label',name+label);
      btn.onclick=()=>{
        if(btn.getAttribute('aria-disabled')!=='true')set(nextTick(input.valueAsNumber,lo,last,step,dir));
      };
      return btn;
    }
    const less=nudge(-1,tr('減少','减少','Decrease ')),more=nudge(1,tr('增加','增加','Increase '));
    if(step>0)adjust.append(less,reading,more);
    else adjust.append(reading);
    wrap.append($('span','',label),adjust,input,status);
    reading.onclick=()=>{
      const editor=$('input','vf-entry');
      editor.setAttribute('aria-label',label);
      if(clockEntry){
        editor.inputMode='numeric';editor.value=output.value;editor.placeholder='HH:MM';
      }else{
        Object.assign(editor,{type:'number',inputMode:'decimal',min:lo,max:hi,step:step>0?step:'any',value:input.value});
      }
      const hint=clockEntry?.hint??lo+' – '+hi+(step>0?' · '+tr('步長 ','步长 ','Step ')+step:'');
      editor.title=hint;
      function close(apply,focus){
        let value=editor.valueAsNumber;
        if(clockEntry){
          try{value=clockEntry.parse(editor.value.trim().replace(/^(\d{1,2})(\d{2})$/,'$1:$2'))}
          catch{value=NaN}
        }
        const tick=(value-lo)/step;
        const valid=value===input.valueAsNumber||finite(value)&&value>=lo&&value<=hi&&
          (!(step>0)||Math.abs(tick-Math.round(tick))<1e-7);
        if(apply&&!valid&&focus){
          status.textContent=hint;editor.setAttribute('aria-invalid','true');editor.select();return;
        }
        editor.onblur=null;editor.remove();status.textContent='';
        if(apply&&valid)set(value);
        if(focus)reading.focus({preventScroll:true});
      }
      editor.onkeydown=e=>{
        if(e.key==='Enter'||e.key==='Escape'){
          e.preventDefault();e.stopPropagation();close(e.key==='Enter',true);
        }
      };
      editor.oninput=()=>{editor.removeAttribute('aria-invalid');status.textContent=''};
      editor.onblur=()=>close(true,false);
      reading.after(editor);editor.focus({preventScroll:true});editor.select();
    };
    return {wrap,show(text){
      hi=+input.max;
      if(input.step!=='any')step=+input.step;
      last=step>0?lo+Math.floor((hi-lo)/step+1e-8)*step:hi;
      output.value=text;input.setAttribute('aria-valuetext',text);
      reading.setAttribute('aria-label',tr('編輯','编辑','Edit ')+label+' '+text);
      reading.disabled=input.disabled;
      const n=input.valueAsNumber;
      less.setAttribute('aria-disabled',String(input.disabled||n<=lo+step*1e-8));
      more.setAttribute('aria-disabled',String(input.disabled||n>=last-step*1e-8));
    }};
  }
  function scene(cfg, host) {
    const tables=[];
    // Retain the focused control on keyboard-driven redraws, including its scroll position.
    function display(out,frag){
      const mount=()=>{
        out.replaceChildren(frag);
        if(tables.length)out.querySelectorAll('.vf-table-box').forEach(box=>box.refreshHint?.());
      };
      const active=document.activeElement;
      if(!out.contains(active)){mount();return}
      const selector='button,[tabindex="0"]',nodes=[...out.querySelectorAll(selector)];
      const i=nodes.indexOf(active);
      const key=node=>node?.getAttribute('aria-label')||node?.textContent?.trim();
      const wrap=active.closest('.vf-table-box,.table-responsive');
      const top=wrap?.scrollTop,left=wrap?.scrollLeft;
      mount();
      if(i<0)return;
      const next=[...out.querySelectorAll(selector)];
      const target=key(active)===key(next[i])?next[i]:next.find(n=>key(n)===key(active));
      if(!target || target.disabled){
        if(active.dataset.vizProbe==='apply'){
          const btn=next.slice(i).find(e=>e.dataset.vizProbe==='apply'&&!e.disabled)
            ??next.findLast(e=>e.dataset.vizProbe==='apply'&&!e.disabled)??undoButton;
          btn?.focus({preventScroll:true});
        }
        return;
      }
      const restore=target.closest('.vf-table-box,.table-responsive');
      if(wrap&&restore){restore.scrollLeft=left;restore.scrollTop=top}
      target.focus({preventScroll:true});
    }
    const {root,controls,out}=frame(cfg,host), state={...cfg.initial}, sync=[];
    // Named stops may fall between two ordinary drag steps. Never round a requested pose.
    const stops=new Map();
    function rememberStop(key,value){if(finite(value)&&finite(cfg.controls?.[key]?.[1]))stops.set(key,value)}
    const draw=()=>{
      if(!out.clientWidth)return;
      const width=out.clientWidth,frag=document.createDocumentFragment(),papers=[];
      let slot=0;
      const makeUI=(width,frag,nested=false)=>{
        const ui={
          panels:(entries,render)=>{
            if(nested||!Array.isArray(entries)||!entries.length||typeof render!=='function')
              throw Error('panels: use a nonempty list and (entry, panel, index) => …, one level only');
            const grid=$('div','vf-split-panel'),gap=18;
            const n=Math.min(entries.length,Math.max(1,Math.floor((width+gap)/300)),3);
            const columnWidth=Math.floor((width-(n-1)*gap)/n);
            grid.style.gridTemplateColumns='repeat('+n+',minmax(0,1fr))';
            entries.forEach((entry,i)=>{
              const cell=$('section','vf-panel');
              const title=typeof entry==='string'?entry:entry?.title;
              if(title)cell.append($('h2','',title));
              render(entry,makeUI(columnWidth,cell,true),i);
              grid.append(cell);
            });
            frag.append(grid);
          },
          check:rules=>{
            if(!rules||typeof rules!=='object'||Array.isArray(rules))
              throw Error('check: expected {label: boolean}');
            for(const [label,ok] of Object.entries(rules)){
              if(!label.trim()||typeof ok!=='boolean')throw Error('check: expected {label: boolean}');
              if(ok)continue;
              const flag=$('span');
              flag.hidden=true;flag.dataset.vizCheck=label.slice(0,120);
              frag.append(flag);
            }
          },
          actions:rows=>{
            if(!Array.isArray(rows))throw Error('actions: expected [[button label, state patch, disabled?, row label?],…]');
            const list=$('div','vf-actions');
            for(const row of rows){
              if(!Array.isArray(row)||typeof row[0]!=='string'||!row[0].trim())throw Error('actions: give each action a label');
              const [name,patch,disabled=false,detail]=row;
              if((!patch||typeof patch!=='object'||Array.isArray(patch))&&!disabled)
                throw Error('actions: pass a state patch as the second item');
              const button=$('button','btn',name);
              button.type='button';button.disabled=!!disabled;
              button.dataset.vizProbe='apply';
              const axis=typeof cfg.play==='string'?cfg.play:cfg.play?.key;
              if(!disabled&&axis&&Object.keys(patch).length===1&&finite(patch[axis]))
                button.dataset.vizStop=String(patch[axis]);
              button.onclick=()=>{
                stop();
                for(const [key,v] of Object.entries(patch))rememberStop(key,v);
                set(patch);
              };
              if(detail==null)list.append(button);
              else{
                const line=$('div','vf-action-line');
                button.setAttribute('aria-label',name+' · '+detail);
                line.append($('span','',detail),button);
                list.append(line);
              }
            }
            if(list.childElementCount)frag.append(list);
          },
          width, add:(...nodes)=>frag.append(...nodes),
          paper:(w,h,settings={})=>{
            const d=paper(width,w,h,{label:cfg.title,...settings},out);papers.push(d);frag.append(d.svg);return d;
          },
          table:(headers,rows,opts)=>{
            const memo=tables[slot++]??={};
            const grid=dataTable(headers,rows,opts,memo);
            frag.append(grid);return grid;
          },
          profiles:opts=>profiles(width,opts,frag),
          layers:opts=>layerStack(ui,opts,state),
          matrix:opts=>matrix(opts,frag),
          choices:(labels,selected,choose)=>{
            const group=$('div','vf-switch vf-options');
            labels.forEach((s,i)=>{
              const button=$('button','',s);button.type='button';
              button.setAttribute('aria-pressed',String(Array.isArray(selected)?selected.includes(i):i===selected));
              button.onclick=()=>choose(i,s);group.append(button);
            });
            frag.append(group);
          },
          stats:rows=>frag.append(values(rows)), split:rows=>frag.append(split(rows)),
          note:s=>frag.append($('p','vf-note',s)),
          svg:(height,markup,label)=>{const el=svg(width,height,markup,label||cfg.title);frag.append(el);return el},
          bars:opts=>frag.append(groups(opts.series?opts:prepareBars(opts))),
          cells:(data,opts)=>frag.append(cells(width,data,opts)),
          bands:opts=>frag.append(bands(width,opts)),
          traces:opts=>{const group=traces(width,opts,cfg,state,out,update);frag.append(group);return group},
          plot:opts=>{
            // A numeric pair list is a measurement, never a categorical sequence.
            const raw=opts.points;
            let reading;
            if(raw!=null){
              if(opts.series||!Array.isArray(raw)||!raw.length||raw.some(p=>!Array.isArray(p)||!finite(p[0])||(p[1]!==null&&!finite(p[1]))))
                throw Error('plot: points needs numeric [x,y] pairs, use null for a missing y; for multiple series use series only');
              const coordinates=[...new Set(raw.map(p=>p[0]))].sort((a,b)=>a-b);
              const labels=raw.length<=32;
              const xFormat=opts.xFormat??String;
              const formatY=opts.valueFormat??String;
              const xs=raw.map(p=>p[0]),ys=raw.filter(p=>p[1]!=null).map(p=>p[1]);
              const domain=(arr,pad)=>{
                const [a,b]=arr.reduce(([l,h],v)=>[Math.min(l,v),Math.max(h,v)],[Infinity,-Infinity]);
                const dx=a===b?Math.max(Math.abs(a)*.1,1):(b-a)*pad;
                return [a-dx,b+dx];
              };
              const points=raw.map(([x,y,s])=>[x,y,labels&&y!=null?s??formatY(y):null]);
              reading={coordinates,labels,xFormat,points};
              opts={...opts,pointText:labels,x:opts.x??domain(xs,.018),y:opts.y??(ys.length?domain(ys,.135):undefined),
                xTicks:opts.xTicks??(labels?coordinates:undefined), xFormat:labels?xFormat:opts.xFormat,
                series:[{points,line:opts.line===true,dots:true,color:opts.color}]};
            }
            if(opts.cursor)opts={...opts,focus:state[opts.cursor]};
            // Keep the point of interest distinct from the surrounding construction.
            // Reuse these choices in both the drawing and the key.
            if(opts.mark && opts.series?.length && !opts.markColor){
              const guide=opts.series.findIndex(s=>s.dash&&!s.color);
              const palette=guide>=0?[0,2,3,5]:[0,2,3,4,5];
              let n=0;
              opts={...opts,series:opts.series.map((s,i)=>{
                if(s.color)return s;
                const muted=i===guide;
                const index=muted?4:palette[n++%palette.length];
                return {color:tone(index),width:muted?1.6:2.4,...s};
              })};
            }
            const el=plot(width,{title:cfg.title,...opts}),wrap=$('div','vf-plot');
            if(opts.cursor)readCursor(el,opts.cursor,cfg,state,out,update);
            addHandles(el,opts.handles,cfg,state,out,update);
            if(opts.yLabel||opts.xLabel)wrap.append($('div','vf-axis-names',[opts.yLabel,opts.xLabel].filter(Boolean).join(' · ')));
            wrap.append(el);
            if((opts.legend??(!opts.schematic&&opts.axes!==false)) && opts.series?.some(s=>s.name))wrap.append(keyFor(opts.series));
            if(reading){
              const {coordinates,labels,xFormat,points}=reading;
              const complete=points.every(p=>p[1]!=null)&&
                el.querySelectorAll('.vf-point-label').length>=points.length&&
                coordinates.every(v=>[...el.querySelectorAll('.vf-axis[aria-label]')].some(n=>n.textContent===String(xFormat(v))))&&
                coordinates.length===points.length;
              if(el.X&&labels){
                const group=document.createElementNS(el.namespaceURI,'g');
                group.setAttribute('stroke','var(--muted-foreground)');
                group.setAttribute('stroke-dasharray','2 4');
                group.setAttribute('opacity','.45');
                for(const [x,y] of points)if(y!=null){
                  const l=document.createElementNS(el.namespaceURI,'path');
                  l.setAttribute('d','M'+el.X(x)+' '+el.Y(y)+'V'+el.Y(opts.y[0]));
                  group.append(l);
                }
                el.prepend(group);
              }
              // Preserve exact readings when nearby labels or missing data make the chart ambiguous.
              if(opts.table===true||(!complete&&opts.table!==false)){
                const headers=[opts.xLabel||'x',opts.yLabel||'y'];
                const data=raw.map(([x,y])=>[String(x),y==null?noData:String(y)]);
                wrap.append(dataTable(headers,data,{maxHeight:240}));
              }
              if(complete&&raw.length<=32){
                el.setAttribute('aria-label',[opts.label||cfg.title,opts.xLabel,opts.yLabel,...raw.map(p=>p[0]+', '+p[1])].filter(Boolean).join(' · '));
              }
            }
            frag.append(wrap);return el;
          },
          set
        };
        return ui;
      };
      cfg.draw({...state},makeUI(width,frag));
      papers.forEach(d=>d.settle());
      display(out,frag);
      papers.forEach(d=>d.layout());
    };
    let save;
    const showNames=cfg.groupLabels??(Object.values(cfg.controls||{}).filter(d=>Array.isArray(d[1])).length>1);
    const update=()=>{sync.forEach(fn=>fn());draw();save?.()};
    for(const [key,def] of Object.entries(cfg.controls||{})){
      const [label,a,b,init,step=1,suffix='']=def;
      if(Array.isArray(a)){
        const group=$('div','vf-switch');
        group.setAttribute('role','group');group.setAttribute('aria-label',label);
        const multi=Array.isArray(b);
        if(!multi&&a.length>8){
          const wrap=$('label','vf-select-label'),select=$('select','form-select');
          select.dataset.vizProbe='choice';select.setAttribute('aria-label',label);
          a.forEach((s,i)=>select.append(new Option(s,i)));
          state[key]=b??0;
          select.onchange=()=>{state[key]=select.selectedIndex;update()};
          sync.push(()=>{select.selectedIndex=state[key]});
          wrap.append($('span','vf-control-name',label),select);controls.append(wrap);
          continue;
        }
        if(!multi&&showNames)group.append($('span','vf-control-name',label));
        if(multi){
          if(!(b.every(i=>Number.isInteger(i)&&i>=0&&i<a.length)&&new Set(b).size===b.length)||
            (init!=null&&(!Number.isInteger(init)||init<1||b.length>init)))throw Error('scene: selected indices or choice limit invalid');
          const legend=$('span','vf-multi-label',label);
          group.append(legend);
        }
        state[key]=multi?b.slice():(b??0);
        a.forEach((s,i)=>{
          const button=$('button','',s);button.type='button';
          if(multi){
            const mark=$('input');mark.type='checkbox';mark.setAttribute('aria-label',s);
            const wrap=$('label','vf-multi');
            mark.onchange=()=>{
              const arr=state[key].filter(j=>j!==i);
              if(mark.checked&&arr.length<(init??Infinity))arr.push(i);
              if(arr.length>=(def[4]??0))state[key]=arr.sort((x,y)=>x-y);update();
            };
            sync.push(()=>{mark.checked=state[key].includes(i);mark.disabled=mark.checked?state[key].length<=(def[4]??0):state[key].length>=(init??Infinity)});
            wrap.append(mark,$('span','',s));group.append(wrap);return;
          }
          button.dataset.vizProbe='choice';
          button.onclick=()=>{state[key]=i;update()};
          sync.push(()=>button.setAttribute('aria-pressed',String(i===state[key])));
          group.append(button);
        });
        controls.append(group);
      }else{
        const input=$('input','form-range');
        Object.assign(input,{type:'range',min:a,max:b,step,value:init??a});
        const {wrap,show}=precisionSlider(label,input,cfg.clockEntry);
        if((typeof cfg.play==='string'?cfg.play:cfg.play?.key)===key)input.dataset.vizMotion='true';
        state[key]=input.valueAsNumber;
        sync.push(()=>{
          const requested=state[key];
          if(input.step==='any'&&step!=='any')input.step=step;
          input.value=requested;
          if(stops.has(key)&&stops.get(key)===requested&&requested>=a&&requested<=b&&
              Math.abs(input.valueAsNumber-requested)>1e-10*Math.max(1,Math.abs(requested))){
            input.step='any';
            input.value=requested;
          }else stops.delete(key);
          state[key]=input.valueAsNumber;
          const labelText=typeof suffix==='function'?String(suffix(state[key])):String(suffix);
          // A formatter may return just a pluralised unit, e.g. " weeks".
          const onlyUnit=/^\s+[^\d\s][^\d]*$/u.test(labelText);
          const formatted=typeof suffix!=='function'||onlyUnit?num(state[key],6)+labelText:labelText;
          show(formatted);
        });
        input.oninput=()=>{stops.delete(key);state[key]=input.valueAsNumber;update()};
        input.onkeydown=e=>{
          if(input.step!=='any'||!stops.has(key)||!finite(step))return;
          const dir={ArrowRight:1,ArrowUp:1,ArrowLeft:-1,ArrowDown:-1}[e.key];
          if(!dir)return;
          e.preventDefault();stop();
          state[key]=nextTick(state[key],a,b,step,dir);update();
        };
        controls.append(wrap);
      }
    }
    let undoButton,previous;
    function set(patch) {
      if(undoButton){
        // Only changes made through set/actions are reversible. A selection or slider
        // moved in the meantime stays put unless that very field is being restored.
        const delta=Object.keys(patch).filter(k=>!Object.is(state[k],patch[k]));
        if(!delta.length)return;
        previous=structuredClone(delta.map(k=>[k,Object.hasOwn(state,k),state[k]]));
        undoButton.disabled=false;
      }
      Object.assign(state,patch);update();
    }
    if(cfg.undo){
      const label=typeof cfg.undo==='string'?cfg.undo:tr('復原','撤销','Undo');
      undoButton=$('button','btn vf-undo',label);
      undoButton.type='button';undoButton.disabled=true;undoButton.dataset.vizProbe='undo';
      undoButton.onclick=()=>{
        if(!previous)return;
        for(const [k,had,value] of previous){
          if(had){rememberStop(k,value);state[k]=value}else delete state[k];
        }
        previous=null;undoButton.disabled=true;update();
      };
      controls.append(undoButton);
    }
    const initial=(cfg.reset || cfg.remember)?structuredClone(state):null;
    save=sceneMemory(cfg,state,controls);
    sync.forEach(fn=>fn());
    const unobserve=observe(out,draw);
    let stop=()=>{};
    if(initial){
      const button=$('button','btn vf-reset',typeof cfg.reset==='string'?cfg.reset:tr('重設','复位','Reset'));
      button.type='button';button.dataset.vizProbe='reset';
      button.onclick=()=>{
        stop();
        tables.length=0;
        previous=null;if(undoButton)undoButton.disabled=true;
        Object.keys(state).forEach(k=>delete state[k]);
        Object.assign(state,structuredClone(initial));update();
      };
      controls.append(button);
    }
    if(cfg.play){
      const k=typeof cfg.play==='string'?cfg.play:cfg.play.key;
      const binding=cfg.controls?.[k];
      if(!binding||!finite(binding[1])||!finite(binding[4]??1)||(binding[4]??1)<=0)
        throw Error('scene: play needs a numeric range with a positive step');
      const [,lo,hi,,step=1]=binding;
      const last=lo+Math.floor((hi-lo)/step+1e-8)*step;
      const set=value=>{state[k]=value;update()};
      stop=playback(controls,cfg.play,dir=>dir===1?state[k]>=last-step*1e-7:state[k]<=lo+step*1e-7,
        dir=>set(nextTick(state[k],lo,last,step,dir)),dir=>set(dir>0?lo:last));
    }
    if (cfg.followUp) {
      const button=$('button','btn vf-draft',cfg.followUpLabel || tr('帶回對話','带回对话','Continue in chat'));
      button.type='button';
      button.onclick=()=>{
        stop();
        globalThis.visualizeState.draft(typeof cfg.followUp==='function'?cfg.followUp({...state}):cfg.followUp);
      };
      controls.append(button);
    }
    const dispose=()=>{unobserve();(stop.dispose??stop)()};
    return {root,update,dispose,state};
  }
  function line(cfg,host){
    const {title,labels,series,unit='',target,extra}=cfg;
    const {root,out}=frame(cfg,host), n=labels.length;
    if(!n||!series.length||series.some(s=>s.data.length!==n||s.data.some(v=>v!=null&&!finite(v))))throw Error('line: labels and data lengths must match');
    const xs=cfg.positions??labels.map((_,i)=>i);
    if(xs.length!==n||xs.some((x,i)=>!finite(x)||(i&&x<=xs[i-1])))throw Error('line: positions must increase with labels');
    const at=new Map(xs.map((x,i)=>[x,i]));
    const mark=Array.isArray(cfg.mark)?[xs[cfg.mark[0]],...cfg.mark.slice(1)]:null;
    const marked=mark?series.findIndex(s=>s.data[cfg.mark[0]]===mark[1]):-1;
    const markColor=cfg.markColor||(marked>=0?(series[marked].color||tone(marked)):'var(--foreground)');
    let index=Math.max(0,Math.min(n-1,Number.isInteger(cfg.index)?cfg.index:n-1));
    const validISO=s=>{
      const m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s));
      if(!m)return false;
      return new Date(Date.UTC(+m[1],+m[2]-1,+m[3])).toISOString().slice(0,10)===s;
    };
    const dates=n>1&&labels.every((s,i)=>validISO(s)&&(!i||String(labels[i-1])<=String(s)));
    const axisName=typeof cfg.axis==='string'?cfg.axis:tr('選擇','选择','Select');
    const info=$('div','vf-line-info');
    let menu,select=null,dateInput=null,prevDay=null,nextDay=null;
    if(dates){
      menu=$('div','vf-line-pick');
      menu.append($('span','vf-line-axis',axisName));
      const row=$('div','vf-date-control');
      const step=(dir,label,path)=>{
        const b=$('button','vf-date-step');
        b.type='button';b.setAttribute('aria-label',label);b.title=label;
        b.innerHTML='<svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="'+path+'" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
        b.onclick=()=>choose(index+dir);row.append(b);return b;
      };
      prevDay=step(-1,tr('前一天','前一天','Previous day'),'M10 3.5 5.5 8l4.5 4.5');
      dateInput=$('input','form-control vf-line-date');
      dateInput.type='date';dateInput.min=labels[0];dateInput.max=labels[n-1];dateInput.value=labels[index];
      dateInput.setAttribute('aria-label',axisName);dateInput.dataset.vizProbe='line';
      dateInput.onchange=()=>{
        const value=dateInput.value;
        if(!validISO(value)){dateInput.value=labels[index];return;}
        const target=Date.parse(value+'T00:00:00Z');
        let best=0,bestDiff=Infinity;
        for(let i=0;i<n;i++){
          const diff=Math.abs(Date.parse(labels[i]+'T00:00:00Z')-target);
          if(diff<bestDiff){bestDiff=diff;best=i;}
        }
        dateInput.value=labels[best];
        choose(best);
      };
      row.append(dateInput);
      nextDay=step(1,tr('後一天','后一天','Next day'),'M6 3.5 10.5 8 6 12.5');
      menu.append(row);
    }else{
      menu=$('label');
      select=$('select','form-select');
      menu.append($('span','',axisName));
      labels.forEach((s,i)=>select.add(new Option(s,i)));
      menu.append(select);
      if(n===1)select.disabled=true;
      select.dataset.vizProbe='line';
    }
    menu.dataset.reading=labels[index];
    info.append(menu);
    const single=series.length===1,show=cfg.showValues??(single&&n<=8);
    const flat=[];
    if(cfg.flat){
      if(!single)throw Error('line: flat needs a single series');
      const data=series[0].data;
      for(let i=1;i<n;i++){
        if(!finite(data[i])||data[i]!==data[i-1])continue;
        const a=i-1;
        while(i+1<n&&data[i+1]===data[i])i++;
        flat.push([a,i,data[i]]);
      }
    }
    if(cfg.static&&!single)out.append(keyFor(series,true));
    const chart=$('div','vf-plot vf-line-plot'+(cfg.static?'':' is-interactive'));
    out.append(chart);
    if(!cfg.static)out.append(info);
    if(cfg.flat){
      const same=typeof cfg.flat==='string'?cfg.flat:tr('持平','持平','No change');
      for(const [a,b,v] of flat)out.append($('p','vf-horizontal',labels[a]+' – '+labels[b]+' · '+same+' · '+num(v,cfg.digits??6)+unit));
      if(!flat.length)out.append($('p','vf-note',tr('沒有相鄰相等值','没有相邻相等值','No equal consecutive readings')));
    }
    if(finite(target)){
      const name=cfg.targetName||tr('目標','目标','Target'), value=num(target)+unit;
      const label=name.replace(/\s/g,'').includes(value.replace(/\s/g,''))?name:name+' '+value;
      const targetKey=$('div','vf-note vf-target',label);
      out.append(targetKey);
    }
    const all=series.flatMap(s=>s.data).filter(finite);
    if(finite(target))all.push(target);
    if(!all.length||series.every(s=>s.data.every(v=>v==null))){
      chart.textContent=noData;
      if(select)select.disabled=true;
      if(dateInput){dateInput.disabled=true;prevDay.disabled=nextDay.disabled=true;}
      info.append(values(series.map((s,i)=>[s.name,noData,i,s.color,s.dash,s.symbol??i])));
      return {root,dispose:()=>{}};
    }
    const lo=all.reduce((a,v)=>Math.min(a,v)),hi=all.reduce((a,v)=>Math.max(a,v)),pad=(hi-lo||Math.abs(lo)||1)*.07;
    const domain=cfg.y||(Array.isArray(cfg.axis)?cfg.axis:[lo-pad,hi+pad]);
    if(domain.length!==2||domain[0]>lo||domain[1]<hi)throw Error('line: y must include all measurements and the target');
    if(cfg.difference&&series.length<2)throw Error('line: difference requires at least two series');
    function draw(w=chart.clientWidth){
      if(select)select.selectedIndex=index;
      if(dateInput){
        if(dateInput.value!==labels[index])dateInput.value=labels[index];
        prevDay.disabled=index<=0;
        nextDay.disabled=index>=n-1;
      }
      const current=series.map(s=>s.data[index]);
      const rows=series.map((s,i)=>[s.name,finite(current[i])?num(current[i],cfg.digits??6)+unit:noData,i,s.color,s.dash,s.symbol??i]);
      if(cfg.difference){
        const suffix=typeof cfg.difference==='string'?cfg.difference:unit;
        const [a,b]=current;
        const result=finite(a)&&finite(b)?signed(+(a-b).toPrecision(14),cfg.digits??6)+suffix:tr('無法計算','无法计算','Unavailable');
        rows.push([cfg.differenceLabel||series[0].name+' − '+series[1].name,result]);
      }
      if(extra) {
        const additions=extra(current,index);
        for(const extraRow of additions){
          const k=String(extraRow[0]).trim();
          const old=rows.find(row=>String(row[0]).trim()===k);
          if(old)old[1]=extraRow[1];
          else rows.push(extraRow);
        }
      }
      let readout=info.querySelector('dl');
      if(!readout)info.append(readout=values(rows));
      else readout.replaceChildren(...values(rows).children);
      if(cfg.compare==='first'){
        const suffix=/^[%％]$/.test(String(unit).trim())?tr(' 個百分點',' 个百分点',' pp'):unit;
        const cells=readout.querySelectorAll('dd');
        series.forEach((s,i)=>{
          const base=s.data[0],v=current[i];
          if(!finite(base)||!finite(v))return;
          const delta=signed(+(v-base).toPrecision(14),cfg.digits??6);
          const change=$('small','vf-delta',tr('較期初 ','较期初 ','vs start ')+delta+suffix);
          change.title=labels[0]+' · '+num(base,cfg.digits??6)+unit;
          cells[i].append(change);
        });
      }
      const p=plot(w,{
        axisSize:13, tickCount:6, height:Math.min(310,Math.max(230,w*.39)),
        title, y:domain, x:n===1?[xs[0]-1,xs[0]+1]:[xs[0],xs[n-1]], xTicks:xs,
        xFormat:x=>cfg.xFormat?cfg.xFormat(at.get(x)):labels[at.get(x)], unit, focus:cfg.static?undefined:xs[index],target,
        pointText:show||!!mark,mark,markColor,markSymbol:series[marked]?.symbol??marked,
        over:(X,Y)=>flat.map(([a,b,v])=>'<line class="vf-constant" x1="'+(X(xs[a])+3)+'" x2="'+(X(xs[b])-3)+'" y1="'+Y(v)+'" y2="'+Y(v)+'" stroke="'+tone(1)+'" stroke-width="3"/>').join(''),
        series:series.map((s,i)=>({points:s.data.map((v,i)=>{const p=[xs[i],v];p.isolated=!finite(s.data[i-1])&&!finite(s.data[i+1]);return p}),
          labels:show?s.data.map(v=>finite(v)?num(v,cfg.digits??6):null):undefined,
          name:s.name,dots:s.dots??n<=32,dash:s.dash,color:s.color,step:s.step,width:s.width??2.6,symbol:s.symbol??i}))
      });
      chart.replaceChildren(p);
      if(show&&single&&(p.querySelectorAll('.vf-point-label').length<series[0].data.filter(finite).length||
         p.querySelectorAll('text[aria-label]').length<n||cfg.static&&series[0].data.some(v=>v==null))){
        const key=$('div','vf-line-key');
        for(let i=0;i<n;i++){
          const v=series[0].data[i],pair=$('span');
          pair.append($('span','',labels[i]),$('strong','',finite(v)?num(v,cfg.digits??6)+unit:noData));
          key.append(pair);
        }
        chart.append(key);
      }
    }
    function choose(i){
      if(Number.isInteger(i)&&i>=0&&i<n&&i!==index){
        index=i;menu.dataset.reading=labels[i];draw();
        cfg.onSelect?.(i,series.map(s=>s.data[i]));
      }
    }
    if(select)select.onchange=()=>choose(select.selectedIndex);
    const point=e=>{
      const p=chart.firstElementChild;
      if(!p?.xAt)return;
      const x=p.xAt(e.clientX,e.clientY);
      if(!finite(x))return;
      let a=0,b=n-1;
      while(a<b){
        const mid=(a+b)>>1;
        if(x-xs[mid]<xs[mid+1]-x)b=mid;else a=mid+1;
      }
      choose(a);
    };
    if(!cfg.static){
      chart.onclick=point;
      chart.onpointermove=e=>{if(e.pointerType==='mouse')point(e)};
    }
    const dispose=observe(chart,draw);
    return {root,choose,dispose};
  }
  // A message diagram has one column per entity, one row per directed event.
  const glyphs={
      phone:'<rect x="15" y="2" width="22" height="35" rx="4"/><path d="M22 6h8M24 33h4"/><path d="M20 14h12M20 19h9M20 24h6" stroke="var(--viz-series-1)"/>',
      store:'<path d="M10 9v22c0 8 32 8 32 0V9"/><ellipse cx="26" cy="9" rx="16" ry="6"/><path d="M10 20c0 8 32 8 32 0" stroke="var(--viz-series-1)" fill="none"/>',
      server:'<rect x="6" y="5" width="40" height="13" rx="3"/><rect x="6" y="22" width="40" height="13" rx="3"/><path d="M12 11h3M12 28h3M30 11h10M30 28h10" stroke="var(--viz-series-1)"/>',
      stack:'<path d="M4 26l22 10 22-10M4 19l22 10 22-10" fill="none"/><path d="M4 13l22 10 22-10L26 3Z" fill="var(--accent)"/>',
      screen:'<rect x="4" y="4" width="44" height="26" rx="4"/><path d="M4 11h44M26 30v6M16 36h20"/><path d="M11 17h22M11 22h13" stroke="var(--viz-series-1)"/>'
    };
  // A compact directed graph for process, dependency and architecture diagrams.
  // In narrow containers layers run top-to-bottom, preserving the reading order.
  // Longest dependency path layout. Preserve input order within each rank.
  function graphRanks(links,allowLoops=false){
    const rows=[],info=new Map();
    for(const [a,b] of links){
      for(const n of [a,b])if(!info.has(n))info.set(n,{level:0,incoming:0,next:[]});
      info.get(a).next.push(b);info.get(b).incoming++;
    }
    // Separate feedback arcs for placement only. Rendering retains every directed link.
    const feedback=new Map();
    if(allowLoops){
      const visited=new Set(),active=new Set();
      const visit=n=>{
        if(visited.has(n))return;
        visited.add(n);active.add(n);
        const cur=info.get(n);
        cur.next=cur.next.filter(t=>{
          if(active.has(t)){
            feedback.set(n,2);if(!feedback.has(t))feedback.set(t,1);
            info.get(t).incoming--;return false
          }
          visit(t);return true;
        });
        active.delete(n);
      };
      for(const [n,i] of info)if(!i.incoming)visit(n);
      for(const n of info.keys())visit(n);
    }
    const queue=[...info.keys()].filter(n=>!info.get(n).incoming);
    for(const n of queue){
      const item=info.get(n);
      for(const c of item.next){
        const child=info.get(c);
        child.level=Math.max(child.level,item.level+1);
        if(--child.incoming===0)queue.push(c);
      }
    }
    if(queue.length!==info.size)throw Error('graph: cycles need explicit columns');
    for(const [n,{level}] of info)(rows[level]??=[]).push(n);
    if(feedback.size){
      // Keep feedback nodes near the return rail. Position children below their parents.
      const center=new Map();
      for(const row of rows){
        const parent=n=>{
          const points=links.filter(([a,b])=>b===n&&center.has(a)).map(([a])=>center.get(a));
          return points.length?points.reduce((a,b)=>a+b,0)/points.length:.5;
        };
        const key=new Map(row.map(n=>[n,parent(n)+.48*(feedback.get(n)||0)]));
        row.sort((a,b)=>key.get(a)-key.get(b));
        row.forEach((n,i)=>center.set(n,(i+.5)/row.length));
      }
    }
    return rows;
  }
  function graph(cfg,host){
    const {root,controls,out}=frame(cfg,host);
    const links=cfg.links||[], layers=cfg.columns??graphRanks(links,true), fixed=cfg.static===true;
    if(!Array.isArray(layers)||!layers.length||layers.some(c=>!Array.isArray(c)||!c.length))
      throw Error('graph: columns must be non-empty arrays of nodes');
    const nodes=new Map(), edges=[];
    for(const [layer,items] of layers.entries())for(const [i,raw] of items.entries()){
      const [name,type,detail]=typeof raw==='string'?[raw]:raw;
      if(!name||typeof name!=='string'||nodes.has(name))throw Error('graph: name each node with unique text');
      const button=$(fixed?'div':'button','vf-station');
      if(!fixed){button.type='button';button.dataset.vizProbe='node'}
      if(Object.hasOwn(glyphs,type)){
        button.innerHTML='<svg viewBox="0 0 52 40" width="40" height="31" aria-hidden="true"><g fill="var(--card)" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'+glyphs[type]+'</g></svg>';
      }
      button.append($('span','',name));
      button.title=name;
      const node={name,layer,i,detail,button};
      nodes.set(name,node);
      if(!fixed)button.onclick=()=>choose(name);
    }
    for(const [a,b,title=''] of links){
      if(!nodes.has(a)||!nodes.has(b))throw Error('graph: each link needs two existing node names');
      edges.push({a:nodes.get(a),b:nodes.get(b),title:String(title),long:nodes.get(b).layer-nodes.get(a).layer!==1});
    }
    const scroller=$('div','vf-scroll'),board=$('div','vf-graph'),status=$('div','vf-graph-detail');
    status.setAttribute('aria-live','polite');
    if(fixed){
      board.classList.add('vf-static');status.removeAttribute('aria-live');
      for(const n of nodes.values()){
        const next=edges.filter(e=>e.a===n);
        if(next.length>1&&(/[?？]$/.test(n.name)||next.every(e=>e.title)))n.button.dataset.decision='';
        if(!next.length)n.button.dataset.terminal='';
      }
    }
    scroller.append(board);out.append(scroller,status);
    // Direction headings opt into the overview without changing legacy graphs.
    const headings=cfg.directions;
    if(headings!=null&&(!Array.isArray(headings)||headings.length!==2||!headings.every(s=>typeof s==='string'&&s.trim())))
      throw Error('graph: directions needs two headings, incoming then outgoing');
    if(headings&&!fixed)board.dataset.directions='';
    let selected=cfg.selected===undefined?(headings?null:nodes.keys().next().value):cfg.selected;
    const all=!fixed&&(selected===null||headings)?$('button','btn vf-undo',tr('全圖','全图','Show all')):null;
    const fallback=$('ul','vf-graph-key');
    if(all){
      all.type='button';all.dataset.vizProbe='overview';
      all.onclick=()=>choose(null);
      controls.append(all,$('span','vf-note',tr('選節點查看連線方向','选节点查看连线方向','Select a node to inspect its links')));
    }
    const choose=(name,notify=true)=>{
      if(fixed)return;
      const center=nodes.get(name);
      if(!center&&!(all&&name===null))throw Error('graph: unknown selection');
      if(all)all.setAttribute('aria-pressed',String(!center));
      selected=name;
      const neighbors=new Set([center]);
      const caption=$('div'),list=$('ul');
      const groups=headings&&center?[new Map(),new Map()]:null;
      if(center)caption.append($('strong','',name));
      if(center?.detail)caption.append($('span','',center.detail));
      for(const edge of edges){
        const {a,b,title}=edge;
        const active=!center||a===center||b===center;
        const color=center?tone(a===center?0:1):tone(edge.back?1:0);
        if(edge.shape){
          edge.shape.setAttribute('color',active?color:'var(--muted-foreground)');
          edge.shape.setAttribute('opacity',active?'1':'.45');
          edge.shape.setAttribute('stroke-width',!center?'1.8':active?'2.2':'1.5');
          edge.shape.setAttribute('data-active',String(active));
          if(edge.label)edge.label.style.fill=!active?'var(--muted-foreground)':center?color:'';
        }
        if(!center||!active)continue;
        neighbors.add(a);neighbors.add(b);
        if(groups){
          // Keep parallel labels but list each neighbor once. Loops belong on both sides.
          for(const i of [0,1])if((i?a:b)===center){
            const neighbor=i?b:a;
            if(!groups[i].has(neighbor))groups[i].set(neighbor,new Set());
            if(title)groups[i].get(neighbor).add(title);
          }
          continue;
        }
        const item=$('li','',a.name+' → '+b.name);
        if(all){
          const direction=a===b?tr('自環','自环','Loop'):a===center?tr('傳出','传出','Outgoing'):tr('傳入','传入','Incoming');
          item.prepend($('b','',direction+'  '));
        }
        if(title)item.append($('span','',' · '+title));
        item.style.borderInlineStart='3px solid '+color;
        list.append(item);
      }
      for(const node of nodes.values()){
        const {button}=node;
        button.setAttribute('aria-pressed',String(node===center));
        button.classList.toggle('vf-related',neighbors.has(node));
        if(headings){
          button.classList.toggle('vf-incoming',node!==center&&!!groups?.[0].has(node));
          button.classList.toggle('vf-outgoing',node!==center&&!!groups?.[1].has(node));
        }
      }
      if(groups){
        const columns=$('div','vf-directions');
        groups.forEach((group,i)=>{
          const section=$('section'),items=$('ul');
          section.style.borderInlineStart='3px solid '+tone(1-i);
          section.append($('b','',headings[i]));
          for(const [neighbor,titles] of group){
            const entry=$('li','',neighbor.name);
            entry.dataset.neighbor=neighbor.name;
            if(titles.size)entry.append($('span','',' · '+[...titles].join(' / ')));
            items.append(entry);
          }
          section.append(group.size?items:$('span','vf-empty',tr('無','无','None')));
          columns.append(section);
        });
        status.replaceChildren(caption,columns);
      }else if(center)status.replaceChildren(caption,list);
      else status.replaceChildren(...(fallback.children.length?[fallback]:[]));
      if(notify)cfg.onSelect?.(name);
    };
    const draw=available=>{
      const n=layers.length,m=Math.max(...layers.map(c=>c.length));
      // Spend horizontal space where a branch actually has a label.
      const gaps=Array(n-1).fill(41);
      for(const {a,title,long} of edges){
        if(!long&&title)gaps[a.layer]=Math.max(gaps[a.layer],Math.min(152,Math.ceil(measure(title,13))+40));
      }
      const spaces=gaps.reduce((s,v)=>s+v,0);
      const nameSpace=Math.min(124,Math.max(78,...[...nodes.keys()].map(k=>Math.ceil(measure(k,13)*.74)+17)));
      const vertical=available<Math.max(440,spaces+n*nameSpace+12);
      const hasArt=[...nodes.values()].some(d=>d.button.querySelector('svg'));
      const h=hasArt?83:52,gap=68;
      const padding=!vertical?spaces:gap*(n-1);
      const offsets=[0];
      for(const space of gaps)offsets.push(offsets.at(-1)+(!vertical?space:gap));
      // Give the return trip its own outside margin. Reuse the lane for disjoint spans.
      const lanes=[];
      for(const e of edges){
        e.back=e.a.layer>e.b.layer;
        // A long bypass that merges on the right would cross the other inputs from the left.
        // Keep it on the merge side. Adjacent returns can use the same rail between ranks.
        e.far=e.back||e.b.layer>e.a.layer+1&&2*e.b.i+1>layers[e.b.layer].length;
        if(!e.far)continue;
        e.low=e.back?e.b.layer:e.a.layer+.25;
        e.high=e.back?e.a.layer:e.b.layer-.25;
        let k=lanes.findIndex(group=>group.every(other=>other.high<e.low||other.low>e.high));
        if(k<0)k=lanes.length;
        (lanes[k]??=[]).push(e);e.lane=k;
      }
      const side=edges.filter(e=>e.long&&!e.far).length;
      const firstRail=side?26+18*side:0;
      const lastRail=lanes.length?(vertical?24:42)+18*lanes.length:0,rail=firstRail+lastRail;
      const w=vertical?Math.min(162,Math.max(80,Math.floor((available-rail-12)/m-14))):
        Math.min(154,Math.max(75,(available-12-padding)/n));
      const along=vertical?h:w, across=vertical?w:h;
      const size=n*along+padding+12+(n===1?20:0);
      const cross=m*(across+14)+12+rail;
      const W=Math.ceil(Math.max(available,vertical?cross:size)),H=Math.ceil(vertical?size:cross);
      const length=vertical?H:W,span=vertical?W:H;
      const point=(u,v)=>vertical?[v,u]:[u,v], fmt=(u,v)=>point(u,v).join(' ');
      const start=(length-size)/2+6+along/2;
      for(const node of nodes.values()){
        const {i,layer,button}=node;
        node.u=start+layer*along+offsets[layer];
        node.v=(span+firstRail-lastRail)/2+(i-(layers[layer].length-1)/2)*(across+14);
        const [x,y]=point(node.u,node.v);
        Object.assign(button.style,{left:(x-w/2)+'px',top:(y-h/2)+'px',width:w+'px',height:h+'px'});
      }
      // Give each incoming and outgoing link its own port on a shared side.
      const ports=new Map();
      function reserve(node,edge,key,sign,other){
        if(!ports.has(node))ports.set(node,{'1':[],'-1':[]});
        ports.get(node)[sign].push({edge,key,position:edge.far?span+1:edge.long?-1:other.v});
      }
      for(const e of edges){
        const dir=Math.sign(e.b.layer-e.a.layer);
        e.side=e.a.layer===n-1&&n>1?-1:1;
        e.direct=e.back&&[e.a,e.b].every(n=>n.i+1===layers[n.layer].length);
        if(e.direct)for(const n of [e.a,e.b]){
          const peers=edges.filter(k=>k.back&&(k.a===n||k.b===n)).sort((x,y)=>(x.a.u+x.b.u)-(y.a.u+y.b.u));
          const i=peers.indexOf(e);
          e[n===e.a?'uFrom':'uTo']=n.u+(i-(peers.length-1)/2)*Math.min(along*.4,along*.7/Math.max(1,peers.length-1));
        }
        if(e.direct)continue;
        reserve(e.a,e,'from',dir||e.side,e.b);
        reserve(e.b,e,'to',-dir||e.side,e.a);
      }
      for(const [node,sides] of ports)for(const list of Object.values(sides)){
        list.sort((a,b)=>a.position-b.position);
        const space=Math.min(26,across*.6/Math.max(1,list.length-1));
        const detours=list.filter(({edge})=>edge.long).length;
        list.forEach(({edge,key},i)=>{
          edge[key]=node.v+(i-(list.length-1)/2)*space;
          edge[key+'Lead']=9+(edge.long?(edge.far?list.length-1-i:i)*Math.min(8,12/Math.max(1,detours-1)):0);
        });
      }
      let paths='',lane=0;
      for(const e of edges){
        const {a,b,title}=e,same=a.layer===b.layer;
        const dir=b.layer>=a.layer?1:-1,to=same?1:-dir;
        const a1=a.u+dir*(along/2+4),a2=e.from;
        const b1=b.u+to*(along/2+5),b2=e.to;
        let d='M'+fmt(a1,a2);
        if(same){
          // Return edges use space alongside the layer. Self loops use separate ports.
          const sign=a.layer===n-1&&n>1?-1:1;
          const offset=a.u+sign*(along/2+17);
          d='M'+fmt(a.u+sign*(along/2+4),a2)+'L'+fmt(offset,a2)+' '+fmt(offset,b2)+' '+fmt(b.u+sign*(along/2+5),b2);
          e.side=sign;
        }else if(e.long){
          const below=e.far?span-(vertical?14:32)-18*e.lane:16+18*lane++;
          const ax=a1+dir*e.fromLead,bx=b1+to*e.toLead;
          if(e.direct){
            const from=a.v+across/2+4,into=b.v+across/2+5;
            d='M'+fmt(e.uFrom,from)+'L'+fmt(e.uFrom,below)+' '+fmt(e.uTo,below)+' '+fmt(e.uTo,into);
            e.head='M'+fmt(e.uTo-4,into+7)+'L'+fmt(e.uTo,into)+' '+fmt(e.uTo+4,into+7);
          }else d+='L'+fmt(ax,a2)+' '+fmt(ax,below)+' '+fmt(bx,below)+' '+fmt(bx,b2)+' '+fmt(b1,b2);
        }else{
          const mid=(a1+b1)/2;
          d+='C'+fmt(mid,a2)+' '+fmt(mid,b2)+' '+fmt(b1,b2);
        }
        const end=same?b.u+e.side*(along/2+5):b1,tail=end+7*(same?e.side:to);
        const arrow=e.direct?e.head:'M'+fmt(tail,b2-4)+'L'+fmt(end,b2)+' '+fmt(tail,b2+4);
        paths+='<g class="vf-edge" stroke="currentColor" fill="none" stroke-linejoin="round" stroke-linecap="round"><title>'+esc(a.name+' → '+b.name+' '+title)+'</title><path d="'+d+'"/><path d="'+arrow+'"/></g>';
      }
      const diagram=svg(W,H,paths,cfg.title||tr('關係圖','关系图','Graph'));
      diagram.querySelectorAll('.vf-edge').forEach((g,i)=>{
        const edge=edges[i];edge.shape=g;
        if(all){g.dataset.from=edge.a.name;g.dataset.to=edge.b.name}
      });
      Object.assign(board.style,{width:W+'px',height:H+'px'});
      board.replaceChildren(diagram,...[...nodes.values()].map(v=>v.button));
      fallback.replaceChildren();
      if(edges.length){
        // Anchor labels after routing. Keep a text key for labels that cannot fit.
        const boxes=[...nodes.values()].map(o=>{
          const [x,y]=point(o.u,o.v);return [x,y,w/2+3,h/2+4];
        });
        // A caption must be clear of the other paths as well as the other captions.
        const wires=edges.map(({shape})=>{
          const path=shape.querySelector('path'),length=path.getTotalLength();
          const samples=Math.min(320,Math.max(1,Math.ceil(length/3)));
          const xy=Array.from({length:samples+1},(_,i)=>path.getPointAtLength(length*i/samples));
          return {path,length,xy,arrow:shape.querySelector('path:last-of-type').getBBox()};
        });
        function wrapTitle(title,limit){
          const words=title.match(/[\u2e80-\u9fff\uac00-\ud7af]\s*|[^\s\u2e80-\u9fff\uac00-\ud7af]+\s*|\s+/gu)??[];
          let current='',lines=[];
          for(const token of words){
            if(current&&measure((current+token).trim(),13)>limit){lines.push(current);current=''}
            current+=token;
          }
          if(current)lines.push(current);
          // Balance short all-CJK captions instead of leaving a single character on its own line.
          if(lines.length>1&&/^[\u2e80-\u9fff\uac00-\ud7af]+$/.test(title)){
            const size=Math.ceil(title.length/lines.length);
            return Array.from({length:lines.length},(_,j)=>title.slice(j*size,(j+1)*size));
          }
          return lines;
        }
        function fit(x,y,radius,half){
          if(x-radius<1||x+radius>=W||y-half<1||y+half>=H)return false;
          if(boxes.some(([a,b,u,v])=>Math.abs(a-x)<u+radius+2&&Math.abs(b-y)<v+half+1))return false;
          for(const {xy,arrow} of wires){
            if(arrow.x<x+radius&&arrow.x+arrow.width>x-radius&&arrow.y<y+half&&arrow.y+arrow.height>y-half)return false;
            if(xy.some(p=>Math.abs(p.x-x)<radius&&Math.abs(p.y-y)<half))return false;
          }
          return true;
        }
        for(const [idx,e] of edges.entries()){
          e.shape.setAttribute('color',tone(e.back?1:0));
          if(e.back){e.shape.dataset.return='';wires[idx].path.setAttribute('stroke-dasharray','6 4')}
          e.shape.setAttribute('stroke-width','1.8');
          e.label=null;
          if(!e.title)continue;
          const {path,length}=wires[idx];
          const limits=vertical?[Infinity,125,86,60]:[Infinity,119,87,64];
          if(e.back)limits.push(44,31);
          let placed=false,previous=0;
          for(const limit of limits){
            const rows=wrapTitle(e.title,limit);
            if(rows.length<=previous||rows.length>5)continue;
            previous=rows.length;
            const radius=Math.max(...rows.map(row=>measure(row.trim(),13)))/2+5,half=rows.length*8+2;
            const outward=Math.sign(e.b.v-e.a.v)||-1;
            for(const t of [.5,.4,.6,.31,.69,.23,.77,.16,.84]){
              const {x:cx,y:cy}=path.getPointAtLength(length*t);
              const short=radius<=24&&rows.length===1;
              const shift=(dist,sign)=>vertical?[cx+sign*(radius+dist),cy]:[cx,cy+sign*(half+dist)];
              const options=(short?[5,9,14,20,26,32]:[5,11,18]).flatMap(k=>[shift(k,outward),shift(k,-outward)]);
              // At a bend, the local tangent may be perpendicular to the flow.
              if(e.back){
                const p=path.getPointAtLength(length*t-1),q=path.getPointAtLength(length*t+1);
                if((Math.abs(p.x-q.x)>Math.abs(p.y-q.y))===vertical){
                  for(const delta of [4,10])for(const sign of [-1,1]){
                    options.unshift(vertical?[cx,cy+sign*(half+delta)]:[cx+sign*(radius+delta),cy]);
                  }
                }
              }
              for(const [x,y] of options){
                if(!fit(x,y,radius,half))continue;
                boxes.push([x,y,radius,half]);placed=true;
                const label=document.createElementNS('http://www.w3.org/2000/svg','text');
                label.setAttribute('text-anchor','middle');
                label.setAttribute('class','vf-point-label vf-edge-label');
                label.setAttribute('data-edge',idx);
                for(const [j,row] of rows.entries()){
                  const tspan=document.createElementNS(label.namespaceURI,'tspan');
                  tspan.setAttribute('x',x);tspan.setAttribute('y',y+4+(2*j-rows.length+1)*8);
                  tspan.textContent=row;label.append(tspan);
                }
                e.label=label;diagram.append(label);break;
              }
              if(placed)break;
            }
            if(placed)break;
          }
          if(!placed)fallback.append($('li','',e.a.name+' → '+e.b.name+' · '+e.title));
        }
        diagram.setAttribute('aria-label',edges.map(e=>e.a.name+' → '+e.b.name+(e.title?' · '+e.title:'')).join('; '));
      }
      if(fixed)status.replaceChildren(...(fallback.children.length?[fallback]:[]));
      else choose(selected,false);
    };
    const dispose=observe(scroller,draw);
    return {root,choose,dispose};
  }

  function sequence(cfg,host) {
    const {actors,paths}=cfg, names=Object.keys(paths), n=actors.length;
    const controls=names.length>1?{path:[cfg.axis||tr('路徑','路径','Path'),names,cfg.index||0]}:{};
    return scene({...cfg,controls,draw:({path=0},ui)=>{
      const rows=paths[names[path]];
      if(cfg.summary)ui.stats(cfg.summary(rows,names[path]));
      const wrap=$('div','vf-sequence'), header=$('div','vf-actors');
      header.style.gridTemplateColumns='repeat('+n+',minmax(0,1fr))';
      const label=j=>Array.isArray(actors[j])?actors[j][0]:actors[j];
      actors.forEach((actor,j)=>{
        const node=$('div',rows.some(r=>r[0]===j||r[1]===j)?'':'idle');
        const kind=Array.isArray(actor)?actor[1]:null;
        if(glyphs[kind])node.innerHTML='<svg width="52" height="40" viewBox="0 0 52 40" aria-hidden="true"><g stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round" fill="var(--card)">'+glyphs[kind]+'</g></svg>';
        node.append($('span','',label(j)));header.append(node);
      });
      wrap.append(header);
      const w=ui.width, x=i=>(i+.5)*w/n;
      const lines=[], sr=$('ol','sr-only');
      let y=7;
      rows.forEach(([from,to,title,reply],idx)=>{
        if(!actors[from]||!actors[to])throw Error('sequence: actor index out of range');
        const dir=from<to?1:-1, a=x(from), b=x(to);
        const msg=cfg.numbered===false||/^\s*(?:[①-⑳]|\d{1,3}[.、)．]\s*\D)/u.test(title)?String(title):(idx+1)+'. '+title;
        const size=w<560?12:13;
        const width=measure(msg,size);
        const mid=Math.max(width/2+2,Math.min(w-width/2-2,(a+b)/2));
        const color=tone(reply?1:0);
        sr.append($('li','',label(from)+' → '+label(to)+' · '+title));
        y+=20;
        const maxLine=Math.min(w-8,Math.max(Math.abs(a-b)+36,w*.48));
        const parts=[''];
        const appendWord=token=>{
          if(measure(parts.at(-1)+token,size)>maxLine)parts.push(token.trimStart());
          else parts[parts.length-1]+=token;
        };
        for(const token of msg.match(/[a-zA-Z0-9_.-]+|./gu)||[]){
          if(measure(token,size)<=maxLine)appendWord(token);
          else for(const glyph of token)appendWord(glyph);
        }
        for(const part of parts){
          const half=measure(part,size)/2+2;
          const cx=parts.length===1?mid:Math.min(w-half,Math.max(half,(a+b)/2));
          lines.push('<rect x="'+(cx-half)+'" y="'+(y-size)+'" width="'+2*half+'" height="'+(size+4)+'" fill="var(--background)"/>',text(cx,y,part));
          y+=size+3;
        }
        y-=5;
        const path=from===to?'M'+a+' '+y+'h'+(a>w/2?-20:20)+'v12H'+a:'M'+a+' '+y+'H'+b;
        if(from===to)y+=12;
        const tip=from===to?(a>w/2?1:-1):dir;
        lines.push('<path d="'+path+'" fill="none" stroke="'+color+'" stroke-width="1.8"'+(reply?' stroke-dasharray="5 3"':'')+'/><path d="M'+(b-7*tip)+' '+(y-4)+'L'+b+' '+y+'l'+(-7*tip)+' 4" fill="none" stroke="'+color+'" stroke-width="1.8"/><circle cx="'+a+'" cy="'+(from===to?y-12:y)+'" r="2.5" fill="'+color+'"/>');
        y+=13;
      });
      const lanes=actors.map((_,i)=>'<path d="M'+x(i)+' 6V'+y+'" stroke="var(--border-strong)" stroke-dasharray="3 4"/>').join('');
      wrap.append(svg(w,y,lanes+lines.join(''),names[path]),sr);
      ui.add(wrap);
    }},host);
  }
  function matrix(cfg,host){
    const {rows,cols,data,unit=''}=cfg, nums=data.flat().filter(finite);
    if(!rows.length||!cols.length||data.length!==rows.length||data.some(r=>!Array.isArray(r)||r.length!==cols.length||r.some(v=>v!=null&&!finite(v))))throw Error('matrix: check dimensions, use numbers or null');
    const {out,root}=frame(cfg,host),grid=$('div','vf-matrix'),info=$('div','vf-values'),key=$('div','vf-scale');
    info.setAttribute('aria-live','polite');
    const peak=nums.reduce((m,v)=>Math.max(m,v),-Infinity);
    const lo=cfg.min??(nums.length?nums.reduce((m,v)=>Math.min(m,v),Infinity):cfg.max??0);
    const hi=cfg.max??(nums.length?peak:lo);
    if(!finite(lo)||!finite(hi)||hi<lo)throw Error('matrix: check min and max');
    const compact=v=>{
      const value=num(v,cfg.digits??2);
      return value.length>14&&measure(value,12)>100?scientific(v):value;
    };
    const format=(v,r,c)=>finite(v)?String(cfg.format?.(v,r,c)??compact(v)):'—';
    const density=v=>hi===lo?78:14+Math.max(0,Math.min(1,(v-lo)/(hi-lo)))*86;
    const paint=v=>'color-mix(in srgb,'+tone(0)+' '+density(v)+'%,var(--background))';
    // Relative luminance crossover for the default light and dark scales.
    const ink=v=>CSS.supports('color','contrast-color(white)')?'contrast-color('+paint(v)+')':
      'light-dark('+(density(v)>=74.5?'white':'black')+','+(density(v)>=60.5?'black':'white')+')';
    grid.append($('span','vf-row-title'),...cols.map(c=>$('span','',c)));
    const buttons=[];
    let selected=null,initial=null,highest=null;
    data.forEach((row,r)=>{
      grid.append($('span','vf-row-title',rows[r]));
      row.forEach((v,c)=>{
        const caption=format(v,r,c);
        const cell=$('button',finite(v)?'':'vf-missing',caption);
        const reading=finite(v)&&!cfg.format?num(v,cfg.digits??6):caption;
        const msg=rows[r]+' · '+cols[c]+(zh?'：':' · ')+(finite(v)?reading+unit:noData);
        cell.type='button';cell.setAttribute('aria-label',msg);cell.dataset.vizProbe='cell';
        cell.setAttribute('aria-pressed','false');
        cell.tabIndex=-1;
        buttons.push(cell);
        if(finite(v)){cell.style.background=paint(v);cell.style.color=ink(v)}
        cell.onclick=ev=>{
          if(selected){selected.setAttribute('aria-pressed','false');selected.tabIndex=-1}
          selected=cell;cell.tabIndex=0;
          cell.setAttribute('aria-pressed','true');info.textContent=msg;
          cfg.onSelect?.(v,r,c);
          if(ev)cfg.select?.(r,c,v);
        };
        cell.onkeydown=e=>{
          if(e.altKey||e.metaKey||e.shiftKey)return;
          let i=r,j=c;
          switch(e.key){
            case 'ArrowLeft':j--;break;
            case 'ArrowRight':j++;break;
            case 'ArrowUp':i--;break;
            case 'ArrowDown':i++;break;
            case 'Home':if(e.ctrlKey)i=0;j=0;break;
            case 'End':if(e.ctrlKey)i=rows.length-1;j=cols.length-1;break;
            default:return;
          }
          e.preventDefault();
          if(i<0||i>=rows.length||j<0||j>=cols.length||i===r&&j===c)return;
          const next=buttons[i*cols.length+j];
          next.focus();
          next.scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'});
          next.click();
        };
        if(!highest&&v===peak)highest=cell;
        if(cfg.index&&r===cfg.index[0]&&c===cfg.index[1])initial=cell;
        grid.append(cell);
      });
    });
    const swatch=$('i');swatch.style.background='linear-gradient(90deg,'+paint(lo)+','+paint(hi)+')';
    if(nums.length){
      if(lo===hi){swatch.style.width='22px';key.append(swatch,compact(lo)+unit)}else key.append(compact(lo),swatch,compact(hi)+unit);
    }
    if(nums.length<rows.length*cols.length)key.append($('span','vf-missing',' — '+noData+' '));
    const wrap=$('div','table-responsive');wrap.append(grid);
    const min=matchMedia('(pointer:coarse)').matches?44:34;
    const cells=cols.map((col,j)=>Math.ceil(data.reduce((m,row,i)=>finite(row[j])?Math.max(m,Math.min(138,measure(format(row[j],i,j),12)+10)):m,Math.max(min,Math.min(98,measure(col,12)+6)))));
    const labelWidth=Math.ceil(Math.min(120,rows.reduce((m,v)=>Math.max(m,measure(v,12)+10),38)));
    grid.style.setProperty('--vf-label-width',(labelWidth+3)+'px');
    grid.style.gridTemplateColumns=labelWidth+'px '+cells.map(w=>'minmax('+w+'px,1fr)').join(' ');
    grid.style.minWidth=Math.ceil(cells.reduce((sum,w)=>sum+w+3,labelWidth+6))+'px';
    out.append(info,wrap,key);
    const start=initial||highest||grid.querySelector('button');
    start.onclick();
    requestAnimationFrame(()=>{
      if(!wrap.isConnected||start!==selected||wrap.scrollWidth<=wrap.clientWidth)return;
      const cell=start.getBoundingClientRect(),box=wrap.getBoundingClientRect();
      if(cell.right>box.right)wrap.scrollLeft+=cell.right-box.right+3;
    });
    return {root};
  }
  function keyFor(series,withMarkers=false) {
    const key=$('div','vf-key');
    series.forEach((s,i)=>{
      if(!s.name)return;
      const label=$('span'),swatch=$('i','vf-swatch');
      swatch.style.color=s.color||tone(i);
      if(s.dash)swatch.style.borderTopStyle='dashed';
      if(withMarkers && !s.dash)label.append(lineMarker(s.symbol??i,s.color||tone(i)));
      else label.append(swatch);
      label.append(document.createTextNode(s.name));key.append(label);
    });
    return key;
  }

  // Compare like units on a shared baseline. Use explicit, labelled scales for mixed units.
  function barValue(v,digits,unit){
    if(!['$','£','¥','€','₩','₹','₱'].includes(unit))return num(v,digits)+unit;
    return (v<0?'−':'')+unit+num(Math.abs(v),digits);
  }
  function groups(cfg, order) {
    const {series,labels,unit=''}=cfg;
    if(!labels?.length||!series?.length||series.some(s=>s.data?.length!==labels.length))throw Error('bars: labels and data lengths must match');
    const units=series.map(s=>s.unit??unit);
    const split=series.length>1&&(cfg.independent===true||new Set(units).size>1);
    const format=(v,i,j)=>v==null?noData:cfg.format?cfg.format(v,i,j):barValue(v,series[j].digits??cfg.digits??2,units[j]);
    const scales=series.map(s=>{
      let lo=0,hi=0;
      const target=s.target??cfg.target;
      for(const v of [...s.data,target,s.max]){
        if(v==null)continue;
        if(!finite(v))throw Error('bars: use a finite value or null');
        lo=Math.min(lo,v);hi=Math.max(hi,v);
      }
      return {lo,hi,target};
    });
    if(!split){
      const lo=Math.min(...scales.map(s=>s.lo)),hi=Math.max(...scales.map(s=>s.hi));
      for(const s of scales){s.lo=lo;s.hi=hi}
    }
    const box=$('div','vf-groups'),interactive=typeof cfg.select==='function';
    box.classList.toggle('vf-independent',split);
    if (cfg.notes && cfg.rows) box.classList.add('vf-annotated');
    if(series.length>1||scales.some(s=>s.target!=null)){
      const names=series.map((s,j)=>{
        const {target,lo,hi}=scales[j];
        const label=s.name??(series.length>1?String(j+1):'');
        const detail=[];
        const labelVal=v=>barValue(v,s.digits??cfg.digits??2,units[j]);
        if(split)detail.push(labelVal(lo)+'–'+labelVal(hi));
        if(target!=null)detail.push(tr('標線 ','标线 ','Line ')+labelVal(target));
        return {...s,name:[label,...detail].filter(Boolean).join(' · ')};
      });
      box.append(keyFor(names));
    }
    for(const i of order||labels.keys()){
      const row=$('div','vf-bar-row'),name=$(interactive?'button':'span','vf-category',labels[i]),rail=$('div','vf-rails');
      const vs=series.map(s=>s.data[i]);
      if(interactive){
        name.type='button';name.dataset.vizProbe='category';
        name.setAttribute('aria-pressed',String(i===cfg.index));
        if(i===cfg.index)row.classList.add('is-selected');
        row.addEventListener('click',()=>cfg.select(i,vs));row.classList.add('is-clickable');
      }
      vs.forEach((v,j)=>{
        const {lo,hi,target}=scales[j],span=hi-lo||1,origin=-lo/span*100;
        const s=series[j],item=$('div','vf-bar-item'),track=$('span','vf-track'),bar=$('i');
        const display=format(v,i,j),label=$('span','vf-end',display);
        const full=[labels[i],s.name,display].filter(t=>t!=null&&t!=='').join(' · ');
        item.setAttribute('aria-label',full);item.setAttribute('data-tooltip',full);
        bar.style.left=(origin+Math.min(v??0,0)/span*100)+'%';
        bar.style.width=Math.abs(v??0)/span*100+'%';
        const marks=cfg.rows && cfg.notes?.[i];
        const accent=marks?.[0]?.color;
        bar.style.background=accent || s.color || (cfg.notes && cfg.rows?'var(--muted-foreground)':tone(j));
        if (accent) {
          row.style.setProperty('--bar-accent',accent);
          row.classList.add('has-callout');
          label.setAttribute('aria-label',display+' · '+marks.map(m=>m.label).join(' · '));
        }
        track.style.setProperty('--origin',origin+'%');track.append(bar);
        if(target!=null){
          const guide=$('span','vf-threshold');
          guide.style.left=((target-lo)/span*100)+'%';
          guide.setAttribute('aria-hidden','true');track.append(guide);
        }
        if(split)item.append($('span','vf-metric-name',s.name??String(j+1)));
        item.append(track,label);rail.append(item);
      });
      row.append(name,rail);
      const note=cfg.detail?.(vs,i);
      if(note!=null)row.append($('strong','vf-delta',note));
      if (cfg.rows && cfg.notes?.[i]?.length) {
        const line=$('div','vf-annotation');
        for (const mark of cfg.notes[i]) {
          const span=$('span','',mark.label);
          span.style.color=mark.color;
          line.append(span);
        }
        row.append(line);
      }
      box.append(row);
    }
    return box;
  }

  function signed(value,digits=4){
    return value===0?'0':(value>0?'+':'−')+num(Math.abs(value),digits);
  }
  function scaleMarks(lo,hi,slots=5){
    const step=(hi-lo)/slots, power=10**Math.floor(Math.log10(step));
    const size=([1,2,2.5,5,10].find(v=>v*power>=step)||10)*power;
    const marks=[];
    for(let i=Math.ceil(lo/size-1e-10);i<=Math.floor(hi/size+1e-10)&&marks.length<slots+2;i++)
      marks.push(+(i*size).toPrecision(12));
    return marks;
  }
  // Running balance. Total columns start at zero, changes connect adjacent balances.
  function bridge(cfg,host){
    const {start,changes,unit=''}=cfg;
    if(!finite(start)||!Array.isArray(changes)||!changes.length||changes.some(r=>!Array.isArray(r)||!finite(r[1])))
      throw Error('bridge: supply start and [name, signed change] pairs');
    const {root,out}=frame(cfg,host);
    const detail=$('div','vf-bridge-detail'),scroller=$('div','vf-scroll'),chart=$('div','vf-bridge');
    const opening=cfg.startName??tr('期初','期初','Start'),closing=cfg.endName??tr('期末','期末','End');
    const rows=[{name:opening,from:0,to:start,delta:start,total:true}];
    let balance=start,lo=Math.min(start,0),hi=Math.max(start,0);
    for(const [name,delta] of changes){
      const from=balance;
      balance=+(from+delta).toPrecision(15);
      if(!finite(balance))throw Error('bridge: non-finite balance');
      rows.push({name,from,to:balance,delta});
      lo=Math.min(lo,balance);hi=Math.max(hi,balance);
    }
    rows.push({name:closing,from:0,to:balance,delta:balance,total:true});
    if(lo===hi)hi=1;
    const digits=cfg.digits??4;
    const fmt=n=>num(n,digits)+unit;
    const label=r=>r.total?num(r.to,digits):signed(r.delta,digits);
    const netLabel=tr('淨變化','净变化','Net change'),net=signed(balance-start,digits)+unit;
    const endValue=closing+' '+fmt(balance);
    const header=$('div','vf-bridge-head');
    const picked=$('strong'),select=$('select','form-select vf-bridge-select');
    select.setAttribute('aria-label',tr('選擇項目','选择项目','Select change'));
    for(const r of rows)select.append(new Option(r.name+' · '+label(r)+unit));
    select.onchange=()=>choose(select.selectedIndex);
    select.hidden=true;
    header.append(picked,select,$('span','vf-bridge-net',netLabel+' '+net),$('span','',endValue));
    chart.setAttribute('role','group');chart.setAttribute('aria-label',cfg.title||tr('增減','增减','Changes'));
    scroller.append(chart);out.append(header,scroller,detail);
    let index=Math.min(rows.length-1,Math.max(0,Number.isInteger(cfg.index)?cfg.index:1));
    const choose=(i,notify=true)=>{
      if(!rows[i])return;
      index=i;
      const row=rows[i];
      picked.textContent=row.name+' · '+label(row)+unit;
      select.selectedIndex=i;
      [...chart.querySelectorAll('button')].forEach((b,k)=>b.setAttribute('aria-pressed',String(k===i)));
      detail.replaceChildren(values(row.total?
        [[opening,fmt(start)],[netLabel,net],[closing,fmt(balance)]]:
        [[tr('變動前','变动前','Before'),fmt(row.from)],[tr('變動量','变动量','Change'),signed(row.delta,digits)+unit],[tr('變動後','变动后','After'),fmt(row.to)]]));
      if(notify)cfg.onSelect?.({...row},index);
    };
    const draw=available=>{
      const ticks=scaleMarks(lo,hi);
      const left=Math.ceil(Math.max(24,...ticks.map(v=>measure(num(v,digits),12)+10)));
      const n=rows.length,top=30,base=top+(cfg.height||212);
      // Prefer a second line to scrolling when only the names exceed the available space.
      const slot=Math.ceil(Math.max(34,...rows.map(r=>measure(label(r),12)+6)));
      const w=Math.max(available,left+slot*n+3),step=(w-left-3)/n,bw=Math.min(72,step*.57);
      picked.hidden=matchMedia('(pointer:coarse)').matches&&step<44;
      select.hidden=!picked.hidden;
      const Y=v=>base-(v-lo)/(hi-lo)*(base-top),X=i=>left+step*(i+.5);
      const nameLines=rows.map(r=>{
        const name=String(r.name);
        if(measure(name,12)<=step-5)return [name];
        // Prefer whitespace. For CJK, split the glyphs at a balanced boundary.
        const parts=name.trim().split(/\s+/),words=parts.length>1;
        const tokens=words?parts:Array.from(name);
        if(tokens.length>64)return [shorter(name,step-5,12)];
        let split=null,best=Infinity;
        for(let i=1;i<tokens.length;i++){
          const pair=[tokens.slice(0,i),tokens.slice(i)].map(t=>t.join(words?' ':''));
          const widest=Math.max(...pair.map(line=>measure(line,12)));
          if(widest<=step-5&&widest<best){split=pair;best=widest}
        }
        return split||[shorter(name,step-5,12)];
      });
      let body='';
      for(const v of ticks){
        body+=text(left-6,Y(v)+4,num(v,digits),'end','vf-axis')+
          '<path class="vf-guide" d="M'+left+' '+Y(v)+'H'+w+'"/>';
      }
      body+='<path d="M'+left+' '+Y(0)+'H'+w+'" stroke="currentColor" opacity=".42"/>';
      const buttons=[];
      rows.forEach((r,i)=>{
        const x=X(i),y0=Y(r.from),y1=Y(r.to),y=Math.min(y0,y1);
        if(i>0){
          const joint=Y(rows[i-1].to);
          body+='<path d="M'+(X(i-1)+bw/2)+' '+joint+'H'+(x-bw/2)+'" stroke="var(--muted-foreground)" stroke-dasharray="3 2"/>';
        }
        if(r.delta!==0){
          body+='<rect class="vf-balance" x="'+(x-bw/2)+'" y="'+y+'" width="'+bw+'" height="'+Math.abs(y1-y0)+'" rx="'+Math.min(2,Math.abs(y1-y0)/5)+'" fill="'+tone(r.total?0:r.delta<0?1:2)+'"/>';
        }else body+='<path d="M'+(x-bw/2)+' '+y+'h'+bw+'" stroke="currentColor" stroke-width="2"/>';
        body+=text(x,y-8,label(r),'middle','vf-point-label');
        nameLines[i].forEach((s,j)=>{body+=text(x,base+21+15*j,s)});
        const b=$('button','vf-slice');b.type='button';b.dataset.vizProbe='change';b.dataset.index=i;
        b.style.left=(left+step*i)+'px';b.style.width=step+'px';
        b.setAttribute('aria-label',r.name+' '+label(r)+unit+(r.total?'':' · '+fmt(r.from)+' → '+fmt(r.to)));
        b.onclick=()=>choose(i);buttons.push(b);
      });
      const h=base+34+(nameLines.some(lines=>lines.length>1)?15:0);
      Object.assign(chart.style,{width:w+'px',height:h+'px'});
      chart.replaceChildren(svg(w,h,body,cfg.title||endValue),...buttons);
      choose(index,false);
    };
    const dispose=observe(scroller,draw);
    return {root,dispose,choose};
  }

  // Two observations of the same measure per row, pictured on a shared scale.
  function paired(cfg,host){
    const {totals}=cfg;
    let {rows,unit='',digits=totals?1:4}=cfg;
    if(!Array.isArray(rows)||!rows.length||rows.some(r=>!Array.isArray(r)||!finite(r[1])||!finite(r[2])))
      throw Error('paired: use [name, before, after] rows');
    if(totals!=null){
      if(!Array.isArray(totals)||totals.length!==2||totals.some(v=>!finite(v)||v<=0))
        throw Error('paired: totals needs two positive denominators');
      rows=rows.map(([label,a,b])=>{
        if(a<0||a>totals[0]||b<0||b>totals[1])throw Error('paired: count out of range');
        return [label,100*(a/totals[0]),100*(b/totals[1])];
      });
      unit='%';
    }
    const rate=unit==='%'||unit==='％';
    const deltaUnit=cfg.deltaUnit??(rate?tr(' 百分點',' 个百分点',' pp'):unit);
    if(cfg.better!=null&&!['lower','higher'].includes(cfg.better))throw Error('paired: better is lower or higher');
    const lower=cfg.better==='lower', gain=r=>(r[2]-r[1])*(lower?-1:1);
    const labels=cfg.labels||[tr('原值','原值','Before'),tr('現值','现值','After')];
    const sortLabel=cfg.sortName||(cfg.better?tr('改善幅度由大到小','改善幅度由大到小','Most improved'):tr('變化由大到小','变化由大到小','Largest change'));
    const help=cfg.better?(lower?tr('愈低愈好','越低越好','Lower is better'):tr('愈高愈好','越高越好','Higher is better')):'';
    const vals=rows.flatMap(r=>r.slice(1,3)),lo=Math.min(0,...vals),hi=Math.max(0,...vals);
    return scene({...cfg,controls:cfg.static?{}:{sort:[tr('排序','排序','Sort'),[tr('原順序','原顺序','Original order'),sortLabel],cfg.sorted?1:0]},
      draw({sort=cfg.sorted},ui){
        const data=rows.slice();
        if(sort)data.sort((a,b)=>gain(b)-gain(a));
        const legend=$('div','vf-key vf-pair-key');
        const caption=i=>labels[i]+(totals?' (n='+num(totals[i])+')':'');
        legend.append($('span','', '○ '+caption(0)),$('span','', '● '+caption(1)));
        if(unit&&!rate)legend.append($('span','',unit));
        if(help)legend.append($('strong','',help));
        ui.add(legend);
        const grid=$('div','vf-paired'+(rate?' vf-rates':''));
        const pct=v=>100*(v-lo)/(hi-lo||1)+'%';
        const ticks=scaleMarks(lo,hi||1,ui.width>500?6:3);
        const axis=$('div','vf-pair-axis'),ruler=$('div','vf-pair-scale');
        axis.append($('span','',labels.join(' → ')),ruler,$('span','',tr('增減','增减','Change')));
        const width=ui.width*(ui.width>500?.55:.32),placed=[];
        for(const v of ticks){
          const label=num(v,digits),x=parseFloat(pct(v))*width/100,half=measure(label,12)/2;
          if(half>width/3||placed.some(([a,b])=>Math.abs(a-x)<half+b+6))continue;
          placed.push([x,half]);
          const t=$('span','',label);t.style.left=pct(v);ruler.append(t);
        }
        grid.append(axis);
        for(const [name,a,b] of data){
          const row=$('div','vf-pair-row');
          const left=$('div','vf-pair-name');
          const reading=x=>num(x,digits)+(rate?unit:'');
          left.append($('strong','',name),$('span','',reading(a)+' → '+reading(b)));
          const track=$('div','vf-pair-track');track.setAttribute('aria-hidden','true');
          for(const v of ticks){
            const line=$('i','vf-grid-tick');
            line.style.left=pct(v);track.append(line);
          }
          const arrow=$('i','vf-join');
          arrow.style.left=pct(Math.min(a,b));arrow.style.width=100*Math.abs(b-a)/(hi-lo||1)+'%';
          if(a!==b)arrow.append($('i',a>b?'vf-back':'vf-forward'));
          const start=$('i','vf-a'),end=$('i','vf-b');start.style.left=pct(a);end.style.left=pct(b);
          track.append(arrow,start,end);
          const delta=+(b-a).toPrecision(13);
          const steady=tr('持平','持平','Unchanged');
          const change=$('strong','vf-difference',delta?signed(delta,digits)+deltaUnit:rate?'0'+deltaUnit+' · '+steady:steady);
          row.style.setProperty('--pair',!delta?'var(--muted-foreground)':tone(gain([name,a,b])<0?1:0));
          row.append(left,track,change);grid.append(row);
        }
        ui.add(grid);
      }
    },host);
  }

  // Aligned small multiples share bin edges, baseline and count scale.
  function histogram(cfg,host){
    const {widths=[cfg.width],series,unit='',countUnit=''}=cfg;
    if(!Array.isArray(widths)||!widths.length||widths.some(v=>!finite(v)||v<=0))throw Error('histogram: widths must be positive');
    if(!Array.isArray(series)||!series.length||series.some(s=>!Array.isArray(s.data)||s.data.some(v=>v!=null&&!finite(v))))throw Error('histogram: supply numeric series');
    const sorted=series.map(s=>s.data.filter(finite).sort((a,b)=>a-b));
    const median=a=>a.length?(a[(a.length-1)>>1]/2+a[a.length>>1]/2):null;
    const lo=Math.min(...sorted.filter(a=>a.length).map(a=>a[0]));
    const hi=Math.max(...sorted.filter(a=>a.length).map(a=>a.at(-1)));
    if(!finite(lo))throw Error('histogram: no observations');
    const floor=n=>Math.abs(n-Math.round(n))<8*Number.EPSILON*Math.max(1,Math.abs(n))?Math.round(n):Math.floor(n);
    const start=cfg.start??floor(lo/Math.max(...widths))*Math.max(...widths);
    if(!finite(start)||widths.some(u=>floor((lo-start)/u)<0))throw Error('histogram: start must not exclude values');
    const controls=widths.length>1?{bin:[tr('箱寬','箱宽','Bin width'),widths.map(v=>num(v,6)+unit),cfg.index??0]}:{};
    return scene({...cfg,controls,draw({bin=0},ui){
      const step=widths[bin],loc=v=>floor((v-start)/step);
      const n=1+loc(hi);
      if(!Number.isInteger(n)||n<1||n>400)throw Error('histogram: choose a width for 1–400 bins');
      const counts=sorted.map(a=>{
        const c=Array(n).fill(0);
        for(const v of a)c[loc(v)]++;
        return c;
      });
      const m=Math.max(1,...counts.map(c=>Math.max(...c)));
      const edge=i=>+(start+step*i).toPrecision(14);
      const edges=Array.from({length:n+1},(_,i)=>num(edge(i),8));
      const label=tr('中位數','中位数','Median');
      ui.stats(series.map((s,i)=>[s.name+' · '+label,sorted[i].length?num(median(sorted[i]),8)+unit:noData,i]));
      const scroller=$('div','vf-scroll'),board=$('div','vf-hist');
      const slot=Math.max(25,measure(num(m),12)+10,...edges.map(t=>measure(t,11.5)+8));
      const pad=Math.max(9,Math.ceil(Math.max(...edges.map(t=>measure(t,11.5)))/2)+3);
      const w=Math.max(ui.width,Math.ceil(slot*n)+2*pad),width=(w-2*pad)/n;
      const h=cfg.height??86;
      if(!finite(h)||h<20||h>1000)throw Error('histogram: invalid height');
      board.style.width=w+'px';scroller.append(board);
      series.forEach((s,i)=>{
        const name=s.name??String(i+1),a=sorted[i];
        const heading=$('div','vf-hist-head');
        heading.append($('strong','',name),$('span','','n = '+a.length));
        board.append(heading);
        let markup='';
        for(let j=0;j<n;j++){
          const c=counts[i][j],x=pad+j*width,y=22+h-c*h/m;
          markup+='<rect class="vf-bin" x="'+x+'" y="'+y+'" width="'+(width-.8)+'" height="'+(c*h/m)+'" fill="'+esc(s.color||tone(i))+'"/>';
          markup+=text(x+width/2,y-5,num(c),'middle',c?'vf-bin-count':'vf-axis');
        }
        markup+='<path d="M'+pad+' '+(h+22)+'h'+(width*n)+'" stroke="var(--muted-foreground)"/>';
        edges.forEach((v,j)=>{markup+=text(pad+j*width,h+39,v,'middle','vf-axis')});
        const desc=counts[i].map((c,j)=>'['+edges[j]+', '+edges[j+1]+') '+c+countUnit).join(' · ');
        board.append(svg(w,h+45,markup,name+' · '+desc));
      });
      ui.add(scroller);
      ui.note([tr('箱寬 ','箱宽 ','Bin width ')+num(step,6)+unit,
        tr('左含右不含','左含右不含','Left inclusive, right exclusive'),countUnit,
        tr('各組共用刻度','各组共用刻度','Shared scales')].filter(Boolean).join(' · '));
    }},host);
  }

  // Interval lanes on one numeric axis. In cyclic domains, a wrapped span is split at the seam.
  function bands(width,cfg){
    const {domain,rows,focus,tickFormat=v=>num(v,5),cycle=false}=cfg;
    if(!Array.isArray(domain)||!finite(domain[0])||!finite(domain[1])||domain[0]>=domain[1]||!rows?.length)
      throw Error('bands: domain [min,max] and at least one row required');
    const [lo,hi]=domain,span=hi-lo,pad=17,iw=width-2*pad,X=v=>pad+iw*(v-lo)/span;
    const outer=$('div','vf-bands');
    const marks=cfg.ticks??scaleMarks(lo,hi,width<480?5:9);
    const ticks=fitTicks([...new Set([lo,...marks,hi])].filter(v=>finite(v)&&v>=lo&&v<=hi).map(v=>{
      const label=shorter(tickFormat(v),Math.max(40,width/5),12),len=measure(label,12);
      return {label,v,len,px:Math.max(len/2+1,Math.min(width-len/2-1,X(v))),priority:v===lo||v===hi?1:0};
    }),8);
    const clip=(a,b)=>[Math.max(a,lo),Math.min(b,hi)];
    const ranges=([a,b])=>{
      if(!finite(a)||!finite(b)||(!cycle&&a>b))throw Error('bands: invalid interval');
      if(cycle){
        if(Math.abs(b-a)>=span)return [[lo,hi]];
        const phase=x=>lo+(((x-lo)%span)+span)%span;
        a=phase(a);b=phase(b);
        if(b<a)return [[a,hi],[lo,b]];
      }
      return [clip(a,b)];
    };
    const intervals=rows.map(([name,items,caption])=>{
      if(!Array.isArray(items))throw Error('bands: each row is [label, [[start,end],...], optional caption]');
      const spans=(finite(items[0])?[items]:items).flatMap(ranges).filter(([a,b])=>b>a);
      return {name,spans,caption};
    });
    const selected=finite(focus)&&focus>=lo&&focus<=hi;
    for(const row of intervals){
      const line=$('div','vf-lane'),title=$('div','vf-lane-title');
      const focusNow=cycle&&focus===hi?lo:focus;
      const active=selected&&row.spans.some(([a,b])=>focusNow>=a&&focusNow<b);
      title.append($('strong','',row.name));
      if(row.caption!=null)title.append($('span','',row.caption));
      const summary=row.spans.map(([a,b])=>tickFormat(a)+'–'+tickFormat(b)).join(', ');
      const units=row.spans.map(([a,b])=>'<rect class="vf-span" x="'+X(a)+'" y="3" height="19" width="'+(X(b)-X(a))+'" rx="2" fill="'+tone(active?0:4)+'"/>').join('');
      const grid=ticks.map(t=>'<path class="vf-guide" d="M'+X(t.v)+' 1v23"/>').join('');
      const cursor=selected?'<path d="M'+X(focus)+' 0v25" stroke="var(--background)" stroke-width="4"/><path d="M'+X(focus)+' 0v25" stroke="currentColor" stroke-width="1.8"/>':'';
      const rail='<rect x="'+pad+'" y="3" width="'+iw+'" height="19" rx="2" fill="var(--muted)"/>';
      const bar=svg(width,25,rail+grid+units+cursor,row.name+' · '+summary);
      line.dataset.active=String(active);line.append(title,bar);outer.append(line);
    }
    outer.append(svg(width,25,ticks.map(t=>text(t.px,15,t.label,'middle','vf-axis')).join(''),cfg.axis||tr('刻度','刻度','Scale')));
    if(cfg.axis)outer.append($('p','vf-note',cfg.axis));
    return outer;
  }
  // Repeated local schedules in fixed UTC offsets. The first row supplies the reference day.
  function dailySchedule(cfg){
    const {zones,date,step=1,focus=0}=cfg;
    if(!Array.isArray(zones)||!zones.length||!date)throw Error('timeline: zones require a reference date and at least one row');
    clock(0,date);
    const wholeMinute=n=>finite(n)&&Math.abs(60*n-Math.round(60*n))<1e-7;
    if(!wholeMinute(step)||Math.round(60*step)<1||step>=24||1440%Math.round(60*step))throw Error('timeline: step must divide 24 hours in whole minutes');
    if(!wholeMinute(focus)||focus<0||focus>=24||Math.round(60*focus)%Math.round(60*step))
      throw Error('timeline: focus must be a valid interval from midnight in the first zone');
    const pad=n=>String(n).padStart(2,'0');
    const label=n=>n===24?'24:00':clock(n).time;
    const utc=x=>{
      const n=Math.round(Math.abs(x)*60);
      return 'UTC'+(x<0?'−':'+')+Math.floor(n/60)+(n%60?':'+pad(n%60):'');
    };
    const entries=zones.map(([name,offset,ranges=cfg.hours])=>{
      if(!name||!wholeMinute(offset)||Math.abs(offset)>14)
        throw Error('timeline: each zone is [name, UTC offset in hours, optional local intervals]');
      const hours=finite(ranges?.[0])?[ranges]:ranges??[];
      if(!Array.isArray(hours)||hours.some(pair=>!Array.isArray(pair)||pair.length!==2||
        pair.some(h=>!wholeMinute(h)||h<0||h>24)))
        throw Error('timeline: local intervals are [start,end] in hours from 0 to 24');
      // Keep an explicit offset in a supplied label rather than spelling it out twice.
      const zone=String(name).match(/(?:UTC|GMT)\s*([+＋−－-])\s*(\d{1,2})(?::?(\d\d))?(?![\d.:])/i);
      const shown=zone?(Number(zone[2])*60+Number(zone[3]||0))*(/[+＋]/.test(zone[1])?1:-1):null;
      const labelled=shown===Math.round(offset*60)||(offset===0&&/(?:UTC|GMT)\s*[)）]?\s*$/i.test(String(name)));
      return {name,offset,hours,caption:labelled?String(name):name+' · '+utc(offset)};
    });
    const ref=entries[0].offset;
    const rows=entries.map(({caption,offset,hours})=>[caption,
      hours.map(pair=>pair.map(x=>x+ref-offset)),
      hours.map(([a,b])=>label(a)+'–'+label(b)).join(' / ')]);
    const [on,off]=cfg.status??[tr('工作中','工作中','Working'),tr('休息','休息','Off')];
    const stats=t=>entries.map(({offset,hours,caption})=>{
      const local=clock(t+offset-ref,date),v=local.hour;
      const active=hours.some(([a,b])=>b<a?v>=a||v<b:v>=a&&v<b);
      return [caption+' · '+local.date,local.time+(hours.length?' · '+(active?on:off):'')];
    });
    const axis=cfg.axis||entries[0].caption+' · '+date;
    return {...cfg,domain:[0,24],cycle:true,focus,step,axis,rows,stats:cfg.stats??stats,max:24-step,
      unit:label,tickFormat:label,readClock:t=>clockMinute(t)/60,ticks:cfg.ticks??[0,4,8,12,16,20,24],noBands:!entries.some(z=>z.hours.length)};
  }
  // Time-of-day inputs use a single minute scale, including over midnight.
  function clockMinute(t){
    if(Number.isInteger(t)&&t>=0&&t<=1440)return t;
    if(t==='24:00')return 1440;
    const m=String(t).match(/^([01]?\d|2[0-3]):([0-5]\d)$/);
    if(!m)throw Error('clock: use HH:MM or integer minutes since midnight');
    return Number(m[1])*60+Number(m[2]);
  }
  const hm=t=>String(Math.floor(t%1440/60)).padStart(2,'0')+':'+String(t%60).padStart(2,'0');
  function asIntervals(items){
    if(!Array.isArray(items))throw Error('use [name, [[start, end], ...]]');
    return !items.length||Array.isArray(items[0])?items:[items];
  }
  function clockTimeline(c){
    const from=clockMinute(c.domain[0]),to=clockMinute(c.domain[1]),end=to<=from?to+1440:to;
    const at=t=>{const v=clockMinute(t);return v<from&&end>=1440?v+1440:v};
    const format=v=>v===end&&to===1440?'24:00':hm(v);
    function lanes(rows){return rows.map(([name,spans,caption])=>{
      if(!Array.isArray(spans)){spans=[[spans,caption]];caption=null}
      const pairs=asIntervals(spans).map(([a,b])=>[at(a),end>1440&&clockMinute(b)===from?end:at(b)]);
      return [name,pairs,caption??pairs.map(([a,b])=>format(a)+'–'+format(b)).join(' / ')];
    })}
    if(!c.rows)throw Error('timeline: supply rows such as [[name, [[start, end]]]]');
    return {...c,step:c.step??15,focus:at(c.focus??from),domain:[from,end],readClock:at,
      rows:typeof c.rows==='function'?t=>lanes(c.rows(t)):lanes(c.rows),unit:format,tickFormat:format,
      ticks:c.ticks?c.ticks.map(at):Array.from({length:Math.ceil((end-from)/60)},(_,i)=>Math.ceil(from/60)*60+i*60)};
  }
  function timeline(cfg,host){
    if(cfg.zones)cfg=dailySchedule(cfg);
    else if(cfg.overlap||cfg.mode==='overlap')return slots({...cfg,overlap:true},host);
    else if(typeof cfg.domain?.[0]==='string')cfg=clockTimeline(cfg);
    const d=cfg.domain;
    if(!d||!finite(d[0])||!finite(d[1])||d[1]<=d[0])throw Error('timeline: supply domain [start,end]');
    const step=cfg.step??1, end=cfg.max??(cfg.cycle?d[1]-step:d[1]);
    if(!finite(step)||step<=0||!finite(end)||end<d[0]||end>d[1])throw Error('timeline: invalid cursor range');
    const axis=cfg.axis||tr('時間','时间','Time');
    const clockEntry=cfg.readClock&&{parse:cfg.readClock,hint:cfg.unit(d[0])+' – '+cfg.unit(end)+' · '+
      Math.round(step*(cfg.zones?60:1))+tr(' 分鐘',' 分钟',' min')};
    return scene({...cfg,clockEntry,controls:{t:[axis,d[0],end,cfg.focus??d[0],step,cfg.unit??'']},draw({t},ui){
      if(cfg.stats)ui.stats(cfg.stats(t));
      const rows=typeof cfg.rows==='function'?cfg.rows(t):cfg.rows;
      if(!cfg.noBands)ui.bands({...cfg,rows,focus:t});
    }},host);
  }

  // Compute extrema in input order, before any display sort. Null breaks adjacency.
  function barAnnotations(cfg, list) {
    const marks = Array.from({length:list.length},()=>[]);
    const names = {
      max: tr('最高','最高','Highest'), min: tr('最低','最低','Lowest'),
      drop: tr('降幅最大','降幅最大','Largest drop'), rise: tr('升幅最大','升幅最大','Largest rise')
    };
    const selected = cfg.highlight == null ? [] : [cfg.highlight].flat();
    if (selected.length && new Set(list.map(row=>row[2]??cfg.unit??'')).size>1)
      throw Error('bars: compare extrema in one unit only');
    for (const key of new Set(selected)) {
      if (!Object.hasOwn(names,key)) throw Error('bars: highlight max, min, rise or drop');
      const change=key==='rise'||key==='drop';
      const scores=list.map((row,i)=>{
        const v=row[1], previous=list[i-1]?.[1];
        if (!finite(v) || (change && !finite(previous))) return null;
        const d=change?+(v-previous).toPrecision(14):v;
        return key==='min'||key==='drop'?-d:d;
      });
      const best=scores.reduce((m,v)=>finite(v)?Math.max(m,v):m,-Infinity);
      if (!finite(best) || (change && best<=0)) continue;
      scores.forEach((v,i)=>{
        if (v!==best) return;
        const suffix=cfg.deltaUnit??list[i][2]??cfg.unit??'';
        const label=cfg.highlightLabels?.[key]??names[key];
        const tail=change?' '+signed(key==='drop'?-v:v,cfg.digits??3)+suffix:'';
        marks[i].push({label:label+tail, color:tone(key==='drop'||key==='min'?1:0)});
      });
    }
    for (const a of cfg.annotations??[]) {
      const [i,label,color]=Array.isArray(a)?a:[a.index,a.label,a.color];
      if (!Number.isInteger(i)||!marks[i]||!label) throw Error('bars: use [index, text, optional color] annotations');
      marks[i].push({label,color:color||tone(0)});
    }
    return marks;
  }
  function prepareBars(cfg){
    if(cfg.rows!=null){
      const {rows,order='input'}=cfg;
      if(!Array.isArray(rows)||!rows.length||rows.some(row=>!Array.isArray(row)||row.length<2||row.length>3||row[0]==null||row[1]!==null&&!finite(row[1])))
        throw Error('bars: use [label, value, optional unit] rows');
      if(!['input','asc','desc'].includes(order))throw Error('bars: order is input, asc or desc');
      if(cfg.series||cfg.labels)throw Error('bars: use rows or labels and series');
      const callouts=barAnnotations(cfg,rows);
      const ids=Array.from(rows.keys());
      if(order!=='input')ids.sort((i,j)=>{
        const a=rows[i][1],b=rows[j][1];
        return a==null?Number(b!=null):b==null?-1:(a-b)*(order==='desc'?-1:1);
      });
      const list=ids.map(i=>rows[i]);
      const notes=callouts.some(a=>a.length)?ids.map(i=>callouts[i]):null;
      const select=cfg.select;
      if(typeof select==='function')cfg={...cfg,index:ids.indexOf(cfg.index),select:i=>select(ids[i])};
      cfg={...cfg,notes,labels:list.map(r=>r[0]),series:[{data:list.map(r=>r[1]),color:cfg.color}],
        format:cfg.format??((v,i)=>barValue(v,cfg.digits??2,list[i][2]??cfg.unit??''))};
    }
    return cfg;
  }
  function bars(cfg,host){
    if(cfg.stacked)return stacked(cfg,host);
    cfg=prepareBars(cfg);
    const {out,root,controls}=frame(cfg,host);
    if(cfg.rows)out.classList.add('vf-ranked');
    let sorted=false;
    const draw=()=>{
      const order=Array.from(cfg.labels.keys());
      if(sorted){
        const get=i=>cfg.sort[1](cfg.series.map(s=>s.data[i]),i);
        order.sort((a,b)=>{const u=get(a),v=get(b);return !finite(u)&&!finite(v)?0:!finite(u)?1:!finite(v)?-1:u-v});
      }
      out.replaceChildren(groups(cfg,order));
    };
    if(cfg.sort){
      const nav=$('div','vf-switch');
      for(const [i,label] of [cfg.orderLabel||tr('原順序','原顺序','Original'),cfg.sort[0]].entries()){
        const btn=$('button','',label);btn.type='button';btn.dataset.vizProbe='choice';
        btn.setAttribute('aria-pressed',String(!i));
        btn.onclick=()=>{sorted=!!i;for(const v of nav.children)v.setAttribute('aria-pressed',String(v===btn));draw()};
        nav.append(btn);
      }
      controls.append(nav);
    }
    draw();return {root};
  }
  // A shrinking interval is described by its cuts. Derive every bound, caption and highlight
  // from that single trace, without any assumption about the values or the task being shown.
  function intervalFrames(list,cfg){
    if(!list.some(f=>f&&f.keep!=null))return list;
    let previous=null;
    const equal=(a,b)=>Array.isArray(a)&&a.length===2&&a[0]===b[0]&&a[1]===b[1];
    return list.map((f,i)=>{
      const fail=s=>{throw Error('steps: frame '+(i+1)+' '+s)};
      if(!f||typeof f!=='object')fail('must describe a step');
      const length=(f.array??cfg.array)?.length;
      if(!length)fail('requires a nonempty array');
      const bounds=previous??f.range??[0,length-1];
      if(!Array.isArray(bounds)||bounds.length!==2||!bounds.every(Number.isInteger))fail('requires [low,high]');
      if(f.range!=null&&!equal(f.range,bounds))fail('must start at ['+bounds.join(', ')+']');
      const [lo,hi]=bounds;
      if(lo>hi){
        if(f.keep!=null||f.mark!=null)fail('cannot cut or mark an empty interval');
        return {...f,range:bounds};
      }
      if(lo<0||hi>=length)fail('is outside the array');
      const upper=(f.middle??cfg.middle)==='upper';
      const mark=f.mark??(upper?Math.ceil:Math.floor)((lo+hi)/2);
      if(!Number.isInteger(mark)||mark<lo||mark>hi)fail('must mark a position in ['+bounds.join(', ')+']');
      let next=f.next,removed=null;
      if(f.keep==='left'){next=[lo,mark-1];removed=[mark,hi]}
      else if(f.keep==='right'){next=[mark+1,hi];removed=[lo,mark]}
      else if(f.keep==='at')next=[mark,mark];
      else if(f.keep!=null)fail('keep must be left, right or at');
      if(next!=null&&(!Array.isArray(next)||next.length!==2||!next.every(Number.isInteger)))fail('requires next [low,high]');
      if(f.next!=null&&!equal(f.next,next))fail('next must be ['+next.join(', ')+']');
      previous=next??bounds;
      const tags={};
      for(const [k,label] of [[lo,'L'],[mark,f.mark==null?'M':'◆'],[hi,'R']])
        tags[k]=[tags[k],label].filter(Boolean).join('=');
      return {...f,range:bounds,mark,next,removed,middleMark:f.mark==null,tags:{...tags,...f.tags}};
    });
  }
  function steps(cfg,host){
    const names=cfg.paths?Object.keys(cfg.paths):null;
    if(names){
      if(!names.length||cfg.steps||cfg.controls?.branch)throw Error('steps: provide either paths or steps');
      cfg={...cfg,controls:{branch:[cfg.choiceLabel??tr('情境','情境','Scenario'),names,0],...cfg.controls}};
    }
    const input=names?({branch})=>cfg.paths[names[branch]]:cfg.steps;
    const draw=cfg.draw??((frame,ui)=>{
      if(!frame||typeof frame!=='object')throw Error('steps: supply a frame object or custom draw');
      const items=frame.array??cfg.array;
      const opt={index:cfg.index,start:cfg.start,...frame};
      const offset=opt.start??0;
      const interval=pair=>{
        if(!Array.isArray(pair)||pair.length!==2||!pair.every(Number.isInteger))throw Error('steps: supply a pair of indices');
        return (pair[0]>pair[1]?'∅ ':'')+'['+(pair[0]+offset)+', '+(pair[1]+offset)+']';
      };
      if(items&&opt.range){
        const data=[[tr('本步範圍','本步范围','Range'),interval(opt.range)]];
        if(Number.isInteger(opt.mark)&&opt.mark>=0&&opt.mark<items.length)
          data.push([cfg.markLabel??(opt.middleMark?tr('中點','中点','Middle'):tr('指向','指向','Selected')),'['+(opt.mark+offset)+'] '+(items[opt.mark]??'—')]);
        if(opt.removed)data.push([tr('本步排除','本步排除','Discarded'),interval(opt.removed)]);
        if(opt.next){
          data.push([opt.keep?tr('保留範圍','保留范围','Retained'):tr('下步範圍','下步范围','Next range'),interval(opt.next)]);
          const muted=new Set(opt.muted||[]);
          for(let j=0;j<items.length;j++)if(j<opt.next[0]||j>opt.next[1])muted.add(j);
          opt.muted=[...muted];
        }
        if(!frame.stats)ui.stats(data);
      }
      if(frame.stats)ui.stats(frame.stats);
      if(items)ui.cells(items,opt);
      if(frame.note)ui.note(frame.note);
      if(!items&&!frame.stats&&!frame.note)throw Error('steps: supply array, stats, note or custom draw');
    });
    if(!input||typeof draw!=='function')throw Error('steps: provide steps and optional draw');
    let i=0,count=0,previous;
    const button=(name,fn)=>{
      const el=$('button','btn btn-sm',name);el.type='button';el.onclick=fn;return el;
    };
    const nav=$('div','vf-step-nav'),status=$('output','tabular-nums');
    nav.setAttribute('role','group');
    nav.setAttribute('aria-label',tr('步驟','步骤','Step'));
    status.setAttribute('aria-live','polite');
    const jump=n=>{i=Math.max(0,Math.min(count-1,n));instance.update()};
    const back=button(tr('上一步','上一步','Back'),()=>jump(i-1));
    const next=button(tr('下一步','下一步','Next'),()=>jump(i+1));
    const reset=button(tr('重設','重置','Reset'),()=>jump(0));
    next.classList.add('btn-primary');
    nav.append(back,status,next,reset);
    const instance=scene({...cfg,play:false,draw:(state,ui)=>{
      const key=JSON.stringify(state);
      if(key!==previous){previous=key;i=0}
      let list=typeof input==='function'?input(state):input;
      if(!Array.isArray(list)||!list.length)throw Error('steps: expected a non-empty array');
      if(!cfg.draw)list=intervalFrames(list,cfg);
      count=list.length;i=Math.max(0,Math.min(i,count-1));
      back.disabled=i===0;next.disabled=i===count-1;reset.disabled=i===0;
      status.value=(i+1)+' / '+count;
      draw(list[i],ui,i,state);
    }},host);
    const container=instance.root.querySelector('.vf-controls');
    container.append(nav);
    const stop=cfg.play?playback(container,{interval:800,...cfg.play},()=>i>=count-1,()=>jump(i+1),()=>jump(0)):()=>{};
    return {...instance,jump,dispose(){(stop.dispose??stop)();instance.dispose()}};
  }

  // Solve stage differences on each connected component without adding links.
  function flowColumns(links){
    const graph=new Map(),depth=new Map();
    for(const [a,b] of links){
      if(!graph.has(a))graph.set(a,[]);
      if(!graph.has(b))graph.set(b,[]);
      graph.get(a).push([b,1]);graph.get(b).push([a,-1]);
    }
    for(const node of graph.keys()){
      if(depth.has(node))continue;
      const queue=[node];
      let min=0;
      depth.set(node,0);
      for(let i=0;i<queue.length;i++)for(const [key,delta] of graph.get(queue[i])){
        const d=depth.get(queue[i])+delta;
        if(depth.has(key)){
          if(depth.get(key)!==d)throw Error('flow: only adjacent stages are supported. Check for cycles or skipped stages.');
        }else{
          depth.set(key,d);min=Math.min(min,d);queue.push(key);
        }
      }
      for(const k of queue)depth.set(k,depth.get(k)-min);
    }
    const columns=[];
    for(const k of graph.keys())(columns[depth.get(k)]??=[]).push(k);
    return columns;
  }
  // Adjacent-stage ribbons share ONE scale. A node may have an unallocated balance.
  function flow(cfg,host){
    const {links,unit=''}=cfg;
    const columns=cfg.columns??flowColumns(links||[]);
    if(!Array.isArray(columns)||columns.length<2||columns.some(col=>!Array.isArray(col)||!col.length)||!links?.length)throw Error('flow: columns and weighted links required');
    const nodes=new Map();
    columns.forEach((col,i)=>col.forEach((label,j)=>{
      if(typeof label!=='string'||!label||nodes.has(label))throw Error('flow: unique text labels required');
      nodes.set(label,{label,i,j,incoming:[],outgoing:[],input:0,output:0});
    }));
    const edges=links.map(([a,b,value])=>{
      const from=nodes.get(a),to=nodes.get(b);
      if(!from||!to||from.i+1!==to.i||!finite(value)||value<0)throw Error('flow: expected [source, next-column target, non-negative weight]');
      const edge={from,to,value};from.output+=value;to.input+=value;
      from.outgoing.push(edge);to.incoming.push(edge);return edge;
    });
    const totals=columns.map(col=>col.reduce((sum,k)=>sum+Math.max(nodes.get(k).input,nodes.get(k).output),0));
    if(!Math.max(...totals))throw Error('flow: all values are zero');
    const {root,out}=frame(cfg,host);
    const wrap=$('div','vf-flow-wrap'),board=$('div','vf-flow'),detail=$('div','vf-flow-detail');
    board.style.minWidth=(columns.length*76+(columns.length-1)*24)+'px';
    wrap.append(board);out.append(wrap,detail);
    detail.setAttribute('aria-live','polite');
    let selected=nodes.get(cfg.selected)||nodes.get(columns[columns.length>2?1:0][0])||nodes.values().next().value;
    const select=(node,notify=true)=>{
      selected=node;
      const near=new Set([node]);
      for(const edge of edges){
        const active=edge.from===node||edge.to===node;
        if(active){near.add(edge.from);near.add(edge.to)}
        edge.el.setAttribute('fill',active?tone(edge.from===node?1:0):'var(--muted-foreground)');
        edge.el.setAttribute('fill-opacity',active?'.82':'.28');
      }
      for(const n of nodes.values()){
        n.button.setAttribute('aria-pressed',String(n===node));n.button.classList.toggle('vf-unrelated',!near.has(n));
      }
      detail.replaceChildren();
      const summary=$('strong','',node.label);
      if(node.input!==node.output&&node.input&&node.output)
        summary.append(document.createTextNode(' · '+tr('流入','流入','In')+' '+num(node.input)+unit+' · '+tr('流出','流出','Out')+' '+num(node.output)+unit));
      detail.append(summary);
      for(const e of [...node.incoming,...node.outgoing]){
        const item=$('div','vf-flux'),d=$('i','vf-dot');
        d.style.setProperty('--tone',tone(e.from===node?1:0));
        item.append(d,$('span','',e.from.label+' → '+e.to.label),$('bdi','',num(e.value)+unit));detail.append(item);
      }
      if(notify)cfg.onSelect?.(node.label);
    };
    const layout=w=>{
      const n=columns.length,bw=Math.min(128,Math.max(76,Math.floor(w/(1.68*n))));
      const gap=(w-n*bw)/(n-1);
      const height=Math.max(cfg.height||250,Math.max(...columns.map(c=>c.length))*68);
      const scale=Math.min(...totals.map((v,i)=>v>0?(height-columns[i].length*50)/v:Infinity));
      board.style.height=height+'px';
      board.replaceChildren();
      const canvas=svg(w,height,'',cfg.title||tr('流向','流向','Flow'));
      board.append(canvas);
      columns.forEach((col,i)=>{
        const slack=(height-scale*totals[i])/col.length;
        let y=0;
        for(const k of col){
          const node=nodes.get(k),size=Math.max(node.input,node.output);
          const h=scale*size,x=i*(bw+gap);
          const cy=y+(h+slack)/2; y+=h+slack;
          node.x=x;node.cy=cy;
          for(const group of [node.incoming,node.outgoing]){
            const input=group===node.incoming;
            group.sort((a,b)=>input?a.from.j-b.from.j:a.to.j-b.to.j);
            let pos=cy-scale*(input?node.input:node.output)/2;
            for(const e of group){if(input)e.y2=pos;else e.y1=pos;pos+=e.value*scale}
          }
          const btn=$('button','vf-flow-node');
          node.button=btn;btn.type='button';btn.title=k;btn.dataset.vizProbe='node';
          btn.setAttribute('aria-label',k+' '+num(size)+unit);
          const bh=Math.max(47,h);
          Object.assign(btn.style,{left:x+'px',width:bw+'px',height:bh+'px',top:cy-bh/2+'px'});
          btn.append($('span','',k),$('strong','',num(size)+unit));btn.onclick=()=>select(node);board.append(btn);
        }
      });
      for(const e of edges){
        const x=e.from.x+bw,X=e.to.x,m=(x+X)/2,y=e.y1,Y=e.y2,h=e.value*scale;
        const path=document.createElementNS(canvas.namespaceURI,'path');e.el=path;
        path.setAttribute('d','M'+x+' '+y+'C'+m+' '+y+' '+m+' '+Y+' '+X+' '+Y+'v'+h+'C'+m+' '+(Y+h)+' '+m+' '+(y+h)+' '+x+' '+(y+h)+'Z');
        path.setAttribute('data-tooltip',e.from.label+' → '+e.to.label+' · '+num(e.value)+unit);
        canvas.append(path);
      }
      select(selected,false);
    };
    const dispose=observe(board,layout);
    return {root,dispose,choose:label=>{if(nodes.has(label))select(nodes.get(label))}};
  }

  function scatter(cfg,host){
    const src=cfg.points, area=cfg.area;
    if(!src?.length || src.some(p=>!Array.isArray(p)||!finite(p[1])||!finite(p[2])))throw Error('scatter: use [name, x, y] rows');
    const {root,out,controls}=frame(cfg,host);
    const unit=cfg.units||['',''], labels=cfg.axes||['x','y'];
    const inside=p=>['x','y'].every((d,k)=>{
      const [a,b]=area?.[d]||[];
      return (!finite(a)||p[k+1]>=a)&&(!finite(b)||p[k+1]<=b);
    });
    const domains=['x','y'].map((d,k)=>{
      if(cfg[d])return cfg[d];
      const pos=[...src.map(p=>p[k+1]),...(area?.[d]||[]).filter(finite)];
      const a=Math.min(...pos),b=Math.max(...pos),m=(b-a||Math.abs(a)||1)*.08;
      return [a-m,b+m];
    });
    const [[xmin,xmax],[ymin,ymax]]=domains, qualified=src.filter(inside);
    const menu=$('select','form-select'),valuesHere=$('div'),box=$('div','vf-plot'),caption=$('p','vf-note');
    menu.setAttribute('aria-label',cfg.axis||tr('資料點','数据点','Point'));
    menu.dataset.vizProbe='line';
    let visible=src,selected=src[cfg.index??0]||src[0],only;
    const sync=()=>{
      menu.replaceChildren(...visible.map((p,i)=>new Option(p[0],i)));
      menu.disabled=!visible.length;
      if(!visible.includes(selected))selected=visible[0];
      menu.selectedIndex=visible.indexOf(selected);
    };
    if(area){
      const wrap=$('label','vf-only'),label=area.label||tr('範圍內','范围内','In range');
      only=$('input');only.type='checkbox';
      only.onchange=()=>{
        visible=only.checked?qualified:src;sync();draw();
      };
      wrap.append(only,$('span','',tr('只看','只看','Only ')+label+' · '+qualified.length+' / '+src.length));controls.append(wrap);
    }
    controls.prepend(menu);
    caption.textContent=labels[1]+(unit[1]?' ('+unit[1]+')':'')+' ↑  ·  '+labels[0]+(unit[0]?' ('+unit[0]+')':'')+' →';
    out.append(valuesHere,caption,box);
    const choose=p=>{if(p===selected||!visible.includes(p))return;selected=p;menu.selectedIndex=visible.indexOf(p);draw();cfg.onSelect?.(p)};
    menu.onchange=()=>choose(visible[menu.selectedIndex]);
    const draw=()=>{
      if(!selected){valuesHere.textContent=noData;box.replaceChildren();return}
      valuesHere.replaceChildren(values(labels.map((label,k)=>[label,num(selected[k+1],5)+unit[k]])));
      const under=(X,Y)=>{
        if(!area)return '';
        const [lo,hi]=area.x||[], [a,b]=area.y||[];
        const l=X(Math.max(lo??xmin,xmin)),r=X(Math.min(hi??xmax,xmax)),t=Y(Math.min(b??ymax,ymax)),bot=Y(Math.max(a??ymin,ymin));
        if(l>r||t>bot)return '';
        return '<rect x="'+l+'" y="'+t+'" width="'+(r-l)+'" height="'+(bot-t)+'" fill="'+tone(0)+'" fill-opacity=".13" stroke="'+tone(0)+'" stroke-width="1" stroke-dasharray="4 3"/>';
      };
      const p=plot(box.clientWidth,{x:domains[0],y:domains[1],xPriority:area?.x,yPriority:area?.y,height:cfg.height||300,title:cfg.title,under,
        series:[{points:visible.map(v=>v.slice(1)),line:false}]});
      const marks=[...p.querySelectorAll('circle')], off='var(--muted-foreground)';
      const positions=visible.map(v=>[p.X(v[1]),p.Y(v[2])]);
      const occupied=positions.map(([x,y])=>[x-7,y-7,x+7,y+7]);
      const collides=([l,t,r,b])=>occupied.some(([a,c,d,e])=>l<d&&a<r&&b>c&&t<e);
      const tag=(i)=>{
        const row=visible[i],label=String(row[0]),[x,y]=positions[i];
        const w=Array.from(label).reduce((n,c)=>n+(/[^\x00-\x7f]/.test(c)?13:7.5),0)+2;
        const delta=9+w/2;
        for(const [cx,cy] of [[x,y-15],[x,y+15],[x+delta,y],[x-delta,y],[x+delta,y-14],[x-delta,y+14]]){
          const rect=[cx-w/2,cy-7,cx+w/2,cy+7];
          if(rect[0]<p.X(xmin)||rect[2]>box.clientWidth||rect[1]<0||rect[3]>p.Y(ymin)+3||collides(rect))continue;
          occupied.push(rect);
          const textNode=document.createElementNS(p.namespaceURI,'text');
          textNode.textContent=label;textNode.setAttribute('x',cx);textNode.setAttribute('y',cy+4);textNode.setAttribute('text-anchor','middle');
          textNode.classList.add('vf-named-point');textNode.onclick=()=>choose(row);p.append(textNode);break;
        }
      };
      marks.forEach((point,i)=>{
        const row=visible[i],current=selected===row;
        point.setAttribute('r',current?'6.5':'4.5');
        point.setAttribute('fill',inside(row)?tone(0):'var(--background)');
        point.setAttribute('stroke',current?'currentColor':inside(row)?'var(--background)':off);
        point.setAttribute('stroke-width',current?'2.6':inside(row)?'1.2':'1.9');
        point.setAttribute('data-tooltip',row[0]+' · '+num(row[1],5)+unit[0]+' · '+num(row[2],5)+unit[1]);
        point.classList.add('vf-choice-point');
        point.onclick=()=>choose(row);
      });
      tag(visible.indexOf(selected));
      if(visible.length<=30&&cfg.labels!==false)visible.forEach((v,i)=>{if(v!==selected)tag(i)});
      p.onclick=e=>{
        if(e.target.matches('circle,text'))return;
        const m=p.getScreenCTM();
        if(!m)return;
        let best=e.pointerType==='touch'?23:18,idx=-1;
        positions.forEach(([x,y],i)=>{
          const pt=new DOMPoint(x,y).matrixTransform(m);
          const d=Math.hypot(e.clientX-pt.x,e.clientY-pt.y);
          if(d<best){idx=i;best=d}
        });
        if(idx>=0)choose(visible[idx]);
      };
      box.replaceChildren(p);
    };
    sync();const dispose=observe(box,draw);
    return {root,dispose,choose:i=>choose(src[i])};
  }

  // Local plane only. No fabricated geographic boundaries or unprojected lon/lat.
  let regionId=0;
  function regions(cfg,host){
    const data=cfg.regions, unit=cfg.unit||'',pattern='vf-hatch-'+(++regionId);
    if(!data?.length||data.some(d=>!d.name||!Array.isArray(d.points)||d.points.length<3||d.points.some(p=>!p||!finite(p[0])||!finite(p[1]))||(d.value!=null&&!finite(d.value))))
      throw Error('regions: provide {name, value, points:[[x,y],...]}, with numeric coordinates');
    let xmin=Infinity,ymin=Infinity,xmax=-Infinity,ymax=-Infinity;
    for(const item of data)for(const [x,y] of item.points){xmin=Math.min(xmin,x);xmax=Math.max(xmax,x);ymin=Math.min(ymin,y);ymax=Math.max(ymax,y)}
    if(xmin===xmax||ymin===ymax)throw Error('regions: empty extent');
    const known=data.map(d=>d.value).filter(finite);
    const lo=cfg.min??(known.length?Math.min(...known):0),hi=cfg.max??(known.length?Math.max(...known):1);
    const paint=v=>!finite(v)?'url(#'+pattern+')':'color-mix(in srgb,'+tone(0)+' '+(hi===lo?65:20+Math.max(0,Math.min(1,(v-lo)/(hi-lo)))*75)+'%,var(--background))';
    const {root,out}=frame(cfg,host),panel=$('div','vf-map'),readout=$('div','vf-map-info'),legend=$('div','vf-scale'),menu=$('div','vf-switch');
    readout.setAttribute('aria-live','polite');
    const bar=$('i');
    bar.style.background='linear-gradient(90deg,'+paint(lo)+','+paint(hi)+')';
    if(known.length){if(lo===hi){bar.style.width='22px';legend.append(bar,num(lo)+unit)}else legend.append(num(lo),bar,num(hi)+unit)}
    if(known.length!==data.length)legend.append($('i','vf-missing vf-hatch'),$('span','',noData));
    out.append(readout,panel,legend,menu);
    const msg=d=>d.name+' · '+(finite(d.value)?num(d.value,5)+unit:noData);
    let active=cfg.index>=0&&cfg.index<data.length?cfg.index:0;
    const select=(i,notify=true)=>{
      if(!data[i])return;
      active=i;readout.textContent=msg(data[i]);
      [...menu.children].forEach((el,k)=>el.setAttribute('aria-pressed',String(i===k)));
      panel.querySelectorAll('polygon').forEach((el,k)=>el.setAttribute('aria-pressed',String(i===k)));
      if(notify)cfg.onSelect?.(data[i],i);
    };
    data.forEach((d,i)=>{
      const btn=$('button','',d.name);btn.type='button';btn.dataset.vizProbe='choice';btn.title=msg(d);
      btn.onclick=()=>select(i);menu.append(btn);
    });
    const center=pts=>{
      let a=0,x=0,y=0;
      for(let i=0;i<pts.length;i++){
        const [u,v]=pts[i],[s,t]=pts[(i+1)%pts.length],c=u*t-s*v;
        a+=c;x+=(u+s)*c;y+=(v+t)*c;
      }
      return a?[x/(3*a),y/(3*a)]:pts[0];
    };
    const draw=w=>{
      const dx=xmax-xmin,dy=ymax-ymin,scale=Math.min((w-(cfg.north?72:30))/dx,(cfg.height||360)/dy);
      const left=(w-scale*dx)/2,X=x=>left+(x-xmin)*scale,Y=y=>12+(ymax-y)*scale;
      const h=Y(ymin)+10;
      let body='<defs><pattern id="'+pattern+'" patternUnits="userSpaceOnUse" width="7" height="7"><rect width="7" height="7" fill="var(--background)"/><path d="M-1 1L1 -1M0 7L7 0M6 8L8 6" stroke="var(--border-strong)" stroke-width="1.4"/></pattern></defs>';
      data.forEach(d=>{
        body+='<polygon points="'+d.points.map(([x,y])=>X(x)+','+Y(y)).join(' ')+'" fill="'+paint(d.value)+'" role="button" aria-label="'+esc(msg(d))+'" data-tooltip="'+esc(msg(d))+'"/>';
      });
      const taken=[];
      data.forEach(d=>{
        const [u,v]=d.center||center(d.points),x=X(u),y=Y(v),r=Array.from(d.name).length*6.5+4;
        if(!d.center&&taken.some(([xx,yy,rr])=>Math.abs(x-xx)<r+rr&&Math.abs(y-yy)<18))return;
        if(x-r>=0&&x+r<=w){body+=text(x,y+4,d.name,'middle','vf-map-label');taken.push([x,y,r])}
      });
      if(cfg.north)body+='<path d="M'+(w-19)+' 18l-7 24 7-5 7 5Z" fill="currentColor"/>'+text(w-19,56,tr('北','北','N'));
      if(cfg.distanceUnit){
        const n=w*.20/scale,pow=10**Math.floor(Math.log10(n)),len=([5,2,1].find(m=>m*pow<=n)||1)*pow;
        body+='<path d="M6 '+(h+7)+'v6h'+len*scale+'v-6" stroke="currentColor" stroke-width="1.35" fill="none"/>'+text(len*scale+15,h+16,num(len,6)+' '+cfg.distanceUnit,'start');
      }
      const map=svg(w,Math.ceil(h+(cfg.distanceUnit?25:0)),body,cfg.title||tr('分區圖','分区图','Regions'));
      map.setAttribute('role','group');
      map.querySelectorAll('polygon').forEach((el,i)=>{el.onclick=()=>select(i)});
      panel.replaceChildren(map);
      select(active,false);
    };
    const dispose=observe(panel,draw);
    return {root,dispose,choose:select};
  }

  // Short setup for the bundled custom elements. Configuration stays in plain data.
  function widget(tag,cfg,host,attributes,props) {
    const box=$('section','vf'), el=$(tag);
    if(cfg.title&&tag==='viz-calendar')box.append($('h1','',cfg.title));
    for(const [k,v] of Object.entries({title:cfg.title,description:cfg.note,...attributes})){
      if(v===true)el.setAttribute(k,'');
      else if(v!=null&&v!==false)el.setAttribute(k,String(v));
    }
    for(const [k,v] of Object.entries(props))if(v!=null)el[k]=v;
    if(cfg.onSelect)el.addEventListener(tag==='viz-calendar'?'eventselect':'viz-state-change',
      e=>cfg.onSelect(e.detail.selection??e.detail.event,e.detail));
    box.append(el);
    if(tag==='viz-calendar'&&cfg.note)box.append($('div','vf-note',cfg.note));
    (typeof host==='string'?document.querySelector(host):host||document.body).append(box);
    return {root:box,element:el};
  }
  function waterfall(c,h) {
    const spans=c.spans.map(s=>Array.isArray(s)?{id:s[0],name:s[0],startMs:s[1],durationMs:s[2]-s[1],parentId:s[3]}:s);
    return widget('viz-waterfall',c,h,{compact:c.compact??spans.length<16},{spans,criticalPath:c.criticalPath,durationMs:c.durationMs,viewState:c.viewState});
  }
  function flame(c,h) {
    if(c.tree&&c.samples)throw Error('flame: supply a tree or chronological samples, not both');
    if(!c.tree&&!c.samples?.length)throw Error('flame: missing input');
    return widget('viz-flame-chart',c,h,{unit:c.unit,'thread-name':c.thread},{tree:c.tree,frames:c.frames,samples:c.samples,viewState:c.viewState});
  }
  function stack(c,h) {
    if(!c.error&&!c.frames?.length)throw Error('stack: missing input');
    const frames=c.frames?.map(f=>Array.isArray(f)?{name:f[0],file:f[1],line:f[2],column:f[3],kind:f[4]}:f);
    const viewState=c.viewState??(frames?.length<=12?{showRuntime:true}:undefined);
    return widget('viz-stack-trace',c,h,{'runtime-label':c.runtimeLabel},{error:c.error,frames,causes:c.causes,viewState});
  }
  function calendar(c,h) {
    const events=c.events.map(e=>Array.isArray(e)?{date:e[0],start:e[1],end:e[2],title:e[3],detail:e[4],tone:e[5]}:e);
    if(events.length>200)throw Error('calendar: split at 200 events');
    const ok=t=>typeof t==='string'&&/^(?:[01]\d|2[0-3]):[0-5]\d$|^24:00$/.test(t);
    const valid=d=>typeof d==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d))&&new Date(d).toISOString().slice(0,10)===d;
    const date=c.date||events.map(e=>e.date).filter(Boolean).sort()[0];
    if(date&&!valid(date))throw Error('calendar: invalid anchor date');
    for(const e of events)if(!e.title||!ok(e.start)||!ok(e.end)||e.start>=e.end||(e.date&&!valid(e.date)))
      throw Error('calendar: each event needs a title, valid date and increasing HH:MM times');
    const lower=events.reduce((t,e)=>e.start<t?e.start:t,'09:00'), upper=events.reduce((t,e)=>e.end>t?e.end:t,'17:00');
    const start=c.start||lower.slice(0,2)+':00';
    const end=c.end||String(+upper.slice(0,2)+(upper.slice(-2)!=='00')).padStart(2,'0')+':00';
    if(!ok(start)||!ok(end)||start>=end)throw Error('calendar: check start and end');
    return widget('viz-calendar',c,h,{date,view:c.view||(c.workweek?'week':'day'),start,end,workweek:c.workweek,
      interactive:c.interactive??true,now:c.now,'time-zone':c.timeZone},{events});
  }

  function form(cfg,host) {
    // The preview never submits. The same fields remain mounted across presentations.
    const {root,controls,out}=frame({},host);
    root.classList.add('vf-preview');
    const variants=cfg.variants||[], state=Object.create(null);
    let variant=0;
    const bindings=[], fields=Object.entries(cfg.fields||{});
    const panel=$('section','vf-form'), heading=$('header'), footer=$('footer');
    const textFor=v=>typeof v==='function'?v({...state},variant):v;
    if(cfg.title){
      heading.append($('h1','',cfg.title));panel.setAttribute('aria-label',cfg.title);
      if(document.querySelector('.vf')===root)document.title=cfg.title;
    }
    if(cfg.note)heading.append($('p','vf-note',cfg.note));
    if(heading.childElementCount)panel.append(heading);
    const result=$('div','vf-answer'), feedback=$('div','vf-feedback');
    result.setAttribute('aria-live','polite');feedback.setAttribute('role','status');
    const sync=(clear=true)=>{
      if(clear)feedback.textContent='';
      panel.dataset.expanded=String(variant>0||!variants.length);
      for(const update of bindings)update();
      result.textContent=textFor(cfg.summary)??'';
    };
    if(variants.length){
      const options=$('div','vf-switch');options.setAttribute('role','group');
      options.setAttribute('aria-label',tr('版面','版面','Layout'));
      variants.forEach((name,i)=>{
        const btn=$('button','',name);btn.type='button';btn.dataset.vizProbe='variant';
        btn.onclick=()=>{variant=i;sync()};
        bindings.push(()=>btn.setAttribute('aria-pressed',String(variant===i)));
        options.append(btn);
      });
      controls.append(options);
    }
    for(const [id,f] of fields) {
      const options=f.options;
      if(options&&(!Array.isArray(options)||!options.length))throw Error('form: options must be a nonempty list');
      const type=f.type||(options?'select':'text');
      const label=f.label||id, initial=f.value??(options?options[0]:type==='checkbox'?false:'');
      if(options&&!options.includes(initial))throw Error('form: field value must be an option');
      state[id]=initial;
      const row=$('div','vf-field'), left=$('div','vf-field-label'), name=$('span','',label);
      const hint=$('small','vf-hint'), note=$('small','vf-hint');
      const edit=$('div','vf-edit');
      left.append(name,hint);row.append(left,edit);
      const onInput=v=>{state[id]=v;sync()};
      const disabled=()=>Boolean(textFor(f.disabled));
      if(options) {
        const select=$('select','form-select');select.name=id;select.setAttribute('aria-label',label);
        select.dataset.vizProbe='field';
        options.forEach((opt,i)=>select.add(new Option(String(opt),String(i))));
        select.onchange=()=>onInput(options[select.selectedIndex]);
        const group=$('div','vf-toggles');group.setAttribute('role','group');group.setAttribute('aria-label',label);
        options.forEach(opt=>{
          const option=$('button','',opt);option.type='button';option.onclick=()=>onInput(opt);group.append(option);
        });
        edit.append(select,group,note);
        bindings.push(()=>{
          const segmented=type==='buttons'||(variant>0&&options.length<=4);
          group.hidden=!segmented;select.hidden=segmented;select.disabled=disabled();select.selectedIndex=options.indexOf(state[id]);
          [...group.children].forEach((b,i)=>{b.disabled=disabled();b.setAttribute('aria-pressed',String(options[i]===state[id]))});
        });
      } else {
        if(!['text','email','number','date','checkbox'].includes(type))throw Error('form: unsupported field type');
        const input=$('input',type==='checkbox'?'form-check-input':'form-control');
        input.type=type;input.name=id;input.setAttribute('aria-label',label);
        if(f.placeholder)input.placeholder=f.placeholder;
        if(type==='checkbox')input.checked=Boolean(initial);else input.value=initial;
        input.oninput=()=>onInput(type==='checkbox'?input.checked:type==='number'&&input.value!==''?input.valueAsNumber:input.value);
        edit.append(input,note);
        bindings.push(()=>input.disabled=disabled());
      }
      bindings.push(()=>{
        row.hidden=Boolean(textFor(f.hidden));
        note.textContent=disabled()?textFor(f.reason)??'':'';
        hint.textContent=!note.textContent&&(variant>0||!variants.length)?textFor(f.hint)??'':'';
      });
      panel.append(row);
    }
    panel.append(result);
    const actions=cfg.actions||(cfg.action?[cfg.action]:[]);
    for(const [i,action] of actions.entries()){
      const btn=$('button','btn'+(i===actions.length-1?' btn-primary':''),action[0]);
      btn.type='button';
      btn.dataset.vizProbe='feedback';
      btn.onclick=()=>{feedback.textContent=String(textFor(action[1])??'')};
      bindings.push(()=>btn.disabled=Boolean(textFor(action[2])));
      footer.append(btn);
    }
    if(actions.length)panel.append(footer,feedback);
    out.append(panel);sync();
    return {root,get state(){return {...state}}};
  }

  // A configurable choice matrix: one required answer per row. Nothing leaves this page.
  function pick(cfg,host) {
    const cols=cfg.columns,rows=cfg.rows;
    if(!Array.isArray(cols)||cols.length<2||!Array.isArray(rows)||!rows.length||
        rows.some(r=>!Array.isArray(r)||r.length!==cols.length+1))throw Error('pick: give each row a label followed by one value per column');
    const {root,out}=frame(cfg,host);
    const names=cols.map(c=>Array.isArray(c)?c.join(' · '):String(c));
    const state=rows.map(()=>-1),buttons=[];
    const field=$('div','vf-pick'),panel=$('section','vf-pick-review'),grid=$('div','vf-pick-grid');
    const header=$('h2'),live=$('div','vf-pick-live'),foot=$('div','vf-pick-tools');
    const reset=$('button','btn',cfg.reset||tr('重來','重来','Start over'));
    const send=$('button','btn btn-primary',cfg.confirm||tr('確認','确认','Confirm'));
    const before=cfg.preview||tr('預覽','预览','Preview'),after=cfg.result||tr('已確認','已确认','Confirmed');
    let done=false;
    field.style.setProperty('--pick-cols',cols.length);
    field.classList.toggle('vf-pick-many',cols.length>3);
    reset.type=send.type='button';
    send.dataset.pickConfirm='';reset.dataset.pickReset='';
    live.setAttribute('aria-live','polite');live.setAttribute('aria-atomic','true');
    header.tabIndex=-1;
    function sync(){
      const filled=state.filter(n=>n>=0).length;
      send.disabled=filled!==rows.length||done;
      send.hidden=field.hidden=done;
      reset.disabled=!done&&!filled;
      header.textContent=done?after:before+' · '+filled+' / '+rows.length;
      const summary=$('dl');
      rows.forEach(([name,...vals],i)=>{
        const idx=state[i],has=idx>=0;
        const line=$('div'),label=$('dt','',name),value=$('dd','',has?vals[idx]:tr('未選','未选','Not selected'));
        if(has)value.append($('small','',names[idx]));
        line.append(label,value);summary.append(line);
        buttons[i].forEach((b,j)=>b.setAttribute('aria-pressed',String(idx===j)));
      });
      live.replaceChildren(summary);
    }
    for(const [i,[label,...values]] of rows.entries()){
      const line=$('div','vf-pick-row');
      line.setAttribute('role','group');line.setAttribute('aria-label',label);
      line.append($('div','vf-pick-key',label));
      buttons.push(values.map((val,j)=>{
        const b=$('button','vf-pick-item'),col=cols[j];
        const name=$('span','vf-pick-name',Array.isArray(col)?col[0]:col);
        if(Array.isArray(col)&&col[1]!=null)name.append($('small','',col[1]));
        b.type='button';b.dataset.pickRow=i;b.dataset.pickCol=j;
        b.setAttribute('aria-label',[label,names[j],val].join(' · '));
        b.append(name,$('strong','',val));
        b.onclick=()=>{if(!done){state[i]=j;sync()}};
        line.append(b);return b;
      }));
      grid.append(line);
    }
    send.onclick=()=>{if(state.some(j=>j<0)||done)return;done=true;sync();header.focus()};
    reset.onclick=()=>{done=false;state.fill(-1);sync();buttons[0][0].focus()};
    field.append(grid);foot.append(reset,send);panel.append(header,live,foot);
    out.append(field,panel);sync();
    return {root,get state(){return {indices:state.slice(),confirmed:done}}};
  }

  // Inclusive calendar dates. Resolve finish-to-start dependencies without reordering the visible tasks.
  function gantt(cfg,host) {
    const day=86400000, tasks=cfg.tasks;
    const date=raw=>{
      const s=Number.isInteger(raw)&&cfg.month ? cfg.month+'-'+String(raw).padStart(2,'0') : raw;
      if(typeof s!=='string'||!/^\d{4}-\d\d-\d\d$/.test(s))throw Error('gantt: use YYYY-MM-DD, or day numbers with month:"YYYY-MM"');
      const d=Date.parse(s+'T00:00:00Z');
      if(!finite(d)||new Date(d).toISOString().slice(0,10)!==s)throw Error('gantt: invalid date '+s);
      return d/day;
    };
    const iso=d=>new Date(d*day).toISOString().slice(0,10);
    if(!Array.isArray(tasks)||!tasks.length)throw Error('gantt: tasks are [name, start, end, optional predecessors]');
    const defs=new Map();
    for(const [name,start,end,after=[]] of tasks){
      const a=date(start),z=date(end);
      if(!name||defs.has(name)||z<a)throw Error('gantt: use unique labels and a non-decreasing date range');
      defs.set(name,{name,a,z,after:Array.isArray(after)?after:[after]});
    }
    const [adjust,max,initial=0]=cfg.extend||[];
    if(cfg.extend&&(!defs.has(adjust)||!Number.isInteger(max)||max<=0||!Number.isInteger(initial)||initial<0||initial>max))
      throw Error('gantt: extend is [task name, maximum extra days, optional starting amount]');
    const schedule=extra=>{
      const done=new Map(),active=new Set();
      function resolve(name){
        if(done.has(name))return done.get(name);
        if(active.has(name))throw Error('gantt: circular dependency at '+name);
        const def=defs.get(name);
        if(!def)throw Error('gantt: unknown task '+name);
        active.add(name);
        const a=Math.max(def.a,...def.after.map(label=>resolve(label).z+1));
        const item={name,a,z:a+(def.z-def.a)+(name===adjust?extra:0),after:def.after};
        done.set(name,item);active.delete(name);
        return item;
      }
      return Array.from(defs.keys(),resolve);
    };
    const last=s=>Math.max(...s.map(t=>t.z));
    const base=schedule(0),limit=schedule(max||0),left=Math.min(...base.map(t=>t.a)),right=last(limit);
    const span=right-left+1,year=iso(left).slice(0,4)!==iso(right).slice(0,4);
    const fmt=d=>year?iso(d):iso(d).slice(5).replace('-','/');
    const days=n=>n+(zh?tr(' 天',' 天',''):n===1?' day':' days');
    const controls=cfg.extend?{extra:[cfg.label||adjust+tr('延長','延长',' · extension'),0,max,initial,1,zh?' 天':' d']}:{};
    return scene({...cfg,controls,draw({extra=0},ui){
      const entries=schedule(extra),end=last(entries),w=ui.width,x=d=>(d-left)*w/span;
      ui.stats([[cfg.finish||tr('完工日','完工日','Completion'),iso(end)],[tr('總工期','总工期','Duration'),days(end-left+1)]]);
      const wrap=$('div','vf-project');
      const stride=Math.max(1,Math.ceil((year?94:51)*span/w));
      const major=[];
      for(let i=0;i<span;i+=stride)major.push(left+i);
      const grid=major.map(d=>'<path class="vf-guide" d="M'+x(d)+' 1v24"/>').join('');
      let weekends='';
      if(span<=95)for(let i=left;i<=right;i++){
        if([0,6].includes(new Date(i*day).getUTCDay()))weekends+='<rect x="'+x(i)+'" y="1" width="'+(w/span)+'" height="24" fill="var(--muted-foreground)" opacity=".13"/>';
      }
      const labels=major.filter(d=>d===left||x(d)+measure(fmt(d),12)<w-2).map(d=>text(x(d)+1,14,fmt(d),'start','vf-axis')).join('');
      wrap.append(svg(w,22,labels,tr('起始日','起始日','Dates')));
      entries.forEach(({name,a,z,after},i)=>{
        const line=$('div','vf-project-lane'),head=$('div','vf-project-title');
        const duration=days(z-a+1);
        const range=fmt(a)+(z===a?'':' – '+fmt(z));
        head.append($('strong','',name),$('span','',range+' · '+duration));
        const active=name===adjust,changed=a>base[i].a;
        const width=x(z+1)-x(a);
        const bar='<rect x="'+x(a)+'" y="4" width="'+width+'" height="18" rx="'+Math.min(3,width/2)+'" fill="'+tone(active?1:0)+'" opacity="'+(active||changed?1:.87)+'"/>';
        const rail='<rect y="1" width="'+w+'" height="24" rx="3" fill="var(--muted)"/>';
        line.append(head,svg(w,26,rail+weekends+grid+bar,name+' · '+range));
        if(after.length&&cfg.dependencies!==false)line.append($('small','',tr('前置　','前置　','After  ')+after.join(zh?'、':', ')));
        wrap.append(line);
      });
      ui.add(wrap);
      if(weekends)ui.note(tr('底紋為週末，工期包含起訖日。','底纹为周末，工期包含起止日。','Weekends are shaded. Durations include both dates.'));
    }},host);
  }

  // Exact intersections. The equal-radius circles encode membership, never area.
  let setSeq=0;
  // A small named Venn diagram. Allocate space from measured label extents, with each id written once.
  function namedSets(cfg,host,names,buckets,universe){
    if(names.length!==2)throw Error('sets: names mode needs two sets');
    const ops=cfg.options??[tr('僅','仅','Only ')+names[0],tr('僅','仅','Only ')+names[1],tr('兩者皆有','两者都有','Both'),tr('至少一個','至少一个','Either or both')];
    if(!Array.isArray(ops)||ops.length!==4)throw Error('sets: options are A only, B only, intersection, union');
    const multi=cfg.multi===true,none=cfg.none||tr('皆無','都没有','Neither');
    const extra=universe&&(buckets[0].length>0||cfg.none!=null||cfg.index===4||cfg.showEmpty);
    const opts=multi?ops.slice(0,3):ops.slice();
    if(extra)opts.push(none);
    const idx=multi?(cfg.selected??[]):cfg.index??2,unit=cfg.unit??'';
    if(multi?!Array.isArray(idx):(!Number.isInteger(idx)||idx<0||idx>=opts.length))throw Error('sets: invalid starting selection');
    const groups=[1,2,3],xs=[0,.199,.801,.5];
    const extents=groups.map(m=>[Math.max(8,...buckets[m].map(s=>measure(s,14)*.54))+6,Math.max(1,buckets[m].length)*11+2]);
    const fits=(w)=>extents.every(([half,h],i)=>Math.hypot((i===2?.17:.131)*w+half,h)<.315*w-4&&(i===2||half<w*.145))&&names.every(s=>measure(s,14)*1.08<w*.46);
    let min=270;
    while(!fits(min)&&min<1000)min+=8;
    if(!fits(min))throw Error('sets: labels too dense for names mode. Use standard sets');
    const prompt=cfg.axis||(multi?tr('選擇區域，可複選','选择区域，可多选','Choose one or more regions'):tr('區域','区域','Area'));
    return scene({...cfg,controls:{mode:[prompt,opts,idx]},draw({mode},ui){
      const key=m=>m?m-1:multi?3:4;
      const active=m=>multi?mode.includes(key(m)):mode===3?m>0:mode===key(m);
      const choose=m=>{
        const k=key(m);
        ui.set({mode:!multi?k:active(m)?mode.filter(i=>i!==k):[...mode,k].sort((a,b)=>a-b)});
      };
      const picked=buckets.flatMap((ids,m)=>active(m)?ids:[]);
      const w=Math.max(min,Math.min(610,ui.width)),r=w*.315,x=w/2,y=r+37,h=y+r+8;
      const a=x-.17*w,b=x+.17*w,d=Math.sqrt(r*r-(b-x)**2);
      const line=(wide,sweep,py)=>' A'+r+' '+r+' 0 '+wide+' '+sweep+' '+x+' '+py;
      const begin='M'+x+' '+(y-d);
      const areas=[null,begin+line(1,0,y+d)+line(0,1,y-d)+'Z',begin+line(1,1,y+d)+line(0,0,y-d)+'Z',begin+line(0,0,y+d)+line(0,0,y-d)+'Z'];
      const wrap=$('div','vf-scroll vf-named-sets');
      let s=groups.map(m=>'<path class="vf-set-area" data-region="'+m+'" data-picked="'+active(m)+'" d="'+areas[m]+'" fill="'+(active(m)?tone(0):'var(--muted-foreground)')+'" fill-opacity="'+(active(m)?.18:.045)+'"/>').join('');
      [a,b].forEach((cx,i)=>{
        s+='<circle cx="'+cx+'" cy="'+y+'" r="'+r+'" fill="none" stroke="'+tone(i)+'" stroke-width="1.8" '+(i?'stroke-dasharray="6 4"':'')+'/>';
        s+='<text x="'+w*(i?.75:.25)+'" y="19" text-anchor="middle" font-weight="650" font-size="14" fill="'+tone(i)+'">'+esc(names[i])+'</text>';
      });
      groups.forEach(m=>{
        const list=buckets[m];
        list.forEach((id,i)=>{
          const pos=y+(i-(list.length-1)/2)*22;
          s+='<text class="vf-member" data-picked="'+active(m)+'" data-mask="'+m+'" x="'+(w*xs[m])+'" y="'+(pos+5)+'" text-anchor="middle">'+esc(id)+'</text>';
        });
      });
      const status=$('div','vf-roster-status');
      status.setAttribute('aria-live','polite');status.append($('span','',multi?tr('已選','已选','Selected'):opts[mode]),$('strong','',num(picked.length,0)+unit));
      const alt=groups.map(m=>opts[m-1]+' · '+(buckets[m].join(zh?'、':', ')||'—')).join(' / ');
      const fig=svg(w,h,s,alt);fig.style.width=w+'px';
      fig.addEventListener('click',ev=>{
        const el=ev.target.closest('[data-region],[data-mask]');
        if(el)choose(Number(el.dataset.region??el.dataset.mask));
      });
      if(w>ui.width){wrap.tabIndex=0;wrap.setAttribute('role','region');wrap.setAttribute('aria-label',cfg.title||alt)}
      wrap.append(fig);
      ui.add(status,wrap);
      if(extra){
        const others=$('button','vf-outside',none+' · '+(buckets[0].join(zh?'、':', ')||'—'));
        others.type='button';others.onclick=()=>choose(0);
        others.dataset.picked=String(active(0));others.setAttribute('aria-pressed',String(active(0)));ui.add(others);
      }
      if(multi){
        const list=$('div','vf-roster-list',(picked.join(zh?'、':', ')||'—'));
        list.setAttribute('aria-live','polite');
        const actions=$('div','vf-options vf-switch');
        for(const [label,indices] of [[tr('全選','全选','All'),opts.map((_,i)=>i)],[tr('清除','清除','Clear'),[]]]){
          const button=$('button','',label);button.type='button';button.onclick=()=>ui.set({mode:indices});
          actions.append(button);
        }
        ui.add(list,actions);
      }
    }},host);
  }
  function sets(cfg,host){
    const groups=Object.entries(cfg.sets||{}),n=groups.length;
    if(n<2||n>8)throw Error('sets: use 2–8 named member arrays in sets');
    function ids(list,name){
      if(!Array.isArray(list)||list.some(v=>(typeof v!=='string'&&!finite(v))||String(v).trim()===''))
        throw Error('sets: '+name+' needs an array of nonempty strings or numbers');
      return new Set(list.map(String));
    }
    const members=groups.map(([name,list])=>ids(list,name)),names=groups.map(([name])=>name);
    const all=cfg.universe==null?null:ids(cfg.universe,'universe');
    const flags=new Map([...(all||[])].map(id=>[id,0]));
    members.forEach((list,i)=>list.forEach(id=>{
      if(all&&!all.has(id))throw Error('sets: universe is missing '+id);
      flags.set(id,(flags.get(id)||0)|(1<<i));
    }));
    const buckets=Array.from({length:1<<n},()=>[]);
    for(const [id,mask] of flags)buckets[mask].push(id);
    if(cfg.names||cfg.members===true||cfg.multi===true)return namedSets(cfg,host,names,buckets,Boolean(all));
    const join=list=>list.join(zh?'、':', ');
    const outside=tr('皆無','皆无','None');
    const namesFor=(mask,inside)=>names.filter((_,i)=>Boolean(mask&(1<<i))===inside);
    const count=m=>buckets[m].length;
    const label=m=>join(namesFor(m,true))||outside;
    const {root,out}=frame(cfg,host),panel=$('div','vf-sets'),left=$('div','vf-set-visual');
    const summary=$('div','vf-set-summary'),detail=$('div','vf-set-detail'),buttons=new Map();
    detail.setAttribute('aria-live','polite');
    panel.append(left,summary);out.append(panel);
    const key=$('div','vf-set-key');
    names.forEach((name,i)=>{
      const tag=$('span'),num=$('b','',members[i].size);
      tag.innerHTML=dot(i)+esc(name);tag.append(num);key.append(tag);
    });
    summary.append(key,detail);
    const heading=tr('已選區域','所选区域','Selected region');
    const included=tr('包含','包含','In');
    const excluded=tr('未包含','不包含','Not in');
    const items=cfg.memberLabel||tr('成員','成员','Members');
    const note=cfg.hint??(n<4?tr('點選區域查看成員。數字為各區獨有的數量。','点选区域查看成员。数字为各区独有的数量。','Select a region to inspect its members. Counts are exclusive.'):
      tr('每列表示一種組合，只列有成員的組合。','每行表示一种组合，只列有成员的组合。','Each row is an exact combination. Empty groups are omitted.'));
    if(note)summary.append($('p','vf-note',note));
    const apply=mask=>{
      for(const [m,b] of buttons)b.setAttribute('aria-pressed',m===mask);
      const list=buckets[mask];
      const line=$('strong','vf-set-n',num(list.length,0)+(cfg.unit||''));
      const info=$('dl'),row=(k,v)=>{info.append($('dt','',k),$('dd','',v))};
      row(included,label(mask));
      row(excluded,join(namesFor(mask,false))||outside);
      row(items,join(list)||'—');
      detail.replaceChildren($('span','vf-set-head',heading),line,info);
    };
    let shade=()=>{};
    const choose=m=>{
      if(!buttons.has(m))return;
      apply(m);shade(m);
      cfg.onSelect?.(buckets[m].slice(),namesFor(m,true));
    };
    const button=m=>{
      const e=$('button');
      e.type='button';e.dataset.vizProbe='intersection';e.dataset.mask=String(m);
      e.setAttribute('aria-label',label(m)+' · '+num(count(m),0)+(cfg.unit||''));
      e.onclick=()=>choose(m);buttons.set(m,e);return e;
    };
    if(n<4){
      const triple=n===3,W=360,H=triple?356:265;
      const xy=triple?[[125,126],[235,126],[180,221]]:[[124,131],[236,131]],r=102;
      const pos=triple?[[321,302],[64,108],[296,108],[180,79],[180,270],[109,197],[251,197],[180,158]]:
        [[323,218],[73,131],[287,131],[180,131]];
      const mid='vf-intersection-'+(++setSeq),drawing=$('div','vf-venn');
      drawing.style.aspectRatio=W+'/'+H;
      const circle=(i,s)=>'<circle cx="'+xy[i][0]+'" cy="'+xy[i][1]+'" r="'+r+'" '+s+'/>';
      const shapes=xy.map((_,i)=>circle(i,'fill="'+tone(i)+'" fill-opacity=".064" stroke="'+tone(i)+'" stroke-width="1.7"')).join('');
      const chart=svg(W,H,shapes,cfg.title||tr('集合交集','集合交集','Set intersections'));
      chart.setAttribute('role','presentation');
      chart.removeAttribute('aria-label');
      const layer=document.createElementNS('http://www.w3.org/2000/svg','g');
      chart.prepend(layer);
      shade=m=>{
        const ids=xy.map((_,i)=>mid+'-'+i);
        const defs=xy.map((_,i)=>{
          const active=(m&(1<<i))!==0;
          return '<mask maskUnits="userSpaceOnUse" x="0" y="0" width="100%" height="100%" id="'+ids[i]+'">'+
            '<rect width="100%" height="100%" fill="'+(active?'black':'white')+'"/>'+circle(i,'fill="'+(active?'white':'black')+'"')+'</mask>';
        }).join('');
        const tint='<rect width="'+W+'" height="'+H+'" rx="7" fill="'+tone(0)+'" opacity=".16"/>';
        layer.innerHTML='<defs>'+defs+'</defs>'+ids.reduce((s,id)=>'<g mask="url(#'+id+')">'+s+'</g>',tint);
      };
      drawing.append(chart);
      chart.addEventListener('click',e=>{
        const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(chart.getScreenCTM().inverse());
        const m=xy.reduce((m,[x,y],i)=>Math.hypot(p.x-x,p.y-y)<=r?m|(1<<i):m,0);
        choose(m);
      });
      function place(node,x,y){
        node.style.left=x/W*100+'%';node.style.top=y/H*100+'%';drawing.append(node);
      }
      for(let i=0;i<n;i++){
        const title=$('span','vf-set-name',names[i]);
        title.style.color=tone(i);
        place(title,...[[95,10],[265,10],[180,343]][i]);
      }
      pos.forEach(([x,y],m)=>{
        if(!all&&!m)return;
        const node=button(m);
        node.textContent=num(count(m),0);
        if(node.textContent.length>3)node.classList.add('is-many');
        place(node,x,y);
        if(!m)place($('span','vf-set-none',outside),x,y+30);
      });
      left.append(drawing);
    }else{
      const order=buckets.map((_,m)=>m).filter(count).sort((i,j)=>count(j)-count(i)||i-j);
      if(!order.length)throw Error('sets: supply one or more members');
      const sheet=$('div','vf-upset');
      sheet.style.setProperty('--n',n);
      const head=$('div','vf-upset-axis');
      names.forEach((name,i)=>{
        const text=$('span','',String(i+1));text.title=name;head.append(text);
        key.children[i].prepend($('small','',(i+1)+' '));
      });
      sheet.append(head);
      for(const m of order){
        const row=button(m);
        for(let i=0;i<n;i++)row.append($('i',m&(1<<i)?'on':''));
        const bar=$('span');bar.style.width=(100*count(m)/count(order[0]))+'%';
        row.append(bar,$('b','',num(count(m),0)));
        sheet.append(row);
      }
      left.append(sheet);
    }
    const keys=[...buttons.keys()];
    const best=keys.reduce((a,b)=>count(b)>count(a)?b:a,keys.at(-1));
    if(cfg.mask!=null&&!buttons.has(+cfg.mask))throw Error('sets: mask is not a visible group');
    const init=cfg.mask!=null?+cfg.mask:best;
    apply(init);shade(init);
    return {root,choose};
  }


  // Grouped metrics share a single filtered source of truth with the detail table.
  function pivot(cfg,host){
    const {data,group,metrics,filters=[]}=cfg;
    if(!Array.isArray(data)||!data.length||!Array.isArray(metrics)||!metrics.length||!Array.isArray(filters))
      throw Error('pivot: use data:csvRows, group, metrics and optional filters');
    const header=Object.keys(data[0]),columns=cfg.columns??header;
    const field=k=>{
      if(!header.includes(k))throw Error('pivot: unknown column '+k);
      return k;
    };
    field(group);columns.forEach(field);
    const empty=v=>v==null||typeof v==='string'&&!v.trim();
    const get=(r,k)=>empty(r[k])?null:String(r[k]);
    const blank=tr('空白','空白','Blank');
    const numeric=(r,k)=>{
      const v=r[k];
      if(empty(v))return null;
      if(!['string','number'].includes(typeof v)||!finite(Number(v)))throw Error('pivot: non-numeric value in '+k);
      return Number(v);
    };
    const agg=metrics.map((m,i)=>{
      if(typeof m==='string')m={sum:m};
      const modes=['sum','count','mean','min','max','ratio','unique'].filter(k=>Object.hasOwn(m,k));
      if(modes.length!==1)throw Error('pivot: use one summary per metric');
      const mode=modes[0],key=m[mode];
      if(mode==='ratio'){
        if(!Array.isArray(key)||key.length!==2)throw Error('pivot: ratio:[numerator,denominator]');
        key.forEach(field);
      }else if(mode!=='count'||key!==true)field(key);
      const unit=m.unit??'';
      const defaultName=mode==='ratio'?key.join(' / '):key===true?tr('筆數','笔数','Rows'):key;
      const compute=rows=>{
        if(mode==='count')return key===true?rows.length:rows.filter(r=>!empty(r[key])).length;
        if(mode==='unique')return new Set(rows.map(r=>get(r,key)).filter(x=>x!==null)).size;
        if(mode==='ratio'){
          let a=0,b=0;
          for(const r of rows){
            const x=numeric(r,key[0]),y=numeric(r,key[1]);
            if(x==null||y==null)continue;
            a+=x;b+=y;
          }
          return b===0?null:a/b*(m.factor??(['%','％'].includes(unit)?100:1));
        }
        let value=null,n=0;
        for(const r of rows){
          const x=numeric(r,key);
          if(x==null)continue;
          value=value===null?x:mode==='max'?Math.max(x,value):mode==='min'?Math.min(x,value):value+x;
          n++;
        }
        return n&&mode==='mean'?value/n:value;
      };
      return {name:m.name??defaultName,unit,target:m.target,max:m.ceiling,digits:m.digits,compute};
    });
    const controls={},options=filters.map((k,j)=>{
      field(k);
      const values=[...new Set(data.map(r=>get(r,k)))];
      const labels=values.map(v=>v==null?'('+blank+')':v);
      controls['f'+j]=[k,[tr('全部','全部','All'),...labels],0];
      return values;
    });
    const scope=filters.length>1;
    const displayName=k=>k==null?'('+blank+')':k;
    const ranking=cfg.rank;
    const rate=vals=>{
      const raw=ranking(vals.slice());
      if(raw==null||raw===false)return null;
      const keys=Array.isArray(raw)?raw:[raw];
      if(!keys.length||keys.some(v=>v!=null&&!finite(v)))throw Error('pivot: rank must return a number, numeric array or null');
      return keys.some(v=>v==null)?null:keys;
    };
    const compare=(a,b)=>{
      if(a.order.length!==b.order.length)throw Error('pivot: rank keys must be the same length');
      for(let i=0;i<a.order.length;i++){
        const diff=b.order[i]-a.order[i];if(diff)return diff;
      }
      return 0;
    };
    return scene({title:cfg.title,note:cfg.note,controls,groupLabels:scope,reset:cfg.reset??scope,draw(s,ui){
      const values=filters.map((k,j)=>options[j][s['f'+j]-1]);
      const buckets=new Map();
      for(const r of data){
        if(!filters.every((k,j)=>values[j]===undefined||get(r,k)===values[j]))continue;
        const id=get(r,group);
        if(!buckets.has(id))buckets.set(id,[]);
        buckets.get(id).push(r);
      }
      if(!buckets.size){ui.note(tr('沒有符合條件的紀錄','没有符合条件的记录','No matching records'));return}
      const groups=[...buckets].map(([key,rows])=>{
        const vals=agg.map(m=>m.compute(rows));
        return {key,rows,vals,order:ranking?rate(vals):null};
      });
      const ranked=groups.filter(t=>t.order).sort(compare);
      const top=ranked.filter(t=>!compare(t,ranked[0]));
      const selected=groups.find(t=>s.key===t.key)||top[0]||groups[0];
      const render=(v,m)=>v==null?noData:num(v,m.digits??2)+m.unit;
      if(ranking){
        const rows=[[cfg.rankLabel||tr('首位','首位','Top'),top.map(t=>displayName(t.key)).join(zh?'、':', ')||'—']];
        if(top.length===1)agg.forEach((m,j)=>rows.push([m.name,render(top[0].vals[j],m),j]));
        ui.stats(rows);
      }
      const pos=groups.indexOf(selected);
      ui.bars({
        labels:groups.map(t=>displayName(t.key)),index:pos,select:i=>ui.set({key:groups[i].key}),
        series:agg.map((m,j)=>({...m,data:groups.map(t=>t.vals[j])})),
        independent:cfg.independent,
        detail:(vs,i)=>{
          const current=groups[i];
          if(cfg.detail)return cfg.detail(vs,i);
          if(!ranking)return;
          if(!current.order)return tr('未入選','未入选','Excluded');
          return top.includes(current)?(cfg.rankLabel||tr('首位','首位','Top')):tr('✓ 入選','✓ 入选','✓ Eligible');
        }
      });
      if(cfg.details===false)return;
      const caption=displayName(selected.key)+' · '+num(selected.rows.length,0)+tr(' 筆',' 笔',' rows');
      ui.table(columns,selected.rows.map(r=>columns.map(k=>empty(r[k])?null:r[k])),
        {sort:true,caption,maxHeight:cfg.maxHeight??310,pageSize:120,pageKey:[selected.key,...values]});
    }},host);
  }


  // Inspect a fixed coordinate system through interchangeable viewports.
  function viewport(cfg,host) {
    const [W,H]=cfg.size||[], items=cfg.boxes||[], unit=cfg.unit??'px', maxZoom=cfg.maxZoom??1;
    if(![W,H,maxZoom].every(v=>finite(v)&&v>0)||maxZoom<1)throw Error('viewport: check size [width,height] and maxZoom');
    const specs=(cfg.ratios||[[W,H]]).map(v=>{
      const pair=typeof v==='string'?v.split(/[:∶/]/).map(Number):v;
      if(!Array.isArray(pair)||pair.length!==2||!pair.every(x=>finite(x)&&x>0))throw Error('viewport: use positive aspect ratios such as "3:2"');
      return {name:pair.join(':'),ratio:pair[0]/pair[1]};
    });
    if(!specs.length)throw Error('viewport: supply at least one aspect ratio');
    if(cfg.image&&!/^data:image\/(?:png|webp|jpeg|gif);base64,[+/=a-zA-Z\d]+$/.test(cfg.image))throw Error('viewport: use an embedded PNG, WebP, JPEG or GIF');
    const boxes=items.map((row,i)=>{
      const [name,x,y,w,h,tint]=row;
      if(name==null||![x,y,w,h].every(finite)||w<=0||h<=0)throw Error('viewport: each region needs [label,x,y,width,height]');
      return {name:String(name),x,y,w,h,tint:tint||tone(i)};
    });
    if(!boxes.length&&!cfg.image)throw Error('viewport: supply boxes or an embedded image');
    if(!Number.isInteger(cfg.digits??2)||(cfg.digits??2)<0||cfg.digits>10)throw Error('viewport: digits must be from 0 to 10');
    const {root,controls,out}=frame(cfg,host);
    root.classList.add('vf-viewer');
    const dims=(w,h)=>num(w,2)+' × '+num(h,2)+(unit?' '+unit:'');
    const clamp=(n,a,b)=>Math.max(a,Math.min(b,n));
    const home=clamp(Number.isInteger(cfg.index)?cfg.index:0,0,specs.length-1);
    const group=$('div','vf-switch');
    let index=home,zoom=1,dx=.5,dy=.5,drag=null,layout=null;
    const choose=i=>{index=i;zoom=1;dx=dy=.5;update()};
    if(specs.length>1){
      group.setAttribute('role','group');
      group.setAttribute('aria-label',tr('比例','比例','Aspect ratio'));
      specs.forEach(({name},i)=>{
        const btn=$('button','',name);
        btn.type='button';btn.dataset.vizProbe='choice';btn.onclick=()=>choose(i);group.append(btn);
      });
      controls.append(group);
    }
    const recenter=$('button','vf-reset vf-center',tr('置中','居中','Center'));
    recenter.type='button';recenter.onclick=()=>{dx=dy=.5;update()};
    function range(label,lo,hi,step,set){
      const input=$('input');
      input.type='range';input.min=lo;input.max=hi;input.step=step;
      const {wrap,show}=precisionSlider(label,input);
      input.oninput=()=>{set(input.valueAsNumber,+input.max);update()};
      controls.append(wrap);
      return (n,s,usable=true,max=hi,increment=step)=>{
        input.max=max;input.step=increment;
        wrap.hidden=!usable;input.disabled=!usable;input.value=n;
        show(s);
      };
    }
    const zRange=maxZoom>1?range(tr('縮放','缩放','Zoom'),1,maxZoom,.01,v=>zoom=v):null;
    const sliders=$('div','vf-pan');
    // The pan editor and its numeric readout both use original coordinates.
    function pan(label,axis,set){
      let span;
      const move=range(label,0,1,.01,(v,max)=>set(v===max?1:clamp(v/span,0,1)));
      return (value,extent,usable)=>{
        span=extent;
        const digits=usable?clamp(2-Math.floor(Math.log10(span)),2,12):2;
        move(value,axis+' = '+num(value,digits),usable,+span.toFixed(digits),10**-digits);
      };
    }
    const xr=pan(tr('水平位置','水平位置','Horizontal position'),'x',v=>dx=v);
    const yr=pan(tr('垂直位置','垂直位置','Vertical position'),'y',v=>dy=v);
    sliders.append(...[...controls.querySelectorAll('.vf-slider')].slice(-2),recenter);
    controls.append(sliders);
    const canvases=$('div','vf-compare'),source=$('figure'),result=$('figure');
    const sourceTitle=$('figcaption','',tr('原圖','原图','Original')+' · '+dims(W,H)),previewTitle=$('figcaption');
    const left=$('div','vf-view'),right=$('div','vf-view'),readout=$('div','vf-coverage');
    source.append(sourceTitle,left);result.append(previewTitle,right);
    canvases.append(source,result);out.append(canvases);
    if(boxes.length)out.append(readout);
    const available=()=>left.clientWidth||out.clientWidth;
    function draw(view,full){
      const [vx,vy,vw,vh]=view, target=full?left:right;
      const cap=(out.clientWidth<520?186:308);
      const width=Math.max(1,Math.min(target.clientWidth||available(),cap*vw/vh));
      const scale=width/vw, height=vh*scale;
      const plot=svg(width,height,'',full?sourceTitle.textContent:previewTitle.textContent);
      plot.setAttribute('viewBox',view.join(' '));plot.style.width=width+'px';plot.style.height=height+'px';
      const add=(tag,attrs)=>{
        const n=document.createElementNS(plot.namespaceURI,tag);
        for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);
        plot.append(n);return n;
      };
      const style={'vector-effect':'non-scaling-stroke'};
      if(cfg.image)add('image',{href:cfg.image,x:0,y:0,width:W,height:H,preserveAspectRatio:'none'});
      const placed=[],labels=[];
      for(const b of boxes){
        const {x,y,w,h,tint}=b;
        if(!full&&cfg.image&&!cfg.guides)continue;
        add('rect',{x,y,width:w,height:h,stroke:tint,'stroke-width':1.5,fill:tint,'fill-opacity':cfg.image ? .07 : .15,...style});
        // Labels stay in the visible intersection. The key always keeps the unabridged name.
        const l=Math.max(x,vx),r=Math.min(x+w,vx+vw),top=Math.max(y,vy),bottom=Math.min(y+h,vy+vh);
        const space=(r-l)*scale-8;
        if(space<16||(bottom-top)*scale<15)continue;
        const label=shorter(b.name,space,12);
        if(placed.some(p=>p[0]<r&&l<p[2]&&p[1]<bottom&&top<p[3]))continue;
        placed.push([l,top,r,bottom]);
        const n=add('text',{x:(l+r)/2,y:(top+bottom)/2,'text-anchor':'middle','dominant-baseline':'central',
          fill:'var(--foreground)','font-size':12/scale,'font-weight':600});
        n.setAttribute('paint-order','stroke');n.setAttribute('stroke','var(--background)');
        n.setAttribute('stroke-width',3/scale);n.setAttribute('stroke-linejoin','round');
        n.textContent=label;labels.push(n);
      }
      if(full){
        const {x,y,w,h}=layout;
        add('path',{d:'M0 0H'+W+'V'+H+'H0Z M'+x+' '+y+'h'+w+'v'+h+'h'+(-w)+'Z','fill-rule':'evenodd',fill:'var(--foreground)',opacity:.22});
        const edge=add('rect',{'data-frame':'',x,y,width:w,height:h,stroke:'var(--foreground)','stroke-width':2.6,fill:'none',...style});
        edge.setAttribute('stroke-dasharray','8 2');
      }
      plot.append(...labels);
      target.replaceChildren(plot);
    }
    function update(){
      const ratio=specs[index].ratio;
      const w=Math.min(W,H*ratio)/zoom,h=Math.min(H,W/ratio)/zoom;
      const moveX=W-w>W*1e-9,moveY=H-h>H*1e-9;
      const x=moveX?(W-w)*dx:0,y=moveY?(H-h)*dy:0;
      layout={x,y,w,h};
      [...group.children].forEach((btn,i)=>btn.setAttribute('aria-pressed',i===index));
      if(zRange)zRange(zoom,num(zoom)+'×');
      xr(x,W-w,moveX);
      yr(y,H-h,moveY);
      sliders.hidden=!(moveX||moveY);
      recenter.disabled=(!moveX||dx===.5)&&(!moveY||dy===.5);
      left.classList.toggle('can-pan',moveX||moveY);
      previewTitle.textContent=(cfg.previewLabel||tr('預覽','预览','Preview'))+' · '+dims(w,h);
      if(out.clientWidth){
        draw([0,0,W,H],true);draw([x,y,w,h],false);
      }
      if(boxes.length){
        const rows=boxes.map((b,i)=>{
          const iw=Math.max(0,Math.min(x+w,b.x+b.w)-Math.max(x,b.x));
          const ih=Math.max(0,Math.min(y+h,b.y+b.h)-Math.max(y,b.y));
          const fraction=clamp(iw/b.w*(ih/b.h),0,1);
          return [b.name,(fraction*100).toLocaleString(document.documentElement.lang||undefined,{maximumFractionDigits:cfg.digits??2})+'%',i,b.tint];
        });
        readout.replaceChildren($('p','vf-note',cfg.metric||tr('保留面積','保留面积','Area retained')),values(rows));
      }
    }
    left.onpointerdown=e=>{
      if(!left.classList.contains('can-pan')||e.button!==0||drag)return;
      const box=left.querySelector('svg').getBoundingClientRect();
      drag={id:e.pointerId,x:e.clientX,y:e.clientY,dx,dy,px:box.width*(1-layout.w/W),py:box.height*(1-layout.h/H)};
      left.setPointerCapture(e.pointerId);e.preventDefault();
    };
    left.onpointermove=e=>{
      if(!drag||drag.id!==e.pointerId)return;
      if(drag.px>1e-6)dx=clamp(drag.dx+(e.clientX-drag.x)/drag.px,0,1);
      if(drag.py>1e-6)dy=clamp(drag.dy+(e.clientY-drag.y)/drag.py,0,1);
      update();
    };
    left.onpointerup=e=>{left.onpointermove(e);if(drag?.id===e.pointerId)drag=null};
    left.onpointercancel=left.onlostpointercapture=e=>{if(drag?.id===e.pointerId)drag=null};
    const dispose=observe(out,update);
    return {root,dispose,get view(){return {...layout}},choose:i=>{if(Number.isInteger(i)&&specs[i])choose(i)}};
  }



  // Place an ordered path or arbitrary links on a circular arrangement. Names are IDs, never offsets.
  function ring(cfg,host){
    const labels=cfg.labels?.map(String)??(Number.isInteger(cfg.count)&&cfg.count>=2&&cfg.count<=120?
      Array.from({length:cfg.count},(_,i)=>String(i+1)):[]);
    const ids=new Map(labels.map((s,i)=>[s,i]));
    if(ids.size!==labels.length||ids.size<2||ids.size>120||labels.some(s=>!s.trim()))throw Error('ring: use 2–120 distinct labels or count');
    const index=v=>{
      if(!ids.has(String(v)))throw Error('ring: unknown node '+v);
      return ids.get(String(v));
    };
    const route=cfg.route??[], raw=cfg.links?.slice()??[];
    if(!Array.isArray(raw)||!Array.isArray(route))throw Error('ring: use a node list for route, pairs for links');
    for(let i=1;i<route.length;i++)raw.push([route[i-1],route[i]]);
    if(cfg.close&&route.length>1&&index(route.at(-1))!==index(route[0]))raw.push([route.at(-1),route[0]]);
    const edges=raw.map(([a,b,c])=>{
      const from=index(a),to=index(b);
      if(from===to)throw Error('ring: remove duplicate consecutive nodes');
      return [from,to,c];
    });
    const origin=cfg.start??route[0];
    const start=origin==null?-1:index(origin);
    const ink=cfg.ink??'var(--foreground)',tint=cfg.accent??tone(0);
    const first=(cfg.angle??-90)*Math.PI/180, step=(cfg.clockwise===false?-1:1)*Math.PI*2/labels.length;
    const show=start!==-1&&cfg.startLabel!==false;
    const view=scene({title:cfg.title,note:cfg.note,draw(_,ui){
      const head=show?30:0;
      const W=Math.max(180,Math.min(562,ui.width)),H=W+head,cx=W/2,cy=cx+head,fs=W<360?13:15;
      const widest=Math.max(...labels.map(s=>measure(s,fs)));
      const margin=Math.max(14,Math.min(W*.16,widest*.5+6));
      const L=W/2-margin,R=L-(Math.max(18,Math.min(32,W*.061))+(margin-14)*.5);
      const xy=(i,r)=>[cx+Math.cos(first+step*i)*r,cy+Math.sin(first+step*i)*r];
      const coords=labels.map((_,i)=>xy(i,R));
      const dot=Math.min(5.5,Math.max(2,Math.min(W*.012,Math.PI*R/labels.length*.39)));
      const d=ui.paper(W,H,{ink,accent:tint,background:cfg.background,maxHeight:H,label:cfg.title||tr('環形關係','环形关系','Circular links')});
      if(cfg.rim!==false)d.circle(cx,cy,R,{stroke:ink,width:1.65});
      for(const [i,j,c] of edges){
        const opts={stroke:c??tint,width:cfg.width??(edges.length>35?1.1:1.7),tip:Math.min(12,Math.max(8,W/32))};
        (cfg.directed===false?d.line:d.arrow)(...coords[i],...coords[j],opts);
      }
      if(show){
        const title=(cfg.startLabel??tr('起點','起点','Start'))+' · '+labels[start];
        d.text(cx,head/2,shorter(title,W-12,fs),{weight:650,size:fs,fill:ink});
        d.circle(...coords[start],dot+3.5,{stroke:ink,width:1.4});
      }
      const circumference=Math.PI*2*L/labels.length;
      const stride=Math.max(1,Math.ceil((fs+3)/circumference));
      labels.forEach((name,i)=>{
        d.circle(...coords[i],dot,{stroke:ink,fill:ink,width:.6});
        if((i-(start<0?0:start)+labels.length)%stride!==0)return;
        const [x,y]=xy(i,L);
        const width=Math.max(12,Math.min(2*Math.min(x,W-x)-3,circumference*stride*.92));
        const short=shorter(name,width,fs);
        const text=d.text(x,y,short,{fill:ink,size:fs,weight:i===start?700:520});
        if(short!==name)text.setAttribute('aria-label',name);
      });
      if(cfg.key||stride>1||widest+6>Math.min(margin*2,circumference*.92)){
        ui.note(labels.join(' · '));
      }
    }},host);
    if(cfg.background){
      const page=view.root;page.classList.add('vf-fixed-ink');
      page.style.background=cfg.background;
      page.style.setProperty('--background',cfg.background);
      if(cfg.ink){
        for(const v of ['--foreground','--muted-foreground'])page.style.setProperty(v,cfg.ink);
        page.style.color=cfg.ink;
      }
      if(document.querySelectorAll('.vf').length===1){
        document.body.style.background=cfg.background;
        document.documentElement.style.background=cfg.background;
      }
    }
    return view;
  }

  // Pairwise comparisons from measurements or complete, weighted rankings.
  function matchups(cfg,host){
    const ranked=Array.isArray(cfg.rankings);
    if(ranked===Array.isArray(cfg.matches))throw Error('matchups: use either rankings or matches');
    const labels=cfg.labels??(ranked?cfg.rankings[0]?.[0]:[...new Set(cfg.matches.flatMap(([a,b])=>[a,b]))]);
    if(!Array.isArray(labels)||labels.length<2||labels.length>32)throw Error('matchups: need 2–32 items');
    const names=labels.map(s=>String(s)),n=names.length;
    const byName=new Map(names.map((s,i)=>[s,i]));
    if(byName.size!==n||names.some(s=>!s.trim()))throw Error('matchups: labels must be distinct');
    const index=v=>{
      if(!byName.has(String(v)))throw Error('matchups: unknown item '+v);
      return byName.get(String(v));
    };
    const unit=cfg.unit??(ranked?tr(' 票',' 票',' votes'):'');
    const tie=tr('平手','平手','Tie'),invert=cfg.better==='lower'&&!ranked?-1:1;
    const counts=new Map(),key=(i,j)=>Math.min(i,j)*n+Math.max(i,j);
    function tally(i,j,u,v,label){
      if(i===j||!finite(u)||!finite(v))throw Error('matchups: expected two different items and numeric scores');
      if(i>j){[i,j]=[j,i];[u,v]=[v,u]}
      const id=key(i,j);
      let record=counts.get(id);
      if(!record){record={i,j,a:0,b:0,detail:[]};counts.set(id,record)}
      record.a+=u;record.b+=v;record.detail.push([label,u,v]);
    }
    if(ranked){
      for(const [order,weight=1] of cfg.rankings){
        if(!Array.isArray(order)||order.length!==n||!Number.isInteger(weight)||weight<0)throw Error('matchups: give [ordered label array, integer weight]');
        const list=order.map(index);
        if(new Set(list).size!==n)throw Error('matchups: duplicate label in ranking');
        const text=order.join(' › ');
        for(let i=0;i<n;i++)for(let j=i+1;j<n;j++)tally(list[i],list[j],weight,0,text);
      }
    }else{
      cfg.matches.forEach(([a,b,x,y,label],k)=>{
        if(x==null&&y==null)return;
        tally(index(a),index(b),x,y,label??String(k+1));
      });
    }
    if(!counts.size)throw Error('matchups: no comparable pairs');
    const margin=(a,b)=>Math.abs(a-b)<=Number.EPSILON*8*Math.max(1,Math.abs(a),Math.abs(b))?0:(a-b)*invert;
    const {root,out}=frame(cfg,host);
    root.classList.add('vf-matchups');
    const grid=$('div','vf-match-grid'),table=$('table'),body=$('tbody'),head=$('tr'),notes=$('div','vf-match-detail');
    const summary=ranked?tr('偏好差額','偏好差额','Preference margin'):tr('差額','差额','Margin');
    const note=tr('橫列對直欄，＋ 表示橫列佔優。點數字查看明細。','横行对竖列，＋ 表示横行占优。点数字查看明细。','Row vs. column. A positive margin favors the row. Select a cell for details.');
    const addHeading=(row,name,scope)=>{
      const th=$('th','',name);th.scope=scope;row.append(th);
    };
    addHeading(head,summary,'col');
    for(const name of names)addHeading(head,name,'col');
    table.createTHead().append(head);
    const buttons=[];
    const fmt=v=>num(v,cfg.digits??2);
    function select(pair){
      const {i,j,a,b,detail}=pair;
      const d=margin(a,b),left=names[i],right=names[j];
      const best=d===0?tie:(d>0?left:right)+' +'+fmt(Math.abs(d))+unit;
      for(const [e,item] of buttons)e.setAttribute('aria-pressed',String(item===pair));
      const tally=values([[left,fmt(a)+unit],[right,fmt(b)+unit],[tr('結果','结果','Result'),best]]);
      const rows=ranked?detail.map(([order,u,v])=>[order,fmt(u+v),u===v?'—':u>v?left:right]):
        detail.map(([name,u,v])=>[name,fmt(u)+unit,fmt(v)+unit]);
      const labels=ranked?[tr('排序','排序','Ranking'),tr('票數','票数','Count'),tr('偏好','偏好','Prefers')]:
        [cfg.rowLabel||tr('紀錄','记录','Entry'),left,right];
      notes.replaceChildren(tally);
      if(cfg.details!==false&&(ranked||detail.length>1))notes.append(dataTable(labels,rows,{maxHeight:300}));
    }
    for(let i=0;i<n;i++){
      const row=$('tr');
      addHeading(row,names[i],'row');
      for(let j=0;j<n;j++){
        const cell=$('td'),item=counts.get(key(i,j));
        if(!item){
          cell.textContent=i===j?'·':'—';
          cell.setAttribute('aria-label',i===j?names[i]:noData);
        }else{
          const sign=margin(item.a,item.b)*(item.i===i?1:-1);
          const signed=sign===0?tie:(sign>0?'+':'−')+fmt(Math.abs(sign));
          const button=$('button',sign>0?'is-ahead':sign===0?'is-draw':'',signed);
          button.type='button';button.dataset.vizProbe='pair';
          button.setAttribute('aria-label',names[i]+' / '+names[j]+' · '+signed+(sign?unit:''));
          button.onclick=()=>select(item);buttons.push([button,item]);cell.append(button);
        }
        row.append(cell);
      }
      body.append(row);
    }
    table.append(body);grid.append(table);notes.setAttribute('aria-live','polite');
    out.append($('p','vf-note',note),grid,notes);
    const active=cfg.pair?counts.get(key(index(cfg.pair[0]),index(cfg.pair[1]))):buttons[0][1];
    if(!active)throw Error('matchups: initial pair has no observations');
    select(active);
    return {root,select:(a,b)=>{const item=counts.get(key(index(a),index(b)));if(item)select(item)}};
  }



  // Preset layers
  // Each mark is a positional tuple. Controls and drawing share the same state.
  // No innerHTML, external images, foreignObject nodes or script strings.
  // Draw every stage at the same scale. Captions use actual screen type, outside the drawing.
  function stageSequence(ui,cfg,state){
    const read=v=>typeof v==='function'?v(state,ui):v;
    const list=read(cfg.panels),[w,h]=cfg.size||[120,160];
    if(!Array.isArray(list)||!list.length||list.some(p=>!Array.isArray(p)||p.length<2||p[0]==null))
      throw Error('layers: panels are [title, marks, optional caption]');
    const n=list.length,min=cfg.minPanel??64;
    if(!finite(min)||min<24||!(w>0&&h>0))throw Error('layers: invalid panel size');
    const avail=ui.width/n,cell=Math.min(Math.max(avail,min),(cfg.maxHeight||510)*w/h);
    const wrap=$('div','vf-scroll'),grid=$('div','vf-panels');
    grid.style.gridTemplateColumns='repeat('+n+',minmax(0,1fr))';
    grid.style.width=(cell*n)+'px';
    if(cell>avail){wrap.tabIndex=0;wrap.setAttribute('role','region');wrap.setAttribute('aria-label',cfg.title||tr('分格圖','分格图','Sequence'))}
    const shared=read(cfg.base)??[],back=cfg.horizon;
    if(!Array.isArray(shared)||back&&(!Array.isArray(back)||!finite(back[0])||back[0]<0||back[0]>h))
      throw Error('layers: base is a list and horizon is [y, fill, stroke]');
    const common=back?[['rect',0,back[0],w,h-back[0],back[1]||'var(--muted)'],['line',0,back[0],w,back[0],back[2]||'var(--muted-foreground)']]:[];
    list.forEach(([label,marks,note],i)=>{
      function place(el,row){el.style.gridColumn=String(i+1);el.style.gridRow=String(row);grid.append(el)}
      place($('strong','vf-panel-title',label),1);
      const options={...cfg,panels:undefined,size:[w,h],layers:[...common,...shared,...read(marks)],label:[label,note].filter(Boolean).join(' · ')};
      const page=layerStack({...ui,width:cell,paper:(W,H,opts)=>paper(cell,W,H,opts,grid)},options,state);
      place(page,2);
      if(note!=null)place($('span','vf-panel-note',note),3);
    });
    wrap.append(grid);ui.add(wrap);return grid;
  }
  function layerStack(ui,cfg,state){
    if(cfg.panels)return stageSequence(ui,cfg,state);
    const [w,h]=cfg.size??[320,220],pixel=cfg.style==='pixel'||cfg.pixel===true;
    const read=v=>typeof v==='function'?v(state,ui):v;
    const paper=ui.paper(w,h,{...cfg,background:read(cfg.background)??(pixel?'#17283a':undefined)});
    const root=paper.svg,colors=read(cfg.palette)??{},ink=cfg.ink??(pixel?'#f8ecd1':'var(--foreground)');
    const color=(v,d=ink)=>v==null?d:typeof v==='number'?tone(v):typeof v==='string'&&Object.hasOwn(colors,v)?colors[v]:v;
    if(pixel)root.style.shapeRendering='crispEdges';
    function append(parent,name,attrs,meta={}){
      const node=document.createElementNS(root.namespaceURI,name);
      for(const [key,val] of Object.entries(attrs)){
        if(val==null)continue;
        if(typeof val==='number'&&!finite(val))throw Error('layers: nonfinite '+key);
        node.setAttribute(key,String(val));
      }
      if(meta.title!=null){const t=document.createElementNS(root.namespaceURI,'title');t.textContent=meta.title;node.append(t)}
      if(meta.id!=null)node.dataset.layer=meta.id;
      if(meta.blend)node.style.mixBlendMode=meta.blend;
      if(typeof meta.click==='function'){
        root.setAttribute('role','group');
        node.style.cursor='pointer';
        node.setAttribute('tabindex','0');node.setAttribute('role','button');node.dataset.vizProbe='shape';
        node.setAttribute('aria-label',String(meta.title??meta.id??name));
        const go=()=>meta.click(state,ui);
        node.addEventListener('click',go);
        node.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();go()}});
      }
      parent.append(node);return node;
    }
    const shape=(parent,tag,attrs,opt,solid=true)=>{
      const meta=opt&&typeof opt==='object'?opt:solid?{fill:opt}:{stroke:opt};
      const st=solid?color(meta.stroke,'none'):color(meta.stroke);
      return append(parent,tag,{...attrs,fill:color(meta.fill,solid?ink:'none'),stroke:st,
        'stroke-width':meta.width??1.7,'stroke-dasharray':meta.dash===true?'6 4':meta.dash||null,
        'stroke-linecap':pixel?'butt':'round','stroke-linejoin':pixel?'miter':'round',opacity:meta.opacity,
        'vector-effect':'non-scaling-stroke'},meta);
    };
    function group(parent,seq,depth=0){
      if(!Array.isArray(seq)||depth>16)throw Error('layers: supply a list of shape arrays, nesting at most 16');
      for(const mark of seq){
        if(!mark)continue;
        if(!Array.isArray(mark))throw Error('layers: expected [shape,...coordinates,paint]');
        if(Array.isArray(mark[0])){group(parent,mark,depth+1);continue}
        const [kind,x,y,a,b,c,d]=mark;
        switch(kind){
        case 'circle':shape(parent,kind,{cx:x,cy:y,r:a},b);break;
        case 'ellipse':shape(parent,kind,{cx:x,cy:y,rx:a,ry:b},c);break;
        case 'rect':shape(parent,kind,{x,y,width:a,height:b,rx:c?.rx},c);break;
        case 'line':shape(parent,kind,{x1:x,y1:y,x2:a,y2:b},c,false);break;
        case 'path':shape(parent,kind,{d:x},y);break;
        case 'polygon':case 'polyline':shape(parent,kind,{points:x.map(p=>p.join(',')).join(' ')},y,kind==='polygon');break;
        case 'text':{
          const m=shape(parent,kind,{x,y,'font-size':(b?.size??13)/paper.scale,'font-weight':b?.weight??550,
            'text-anchor':b?.anchor??'middle','dominant-baseline':'central'},b);
          m.append(document.createTextNode(String(a)));break;
        }
        case 'group':{
          const obj=b??{};
          const g=append(parent,'g',{transform:'translate('+x+' '+y+') rotate('+(obj.rotate??0)+') scale('+(obj.scale??1)+')',opacity:obj.opacity},obj);
          group(g,a,depth+1);break;
        }
        case 'pixels':{
          const cell=a,rows=typeof b==='string'?b.split('/'):b;
          if(!finite(cell)||cell<=0||!Array.isArray(rows))throw Error('layers: use [pixels,x,y,cell,rows,palette]');
          const items=append(parent,'g',{'shape-rendering':'crispEdges'},d);
          const icon=new Map(),palette=c??colors;
          for(const [i,row] of rows.entries()){
            const chars=Array.from(row);
            for(let j=0;j<chars.length;){
              const sym=chars[j],l=j++;while(j<chars.length&&chars[j]===sym)j++;
              if(sym==='.'||sym===' ')continue;
              const fill=color(Object.hasOwn(palette,sym)?palette[sym]:null);
              icon.set(fill,(icon.get(fill)??'')+'M'+(x+l*cell)+' '+(y+i*cell)+'h'+(j-l)*cell+'v'+cell+'h-'+(j-l)*cell+'Z');
            }
          }
          for(const [fill,d] of icon)append(items,'path',{fill,d});
          break;
        }
        default:throw Error('layers: unknown shape '+kind);
        }
      }
    }
    group(root,read(cfg.layers??cfg.shapes));
    return root;
  }
  function layers(cfg,host){
    const read=(v,s,ui)=>typeof v==='function'?v(s,ui):v;
    const fig=scene({...cfg,groupLabels:true,draw(s,ui){
      layerStack(ui,cfg,s);
      const stats=read(cfg.stats,s,ui),caption=read(cfg.caption,s,ui);
      if(stats)ui.stats(stats);
      if(caption)ui.note(caption);
    }},host);
    if(cfg.style==='pixel'||cfg.pixel===true)fig.root.classList.add('vf-pixel');
    return fig;
  }
  // end layers


  // Preset threshold
  // Adjustable, inclusive or strict limits on a shared, zero-based numeric scale.
  function threshold(cfg,host){
    const data=cfg.data??cfg.rows?.map(r=>r[1]),n=data?.length;
    if(!Array.isArray(data)||!n||data.some(v=>v!=null&&!finite(v)))throw Error('threshold: data needs numbers or null');
    const names=cfg.labels??cfg.rows?.map(r=>r[0])??data.map((_,i)=>String(i+1));
    const op=cfg.op??(cfg.better==='lower'?'<=':'>='),test={'>=':(a,b)=>a>=b,'<=':(a,b)=>a<=b,'>':(a,b)=>a>b,'<':(a,b)=>a<b};
    if(names.length!==n||!Object.hasOwn(test,op))throw Error('threshold: pass one label per value and use >=, <=, > or <');
    const value=cfg.target??cfg.value,unit=cfg.unit??'',step=cfg.step??cfg.range?.[2]??[1,.1,.01,.001,.0001,.00001,.000001].find(f=>Math.abs(value/f-Math.round(value/f))<1e-8)??1;
    const valid=data.filter(finite),nums=valid.concat(value);
    if(!finite(value)||!finite(step)||step<=0)throw Error('threshold: provide numeric target and positive step');
    const offset=step*1e-8,lo=cfg.min??cfg.range?.[0]??Math.min(0,(Math.floor(Math.min(...nums)/step)-1)*step);
    const hi=cfg.max??cfg.range?.[1]??Math.max(0,(Math.ceil(Math.max(...nums)/step)+1)*step);
    if(!finite(lo)||!finite(hi)||lo>=hi||value<lo||value>hi||Math.abs(value-lo-step*Math.round((value-lo)/step))>offset)
      throw Error('threshold: select a valid [min,max,step] containing the starting target');
    const bounds=[Math.min(0,lo,...valid),Math.max(0,hi,...valid)],span=bounds[1]-bounds[0];
    const elevation=cfg.layout==='height'||cfg.layout==='level';
    const label=cfg.label??(elevation?tr('高度','高度','Level'):tr('門檻','门槛','Limit'));
    const hit=cfg.hit??tr('達標','达标','Met'),miss=cfg.miss??tr('未達','未达','Unmet');
    const mark=op.replace('>=','≥').replace('<=','≤');
    const textValue=v=>num(v,cfg.digits??6)+unit;
    if(elevation){
      // Markers in fixed lanes. The baseline and the tick range never follow the slider.
      if(valid.length!==n||n>12||valid.some(v=>v<lo||v>hi))throw Error('threshold height: use at most 12 values within the chosen range');
      const pixel=cfg.style==='pixel',markers=cfg.icons??cfg.rows?.map(r=>r[2])??[];
      const fig=scene({title:cfg.title,note:cfg.note,controls:{t:[label,lo,hi,value,step,unit]},reset:cfg.reset,draw({t},ui){
        const pass=v=>test[op](v,t);
        const frameW=Math.min(700,ui.width),left=Math.min(frameW*.28,Math.max(42,...[lo,hi,step].map(v=>measure(num(v),12)+26)));
        const iw=frameW-left-12,top=30,ih=Math.min(320,Math.max(200,frameW*.52)),H=top+ih+29;
        const y=v=>top+ih*(hi-v)/(hi-lo),lane=iw/n,px=pixel?Math.floor:Math.round;
        const ink=cfg.ink??(pixel?'#ffeac1':'var(--foreground)');
        const liquid=cfg.liquid??(pixel?'#126b88':'color-mix(in srgb,var(--viz-series-1) 20%,var(--background))');
        const main=cfg.accent??(pixel?'#77e0e0':tone(0)),line=cfg.line??(pixel?'#47728a':'var(--border-strong)');
        const bg=cfg.background??(pixel?'#162b40':'var(--background)');
        const marks=[],faint={stroke:line,width:1,opacity:.62},level=y(t);
        marks.push(['rect',left,level,iw,y(lo)-level,{id:'level-fill',fill:liquid}]);
        const stepCount=(hi-lo)/step;
        const factor=Math.max(1,Math.ceil(stepCount/10)),values=[];
        for(let j=0;j<12&&lo+j*step*factor<hi-step*1e-7;j++)values.push(lo+j*step*factor);
        if(values.length>1&&hi-values.at(-1)<(hi-lo)*18/ih)values.pop();
        values.push(hi);
        for(const v of values){
          const Y=y(v);
          marks.push(['line',left-4,Y,left+iw,Y,faint],['text',left-9,Y,num(v),{size:12,fill:ink,anchor:'end'}]);
        }
        if(pixel){
          for(let j=0;j<iw-8;j+=13)marks.push(['rect',left+j,level-1,8,3,main]);
        } else marks.push(['line',left,level,left+iw,level,{width:2.6,stroke:main}]);
        marks.push(['line',left,top,left,top+ih,ink]);
        const legend=$('div','vf-marker-index');
        for(const [i,v] of data.entries()){
          const cx=left+lane*(i+.5),cy=y(v),yes=pass(v);
          const glyph=markers[i]??cfg.icon,flag=yes?hit:miss;
          const key=shorter(String(names[i]),Math.max(10,lane-4),12);
          const hue=pixel?(yes?'#ffd17b':'#98cee4'):(yes?tone(1):tone(0));
          const id='item-'+i;
          if(glyph&&typeof glyph==='string'&&glyph.includes('/')){
            const rows=glyph.split('/'),columns=Math.max(...rows.map(r=>Array.from(r).length));
            const scale=Math.max(1,Math.floor(Math.min(42,Math.max(6,lane-3))/Math.max(columns,rows.length)));
            const x=px(cx-columns*scale/2),yy=px(cy-rows.length*scale/2);
            marks.push(['group',0,0,[['pixels',x,yy,scale,rows,{a:hue,b:ink,c:line,d:bg,...cfg.palette}]],{id,opacity:yes?1:.66}]);
          }else if(glyph)marks.push(['text',cx,cy,glyph,{id,fill:hue,size:Math.min(26,lane*.7)}]);
          else marks.push(['circle',cx,cy,Math.min(8,lane*.28),{id,fill:yes?hue:bg,stroke:hue,width:2.5}]);
          if(key)marks.push(['text',cx,H-11,key,{size:12,fill:ink,weight:620}]);
          const desc=$('div');desc.dataset.met=String(yes);
          desc.append($('span','',names[i]+' · '+textValue(v)),$('strong','',(yes?'✓ ':'')+flag));
          legend.append(desc);
        }
        const caption=$('div','vf-limit-caption');
        caption.setAttribute('aria-live','polite');
        caption.append($('strong','',hit+' '+valid.filter(pass).length+' / '+n+(cfg.countUnit??'')),$('span','',mark+' '+textValue(t)));
        ui.add(caption);
        ui.layers({size:[frameW,H],style:cfg.style,background:bg,ink,layers:marks,label:label+' '+textValue(t)});
        ui.add(legend);
      }},host);
      if(pixel)fig.root.classList.add('vf-pixel');
      return fig;
    }
    return scene({title:cfg.title,note:cfg.note,reset:cfg.reset,controls:{t:[label,lo,hi,value,step,unit]},
      draw({t},ui){
        const pass=v=>v!=null&&test[op](v,t);
        const total=valid.filter(pass).length,summary=$('header','vf-limit-caption');
        const result=$('strong','',hit+' '+total+' / '+valid.length+(cfg.countUnit??''));result.setAttribute('aria-live','polite');
        summary.append(result,$('span','',mark+' '+textValue(t)));
        if(valid.length<n)summary.append($('span','',noData+' '+(n-valid.length)));
        ui.add(summary);
        const plot=$('div','vf-limit-plot');
        const pos=v=>100*(v-bounds[0])/span+'%';
        plot.style.setProperty('--origin',pos(0));plot.style.setProperty('--target',pos(t));
        for(const [i,v] of data.entries()){
          const ok=pass(v),status=v==null?noData:ok?'✓ '+hit:miss;
          const row=$('div','vf-limit-row');row.dataset.met=v==null?'missing':String(ok);
          const rail=$('span','vf-track'),guide=$('span','vf-threshold');
          rail.setAttribute('aria-hidden','true');guide.style.left='var(--target)';
          if(v!=null){
            const bar=$('i');
            bar.style.left=pos(Math.min(0,v));bar.style.width=100*Math.abs(v)/span+'%';rail.append(bar);
          }
          rail.append(guide);
          row.append($('span','',names[i]),rail,$('span','',v==null?'—':textValue(v)),$('span','',status));
          plot.append(row);
        }
        ui.add(plot);
      }},host);
  }
  // end threshold

  // Preset breakdown
  // Cross-tabulate one numeric field, preserving the selected group across changes of order.
  function breakdown(cfg,host){
    const {data,group,by,period,value,unit=''}=cfg;
    if(!Array.isArray(data)||!data.length||[group,by,period,value].some(k=>!Object.hasOwn(data[0],k)))
      throw Error('breakdown: supply data and four column names: group, by, period, value');
    const key=x=>x==null||!String(x).trim()?tr('（空白）','（空白）','(Blank)'):String(x).trim();
    const uniq=k=>[...new Set(data.map(r=>key(r[k])))];
    const groups=uniq(group),cats=uniq(by),dates=uniq(period);
    if(cfg.order!=='input')dates.sort((a,b)=>a.localeCompare(b,undefined,{numeric:true}));
    const bins=new Map(),id=(...keys)=>JSON.stringify(keys);
    for(const r of data){
      const raw=r[value];if(raw==null||!String(raw).trim())continue;
      if(!finite(+raw))throw Error('breakdown: expected finite numbers or blanks in '+value);
      const k=id(key(r[group]),key(r[period]),key(r[by]));
      const v=(bins.get(k)??0)+Number(raw);
      if(!finite(v))throw Error('breakdown: overflow when adding '+value);
      bins.set(k,v);
    }
    const sum=a=>a.some(finite)?a.reduce((s,v)=>s+(v??0),0):null;
    const get=(g,d,c)=>bins.get(id(g,d,c))??(cfg.zero?0:null);
    const levels=cols=>{
      const rows=groups.map(g=>{
        const cells=dates.map(d=>cols.map(c=>get(g,d,c)));
        const parts=cols.map((_,i)=>sum(cells.map(row=>row[i])));
        const total=sum(parts);
        return {g,cells,parts,total,score:total==null?null:+total.toPrecision(14)};
      });
      const scale=cfg.better==='lower'?1:-1;
      rows.sort((a,b)=>a.score==null?+(b.score!=null):b.score==null?-1:(a.score-b.score)*scale);
      let rank=0;
      for(const [i,r] of rows.entries()){
        if(!i||rows[i-1].score!==r.score)rank=cfg.rank==='dense'?rank+1:i+1;
        r.rank=r.score==null?'—':rank;
      }
      return rows;
    };
    const show=v=>v==null?noData:num(v,cfg.digits??4);
    const palette=new Map(cats.map((c,i)=>[c,tone(i)]));
    const defaultGroup=cfg.selected??levels(cats)[0].g;
    const view=scene({title:cfg.title,note:cfg.note,reset:cfg.reset,
      controls:{which:[by,cats,cats.map((_,i)=>i),cats.length,1]},
      initial:{selected:defaultGroup},
      draw({which,selected},ui){
        const cols=which.map(i=>cats[i]);
        if(!cols.length){ui.note(tr('請選取項目','请选择项目','Select a category'));return}
        const rows=levels(cols);
        const current=rows.find(r=>r.g===selected)??rows[0];
        const lo=Math.min(0,...rows.map(r=>r.total??0)),hi=Math.max(0,...rows.map(r=>r.total??0)),range=hi-lo||1;
        const signed=rows.some(r=>r.parts.some(v=>v!=null&&v<0));
        const area=$('div','vf-breakdown'),header=$('div','vf-break-heading');
        header.append($('span','',group),$('span','',cfg.metric??value+(unit?' ('+unit+')':'')));
        area.append(header);
        for(const {g,total,parts,rank} of rows){
          const row=$('button','vf-break-row');row.type='button';row.dataset.vizProbe='category';
          row.dataset.name=g;row.setAttribute('aria-pressed',String(g===current.g));
          row.setAttribute('aria-label',[g,tr('排名','排名','Rank')+' '+rank,show(total)+unit].join(' · '));
          row.onclick=()=>ui.set({selected:g});
          const rail=$('span','vf-break-rail');
          rail.setAttribute('aria-hidden','true');
          let left=-lo/range;
          for(const [i,v] of (signed?[total]:parts).entries()){
            if(!finite(v)||v===0)continue;
            const bar=$('i');
            bar.style.width=(Math.abs(v)/range*100)+'%';
            bar.style.left=((left+Math.min(v,0)/range)*100)+'%';
            bar.style.background=signed?tone(0):palette.get(cols[i]);
            bar.title=signed?show(v)+unit:cols[i]+' '+show(v)+unit;
            rail.append(bar);left+=v/range;
          }
          if(lo<0){
            const line=$('span','vf-threshold');
            line.style.left=(-lo/range*100)+'%';rail.append(line);
          }
          row.append($('span','vf-rank',rank),$('span','vf-break-name',g),rail,$('strong','',show(total)));
          area.append(row);
        }
        const detail=$('div','vf-break-heading');
        detail.append($('strong','',current.g),$('span','',value+(unit?' ('+unit+')':'')));
        detail.setAttribute('aria-live','polite');
        ui.add(area,detail);
        ui.table([period,...cols,tr('合計','合计','Total')],current.cells.map((vs,j)=>[dates[j],...vs.map(show),show(sum(vs))]),
          {maxHeight:cfg.maxHeight??360});
      }},host);
    for(const [i,label] of view.root.querySelectorAll('.vf-multi').entries()){
      const key=$('i','vf-dot');key.style.setProperty('--tone',tone(i));label.querySelector('span').prepend(key);
    }
    return view;
  }
  // end breakdown

  // Preset lineage
  // Group co-parents before ranking, but traverse only the directed parent links.
  function lineage(cfg,host){
    const nodes=new Map(),families=[],byParents=new Map();
    function member(name){
      if(typeof name!=='string'||!name.trim())throw Error('lineage: names must be non-empty strings');
      if(!nodes.has(name)){
        const e={name,up:new Set(),down:new Set()};
        e.head=e;nodes.set(name,e);
      }
      return nodes.get(name);
    }
    const rootOf=e=>e.head===e?e:(e.head=rootOf(e.head));
    const list=x=>[...new Set((Array.isArray(x)?x:[x]).map(member))];
    for(const [p,c] of cfg.families||[]){
      const parents=list(p),children=list(c);
      if(!parents.length||!children.length)throw Error('lineage: supply parents and children');
      for(const a of parents)for(const b of children){a.down.add(b);b.up.add(a)}
    }
    for(const [p,c] of cfg.links||[]){
      const a=member(p),b=member(c);a.down.add(b);b.up.add(a);
    }
    if(!nodes.size)throw Error('lineage: provide families or links');
    for(const child of nodes.values())if(child.up.size){
      const parents=[...child.up];
      for(const other of parents.slice(1))rootOf(other).head=rootOf(parents[0]);
      const key=JSON.stringify(parents.map(p=>p.name).sort());
      if(!byParents.has(key)){
        const group={parents,children:[]};
        byParents.set(key,group);families.push(group);
      }
      const f=byParents.get(key);
      f.children.push(child);
    }
    const blocks=new Map(),edges=[];
    for(const e of nodes.values()){
      const a=rootOf(e).name;
      if(!blocks.has(a))blocks.set(a,[]);
      blocks.get(a).push(e);
      for(const child of e.down)edges.push([a,rootOf(child).name]);
    }
    const groups=graphRanks(edges);
    const mean=items=>items.reduce((a,b)=>a+b,0)/items.length;
    const ancestry=e=>e.up.size?mean([...e.up].map(p=>p.rank)):Infinity;
    const rows=groups.map((names,i)=>{
      const chunks=names.map(n=>blocks.get(n));
      const center=g=>Math.min(...g.map(ancestry));
      chunks.sort((a,b)=>center(a)-center(b));
      const line=chunks.flat(), used=new Set();
      for(const [j,e] of line.entries()){
        const key=rootOf(e);
        e.start=j>0&&!used.has(key);used.add(key);
        e.row=i;e.rank=(j+.5)/line.length;
      }
      return line;
    });
    const {root,out}=frame(cfg,host),summary=$('div','vf-kin-info'),scroll=$('div','vf-scroll'),board=$('div','vf-kin-tree');
    const labels=cfg.labels||[tr('祖先','祖先','Ancestors'),tr('所選','所选','Selected'),tr('後代','后代','Descendants')];
    const kinds=['up','current','down'];
    const counters=kinds.map((name,i)=>{
      const col=$('div','vf-kin-'+name),val=$('b');
      col.append($('span','',labels[i]),val);summary.append(col);return val;
    });
    summary.setAttribute('aria-live','polite');
    scroll.append(board);out.append(summary,scroll);
    for(const e of rows.flat()){
      const b=e.button=$('button','vf-kin-node',e.name);
      b.dataset.name=e.name;b.type='button';b.dataset.vizProbe='node';
      b.onclick=()=>choose(e.name);board.append(b);
    }
    const collect=(start,k)=>{
      const set=new Set(start[k]);
      for(const e of set)for(const neighbor of e[k])set.add(neighbor);
      return set;
    };
    function choose(name){
      const current=nodes.get(name);
      if(!current)throw Error('lineage: unknown selection');
      const up=collect(current,'up'),down=collect(current,'down');
      for(const e of nodes.values()){
        const role=e===current?'current':up.has(e)?'up':down.has(e)?'down':'other';
        e.button.dataset.role=role;
        e.button.setAttribute('aria-pressed',String(e===current));
        e.button.setAttribute('aria-label',e.name+(role==='other'?'':' · '+labels[kinds.indexOf(role)]));
      }
      for(const [i,v] of [up.size,name,down.size].entries())counters[i].textContent=v;
      for(const path of board.querySelectorAll('path')){
        const e=nodes.get(path.dataset.name);
        const role=e?.button.dataset.role;
        path.setAttribute('stroke',role==='up'?tone(1):role==='down'?tone(2):role==='current'?tone(0):'var(--muted-foreground)');
      }
      cfg.onSelect?.(name,[...up].map(e=>e.name),[...down].map(e=>e.name));
    }
    const draw=width=>{
      const many=Math.max(...rows.map(r=>r.length)),gap=width<500?5:13,sep=width<500?7:18;
      const min=Math.min(108,Math.max(44,Math.ceil(Math.max(...[...nodes.keys()].map(n=>measure(n,14)))/2)+15));
      const cell=Math.max(min,Math.min(146,...rows.map(r=>Math.floor((width-8-gap*(r.length-1)-sep*r.filter(e=>e.start).length)/r.length))));
      const len=r=>r.length*cell+(r.length-1)*gap+r.filter(e=>e.start).length*sep;
      const w=Math.max(width,...rows.map(r=>len(r)+8)),h=52,v=64,total=rows.length*(v+h)-v+8;
      Object.assign(board.style,{width:w+'px',height:total+'px'});
      for(const row of rows){
        let x=(w-len(row))/2;
        for(const e of row){
          if(e.start)x+=sep;
          const y=e.row*(v+h)+4;
          e.x=x+cell/2;e.y=y;
          Object.assign(e.button.style,{left:x+'px',top:y+'px',width:cell+'px',height:h+'px'});
          x+=cell+gap;
        }
      }
      const diagram=svg(w,total,'',cfg.title||tr('關係圖','关系图','Lineage'));
      diagram.setAttribute('aria-hidden','true');
      const path=(d,e)=>{
        const el=document.createElementNS(diagram.namespaceURI,'path');
        el.setAttribute('d',d);el.setAttribute('stroke','var(--muted-foreground)');el.setAttribute('fill','none');
        if(e)el.dataset.name=e.name;
        diagram.append(el);
      };
      for(const {parents:ps,children:cs} of families){
        const parentY=ps[0].y+h,join=parentY+13;
        const xs=ps.map(e=>e.x),mid=mean(xs),x1=Math.min(...xs),x2=Math.max(...xs);
        for(const p of ps)path('M'+p.x+' '+parentY+'V'+join,p);
        if(x2>x1)path('M'+x1+' '+join+'H'+x2);
        const split=parentY+v-16,targets=cs.map(c=>c.x);
        path('M'+mid+' '+join+'V'+split+'M'+Math.min(mid,...targets)+' '+split+'H'+Math.max(mid,...targets));
        for(const c of cs)path('M'+c.x+' '+split+'V'+(c.y-2)+'m-3 -5l3 5 3 -5',c);
      }
      board.querySelector('svg')?.remove();board.prepend(diagram);
      const selected=board.querySelector('[aria-pressed=true]')?.dataset.name;
      choose(selected??cfg.selected??rows[0][0].name);
    };
    return {root,choose,dispose:observe(scroll,draw)};
  }
  // end lineage

  // Preset plane
  // Cartesian manipulator. The source remains inside the box; mapped coordinates may fall outside it.
  function plane(cfg,host){
    const {points,x,y}=cfg,step=cfg.step??cfg.grid??1;
    if(!Array.isArray(points)||!points.length||!finite(step)||step<=0||
       ![x,y].every(v=>v?.length===2&&v.every(finite)&&v[0]<v[1]))
      throw Error('plane: supply points, increasing x/y ranges and a positive grid step');
    const labels=points.map((p,i)=>p[2]??cfg.labels?.[i]??(i<26?String.fromCharCode(65+i):'P'+(i+1)));
    const handles=points.map((p,i)=>({x:'x'+i,y:'y'+i,color:tone(0)}));
    const controls={};
    for(const [i,p] of points.entries())for(const [d,axis] of [x,y].entries()){
      const k=d?'y':'x',n=(p[d]-axis[0])/step;
      if(!finite(p[d])||p[d]<axis[0]||p[d]>axis[1]||Math.abs(Math.round(n)-n)>1e-7)
        throw Error('plane: initial '+k+' of '+labels[i]+' is outside the domain or off the chosen step');
      controls[handles[i][k]]=[labels[i]+' · '+k,...axis,p[d],step];
    }
    let transform=cfg.map,guide,caption=cfg.guideLabel;
    if(cfg.mirror){
      const [first,second,third]=cfg.mirror;
      const [a,b,c]=first==='x'?[1,0,second]:first==='y'?[0,1,second]:[first,second,third];
      if(![a,b,c].every(finite)||a*a+b*b===0)throw Error('plane: mirror is ["x",value], ["y",value], or [a,b,c] for ax+by=c');
      transform=([u,v])=>{
        const s=2*(a*u+b*v-c)/(a*a+b*b);
        return [u-a*s,v-b*s];
      };
      const line=[];
      const add=(u,v)=>{
        if(u>=x[0]-1e-9&&u<=x[1]+1e-9&&v>=y[0]-1e-9&&v<=y[1]+1e-9&&!line.some(([i,j])=>Math.hypot(i-u,j-v)<1e-9))line.push([u,v]);
      };
      if(b)for(const u of x)add(u,(c-a*u)/b);
      if(a)for(const v of y)add((c-b*v)/a,v);
      if(line.length!==2)throw Error('plane: the mirror line must cross the selected bounds');
      guide=line;
      caption??=tr('鏡線','镜线','Mirror')+(['x','y'].includes(first)?' '+first+' = '+num(c):'');
    }
    const names=cfg.names||[tr('原圖','原图','Source'),cfg.mirror?tr('鏡像','镜像','Reflection'):tr('變換','变换','Image')];
    const coord=p=>'('+p.map(n=>num(Math.abs(n)<1e-11?0:n,cfg.digits??4)).join(', ')+')';
    const inside=([u,v])=>u>=x[0]&&u<=x[1]&&v>=y[0]&&v<=y[1];
    const chart=scene({...cfg,controls,draw:(s,ui)=>{
      const raw=handles.map(h=>[s[h.x],s[h.y]]), mapped=transform?raw.map((p,i)=>transform([...p],i)):null;
      if(mapped?.some(p=>!Array.isArray(p)||p.length!==2||!p.every(finite)))throw Error('plane: map must return a finite [x,y] pair');
      const closed=cfg.closed??(raw.length>2);
      const series=[];
      if(guide)series.push({name:caption,dash:true,color:'var(--muted-foreground)',width:1.6,points:guide});
      const shape=(ps,j)=>({name:names[j],closed,points:ps.map(([u,v],i)=>[u,v,labels[i]+(j?'′':'')]),
        dots:true,dash:!!j,color:tone(j),fill:closed?tone(j):'none',fillOpacity:.1,radius:j?4:6});
      if(mapped)series.push(shape(mapped,1));series.push(shape(raw,0));
      const fig=ui.plot({x,y,grid:cfg.grid??step,equal:true,height:cfg.height,series,handles,xPriority:x,yPriority:y});
      if(mapped?.some(p=>!inside(p))){
        const ns=fig.namespaceURI, id='crop-'+(++plane.seq);
        const defs=document.createElementNS(ns,'defs');
        defs.innerHTML='<clipPath id="'+id+'"><rect x="'+(fig.X(x[0])-4)+'" y="'+(fig.Y(y[1])-4)+'" width="'+(fig.X(x[1])-fig.X(x[0])+8)+'" height="'+(fig.Y(y[0])-fig.Y(y[1])+8)+'"/></clipPath>';
        for(const el of fig.querySelectorAll(':scope > path[data-series],:scope > circle'))el.setAttribute('clip-path','url(#'+id+')');
        fig.prepend(defs);
      }
      const table=$('div','vf-positions');
      const directions={ArrowLeft:['x',-1],ArrowRight:['x',1],ArrowUp:['y',1],ArrowDown:['y',-1]};
      for(const [i,p] of raw.entries()){
        const name=labels[i],button=$('button','vf-pos'),q=mapped?.[i];
        button.type='button';button.setAttribute('aria-keyshortcuts',Object.keys(directions).join(' '));
        button.append($('b','',name),$('span','',coord(p)));
        if(q)button.append($('span','',name+'′  '+coord(q)));
        button.title=tr('方向鍵移動','方向键移动','Use arrow keys');
        button.setAttribute('aria-label',name+' · '+button.title);
        button.setAttribute('aria-description',coord(p)+(q?' → '+coord(q):''));
        button.onclick=()=>button.focus();
        button.onkeydown=ev=>{
          const op=directions[ev.key];if(!Array.isArray(op))return;
          ev.preventDefault();
          const key=handles[i][op[0]];ui.set({[key]:s[key]+step*op[1]});
        };
        table.append(button);
      }
      ui.add(table);
      if(mapped?.some(p=>!inside(p)))ui.note(tr('部分變換點在圖外，座標仍列於上方。','部分变换点在图外，坐标仍列于上方。','Some mapped points are outside the plot. See their coordinates above.'));
      if(cfg.stats)ui.stats(cfg.stats(raw,mapped));
    }},host);
    const inputs=chart.root.querySelector('.vf-controls');
    const disclosure=$('details','vf-coordinate-inputs');
    disclosure.append($('summary','',tr('調整座標 · 也可拖動圖上的點或用方向鍵','调整坐标 · 也可拖动图上的点或用方向键','Coordinates · Drag points or use the arrow keys')),inputs);
    chart.root.append(disclosure);return chart;
  }
  plane.seq=0;
  // end plane

  // Preset walk
  // Cartesian routes and turtle commands share the standard step controls.
  function walk(cfg,host){
    const init=tr('起點','起点','Start');
    const norm=angle=>((angle%360)+360)%360;
    const clean=t=>Math.round(t*1e9)/1e9;
    const track=[];
    if(cfg.frames){
      for(const [x,y,angle=0,note] of cfg.frames)
        track.push({x,y,angle:norm(angle),note:note??(track.length?'#'+track.length:init)});
    }else{
      let [x,y,angle=0]=cfg.start??[0,0,0];
      track.push({x,y,angle:norm(angle),note:init});
      const labels={F:tr('前進','前进','Forward'),B:tr('後退','后退','Back up'),L:tr('左轉','左转','Left'),R:tr('右轉','右转','Right')};
      for(const action of cfg.commands||[]){
        const [code,n,description]=Array.isArray(action)?action:[String(action)[0],Number(String(action).slice(1))];
        const op=String(code).toUpperCase(),turn=op==='L'||op==='R';
        if(!Object.hasOwn(labels,op)||!finite(n)||n<0)throw Error('walk: use F, B, L, R followed by a non-negative distance or angle in degrees');
        if(turn)angle=norm(angle+(op==='L'?-n:n));
        else{
          const delta=n*(op==='B'?-1:1),r=angle*Math.PI/180;
          x=clean(x+delta*Math.sin(r));y=clean(y+delta*Math.cos(r));
        }
        const note=description??labels[op]+' '+num(n)+(turn?'°':cfg.unit??'');
        track.push({x,y,angle:norm(angle),note});
      }
    }
    if(!track.length||track.some(f=>![f.x,f.y,f.angle].every(finite)))throw Error('walk: empty route or invalid position');
    const {x:cx,y:cy}=track[0],g=cfg.grid??1;
    if(!finite(g)||g<=0)throw Error('walk: grid must be positive');
    const radius=Math.max(2,Math.ceil(Math.max(...track.map(f=>Math.max(Math.abs(f.x-cx),Math.abs(f.y-cy))))/g-1e-8)+1)*g;
    const x=cfg.x??[cx-radius,cx+radius],y=cfg.y??[cy-radius,cy+radius];
    const directions=tr(['上','右上','右','右下','下','左下','左','左上'],['上','右上','右','右下','下','左下','左','左上'],
      ['Up','Up-right','Right','Down-right','Down','Down-left','Left','Up-left']);
    return steps({...cfg,steps:track,draw:(f,ui,i)=>{
      const z=norm(f.angle),step=z/45,heading=Number.isInteger(step)?'↑↗→↘↓↙←↖'[step]+' '+directions[step]:num(z)+'°';
      ui.stats([[tr('指令','指令','Instruction'),f.note],[tr('座標','坐标','Position'),'('+num(f.x,4)+', '+num(f.y,4)+')'],[tr('朝向','朝向','Facing'),heading]]);
      const trail=track.slice(0,i+1).map(({x,y})=>[x,y]).filter(([u,v],j)=>!j||track[j-1].x!==u||track[j-1].y!==v);
      const surface=ui.plot({x,y,equal:true,grid:g,legend:false,height:cfg.height,
        series:[{name:tr('路徑','路径','Path'),points:trail,dots:true,color:tone(0),width:3}],
        over:(X,Y)=>{
          const at=(u,v)=>'translate('+X(u)+' '+Y(v)+')';
          const r=Math.min(15,Math.max(8,(X(x[0]+g)-X(x[0]))*.41));
          const start='<g transform="'+at(cx,cy)+'"><circle r="6" fill="var(--background)" stroke="'+tone(0)+'" stroke-width="2.5"/></g>';
          const marker='<g class="vf-heading" transform="'+at(f.x,f.y)+' rotate('+z+') scale('+r/15+')">'+
            '<circle r="17" fill="var(--background)" stroke="'+tone(1)+'" stroke-width="1.5"/>'+
            '<path d="M0 -14L10 10 0 6 -10 10Z" fill="'+tone(1)+'"/><circle r="2.4" fill="var(--background)"/></g>';
          return start+marker;
        }});
      surface.dataset.position=[f.x,f.y,z].join(',');
      if(track.length>1&&track.length<=24&&cfg.list!==false){
        const list=$('ol','vf-route-order');
        track.forEach(({note},j)=>{
          const item=$('li','',note);if(j===i)item.setAttribute('aria-current','step');
          list.append(item);
        });
        ui.add(list);
      }
    }},host);
  }
  // end walk

  // Preset blend
  // Mix arbitrary RGB light or CMY filters on an integer raster. Read the same pixel shown on screen.
  function blend(cfg,host){
    const subtract=cfg.mode==='subtract', w=640,h=464;
    const titles=subtract?[tr('青','青','Cyan'),tr('品紅','品红','Magenta'),tr('黃','黄','Yellow')]:
      [tr('紅','红','Red'),tr('綠','绿','Green'),tr('藍','蓝','Blue')];
    const spec=cfg.lights||titles.map((name,i)=>[name,titles.map((_,j)=>(i===j)!==subtract?255:0)]);
    if(!Array.isArray(spec)||!spec.length||spec.length>12)throw Error('blend: supply 1–12 sources');
    const lights=spec.map(([name,c,x,y,r=cfg.radius??131,on=true],i)=>{
      if(c?.length!==3||!c.every(v=>Number.isInteger(v)&&v>=0&&v<=255))throw Error('blend: supply three integer RGB channels in [0,255]');
      const theta=-Math.PI/2-i*2*Math.PI/spec.length;
      const offset=spec.length>1?90:0;
      x??=w/2+offset*Math.cos(theta);y??=h/2+offset*Math.sin(theta);
      if(![x,y,r].every(finite)||r<=0||x<0||x>=w||y<0||y>=h)throw Error('blend: invalid position or radius');
      return {name,c,x:Math.round(x),y:Math.round(y),r,on};
    });
    const {root,controls,out}=frame(cfg,host);
    const board=$('div','vf-mix'),canvas=$('canvas'),pin=$('span','vf-probe');
    canvas.width=w;canvas.height=h;canvas.tabIndex=0;
    const hint=tr('拖動色盤，點按取色。方向鍵移動取色點。','拖动色盘，点按取色。方向键移动取色点。','Drag a disc. Tap to sample. Arrow keys move the probe.');
    canvas.setAttribute('aria-label',hint);pin.setAttribute('aria-hidden','true');
    const ctx=canvas.getContext('2d',{alpha:false}),image=ctx.createImageData(w,h),d=image.data;
    const buf=new Uint32Array(d.buffer);
    board.append(canvas,pin);
    const live=$('div','vf-mix-value'),chip=$('i'),hex=$('strong'),channels=$('div'),val=[];
    live.setAttribute('aria-live','polite');
    for(const c of 'RGB'){
      const tag=$('span','',c+' '),n=$('b');val.push(n);tag.append(n);channels.append(tag);
    }
    live.append(chip,hex,channels);out.append(board,live,$('p','vf-note',hint));
    const clamp=(v,size)=>Math.max(0,Math.min(size-1,Math.round(v)));
    const [px,py]=cfg.probe??[w/2,h/2];
    if(!finite(px)||!finite(py))throw Error('blend: probe needs [x,y]');
    let probe=[clamp(px,w),clamp(py,h)];
    const scaled=(x,y)=>[x*100/w+'%',y*100/h+'%'];
    function sample(){
      const [x,y]=probe,offset=(y*w+x)*4;
      const color=[d[offset],d[offset+1],d[offset+2]];
      const [left,top]=scaled(x+.5,y+.5);
      Object.assign(pin.style,{left,top});
      pin.dataset.sample=x+','+y;
      const code='#'+color.map(v=>v.toString(16).padStart(2,'0')).join('').toUpperCase();
      hex.textContent=code;chip.style.background=code;
      val.forEach((e,k)=>e.textContent=color[k]);
      cfg.onSample?.(x,y,color);
    }
    function paint(){
      buf.fill(subtract?0xffffffff:0);
      if(!subtract)for(let i=3;i<d.length;i+=4)d[i]=255;
      for(const {x,y,r,c,on} of lights){
        if(!on)continue;
        for(let v=Math.max(0,Math.ceil(y-r));v<=Math.min(h-1,y+r);v++){
          const dx=Math.floor(Math.sqrt(Math.max(0,r*r-(v-y)**2)));
          const first=(v*w+Math.max(0,x-dx))*4,stop=(v*w+Math.min(w,x+dx+1))*4;
          for(let p=first;p<stop;p+=4)for(let k=0;k<3;k++){
            d[p+k]=subtract?Math.round(d[p+k]*c[k]/255):d[p+k]+c[k];
          }
        }
      }
      ctx.putImageData(image,0,0);sample();
    }
    const move=(e,u,v)=>{e.x=clamp(u,w);e.y=clamp(v,h);paint()};
    const adjust=(ev,cb)=>{
      const diff={ArrowLeft:[-1,0],ArrowUp:[0,-1],ArrowRight:[1,0],ArrowDown:[0,1]}[ev.key];
      if(!Array.isArray(diff))return;
      ev.preventDefault();cb(...diff.map(n=>n*(ev.shiftKey?12:1)));
    };
    for(const lamp of lights){
      const label=$('label','vf-multi'),check=$('input'),spot=$('i','vf-dot');
      check.type='checkbox';check.checked=lamp.on;check.setAttribute('aria-label',lamp.name);
      check.onchange=()=>{lamp.on=check.checked;paint()};
      check.onkeydown=e=>adjust(e,(u,v)=>move(lamp,lamp.x+u,lamp.y+v));
      check.title=tr('空格鍵開關，方向鍵移動','空格键开关，方向键移动','Space to toggle. Arrows to move.');
      spot.style.setProperty('--tone','rgb('+lamp.c.join(',')+')');
      label.append(check,spot,$('span','',lamp.name));controls.append(label);
      lamp.check=check;
    }
    if(cfg.reset){
      const initial=lights.map(({x,y,on})=>({x,y,on}));
      const reset=$('button','btn btn-sm vf-reset',tr('重設','重置','Reset'));
      reset.type='button';reset.onclick=()=>{
        lights.forEach((lamp,i)=>{Object.assign(lamp,initial[i]);lamp.check.checked=lamp.on});
        probe=[clamp(px,w),clamp(py,h)];paint();
      };
      controls.append(reset);
    }
    canvas.onkeydown=e=>adjust(e,(u,v)=>{probe=[clamp(probe[0]+u,w),clamp(probe[1]+v,h)];sample()});
    const point=e=>{
      const rect=canvas.getBoundingClientRect();
      return [clamp((e.clientX-rect.left)*w/rect.width-.5,w),clamp((e.clientY-rect.top)*h/rect.height-.5,h)];
    };
    let active=null;
    canvas.onpointerdown=e=>{
      if(active||e.button!==0||!e.isPrimary)return;
      e.preventDefault();
      canvas.setPointerCapture(e.pointerId);
      const [u,v]=point(e);
      const distance=l=>Math.hypot(l.x-u,l.y-v);
      const disc=lights.filter(l=>l.on&&distance(l)<=l.r).sort((a,b)=>distance(a)-distance(b))[0];
      active={id:e.pointerId,disc,x:e.clientX,y:e.clientY,dx:u-(disc?.x??0),dy:v-(disc?.y??0)};
    };
    canvas.onpointermove=e=>{
      if(active?.id!==e.pointerId)return;
      if(!active.drag&&Math.hypot(e.clientX-active.x,e.clientY-active.y)<3)return;
      active.drag=true;
      if(active.disc){
        const [u,v]=point(e);
        move(active.disc,u-active.dx,v-active.dy);
      }
    };
    canvas.onpointerup=e=>{
      if(active?.id!==e.pointerId)return;
      canvas.onpointermove(e);
      if(!active.drag||!active.disc){probe=point(e);sample()}
      active=null;
    };
    canvas.onlostpointercapture=canvas.onpointercancel=e=>{if(active?.id===e.pointerId)active=null};
    paint();
    return {root,paint};
  }
  // end blend

  // Preset field
  // Accessible square cells with one tab stop and arrow-key navigation. External indices start at one.
  function tiles(rows,cols){
    if(![rows,cols].every(n=>Number.isInteger(n)&&n>0&&n<=128))throw Error('tiles: rows and columns are integers from 1 to 128');
    const scroll=$('div','vf-scroll'),grid=$('div','vf-tile-grid'),cells=[];
    grid.style.setProperty('--cols',cols);grid.style.setProperty('--rows',rows);
    grid.append($('span'));scroll.append(grid);
    for(let j=1;j<=cols;j++)grid.append($('span','',j));
    let current=0;
    const focus=i=>{
      if(i<0||i>=cells.length||cells[i].disabled)return;
      cells[current].tabIndex=-1;current=i;cells[i].tabIndex=0;
    };
    for(let r=0;r<rows;r++){
      grid.append($('span','',r+1));
      for(let c=0;c<cols;c++){
        const i=r*cols+c,b=$('button','vf-tile');
        b.type='button';b.dataset.index=i;b.tabIndex=i?-1:0;
        b.onfocus=()=>focus(i);
        b.onkeydown=e=>{
          const dir={ArrowLeft:-1,ArrowRight:1,ArrowDown:cols,ArrowUp:-cols}[e.key];
          if(!dir)return;
          e.preventDefault();
          const to=i+dir;
          if((e.key==='ArrowLeft'&&c===0)||(e.key==='ArrowRight'&&c===cols-1))return;
          if(cells[to]&&!cells[to].disabled)cells[to].focus();
        };
        grid.append(b);cells.push(b);
      }
    }
    const at=(r,c)=>{
      if(!Number.isInteger(r)||r<1||r>rows||!Number.isInteger(c)||c<1||c>cols)throw Error('tiles: [row,column] out of bounds');
      return (r-1)*cols+c-1;
    };
    const rc=i=>[1+Math.floor(i/cols),1+i%cols];
    const wrap=$('div','vf-tile-wrap'),zoom=$('button','btn vf-enlarge');
    const coarse=matchMedia('(pointer:coarse)');
    zoom.type='button';
    const update=()=>{
      const enlarged=wrap.classList.contains('vf-tile-zoom');
      zoom.setAttribute('aria-pressed',String(enlarged));
      zoom.textContent=enlarged?tr('顯示全圖','显示全图','Fit grid'):tr('放大方格','放大方格','Enlarge cells');
      if(!enlarged)scroll.scrollLeft=0;
    };
    zoom.onclick=()=>{wrap.classList.toggle('vf-tile-zoom');update()};
    wrap.append(zoom,scroll);
    const fit=()=>{
      const need=coarse.matches&&scroll.clientWidth<19+cols*45;
      zoom.hidden=!need;
      if(!need)wrap.classList.remove('vf-tile-zoom');
      update();
    };
    const ro=new ResizeObserver(fit);
    ro.observe(scroll);coarse.addEventListener('change',fit);fit();
    return {grid,scroll:wrap,cells,focus,at,rc,dispose:()=>{
      ro.disconnect();coarse.removeEventListener('change',fit);
    }};
  }
  function pager(container,labels,go){
    const nav=$('div','vf-turn'),pos=$('output');
    pos.setAttribute('aria-live','polite');
    const buttons=labels.map((name,i)=>{
      const b=$('button','btn btn-sm'+(i===1?' btn-primary':''),name);
      b.type='button';b.dataset.act=['back','next','reset'][i];b.onclick=()=>go(i===2?0:i?1:-1);
      return b;
    });
    const [back,next,reset]=buttons;
    nav.append(back,pos,next,reset);container.append(nav);
    return {back,next,reset,pos};
  }
  function field(cfg,host){
    const [rows,cols]=cfg.size||[cfg.grid?.length,cfg.grid?.[0]?.length];
    const {root,controls,out}=frame(cfg,host),map=tiles(rows,cols);
    const {cells,at,rc}=map;
    const types=(cfg.states||[tr('空','空','Empty'),tr('有','有','On')]).map((s,i)=>{
      const [name,color=tone(Math.max(0,i-1)),glyph=i?['●','◆','▲','■','✦','✚'][i-1]??i:'']=Array.isArray(s)?s:[s];
      return {name,color,glyph};
    });
    function valid(t){
      if(!Number.isInteger(t)||!types[t])throw Error('field: invalid state '+t);
      return t;
    }
    if(typeof cfg.rule!=='function')throw Error('field: provide a rule(value,neighbors) function');
    if(cfg.grid&&(cfg.grid.length!==rows||cfg.grid.some(r=>r.length!==cols)))throw Error('field: check grid dimensions');
    const initial=cfg.grid?cfg.grid.flat().map(valid):cells.map(()=>0);
    for(const [r,c,id=1] of cfg.seeds||[])initial[at(r,c)]=valid(id);
    const directions=[[0,-1,'↑'],[1,0,'→'],[0,1,'↓'],[-1,0,'←']];
    if(cfg.diagonal)directions.push([1,-1,'↗'],[1,1,'↘'],[-1,1,'↙'],[-1,-1,'↖']);
    const near=cells.map((_,i)=>{
      const [r,c]=rc(i);
      return directions.map(([dx,dy])=>{
        const u=r+dy,v=c+dx;
        if(cfg.wrap)return (u-1+rows)%rows*cols+(v-1+cols)%cols;
        return u<1||u>rows||v<1||v>cols?-1:at(u,v);
      });
    });
    const edge=valid(cfg.outside??0);
    const neighbors=(a,i)=>near[i].map(j=>j<0?edge:a[j]);
    let n=0,focus=cfg.selected?at(...cfg.selected):0;
    const history=new Map([[0,{data:initial}]]),maxCache=Math.max(4,Math.min(512,Math.floor(90000/cells.length)));
    const get=k=>{
      if(history.has(k))return history.get(k);
      let from=k-1;while(from&&!history.has(from))from--;
      for(let t=from;t<k;t++){
        const prev=history.get(t).data,why=[];
        const next=prev.map((v,i)=>{
          const result=cfg.rule(v,neighbors(prev,i),rc(i),t);
          if(Array.isArray(result)){why[i]=result[1];return valid(result[0])}
          return valid(result);
        });
        history.set(t+1,{data:next,why});
        if(t>=maxCache)history.delete(t-maxCache+1);
      }
      return history.get(k);
    };
    const nav=pager(controls,[tr('上一步','上一步','Back'),tr('下一步','下一步','Next'),tr('重設','重置','Reset')],d=>{
      n=d===0?0:Math.max(0,n+d);update();
    });
    const legend=$('div','vf-field-counts'),inspect=$('div','vf-field-inspect');
    inspect.setAttribute('aria-live','polite');
    const labels=types.map(({name,color,glyph})=>{
      const item=$('span'),icon=$('i','vf-field-mark',glyph),count=$('b');
      icon.style.color=color;item.append(icon,$('span','',name),count);legend.append(item);return count;
    });
    out.append(legend,map.scroll,inspect);
    // Use the actual computed symbol color, including caller-supplied CSS variables.
    const meter=document.createElement('canvas');meter.width=meter.height=1;
    const reader=meter.getContext('2d',{willReadFrequently:true});
    const brightness=(value)=>{
      reader.clearRect(0,0,1,1);reader.fillStyle=value;reader.fillRect(0,0,1,1);
      const rgb=reader.getImageData(0,0,1,1).data;
      return [.2126,.7152,.0722].reduce((a,k,i)=>{
        const u=rgb[i]/255;return a+k*(u<=.04045?u/12.92:((u+.055)/1.055)**2.4);
      },0);
    };
    const refreshContrast=()=>{
      const icons=[...legend.querySelectorAll('.vf-field-mark')];
      const page=brightness(getComputedStyle(document.body).backgroundColor);
      types.forEach((type,i)=>{
        const item=icons[i],color=getComputedStyle(item).color;
        const level=brightness(color);
        const ratio=(Math.max(page,level)+.05)/(Math.min(page,level)+.05);
        type.surface=ratio<4?level>.18?'#10161c':'#ffffff':'';
        item.style.backgroundColor=type.surface;
      });
      cells.forEach(b=>{
        const type=types[+b.dataset.state];
        if(type)b.style.backgroundColor=type.glyph?type.surface:'';
      });
    };
    refreshContrast();
    const colorChange=()=>{if(root.isConnected)refreshContrast();else document.removeEventListener('viz-theme-change',colorChange)};
    document.addEventListener('viz-theme-change',colorChange);
    const updateDetail=()=>{
      const now=get(n).data[focus],c=rc(focus).join(', ');
      cells.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===focus)));
      const title=$('strong','vf-field-address','('+c+')'),record=$('span','vf-field-change',types[now].name);
      inspect.replaceChildren(title,record);
      if(!n)return;
      const frame=get(n),prev=get(n-1).data,before=prev[focus],values=neighbors(prev,focus);
      record.textContent=types[before].name+' → '+types[now].name;
      const detail=$('div','vf-field-near'),tag=$('span','',tr('上一步','上一步','Previous'));
      detail.append(tag);
      for(const [j,x] of values.entries()){
        const badge=$('span','',directions[j][2]+' '+types[x].name);
        badge.dataset.state=x;detail.append(badge);
      }
      inspect.append(detail);
      const amount=values.filter(Boolean).length;
      const explanation=frame.why?.[focus]??cfg.explain?.(before,values,now,rc(focus),n-1)??
        tr('相鄰非空格 ','相邻非空格 ','Occupied neighbors ')+amount;
      if(explanation)inspect.append($('p','vf-note',explanation));
    };
    cells.forEach((button,i)=>button.onclick=()=>{focus=i;map.focus(i);updateDetail()});
    function update(){
      nav.back.disabled=nav.reset.disabled=!n;nav.next.disabled=cfg.limit!=null&&n>=cfg.limit;
      nav.pos.value=(cfg.unit??tr('步','步','Step'))+' '+n;
      const counts=types.map(()=>0);
      for(const [i,t] of get(n).data.entries()){
        const b=cells[i],type=types[t];counts[t]++;
        b.setAttribute('aria-label','('+rc(i).join(', ')+') '+type.name);
        b.dataset.state=t;
        const chip=$('i','vf-field-mark',type.glyph);
        chip.style.color=type.color;b.replaceChildren(chip);
        b.style.backgroundColor=type.glyph?type.surface:'';
        b.style.setProperty('--chip',type.color);
      }
      labels.forEach((l,i)=>l.textContent=counts[i]);
      map.focus(focus);updateDetail();
    }
    update();return {root,dispose:()=>{map.dispose();document.removeEventListener('viz-theme-change',colorChange)}};
  }
  // end field

  // Preset folds
  // A stationary grid of ordered stacks. A moved half reverses both its position and its layer order.
  function folds(cfg,host){
    const [rows,cols]=cfg.size,grid=tiles(rows,cols),{cells,rc}=grid;
    const names=tr(['向左摺','向右摺','向上摺','向下摺'],['向左折','向右折','向上折','向下折'],['Fold left','Fold right','Fold up','Fold down']);
    const dirs=['left','right','up','down'];
    const frames=[{stacks:cells.map((_,i)=>[i]),height:rows,width:cols,top:0,left:0}];
    for(const raw of cfg.folds||[]){
      const dir=String(raw).toLowerCase(),idx=dirs.findIndex(d=>d===dir||d[0]===dir);
      if(idx===-1)throw Error('folds: give the destination side (left, right, up or down)');
      const prev=frames.at(-1);
      const horizontal=idx<2,low=idx%2===0;
      let {height,width,top,left}=prev;
      const n=horizontal?width:height;
      if(n%2)throw Error('folds: each folded side must have even length');
      const origin=horizontal?left:top;
      const stacks=cells.map(()=>[]);
      for(const [id,stack] of prev.stacks.entries()){
        if(!stack.length)continue;
        const off=(horizontal?id%cols:Math.floor(id/cols))-origin;
        const moved=(off>=n/2)===low;
        const dest=id+(moved?(n-1-2*off)*(horizontal?1:cols):0);
        if(moved)stacks[dest].push(...stack.slice().reverse());
        else stacks[dest].unshift(...stack);
      }
      if(horizontal){width/=2;if(!low)left+=width}
      else{height/=2;if(!low)top+=height}
      frames.push({stacks,height,width,top,left,label:names[idx]});
    }
    const final=frames.length-1,dest=frames[final].stacks;
    const group=cells.map(()=>null);
    for(const [i,stack] of dest.entries())for(const id of stack)group[id]=i;
    const palette=cfg.colors??[[tr('藍','蓝','Blue'),'var(--blue)'],[tr('棕','棕','Brown'),'var(--orange)']];
    const inks=palette.map((s,i)=>Array.isArray(s)?s:[s,tone(i)]);
    const {root,controls,out}=frame(cfg,host),tools=$('div','vf-fold-tools'),status=$('div','vf-fold-info'),heading=$('div','vf-fold-title');
    const active=new Map();
    let phase=0,mode=0,selected=null;
    const nav=pager(controls,[tr('展開','展开','Unfold'),tr('摺疊','折叠','Fold'),tr('重設','重置','Reset')],d=>{
      if(!d){phase=0;active.clear();selected=null;mode=0}
      else{
        phase=Math.min(final,Math.max(0,phase+d));
        mode=phase===final&&inks.length?1:0;
      }
      render();
    });
    const line=$('strong'),meta=$('span');heading.append(line,meta);
    const brushes=[[tr('追蹤','追踪','Trace'),''],...inks].map(([name,color],k)=>{
      const b=$('button','btn btn-sm');
      b.type='button';b.dataset.mode=k;
      if(k){const dot=$('i','vf-dot');dot.style.setProperty('--tone',color);b.append(dot)}
      b.append($('span','',name));b.onclick=()=>{mode=k;render()};tools.append(b);return b;
    });
    status.setAttribute('aria-live','polite');
    out.append(heading,tools,grid.scroll,status);
    for(const [i,b] of cells.entries()){
      b.onclick=()=>{
        const stack=frames[phase].stacks[i];
        if(!stack.length)return;
        grid.focus(i);
        selected=group[stack[0]];
        if(phase===final&&mode)active.set(selected,mode);
        render();
      };
    }
    function render(){
      const {stacks,height,width,label}=frames[phase];
      const depth=2**phase;
      nav.back.disabled=!phase;nav.next.disabled=phase===final;
      nav.reset.disabled=!phase&&!active.size&&selected==null;
      nav.pos.value=phase+' / '+final;
      nav.next.textContent=phase<final?frames[phase+1].label:tr('已摺好','已折好','Folded');
      line.textContent=label??tr('原始位置','原始位置','Original');
      meta.textContent=height+' × '+width+' · '+depth+tr(' 層',' 层',' layers');
      brushes.forEach((b,k)=>{
        b.disabled=k>0&&phase!==final;
        b.setAttribute('aria-pressed',String(mode===k));
      });
      for(const [id,b] of cells.entries()){
        const source=stacks[id];
        b.disabled=!source.length;
        const key=source.length?group[source[0]]:null,k=active.get(key)||0;
        const track=key!=null&&selected===key;
        b.dataset.ink=k;b.dataset.depth=source.length;
        b.setAttribute('aria-pressed',String(track));
        b.style.setProperty('--pigment',k?inks[k-1][1]:'transparent');
        b.replaceChildren(...(source.length?[$('span','',source.length)]:[]));
        b.setAttribute('aria-label','('+rc(id).join(', ')+') · '+source.length+tr(' 層',' 层',' layers')+(k?' · '+inks[k-1][0]:''));
      }
      if(!cells.some(b=>!b.disabled&&b.tabIndex===0))grid.focus(cells.findIndex(b=>!b.disabled));
      status.replaceChildren();
      if(selected!=null){
        const src=dest[selected],k=active.get(selected);
        const addresses=src.slice().sort((a,b)=>a-b).map(i=>'('+rc(i).join(', ')+')');
        status.append($('strong','',tr('完全展開','完全展开','Unfolded')+' · '+addresses.length+(k?' · '+inks[k-1][0]:'')),
          $('div','vf-fold-trace',addresses.join('  ')));
        if(cfg.showOrder)status.append($('p','vf-note',tr('摺好時從上到下 ','折好时从上到下 ','Folded, top to bottom ')+src.slice().reverse().map(i=>'('+rc(i).join(', ')+')').join(' → ')));
      }else status.append($('p','vf-note',phase===final?tr('選色點格。選「追蹤」只看位置。','选色点格。选“追踪”只看位置。','Choose a color and tap a cell, or trace its position.'):tr('格中數字為層數。摺完即可上色。','格中数字为层数。折完即可上色。','Numbers show layers. Finish folding to apply color.')));
    }
    render();return {root,dispose:grid.dispose};
  }
  // end folds

  // Preset share
  function share(cfg,host){
    const {root,out}=frame(cfg,host), unit=cfg.unit??'', mode=cfg.mode??'bar';
    if(!Array.isArray(cfg.rows)||!cfg.rows.length||!['pie','donut','bar'].includes(mode))throw Error('share: rows and bar, pie or donut mode expected');
    const radial=mode!=='bar', simple=!radial&&cfg.rows.length>5;
    const rows=cfg.rows.map(([label,value,color],i)=>{
      if(!label||value!=null&&(!finite(value)||value<0))throw Error('share: each row needs a name and a nonnegative number or null');
      return {label,value,color:color??tone(simple?0:i),i}
    });
    const present=rows.filter(d=>d.value!=null),total=present.reduce((s,d)=>s+d.value,0);
    if(!finite(total))throw Error('share: sum exceeds numeric range');
    const fmt=v=>v==null?noData:num(v,cfg.digits??2)+unit;
    const percent=d=>d.value==null||!total?'—':num(d.value/total*100,cfg.precision??1)+'%';
    const caption=present.length===rows.length?tr('合計','合计','Total'):tr('已知合計','已知合计','Known total');
    const block=$('div','vf-share'), graphic=$('div','vf-share-pic'),list=$('div','vf-share-list');
    const header=$('div','vf-share-heading'),value=$('b','',present.length?fmt(total):noData);
    header.append($('span','',caption),value);
    if(present.length<rows.length)header.append($('span','vf-note',tr('僅計有資料的項目','仅计有数据的项目','Excludes missing values')));
    if(present.length&&!total)header.append($('span','vf-note',tr('總量為零，無比例','总量为零，无比例','No proportions for a zero total')));
    if(radial&&total)block.classList.add('vf-share-radial');
    if(!simple&&total)block.append(graphic);
    block.append(list);out.append(header,block);
    let index=cfg.index??Math.max(0,rows.findIndex(d=>d.value>0));
    if(!Number.isInteger(index)||!rows[index])throw Error('share: invalid initial index');
    const select=i=>{
      index=i;
      rows.forEach(d=>{
        d.button.setAttribute('aria-pressed',String(d.i===i));
        if(d.segment)d.segment.classList.toggle('vf-share-active',i===d.i)
      });
      if(graphic.firstChild&&mode==='donut'){
        const d=rows[i],l=graphic.querySelector('.vf-share-name'),p=graphic.querySelector('.vf-share-rate');
        l.textContent=shorter(d.label,118,15);p.textContent=shorter(percent(d),128,26);
      }
    };
    let offset=0;
    for(const d of rows){
      const b=d.button=$('button','vf-share-row');
      b.type='button';b.dataset.vizProbe='choice';b.style.setProperty('--tone',d.color);
      b.append($('span','vf-share-label',d.label),$('span','vf-share-val',fmt(d.value)),$('b','',percent(d)));
      if(simple){
        const track=$('i','vf-share-track'),bar=$('i');
        bar.style.width=(total?100*d.value/total:0)+'%';track.append(bar);
        if(d.value!=null)b.append(track)
      }else b.prepend($('i','vf-dot'));
      b.onclick=()=>select(d.i);list.append(b);
      if(!(d.value>0)||simple)continue;
      const frac=d.value/total,title='<title>'+esc([d.label,fmt(d.value),percent(d)].join(' · '))+'</title>';
      let geom;
      if(radial){
        const point=t=>[160+142*Math.sin(t*2*Math.PI),160-142*Math.cos(t*2*Math.PI)].join(' ');
        // Two arcs avoid collapsing the path when just one item has a value.
        geom='<path d="M160 160 L'+point(offset)+' A142 142 0 0 1 '+point(offset+frac/2)+' A142 142 0 0 1 '+point(offset+frac)+' Z"';
      }else geom='<rect x="'+(offset*1000)+'" y="0" width="'+(frac*1000)+'" height="60"';
      d.mark=geom+' fill="'+esc(d.color)+'" data-i="'+d.i+'">'+title+(radial?'</path>':'</rect>');
      offset+=frac;
    }
    if(!simple&&total){
      let marks=rows.map(d=>d.mark||'').join('');
      if(mode==='donut')marks+='<circle cx="160" cy="160" r="84" fill="var(--background)"/>'+text(160,151,'','middle','vf-share-name')+text(160,184,'','middle','vf-share-rate');
      const g=svg(radial?320:1000,radial?320:60,marks,caption+' '+fmt(total));
      if(!radial)g.setAttribute('preserveAspectRatio','none');
      for(const piece of g.querySelectorAll('[data-i]')){
        const i=+piece.dataset.i;rows[i].segment=piece;piece.onclick=()=>select(i)
      }
      graphic.append(g)
    }
    select(index);return {root,select};
  }
  // end share


  // v-next: route
  function route(cfg,host){
    const {stops,landmarks=[],scale=1,unit=tr('格','格',' cells')}=cfg;
    if(!Array.isArray(stops)||stops.length<2||!Array.isArray(landmarks)||!finite(scale)||scale<=0)
      throw Error('route: give at least two stops and a positive scale');
    const pts=stops.concat(landmarks).map((p,i)=>{
      if(!Array.isArray(p)||p.length<3||!p[0]||!finite(p[1])||!finite(p[2]))throw Error('route: each stop or landmark is [name, east, north]');
      return {name:String(p[0]),x:p[1],y:p[2],i,stop:i<stops.length};
    });
    const xr=pts.map(p=>p.x),yr=pts.map(p=>p.y),xmin=Math.min(...xr),ymin=Math.min(...yr);
    const dx=Math.max(...xr)-xmin,dy=Math.max(...yr)-ymin;
    if(Math.max(dx,dy)>200||pts.length>128)throw Error('route: use a smaller grid or a coarser scale');
    const color=cfg.color||tone(0),finish=cfg.accent||tone(1),paper='var(--background)';
    const legs=pts.slice(1,stops.length).map((b,j)=>{
      const a=pts[j],dist=Math.hypot(b.x-a.x,b.y-a.y);
      if(!dist)throw Error('route: adjacent stops must have distinct positions');
      return {a,b,dist,label:String(cfg.distances?.[j]??(num(dist*scale,cfg.digits??2)+unit))};
    });
    const {out,root}=frame(cfg,host);
    const info=$('div','vf-directions');
    const north=tr('北','北','N');
    if(cfg.north!==false)info.append($('strong','','↑ '+north));
    if(cfg.grid!==false)info.append($('span','',tr('每格 ','每格 ','1 grid unit = ')+num(scale)+unit));
    if(cfg.total)info.append($('strong','',tr('全程 ','全程 ','Total ')+num(legs.reduce((n,l)=>n+l.dist,0)*scale,cfg.digits??2)+unit));
    if(info.childNodes.length)out.append(info);
    const view=$('div','vf-waymap vf-scroll'),foot=$('div','vf-way-notes');
    out.append(view,foot);
    const dispose=observe(view,w=>{
      const margin=Math.max(50,Math.min(88,Math.max(...legs.map(l=>measure(l.label,13)*1.1+20))));
      const px=Math.max(36,Math.min(102,(w-2*margin)/Math.max(dx,1),400/Math.max(dy,1)));
      const width=Math.max(w,Math.ceil(dx*px+95)),height=Math.ceil(Math.max(2,dy)*px+106);
      const x=v=>(width-dx*px)/2+(v-xmin)*px;
      const y=v=>(height+dy*px)/2-(v-ymin)*px;
      const body=[],avoid=[],moved=[];
      const line=(ax,ay,bx,by,attr='')=>'<line x1="'+ax+'" y1="'+ay+'" x2="'+bx+'" y2="'+by+'" '+attr+'/>';
      if(cfg.grid!==false){
        body.push('<g stroke="var(--border)" fill="none">');
        for(let k=0;k<=dx;k++)body.push(line(x(xmin+k),14,x(xmin+k),height-14));
        for(let k=0;k<=dy;k++)body.push(line(14,y(ymin+k),width-14,y(ymin+k)));
        body.push('</g>');
      }
      // Reserve a narrow corridor around each line, including the arrowhead.
      for(const {a,b,dist} of legs){
        const u=(b.x-a.x)/dist,v=(a.y-b.y)/dist,L=px*dist,X=x(a.x),Y=y(a.y);
        if(L<20)throw Error('route: rescale the grid for short paths');
        const tip=L-10,h=Math.min(10,(L-16)*.48);
        body.push('<g class="vf-way-leg" data-length="'+dist+'" transform="translate('+X+','+Y+') rotate('+(Math.atan2(v,u)*180/Math.PI)+')" fill="'+esc(color)+'">',
          line(7,0,tip-h*.7,0,'stroke="'+esc(color)+'" stroke-width="3"'),
          '<path d="M'+tip+' 0l-'+h+' -5.5v11Z"/></g>');
        for(let k=0;k<L;k+=6)avoid.push([X+u*k,Y+v*k,5,5]);
      }
      const drawn=new Map();
      for(const p of [...pts].reverse()){
        const X=x(p.x),Y=y(p.y),key=p.x+','+p.y;
        if(drawn.has(key)){if(drawn.get(key)!==p.name)moved.push(drawn.get(key)+' / '+p.name);continue}
        drawn.set(key,p.name);
        const last=p.i===stops.length-1,ink=esc(last?finish:p.stop?color:'var(--muted-foreground)');
        body.push('<g class="vf-way-stop" data-index="'+p.i+'" transform="translate('+X+' '+Y+')" stroke="'+ink+'" stroke-width="2.4" fill="'+paper+'">',
           p.stop?'<circle r="6.5"/>'+(last?'<circle class="vf-finish" r="3.3" stroke="none" fill="'+ink+'"/>':''):'<path d="M0 -6 L6 0 0 6 -6 0 Z"/>','</g>');
        avoid.push([X,Y,9,9]);
      }
      const place=(label,size,candidates,ink,bold,cls)=>{
        const r=measure(label,size)*.55+3,h=size*.61+1;
        for(const [X,Y] of candidates(r,h)){
          if(X-r<1||Y-h<1||X+r>width-1||Y+h>height-1)continue;
          if(avoid.some(([a,b,w,v])=>Math.abs(X-a)<w+r+2&&Math.abs(Y-b)<v+h+2))continue;
          avoid.push([X,Y,r,h]);
          body.push('<text class="'+cls+'" fill="'+esc(ink)+'" font-weight="'+bold+'" font-size="'+size+'" x="'+X+'" y="'+(Y+size*.34)+'" text-anchor="middle">'+esc(label)+'</text>');
          return true;
        }
        return false;
      };
      const marked=new Set();
      for(const p of pts){
        const X=x(p.x),Y=y(p.y),key=p.x+','+p.y;
        if(marked.has(key))continue;
        marked.add(key);
        const candidates=(r,h)=>[[X,Y-h-14],[X,Y+h+14],[X+r+14,Y],[X-r-14,Y],...[1,-1].flatMap(s=>[1,-1].map(t=>[X+s*(r+9),Y+t*(h+10)]))];
        const ink=p.stop?'var(--foreground)':'var(--muted-foreground)';
        if(!place(p.name,w<420?13:15,candidates,ink,620,'vf-way-name')){
          const k=String(p.i+1);
          if(!place(k,12,candidates,ink,660,'vf-way-name'))throw Error('route: increase landmark spacing');
          moved.push(k+' · '+p.name);
        }
      }
      if(cfg.distances!==false)for(const {a,b,label} of legs){
        const X=(x(a.x)+x(b.x))/2,Y=(y(a.y)+y(b.y))/2;
        const options=(r,h)=>{
          const bottom=[[X,Y+h+9],[X,Y-h-9]],right=[[X+r+10,Y],[X-r-10,Y]];
          const horizontal=Math.abs(a.x-b.x)>=Math.abs(a.y-b.y);
          if(X<width/2)right.reverse();
          if(Y<height/2)bottom.reverse();
          const chosen=horizontal?bottom.concat(right):right.concat(bottom);
          const extra=chosen.flatMap(([x,y])=>[-.2,.2].map(t=>[x+t*(b.x-a.x)*px,y+t*(a.y-b.y)*px]));
          return chosen.concat(extra);
        };
        if(!place(label,13,options,color,540,'vf-way-length'))moved.push(a.name+' → '+b.name+' · '+label);
      }
      const label=legs.map(l=>l.a.name+' → '+l.b.name+' '+l.label).join('，');
      const map=svg(width,height,body.join(''),label);
      map.style.minWidth=width+'px';map.style.height='auto';view.replaceChildren(map);
      foot.replaceChildren(...moved.map(s=>$('span','',s)));foot.hidden=!moved.length;
    });
    return {root,dispose};
  }
  // end route

  // v-next: angles
  function angles(cfg,host){
    const angles=cfg.angles?.slice(),tri=cfg.triangle??angles?.length===3;
    if(!Array.isArray(angles)||!angles.length||angles.length>8||tri&&angles.length!==3)
      throw Error('angles: give 1 to 8 angles or exactly three for a triangle');
    const missing=angles.indexOf(null);
    if(missing>=0){
      const sum=cfg.sum??(tri?180:NaN);
      angles[missing]=sum-angles.reduce((a,b)=>a+(b??0),0);
    }
    const total=angles.reduce((a,b)=>a+b,0);
    if(angles.some(a=>!finite(a)||a<=0||a>180)||total>360+1e-6||
       (tri&&Math.abs(total-180)>1e-6)||(cfg.sum!=null&&(!finite(cfg.sum)||Math.abs(total-cfg.sum)>1e-6)))
      throw Error('angles: check positive degree measures and total');
    const names=angles.map((a,i)=>String(cfg.labels?.[i]??String.fromCharCode(65+i)));
    const palette=angles.map((_,i)=>esc(cfg.colors?.[i]??tone(i)));
    const named=i=>names[i]+' '+num(angles[i],4)+'°';
    const {root,out}=frame(cfg,host);
    const rad=Math.PI/180,deg=x=>num(x,5)+'°',point=([x,y],r,t)=>[x+r*Math.cos(t),y+r*Math.sin(t)];
    const titles=cfg.captions||[cfg.cut===false?tr('原圖','原图','Original'):tr('沿虛線剪下','沿虚线剪下','Cut on the dashes'),
      tr('頂點重合','顶点重合','Join the vertices')+' · '+deg(total)];
    const holder=$('div','vf-angle-layout'),blocks=[];
    for(const i of tri?[0,1]:[1]){
      const section=$('figure'),heading=$('figcaption','',titles[i]||''),area=$('div','vf-angle-figure');
      section.append(heading,area);holder.append(section);blocks.push(area);
    }
    out.append(holder);
    const font=w=>w<335?13:14;
    const label=(pos,str,i,w=14)=>'<text text-anchor="middle" font-size="'+w+'" x="'+pos[0]+'" y="'+(pos[1]+w*.34)+'" font-weight="600" fill="'+palette[i]+'">'+esc(str)+'</text>';
    function wedge(o,r,start,i,cut){
      const a=point(o,r,start),b=point(o,r,start+angles[i]*rad);
      const arc=(p,q,t)=>'M'+p+' A'+t+' '+t+' 0 0 1 '+q;
      const curve=arc(a,b,r),ink=palette[i],inner=Math.min(19,r*.32);
      return '<g class="vf-wedge" data-i="'+i+'" fill="'+ink+'">'+
        '<path class="vf-angle-fill" d="'+curve+'L'+o+'Z" fill-opacity=".16"/>'+
        '<path d="'+curve+'" fill="none" stroke="'+ink+'" stroke-width="1.6"'+(cut?' stroke-dasharray="4 3"':'')+'/>'+
        '<path d="'+arc(point(o,inner,start),point(o,inner,start+angles[i]*rad),inner)+'" fill="none" stroke="'+ink+'" stroke-width="1.4"/>'+
        (cut?'':'<path d="M'+a+'L'+o+'L'+b+'" stroke="currentColor" stroke-width="1.15" fill="none"/>')+'</g>';
    }
    const description=angles.map((_,i)=>named(i)).join(' + ')+' = '+deg(total);
    function original(w){
      const k=angles.indexOf(Math.max(...angles)),l=(k+1)%3,r=(k+2)%3;
      const alpha=angles[l]*rad,beta=angles[r]*rad;
      const ratio=Math.sin(beta)/Math.sin(alpha+beta);
      const height=ratio*Math.sin(alpha),side=Math.min(w-68,w*.68/height);
      const h=height*side,x=(w-side)/2,base=h+45;
      const top=[x+side*ratio*Math.cos(alpha),45],left=[x,base],right=[x+side,base];
      const pts=[top,left,right],idx=[k,l,r],directions=[beta,-alpha,Math.PI];
      const gap=Math.min(side,side*ratio,Math.hypot(...right.map((v,i)=>v-top[i])));
      const radius=Math.min(gap*.405,side*.225);
      let body='<polygon class="vf-triangle" fill="none" stroke="currentColor" stroke-width="1.5" points="'+pts.join(' ')+'"/>';
      const f=font(w);
      for(let j=0;j<3;j++){
        const o=pts[j],i=idx[j],labelWidth=measure(named(i),f)/2+5;
        body+=wedge(o,radius,directions[j],i,cfg.cut!==false);
        body+='<circle r="2.6" cx="'+o[0]+'" cy="'+o[1]+'" fill="'+palette[i]+'"/>';
        const xx=Math.max(labelWidth,Math.min(w-labelWidth,o[0]));
        body+=label([xx,o[1]+(j?21:-22)],named(i),i,f);
      }
      const el=svg(w,Math.ceil(h+90),body,description);
      el.querySelector('.vf-triangle').dataset.indices=idx.join(',');
      return el;
    }
    function combined(w){
      const full=total>180.000001,fan=Math.min((w-40)/2,165);
      const o=[w/2,fan+20],f=font(w);
      let t=full?-Math.PI/2:Math.PI;
      let body='',tags='',outside=false;
      const pieces=angles.map((a,i)=>{
        const start=t,mid=t+a*rad/2;
        t+=a*rad;
        body+=wedge(o,fan,start,i,false);
        const space=Math.sin(a*rad*.5)*fan*.68;
        const need=measure(named(i),f)/2+5;
        if(space<need)outside=true;
        return {start,mid,space,need};
      });
      const equation=angles.map(deg).join(' + ');
      const legend=outside&&(measure(equation,13)>w-6||pieces.some(({space},i)=>space<=measure(names[i],f)/2+3));
      const h=(full?2:1)*fan+(outside&&!legend?65:46);
      pieces.forEach(({mid,space},i)=>{
        if(!outside||space>measure(names[i],f)/2+3){
          const p=point(o,fan*.665,mid);
          tags+=label(p,outside?names[i]:named(i),i,f);
        }
      });
      if(outside&&!legend)tags+='<text x="'+(w/2)+'" y="'+(h-6)+'" text-anchor="middle" font-size="13">'+esc(equation)+'</text>';
      body+='<circle r="3.2" cx="'+o[0]+'" cy="'+o[1]+'" fill="currentColor"/>';
      const diagram=svg(w,Math.ceil(h),body+tags,description);
      if(!legend)return diagram;
      const fragment=document.createDocumentFragment(),key=$('div','vf-angle-key');
      angles.forEach((a,i)=>{
        const item=$('span','',named(i));
        item.style.color=cfg.colors?.[i]??tone(i);key.append(item);
      });
      fragment.append(diagram,key);return fragment;
    }
    const subs=blocks.map((area,j)=>observe(area,w=>{
      area.replaceChildren((tri&&!j?original:combined)(w));
    }));
    return {root,dispose:()=>subs.forEach(stop=>stop())};
  }
  // end angles

  // v-next: projection
  function projection(cfg,host){
    const {range,height=1,unit='',digits=2}=cfg;
    const ramp=cfg.mode==='ramp',rtl=cfg.from==='right';
    if(!Number.isInteger(digits)||digits<0||digits>10)throw Error('projection: digits must be an integer 0–10');
    if(range!=null){
      if(!Array.isArray(range)||cfg.angles!=null)throw Error('projection: use angles OR range [low,high,step]');
      const [lo,hi,step=1]=range,focus=cfg.focus??lo;
      if(![lo,hi,step,focus].every(finite)||lo<=0||hi>=90||hi<=lo||step<=0||focus<lo||focus>hi||
          [focus,hi].some(v=>Math.abs((v-lo)/step-Math.round((v-lo)/step))>1e-7))
        throw Error('projection: endpoints and focus must align with step and lie between 0 and 90');
    }
    const angles=range?[cfg.focus??range[0]]:cfg.angles;
    if(!Array.isArray(angles)||!angles.length||angles.length>8||angles.some(a=>!finite(a)||a<=0||a>=90))
      throw Error('projection: angles must be between 0 and 90 degrees');
    const heights=Array.isArray(height)?height:angles.map(()=>height);
    if(heights.length!==angles.length||heights.some(h=>!finite(h)||h<=0))
      throw Error('projection: supply a positive height or one per angle');
    const spans=angles.map((a,i)=>heights[i]/Math.tan(a*Math.PI/180));
    const maxH=Math.max(...heights),maxW=range?heights[0]/Math.tan(range[0]*Math.PI/180):Math.max(...spans);
    if(!finite(maxW)||maxW>maxH*200)throw Error('projection: angles too shallow for a scale drawing');
    const {root,controls,out}=frame(cfg,host);
    const area=$('div','vf-projections vf-scroll');
    if(range){
      const [lo,hi,step=1]=range,label=cfg.axis??(ramp?tr('坡角','坡角','Incline'):tr('仰角','仰角','Elevation'));
      const input=$('input','form-range');
      Object.assign(input,{type:'range',min:lo,max:hi,step,value:angles[0]});
      const {wrap,show}=precisionSlider(label,input);
      controls.append(wrap);
      input.oninput=()=>{
        angles[0]=input.valueAsNumber;spans[0]=heights[0]/Math.tan(angles[0]*Math.PI/180);
        show(num(angles[0],6)+'°');
        if(area.clientWidth)draw(area.clientWidth);
      };
      input.oninput();
    }
    out.append(area);
    const beam=cfg.rayColor??tone(1),shade=cfg.color??tone(0);
    const thing=cfg.object??(ramp?tr('高度','高度','Rise'):tr('直桿','立杆','Rod'));
    const footprint=cfg.label??(ramp?tr('水平距離','水平距离','Run'):tr('影長','影长','Shadow'));
    function draw(avail){
      const cols=Math.min(angles.length,avail>=710?3:2),gap=14;
      const w=Math.max(134,Math.floor((avail-(cols-1)*gap)/cols)),small=w<245;
      const scale=Math.min((w-(small?54:88))/maxW,Math.min(198,w*.56)/maxH);
      const ground=Math.ceil(maxH*scale)+(small?58:79),h=ground+52;
      const side=rtl?-1:1;
      const names=cfg.labels??angles.map(a=>num(a,4)+'°');
      // A unit without a height cannot fix an absolute length.
      const lengthLabel=v=>(range||cfg.digits!=null)&&cfg.fixed!==false
        ?v.toLocaleString(document.documentElement.lang||undefined,{minimumFractionDigits:digits,maximumFractionDigits:digits})
        :num(v,digits);
      const format=i=>lengthLabel(spans[i])+(cfg.height==null?' × '+tr('高度','高度','height'):unit);
      const parts=[];
      for(const [i,a] of angles.entries()){
        const panel=$('figure'),caption=$('figcaption');
        if(cfg.labels)caption.append($('strong','',names[i]));
        const r=a*Math.PI/180,cs=Math.cos(r),sn=Math.sin(r);
        const anchor=small?35:51,x=rtl?w-anchor:anchor,top=ground-heights[i]*scale;
        const tip=x+side*spans[i]*scale;
        const d=small?25:39,sx=x-side*d*cs,sy=top-d*sn;
        const stroke=(x1,y1,x2,y2,color,k=1.5,cls='')=>'<line class="'+cls+'" x1="'+x1+'" y1="'+y1+'" x2="'+x2+'" y2="'+y2+'" stroke="'+esc(color)+'" stroke-width="'+k+'"/>';
        let body=stroke(4,ground,w-4,ground,'var(--muted-foreground)',1.25);
        if(ramp)body+='<polygon points="'+x+','+ground+' '+x+','+top+' '+tip+','+ground+'" fill="'+esc(shade)+'" opacity=".08"/>';
        else{
          body+='<g class="vf-source" fill="'+esc(beam)+'"><circle cx="'+sx+'" cy="'+sy+'" r="5"/>';
          for(let k=0;k<8;k++){
            const t=k*Math.PI/4,u=Math.cos(t),v=Math.sin(t);
            body+=stroke(sx+u*7,sy+v*7,sx+u*10,sy+v*10,beam,1.25);
          }
          body+='</g>';
        }
        body+=stroke(x,ground,x,top,'var(--foreground)',ramp?2:5,'vf-upright')+
              stroke(x,ground,tip,ground,shade,4.5,'vf-projected')+
              stroke(ramp?x:sx,ramp?top:sy,tip,ground,beam,1.85,'vf-beam');
        const distance=Math.hypot(x-tip,ground-top);
        if(!ramp&&distance>32){
          const ar=Math.min(distance*.38,32),X=x+side*ar*cs,Y=top+ar*sn;
          body+='<path d="M-4 -3L4 0 -4 3Z" transform="translate('+X+' '+Y+') rotate('+(rtl?180-a:a)+')" fill="'+esc(beam)+'"/>';
        }
        const arc=Math.min(small?16:24,spans[i]*scale*.76,distance*.47);
        body+='<path d="M'+(tip-side*arc)+' '+ground+' A'+arc+' '+arc+' 0 0 '+(rtl?0:1)+' '+(tip-side*arc*cs)+' '+(ground-arc*sn)+'" fill="none" stroke="currentColor" stroke-width="1.35"/>';
        const label=num(a,3)+'°',size=small?12:14,hw=measure(label,size)/2+3;
        const radius=Math.max(arc+hw+4,(hw*sn+size*.55*cs+3)/Math.sin(r/2),(size*.55+4)/Math.sin(r/2));
        const pos=tip-side*radius*Math.cos(r/2);
        const lift=ground-radius*Math.sin(r/2);
        if((pos-x)*side>hw+6&&lift-top>size*.55+3){
          body+='<text x="'+pos+'" y="'+(lift+size*.33)+'" font-size="'+size+'" font-weight="620" text-anchor="middle">'+esc(label)+'</text>';
        }else{
          // Stop just beyond the arc, on the exterior side of the sloping edge.
          const X=Math.max(hw+3,Math.min(w-hw-3,tip+side*(hw+14))),Y=ground-arc*sn-(small?32:41);
          const center=tip-side*arc*cs+side*sn*3,cy=ground-arc*sn-cs*3;
          body+=stroke(center,cy,X,Y+7,'var(--muted-foreground)',1,'vf-angle-leader')+
            '<text x="'+X+'" y="'+(Y+3)+'" text-anchor="middle" font-size="'+size+'" font-weight="620">'+esc(label)+'</text>';
        }
        const upright=cfg.height==null?thing:num(heights[i],digits)+unit;
        const row=measure(upright,12)<anchor-6?upright:'h';
        body+=text(x-7*side,(top+ground)/2+4,row,rtl?'start':'end');
        const spanText=footprint+' '+format(i);
        body+=stroke(x,ground+12,tip,ground+12,shade,1);
        for(const v of [x,tip])body+=stroke(v,ground+8,v,ground+16,shade,1);
        if(measure(spanText,13)<w-8)
          body+='<text x="'+w/2+'" y="'+(ground+36)+'" font-size="13" fill="'+esc(shade)+'" text-anchor="middle">'+esc(spanText)+'</text>';
        else caption.append($('span','',spanText));
        if(row!==upright)caption.append($('span','','h = '+upright));
        const diagram=svg(w,h,body,[names[i],label,upright,spanText].join(' · '));
        diagram.dataset.index=i;
        panel.append(diagram);
        if(caption.childElementCount)panel.append(caption);
        parts.push(panel);
      }
      area.style.gridTemplateColumns='repeat('+cols+','+w+'px)';
      area.replaceChildren(...parts);
    }
    const dispose=observe(area,draw);
    return {root,dispose};
  }
  // end projection

  // v-next: slots
  // Each interval is closed on arrival and open on departure. One resource can have several bookings.
  function slotCoverage(cfg,lo,hi,lanes){
    const min=cfg.min??cfg.minimum??0,max=cfg.max??cfg.maximum??Infinity;
    if(!Number.isInteger(min)||min<0||max<min||max!==Infinity&&!Number.isInteger(max))
      throw Error('slots: coverage bounds must be nonnegative integers with min <= max');
    const changes=new Map([[lo,[]],[hi,[]]]);
    function event(t,k,d){
      if(!changes.has(t))changes.set(t,[]);
      changes.get(t).push([k,d]);
    }
    const order=new Map();
    lanes.forEach(({name,events},i)=>{
      if(!order.has(name))order.set(name,i);
      for(const {a,b} of events){event(a,name,1);event(b,name,-1)}
    });
    const active=new Map(),blocks=[],alerts=[];
    const steps=[...changes.keys()].sort((a,b)=>a-b);
    for(let i=0;i<steps.length-1;i++){
      const a=steps[i],b=steps[i+1];
      for(const [k,delta] of changes.get(a)){
        const v=(active.get(k)??0)+delta;
        if(v>0)active.set(k,v);else active.delete(k);
      }
      const names=[...active.keys()].sort((a,b)=>order.get(a)-order.get(b));
      const last=blocks.at(-1),count=names.length,flag=count<min?-1:count>max?1:0;
      if(last&&last.count===count&&names.every((id,j)=>last.names[j]===id))last.b=b;
      else blocks.push({a,b,names,count,flag});
      if(flag){
        const prev=alerts.at(-1);
        if(prev&&prev.b===a&&prev.flag===flag)prev.b=b;
        else alerts.push({a,b,flag});
      }
    }
    return {blocks,alerts,min,max};
  }
  function slotSummary(cfg,coverage,range,foot,out){
    const {blocks,alerts,min,max}=coverage;
    const duration=v=>v+tr(' 分鐘',' 分钟',' min');
    for(const flag of [-1,1]){
      if(flag<0&&!min||flag>0&&max===Infinity)continue;
      const periods=alerts.filter(a=>a.flag===flag);
      const title=flag<0?cfg.lowLabel??(tr('少於 ','少于 ','Below ')+min):cfg.highLabel??(tr('超過 ','超过 ','Above ')+max);
      const line=$('div','vf-alert-summary');
      const total=periods.reduce((t,p)=>t+p.b-p.a,0);
      line.dataset.minutes=String(total);
      line.append($('strong','',title+' · '+duration(total)));
      for(const p of periods)line.append($('span','',range(p.a,p.b)+' · '+duration(p.b-p.a)));
      foot.append(line);
    }
    const table=$('table','vf-coverage');
    table.setAttribute('aria-label',cfg.caption??tr('分時統計','分时统计','Coverage by interval'));
    const head=table.createTHead().insertRow();
    for(const t of [tr('時段','时段','Interval'),cfg.namesLabel??tr('在場','在场','Present'),cfg.countLabel??tr('數量','数量','Count')]){
      const th=$('th','',t);th.scope='col';head.append(th)
    }
    const body=table.createTBody();
    for(const {a,b,names,count,flag} of blocks){
      const row=body.insertRow();
      row.dataset.count=count;row.dataset.minutes=b-a;row.dataset.flag=flag;
      const when=$('th','',range(a,b));
      when.scope='row';row.append(when);
      row.insertCell().textContent=names.join(zh?'、':', ')||'—';
      row.insertCell().textContent=(flag<0?'↓ ':flag>0?'↑ ':'')+count+(cfg.unit||'');
    }
    out.append(table);
  }
  function slots(cfg,host){
    const {rows,start=cfg.domain?.[0],end=cfg.domain?.[1],step=15}=cfg;
    const grouped=cfg.coverage===true||cfg.mode==='coverage'||[cfg.min,cfg.minimum,cfg.max,cfg.maximum].some(v=>v!=null);
    const together=cfg.overlap===true||cfg.mode==='overlap',free=cfg.free??!(together||grouped);
    const parse=clockMinute,fmt=hm;
    const lo=parse(start),e=parse(end),hi=e>lo?e:e+1440,span=hi-lo;
    if(!Array.isArray(rows)||!rows.length||!Number.isInteger(step)||step<=0||Math.ceil(span/step)>288)
      throw Error('slots: use nonempty rows and a positive grid step in minutes');
    const all=[];
    const lanes=rows.map(([name,items,until],i)=>{
      if(!name)throw Error('slots: use [row name, bookings] pairs');
      items=Array.isArray(items)?asIntervals(items):[[items,until]];
      const heights=[],events=items.map(([from,to,label])=>{
        let a=parse(from),b=parse(to);
        if(hi>1440&&a<lo)a+=1440;
        if(hi>1440&&b<=lo)b+=1440;
        if(a>=b||a<lo||b>hi)throw Error('slots: '+name+' interval '+from+'–'+to+' must fit the time axis');
        return {a,b,label:label==null?'':String(label),row:name};
      }).sort((u,v)=>u.a-v.a||u.b-v.b);
      for(const ev of events){
        let layer=heights.findIndex(t=>t<=ev.a);
        if(layer===-1)layer=heights.length;
        heights[layer]=ev.b;ev.layer=layer;all.push(ev);
      }
      return {name,events,layers:Math.max(heights.length,1),color:cfg.colors?.[i]??tone(together?0:i%3)};
    });
    const coverage=grouped?slotCoverage(cfg,lo,hi,lanes):null;
    const gaps=[];
    let busy=lo;
    for(const {a,b} of all.slice().sort((a,b)=>a.a-b.a)){
      if(busy<a)gaps.push([busy,a]);
      busy=Math.max(busy,b);
    }
    if(busy<hi)gaps.push([busy,hi]);
    // Merge a person's own shifts first. A duplicate booking is never an extra person.
    let overlap=[[lo,hi]];
    if(together)for(const {events} of lanes){
      const merged=[];
      for(const {a,b} of events){
        const tail=merged.at(-1);
        if(tail&&a<=tail[1])tail[1]=Math.max(tail[1],b);else merged.push([a,b]);
      }
      const next=[];
      for(let i=0,j=0;i<merged.length&&j<overlap.length;){
        const left=Math.max(merged[i][0],overlap[j][0]),right=Math.min(merged[i][1],overlap[j][1]);
        if(left<right)next.push([left,right]);
        if(merged[i][1]<overlap[j][1])i++;else j++;
      }
      overlap=next;
      if(!overlap.length)break;
    }
    const {root,out}=frame(cfg,host),view=$('div','vf-slots'),legend=$('div','vf-slot-legend');
    const stamp=t=>t===hi&&e===1440?'24:00':fmt(t);
    const range=(a,b)=>stamp(a)+'–'+stamp(b);
    const dated=(a,b)=>{
      if(hi<=1440)return range(a,b);
      const day=t=>cfg.days?.[t>=1440?1:0]??(t>=1440?tr('次日','次日','+1'):'');
      return [day(a),stamp(a)+'–'+(a<1440&&b>=1440?day(b)+' ':'')+stamp(b)].filter(Boolean).join(' ');
    };
    const description=tr('每格 ','每格 ','')+step+tr(' 分鐘',' 分钟',' min per cell');
    const foot=$('div','vf-slot-info'),tick=$('span','',description);
    if(together){
      const list=$('div','vf-available vf-together');
      list.append($('strong','',cfg.overlapLabel??tr('共同在場','共同在场','All present')));
      if(!overlap.length)list.append($('span','',tr('無','无','None')));
      for(const [a,b] of overlap){
        const minutes=b-a;
        list.append($('span','',range(a,b)+' · '+minutes+tr(' 分鐘',' 分钟',' min')));
      }
      foot.append(list);
    }
    if(free){
      const list=$('div','vf-available');
      list.append($('strong','',cfg.freeLabel??tr('共同空檔','共同空档','All free')));
      if(gaps.length)for(const [a,b] of gaps)list.append($('span','',range(a,b)));
      else list.append($('span','',tr('無','无','None')));
      foot.append(list);
    }
    out.append(foot,view,legend);
    if(coverage)slotSummary(cfg,coverage,dated,foot,out);
    foot.append(tick);
    const dispose=observe(view,w=>{
      const small=w<540,fs=small?12:14;
      const left=Math.min(w*.25,Math.max(37,...lanes.map(l=>measure(l.name,fs)+14)));
      const band=small?62:58,top=31,bot=top+lanes.reduce((y,l)=>y+band*l.layers,0);
      const X=t=>left+(t-lo)/span*(w-left-1);
      const parts=[],details=[];
      const rect=(x,y,width,height,extra)=>'<rect x="'+x+'" y="'+y+'" width="'+Math.max(0,width)+'" height="'+height+'" '+extra+'/>';
      const word=(x,y,txt,sz,anchor='middle',bold=450,cls='')=>'<text class="'+cls+'" x="'+x+'" y="'+y+'" font-size="'+sz+'" text-anchor="'+anchor+'" font-weight="'+bold+'">'+esc(txt)+'</text>';
      if(free&&gaps.length){
        const stripes='slot-pattern-'+slots.serial++;
        parts.push('<defs><pattern id="'+stripes+'" width="7" height="7" patternUnits="userSpaceOnUse"><path d="M-1 1l2 -2M0 7l7 -7M6 8l2 -2" stroke="'+tone(2)+'" stroke-opacity=".32" /></pattern></defs>');
        for(const [a,b] of gaps){
          parts.push(rect(X(a),top,X(b)-X(a),bot-top,'fill="'+tone(2)+'" opacity=".08"'));
          parts.push(rect(X(a),top,X(b)-X(a),bot-top,'fill="url(#'+stripes+')" class="vf-gap" data-minutes="'+(b-a)+'"'));
        }
      }
      if(coverage)for(const {a,b,flag} of coverage.alerts){
        const color=tone(1);
        parts.push(rect(X(a),top,X(b)-X(a),bot-top,'class="vf-alert-band" data-minutes="'+(b-a)+'" fill="'+color+'" fill-opacity=".13"'));
        parts.push('<path d="M'+X(a)+' '+(top-3)+' H'+X(b)+'" stroke="'+color+'" stroke-width="3" '+(flag>0?'stroke-dasharray="4 2"':'')+'/>');
      }
      const ticks=[];
      if(together)for(const [a,b] of overlap){
        const ink=tone(1);
        parts.push(rect(X(a),top,X(b)-X(a),bot-top,'class="vf-common" data-minutes="'+(b-a)+'" fill="'+ink+'" opacity=".14"'));
        for(const v of [a,b])parts.push('<path d="M'+X(v)+' '+top+' V'+bot+'" stroke="'+ink+'" stroke-width="1.4" stroke-dasharray="3 3"/>');
        parts.push('<path d="M'+X(a)+' '+(top-3)+' H'+X(b)+'" stroke="'+ink+'" stroke-width="3"/>');
      }
      for(let k=lo;k<hi;k+=step)ticks.push(k);
      ticks.push(hi);
      const placed=[];
      const rank=t=>t===lo||t===hi?0:t%60===0?1:t%30===0?2:3;
      const clockGrid=lo%60===0&&60%step===0;
      const scale=(w-left-1)/span;
      const selectedHours=new Set();
      for(const t of ticks.sort((a,b)=>rank(a)-rank(b))){
        const heavy=t%60===0||t===lo||t===hi;
        parts.push('<line class="vf-slot-tick" x1="'+X(t)+'" x2="'+X(t)+'" y1="'+top+'" y2="'+bot+'" stroke="var(--'+(heavy?'border-strong':'border')+')" />');
        // Never leave a lone minute suffix in place of an omitted hour.
        const compact=!heavy&&clockGrid;
        if(compact&&((t%30===0?30:step)*scale<33||!selectedHours.has(t-t%60)||!selectedHours.has(t-t%60+60)))continue;
        const label=t===hi&&e===1440?'24:00':compact?fmt(t).slice(2):fmt(t);
        const half=measure(label,12)/2+1;
        const target=Math.min(w-half-1,Math.max(X(t),half+1));
        const x=(rank(t)===1?[target,target-3,target+3,target-6,target+6]:[target])
          .find(c=>c>=half&&c<=w-half&&!placed.some(([a,r])=>Math.abs(a-c)<r+half+2));
        if(x===undefined)continue;
        if(t%60===0)selectedHours.add(t);
        parts.push(word(x,top-10,label,12,'middle',heavy?600:400,'vf-slot-time'));placed.push([x,half]);
      }
      const rule=y=>'<path d="M0 '+y+' H'+w+'" stroke="var(--border)"/>';
      let y=top;parts.push(rule(y));
      for(const lane of lanes){
        const name=shorter(lane.name,left-7,fs);
        if(String(lane.name)!==name)details.push(name+' · '+lane.name);
        parts.push(word(1,y+lane.layers*band/2+4,name,fs,'start',600));
        for(const {a,b,label,layer} of lane.events){
          const width=X(b)-X(a),center=(X(b)+X(a))/2,mid=y+band*(layer+.5),ink=esc(lane.color);
          const rangeText=range(a,b),narrow=measure(rangeText,11)>width-6;
          const description=[lane.name,label,dated(a,b),(b-a)+tr(' 分鐘',' 分钟',' min')].filter(Boolean).join(' · ');
          parts.push('<g class="vf-booked" data-start="'+a+'" data-end="'+b+'" data-lane="'+layer+'"><title>'+esc(description)+'</title>');
          parts.push(rect(X(a)+.5,mid-band/2+3,Math.max(width-1,.75),band-6,'fill="'+ink+'" opacity=".14" rx="3"'));
          parts.push(rect(X(a),mid-band/2+3,Math.min(width,2.2),band-6,'fill="'+ink+'"'));
          if(together)for(const [u,v] of overlap){
            const l=Math.max(a,u),r=Math.min(b,v);
            if(l<r)parts.push(rect(X(l),mid-band/2+3,X(r)-X(l),band-6,'fill="'+tone(1)+'" opacity=".16"'));
          }
          if(coverage&&!label&&narrow){
            if(measure(fmt(a),11)<width-4){
              parts.push(word(center,mid-2,fmt(a),11));
              parts.push(word(center,mid+11,fmt(b),11));
            }
          }else if(measure(label,fs)+6<=width&&(!narrow||measure(fmt(a),11)<width-4)){
            if(label)parts.push(word(center,mid-(narrow?10:3),label,fs,'middle',600));
            if(narrow){
              parts.push(word(center,mid+(label?5:-2),fmt(a),11));
              parts.push(word(center,mid+(label?18:11),fmt(b),11));
            }else parts.push(word(center,mid+(label?15:4),rangeText,11));
          }else{
            const id=String(details.length+1);
            if(width>measure(id,12)+2)parts.push(word(center,mid+4,id,12));
            details.push(id+' · '+lane.name+'  '+rangeText+'  '+label);
          }
          parts.push('</g>');
        }
        y+=lane.layers*band;parts.push(rule(y));
      }
      const map=svg(w,bot+2,parts.join(''),all.map(e=>e.row+' '+range(e.a,e.b)+' '+e.label).join(', '));
      view.replaceChildren(map);
      legend.replaceChildren(...details.map(d=>$('span','',d)));
      legend.hidden=!details.length;
    });
    return {root,gaps,coverage,overlap:together?overlap:[],dispose};
  }
  slots.serial=0;
  // end slots

  // v-next: seating
  function seating(cfg,host){
    const {rows,aisles=[],summary=false}=cfg;
    if(!Array.isArray(rows)||!rows.length||rows.some(r=>!Array.isArray(r)||!r.length))
      throw Error('seating: rows is a matrix of names with null for an empty seat');
    const cols=Math.max(...rows.map(r=>r.length));
    if(!Array.isArray(aisles)||aisles.some(k=>!Number.isInteger(k)||k<1||k>=cols)||new Set(aisles).size!==aisles.length)
      throw Error('seating: aisles are after a numbered column, starting at 1');
    const {out,root}=frame(cfg,host);
    const board=$('div','vf-seat-plan'),front=$('div','vf-seat-front'),area=$('div','vf-scroll'),grid=$('div','vf-seat-grid');
    const vacant=cfg.empty||tr('空位','空位','Empty'),aisle=cfg.aisleLabel??tr('走道','走道','Aisle');
    if(cfg.front!==false)front.append($('strong','',cfg.front??tr('前方','前方','Front')));
    const columns=[],order=[];
    for(let c=0;c<cols;c++){
      order.push(columns.length+1);columns.push('minmax(48px,1fr)');
      if(aisles.includes(c+1)){
        columns.push('clamp(34px,8.5%,62px)');
        const space=$('div','vf-aisle');
        space.style.gridColumn=columns.length;space.style.gridRow='1 / '+(rows.length+1);
        if(aisle)space.append($('span','',aisle));
        grid.append(space);
      }
    }
    grid.style.gridTemplateColumns=columns.join(' ');
    grid.style.gridTemplateRows='repeat('+rows.length+', auto)';
    grid.style.minWidth=(cols*48+aisles.length*34)+'px';
    let filled=0,empty=0;
    for(let row=0;row<rows.length;row++){
      const values=rows[row];
      for(let c=0;c<values.length;c++){
        const value=values[c];
        if(value===false)continue;
        if(value!==null&&typeof value!=='string'&&!finite(value))throw Error('seating: invalid seat label');
        const blank=value==null||String(value).trim()==='';
        if(blank)empty++;else filled++;
        const cell=$('div','vf-chair'+(blank?' is-empty':''));
        cell.style.gridColumn=order[c];cell.style.gridRow=row+1;
        cell.dataset.row=row+1;cell.dataset.col=c+1;cell.dataset.empty=blank;
        const who=blank?vacant:String(value);
        const graphic=svg(74,78,
          '<g stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" fill="none">'+
          (blank?'':'<path d="M37 14V3M32 8L37 3 42 8" stroke-width="1.8"/>')+
          '<rect x="10" y="23" width="54" height="45" rx="10" fill="currentColor" fill-opacity=".055" stroke-opacity=".53" '+(blank?'stroke-dasharray="4 3"':'')+'/>'+
          '<path d="M9 35V56Q9 68 22 68H52Q65 68 65 56V35" stroke-width="4.8" stroke-opacity=".53"/>'+
          '<rect x="15" y="63" width="44" height="8" rx="4" fill="var(--background)" stroke-width="1.5"/>'+
          (blank?'':'<path d="M17 47Q18 40 26 39L48 39Q56 40 57 47L53 55Q37 61 21 55Z" fill="currentColor" fill-opacity=".25" stroke-opacity=".7"/>'+
            '<circle cx="37" cy="35" r="12.5" fill="currentColor" stroke="var(--background)" stroke-width="2"/>')+'</g>',who);
        graphic.setAttribute('aria-hidden','true');
        cell.append(graphic,$('span','vf-seat-name',who));
        cell.setAttribute('aria-label',tr('第'+(row+1)+'排第'+(c+1)+'席','第'+(row+1)+'排第'+(c+1)+'席','Row '+(row+1)+', seat '+(c+1))+' · '+who);
        grid.append(cell);
      }
    }
    if(!(empty+filled))throw Error('seating: include at least one seat');
    board.style.maxWidth=(cols*138+aisles.length*62)+'px';
    if(front.firstChild)board.append(front);
    area.append(grid);board.append(area);
    if(summary)board.append($('div','vf-seat-count',tr(filled+' 人就座 · '+empty+' 個空位',filled+' 人就座 · '+empty+' 个空位',filled+' seated · '+empty+' empty')));
    out.append(board);
    return {root,filled,empty};
  }
  // end seating

  // v-next: rates
  function rates(cfg,host){
    const {data,latest,row,col,pass,ratio,threshold,digits=1}=cfg;
    if(!Array.isArray(data)||!row||!col||!(typeof pass==='function'||ratio))
      throw Error('rates: supply data, row, col and a pass function or ratio');
    if(!Number.isInteger(digits)||digits<0||digits>8||threshold!=null&&!finite(threshold))
      throw Error('rates: invalid decimal places or threshold');
    function field(r,key){
      if(typeof key==='function')return key(r);
      if(!Object.hasOwn(r,key))throw Error('rates: no such field '+key);
      return r[key];
    }
    let selected=data;
    if(latest){
      if(!Array.isArray(latest)||latest.length!==2)throw Error('rates: latest needs an id and an ordering field');
      const versions=new Map();
      for(const r of data){
        const key=field(r,latest[0]),t=field(r,latest[1]);
        if(key==null||t==null||!String(key).trim()||!String(t).trim())throw Error('rates: empty id or ordering field');
        const prev=versions.get(key);
        if(!prev||t>prev.t)versions.set(key,{r,t,conflict:false});
        else if(t===prev.t&&JSON.stringify(r)!==JSON.stringify(prev.r))prev.conflict=true;
      }
      if([...versions.values()].some(v=>v.conflict))throw Error('rates: tied latest versions disagree');
      selected=Array.from(versions.values(),v=>v.r);
    }
    if(cfg.filter)selected=selected.filter(cfg.filter);
    const keys=selected.map(r=>[String(field(r,row)),String(field(r,col)),r]);
    const names=(labels,k)=>labels?.map(String)??[...new Set(keys.map(pair=>pair[k]))];
    const rows=names(cfg.rows,0),cols=names(cfg.cols,1);
    if(!rows.length||!cols.length||rows.some(x=>!x)||cols.some(x=>!x)||new Set(rows).size!==rows.length||new Set(cols).size!==cols.length)
      throw Error('rates: provide unique, non-empty row and column labels');
    const total=cfg.total!==false;
    const namesCol=cols.concat(total?[typeof cfg.total==='string'?cfg.total:tr('合計','合计','Total')]:[]);
    const matrix=rows.map(()=>namesCol.map(()=>[0,0])),present=new Set();
    const ix=new Map(rows.map((k,i)=>[k,i])),jx=new Map(cols.map((k,i)=>[k,i]));
    for(const [k,h,r] of keys){
      if(!ix.has(k)||!jx.has(h))continue;
      let parts;
      if(ratio){
        parts=typeof ratio==='function'?ratio(r):ratio.map(c=>field(r,c));
        if(parts==null)continue;
        if(!Array.isArray(parts)||parts.length!==2||parts.some(x=>x==null||String(x).trim()===''))throw Error('rates: need numerator and denominator together');
      }else{
        const success=pass(r);
        if(![true,false,0,1].includes(success))throw Error('rates: pass must return true or false');
        parts=[Number(success),1];
      }
      const [a,b]=parts.map(Number);
      if(!finite(a)||!finite(b)||a<0||b<0||a>b)throw Error('rates: expected 0 <= numerator <= denominator');
      const line=matrix[ix.get(k)];
      for(const cell of total?[line[jx.get(h)],line.at(-1)]:[line[jx.get(h)]]){present.add(cell);cell[0]+=a;cell[1]+=b}
    }
    const {root,out}=frame(cfg,host),wrap=$('div','vf-scroll'),table=$('table','vf-rates-table');
    const percent=new Intl.NumberFormat(document.documentElement.lang||undefined,{style:'percent',minimumFractionDigits:digits,maximumFractionDigits:digits});
    const below=typeof cfg.warning==='string'?cfg.warning:tr('低於','低于','Below ');
    if(threshold!=null)out.append($('div','vf-rates-key','▼ '+below+num(threshold)+'%'));
    const head=table.createTHead().insertRow(),body=table.createTBody();
    for(const label of [cfg.corner??'',...namesCol]){
      const th=$('th','',label);th.scope='col';head.append(th);
    }
    rows.forEach((name,i)=>{
      const line=body.insertRow(),th=$('th','',name);th.scope='row';line.append(th);
      matrix[i].forEach(([a,b],j)=>{
        const cell=line.insertCell(),low=!!b&&threshold!=null&&a*100<threshold*b;
        cell.dataset.a=a;cell.dataset.b=b;cell.dataset.low=low;
        if(total&&j===cols.length)cell.className='vf-rate-total';
        if(!b){
          if(present.has(matrix[i][j])){
            cell.append($('span','vf-rate-none',tr('未定義','未定义','Undefined')),$('br'),$('span','', '0/0'));
          }else cell.append($('span','vf-rate-none',cfg.empty??noData));
          return;
        }
        const bar=$('div','vf-rate-bar'),piece=$('i');
        piece.style.width=(a/b*100)+'%';bar.setAttribute('aria-hidden','true');bar.append(piece);
        const value=$('strong','',percent.format(a/b));
        if(low)value.prepend($('span','vf-low','▼'));
        const fraction=$('span','',num(a,6)+'/'+num(b,6));
        cell.append(value,fraction,bar);
      });
    });
    table.style.minWidth=(46+namesCol.length*(digits>2?75:58))+'px';
    table.setAttribute('aria-label',cfg.title??tr('分組比率','分组比率','Rates'));
    wrap.append(table);out.append(wrap);
    return {root,matrix};
  }
  // end rates

  // v-next: border
  // A rectangular parcel with inset strips. Dimensions are always physical quantities.
  function border(cfg,host){
    const [width,height]=cfg.size||[cfg.width,cfg.height];
    const raw=cfg.edges??cfg.margin??0,unit=String(cfg.unit??'');
    const sides=finite(raw)?Array(4).fill(raw):Array.isArray(raw)?raw:
      [raw.north??raw.top??0,raw.east??raw.right??0,raw.south??raw.bottom??0,raw.west??raw.left??0];
    if(sides.length!==4)throw Error('border: give top, right, bottom, left');
    const keys=['top','right','bottom','left'];
    const labels=cfg.labels??[tr('上','上','Top'),tr('右','右','Right'),tr('下','下','Bottom'),tr('左','左','Left')];
    const controls={},maximum=sides.map((spec,i)=>{
      if(!Array.isArray(spec))return spec;
      const [min,max,initial=min,step=1]=spec;
      if(![min,max,initial,step].every(finite)||min<0||max<=min||step<=0||initial<min||initial>max||
        [initial,max].some(v=>Math.abs((v-min)/step-Math.round((v-min)/step))>1e-6))
        throw Error('border: a variable edge needs [minimum, maximum, initial, step] on a valid grid');
      controls[keys[i]]=[labels[i],min,max,initial,step,unit?' '+unit.trim():''];
      return max;
    });
    const [n,e,s,w]=maximum;
    if(![width,height].every(t=>finite(t)&&t>0)||![n,e,s,w].every(t=>finite(t)&&t>=0)||
      w+e>=width||n+s>=height||!finite(width*height))
      throw Error('border: size [width,height], nonnegative edges [top,right,bottom,left] and positive interior required');

    const digits=cfg.digits??5;
    const areaUnit=String(cfg.areaUnit??(unit?(/[\u3400-\u9fff]/.test(unit)?' 平方'+unit.trim():unit.trim()+'²'):''));
    const dim=x=>num(x,digits)+(unit?' '+unit.trim():'');
    const lengths=new Map([
      ['mm',.001],['毫米',.001],['公釐',.001],['cm',.01],['公分',.01],['厘米',.01],
      ['dm',.1],['分米',.1],['m',1],['公尺',1],['米',1],['km',1000],['公里',1000],['千米',1000],
      ['in',.0254],['inch',.0254],['ft',.3048],['foot',.3048],['yd',.9144]
    ]);
    const target=areaUnit.trim().replace(/^(平方|sq\.?\s*|square\s+)/i,'').replace(/(?:\^?2|²)$/,'');
    const from=lengths.get(unit.trim()),to=lengths.get(target);
    const factor=cfg.areaFactor??(from&&to?(from/to)**2:1);
    if(!finite(factor)||factor<=0)throw Error('border: areaFactor must be positive');
    const square=x=>num(x*factor,digits)+(areaUnit?' '+areaUnit.trim():'');
    const outer=cfg.outer??tr('邊帶','边带','Border'),inner=cfg.inner??tr('內部','内部','Interior');
    let area,edge,corner;
    const instance=scene({...cfg,controls,draw(state,ui){
      const [n,e,s,w]=sides.map((spec,i)=>Array.isArray(spec)?state[keys[i]]:spec);
      const h=height-n-s,b=width-w-e;
      area=b*h;edge=width*height-area;corner=(n+s)*(w+e);
      const v=ui.width;
      const colors=cfg.colors||[tone(1),tone(0)];
      const stats=values([[outer,square(edge),1,colors[0]],[inner,square(area),0,colors[1]]]);
      const holder=$('div','vf-parcel');ui.add(stats,holder);
      const adjustable=Object.keys(controls).length>0;
      if(cfg.dimensions??adjustable)ui.add($('div','vf-parcel-extra',inner+' · '+dim(b)+' × '+dim(h)));
      const foot=$('div','vf-parcel-key');
      if(corner>0)foot.append($('span','vf-parcel-hatch',tr('交會處只計一次','交会处只计一次','Corners counted once')+' · '+square(corner)));
      ui.add(foot);
      const compass=cfg.north??!adjustable,small=v<475,fs=small?12:14;
      const left=small?42:52,top=small?49:56;
      const scale=Math.min((v-2*left)/width,(Math.min(480,v*.93))/height);
      const x0=(v-width*scale)/2,y0=top,x1=x0+width*scale,y1=y0+height*scale;
      const l=x0+w*scale,r=x1-e*scale,t=y0+n*scale,d=y1-s*scale;
      const ink='currentColor',light='var(--muted-foreground)';
      const rect=(x,y,W,H,extra)=>'<rect x="'+x+'" y="'+y+'" width="'+W+'" height="'+H+'" '+extra+'/>';
      const line=(x,y,a,b,clr=light)=>'<path d="M'+x+' '+y+' L'+a+' '+b+'" fill="none" stroke="'+clr+'" stroke-width="1"/>';
      const words=(x,y,str,font=fs,rotated=false,weight=500)=>'<text text-anchor="middle" font-size="'+font+'" font-weight="'+weight+'" transform="translate('+x+' '+y+')'+(rotated?' rotate(-90)':'')+'" y="'+font*.35+'">'+esc(str)+'</text>';
      const path='M'+x0+' '+y0+'H'+x1+'V'+y1+'H'+x0+'Z M'+l+' '+t+'H'+r+'V'+d+'H'+l+'Z';
      const pattern='parcel-'+border.sequence++;
      let marks='<defs><pattern id="'+pattern+'" width="6" height="6" patternUnits="userSpaceOnUse"><path d="M-1 5l2 2M0 0l6 6M5 -1l2 2" stroke="'+esc(colors[0])+'" stroke-width="1.4"/></pattern></defs>';
      marks+='<path class="vf-perimeter" d="'+path+'" fill-rule="evenodd" fill="'+esc(colors[0])+'" opacity=".22"/>';
      marks+=rect(l,t,r-l,d-t,'class="vf-interior" fill="'+esc(colors[1])+'" fill-opacity=".12" stroke="'+light+'" stroke-width="1"');
      for(const [x,X] of [[x0,l],[r,x1]])for(const [y,Y] of [[y0,t],[d,y1]])
        if(x<X&&y<Y)marks+=rect(x,y,X-x,Y-y,'class="vf-crossing" fill="url(#'+pattern+')"');
      marks+=rect(x0,y0,x1-x0,y1-y0,'class="vf-outer" fill="none" stroke="currentColor" stroke-width="1.6"');
      if(r-l>measure(inner,fs)+12&&d-t>fs+8)marks+=words((l+r)/2,(t+d)/2,inner,fs,false,600);
      const sideBoxes=[[l,y0,r,t,false],[r,t,x1,d,true],[l,d,r,y1,false],[x0,t,l,d,true]]
        .sort((a,b)=>(b[2]-b[0])*(b[3]-b[1])-(a[2]-a[0])*(a[3]-a[1]));
      for(const [a,c,A,C,rotate] of sideBoxes)if((rotate?C-c:A-a)>measure(outer,fs)+10&&(rotate?A-a:C-c)>fs+6){
        marks+=words((a+A)/2,(c+C)/2,outer,fs,rotate,600);break;
      }
      const extras=[];
      function dimLine(p,q,pos,sign,vertical,what,name){
        if(!what)return;
        const segment=(a,c,b,d)=>vertical?line(c,a,d,b):line(a,c,b,d);
        marks+=segment(p,pos,q,pos)+segment(p,pos-4,p,pos+4)+segment(q,pos-4,q,pos+4);
        const str=dim(what),sz=measure(str,fs)+8<=q-p?fs:11;
        const spill=measure(str,sz)+5-(q-p);
        // End segments can use some of the clear outside margin without intruding on other dimensions.
        const offset=p===(vertical?y0:x0)?-1:q===(vertical?y1:x1)?1:0;
        if(spill>0&&spill<=15&&offset&&!(vertical&&offset<0&&compass)){
          const at=(p+q+offset*spill)/2;
          marks+=vertical?words(pos+sign*14,at,str,sz,true):words(at,pos+sign*14,str,sz);
          return;
        }
        if(spill>0){
          if(name&&measure(num(what,digits),11)+4<=q-p&&unit){
            const v=num(what,digits);marks+=vertical?words(pos+sign*14,(p+q)/2,v,11,true):words((p+q)/2,pos+sign*14,v,11);
          }else extras.push(name+' '+str);
          return;
        }
        marks+=vertical?words(pos+sign*15,(p+q)/2,str,sz,true):words((p+q)/2,pos+sign*15,str,sz);
      }
      dimLine(x0,x1,y0-10,-1,false,width,tr('全寬','全宽','Width'));
      dimLine(y0,y1,x0-10,-1,true,height,tr('全高','全高','Height'));
      if(w||e){
        dimLine(x0,l,y1+10,1,false,w,tr('左','左','Left'));
        dimLine(l,r,y1+10,1,false,b,inner);
        dimLine(r,x1,y1+10,1,false,e,tr('右','右','Right'));
      }
      if(n||s){
        dimLine(y0,t,x1+10,1,true,n,tr('上','上','Top'));
        dimLine(t,d,x1+10,1,true,h,inner);
        dimLine(d,y1,x1+10,1,true,s,tr('下','下','Bottom'));
      }
      if(compass){
        const x=v-16;
        marks+='<path d="M'+x+' 4 l7 19 -7 -5 -7 5Z" fill="currentColor"/>'+words(x,33,tr('北','北','N'),12,false,600);
      }
      const desc=[dim(width)+' × '+dim(height),outer+' '+square(edge),inner+' '+square(area),tr('上右下左','上右下左','Top right bottom left')+' '+[n,e,s,w].map(dim).join(', ')].join(' · ');
      const graphic=svg(v,Math.ceil(y1+(w||e?44:16)),marks,desc);
      graphic.dataset.scale=scale;
      holder.replaceChildren(graphic);
      if(extras.length)holder.append($('div','vf-parcel-extra',extras.join(' · ')));
    }},host);
    return {...instance,get area(){return area},get edge(){return edge},get corner(){return corner}};
  }
  border.sequence=0;
  // end border

  // v-next: stacked
  // Absolute composition. Preserve true heights even when the label has to move below the axis.
  function stacked(cfg,host){
    const {labels,series,unit='',digits=2}=cfg;
    if(!labels?.length||!series?.length||series.length>6||series.some(s=>!s.name||s.data?.length!==labels.length||
      s.data.some(x=>!finite(x)||x<0)||(s.unit!=null&&s.unit!==unit)))throw Error('stacked: use 1–6 named series of nonnegative numbers sharing one unit, one value per label');
    const fmt=v=>num(v,digits),total=labels.map((_,i)=>series.reduce((sum,s)=>sum+s.data[i],0));
    const high=Math.max(...total)||1,ticks=scaleMarks(0,high);
    const desc=labels.map((s,i)=>s+' · '+series.map(a=>a.name+' '+fmt(a.data[i])).join(', ')+' = '+fmt(total[i])+unit);
    return scene({...cfg,draw(_,ui){
      const pad=Math.ceil(Math.max(23,...ticks.map(v=>measure(fmt(v),12)+10)));
      const minSlot=Math.max(50,...total.map(v=>measure(fmt(v),16)*1.2+15));
      const W=Math.max(ui.width,pad+labels.length*minSlot+2);
      const thin=ui.width<500,slot=(W-pad-2)/labels.length,bw=Math.min(105,slot*.68);
      const ph=thin?224:302,base=ph+34,Y=v=>base-v/high*ph;
      const box=$('div','vf-scroll vf-stacked'),key=keyFor(series);
      if(unit)key.append($('span','vf-unit',unit));
      let markup='',under=false;
      for(const v of ticks)markup+=text(pad-7,Y(v)+4,fmt(v),'end','vf-axis')+
        '<path class="vf-guide" d="M'+pad+' '+Y(v)+'H'+W+'" '+(v?'stroke-dasharray="3 4"':'')+'/>';
      labels.forEach((label,i)=>{
        const x=pad+slot*(i+.5),t=total[i];
        let sum=0,fallback=0;
        markup+='<g class="vf-column"><title>'+esc(desc[i])+'</title>';
        series.forEach((s,j)=>{
          const v=s.data[i],height=ph*v/high,fill=esc(s.color||tone(j)),val=fmt(v);
          sum+=v;
          const y=Y(sum);
          markup+='<rect x="'+(x-bw/2)+'" y="'+y+'" width="'+bw+'" height="'+height+'" fill="'+fill+'" />';
          if(height>=19&&measure(val,14)*1.1<bw-4){
            markup+='<text class="vf-part" x="'+x+'" y="'+(y+height/2+4.5)+'" text-anchor="middle" fill="var(--background)" style="fill:contrast-color('+fill+')">'+esc(val)+'</text>';
          }else{
            const yy=base+42+fallback++*19;
            markup+='<rect x="'+(x-measure(val,13)/2-9)+'" y="'+(yy-8)+'" width="7" height="7" fill="'+fill+'"/>'+text(x+4,yy,val,'middle','vf-small-part');
          }
        });
        under=Math.max(under,fallback);
        markup+=text(x,Y(t)-10,fmt(t),'middle','vf-sum')+
          '<text class="vf-category" x="'+x+'" y="'+(base+21)+'" text-anchor="middle"><title>'+esc(label)+'</title>'+esc(shorter(String(label),slot-7,14))+'</text></g>';
      });
      const plot=svg(W,base+32+under*19,markup,desc.join(' · '));
      if(W>ui.width){box.tabIndex=0;box.setAttribute('role','region');box.setAttribute('aria-label',cfg.title||tr('堆疊柱圖','堆叠柱图','Stacked columns'));plot.style.minWidth=W+'px'}
      box.append(plot);ui.add(key,box);
    }},host);
  }
  // end stacked

  // v-next: draws
  // A two-stage tree. Keep conditional fractions in the original units and reduce only joint probabilities.
  function draws(cfg,host){
    const rows=Array.isArray(cfg.counts)?cfg.counts:Object.entries(cfg.counts||{});
    const n=rows.length,keys=rows.map(r=>String(r[0])),total=rows.reduce((s,r)=>s+r[1],0);
    if(n<2||n>5||new Set(keys).size!=n||rows.some(r=>!r[0]||!Number.isSafeInteger(r[1])||r[1]<1)||!Number.isSafeInteger(total*total))
      throw Error('draws: need 2–5 distinct names with positive integer counts');
    const event=cfg.event??'different',pairs=Array.isArray(event)?event:null;
    if(pairs?pairs.some(r=>r.length!==2||!keys.includes(r[0])||!keys.includes(r[1])):!['same','different','all'].includes(event)&&typeof event!=='function')
      throw Error('draws: use same, different, all or ordered pairs of names');
    const match=(a,b)=>pairs?pairs.some(([i,j])=>a===i&&b===j):typeof event==='function'?event(a,b):event==='all'||(a===b)===(event==='same');
    const gcd=(a,b)=>b?gcd(b,a%b):a,ratio=(a,b)=>a+'/'+b;
    const reduced=(a,b)=>{const g=gcd(a,b);return b===g?String(a/g):ratio(a/g,b/g)};
    const modes=[tr('放回','放回','With replacement'),tr('不放回','不放回','Without replacement')];
    const caption=cfg.label??(event==='different'?tr('不同類','不同类','Different'):event==='same'?tr('同類','同类','Same'):tr('所選路徑','所选路径','Selected paths'));
    const controls=cfg.static?{}:{mode:[tr('抽樣','抽样','Sampling'),modes,Number(cfg.replace===false)]};
    const scored=keys.map(a=>keys.map(b=>!!match(a,b)));
    const rates=[0,1].map(k=>{
      let count=0;
      rows.forEach((a,i)=>rows.forEach((b,j)=>{
        if(scored[i][j])count+=a[1]*(b[1]-k*(i===j));
      }));
      const den=total*(total-k);
      return {count,den,value:count/den,ratio:reduced(count,den),pct:num(count/den*100,cfg.digits??2)+'%'};
    });
    return scene({...cfg,controls,draw({mode=Number(cfg.replace===false)},ui){
      const den=total*(total-mode),sum=tr('合計','合计','Total'),hits=[],alt=[modes[mode]],counts=keys.map((s,i)=>s+' × '+rows[i][1]);
      const tree=rows.map(([a,m],i)=>rows.map(([b,k],j)=>{
        const left=k-mode*Number(i===j),p=m*left,yes=scored[i][j],possible=left>0;
        if(yes)hits.push(p);
        const cond=ratio(left,total-mode),value=reduced(p,den);
        const desc=a+' '+ratio(m,total)+' → '+b+' '+cond+' = '+value;
        alt.push((!possible?tr('不可能','不可能','Impossible')+' · ':yes?'✓ ':'')+desc);
        return {yes,possible,cond,value,desc};
      }));
      const part=hits.reduce((a,v)=>a+v,0),pct=num(part/den*100,cfg.digits??2)+'%';
      const score=reduced(part,den)+' = '+pct;
      const header=$('div','vf-pr-head');
      const outcome=$('strong','',score);outcome.setAttribute('aria-live','polite');
      header.append($('span','',caption+' · '+sum),outcome);
      if(!cfg.static&&cfg.compare!==false){
        const row=$('div','vf-pr-compare'),other=rates[1-mode],gap=Math.abs(rates[1].value-rates[0].value)*100;
        row.append($('span','',modes[1-mode]+' · '+other.ratio+' = '+other.pct));
        const lead=rates[0].value>rates[1].value?0:1;
        row.append($('span','',gap<1e-10?tr('相同','相同','Equal'):modes[lead]+tr('高 ','高 ',' +')+num(gap,cfg.digits??2)+tr(' 個百分點',' 个百分点',' pp')));
        header.append(row);
      }
      ui.add(header);
      const box=$('div','vf-scroll'),numW=Math.ceil(measure(total+'/'+total,14)*1.12+14);
      const end=Math.max(68,(!zh&&mode&&rows.some(a=>a[1]===1))?84:0,...tree.flat().map(r=>Math.ceil(measure(r.value,14)*1.13+33)));
      const card=Math.max(59,numW,Math.min(118,Math.max(...keys.map(s=>Math.ceil(measure(s,14)+18)))));
      const W=Math.max(ui.width,2*card+end+89),space=W-end-2*card;
      const x1=card/2+space*.34,x2=card*1.5+space*.81,x3=W-end/2;
      const dh=n<=2?70:56,gap=n<=2?16:10,h=n*n*dh+(n-1)*gap+33;
      const center=i=>31+i*(n*dh+gap)+n*dh/2;
      const heading=(x,t)=>text(x,16,t,'middle','vf-axis');
      let s=heading(x1,tr('第一抽','第一抽','First draw'))+heading(x2,tr('第二抽','第二抽','Next draw'))+heading(x3,tr('路徑機率','路径概率','Joint'));
      const branch=(x,y,u,v,on)=>{
        const mid=(x+u)/2;
        return '<path d="M'+x+' '+y+' C'+mid+' '+y+' '+mid+' '+v+' '+u+' '+v+'" fill="none" stroke="'+(on?tone(0):'var(--muted-foreground)')+'" stroke-width="'+(on?2.1:1.3)+'" '+(on?'':'stroke-dasharray="3 3" opacity=".74"')+'/>';
      };
      const node=(x,y,i,val,on)=>{
        const color=esc(rows[i][2]||tone(i));
        return '<g class="vf-draw-step"><title>'+esc(keys[i]+' '+val)+'</title>'+
          '<rect x="'+(x-card/2)+'" y="'+(y-22)+'" width="'+card+'" height="44" rx="6" fill="var(--background)" stroke="'+(on?tone(0):'var(--border)')+'"/>'+
          '<rect x="'+(x-card/2+3)+'" y="'+(y-17)+'" width="3" height="34" rx="1.5" fill="'+color+'"/>'+
          text(x+2,y-4,shorter(keys[i],card-15,13.5),'middle','vf-draw-name')+text(x+2,y+13,val,'middle','vf-draw-val')+'</g>';
      };
      const mid=(center(0)+center(n-1))/2;
      tree.forEach((group,i)=>{
        const a=center(i),any=group.some(r=>r.yes&&r.possible);
        s+=branch(7,mid,x1-card/2,a,any)+node(x1,a,i,ratio(rows[i][1],total),any);
        group.forEach(({cond,value,desc,yes:hit,possible},j)=>{
          const y=a+(j-(n-1)/2)*dh,yes=hit&&possible;
          const blocked=tr('不可能','不可能','Impossible');
          s+='<g class="vf-draw-leaf" data-hit="'+hit+'" data-possible="'+possible+'"><title>'+esc(desc+(possible?'':' · '+blocked))+'</title>'+
            branch(x1+card/2,a,x2-card/2,y,yes)+node(x2,y,j,cond,yes)+branch(x2+card/2,y,W-end+1,y,yes);
          if(yes)s+='<rect x="'+(W-end+1)+'" y="'+(y-16)+'" width="'+(end-2)+'" height="32" fill="'+tone(0)+'" rx="6" fill-opacity=".12"/>';
          s+=text(x3,y+(possible?5:-2),(yes?'✓ ':'')+value,'middle','vf-draw-res');
          if(!possible)s+=text(x3,y+14,blocked,'middle','vf-draw-zero');
          s+='</g>';
        });
      });
      s+='<circle cx="7" cy="'+mid+'" r="5" fill="'+tone(0)+'"/>';
      const el=svg(W,h,s,alt.concat([caption+' '+score]).join(' · '));
      if(ui.width<W){box.tabIndex=0;el.style.minWidth=W+'px'}
      box.append(el);ui.add(box);
      const foot=$('div','vf-pr-foot');
      foot.append($('span','',counts.join('  ·  ')));
      if(hits.length>1&&hits.length<=8)foot.append($('span','',hits.map(p=>reduced(p,den)).join(' + ')+' = '+reduced(part,den)));
      ui.add(foot);
    }},host);
  }
  // end draws

  // v-next: compare
  // Numeric cursor over a pair of sampled curves, with a shared axis and signed winning margin.
  function compare(cfg,host){
    const [lo,hi,step=1]=cfg.range||[],steps=Math.round((hi-lo)/step);
    if(![lo,hi,step].every(finite)||step<=0||steps<1||steps>2500||Math.abs(steps*step-(hi-lo))>step*1e-7)
      throw Error('compare: range is [min,max,step] with 1–2500 equal steps');
    const xs=Array.from({length:steps+1},(_,i)=>+(lo+i*step).toPrecision(14));
    const series=(cfg.series||[]).map(s=>{
      if(Array.isArray(s)){
        const [name,fixed,per]=s;
        if(!finite(fixed)||!finite(per))throw Error('compare: use [name, fixed term, rate]');
        s={name,fn:x=>fixed+per*x};
      }
      const data=s.data??(s.fn?xs.map(x=>s.fn(x)):[]);
      if(!s.name||data.length!==xs.length||data.some(v=>!finite(v)))throw Error('compare: supply name and fn or one number per step');
      return {...s,data};
    });
    const lower=cfg.better==='lower';
    if(series.length<2||series.length>24||cfg.better!=null&&!['higher','lower'].includes(cfg.better))throw Error('compare: 2–24 series, better = higher or lower');
    if(cfg.focus!=null&&(!finite(cfg.focus)||cfg.focus<lo||cfg.focus>hi))throw Error('compare: focus must be inside the range');
    const delta=(a,b)=>Math.abs(a-b)<Number.EPSILON*8*Math.max(1,Math.abs(a),Math.abs(b))?0:a-b;
    if(series.length>2||cfg.layout==='totals'){
      const lowerLabel=tr('最低','最低','Lowest'),higherLabel=tr('最高','最高','Highest');
      const axis=cfg.axis||'x',label=cfg.xUnit??'';
      const controls={x:[axis,lo,hi,cfg.focus??lo,step,label]};
      const show=x=>cfg.format?cfg.format(x):(cfg.prefix||'')+num(x,cfg.digits??3)+(cfg.unit||'');
      return scene({...cfg,controls,draw({x},ui){
        const i=Math.round((x-lo)/step),ys=series.map(s=>s.data[i]);
        const best=lower?Math.min(...ys):Math.max(...ys),gaps=ys.map(v=>Math.abs(delta(v,best)));
        const tied=gaps.filter(v=>v===0).length>1;
        const win=cfg.bestLabel||(lower?lowerLabel:higherLabel);
        const tieLabel=cfg.tieLabel||(zh?tr('並列','并列','')+win:win+' · tie');
        const grid=$('dl','vf-totals');
        grid.setAttribute('aria-live','polite');
        const cols=Math.min(series.length,Math.max(series.length<=3?series.length:2,Math.floor(ui.width/134)));
        grid.style.gridTemplateColumns='repeat('+cols+',minmax(0,1fr))';
        const high=Math.max(...ys),canScale=high>0&&ys.every(y=>y>=0);
        series.forEach((s,j)=>{
          const name=$('dt','',s.name),card=$('div','vf-total'),body=$('dd');
          const price=$('strong','',show(ys[j])),gap=gaps[j];
          if(gap===0){card.dataset.winner='true';card.classList.add('vf-best')}
          const diff=gap===0?(tied?tieLabel:win):(lower?'+':'−')+show(gap);
          body.append(price,$('small','',diff));
          if(canScale&&cfg.bars!==false){
            const meter=$('span','vf-total-meter'),ink=$('span');
            meter.setAttribute('aria-hidden','true');ink.style.width=(ys[j]/high*100)+'%';
            meter.append(ink);body.append(meter);
          }
          card.append(name,body);grid.append(card);
        });
        ui.add(grid);
      }},host);
    }
    const differences=xs.map((_,i)=>delta(series[0].data[i],series[1].data[i]));
    const equal=xs.filter((_,i)=>!differences[i]);
    const runs=[],between=[];
    for(let j=0;j<xs.length;j++){
      if(differences[j]===0){
        if(runs.length&&runs.at(-1).end===j-1)runs.at(-1).end=j;
        else runs.push({start:j,end:j});
      }else if(j&&Math.sign(differences[j-1])*Math.sign(differences[j])===-1){
        // Intersection of the two drawn segments, never an additional slider stop.
        const f=differences[j-1]/(differences[j-1]-differences[j]);
        between.push([xs[j-1]+step*f,series[0].data[j-1]*(1-f)+series[0].data[j]*f]);
      }
    }
    const fmt=x=>cfg.format?cfg.format(x):(cfg.prefix||'')+num(x,cfg.digits??3)+(cfg.unit||'');
    const axis=cfg.axis||'x',label=cfg.xUnit||'',both=tr('相同','相同','Tie');
    const controls={x:[axis,lo,hi,cfg.focus??equal[0]??lo,step,label]};
    const ys=series.flatMap(s=>s.data),min=Math.min(...ys),max=Math.max(...ys),pad=(max-min||Math.abs(max)||1)*.09;
    const y=cfg.y??[min>=0?Math.max(0,min-pad):min-pad,max+pad];
    if(y[0]>min||y[1]<max)throw Error('compare: y must include all values');
    return scene({...cfg,controls,draw({x},ui){
      const i=Math.round((x-lo)/step),a=series[0].data[i],b=series[1].data[i],gap=delta(a,b);
      const which=(gap>0)===lower?1:0;
      const winner=series[which].name,adv=fmt(Math.abs(gap));
      const lead=cfg.margin||(lower?tr('少','少','less'):tr('多','多','more'));
      const answer=gap?(cfg.summary?cfg.summary(winner,Math.abs(gap),x):
        zh?winner+' '+lead+' '+adv:winner+' · '+adv+' '+lead):both;
      const rows=series.map((s,j)=>[s.name,fmt(s.data[i]),j,s.color,s.dash??j===1]);
      rows.push([cfg.differenceLabel||tr('比較','比较','Difference'),answer]);
      ui.stats(rows);
      const formatX=x=>num(x,Math.max(3,Math.min(10,2-Math.floor(Math.log10(step)))))+label;
      const show=cfg.intersections!==false;
      const hits=runs.length+between.length;
      if(show&&hits){
        const bar=$('div','vf-equal');
        if(runs.length){
          bar.append($('span','',tr('同值','同值','Equal at')));
          for(const {start,end} of runs.slice(0,5)){
            const range=formatX(xs[start])+(start===end?'':'–'+formatX(xs[end]));
            const btn=$('button','',range+(start===end?' · '+fmt(series[0].data[start]):''));
            btn.type='button';btn.onclick=()=>ui.set({x:xs[start]});
            btn.setAttribute('aria-pressed',String(start<=i&&i<=end));
            bar.append(btn);
          }
          if(runs.length>5)bar.append($('span','',tr('共 ','共 ','Total ')+runs.length+tr(' 段',' 段',' intervals')));
        }
        if(between.length){
          const word=tr('線段交點，非選項','线段交点，非选项','Between steps');
          const info=between.slice(0,4).map(([z,v])=>'≈ '+formatX(z)+' · '+fmt(v));
          if(between.length>4)info.push('…');
          bar.append($('span','vf-interpolated',word+'  '+info.join(' / ')));
        }
        ui.add(bar);
      }
      const tag=(j,v)=>gap?fmt(v):j?null:both+' · '+fmt(v);
      const curves=series.map((s,j)=>({name:s.name,color:s.color,dash:s.dash??j===1,dots:steps<=20,
        points:xs.map((v,k)=>[v,s.data[k],k===i?tag(j,s.data[k]):null])}));
      const el=ui.plot({series:curves,x:[lo,hi],y,xTicks:steps<=20?xs:undefined,cursor:'x',legend:false,
        pointText:true,avoidSeries:true,yFormat:fmt,xLabel:cfg.xLabel??'',yLabel:cfg.yLabel,height:ui.width<480?268:338,
        label:axis+' '+x+label+' · '+rows.map(r=>r[0]+' '+r[1]).join(' · ')});
      el.classList.add('vf-comparison');
      if(show&&hits<=8){
        const ring=(u,v,dashed)=>{
          const c=document.createElementNS(el.namespaceURI,'circle');
          c.setAttribute('cx',el.X(u));c.setAttribute('cy',el.Y(v));
          c.setAttribute('r','5.5');c.setAttribute('stroke','currentColor');
          c.setAttribute('stroke-width','1.5');c.setAttribute('fill','none');
          c.setAttribute('pointer-events','none');c.dataset.tie=dashed?'between':'exact';
          if(dashed)c.setAttribute('stroke-dasharray','3 2');
          el.insertBefore(c,el.querySelector('.vf-point-label'));
        };
        for(const {start,end} of runs)for(const j of new Set([start,end]))ring(xs[j],series[0].data[j],false);
        for(const [u,v] of between)ring(u,v,true);
      }
    }},host);
  }
  // end compare

  // Optional modules are inlined by render.py. No globals, fetches or script loader.
  const modules = [/* bundled modules */];
  const kit = {frame, $, tr, esc, tone, num, finite, observe, svg, text, measure, scaleMarks, values, signed, noData,
    shorter, dataTable, plot, keyFor, groups, fitTicks, scene, clockMinute, hm};
  const extras = Object.assign({}, ...modules.map(make => make(kit)));
  globalThis.Viz=Object.freeze({...extras,compare,draws,stacked,border,rates,seating,slots,projection,angles,route,share,folds,field,blend,walk,plane,lineage,breakdown,layers,threshold,matchups,ring,viewport,pivot,sets,gantt,pick,clock,graph,timeline,histogram,paired,bridge,form,waterfall,flame,stack,calendar,regions,flow,scatter,bars,steps,scene,line,lineMarker,sequence,matrix,plot,svg,tone,esc,num,signed,values});
})();
