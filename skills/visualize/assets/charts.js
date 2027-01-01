/* The same HTML frame hosts a native Plot configuration, a CSV preset or an ECharts option. */
(() => {
  "use strict";
  const api = globalThis.VizCharts;
  const lang = document.documentElement.lang;
  const presetFont = 13;
  const format = new Intl.NumberFormat(lang, {maximumSignificantDigits: 15}).format;
  const fmt = v => format(v).length > 19 ? Number(v.toPrecision(10)).toExponential() : format(v);
  const units = (v, unit) => [v, unit].filter(Boolean).join(" ");
  const measureName = (text, unit) => [text, unit].map(v => v?.trim()).filter(Boolean).join(" · ") || null;
  function frame({title, takeaway, note}, target) {
    const root = typeof target === "string" ? document.querySelector(target) : target;
    root.classList.add("vz-chart");
    root.replaceChildren();
    function add(tag, text, className) {
      const el = document.createElement(tag);
      if (className) el.className = className;
      if (text) el.textContent = text;
      root.append(el);
      return el;
    }
    if (title) add("h1", title);
    if (takeaway && takeaway !== title) add("p", takeaway, "vz-summary");
    const host = add("div", null, "vz-plot");
    if (note && note !== takeaway && note !== title) add("footer", note, "vz-note");
    return host;
  }
  api.echarts = ({option, renderer = "svg", height = 380, ...spec}, target) => {
    if (!option || typeof option !== "object") throw Error("Use {title, option:{series:[...]}} with --kind echarts");
    const host = frame(spec, target);
    host.style.height = height + "px";
    if (spec.title) host.setAttribute("aria-label", spec.title);
    return api.mount(host, option, {renderer});
  };

  function plot(spec, target, options) {
    const host = frame(spec, target);
    let width;
    const observer = new ResizeObserver(() => {
      if (width !== host.clientWidth) draw();
    });
    function dispose() {
      observer.disconnect();
      document.removeEventListener("viz-theme-change", draw);
    }
    function draw() {
      if (!host.isConnected) return dispose();
      width = host.clientWidth;
      if (!width) return;
      const tk = api.tokens();
      const opt = options(width, tk);
      const chart = Plot.plot({
        width, height: width < 480 ? 290 : 360, marginTop:36, marginBottom:50, ariaLabel: spec.title,
        ...opt, color: {range: tk.series, ...opt.color},
        style: opt.style ?? {fontFamily:tk.font, fontSize:(spec.kind ? presetFont : 12)+"px", color:tk.ink, background:tk.background}
      });
      host.replaceChildren(chart);
      if (spec.focus != null && spec.kind === "bar") {
        chart.querySelectorAll('[aria-description="values"] text').forEach((el,i) => {
          if (spec.points[i].y === spec.focus) el.classList.add("vz-focus");
        });
      }
      // Align a preset annotation to the nearest edge if a long value would be clipped.
      const label = chart.querySelector('[aria-description="highlight"] text');
      if (label) {
        const r = label.getBoundingClientRect(), frame = host.getBoundingClientRect();
        const dx = Math.max(frame.left + 3 - r.left, Math.min(0, frame.right - 3 - r.right));
        if (dx) label.setAttribute("dx", dx);
      }
    }
    draw();
    observer.observe(host);
    document.addEventListener("viz-theme-change", draw);
    return {dispose, element:host, resize:draw};
  }
  api.plot = ({title, takeaway, note, ...options}, target) =>
    plot({title, takeaway, note}, target, () => options);
  api.quick = (spec, target) => {
    if (spec.kind === "bar" && spec.mark) {
      const extreme = spec.mark === "min" ? d3.min : d3.max;
      spec = {...spec, focus:extreme(spec.points, p => p.y)};
    }
    return plot(spec, target, (width, tk) => preset(spec, width, tk));
  };

  function preset(spec, width, tk) {
    const {kind, x, y, unit, mark, by, points} = spec;
    const narrow = width < 480;
    const color = tk.series[0];
    const measure = measureName(y, unit);
    const marks = [];
    const options = {marks, marginLeft:56, marginTop:mark ? 55 : 38, marginRight:20, marginBottom:54,
      x:{label:x, labelAnchor:"center", labelArrow:false, labelOffset:44, tickPadding:9, ticks:narrow ? 4 : 8},
      y:{label:measure, labelArrow:false, grid:true, ticks:5}};
    const number = v => units(fmt(v), unit);
    const ctx = document.createElement("canvas").getContext("2d");
    ctx.font = presetFont + "px " + tk.font;
    const size = s => Math.ceil(ctx.measureText(s).width);
    // Wrap at a word boundary where possible. Never hide the distinguishing suffix.
    function lines(v, available) {
      const rows = [];
      let row = "";
      for (const part of String(v).match(/\S+\s*/gu) || []) {
        if (row && size(row + part.trimEnd()) > available) {
          rows.push(row.trimEnd()); row = "";
        }
        for (const ch of part) {
          if (row && ch.trim() && size(row + ch) > available) {
            rows.push(row); row = "";
          }
          row += ch;
        }
      }
      rows.push(row.trimEnd());
      return rows;
    }
    // Use compact tick labels only when needed. Keep precise values on marks and tips.
    const compact = new Intl.NumberFormat(lang, {notation:"compact", maximumSignificantDigits:3});
    function scale(values, pixels = 0) {
      const [lo, hi] = d3.extent(values);
      if (lo === hi) {
        const delta = Math.abs(lo) * .1 || 1;
        return {domain:[lo-delta,hi+delta], ticks:[lo], tickFormat:fmt};
      }
      let count = pixels ? Math.min(7, Math.max(1, Math.floor(pixels/42))) : 5;
      for (; count > 0; --count) {
        const ticks = d3.ticks(lo, hi, count);
        if (!ticks.length) continue;
        let tickFormat = fmt;
        if (d3.max(ticks, v => size(fmt(v))) > 48) {
          const brief = v => Math.abs(v) < .001 && v !== 0 ? v.toExponential() : compact.format(v);
          if (new Set(ticks.map(brief)).size === ticks.length) tickFormat = brief;
        }
        const widest = d3.max(ticks, v => size(tickFormat(v)));
        if (!pixels || ticks.length < 2 || pixels*(ticks[1]-ticks[0])/(hi-lo) > widest+9)
          return {ticks, tickFormat};
      }
      return {ticks:[lo<=0 && hi>=0 ? 0 : lo], tickFormat:fmt};
    }
    if (kind === "bar" || kind === "box") {
      const bars = kind === "bar";
      const valid = points.filter(p => p.y != null);
      const labels = [...new Set((bars ? points : valid).map(p => p.x))];
      const signed = d3.min(valid, p => p.y) < 0;
      const counts = p => p.counts.map(format).join(" / ");
      const countsWidth = spec.rate ? d3.max(points, p => size(counts(p))) : 0;
      const value = p => spec.rate ? p.display
        : p.y == null ? "—" : (signed && p.y > 0 ? "+" : "") + fmt(p.y);
      const gap = spec.rate ? countsWidth + 24 : 0;
      const right = bars ? d3.max(points, p => size(value(p))) + 26 : 32;
      const left = Math.max(36, Math.min(Math.floor(width*.37), width-right-gap-125, d3.max(labels,size)+16));
      const above = bars && (narrow || countsWidth > width*.32 || d3.max(labels,size)+12 > left);
      const reading = spec.rate && !above ? p => counts(p)+"   ·   "+value(p) : value;
      const zero = bars && !spec.rate && valid.every(p => p.y === 0);
      const values = valid.map(p => p.y);
      if (bars) values.push(0);
      const start = d3.min(values) ?? 0;
      const end = spec.rate ? 100 : zero ? 1 : d3.max(values);
      const pad = above ? 26 : left;
      const tail = above ? 26 : right + gap;
      const axis = spec.rate ? {domain:[0,100], ticks:width-pad-tail < 245 ? [0,50,100] : [0,25,50,75,100],
        tickFormat:v => v+"%"} : zero ? {domain:[0,1], ticks:[0]} : scale(values, width-pad-tail);
      // Give a long category and its value their own line above the bar. Keep the zero baseline.
      const labelWidth = above ? Math.max(48, width-right-8) : left-10;
      const rows = new Map(labels.map(s => [s, lines(s, labelWidth)]));
      const nameHeight = 20*d3.max([...rows.values()], r => r.length);
      const fullCounts = spec.rate && above;
      const twoRows = fullCounts && countsWidth > width-20;
      const header = nameHeight + (fullCounts ? twoRows ? 32 : 16 : 0);
      const pitch = above ? header+32 : Math.max(bars ? 39 : 48, nameHeight+10);
      const y = {type:"band", label:null, domain:labels, padding:0, tickSize:0,
        tickFormat:v => rows.get(v).join("\n")};
      if (above) y.axis = null;
      Object.assign(options, {
        height:18 + labels.length*pitch + options.marginBottom,
        marginTop:18, marginLeft:pad, marginRight:tail,
        x:{...options.x, grid:!above, label:measure, ...axis}, y
      });
      if (bars) {
        const title = p => p.x + " · " + (spec.rate ? counts(p)+" · "+p.display : number(p.y));
        const ink = p => p.y < 0 ? tk.series[1] : color;
        const fill = p => mark && p.y !== spec.focus ? d3.interpolateRgb(ink(p),tk.background)(.36) : ink(p);
        const insetTop = above ? header+5 : 8;
        const insetBottom = above ? 12 : 8;
        const labelY = above ? -pitch/2+8 : 0;
        marks.push(Plot.barX(valid, {x1:0, x2:"y", y:"x", fill, insetTop, insetBottom, title, tip:true}),
          Plot.tickX(valid.filter(p => p.y === 0), {x:"y", y:"x", strokeWidth:3, stroke:color, insetTop, insetBottom}),
          Plot.text(points, {x:end,y:"x",text:reading,dx:tail-4,textAnchor:"end",dy:labelY,
            fontWeight:650,fontSize:presetFont,ariaDescription:"values"}));
        if (above) {
          marks.push(Plot.text(points, {x:start,y:"x",text:p=>rows.get(p.x).join("\n"),
            dx:4-pad,dy:labelY-8,textAnchor:"start",lineAnchor:"top",lineHeight:1.3,ariaDescription:"categories"}));
          if (signed) marks.push(Plot.tickX(points,{x:0,y:"x",stroke:tk.muted,insetTop:insetTop-2,insetBottom:insetBottom-2}));
        } else marks.push(Plot.ruleX([0],{stroke:tk.muted}));
        if (fullCounts) marks.push(Plot.text(points, {x:start,y:"x",textAnchor:"start",
          text:p=>twoRows?p.counts.map(format).join(" /\n"):counts(p),lineAnchor:"top",
          fill:tk.muted,dx:4-pad,dy:labelY-8+nameHeight,fontSize:12,ariaDescription:"counts"}));
        options.color = {type:"identity"};
      } else {
        marks.push(Plot.boxX(valid, {y:"x", x:"y", stroke:color, fill:color, fillOpacity:.22, tip:true}));
      }
      return options;
    }

    const values = kind === "line" ? spec.series.flatMap(([,a]) => a) : points.map(p => p.y);
    const vertical = scale(values.filter(Number.isFinite));
    Object.assign(options.y, vertical);
    options.marginLeft = Math.max(44, d3.max(vertical.ticks, v => size(vertical.tickFormat(v))) + 14);
    let data = points;
    if (kind === "line") {
      const {series, labels, positions} = spec;
      options.height = narrow ? 280 : 336;
      const domain = positions || d3.range(labels.length);
      const group = series.length > 1;
      data = series.flatMap(([name, values]) =>
        values.map((v, i) => ({group:name, x:domain[i], label:labels[i], y:v ?? NaN})));
      const shortDate = labels.every(v => /^\d{4}-\d\d-\d\d$/.test(v) && v.slice(0,4) === labels[0].slice(0,4));
      const ticks = new Map(domain.map((v, i) => [v, shortDate ? labels[i].slice(5) : lines(labels[i], width*.30).join("\n")]));
      const tickSize = d3.max([...ticks.values()], v => d3.max(v.split("\n"), size));
      options.marginLeft = Math.max(options.marginLeft, Math.ceil(tickSize/2)+4);
      options.marginRight = Math.max(20, Math.ceil(tickSize / 2) + 4);
      const range = width - options.marginLeft - options.marginRight;
      const span = domain.at(-1) - domain[0];
      const pitch = Math.max(1, range-10) / span;
      const step = d3.min(d3.pairs(domain), ([a,b]) => (b-a)*pitch);
      let space = (tickSize+14) / pitch;
      // Preserve every date on short series. Put the month under the first day
      // and under changes of month, even in narrow viewports.
      if (shortDate && step < tickSize+14 && step >= size("00")+3) {
        const units = labels.map(v => v.slice(5,7));
        const starts = domain.filter((_,i) => !i || units[i] !== units[i-1]);
        if (starts.every((v,i) => !i || (v-starts[i-1])*pitch >= size(lang.startsWith("zh") ? "12月" : "Sep")+2)) {
          const month = new Intl.DateTimeFormat(lang || "en", {month:"short", timeZone:"UTC"});
          domain.forEach((v,i) => {
            const label = labels[i].slice(-2);
            ticks.set(v, !i || units[i] !== units[i-1] ? label+"\n"+month.format(new Date(labels[i])) : label);
          });
          space = (size("00")+2)/pitch;
        }
      }
      const shown = [domain[0]];
      for (const v of domain.slice(1, -1)) {
        if (v - shown.at(-1) >= space && domain.at(-1) - v >= space) shown.push(v);
      }
      shown.push(domain.at(-1));
      const extra = 15 * (d3.max(shown, v=>ticks.get(v).split("\n").length)-1);
      options.x = {...options.x, ticks:shown, tickFormat:v => ticks.get(v), inset:5, labelOffset:44+extra};
      options.marginBottom += extra;
      if (extra) options.height = (narrow ? 290 : 360)+extra;
      const missing = domain.filter((_,i) => series.every(([,ys]) => ys[i] == null));
      if (missing.length && step >= 15) {
        const label = lang.startsWith("zh") ? (/^zh-(CN|Hans)/i.test(lang) ? "缺测" : "缺測") : "N/A";
        marks.push(Plot.ruleX(missing, {stroke:tk.muted, strokeOpacity:.11, strokeWidth:Math.min(36,step*.85)}),
          Plot.text(missing, {x:d=>d, frameAnchor:"middle", text:()=>step>=size(label)+5 ? label : lang.startsWith("zh") ? label.split("").join("\n") : "×",
            fill:tk.muted, fontSize:11, ariaDescription:"missing"}));
      }
      const ink = group ? "group" : color;
      const title = p => [group && p.group, p.label, number(p.y)].filter(Boolean).join(" · ");
      if (group) {
        const domain = series.map(([name]) => name);
        options.color = {domain};
        options.symbol = {legend:true, fill:"color", stroke:"none", domain,
          range:["circle","diamond","square","triangle","star","hexagon"]};
      }
      marks.push(Plot.line(data, {x:"x", y:"y", z:"group", stroke:ink, strokeWidth:2.6}),
        Plot.dot(data.filter(p => Number.isFinite(p.y)), {x:"x", y:"y", fill:ink,
          symbol:group ? "group" : "circle", stroke:tk.background, strokeWidth:.8, r:labels.length > 60 ? 2.2 : 3.8, title, tip:true}));
    } else {
      data = points.filter(p => p.y != null);
      Object.assign(options.x, scale(data.map(p => p.x), width-options.marginLeft-32));
      options.x.inset = options.y.inset = 9;
      if (by) {
        const domain = [...new Set(data.map(p => p.group))];
        options.color = {domain};
        options.symbol = {legend:true, fill:"color", stroke:"none", domain,
          range:["circle", "diamond", "triangle", "square", "star", "hexagon"]};
      }
      const title = p => [p.label, p.group, x + " " + fmt(p.x), y + " " + number(p.y)].filter(Boolean).join(" · ");
      marks.push(Plot.dot(data, {x:"x", y:"y", fill:by ? "group" : color, fillOpacity:.87,
        symbol:by ? "group" : "circle", stroke:tk.background, strokeWidth:.7, r:narrow ? 4 : 4.8,
        title, tip:true}));
    }
    if (mark) {
      const valid = data.filter(p => Number.isFinite(p.y));
      const change = spec.change;
      const index = change && change.series*spec.labels.length + change.index;
      const chosen = change ? data[index] : mark === "max" ? d3.greatest(valid, p => p.y)
        : mark === "min" ? d3.least(valid, p => p.y) : valid.at(-1);
      const text = (kind === "dot" && chosen.label) || [
        (by || spec.series?.length > 1) && chosen.group,
        kind === "line" ? chosen.label : fmt(chosen.x),
        change ? change.name + " " + number(Math.abs(change.delta)) : number(chosen.y)
      ].filter(Boolean).join(" · ");
      const [lo, hi] = d3.extent(data, p => p.x);
      const anchor = chosen.x < lo + (hi-lo) * .4 ? "start" : chosen.x > lo + (hi-lo)*.6 ? "end" : "middle";
      if (change) {
        marks.push(Plot.line([data[index-1], chosen], {x:"x", y:"y", stroke:tk.series[1],
          strokeWidth:4, ariaDescription:"change"}));
      }
      // Keep the label outside the data area, including on a crowded line or scatter plot.
      options.marginTop = 67;
      marks.push(Plot.dot([chosen], {x:"x", y:"y", stroke:tk.ink, strokeWidth:1.5, r:8}),
        Plot.text([chosen], {x:"x", frameAnchor:"top", text:() => text, textAnchor:anchor, dy:-46, fontSize:presetFont,
          lineWidth:(width-16)/presetFont, textOverflow:"ellipsis-end",
          fill:tk.ink, stroke:tk.background, strokeWidth:4, fontWeight:650, ariaDescription:"highlight"}));
    }
    return options;
  }
})();
