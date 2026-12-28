// Data-only geographic panel. Treat longitude as cyclic and keep both axes on one scale.
function geographicFigures(kit) {
  "use strict";
  const {frame, $, tr, esc, num, finite, observe, svg, text, measure, scaleMarks, values, noData} = kit;
  let serial = 0;
  function geo(cfg, host) {
    const rows = [], all = [];
    function point(p) {
      if (!Array.isArray(p) || !finite(p[0]) || !finite(p[1]) || Math.abs(p[0])>180 || Math.abs(p[1])>90)
        throw Error('geo: expected WGS84 longitude, latitude in degrees');
      const q = [p[0],p[1]];
      all.push(q);
      return q;
    }
    function many(list, f, min=1) {
      if (!Array.isArray(list) || list.length<min) throw Error('geo: incomplete geometry');
      return list.map(v=>f(v));
    }
    function ring(group) {
      const pts = many(group,point,4), a=pts[0], b=pts.at(-1);
      if (a[0]!==b[0] || a[1]!==b[1]) throw Error('geo: close each polygon ring');
      return pts;
    }
    function polygon(coords) { return many(coords,ring); }
    function line(coords) { return many(coords,point,2); }
    function add(name, value, g) {
      name = String(name ?? rows.length+1);
      if (cfg.values && Object.hasOwn(cfg.values,name)) value=cfg.values[name];
      if (value != null && !finite(value)) throw Error('geo: use numeric values or null');
      const r = {name, value, polygons:[], dots:[], lines:[]};
      const c=g?.coordinates;
      switch(g?.type) {
        case 'Polygon': r.polygons=[polygon(c)]; break;
        case 'MultiPolygon': r.polygons=many(c,polygon); break;
        case 'Point': r.dots=[point(c)]; break;
        case 'MultiPoint': r.dots=many(c,point); break;
        case 'LineString': r.lines=[line(c)]; break;
        case 'MultiLineString': r.lines=many(c,line); break;
        default: throw Error('geo: use GeoJSON polygons, lines or points');
      }
      rows.push(r);
      return r;
    }
    const source=cfg.geojson;
    if (source) {
      const list=source.type==='FeatureCollection'?source.features:[source];
      if (!Array.isArray(list)) throw Error('geo: invalid FeatureCollection');
      for (const f of list) {
        if (f?.type!=='Feature') throw Error('geo: expected a GeoJSON Feature');
        const p=f.properties ?? {};
        add(p[cfg.name ?? 'name'] ?? f.id, p[cfg.value ?? 'value'],f.geometry);
      }
    }
    const route=[];
    for (const [label,lon,lat,value] of cfg.points ?? []) {
      route.push(add(label,value,{type:'Point',coordinates:[lon,lat]}).dots[0]);
    }
    if (!rows.length) throw Error('geo: supply points or GeoJSON');
    if (cfg.connect && route.length<2) throw Error('geo: connect needs at least two explicit points');
    if (cfg.values) {
      const keys=new Set(rows.map(r=>r.name));
      if (Object.keys(cfg.values).some(k=>!keys.has(k))) throw Error('geo: some values have no matching feature name');
    }
    const latLimit=85.0511287798066, high=all.some(p=>Math.abs(p[1])>latLimit);
    const projection=cfg.projection ?? (high?'equirectangular':'mercator');
    if (!['mercator','equirectangular'].includes(projection) || (high && projection==='mercator'))
      throw Error('geo: mercator requires |latitude| <= 85.0511°, otherwise use equirectangular');
    const longitudes=[...new Set(all.map(p=>p[0]))].sort((a,b)=>a-b);
    let cut=longitudes[0], widest=cut+360-longitudes.at(-1);
    // The largest empty longitude interval is a safe seam for local studies near ±180°.
    for (let i=1;i<longitudes.length;i++) {
      const gap=longitudes[i]-longitudes[i-1];
      if (gap>widest) {widest=gap; cut=longitudes[i]}
    }
    if (widest<60 || cfg.wrap===false) cut=-180;
    const rad=Math.PI/180;
    const latY=lat=>projection==='mercator'?Math.asinh(Math.tan(rad*lat))/rad:lat;
    const longitude=lon=>lon<cut?lon+360:lon;
    let x0=Infinity,x1=-Infinity,lat0=Infinity,lat1=-Infinity;
    for (const [lon,lat] of all) {
      const x=longitude(lon);
      x0=Math.min(x0,x); x1=Math.max(x1,x);
      lat0=Math.min(lat0,lat);lat1=Math.max(lat1,lat);
    }
    const y0=latY(lat0), y1=latY(lat1);
    const dx=x1-x0, dy=y1-y0;
    const unit=cfg.unit??'', valid=rows.filter(r=>finite(r.value));
    const lo=valid.reduce((m,r)=>Math.min(m,r.value),Infinity);
    const hi=valid.reduce((m,r)=>Math.max(m,r.value),-Infinity);
    if (valid.length && !finite(hi-lo)) throw Error('geo: rescale the values');
    const hasValues=rows.some(r=>r.value!==undefined);
    const fmt=v=>finite(v)?num(v,cfg.digits??3)+unit:noData;
    const label=r=>hasValues?r.name+' · '+fmt(r.value):r.name;
    const coords=([lon,lat])=>num(Math.abs(lat),5)+'°'+(lat<0?'S':'N')+' · '+num(Math.abs(lon),5)+'°'+(lon<0?'W':'E');
    const {root,out,controls}=frame(cfg, host);
    const section=$('div','vg-stage'), details=$('div','vg-details'), legend=$('div','vg-legend');
    const menu=$('select','form-select'), panel=$('div','vg-panel');
    const geoHint=tr('位置','位置','Location');
    let index=cfg.index??0;
    if (!Number.isInteger(index) || !rows[index]) throw Error('geo: invalid index');
    if (rows.length>1 && !cfg.static) {
      menu.dataset.vizProbe='choice';
      menu.setAttribute('aria-label',geoHint);
      menu.append(...rows.map((r,i)=>new Option(label(r),i)));
      menu.value=index;
      menu.onchange=()=>choose(menu.selectedIndex);
      controls.append(menu);
    }
    const key = 'vg-no-data-'+(++serial);
    if (hasValues) {
      if (valid.length) {
        legend.append($('span','',fmt(lo)));
        if (hi!==lo) legend.append($('i','vg-ramp'),$('span','',fmt(hi)));
      }
      if (valid.length<rows.length) legend.append($('span','vg-unknown',noData));
    }
    const projectionLabel=projection==='mercator'?'Web Mercator':tr('等距圓柱','等距圆柱','Equirectangular');
    const sourceLabel=cfg.source ?? (!source?tr('僅標示給定座標','仅标示给定坐标','Supplied coordinates only'):'');
    const caption=$('span','vg-caption',[sourceLabel,projectionLabel].filter(Boolean).join(' · '));
    details.setAttribute('aria-live','polite');
    const foot=$('div','vg-foot');
    if (legend.childElementCount) foot.append(legend);
    foot.append(caption);
    panel.append(section,foot);out.append(panel);
    if (!cfg.static) out.append(details);
    function choose(i) {
      index=i; menu.value=i;
      const r=rows[i];
      details.replaceChildren($('strong','',r.name));
      if (hasValues) details.append($('strong','vg-number',fmt(r.value)));
      if (r.dots.length===1) details.append($('span','',coords(r.dots[0])));
      section.querySelectorAll('[data-feature]').forEach(e=>e.classList.toggle('is-selected',+e.dataset.feature===i));
    }
    observe(section, width=>{
      const pad=width<440?32:40, inner=Math.max(10,width-2*pad);
      const h=Math.round(Math.max(Math.min(290,width*.70),Math.min(490,inner*(dy/(dx||dy||1))+2*pad)));
      const scale=dx||dy?Math.min(inner/(dx||1e-18),(h-2*pad)/(dy||1e-18)):1;
      const X=v=>width/2+((v-x0)-dx/2)*scale, Y=v=>h/2-((latY(v)-y0)-dy/2)*scale;
      const project=p=>[X(longitude(p[0])),Y(p[1])];
      const f=n=>Math.round(n*100)/100;
      const path=(points,closed=false)=>{
        let d='',prev;
        for (const p of points) {
          const [a,b]=project(p), lon=longitude(p[0]);
          if (prev!=null && Math.abs(prev-lon)>180 && cfg.wrap!==false && closed)
            throw Error('geo: split the polygon at the antimeridian or set wrap:false for a wide planar extent');
          d+=(!d || (cfg.wrap!==false && Math.abs(prev-lon)>180)?'M':'L')+f(a)+' '+f(b);
          prev=lon;
        }
        return d+(closed?'Z':'');
      };
      const occupied=[];
      const reserve=(a,b,w,h)=>{
        const zone=[a-w/2,b-h/2,a+w/2,b+h/2];
        if (zone[0]<2 || zone[1]<1 || zone[2]>width-2 || zone[3]>height-1 ||
            occupied.some(r=>r[2]+3>zone[0]&&r[0]<zone[2]+3&&r[1]<zone[3]+3&&r[3]+3>zone[1])) return false;
        occupied.push(zone);
        return true;
      };
      const height=h;
      let grid='',areas='',lines='',pins='',words='';
      const defs='<defs><pattern id="'+key+'" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" fill="var(--card)"/><path d="M-1 1L1 -1M0 6L6 0M5 7L7 5" stroke="var(--border-strong)" stroke-width="1"/></pattern></defs>';
      const ticks=(lo,hi)=>hi-lo>1e-8?scaleMarks(lo,hi,width<440?3:5):[lo];
      if (cfg.grid!==false) {
        const precision=span=>span>0?Math.min(6,Math.max(0,Math.ceil(-Math.log10(span/8)))):4;
        for (const v of ticks(x0,x1)) {
          const x=X(v), lon=v>180?v-360:v;
          const s=num(Math.abs(lon),precision(dx))+'°'+(lon<0?'W':'E');
          if (reserve(x,h-11,measure(s,11.5),16)) {
            grid+='<path d="M'+f(x)+' 4V'+(h-24)+'" class="vg-grid"/>';
            words+=text(f(x),h-7,s,'middle','vf-axis');
          }
        }
        for (const v of ticks(lat0,lat1)) {
          const y=Y(v), s=num(Math.abs(v),precision(lat1-lat0))+'°'+(v<0?'S':'N');
          const w=measure(s,11.5);
          if (reserve(w/2+5,y,w,16)) {
            grid+='<path d="M'+(w+8)+' '+f(y)+'H'+(width-3)+'" class="vg-grid"/>';
            words+=text(5,f(y+4),s,'start','vf-axis vg-coord');
          }
        }
      }
      // Place area labels on interior scan lines. A hole is never treated as land.
      function interior(poly,need) {
        const rings=poly.map(line=>line.map(project));
        let lo=Infinity,hi=-Infinity;
        for(const p of rings[0]) {lo=Math.min(lo,p[1]);hi=Math.max(hi,p[1])}
        if(hi-lo<17) return null;
        let best=null, score=-Infinity;
        for (const t of [.5,.35,.65,.2,.8]) {
          const y=lo+(hi-lo)*t;
          if(y-lo<8 || hi-y<8)continue;
          const xs=[];
          for(const pts of rings)for(let j=1;j<pts.length;j++){
            const [a,b]=pts[j-1],[c,d]=pts[j];
            if ((b>y)!==(d>y)) xs.push(a+(y-b)*(c-a)/(d-b));
          }
          xs.sort((a,b)=>a-b);
          for (let j=1;j<xs.length;j+=2) {
            const span=xs[j]-xs[j-1];
            const s=span*(1-Math.abs(t-.5));
            if(span>=need+8 && s>score) {score=s;best=[(xs[j]+xs[j-1])/2,y,score]}
          }
        }
        return best;
      }
      if (cfg.connect) lines+='<path class="vg-route" d="'+path(route)+'"/>';
      const anchors=[];
      for(const [i,r] of rows.entries()) {
        const fraction=hi===lo?.67:(r.value-lo)/(hi-lo);
        const pct=finite(fraction)?Math.round(16+fraction*80):0;
        const paint=(land)=>!hasValues?(land?'var(--vg-land)':'var(--viz-series-1)'):r.value==null?
          'url(#'+key+')':'color-mix(in srgb,var(--viz-series-1) '+pct+'%,var(--background))';
        const attrs='data-feature="'+i+'" class="vg-shape"';
        const tip='<title>'+esc(label(r))+'</title>';
        const word=cfg.showValues && hasValues?label(r):r.name;
        const labelWidth=measure(word,13)*1.07+3;
        let anchor;
        for (const poly of r.polygons) {
          const d=poly.map(pts=>path(pts,true)).join('');
          areas+='<path '+attrs+' d="'+d+'" fill="'+paint(true)+'" fill-rule="evenodd">'+tip+'</path>';
          if (cfg.labels!==false && rows.length<=120) {
            const site=interior(poly,labelWidth);
            if (site && (!anchor || site[2]>anchor[2])) anchor=site;
          }
        }
        for (const ln of r.lines) {
          lines+='<path data-feature="'+i+'" class="vg-path" stroke="'+paint(false)+'" d="'+path(ln)+'">'+tip+'</path>';
        }
        if (anchor) anchors.push([i,anchor,word,labelWidth,false]);
        for (const [j,p] of r.dots.entries()) {
          const [x,y]=project(p);
          occupied.push([x-7,y-7,x+7,y+7]);
          pins+='<circle '+attrs+' fill="'+paint(false)+'" cx="'+f(x)+'" cy="'+f(y)+'" r="5">'+
            '<title>'+esc(label(r)+' · '+coords(p))+'</title></circle>';
          if(!j) anchors.push([i,[x,y],word,labelWidth,true]);
        }
      }
      const named=new Set();
      if (cfg.labels!==false && rows.length<=120) for (const [i,[x,y],str,w,dot] of anchors) {
        const positions=dot?[[x,y-18],[x,y+18],[x+w/2+12,y],[x-w/2-12,y],
          [Math.max(4+w/2,Math.min(width-w/2-4,x)),y-20],[Math.max(4+w/2,Math.min(width-w/2-4,x)),y+20]]:[[x,y]];
        for (const [a,b] of positions) if (reserve(a,b,w,17)) {
          words+=text(f(a),f(b+4.4),str,'middle','vg-label');
          named.add(i);break;
        }
      }
      const drawing=svg(width,h,defs+grid+areas+lines+pins+words,cfg.title??geoHint);
      drawing.classList.add('vg-map');
      if (!cfg.static && rows.length>1) {
        drawing.classList.add('is-live');
        drawing.onclick=ev=>{
          const m=drawing.getScreenCTM();
          if (!m)return;
          const point=new DOMPoint(ev.clientX,ev.clientY).matrixTransform(m.inverse());
          let near=ev.pointerType==='touch'?22:11, selected=null;
          for (const [i,r] of rows.entries()) for (const dot of r.dots) {
            const [x,y]=project(dot),d=Math.hypot(point.x-x,point.y-y);
            if(d<near){near=d; selected=i}
          }
          const feature=selected??ev.target.closest('[data-feature]')?.dataset.feature;
          if(feature!=null)choose(+feature);
        };
      }
      section.replaceChildren(drawing);
      if (cfg.static) {
        if (named.size!==rows.length || (hasValues && !cfg.showValues)) {
          const list=$('div','vg-key');
          rows.forEach(r=>list.append($('span','',label(r))));
          section.append(list);
        }
      } else choose(index);
    });
    return root;
  }
  return {geo};
}
