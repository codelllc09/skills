// One real x domain. All panels retain their own units and a shared cursor.
function linkedFigures(kit) {
  "use strict";
  const {frame, $, tr, esc, tone, num, finite, observe, plot, measure, scaleMarks, values, signed, noData} = kit;
  function linked(cfg, host) {
    const panels=cfg.panels ?? cfg.series;
    const raw=cfg.dates ?? cfg.x ?? cfg.labels;
    if (!Array.isArray(raw) || raw.length<2 || !Array.isArray(panels) || !panels.length)
      throw Error('linked: provide dates, numeric x or labels and nonempty panels');
    const iso=v=>typeof v==='string' && /^\d{4}-\d\d-\d\d$/.test(v);
    const byDate=cfg.dates!=null || raw.every(iso);
    const numbered=raw.every(finite);
    if (!byDate && !numbered && (cfg.x!=null || !raw.every(v=>typeof v==='string' && v.trim())))
      throw Error('linked: x must be numeric, categorical strings go in labels');
    const x=raw.map((v,i)=>{
      if (!byDate) return numbered?v:i;
      const t=Date.parse(v+'T00:00:00Z');
      if (!iso(v) || !finite(t) || new Date(t).toISOString().slice(0,10)!==v)
        throw Error('linked: use real YYYY-MM-DD dates');
      return t/86400000;
    });
    if (!finite(x.at(-1)-x[0]) || x.some((v,i)=>i && v<=x[i-1]))
      throw Error('linked: sort by x, combine repeated positions into one');
    const display=cfg.labels ?? raw;
    if (!Array.isArray(display)||display.length!==x.length)throw Error('linked: one label per position');
    const formatX=i=>String(display[i])+(cfg.xUnit??'');
    const modes=['previous','first','none'];
    const comparison=cfg.compare ?? 'previous';
    if (!modes.includes(comparison))throw Error('linked: compare with previous, first or none');
    const limit=cfg.maxGap??Infinity;
    if(cfg.maxGap!=null&&(!finite(limit)||limit<=0||(!byDate&&!numbered)))throw Error('linked: maxGap needs numeric spacing and a positive limit');
    const split=x.map((v,i)=>i>0&&v-x[i-1]>limit+Math.max(Math.abs(v),Math.abs(x[i-1]),limit)*Number.EPSILON);
    function separated(points){
      if(limit===Infinity)return points;
      const result=[];
      points.forEach((pt,i)=>{if(split[i])result.push(null);result.push(pt)});
      return result;
    }
    const nearestMatch=(a,b)=>Math.abs(a-b)<=Number.EPSILON*8*Math.max(1,Math.abs(a),Math.abs(b));
    const n=x.length, last=n-1;
    let index=cfg.index??last;
    if (!Number.isInteger(index) || index<0 || index>last)throw Error('linked: invalid index');
    const {root,out,controls}=frame(cfg,host);
    const picker=$('select','form-select');
    const staticView=!!cfg.static;
    if (!staticView) {
      picker.dataset.vizProbe='choice';
      picker.setAttribute('aria-label',cfg.axis ?? tr('位置','位置','Position'));
      for (let i=0;i<n;i++) picker.add(new Option(formatX(i),i));
      picker.selectedIndex=index;
      picker.onchange=()=>select(picker.selectedIndex);
      controls.append(picker);
    }
    const list=$('div','vl-list');
    out.append(list);
    const prior=comparison==='first'?tr('較起點','较起点','vs first'):tr('較前一筆','较前一笔','vs previous');
    const active=$('span','vl-position',formatX(index));
    active.setAttribute('aria-live','polite');
    const charts=panels.map((p,k)=>{
      if (!p || !Array.isArray(p.data) || p.data.length!==n || p.data.some(v=>v!==null && !finite(v)) ||
          (p.target!=null && !finite(p.target))) throw Error('linked: one number or null per position');
      const arr=p.data.filter(finite);
      const block=$('section','vl-panel'), top=$('div','vl-head');
      const name=String(p.name??k+1), suffix=p.unit??'', digits=p.digits??cfg.digits??3;
      const heading=$('strong','vl-title',name), value=$('span','vl-value'), change=$('span','vl-change');
      const area=$('div','vl-plot'), color=p.color ?? tone(k%3);
      if (staticView && suffix) heading.append($('span','vl-unit',suffix));
      top.append(heading);
      if (p.target!=null) {
        const badge=$('span','vl-target',(p.targetName??tr('目標','目标','Target'))+' '+num(p.target,digits)+suffix);
        if(p.highlight){
          const dot=$('i','vl-indicator');dot.style.background=color===tone(1)?tone(0):tone(1);
          badge.prepend(dot);
        }
        top.append(badge);
      }
      if (!staticView) {
        top.append(value);
        if (comparison!=='none') top.append(change);
      }
      block.style.setProperty('--vl-color',color);
      block.append(top,area);list.append(block);
      const meta={p,name,arr,value,change,digits,suffix,block,area,color};
      if (!arr.length) {area.append($('span','vf-note',noData));return meta}
      let lo=Infinity,hi=-Infinity;
      for (const v of arr) {lo=Math.min(lo,v);hi=Math.max(hi,v)}
      if (p.target!=null) {lo=Math.min(lo,p.target);hi=Math.max(hi,p.target)}
      if (p.zero) {lo=Math.min(lo,0);hi=Math.max(hi,0)}
      if (p.y != null) {
        if (!Array.isArray(p.y) || p.y.length!==2 || !p.y.every(finite) ||
            p.y[0]>lo || p.y[1]<hi || p.y[0]>=p.y[1]) throw Error('linked: y bounds must contain all readings');
        [lo,hi]=p.y;
      } else if (lo===hi) { const pad=(Math.abs(lo)||1)*.05;lo-=pad;hi+=pad; }
      if (!finite(hi-lo) || hi<=lo) throw Error('linked: rescale the range');
      const marks=scaleMarks(lo,hi,4);
      const decimals=Math.max(digits,Math.min(12,Math.ceil(-Math.log10((hi-lo)/10))));
      const pts=x.map((v,i)=>{
        const pt=[v,p.data[i]];
        if ((split[i]||!finite(p.data[i-1])) && (split[i+1]||!finite(p.data[i+1]))) pt.isolated=true;
        return pt;
      });
      // Strict threshold runs stop at missing samples and explicit discontinuities.
      let matches=[],longest=[];
      if(p.highlight){
        if(!finite(p.target)||!['above','below'].includes(p.highlight))throw Error('linked: highlight needs a numeric target and above or below');
        const yes=v=>finite(v)&&(p.highlight==='above'?v>p.target:v<p.target);
        const spans=[];
        let start=-1;
        for(let i=0;i<=n;i++){
          if(start>=0 && (split[i]||!yes(p.data[i]))){
            const end=i-1;
            spans.push({start,end,length:x[end]-x[start]});
            start=-1;
          }
          if(yes(p.data[i])){if(start===-1)start=i;matches.push(pts[i])}
        }
        const categorical=!!cfg.categorical||(!numbered&&!byDate);
        const duration=s=>categorical?s.end-s.start+1:s.length;
        const max=spans.reduce((a,b)=>Math.max(a,duration(b)),0);
        longest=spans.filter(s=>nearestMatch(duration(s),max));
        const wrap=$('div','vl-summary');
        wrap.append($('span','vl-count',matches.length+' / '+arr.length+' '+tr('筆符合','条符合','matching')));
        if(longest.length){
          const tip=tr('最長','最长','Longest')+' · ';
          for(const span of longest.slice(0,3)){
            const {start:i,end:j}=span;
            const unit=categorical?tr(' 筆',' 条',' samples'):(cfg.durationUnit??(byDate?' d':''));
            const range=formatX(i)+(j===i?'':' – '+formatX(j));
            const label=tip+range+' · '+num(duration(span),6)+unit;
            const link=$(staticView?'span':'button','vl-jump',label);
            if(!staticView){link.type='button';link.onclick=()=>select(i)}
            wrap.append(link);
          }
          if(longest.length>3)wrap.append($('span','',tr('並列 ','并列 ','Tied ')+longest.length));
        }
        block.append(wrap);
      }
      return {...meta,lo,hi,marks,decimals,pts,matches,longest};
    });
    // A single shared base. Preserve the underlying observations and the cursor on mode changes.
    let overview=null, combined=false;
    if (cfg.indexed) {
      if (staticView || comparison!=='first' || charts.length>6) throw Error('indexed: use compare:first, 1–6 interactive panels');
      const area=$('div','vl-plot vl-combined');
      const title=tr('指數','指数','Index')+' · '+formatX(0)+' = 100';
      const caption=$('strong','vl-caption',title), toggle=$('button','btn vl-toggle');
      toggle.type='button';toggle.dataset.vizProbe='toggle';
      const labels=tr('各圖縱軸獨立','各图纵轴独立','Separate scales');
      const dashes=['','7 4','2 4','9 4 2 4','13 4','5 3 2 3 2 3'];
      const lines=charts.map((c,k)=>{
        const base=c.p.data[0];
        if (!finite(base) || base<=0) throw Error('indexed: first readings must be positive');
        c.color=c.p.color ?? tone(k);
        c.block.style.setProperty('--vl-color',c.color);
        c.ref=$('span','vl-ref');
        c.value.before(c.ref);
        c.ratios=c.pts.map(pt=>{
          const y=pt[1]===null?null:pt[1]/base*100;
          if(y!==null && !finite(y)) throw Error('indexed: invalid ratio');
          const out=[pt[0],y];out.isolated=pt.isolated;return out;
        });
        const swatch=document.createElementNS('http://www.w3.org/2000/svg','svg');
        swatch.setAttribute('viewBox','0 0 26 10');
        swatch.setAttribute('aria-hidden','true');
        swatch.setAttribute('class','vl-swatch');
        const trace=document.createElementNS(swatch.namespaceURI,'path');
        trace.setAttribute('d','M1 5H25');trace.setAttribute('stroke','currentColor');
        trace.setAttribute('stroke-width','2.5');trace.setAttribute('stroke-dasharray',dashes[k]||'none');
        swatch.append(trace);c.block.querySelector('.vl-title').prepend(swatch);
        return {name:c.name,points:separated(c.ratios),color:c.color,dots:n<12};
      });
      overview={area,lines,name:title,dashes};
      controls.append(toggle);
      list.before(caption,area);
      if(charts.length===2){
        const [a,b]=charts;
        let widest=-1,hits=[];
        for(let i=0;i<n;i++){
          const v=a.ratios[i][1],w=b.ratios[i][1];
          if(!finite(v)||!finite(w))continue;
          const gap=Math.abs(v-w);
          if(gap>widest&&!nearestMatch(gap,widest)){hits=[];widest=gap}
          if(nearestMatch(gap,widest))hits.push({i,lead:v>w?a:b});
        }
        if(widest>0 && hits.length){
          const {i,lead}=hits[0],by=tr('領先','领先','ahead by');
          const tie=hits.length===1?'':' · '+tr('並列 ','并列 ','Tied ')+hits.length;
          const text=tr('最大差距','最大差距','Widest gap')+' · '+formatX(i)+' · '+lead.name+' '+by+' '+num(widest,1)+tr(' 點',' 点',' index pts')+tie;
          const jump=$('button','vl-jump vl-gap',text);jump.type='button';
          jump.onclick=()=>select(i);area.after(jump);
          overview.jump=jump;
        }
      }
      const switchMode=()=>{
        combined=!combined;
        toggle.textContent=combined?tr('分圖看原值','分图看原值','Separate raw values'):tr('比較指數','比较指数','Compare trends');
        caption.textContent=combined?title:labels;
        area.hidden=!combined;
        if(overview.jump)overview.jump.hidden=!combined;
        list.classList.toggle('vl-summaries',combined);
        for(const c of charts){c.area.hidden=combined;c.ref.hidden=!combined}
      };
      switchMode();
      toggle.onclick=()=>{switchMode();update()};
    }
    if (!staticView) {
      const read=$('div','vl-read');
      read.append(active);
      read.style.position='absolute';
      read.classList.add('visually-hidden');
      controls.append(read);
    }
    const update=()=>{
      if (staticView) return;
      for (const c of charts) {
        const v=c.p.data[index], base=c.p.data[comparison==='first'?0:index-1];
        c.value.textContent=finite(v)?num(v,c.digits)+c.suffix:noData;
        if (combined) {
          const y=c.ratios[index][1];
          c.ref.textContent=finite(y)?tr('指數 ','指数 ','Index ')+num(y,2):'';
          c.change.textContent=finite(y)?signed(+(y-100).toFixed(10),2)+'%':'';
        } else if (comparison!=='none') c.change.textContent=index && finite(v) && finite(base)?
          prior+' '+signed(+(v-base).toPrecision(13),c.digits)+(c.p.deltaUnit??c.suffix):'';
        if (!c.el) continue;
        const px=c.el.X(x[index]), py=finite(v)?c.el.Y(v):null;
        c.cursor.setAttribute('x1',px); c.cursor.setAttribute('x2',px);
        c.pin.setAttribute('cx',px); c.pin.setAttribute('cy',py??0);
        c.pin.setAttribute('visibility',py==null?'hidden':'visible');
        if(c.p.highlight){
          const flagged=finite(v)&&(c.p.highlight==='above'?v>c.p.target:v<c.p.target);
          c.pin.classList.toggle('vl-flagged',flagged);
          c.pin.setAttribute('r',flagged?7.5:5.5);
        }
        c.area.setAttribute('aria-valuenow',index);
        c.area.setAttribute('aria-valuetext',formatX(index)+' · '+c.value.textContent);
      }
      active.textContent=formatX(index)+' · '+charts.map(c=>c.name+' '+c.value.textContent+
        (combined?' '+c.ref.textContent+' '+c.change.textContent:'')).join(' · ');
      if (overview?.el && combined) {
        const {el,cursor,area}=overview, px=el.X(x[index]);
        cursor.setAttribute('x1',px);cursor.setAttribute('x2',px);
        for(const c of charts){
          const y=c.ratios[index][1];
          c.marker.setAttribute('cx',px); c.marker.setAttribute('cy',finite(y)?el.Y(y):0);
          c.marker.setAttribute('visibility',finite(y)?'visible':'hidden');
        }
        area.setAttribute('aria-valuenow',index);
        area.setAttribute('aria-valuetext',active.textContent);
      }
    };
    function select(i) {
      if (staticView || i===index || i<0 || i>last) return;
      index=i; picker.selectedIndex=i; update();
    }
    const ids=new Map(x.map((v,i)=>[v,i]));
    const labelsForAxis=i=>byDate && display===raw && raw[0].slice(0,4)===raw[last].slice(0,4)?
      raw[i].slice(5):formatX(i);
    const positions=x.filter((_,i)=>i===last || i%Math.ceil(n/100)===0);
    const nearest=t=>{
      if (t<=x[0])return 0;
      if (t>=x[last])return last;
      let a=0,b=last;
      while (b-a>1) {
        const j=(a+b)>>1;
        if(x[j]<=t)a=j;else b=j;
      }
      return t-x[a]<=x[b]-t?a:b;
    };
    const make=(node,kind,attrs)=>{
      const e=document.createElementNS(node.namespaceURI,kind);
      for (const [k,v] of Object.entries(attrs)) e.setAttribute(k,v);
      node.append(e);
      return e;
    };
    for (const c of overview?[overview,...charts]:charts) {
      if (staticView || c.arr?.length===0) continue;
      const a=c.area;
      a.tabIndex=0;
      a.setAttribute('role','slider');
      a.setAttribute('aria-label',c.name);
      a.setAttribute('aria-valuemin',0); a.setAttribute('aria-valuemax',last);
      a.onkeydown=e=>{
        const choices={Home:0,End:last,ArrowLeft:index-1,ArrowRight:index+1,ArrowDown:index-1,ArrowUp:index+1};
        if (!Object.hasOwn(choices,e.key))return;
        e.preventDefault(); select(choices[e.key]);
      };
      const move=e=>{
        const t=c.el?.xAt(e.clientX,e.clientY);
        if (finite(t))select(nearest(t));
      };
      a.onpointerdown=e=>{
        if (!e.isPrimary || e.button!==0)return;
        a.setPointerCapture(e.pointerId);move(e);
      };
      a.onpointermove=e=>{if (a.hasPointerCapture(e.pointerId)) move(e)};
      a.onpointerup=e=>{
        if(a.hasPointerCapture(e.pointerId)){move(e);a.releasePointerCapture(e.pointerId)}
      };
    }
    observe(list,width=>{
      let left=34;
      for (const c of charts) {
        if (!c.arr.length) continue;
        c.axis=v=>{
          const label=num(v,c.decimals);
          return measure(label,12)>width*.33 && v!==0?v.toExponential(3).replace(/\.?0+e/,'e'):label;
        };
        for (const v of [...c.marks,c.p.target].filter(finite)) left=Math.max(left,measure(c.axis(v),12)+14);
      }
      for (const c of charts) {
        if (!c.arr.length) continue;
        const markColor=c.color===tone(1)?tone(0):tone(1);
        const series=[{name:c.name,points:separated(c.pts),color:c.color,dots:n<18||!!c.p.highlight,step:c.p.step}];
        const el=plot(width,{
          label:c.name, height:cfg.height ?? (charts.length===1?274:width<480?158:180),minLeft:left,
          x:[x[0],x[last]],xTicks:positions,xFormat:v=>labelsForAxis(ids.get(v)),y:[c.lo,c.hi],
          yFormat:c.axis,yTicks:c.marks,target:c.p.target,series
        });
        if(c.matches?.length){
          for(const [a,b] of c.matches){
            const u=el.X(a),v=el.Y(b);
            make(el,'path',{class:'vl-crossing',d:'M'+u+' '+(v-5.4)+'l5.4 5.4 -5.4 5.4 -5.4 -5.4Z',fill:markColor,stroke:'var(--background)','stroke-width':1.2});
          }
          for(const span of c.longest.slice(0,32)){
            const l=el.X(x[span.start]),r=el.X(x[span.end]);
            const band=make(el,'rect',{class:'vl-longest',x:l-(l===r?3:0),y:el.Y(c.hi),width:Math.max(1,r-l||6),height:el.Y(c.lo)-el.Y(c.hi),fill:markColor,opacity:'.09'});
            el.prepend(band);
          }
        }
        c.el=el;
        if (!staticView) {
          c.cursor=make(el,'line',{class:'vl-line',y1:el.Y(c.hi),y2:el.Y(c.lo)});
          c.pin=make(el,'circle',{class:'vl-pin',r:5.5});
        }
        c.area.replaceChildren(el);
      }
      if (overview) {
        const el=plot(width,{
          label:overview.name,x:[x[0],x[last]],xTicks:positions,xFormat:v=>labelsForAxis(ids.get(v)),
          height:cfg.height??(width<480?226:290),target:100,series:overview.lines
        });
        overview.el=el;
        el.querySelectorAll('path[data-series]').forEach((p,k)=>{
          if(k) p.setAttribute('stroke-dasharray',overview.dashes[k]);
        });
        const all=charts.flatMap(c=>c.ratios.map(p=>p[1])).filter(finite);
        let lo=100,hi=100;
        for(const y of all){lo=Math.min(lo,y);hi=Math.max(hi,y)}
        if(hi===lo){lo--;hi++}
        overview.cursor=make(el,'line',{class:'vl-line',y1:el.Y(hi),y2:el.Y(lo)});
        for(const c of charts) {
          c.marker=make(el,'circle',{class:'vl-pin',r:5});
          c.marker.style.setProperty('--vl-color',c.color);
        }
        overview.area.replaceChildren(el);
      }
      update();
    });
    return root;
  }
  return {linked};
}
