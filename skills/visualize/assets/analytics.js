// Shared selection keeps the chart, details and keyboard state aligned.
function analyticalFigures(kit) {
  "use strict";
  const {frame, $, tr, esc, tone, num, finite, observe, svg, text, measure, scaleMarks, values, signed, noData, fitTicks} = kit;
  const sep = ' · ';
  const fmt = (v, cfg) => finite(v) ? (cfg.prefix ?? '') + num(v, cfg.digits ?? 4) + (cfg.unit ?? '') : noData;
  function requireRows(rows, kind) {
    if (!Array.isArray(rows) || !rows.length) throw Error(kind + ': provide nonempty rows');
    return rows;
  }
  function inspectable(cfg, host, kind, rows, paint, describe) {
    const {root, out} = frame(cfg, host);
    const live = !cfg.static && rows.length > 1, marks = [], items = [];
    const chart = $('div', 'va-' + kind), info = $('div', 'va-detail');
    const renderDetail = i => {
      const content = describe(rows[i], i);
      info.replaceChildren(...content);
    };
    let index = cfg.index ?? 0;
    if (!Number.isInteger(index) || !rows[index]) throw Error(kind + ': invalid selection');
    info.setAttribute('aria-live', 'polite');
    info.setAttribute('aria-atomic', 'true');
    function select(i) {
      index = i;
      items.forEach((b, j) => b.setAttribute('aria-pressed', String(i === j)));
      renderDetail(i);
    }
    rows.forEach((r, i) => {
      const b = $(live ? 'button' : 'div', 'va-row');
      if (live) {
        b.type = 'button';
        b.dataset.vizProbe = 'detail';
        b.onclick = () => select(i);
        b.onkeydown = event => {
          const k = event.key;
          if (!['ArrowUp','ArrowDown','Home','End'].includes(k)) return;
          event.preventDefault();
          const j = k === 'Home' ? 0 : k === 'End' ? rows.length-1 :
            Math.max(0, Math.min(rows.length-1, i + (k === 'ArrowUp' ? -1 : 1)));
          items[j].focus();
          select(j);
        };
      }
      items.push(b);
      chart.append(b);
      marks.push(paint(b, r, i));
    });
    out.append(chart, info);
    if (live) select(index);
    else if (!cfg.static || rows.length === 1) renderDetail(index);
    else info.hidden = true;
    return {root, out, chart, info, marks, items};
  }

  function funnel(cfg, host) {
    const input = requireRows(cfg.rows ?? cfg.stages, 'funnel');
    const base = input[0]?.[1];
    const percent = (v, d) => finite(v) && d > 0 && finite(v/d*100) ? num(v/d*100, cfg.percentDigits ?? 1) + '%' : '—';
    const rows = input.map((row, i) => {
      if (!Array.isArray(row) || row.length < 2 || !(row[1] === null || (finite(row[1]) && row[1] >= 0)))
        throw Error('funnel: use [stage, non-negative count or null]');
      const [name, v] = row, prev = input[i-1]?.[1];
      const delta = finite(prev) && finite(v) ? v - prev : null;
      return {name, v, delta, cumulative:percent(v, base), step:percent(v, prev), prev};
    });
    const max = rows.reduce((m, r) => Math.max(m, r.v ?? 0), 0);
    const totalLabel = tr('佔起點','占起点','Of first'), stepLabel = tr('佔上一步','占上一步','Of previous');
    const changeLabel = r => r.delta > 0 ? tr('增加','增加','Increase') : r.delta < 0 ?
      tr('流失','流失','Lost') : tr('變動','变动','Change');
    const details = r => [
      [stepLabel, r.step],
      [changeLabel(r), r.delta == null ? '—' : fmt(Math.abs(r.delta), cfg)],
      [r.delta > 0 ? tr('增幅','增幅','Growth') : tr('流失率','流失率','Drop-off'), percent(finite(r.delta) ? Math.abs(r.delta) : null, r.prev)]
    ];
    const drops = rows.map(r => r.delta == null ? 0 : -r.delta);
    const largest = drops.reduce((a,b) => Math.max(a,b),0);
    const index = largest > 0 ? drops.indexOf(largest) : rows.length-1;
    const view = inspectable({index, ...cfg}, host, 'funnel', rows, (button,r,i) => {
      const label = $('span','va-stage',r.name), bar = $('span','va-track'), count = $('strong','va-number',fmt(r.v,cfg));
      const level = $('span','va-level');
      if (r.v == null) bar.classList.add('vf-missing');
      else {
        level.style.width = (max ? (r.v/max)*100 : 0) + '%';
        if (r.v === 0) bar.classList.add('va-zero');
      }
      bar.append(level);
      const meta = $('span','va-stage-meta');
      meta.append($('span','',totalLabel + ' ' + r.cumulative));
      if (i) {
        meta.append($('span','',stepLabel + ' ' + r.step));
        const loss = $('span','va-loss',changeLabel(r) + ' ' + (r.delta == null ? '—' : fmt(Math.abs(r.delta), cfg)));
        if (r.delta < 0 && -r.delta === largest) loss.dataset.peak = 'true';
        meta.append(loss);
      }
      button.append(label, count, bar, meta);
    }, (r,i) => i ? [$('strong','va-heading',rows[i-1].name+' → '+r.name),values(details(r))] :
      [$('strong','va-heading',r.name),values([[tr('起點','起点','First stage'),fmt(r.v,cfg)]])]);
    const tail = rows.at(-1);
    if (rows.length > 1 && !cfg.hideTotal) {
      const rate = $('div','va-overview');
      rate.append($('span','',rows[0].name + ' → ' + tail.name), $('strong','',tail.cumulative));
      view.out.prepend(rate);
    }
    return view.root;
  }

  // Interpolate sorted samples at p * (n - 1). Missing readings never become zero.
  function quantile(x,p) {
    const t = (x.length-1)*p, i = Math.floor(t), f = t-i;
    return f === 0 ? x[i] : x[i]*(1-f) + x[i+1]*f;
  }
  function distribution(entry, cfg) {
    const r = Array.isArray(entry) ? {name:entry[0], data:entry[1]} : entry;
    if (r.summary != null) {
      const s = r.summary, o = r.outliers ?? [];
      if (!Array.isArray(s) || s.length !== 5 || !s.every((v,i) => finite(v) && (!i || s[i-1] <= v)) ||
          !Array.isArray(o) || !o.every(v => finite(v) && (v < s[0] || v > s[4])) ||
          (r.n != null && (!Number.isSafeInteger(r.n) || r.n <= o.length)) || r.data != null)
        throw Error('box: supply ordered [low whisker, Q1, median, Q3, high whisker], optional n and outside points');
      return {name:r.name,n:r.n,s,o,raw:false};
    }
    if (!Array.isArray(r.data) || r.data.some(v => v !== null && !finite(v)))
      throw Error('box: series need numeric data or summary');
    const x = r.data.filter(finite).sort((a,b) => a-b);
    if (!x.length) return {name:r.name, n:0, o:[], raw:true};
    const q = p => quantile(x,p), a = q(.25), b = q(.75), spread = b-a;
    let lo = x[0], hi = x.at(-1);
    if (!cfg.whiskers || cfg.whiskers === 'tukey') {
      lo = x.find(v => v >= a-1.5*spread);
      hi = x.findLast(v => v <= b+1.5*spread);
    } else if (Array.isArray(cfg.whiskers) && cfg.whiskers.length === 2 &&
               cfg.whiskers.every(finite) && cfg.whiskers[0]>=0 && cfg.whiskers[0]<=.25 &&
               cfg.whiskers[1]>=.75 && cfg.whiskers[1]<=1) {
      lo=q(cfg.whiskers[0]); hi=q(cfg.whiskers[1]);
    } else if (cfg.whiskers !== 'minMax') throw Error('box: whiskers must be tukey, minMax or [pLow,pHigh] in [0,1]');
    return {name:r.name,n:x.length,s:[lo,a,q(.5),b,hi],o:x.filter(v => v < lo || v > hi),raw:true};
  }

  function box(cfg, host) {
    const data = requireRows(cfg.series ?? cfg.rows,'box').map(r => distribution(r,cfg));
    const hasRaw = data.some(r => r.raw);
    const note = !hasRaw ? tr('給定摘要','给定摘要','Supplied summaries') :
      cfg.whiskers === 'minMax' ? tr('最小值至最大值','最小值至最大值','Min to max') :
      Array.isArray(cfg.whiskers) ? cfg.whiskers.map(v => 'P' + num(v*100)).join(' – ') :
      tr('鬚線止於 1.5 倍四分位距內的觀測值','须线止于 1.5 倍四分位距内的观测值','Whiskers end at observations within 1.5 IQR');
    return rangeChart(cfg,host,data,true,note);
  }

  function interval(cfg, host) {
    const rows = requireRows(cfg.rows,'interval').map(r => {
      if (!Array.isArray(r) || r.length !== 4) throw Error('interval: expected [name, low, center, high]');
      const [name,a,m,b] = r;
      if (a === null && m === null && b === null) return {name,o:[]};
      if (!finite(a) || !finite(b) || a>b || (m!==null && (!finite(m)||m<a||m>b)))
        throw Error('interval: use ordered bounds and numeric center or null');
      return {name,s:[a,a,m,b,b],o:[]};
    });
    return rangeChart(cfg,host,rows,false,cfg.intervalLabel);
  }
  function rangeChart(cfg,host,rows,isBox,caption) {
    const heading = isBox ? tr('中位數','中位数','Median') : cfg.centerLabel ?? tr('估計值','估计值','Estimate');
    const labels = isBox ? [tr('下鬚','下须','Low whisker'),'Q1',heading,'Q3',tr('上鬚','上须','High whisker')] :
      [tr('下限','下限','Lower'),'',heading,'',tr('上限','上限','Upper')];
    const outside = tr('離群值','离群值','Outliers');
    const valid = rows.filter(r => r.s);
    let lo=Infinity,hi=-Infinity;
    function include(v){ if (finite(v)) {lo=Math.min(v,lo); hi=Math.max(v,hi)} }
    if(cfg.reference != null && !finite(cfg.reference))throw Error('reference must be numeric');
    include(cfg.reference);
    for (const r of valid) { include(r.s[0]); include(r.s[4]); r.o.forEach(include); }
    if (!finite(lo)) { lo=0; hi=1; }
    if (lo===hi) {const d=Math.abs(lo)*.05||1;lo-=d;hi+=d}
    if (!finite(hi-lo) || hi<=lo) throw Error('range is too large, rescale the values');
    const details = r => {
      const nodes = [$('strong','va-heading',r.name)];
      if (!r.s) return [...nodes,$('span','',noData)];
      const stats = labels.flatMap((name,i) => name && r.s[i]!==null ? [[name,fmt(r.s[i],cfg)]] : []);
      if (isBox) stats.push(['IQR',fmt(r.s[3]-r.s[1],cfg)]);
      else {
        stats.length=0;
        stats.push([tr('區間寬度','区间宽度','Width'),fmt(r.s[4]-r.s[0],cfg)]);
        if (cfg.reference!=null) {
          const ref=cfg.referenceLabel ?? tr('參考值','参考值','Reference');
          const description = cfg.reference<r.s[0]?tr('高於','高于','Above '):cfg.reference>r.s[4]?
            tr('低於','低于','Below '):tr('包含','包含','Includes ');
          stats.push([tr('區間','区间','Range'),description+ref]);
          if (r.s[2]!=null) stats.push([heading+' − '+ref, signed(r.s[2]-cfg.reference,cfg.digits??4)+(cfg.unit??'')]);
        }
      }
      nodes.push(values(stats));
      if (r.o.length) {
        const list = r.o.slice(0,20).map(v => fmt(v,cfg)).join(', ') + (r.o.length>20?' …':'');
        nodes.push($('span','vf-note',outside+' ('+r.o.length+') '+list));
      }
      return nodes;
    };
    const view = inspectable(cfg,host,isBox?'box':'interval',rows,(button,r)=>{
      const title = $('span','va-stage',r.name);
      if (r.n != null) title.append($('span','va-n','n = '+num(r.n)));
      const mid = !r.s ? noData : r.s[2]===null ? '' : heading+' '+fmt(r.s[2],cfg);
      button.append(title,$('strong','va-number',mid));
      const line = $('span','va-range');
      if (r.s) {
        button.append(line);
        if (!isBox || cfg.static) {
          const a = isBox ? r.s.map(v=>fmt(v,cfg)).join(sep) : fmt(r.s[0],cfg)+' – '+fmt(r.s[4],cfg);
          button.append($('span','va-bounds',a));
        }
      }
      return line;
    }, details);
    const axis = $('div','va-axis');
    if (valid.length) view.chart.append(axis);
    const key = $('div','va-legend');
    if (isBox && rows.some(r=>r.o.length)) key.append($('span','va-o-key',outside));
    if (caption) key.append($('span','',caption));
    if (cfg.reference != null) key.append($('span','va-ref',(cfg.referenceLabel ?? tr('參考','参考','Reference'))+' '+fmt(cfg.reference,cfg)));
    if (key.childElementCount) view.chart.append(key);
    if (!valid.length) return view.root;
    observe(axis, width=>{
      const sx = v=>10+(v-lo)/(hi-lo)*(width-20);
      const vals = scaleMarks(lo,hi,width<420?4:7);
      const precision = cfg.digits ?? Math.min(12,Math.max(1,Math.ceil(-Math.log10((hi-lo)/20))));
      let last=-Infinity, ticks='', guides='';
      for (const v of vals) {
        const n=num(v,precision), x=sx(v), size=measure(n,12);
        const u=Math.max(size/2,Math.min(width-size/2,x));
        if (size>width || u-size/2<last+10) continue;
        ticks+=text(u,15,n,'middle','vf-axis');
        guides+='<path d="M'+x+' 0v38" stroke="var(--border)"/>';
        last=u+size/2;
      }
      if (cfg.reference!=null) guides+='<path class="va-ref-line" d="M'+sx(cfg.reference)+' 0v38"/>';
      axis.replaceChildren(svg(width,22,ticks,cfg.unit||tr('數值','数值','Value')));
      rows.forEach((r,i)=>{
        if (!r.s) return;
        const [a,b,m,c,d] = r.s.map(v=>v==null?null:sx(v));
        let ink = guides+'<path class="va-span" d="M'+a+' 19H'+d+' M'+a+' 13v12M'+d+' 13v12"/>';
        if (isBox) {
          ink+='<rect class="va-iqr" x="'+b+'" y="7" width="'+(c-b)+'" height="24" rx="2"/>';
          ink+='<path class="va-mid" d="M'+m+' 6v26"/>';
          // Preserve outlier counts in details, but avoid thousands of superimposed glyphs.
          const crowded=new Set();
          for (const v of r.o) {
            const x=sx(v), col=Math.round(x);
            if (crowded.has(col)) continue;
            crowded.add(col);
            ink+='<circle class="va-outlier" cx="'+x+'" cy="19" r="3.6"><title>'+esc(fmt(v,cfg))+'</title></circle>';
          }
        } else if (m != null) ink+='<circle class="va-dot" cx="'+m+'" cy="19" r="6"/>';
        const label = [r.name,...labels.flatMap((s,k)=>s && r.s[k]!=null?[s+' '+fmt(r.s[k],cfg)]:[])].join(sep);
        view.marks[i].replaceChildren(svg(width,38,ink,label));
      });
    });
    return view.root;
  }
  // One scale for every row. Packing changes only the height, never the observed value.
  function dots(cfg,host) {
    const {root,out}=frame(cfg,host);
    const label=tr('中位數','中位数','Median');
    let low=Infinity,high=-Infinity,integer=true;
    const rows=requireRows(cfg.series??cfg.rows,'dots').map(entry=>{
      const {name,data}=Array.isArray(entry)?{name:entry[0],data:entry[1]}:entry;
      if(!Array.isArray(data)||data.some(v=>v!==null&&!finite(v)))throw Error('dots: give [name, numeric observations], null for missing');
      const x=data.filter(finite).sort((a,b)=>a-b);
      if(x.length){
        low=Math.min(low,x[0]);high=Math.max(high,x.at(-1));
        integer=integer&&x.every(Number.isSafeInteger);
      }
      return {name,x,m:x.length?quantile(x,.5):null};
    });
    if(cfg.domain!=null){
      const d=cfg.domain;
      if(!Array.isArray(d)||d.length!==2||!d.every(finite)||d[1]<=d[0]||d[0]>low||d[1]<high)
        throw Error('dots: domain must include all observations');
      [low,high]=d;integer=integer&&d.every(Number.isSafeInteger);
    }
    if(low===high){const span=Math.max(1,Math.abs(low*.05));low-=span;high+=span}
    if(low===Infinity){out.append($('p','vf-note',noData));return {root}}
    if(!finite(high-low))throw Error('dots: rescale the data');
    const strip=$('div','va-dots'),axis=$('div','va-dots-axis');
    const note=cfg.key??tr('一點代表一筆','一点代表一笔','One dot per observation');
    for(const r of rows){
      const line=$('section','va-sample'),head=$('div','va-sample-head'),name=$('strong','va-stage',r.name);
      name.append($('span','va-n','n = '+num(r.x.length)));
      const marker=$('span','va-sample-stat',label+' '+fmt(r.m,cfg));
      r.chart=$('div','va-sample-plot');
      head.append(name,marker);line.append(head,r.chart);strip.append(line);
    }
    strip.append(axis);out.append(strip);
    if(note)out.append($('div','va-dot-note',note));
    const dispose=observe(strip,w=>{
      const labelNum=v=>num(v,cfg.digits??5);
      const endRoom=Math.max(measure(labelNum(low),12),measure(labelNum(high),12))/2+3;
      const pad=Math.min(w*.27,Math.max(12,endRoom)),sx=v=>pad+(w-2*pad)*(v-low)/(high-low);
      const discrete=integer&&high-low<=Math.min(44,(w-pad*2)/12);
      const marks=discrete?Array.from({length:high-low+1},(_,j)=>low+j):scaleMarks(low,high,Math.max(2,Math.floor((w-pad*2)/48)));
      const ticks=[...new Set([low,...marks,high])].filter(v=>v>=low&&v<=high).sort((a,b)=>a-b);
      const tickData=ticks.map(v=>{
        const label=labelNum(v),len=measure(label,12);
        return {v,label,px:Math.min(w-1-len/2,Math.max(len/2+1,sx(v))),len,priority:v===low||v===high?2:v===0?1:0};
      });
      const shown=fitTicks(tickData,5);
      let tickBody=ticks.map(v=>'<path d="M'+sx(v)+' 0v4" stroke="var(--muted-foreground)"/>').join('');
      for(const t of shown)tickBody+=text(t.px,18,t.label,'middle','vf-axis');
      axis.replaceChildren(svg(w,23,tickBody,cfg.unit||tr('數值','数值','Value')));
      for(const row of rows){
        if(!row.x.length){row.chart.textContent=noData;continue}
        const radius=Math.max(2,Math.min(w<385?4.35:5.1,(w-2*pad)/Math.min(100,row.x.length*1.5)));
        const pitch=radius*2+2.7,ends=[];
        const points=row.x.map(v=>{
          const x=sx(v);
          let lane=ends.findIndex(last=>x-last>=pitch-.001);
          if(lane<0)lane=ends.length;
          ends[lane]=x;
          return {v,x,lane};
        });
        const h=Math.ceil(Math.max(42,ends.length*pitch+19)),mid=sx(row.m);
        let body=ticks.map(v=>'<path d="M'+sx(v)+' 8V'+(h-2)+'" stroke="var(--border)"/>').join('');
        body+='<path class="va-median" d="M'+mid+' 7V'+(h-2)+'"/>'+
          '<path fill="var(--viz-series-2)" d="M'+(mid-5)+' 1h10l-5 7Z"/>';
        for(const point of points){
          body+='<circle class="va-dot" data-value="'+point.v+'" cx="'+point.x+'" cy="'+(h-radius-4-pitch*point.lane)+'" r="'+radius+'"><title>'+esc(fmt(point.v,cfg))+'</title></circle>';
        }
        const desc=[row.name,'n = '+row.x.length,label+' '+fmt(row.m,cfg),row.x.map(labelNum).join(', ')].join(sep);
        row.chart.replaceChildren(svg(w,h,body,desc));
      }
    });
    return {root,dispose};
  }
  return {box, funnel, interval, dots};
}
