"""Audit desktop, touch, dark and narrow layouts. Optional screenshots of the first three."""
import argparse
import os
import re
import sys
import tempfile
from pathlib import Path
from playwright.sync_api import Error as PlaywrightError, sync_playwright

VIEWS = ((800, 760, "light"), (360, 800, "light"), (1280, 900, "dark"))
_PROBE = """async () => {
  // Only exercise controls owned by the runtime or its series template.
  const samples=[];
  const measure=MEASURE_PAGE;
  const wait=()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
  function inspectView(baseline,name){
    const current=measure();
    for(const key of ['errors','invalid','controlHits','partial','cut','clipped','hits','smallLabels','contrast']){
      const extra=current[key].filter(x=>!baseline[key].some(y=>JSON.stringify(x)===JSON.stringify(y)));
      if(!extra.length)continue;
      const summary=name+', '+key+': '+extra.slice(0,2).join(' · ');
      samples.push(key==='errors'?{failure:true,summary}:{advice:true,review:key!=='partial'||extra.some(x=>x.startsWith('clip ')),view:true,summary});
    }
  }
  // Redraws replace the picker. Read the live element after every action.
  const picker=()=>document.querySelector('#chart :is(input[type=date],select)[data-viz-probe="line"]:enabled');
  async function withPickedDate(run){
    const start=picker(),step=start?.parentElement.querySelector('.vf-date-step:enabled');
    if(!step&&!start?.options)return run(()=>{});
    const day=start.value;
    const choose=value=>{
      const input=picker();
      if(input){input.value=value;input.dispatchEvent(new Event('change',{bubbles:true}));}
    };
    if(step)step.click();
    else choose(start.selectedIndex?'0':'1');
    await wait();
    const picked=picker()?.value,lost=new Set();
    const label=picker()?.selectedOptions?.[0]?.text||picked;
    if(!picked||picked===day)samples.push({failure:true,summary:'series · date step did not change the reading'});
    try{
      await run(name=>{
        if(picker()?.value===picked)return;
        lost.add(name);
        choose(picked);
      });
    }finally{choose(day);await wait();}
    if(lost.size)samples.push({failure:true,summary:'lost selected date or point '+label+' · '+[...lost].join(', ')});
  }
  const metric=document.querySelector('dash-tabs#metric');
  const other=metric?.querySelector('[role=tab][aria-selected=false]');
  const group=document.querySelector('#groups[role=group] button[aria-pressed]:not([aria-disabled=true])');
  if(metric&&(other||group)&&picker()){
    await withPickedDate(async check=>{
      const actions=[];
      for(const [name,control,reset,attr] of [
        ['metric',other,metric?.querySelector('[role=tab][aria-selected=true]'),'aria-selected'],
        ['filter',group,group,'aria-pressed']
      ]){
        if(!control||!reset)continue;
        const was=control.getAttribute(attr);
        control.click();await wait();check(name);
        const changed=control.getAttribute(attr)!==was;
        if(changed){reset.click();await wait();check(name);}
        if(!changed||control.getAttribute(attr)!==was)samples.push({failure:true,summary:'series · '+name+' switch or return failed'});
        actions.push(name);
      }
      if(actions.length)samples.push({type:'series',changed:true,summary:actions.join(' + ')+' · selected point + return'});
    });
  }
  // Track the bound component, not changes to bookkeeping attributes or other widgets.
  // Old exports lack group targets, so exclude the runtime UI when falling back to the page.
  function artwork(control){
    const root=control.closest('.viz-tweaks-group')?.ariaControlsElements?.[0]||document.body;
    const out=[];
    let nodes=0,canvases=0;
    const paint=s=>out.push(s.color,s.background,s.opacity,s.boxShadow,s.borderRadius,
      s.borderTop,s.borderRight,s.borderBottom,s.borderLeft,s.outline,s.filter,s.transform,s.clipPath,
      s.fontSize,s.fontFamily,s.fontWeight,s.fontStyle,s.textDecoration,s.textShadow,s.letterSpacing,s.textAlign,
      s.fill,s.stroke,s.strokeWidth,s.strokeDasharray,s.d);
    function visit(el){
      if(++nodes>600||el.matches('script,style,template,[hidden],[inert],.viz-tweaks-root,[data-viz-theme-bar],.viz-note-layer,.viz-note-panel,dialog'))return;
      const s=getComputedStyle(el);
      if(s.display==='none'||s.visibility==='hidden'||s.opacity==='0')return;
      const r=el.getBoundingClientRect();
      if(r.width&&r.height||el instanceof SVGElement){
        out.push(el.localName,r.left+scrollX,r.top+scrollY,r.width,r.height);
        paint(s);
        if(el instanceof SVGElement)out.push(el.getAttribute('points'),s.stopColor);
        else for(const pseudo of ['::before','::after']){
          const p=getComputedStyle(el,pseudo);
          if(p.content!=='none'&&p.content!=='normal'&&p.display!=='none'){
            out.push(p.content,p.width,p.height,p.top,p.left);paint(p);
          }
        }
        if(el.matches('input,select,textarea'))out.push(el.value,el.checked);
        if(el instanceof HTMLCanvasElement&&el.width&&el.height&&++canvases<=4){
          // A bounded copy reads the rendered bitmap without taking over the source context.
          const sample=document.createElement('canvas'),scale=Math.min(1,256/Math.max(el.width,el.height));
          sample.width=Math.max(1,Math.round(el.width*scale));
          sample.height=Math.max(1,Math.round(el.height*scale));
          try{
            sample.getContext('2d').drawImage(el,0,0,sample.width,sample.height);
            out.push(sample.toDataURL());
          }catch{ /* Unreadable bitmap: no evidence of a change. */ }
        }
      }
      for(const child of el.childNodes){
        if(nodes>=600)break;
        if(child.nodeType===1)visit(child);
        else if(child.nodeType===3&&child.data.trim())out.push(child.data);
      }
    }
    visit(root);
    return out;
  }
  function sameArtwork(a,b){
    // Only rectangle coordinates are numbers. Scroll/repaint can perturb SVG bounds slightly.
    return a.length===b.length&&a.every((v,i)=>v===b[i]||
      (typeof v==='number'&&typeof b[i]==='number'&&Math.abs(v-b[i])<0.01));
  }
  let remaining=24;
  async function probeDesign(name){
    const design=document.querySelector('.viz-tweaks-toggle[aria-expanded=false]:not([hidden])');
    if(!design)return;
    const baseline=measure(),focus=document.activeElement,x=scrollX,y=scrollY;
    const panel=document.getElementById(design.getAttribute('aria-controls'));
    const steady=document.createElement('style');
    steady.textContent='*,*::before,*::after{transition:none!important;animation-play-state:paused!important}';
    let ok=false,tested=0,updated=0;
    try{
      document.head.append(steady);
      design.click();await wait();
      ok=design.getAttribute('aria-expanded')==='true'&&!!panel?.getBoundingClientRect().width&&
        !!panel.querySelector('.viz-tweak,.viz-tweaks-empty')&&panel.scrollWidth<=panel.clientWidth+1&&
        document.documentElement.scrollWidth<=innerWidth+1;
      inspectView(baseline,name+' controls');
      const controls=panel?.querySelectorAll('.viz-tweak :is(select,input:not(.viz-tweak-entry))')||[];
      const multiple=panel?.querySelectorAll('.viz-tweaks-group').length>1;
      if(controls.length)await withPickedDate(async check=>{
        for(const control of controls){
          const group=multiple&&control.closest('.viz-tweaks-group')?.getAttribute('aria-label');
          const label=[name,group,control.getAttribute('aria-label')].filter(Boolean).join(' · ');
          if(control.matches(':disabled')){
            const reason=control.closest('.viz-tweak').querySelector('.viz-tweak-condition')?.textContent;
            samples.push({advice:true,view:true,summary:label+' · skipped · '+(reason||'disabled')});
            continue;
          }
          if(!remaining){
            samples.push({advice:true,review:true,view:true,summary:name+' · more than 24 controls, check remaining bindings with --test'});
            break;
          }
          remaining--;
          const type=control.type,key=type==='checkbox'?'checked':'value',old=control[key];
          const next=type==='checkbox'?!old:type==='select-one'?[...control.options].find(o=>o.value!==old)?.value:
            type==='color'?(old==='#2266cc'?'#cc4422':'#2266cc'):(old===control.min?control.max:control.min);
          const set=async value=>{
            control[key]=value;
            control.dispatchEvent(new Event(type==='checkbox'||type==='select-one'?'change':'input',{bubbles:true}));
            await wait();
          };
          const before=artwork(control);
          let changed=false;
          try{
            if(next!==undefined)await set(next);
            changed=control[key]!==old&&!sameArtwork(before,artwork(control));
            check(label);
          }finally{
            if(next!==undefined)await set(old);
            check(label);
          }
          if(!sameArtwork(before,artwork(control)))
            samples.push({advice:true,review:true,view:true,summary:label+' · preview did not return to its initial appearance, check with --test'});
          else if(changed)updated++;
          else samples.push({advice:true,review:true,view:true,summary:label+' · no visible change detected, check binding or verify with --test'});
          ok&&=control.isConnected&&control[key]===old;
          tested++;
        }
      });
    }finally{
      if(design.getAttribute('aria-expanded')==='true')design.click();
      steady.remove();
      focus?.focus({preventScroll:true});scrollTo(x,y);await wait();
    }
    ok&&=panel?.hidden&&design.getAttribute('aria-expanded')==='false';
    const edits=tested?' · '+updated+'/'+tested+' edits changed preview and returned':'';
    const summary=name+' controls · open + layout + restore + close'+edits;
    samples.push(ok?{type:'tweak',changed:updated===tested,verified:updated,tested,summary}:{failure:true,summary});
  }
  await probeDesign('design');
  for(const root of [...document.querySelectorAll('.viz-carousel')].slice(0,4)){
    if(root.closest('[inert],[hidden]')||!root.getBoundingClientRect().width)continue;
    const pages=[...root.querySelectorAll(':scope > [data-variant]')];
    if(pages.length<2)continue;
    const picker=root.querySelector(':scope > .viz-carousel-controls > select');
    const active=()=>pages.filter(p=>!p.hidden&&p.getBoundingClientRect().width);
    const original=picker?.selectedIndex,baseline=measure();
    const seen=pages.length>8?[0,Math.floor(pages.length/2),pages.length-1]:pages.map((_,i)=>i);
    const show=async i=>{
      picker.selectedIndex=i;
      picker.dispatchEvent(new Event('change'));
      await wait();
    };
    const valid=i=>active().length===1&&active()[0]===pages[i]&&root.dataset.activeVariant===pages[i].dataset.variant;
    let ok=original>=0&&picker.options.length===pages.length&&valid(original);
    if(ok){
      try{
        for(const i of seen){
          if(i===original)continue;
          await show(i);
          ok&&=valid(i)&&document.documentElement.scrollWidth<=innerWidth+1;
          inspectView(baseline,'design '+(i+1)+' ('+pages[i].dataset.variant+')');
          if(ok)await probeDesign(pages[i].dataset.variant);
        }
      }finally{await show(original);}
      ok&&=valid(original);
    }
    const summary='carousel · '+seen.length+'/'+pages.length+' designs · visibility + return';
    samples.push(ok?{type:'carousel',changed:true,summary}:{failure:true,summary});
  }
  for(const root of [...document.querySelectorAll('.viz-compare')].slice(0,4)){
    if(root.closest('[inert]')||!root.getBoundingClientRect().width)continue;
    const tabs=[...root.querySelectorAll(':scope > dash-tabs > [role=tab]')];
    const pages=[...root.querySelectorAll(':scope > [data-variant]')];
    const original=tabs.findIndex(t=>t.getAttribute('aria-selected')==='true');
    const rect=el=>el.getBoundingClientRect(),h=rect(root).height;
    const selected=()=>pages.filter(p=>!p.inert&&getComputedStyle(p).visibility==='visible');
    const first=selected()[0];let ok=tabs.length===pages.length&&original>=0&&!!first;
    const top=first?rect(first).top-rect(root).top:0;
    const baseline=measure();
    const seen=tabs.length>8?[0,Math.floor(tabs.length/2),tabs.length-1]:tabs.map((_,i)=>i);
    for(const i of seen){
      if(!ok)break;
      tabs[i].click();await wait();
      const panel=pages[i],r=rect(panel);
      ok=selected().length===1&&selected()[0]===panel&&r.width>0&&r.height>0&&
        panel.getAttribute('aria-hidden')==='false'&&tabs[i].getAttribute('aria-selected')==='true'&&
        tabs[i].getAttribute('aria-controls')===panel.id&&panel.getAttribute('aria-labelledby')===tabs[i].id&&
        Math.abs(r.top-rect(root).top-top)<=1&&Math.abs(rect(root).height-h)<=1&&
        document.documentElement.scrollWidth<=innerWidth+1;
      if(!ok||original===i)continue;
      // A layout audit of the initial page alone misses defects on other tabs.
      inspectView(baseline,'page '+(i+1)+' ('+panel.dataset.variant+')');
      await probeDesign(panel.dataset.variant);
    }
    if(original>=0){tabs[original].click();await wait();ok&&=selected()[0]===first;}
    const summary='comparison · '+seen.length+'/'+pages.length+' pages · visibility + stable frame + return';
    samples.push(ok?{type:'views',changed:true,summary}:{failure:true,summary});
  }
  async function probeFigure(fig){
    const out=fig.querySelector(':scope > .vf-out');
    if(!out)return;
    const violations=new Set();
    const checkRules=where=>{
      for(const flag of out.querySelectorAll('[data-viz-check]')){
        const rule=flag.dataset.vizCheck;
        if(violations.has(rule))continue;
        violations.add(rule);
        samples.push({failure:true,summary:'constraint · '+rule+' · '+where});
      }
    };
    checkRules('initial');
    // A numeric readout can change while every sample in its curve is the same point.
    // Ignore ordinary dots, horizontal/vertical lines and legitimate one-frame collapses.
    const collapsed=()=>{
      const found=new Map();
      for(const [j,wrap] of [...out.querySelectorAll('.vf-plot')].entries()){
        const labels=wrap.querySelectorAll('.vf-key > span');
        const paths=wrap.querySelectorAll('svg path[stroke-linejoin="round"]');
        for(const [i,path] of [...paths].entries()){
          const rect=path.getBBox();
          if(rect.width>0.001||rect.height>0.001)continue;
          const commands=path.getAttribute('d')||'';
          const n=(commands.match(/[LV]/g)||[]).length+1;
          if(n<8||path.getTotalLength()>0.001)continue;
          const label=path.getAttribute('data-series')||labels[i]?.textContent||'#'+(i+1);
          found.set(j+'/'+i,{label:label.slice(0,64),n});
        }
      }
      return found;
    };
    const flat=collapsed();
    const vector=()=>Array.from(out.querySelectorAll('svg.vf-paper')).map(e=>e.innerHTML.replace(/vf-cut-[0-9]+/g,'vf-cut')).join('');
    const initialVector=vector();
    const paperFrame=()=>{
      const p=out.querySelector(':scope > .vf-values ~ svg.vf-paper');
      if(p)return {box:p.getAttribute('viewBox'),top:p.getBoundingClientRect().top-out.getBoundingClientRect().top};
    };
    const origin=initialVector&&paperFrame();
    let imageTrials=0,changedVectors=0,shiftReported=false;
    if(out.children.length&&Array.from(out.children).every(e=>e.matches('dl.vf-values,.vf-note'))){
      samples.push({advice:true,summary:'只找到數字或文字。若要求繪圖，請用適合的 --kind 或在 scene 補 ui.plot、ui.layers 等。'});
    }
    const comparePaths=()=>{
      if(!flat.size)return;
      const next=collapsed();
      for(const key of flat.keys())if(!next.has(key))flat.delete(key);
    };
    const take=()=>[...out.querySelectorAll('dl,.vf-map-info,.vf-flow-detail,div.vf-values,.vf-trace header')].map(e=>e.innerText)
      .join(' ').trim().replace(/\\s+/g,' ').slice(0,125)||out.innerText.trim().replace(/\\s+/g,' ').slice(0,96);
    const report=(type,before,where='')=>{
      checkRules(where||type);
      comparePaths();
      const changed=before!==out.innerHTML;
      if(initialVector&&['choice','range'].includes(type)){
        imageTrials++;
        if(vector()!==initialVector)changedVectors++;
        if(origin&&!shiftReported){
          const now=paperFrame();
          if(now&&origin.box===now.box&&Math.abs(now.top-origin.top)>2){
            shiftReported=true;
            samples.push({advice:true,review:true,view:true,summary:'diagram moved '+Math.round(now.top-origin.top)+'px · 同一畫布切換時上下跳動。把可變長的讀數放到圖下或固定高度。'});
          }
        }
      }
      samples.push({type,changed,summary:[where,take()].filter(Boolean).join(' → ')});
    };
    for(const action of ['later','earlier','call','return','call','done','apply','undo']){
      const button=(action==='undo'?fig:out).querySelector('button[data-viz-probe="'+action+'"]:enabled');
      if(!button||button.hasAttribute('data-viz-stop'))continue;
      const previous=out.innerHTML,where=button.getAttribute('aria-label')||button.textContent;
      button.click();await wait();report(action,previous,where);
    }
    const select=fig.querySelector('select[data-viz-probe="line"]:enabled,select[data-viz-probe="choice"]:enabled');
    if(select?.options.length>1){
      const old=select.selectedIndex;
      const choose=i=>{select.selectedIndex=i;select.dispatchEvent(new Event('change',{bubbles:true}))};
      const before=out.innerHTML;
      choose(old===0?select.options.length-1:0);
      await wait();report(select.dataset.vizProbe,before,select.selectedOptions?.[0]?.text||'');choose(old);await wait();
    }
    const datePicker=fig.querySelector('input[type="date"][data-viz-probe="line"]:enabled');
    if(datePicker?.min&&datePicker?.max&&datePicker.min!==datePicker.max){
      const old=datePicker.value,before=out.innerHTML;
      const choose=v=>{datePicker.value=v;datePicker.dispatchEvent(new Event('change',{bubbles:true}))};
      choose(old===datePicker.min?datePicker.max:datePicker.min);
      await wait();report('line',before,datePicker.value);
      choose(old);await wait();
    }
    const sliders=[...fig.querySelectorAll('input[data-viz-probe="range"]:enabled')];
    const motion=sliders.find(e=>e.dataset.vizMotion);
    for(const input of new Set([...sliders.slice(0,2),...(motion?[motion]:[])])){
      const old=input.value;
      const choose=v=>{input.value=v;input.dispatchEvent(new Event('input',{bubbles:true}))};
      const name=input.getAttribute('aria-label')||'value';
      const positions=[input.min,input.max];
      if(input===motion||initialVector){
        // An animation often starts and ends at the same pose. Sample its interior too.
        const n=input===motion&&innerWidth>=700?8:4;
        for(let i=1;i<n;i++)positions.push(String(+input.min+(input.max-input.min)*i/n));
      }
      if(flat.size)positions.push(String(+input.min+(input.max-input.min)*.37));
      const tried=new Set([old]);
      for(const v of positions.filter(x=>x!==''&&+x!==+old)){
        const before=out.innerHTML;
        const previous=input.value;
        choose(v);await wait();
        if(tried.has(input.value)){
          if(input.value!==previous){choose(previous);await wait()}
          continue;
        }
        tried.add(input.value);
        report('range',before,name+'='+input.value);
        if(input===motion||initialVector){
          const bad=[...out.querySelectorAll('svg.vf-paper [d],svg.vf-paper [transform],svg.vf-paper [points]')]
            .some(el=>['d','transform','points'].some(k=>/NaN|Infinity|undefined/.test(el.getAttribute(k)||'')));
          if(bad)samples.push({type:'range',failure:true,summary:name+'='+input.value+' · invalid SVG coordinates'});
        }
      }
      choose(old);await wait();
    }
    // Probe named stops, which may be off the regular animation grid.
    if(motion&&innerWidth>=700){
      const old=motion.value;
      const stops=()=>[...out.querySelectorAll('button[data-viz-stop]:enabled')];
      const targets=[...new Set(stops().map(b=>b.dataset.vizStop))].slice(0,8);
      for(const t of targets){
        const button=stops().find(b=>b.dataset.vizStop===t);
        if(!button)continue;
        const caption=button.innerText.slice(0,64);
        button.click();
        checkRules(caption+'='+t);
        if(Math.abs(+motion.value-t)>1e-8*Math.max(1,Math.abs(+t)))
          samples.push({failure:true,summary:'stop · '+caption+' · '+t+' → '+motion.value});
      }
      if(targets.length){
        const restore=stops().find(b=>+b.dataset.vizStop===+old);
        if(restore)restore.click();
        else{motion.value=old;motion.dispatchEvent(new Event('input',{bubbles:true}))}
      }
    }
    // Check a numeric example repeated after a mode switch. Treat a possible
    // reference value as a review request, never as proof of an error.
    const axis=motion||sliders[0];
    if(innerWidth>=700&&initialVector&&axis&&out.querySelector('.vf-note')&&out.querySelector('.vf-options')){
      const amounts=s=>[...s.replace(/−/g,'-').matchAll(/([+-]?\\d+(?:\\.\\d+)?)\\s*(°|%|℃|[a-zA-Z]+|厘米|公分|毫米|公尺|秒|分|天|元|人|米)/gu)]
        .map(m=>({n:+m[1],unit:m[2],key:(+m[1])+m[2]}));
      const unit=amounts(axis.getAttribute('aria-valuetext')||axis.closest('label')?.querySelector('output')?.value||'')[0]?.unit;
      const notes=()=>[...out.querySelectorAll('.vf-note')].map(el=>el.innerText.trim());
      const examples=notes().flatMap(line=>{
        const numbers=amounts(line);
        if(numbers.length<3)return [];
        return numbers.filter(m=>m.unit===unit&&m.n>=+axis.min&&m.n<=+axis.max)
          .slice(0,4).map(m=>({...m,line,keys:new Set(numbers.map(e=>e.key))}));
      }).slice(0,8);
      const groups=()=>[...out.querySelectorAll('.vf-options')];
      const active=(j,i)=>groups()[j]?.querySelectorAll('button')[i];
      const read=()=>[...out.querySelectorAll('dl.vf-values dd')].map(el=>amounts(el.innerText).map(x=>x.key));
      const move=n=>{
        axis.value=n;axis.dispatchEvent(new Event('input',{bubbles:true}));
      };
      const start=axis.value;
      for(const example of examples){
        for(let j=0;j<Math.min(2,groups().length);j++){
          const buttons=[...groups()[j].querySelectorAll('button')];
          const selected=buttons.findIndex(b=>b.getAttribute('aria-pressed')==='true');
          const other=buttons.findIndex(b=>b.getAttribute('aria-pressed')==='false'&&!b.disabled);
          if(selected<0||other<0||buttons.filter(b=>b.getAttribute('aria-pressed')==='true').length!==1)continue;
          move(example.n);
          if(+axis.value!==example.n||!notes().includes(example.line))continue;
          const old=read();
          const hits=old.flatMap((row,i)=>row.filter(x=>x!==example.key&&example.keys.has(x)).map(x=>[i,x]));
          if(new Set(hits.map(([i,x])=>x)).size<2)continue;
          const button=active(j,other);
          if(!button)continue;
          const name=button.innerText.slice(0,48);
          button.click();move(example.n);await wait();
          const fresh=read();
          const changes=hits.filter(([i,x])=>fresh[i]?.length&&!fresh[i].includes(x));
          if(+axis.value===example.n&&notes().includes(example.line)&&new Set(changes.map(([i])=>i)).size>=2){
            const values=changes.map(([i,x])=>x+' → '+fresh[i].join('/')).join(', ');
            samples.push({advice:true,review:true,summary:'核对固定说明 · '+name+' · '+example.key+' · '+values+' · '+example.line.slice(0,120)});
          }
          checkRules(name+' · '+example.key);
          active(j,selected)?.click();
        }
      }
      if(examples.length&&axis.value!==start)move(start);
    }
    // Only CSV lookups own this marker. Do not exercise an arbitrary form on the page.
    const sourceCount=Number(fig.parentElement?.dataset.vizLookup);
    if(sourceCount){
      const tools=out.querySelector('.vf-find'),table=out.querySelector('table.vf-records');
      const search=tools?.querySelector('input[type=search]'),clear=tools?.querySelector('button');
      const menus=[...tools?.querySelectorAll('select')||[]];
      const rows=()=>[...table.tBodies[0].rows].map(row=>[...row.cells].map(c=>c.textContent));
      const count=()=>tools.querySelector('.vf-match-count')?.textContent;
      if(!table||!search||!clear||!count()){
        samples.push({failure:true,summary:'lookup · missing controls'});
      }else if(!search.value&&menus.every(s=>!s.value)&&!out.querySelector('.vf-table-pages:not([hidden]) button:first-child:enabled')){
        const start=rows(),record=start.at(-1),full=sourceCount+' / '+sourceCount;
        const query=v=>{search.value=v;search.dispatchEvent(new Event('input',{bubbles:true}))};
        let ok=count()===full&&start.length===Math.min(30,sourceCount);
        const text=record?.find(v=>v.trim())?.trim().normalize('NFKC').toLocaleLowerCase().slice(0,40)||'';
        if(text)query(text);
        let tested=0;
        for(const field of menus.slice(0,2)){
          const header=field.closest('label').querySelector('span').textContent;
          const i=[...table.tHead.rows[0].cells].findIndex(c=>c.textContent===header);
          if(!record?.[i])continue;
          field.value=record[i];field.dispatchEvent(new Event('change',{bubbles:true}));
          ok&&=field.value===record[i]&&rows().every(row=>row[i]===record[i]);
          tested++;
        }
        ok&&=rows().some(row=>JSON.stringify(row)===JSON.stringify(record));
        const token='viz-miss-'+Math.random().toString(36).slice(2);
        query(token);
        ok&&=count()==='0 / '+sourceCount;
        clear.click();await wait();
        ok&&=count()===full&&!search.value&&menus.every(s=>!s.value)&&JSON.stringify(rows())===JSON.stringify(start);
        const summary='lookup · '+sourceCount+' rows · search + '+tested+' filters · no matches · reset';
        samples.push(ok?{type:'lookup',changed:true,summary}:{failure:true,summary});
      }
    }
    const nav=fig.querySelector(':scope > .vf-controls .vf-step-nav');
    for(const group of [...fig.querySelectorAll('.vf-switch,.vf-matrix,.vf-flow,.vf-graph,.vf-kin-tree,.vf-share,.vf-bridge,.vf-bands,.vf-sets,.vf-match-grid')].slice(0,4)){
      // Branches can share a first frame. Exercise them through their end states below.
      if(nav&&group.matches('.vf-controls > .vf-switch:first-child')&&group.querySelector('button[data-viz-probe=choice]'))continue;
      const old=group.querySelector('button[data-viz-probe][aria-pressed=true]')||
        (group.matches('.vf-graph')&&fig.querySelector(':scope > .vf-controls [data-viz-probe=overview][aria-pressed=true]'));
      const next=group.querySelector('button[data-viz-probe][aria-pressed=false]');
      if(!old||!next)continue;
      if(group.matches('.vf-graph')&&old.dataset.vizProbe==='overview'){
        const nodes=[...group.querySelectorAll('button[data-viz-probe=node]')];
        const links=[...group.querySelectorAll('.vf-edge[data-from][data-to]')];
        const tested=nodes.length<=16?nodes:[nodes[0],nodes[Math.floor(nodes.length/2)],nodes.at(-1)];
        const check=name=>{
          if(!links.every(e=>e.dataset.active===String(!name||e.dataset.from===name||e.dataset.to===name)))return false;
          if(!group.hasAttribute('data-directions'))return true;
          const lists=[...group.parentElement.nextElementSibling.querySelectorAll('.vf-directions section')];
          if(!name)return lists.length===0;
          return lists.length===2&&lists.every((list,i)=>{
            const expected=new Set(links.filter(e=>e.dataset[i?'from':'to']===name).map(e=>e.dataset[i?'to':'from']));
            const items=[...list.querySelectorAll('li')];
            return expected.size===items.length && (items.length
              ?items.every(e=>e.firstChild?.textContent===e.dataset.neighbor&&expected.delete(e.dataset.neighbor))
              :!!list.querySelector('.vf-empty')?.textContent.trim());
          });
        };
        let ok=check(null)&&links.length===group.querySelectorAll('.vf-edge').length;
        for(const node of tested){
          node.click();
          ok&&=node.getAttribute('aria-pressed')==='true'&&check(node.title);
        }
        old.click();await wait();
        ok&&=old.getAttribute('aria-pressed')==='true'&&check(null);
        const summary='graph · '+tested.length+'/'+nodes.length+' nodes · '+links.length+' directed links · focus + restore';
        samples.push(ok?{type:'node',changed:true,summary}:{failure:true,summary});
        continue;
      }
      const before=out.innerHTML;
      next.click();await wait();report(next.dataset.vizProbe,before,(next.innerText||next.getAttribute('aria-label')||'').slice(0,48));old.click();await wait();
    }
    const field=fig.querySelector('select[data-viz-probe=field]:enabled');
    if(field&&field.options.length>1&&!field.hidden){
      const old=field.selectedIndex,before=out.innerHTML;
      const choose=i=>{field.selectedIndex=i;field.dispatchEvent(new Event('change',{bubbles:true}))};
      choose(old===0?1:0);await wait();report('field',before,field.selectedOptions[0]?.text);
      const active=fig.querySelector('.vf-controls [data-viz-probe=variant][aria-pressed=true]');
      const other=fig.querySelector('.vf-controls [data-viz-probe=variant][aria-pressed=false]');
      if(active&&other){
        const index=field.selectedIndex;
        other.click();await wait();
        const kept=field.selectedIndex===index;
        active.click();await wait();
        samples.push({type:'form',changed:kept&&field.selectedIndex===index,summary:
          [active.innerText,other.innerText,active.innerText,field.selectedOptions[0]?.text].join(' → ')});
      }
      choose(old);
    }
    const picks=fig.querySelector('.vf-pick');
    if(picks){
      const groups=[...picks.querySelectorAll('.vf-pick-row')];
      const reset=fig.querySelector('button[data-pick-reset]'),confirm=fig.querySelector('button[data-pick-confirm]');
      const live=fig.querySelector('.vf-pick-live');
      const empty=live.innerText;
      let ok=confirm.disabled&&reset.disabled;
      groups.forEach((g,i)=>{
        const buttons=g.querySelectorAll('button');
        const b=buttons[i%buttons.length]; b.click();
        ok=ok&&b.getAttribute('aria-pressed')==='true'&&g.querySelectorAll('[aria-pressed=true]').length===1&&
          confirm.disabled===(i<groups.length-1);
      });
      const preview=live.innerText;
      confirm.click();
      ok=ok&&preview!==empty&&preview===live.innerText&&picks.hidden&&confirm.hidden;
      reset.click();await wait();
      ok=ok&&!picks.hidden&&confirm.disabled&&!confirm.hidden&&live.innerText===empty&&!picks.querySelector('[aria-pressed=true]');
      samples.push({type:'pick',changed:ok,failure:!ok,summary:groups.length+' → '+preview.slice(0,96)+' → '+empty.slice(0,28)});
    }
    const fb=fig.querySelector('.vf-form .vf-feedback[role=status]');
    if(fb){
      const initial=fb.textContent;
      for(const button of [...fig.querySelectorAll('.vf-form footer button[data-viz-probe=feedback]:enabled')].slice(0,3)){
        if(!button.getClientRects().length)continue;
        fb.textContent='';
        button.click();await wait();
        const text=fb.innerText.trim();
        samples.push({type:'feedback',changed:!!text,summary:button.innerText+' → '+text.slice(0,100)});
      }
      fb.textContent=initial;
    }
    if(nav){
      const [back,next,reset]=nav.querySelectorAll('button');
      const status=()=>nav.querySelector('output')?.textContent.trim()||'';
      const choices=[...fig.querySelectorAll(':scope > .vf-controls .vf-switch:first-child button[data-viz-probe=choice]')];
      const active=choices.find(e=>e.getAttribute('aria-pressed')==='true');
      const branches=active?[active,...choices.filter(e=>e!==active).slice(0,2)]:[null];
      for(const choice of branches){
        if(choice)choice.click();
        if(!reset.disabled)reset.click();
        const origin=status(),before=out.innerHTML;
        const length=Number(origin.split('/').pop())||0;
        if(next.disabled){
          if(choice)samples.push({type:'step',changed:choice.getAttribute('aria-pressed')==='true'&&!!take(),
            summary:[choice.innerText,origin,take()].join(' · ')});
          continue;
        }
        let steps=0;
        // The step component renders synchronously. Limit work on long computed traces.
        while(!next.disabled&&steps<(length<=16?16:2)){next.click();comparePaths();steps++}
        await wait();
        const last=status(),answer=out.querySelector('.vf-note')?.innerText?.slice(0,80);
        const reading=take();
        const summary=answer&&!reading.endsWith(answer)?[reading,answer].filter(Boolean).join(' · '):reading;
        const updated=out.innerHTML!==before;
        const changed=last!==origin;
        if(!back.disabled)back.click();
        const backward=status()!==last;
        if(!reset.disabled)reset.click();
        const restored=origin===status();
        const selected=!choice||choice.getAttribute('aria-pressed')==='true';
        samples.push({type:'step',changed:selected&&updated&&changed&&backward&&restored,
          summary:[choice?.innerText,origin+' → '+last,summary,
            'back '+(backward?'OK':'check')+', reset '+(restored?'OK':'check')].filter(Boolean).join(' · ')});
      }
      if(active)active.click();
      await wait();
    }
    const area=fig.querySelector('.vf-only input[type=checkbox]');
    if(area){
      const before=out.innerHTML;
      area.click();await wait();report('filter',before,fig.querySelectorAll('circle.vf-choice-point').length+' points');area.click();
    }
    const pager=fig.querySelector('.vf-turn');
    if(pager){
      const act=key=>pager.querySelector('[data-act='+key+']');
      if(!act('next').disabled){
        const t=()=>pager.querySelector('output').textContent;
        const start=t(),a=out.innerHTML;
        act('next').click();await wait();
        const end=t(),b=out.innerHTML;
        const q=out.querySelector('.vf-tile:enabled:not([aria-pressed=true])');
        if(q)q.click();
        const detail=out.querySelector('.vf-field-inspect,.vf-fold-info')?.innerText?.slice(0,120);
        act('back').click();await wait();const back=start===t();
        act('next').click();act('reset').click();await wait();
        const ok=start!==end&&a!==b&&back&&start===t();
        samples.push({type:'turn',changed:ok,failure:!ok,summary:start+' → '+end+' → '+t()+' '+(detail||'')});
        const tiles=()=>[...out.querySelectorAll('button.vf-tile')];
        if(out.querySelector('.vf-field-counts')){
          const state=()=>tiles().map(b=>b.dataset.state).join(',');
          const summary=[],before=state();
          let valid=true;
          function record(){
            const counts=Array.from(out.querySelectorAll('.vf-field-counts b'),b=>+b.textContent);
            const actual=counts.map(()=>0);
            for(const b of tiles())actual[+b.dataset.state]++;
            valid=valid&&counts.length>0&&counts.join(',')===actual.join(',');
            summary.push(t()+' ['+counts.join(', ')+']');
          }
          record();
          let prev,beforeTime;
          for(let i=0;i<2&&!act('next').disabled;i++){
            prev=state();beforeTime=t();
            act('next').click();record();
            valid=valid&&t()!==beforeTime;
          }
          act('back').click();
          valid=valid&&t()===beforeTime&&state()===prev;
          act('reset').click();
          valid=valid&&t()===start&&state()===before;
          samples.push({type:'field',changed:valid,failure:!valid,summary:summary.join(' → ')+' · counts, back, reset'});
        }
        if(out.querySelector('.vf-fold-tools')){
          for(let i=0;i<14&&!act('next').disabled;i++)act('next').click();
          const caption=out.querySelector('.vf-fold-title')?.innerText;
          const ink=out.querySelector('.vf-fold-tools [data-mode="1"]');
          if(ink)ink.click();
          const cell=out.querySelector('button.vf-tile:enabled');
          const depth=Number(cell?.dataset.depth);
          cell?.click();
          const addresses=out.querySelector('.vf-fold-trace')?.textContent||'';
          const coords=addresses.match(/\\(\\d+, \\d+\\)/g)||[];
          let valid=act('next').disabled&&depth>0&&coords.length===depth&&new Set(coords).size===depth;
          for(let i=0;i<14&&!act('back').disabled;i++)act('back').click();
          const painted=()=>tiles().filter(b=>+b.dataset.ink>0).length;
          const tracked=tiles().filter(b=>b.getAttribute('aria-pressed')==='true');
          const positions=new Set(tracked.map(b=>b.getAttribute('aria-label').split(' · ')[0]));
          valid=valid&&t()===start&&painted()===(ink?depth:0)&&positions.size===depth&&coords.every(x=>positions.has(x));
          act('reset').click();
          valid=valid&&painted()===0&&!out.querySelector('.vf-fold-trace');
          samples.push({type:'fold',changed:valid,failure:!valid,summary:caption+' → '+addresses.slice(0,110)+' · unfold, reset'});
        }
      }
    }
    // Exercise only explicit local scene controls. Do not trigger arbitrary page handlers.
    const multi=[...fig.querySelectorAll('.vf-multi input:enabled')];
    if(multi.length){
      const input=multi.find(m=>!m.checked)||multi[0],initial=input.checked;
      input.click();await wait();
      const changed=input.checked!==initial;
      const reading=take();
      if(changed)input.click();
      await wait();
      samples.push({type:'multiple',changed:changed&&input.checked===initial,summary:input.getAttribute('aria-label')+' → '+reading});
    }
    const sort=out.querySelector('.vf-table thead th button');
    if(sort){
      const header=sort.parentElement;
      sort.click();
      const asc=header.getAttribute('aria-sort');
      sort.click();
      const desc=header.getAttribute('aria-sort');
      samples.push({type:'table sort',changed:asc==='ascending'&&desc==='descending',summary:asc+' → '+desc});
    }
    for(const [kind,selector] of [
       ['detail','.va-row[data-viz-probe=detail][aria-pressed=false]'],
       ['category',':is(.vf-category,.vf-break-row)[data-viz-probe=category][aria-pressed=false]'],
       ['row','.vf-table tbody button[aria-pressed=false]'],
       ['choice','.vf-options button[aria-pressed=false]'],
       ['shape','.vf-paper [data-viz-probe=shape]:not([aria-pressed=true])']
    ]){
      const node=out.querySelector(selector);
      if(!node)continue;
      const before=out.innerHTML,label=(node.getAttribute('aria-label')||node.textContent).trim().slice(0,48);
      node.dispatchEvent(new MouseEvent('click',{bubbles:true}));
      await wait();report(kind,before,label);
    }
    const reset=fig.querySelector('.vf-reset:not(.vf-center)');
    if(reset){
      const slider=fig.querySelector('input[type=range]:enabled');
      const before=out.innerHTML;
      if(slider){
        slider.value=slider.value===slider.max?slider.min:slider.max;
        slider.dispatchEvent(new Event('input',{bubbles:true}));
      }
      const middle=out.innerHTML;
      reset.click();await wait();
      const changed=before!==out.innerHTML||middle!==out.innerHTML;
      if(changed||slider)samples.push({type:'reset',changed,summary:take()});
    }
    if(imageTrials>0&&changedVectors===0){
      samples.push({advice:true,summary:'調整參數後繪圖內容保持不變。若要求圖隨參數變化，請檢查圖層是否使用狀態值。'});
    }
    for(const {label,n} of flat.values()){
      samples.push({type:'curve',changed:false,failure:true,summary:
        label+' · '+n+' 個取樣點始終重合，沒有可見曲線。請檢查取樣函式是否使用自己的參數。連續曲線可用 fn:u=>[x(u),y(u)] 和 domain。單點用 line:false。'});
    }
    await wait();
  }
  for(const fig of [...document.querySelectorAll('.vf')].slice(0,4)){
    // Inert comparison pages have geometry but their visible text is empty.
    // Activate the page before exercising its controls, then restore the original view.
    const restore=[];
    try {
      for(let pane=fig;pane;pane=pane.parentElement){
        if(!pane.matches('.viz-compare > [data-variant][inert]'))continue;
        const tabs=pane.parentElement.querySelector(':scope > dash-tabs');
        if(!tabs)continue;
        restore.push([tabs,tabs.value]);
        tabs.value=pane.dataset.variant.trim();
      }
      if(restore.length)await wait();
      if(!fig.closest('[inert],[hidden]'))await probeFigure(fig);
    } finally {
      for(const [tabs,value] of restore)tabs.value=value;
      if(restore.length)await wait();
    }
  }
  const frames=document.querySelector('viz-stack-trace');
  if(frames?.querySelector('[data-runtime-toggle]')){
    const visible=()=>[...frames.querySelectorAll('.st-frame-head')].filter(x=>x.getBoundingClientRect().width>0).length;
    const before=visible();
    frames.querySelector('[data-runtime-toggle]').click();await wait();
    const middle=visible();
    frames.querySelector('[data-runtime-toggle]').click();await wait();
    const restored=visible();
    samples.push({type:'runtime',changed:before!==middle||restored!==middle,summary:[before,middle,restored].join(' → ')+' visible frames'});
  }
  for(const filter of [...document.querySelectorAll('dash-filters select')].slice(0,2)){
    if(filter.options.length<2)continue;
    const summary=()=>document.querySelector('#viz-summary')?.innerText?.replace(/\\s+/g,' ').slice(0,120)||'';
    const table=()=>document.querySelector('dash-table tbody')?.innerText||'';
    const prev=summary(),rows=table(),idx=filter.selectedIndex;
    const select=i=>{filter.selectedIndex=i;filter.dispatchEvent(new Event('change',{bubbles:true}))};
    const choices=[...filter.options].map((o,i)=>i).filter(i=>i!==idx);
    for(const i of choices.slice(0,window.innerWidth>=700?4:1)){
      select(i);await wait();
      const s=summary();
      const n=document.querySelector('#viz-daily select')?.options.length;
      samples.push({type:'category',changed:s!==prev||table()!==rows,
        summary:[filter.options[i].text,s,n?n+' dates':''].filter(Boolean).join(' · ')});
    }
    select(idx);await wait();
  }
  // Exercise both directions on the measure used for the trend.
  const grid=document.querySelector('dash-table[data-trend-column]');
  if(grid){
    const k=Number(grid.dataset.trendColumn);
    const header=()=>grid.querySelectorAll('thead th')[k];
    for(let j=0;j<2;j++){
      const before=header()?.getAttribute('aria-sort');
      const button=header()?.querySelector('button');
      if(!button)break;
      button.click();await wait();
      const after=header()?.getAttribute('aria-sort');
      const cells=[...grid.querySelectorAll('tbody tr')].slice(0,3).map(r=>r.cells[k]?.innerText);
      samples.push({type:'dash-table',changed:before!==after&&['ascending','descending'].includes(after),
        summary:header()?.innerText+' · '+after+' · '+cells.join(' | ')});
    }
  }
  for(const cal of document.querySelectorAll('viz-calendar[interactive]')){
    const shown=el=>el.getBoundingClientRect().width>0;
    const days=[...cal.querySelectorAll('.cal-pick button')].filter(shown);
    const current=days.find(b=>b.getAttribute('aria-pressed')==='true');
    const hours=[...cal.querySelectorAll('.cal-hour-label')].filter(shown);
    const limits=hours.length?[hours[0].innerText,hours.at(-1).innerText].join('–'):'';
    const events=()=>[...cal.querySelectorAll('button.cal-event')].filter(shown);
    if(current&&days.length>1){
      const other=days.filter(d=>d!==current);
      const next=other.find(d=>Number.parseInt(d.querySelector('small')?.innerText,10)>0)||other[0];
      const prior=cal.querySelector('.cal-current');
      next.click();await wait();
      const visible=cal.querySelector('.cal-current');
      const picked=events();
      if(picked.length)picked[0].click();
      const detail=cal.querySelector('.cal-selected')?.innerText||'';
      const ok=!!visible&&prior!==visible&&shown(visible)&&(!picked.length||!!detail);
      current.click();await wait();
      samples.push({type:'day',changed:ok&&cal.querySelector('.cal-current')===prior,
        summary:[limits,next.getAttribute('aria-label'),detail,'return'].filter(Boolean).join(' · ')});
    }
    const visible=events().slice(0,12);
    if(visible.length){
      const box=el=>el.getBoundingClientRect();
      const pairs=visible.reduce((n,el,i)=>{
        const a=box(el);
        return n+visible.slice(i+1).filter(e=>{
          const b=box(e);
          return Math.min(a.right,b.right)-Math.max(a.left,b.left)>1&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1;
        }).length;
      },0);
      const detail=cal.querySelector('.cal-selected');
      const readings=[];
      for(const button of visible.slice(0,6)){
        button.click();
        if(detail?.innerText.trim())readings.push(detail.innerText.trim());
      }
      samples.push({type:'viz-calendar[interactive]',changed:!pairs&&readings.length===Math.min(visible.length,6),
        summary:[limits,visible.length+' events, '+pairs+' obstructed pairs',...readings].join(' · ')});
    }
  }
  for(const [tag,selector,summary] of [
    ['viz-waterfall','.wf-row:not([aria-pressed=true])','.viz-widget-detail'],
    ['viz-calendar[interactive]','button.cal-month-event','.cal-selected'],
    ['viz-flame-chart','button.fl-bar:not([aria-pressed=true])','.viz-widget-detail'],
    ['viz-stack-trace','button.st-frame-head','.st-frame[aria-selected=true]'],
    ['dash-table:not([data-trend-column])','thead th button','tbody tr']
  ]){
    const widget=document.querySelector(tag);
    if(!widget)continue;
    const targets=[...widget.querySelectorAll(selector)].filter(b=>b.getBoundingClientRect().width>0);
    if(!targets.length)continue;
    const before=widget.innerHTML;
    targets.at(-1).click();await wait();
    samples.push({type:tag,changed:widget.innerHTML!==before,summary:(widget.querySelector(summary)?.innerText||'').trim().replace(/\\s+/g,' ').slice(0,130)});
  }
  return samples;
}"""
METRICS = """() => {
  const box=e=>e.getBoundingClientRect();
  const visible=e=>box(e).width>0&&box(e).height>0&&getComputedStyle(e).visibility!=='hidden';
  const all=s=>[...document.querySelectorAll(s)].filter(visible);
  const texts=all('svg text').filter(t=>t.textContent.trim()&&getComputedStyle(t).opacity!=='0').slice(0,160);
  const rectangles=texts.map(box), hits=[];
  // Check the actual SVG viewport, not just document scrollWidth. Respect deliberate overflow.
  const clipped=[];
  for(const [i,t] of texts.entries()){
    if(t.closest('defs,clipPath,mask,marker,symbol'))continue;
    const svg=t.ownerSVGElement;
    if(!svg)continue;
    const style=getComputedStyle(svg),r=rectangles[i],v=box(svg);
    const verticalSlack=Math.max(2,Math.min(4,r.height*.16));
    if((style.overflowX!=='visible'&&(r.left<v.left-2||r.right>v.right+2))||
       (style.overflowY!=='visible'&&(r.top<v.top-verticalSlack||r.bottom>v.bottom+verticalSlack))){
      clipped.push(t.textContent.trim().slice(0,42));
      if(clipped.length===4)break;
    }
  }
  // Be specific about units so code examples, mathematical infinity and missing-value legends are allowed.
  const invalid=new Set();
  const invalidReading=/(?:^|[^a-zA-Z0-9_])(?:NaN|undefined|null|[-+]?Infinity)\\s*(?:[%°℃‰$€¥]|分鐘|分钟|個百分點|个百分点|天|小時|小时|秒|元|人|公[分尺里]|[毫千]?[米克]|件|筆|次|(?:[cmk]?m|px|kg|hours?|hrs?|mins?|minutes?|ms|sec(?:ond)?s?|USD|s)\\b)/;
  function examine(value,kind){
    if(!value||invalid.size>=4)return;
    const pos=value.search(invalidReading);
    if(pos>=0)invalid.add(kind+' '+value.slice(Math.max(0,pos-18),pos+32).trim().replace(/\\s+/g,' '));
  }
  const attributes=['title','aria-label','aria-valuetext','data-tooltip'];
  const readable=document.querySelectorAll('svg title,svg desc,[title],[aria-label],[aria-valuetext],[data-tooltip]');
  for(const e of readable){
    const child=e.localName==='title'||e.localName==='desc';
    if(child){
      if(invalidReading.test(e.textContent)&&visible(e.parentElement))examine(e.textContent,e.localName);
    }else for(const a of attributes){
      const value=e.getAttribute(a);
      if(value&&invalidReading.test(value)&&visible(e))examine(value,a);
    }
    if(invalid.size>=4)break;
  }
  examine(document.body.innerText,'text');
  // Conservative check for nearly invisible HTML text on solid surfaces.
  // Skip disabled controls, complex backgrounds and off-screen equivalents.
  function lowContrast(){
    const result=[],cache=new Map(),style=new WeakMap(),canvas=document.createElement('canvas');
    canvas.width=canvas.height=1;
    const ctx=canvas.getContext('2d',{willReadFrequently:true});
    if(!ctx)return result;
    const color=value=>{
      if(!cache.has(value)){
        ctx.clearRect(0,0,1,1);ctx.fillStyle=value;ctx.fillRect(0,0,1,1);
        cache.set(value,Array.from(ctx.getImageData(0,0,1,1).data,x=>x/255));
      }
      return cache.get(value);
    };
    const mix=(a,b)=>[0,1,2].map(i=>a[i]*a[3]+b[i]*(1-a[3]));
    const lum=c=>c.slice(0,3).reduce((sum,x,i)=>sum+[.2126,.7152,.0722][i]*
      (x<=.04045?x/12.92:((x+.055)/1.055)**2.4),0);
    const get=node=>{
      if(!style.has(node))style.set(node,getComputedStyle(node));
      return style.get(node);
    };
    const elements=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
    let count=0;
    for(let node=elements.nextNode();node&&count<200&&result.length<4;node=elements.nextNode()){
      const el=node.parentElement,label=node.data.trim();
      if(!label||!(el instanceof HTMLElement)||el.closest('script,style,option,textarea,template,noscript,canvas,:disabled,[aria-disabled=true],[aria-hidden=true],.sr-only,.visually-hidden'))continue;
      count++;
      const r=box(el),fg=get(el);
      if(r.width<3||r.height<4||r.right<0||r.bottom<0||fg.visibility!=='visible'||fg.textShadow!=='none')continue;
      const stack=[];
      for(let p=el;p;p=p.parentElement){
        const s=get(p);
        if(s.backgroundImage!=='none'||Number(s.opacity)<.99||s.mixBlendMode!=='normal'||s.filter!=='none'){stack.length=0;break}
        // A label may be positioned entirely outside a narrow coloured bar.
        if(p!==el){
          const outer=box(p);
          if(outer.width>0&&outer.height>0&&
             (outer.right<=r.left||outer.left>=r.right||outer.bottom<=r.top||outer.top>=r.bottom))continue;
        }
        const c=color(s.backgroundColor);
        stack.push(c);
        if(c[3]===1)break;
      }
      if(!stack.length||stack.at(-1)[3]<1)continue;
      const bg=stack.reduceRight((b,a)=>mix(a,b));
      const a=lum(bg)+.05,b=lum(mix(color(fg.color),bg))+.05,ratio=Math.max(a/b,b/a);
      if(ratio<2.5)result.push(label.slice(0,36)+' ('+ratio.toFixed(2)+':1)');
    }
    return result;
  }
  const smallLabels=texts.filter(e=>{
    const m=e.getScreenCTM();
    if(!m||!e.textContent.trim())return false;
    return Math.hypot(m.c,m.d)*parseFloat(getComputedStyle(e).fontSize)<10.95;
  }).map(e=>e.textContent.trim().slice(0,40));
  for(let i=0;i<texts.length && hits.length<4;i++)for(let j=i+1;j<texts.length;j++){
    const a=rectangles[i],b=rectangles[j];
    const dx=Math.min(a.right,b.right)-Math.max(a.left,b.left);
    const dy=Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top);
    // Full-height horizontal overlap joins adjacent labels even at 2–3 px.
    const sameLine=dy>=Math.min(a.height,b.height)*.65;
    if(dy>3 && dx>(sameLine?2:3))
      hits.push([texts[i].textContent.slice(0,32),texts[j].textContent.slice(0,32)]);
  }
  const charts=all('svg,canvas,.vf-cells,.vf-matrix,.vf-strip,.vf-limit-plot,.vf-groups,.vf-breakdown,.vf-grid-board,.vf-flow').filter(e=>box(e).width>=60 && box(e).height>=10);
  // Page width can look fine while a nested scroller shows only half a diagram.
  const partial=[];
  for(const el of charts.filter(e=>e.matches('svg,canvas')).slice(0,32)){
    const r=box(el);
    if(r.width<120||r.height<42||el.closest('svg svg'))continue;
    for(let parent=el.parentElement;parent&&parent!==document.body;parent=parent.parentElement){
      if(!parent.clientWidth||r.width<parent.clientWidth*1.25)continue;
      const mode=getComputedStyle(parent).overflowX;
      if(mode==='visible')continue;
      const kind=['auto','scroll'].includes(mode)?'scroll':'clip';
      partial.push(kind+' '+el.localName+' '+Math.round(r.width)+'px in '+parent.clientWidth+'px');
      break;
    }
    if(partial.length===3)break;
  }
  const content=all('table,.vf-out,.viz-widget-surface,.viz-calendar-surface,figure,img,[role=img],dialog,form');
  const elements=all('button,select,input,textarea,[role=button]')
    .filter(e=>!e.matches('[data-viz-theme-toggle],[data-viz-annotate-toggle]'));
  const selectable=elements.filter(e=>!e.matches(':disabled,[aria-disabled="true"]'));
  // Touch hit areas can overlap without increasing scrollWidth. Ignore
  // shared borders, hidden variants and nested controls.
  const controlHits=[], groups=new Map();
  for (const el of selectable.slice(0,240)) {
    if (!el.matches('button,select')) continue;
    const style=getComputedStyle(el);
    if (style.pointerEvents==='none'||style.opacity==='0'||el.closest('[inert],[aria-hidden=true]')) continue;
    const r=box(el);
    if (r.width<8||r.height<8) continue;
    const peers=groups.get(el.parentElement)||[];
    const label=(el.getAttribute('aria-label')||el.innerText||el.id||el.localName).trim().slice(0,32);
    for (const p of peers) {
      const dx=Math.min(r.right,p.right)-Math.max(r.left,p.left);
      const dy=Math.min(r.bottom,p.bottom)-Math.max(r.top,p.top);
      if (dx>2 && dy>2) {
        controlHits.push([p.label,label,Math.round(dx)+'×'+Math.round(dy)+'px']);
        if(controlHits.length===3)break;
      }
    }
    if(controlHits.length===3)break;
    peers.push({left:r.left,right:r.right,top:r.top,bottom:r.bottom,label});
    groups.set(el.parentElement,peers);
  }
  let vals=all('dl.vf-values,dl.vf-totals,.vo-panel,.vo-plan,.vp-run,.vf-trace header,.vf-flow-detail,.vf-map-info,.cal-selected,.viz-widget-detail,.st-error')
      .map(e=>e.innerText).join(' ').replace(/\\s+/g,' ').trim().slice(0,170);
  const seats=all('.vf-chair');
  const read=s=>all(s).map(e=>(e.innerText||e.textContent||'').trim().replace(/\\s+/g,' ')).join(' · ');
  if(all(".vz-chart").length){
    // Echo the rendered ticks, not the requested domain. Formatting can shift dates.
    const ticks=all('.vz-plot [aria-label="x-axis tick label"] text').map(e=>e.textContent.trim()).filter(Boolean);
    const axis=ticks.length ? 'x: '+ticks[0]+(ticks.length>1?' … '+ticks.at(-1):'') : '';
    const labels=all('.vz-plot [aria-label="y-axis tick label"] text,.vz-plot [aria-description="categories"] text');
    const bars=all('.vz-plot [aria-description="values"] text');
    const counts=all('.vz-plot [aria-description="counts"] text');
    const marked=document.querySelector('.vz-plot [aria-description="highlight"] text');
    const highlight=marked?.querySelector("title")?.textContent||marked?.textContent;
    const chartValues=[highlight,read('.vz-summary'),bars.map((t,i)=>
      [labels[i]?.textContent,counts[i]?.querySelector("title")?.textContent||counts[i]?.textContent,t.textContent].filter(Boolean).join(' ')).join(' · '),read('.vz-note')].filter(Boolean).join(' · ')||read(".vz-plot");
    vals=[axis,chartValues].filter(Boolean).join(' · ');
  }else if(seats.length){
    const taken=seats.filter(e=>e.dataset.empty==='false');
    vals=seats.length+' seats, '+taken.length+' occupied, '+(seats.length-taken.length)+' empty · '+read('.vf-seat-name');
  }else if(all('.vf-roster-status').length){
    vals=read('.vf-roster-status')+' · '+all('.vf-named-sets svg')[0]?.getAttribute('aria-label');
  }else if(all('.vf-pr-head').length){
    const wins=all('.vf-draw-leaf[data-hit=true]:not([data-possible=false])').length;
    vals=read('.vf-pr-head,.vf-pr-foot')+' · '+wins+(wins===1?' winning path':' winning paths');
  }else if(all('.vf-equal').length){
    vals+=' · '+read('.vf-equal');
  }else if(all('.vf-rates-table').length){
    vals=read('.vf-rates-table tr')+' · flagged '+all('.vf-rates-table td[data-low=true]').length;
  }else if(all('.vf-way-leg').length){
    vals=read('.vf-directions,.vf-way-name,.vf-way-length,.vf-way-notes');
  }else if(all('.vf-projections').length){
    vals=all('.vf-projections svg').map(e=>e.getAttribute('aria-label')).join(' · ');
  }else if(all('.vf-angle-layout').length){
    vals=all('.vf-angle-figure svg')[0]?.getAttribute('aria-label')||'';
  }else if(all('.vf-slots').length){
    vals=read('.vf-slot-info,.vf-slot-legend')+' · '+all('.vf-booked').length+' bookings';
  }else if(all('.vf-horizontal').length){
    vals=read('.vf-horizontal,.vf-point-label');
  }else if(!vals&&!selectable.length){
    vals=read('.vf-out');
  }
  if(!vals) vals=read("output,[role=status],main h1,main h2").slice(0,160);
  // Detect paired markup in plain-text takeaways only. Never interpret it as HTML.
  const summaryMarkup=all('.vf-summary,.vz-summary').some(e=>
    /<(b|i|em|strong|u|mark|span)\\b[^>]*>[^<>]+<\\/\\1\\s*>|(?:^|[^A-Za-z0-9_*])\\*\\*[^*\\s](?:[^*]*[^*\\s])?\\*\\*(?![A-Za-z0-9_*])/i.test(e.textContent));
  const headline=read('.vf-summary,.vf-bridge-net');
  if(headline) vals=[headline,vals].filter(Boolean).join(' · ');
  vals=vals.slice(0,350);
  const layout=charts.filter(e=>!e.closest("svg svg")).slice(0,4).map(e=>{
    const r=box(e);
    return e.localName+" "+Math.round(r.width)+"×"+Math.round(r.height)+" @"+Math.round(r.x)+","+Math.round(r.y);
  });
  const cut=all("button,output,label,h1,h2,h3,th,td,figcaption").filter(e=>{
    if(!e.clientWidth||!e.textContent.trim()||e.title)return false;
    const s=getComputedStyle(e);
    return (["clip","hidden"].includes(s.overflowX)&&e.scrollWidth>e.clientWidth+2)||
           (["clip","hidden"].includes(s.overflowY)&&e.scrollHeight>e.clientHeight+2);
  }).slice(0,4).map(e=>e.localName+" "+e.textContent.trim().slice(0,36));
  return {width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight,vals,layout,cut,summaryMarkup,controlHits,partial,
          text:document.body.innerText.trim().length,charts:charts.length,blocks:content.length,smallLabels:smallLabels.slice(0,5),
          controls:elements.length,enabled:selectable.length,clipped,contrast:lowContrast(),invalid:[...invalid],hits:hits.slice(0,4),errors:all('.viz-widget-error').map(e=>e.innerText)};
}"""

PROBE = _PROBE.replace("MEASURE_PAGE", METRICS)

TWEAK_VIEW = """async () => {
  const toggle=document.querySelector('.viz-tweaks-toggle[aria-expanded=false]:not([hidden])');
  if(!toggle)return;
  const panel=document.getElementById(toggle.getAttribute('aria-controls'));
  const focus=document.activeElement,x=scrollX,y=scrollY;
  const wait=()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
  try{
    toggle.click();await wait();
    if(!panel?.querySelector('.viz-tweak'))return;
    const tray=panel.getBoundingClientRect();
    if(!tray.width||tray.bottom>innerHeight+1||panel.scrollWidth>panel.clientWidth+1)
      return 'design controls outside viewport';
    for(const group of [...panel.querySelectorAll('.viz-tweaks-group')].slice(0,24)){
      const field=group.querySelector(':is(select,input):enabled');
      if(!field)continue;
      field.focus({preventScroll:true});await wait();
      const root=group.ariaControlsElements?.[0];
      const first=selector=>[...(root||document).querySelectorAll(selector)].find(el=>
        !el.closest('[hidden],[inert],[aria-hidden=true]')&&el.getBoundingClientRect().height);
      const target=root?.matches('[data-tweak-target]')?root:
        first('[data-tweak-target]')||first('.vf-plot,.vf-line-plot,.viz-widget-surface,canvas')||root;
      if(!target)continue;
      const r=target.getBoundingClientRect(),limit=Math.min(innerHeight,tray.top);
      const seen=Math.max(0,Math.min(r.bottom,limit)-Math.max(r.top,0));
      if(seen<0.8*Math.min(limit,r.height)||limit<innerHeight*0.4)
        return group.getAttribute('aria-label')+' · design controls obscure artwork ('+Math.round(seen)+'/'+Math.round(r.height)+'px visible)';
    }
  }finally{
    if(toggle.getAttribute('aria-expanded')==='true')toggle.click();
    focus?.focus({preventScroll:true});scrollTo(x,y);await wait();
  }
}"""

THEME_PROBE = """async () => {
  const btn = document.querySelector('[data-viz-theme-toggle]');
  if (!btn) return [];
  const root = document.documentElement;
  const wait = () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const sample = document.createElement('span');
  sample.setAttribute('aria-hidden', 'true');
  sample.style.cssText = 'position:absolute;width:0;height:0;overflow:hidden;visibility:hidden;pointer-events:none;color:var(--background)';
  document.body.append(sample);
  const read = () => ({
    theme: root.dataset.vizTheme || '',
    label: btn.getAttribute('aria-label') || '',
    color: getComputedStyle(sample).color,
    scheme: getComputedStyle(root).colorScheme,
  });
  const before = read();
  btn.click(); await wait();
  const after = read();
  btn.click(); await wait();
  const back = read();
  sample.remove();
  const ok = (after.theme === 'light' || after.theme === 'dark') &&
    after.scheme === after.theme && after.color !== before.color &&
    after.label !== before.label && back.color === before.color && back.label === before.label;
  return [{type: 'theme', changed: ok, failure: !ok,
    summary: [before.label, after.label, 'restore'].join(' → ')}];
}"""


def needs_review(key, values):
    """Allow intentional horizontal scrolling without suppressing READY."""
    return key != "partial" or any(x.startswith("clip ") for x in values)


def exercise(page, test):
    """Run an explicit local test in the page, never an instruction read from it."""
    expr = """async () => {
      const test = (\n""" + test + """\n);
      let timeout;
      try {
        const limit = new Promise((_, reject) => {
          timeout=setTimeout(()=>reject(Error("test timed out")),4000);
        });
        const result = await Promise.race([test(),limit]);
        await new Promise(ok => requestAnimationFrame(()=>requestAnimationFrame(ok)));
        if(result === true) return ["ok"];
        if(!result || Object.getPrototypeOf(result)!==Object.prototype || !Object.keys(result).length)
          throw Error("return true or a non-empty object of named boolean checks");
        const failed=Object.keys(result).filter(key=>result[key]!==true);
        if(failed.length) throw Error("failed: "+failed.join(", "));
        return Object.keys(result);
      } finally {clearTimeout(timeout)}
    }"""
    return page.evaluate(expr)


# Syntax errors often lack a stack. Capture the browser's own 1-based positions.
LOCATIONS = """(() => {
  const positions = window[Symbol.for("visualize.audit.errors")] = [];
  addEventListener("error", e => {
    if (e.filename === location.href && e.lineno > 0 && positions.length < 8)
      positions.push([e.lineno, e.colno || 0]);
  }, true);
})()"""


def error_lines(page, path):
    positions = page.evaluate('() => window[Symbol.for("visualize.audit.errors")] || []')
    if not positions:
        return []
    # Only read the file already being checked. The marker is absent on hand-written pages.
    with path.open(encoding="utf-8", errors="replace") as src:
        offset = next((n for n, line in enumerate(src, 1)
                       if line.strip() == "<!-- visualize:fragment -->"), None)
    result = []
    for line, column in positions:
        loc = f"JS {path.name}:{line}:{column}"
        if offset and line > offset:
            loc += f" (fragment:{line-offset}:{column})"
        result.append(loc)
    return result


def single_sheet(page):
    """Chromium may evaluate screen-width CSS against the printer's initial orientation."""
    fits = []
    for landscape, label in [(False, "portrait"), (True, "landscape")]:
        pdf = page.pdf(format="A4", landscape=landscape, prefer_css_page_size=True,
                       print_background=True, page_ranges="1-2")
        # Only inspect our own, at most two-page, Chromium output. No files or PDF dependency.
        pages = re.search(rb"/Type\s*/Pages\s*/Count\s+([12])\b", pdf)
        if not pages:
            raise ValueError("cannot determine Chromium print page count")
        if pages[1] == b"1":
            fits.append(label)
    return fits


def save_preview(path, data):
    """Atomically replace the preview beside the HTML without following links."""
    image = path.with_suffix(".png")
    if image.is_symlink() or (image.exists() and not image.is_file()):
        raise OSError(f"preview path must be a regular file: {image}")
    fd, temp = tempfile.mkstemp(prefix=f".{image.stem}-", suffix=".png.tmp", dir=image.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            if os.name == "posix":
                mask = os.umask(0)
                os.umask(mask)
                os.fchmod(handle.fileno(), 0o666 & ~mask)
        os.replace(temp, image)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise
    return image.resolve()


def check(path, shots=None, *, offline=False, test=None, one_page=False, png=False):
    if png or test is not None or one_page:
        offline = True
    preview = None
    passed_tests = 0
    failures = []
    warnings = 0
    warned_markup = False
    updates = 0
    tried = 0
    verified_edits = tested_edits = 0
    any_enabled = False
    has_controls = False
    if shots:
        shots.mkdir(exist_ok=True, parents=True)
    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        try:
            for width, height, theme in VIEWS:
                capture = png and width == 800 and theme == "light"
                page = browser.new_page(viewport=dict(width=width, height=height), color_scheme=theme,
                                        device_scale_factor=2 if capture else 1,
                                        reduced_motion="reduce", has_touch=width==360, accept_downloads=False,
                                        service_workers="block" if offline else "allow")
                errors = []
                page.add_init_script(LOCATIONS)
                page.on("pageerror", lambda exc: errors.append(str(exc)[:240]))
                page.on("console", lambda m: errors.append(m.text[:200]) if m.type == "error" else None)
                page.on("dialog", lambda dialog: dialog.dismiss())
                uri = path.resolve().as_uri()
                if offline:
                    page.context.set_offline(True)
                    def local_only(route):
                        url = route.request.url
                        if url == uri or url.startswith(("data:", "blob:")):
                            route.continue_()
                        else:
                            errors.append("offline page needs an external resource")
                            route.abort()
                    page.context.route("**/*", local_only)
                page.goto(uri, wait_until="load", timeout=25000)
                page.evaluate("""async () => {
                  await document.fonts.ready;
                  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
                }""")
                # Wait when the document actually loads additional scripts or animated charts.
                if page.locator("script[src],canvas,[data-visualize-await-ready]").count():
                    page.wait_for_load_state("networkidle",timeout=12000)
                elif not page.locator(".vf, .viz-widget-surface, .viz-calendar-surface").count():
                    page.wait_for_timeout(55)
                m = page.evaluate(METRICS)
                any_enabled |= m['enabled'] > 0
                has_controls |= m['controls'] > 0
                label = f"{width}px {theme}"
                print(f"{label} height={m['height']} visuals={m['charts']} blocks={m['blocks']} controls={m['controls']} text={m['text']}")
                if one_page and width == 800:
                    try:
                        fits = single_sheet(page)
                        if not fits:
                            failures.append("print: multiple pages in both A4 orientations")
                        elif len(fits) == 1:
                            warnings += 1
                            print(f"inspect print: single page only with {fits[0]} selected. Check @media screen breakpoints.")
                        else:
                            print("print: single page with either A4 printer orientation")
                    except (PlaywrightError, ValueError) as exc:
                        failures.append(f"print: {str(exc)[:180]}")
                if m['layout'] and width in (800,360):
                    print("layout:", " · ".join(m['layout']))
                if m['partial']:
                    warnings += needs_review('partial', m['partial'])
                    print(f"inspect {label}: partial diagram {m['partial']}. 優先完整顯示，刻意橫滑時留提示。")
                if m['cut']:
                    warnings += 1
                    print(f"inspect {label}: clipped HTML text {m['cut']}")
                if m['summaryMarkup'] and not warned_markup:
                    warnings += 1
                    warned_markup = True
                    print("inspect summary: --summary 显示纯文本。检测到成对的格式标记，若无意显示，请去除标记。")
                if width==800 and m['vals']:
                    print("initial:",m['vals'])
                for key,reason in (('invalid','invalid number with unit'),('clipped','label outside SVG viewport'),('contrast','low-contrast text on solid fill; use --foreground or --viz-series-2 for ink')):
                    if m[key]:
                        warnings += 1
                        print(f"inspect {label}: {reason} {m[key]}")
                if m["controlHits"]:
                    warnings += 1
                    print(f"inspect {label}: overlapping controls {m['controlHits']}. Check spacing and touch sizes.")
                if m["hits"]:
                    warnings += 1
                    print(f"inspect {label}: possible SVG label collisions {m['hits']}")
                if m["smallLabels"]:
                    warnings += 1
                    print(f"inspect {label}: text below 11px at display size {m['smallLabels']}. Use available width for SVG before reducing type.")
                if m["width"]>width+1:
                    errors.append(f"overflow: {m['width']-width}px")
                if not m["charts"] and not m["blocks"] and not m["controls"] and m["text"]<60:
                    errors.append("no visible figure, controls or substantial content")
                if not m["charts"] and m["text"]<2:
                    errors.append("blank page")
                failures.extend(f"{label}: {msg}" for msg in errors + m["errors"])
                if capture and not failures:
                    # Capture before the interaction probes, publish only after all views pass.
                    from export_png import page_png
                    try:
                        preview = page_png(page, width, 2, errors)
                    except (PlaywrightError, SystemExit) as exc:
                        failures.append(f"PNG: {str(exc)[:200]}")
                if shots:
                    page.screenshot(path=str(shots/f"{width}-{theme}.png"), full_page=True, animations="disabled")
                if width == 360:
                    # Exercise real resize handling on the touch page, then restore it before probing.
                    prior = len(errors)
                    def resize(w, h=height):
                        page.set_viewport_size(dict(width=w, height=h))
                        page.evaluate("() => new Promise(ok => requestAnimationFrame(() => requestAnimationFrame(() => ok())))")
                    resize(320)
                    narrow = page.evaluate(METRICS)
                    if narrow['width'] > 321:
                        failures.append(f"320px touch overflow: {narrow['width']-320}px")
                    failures.extend(f"320px touch: {msg}" for msg in narrow['errors'])
                    for k, why in (('partial','partial diagram'), ('controlHits','overlapping controls'), ('cut','clipped HTML text'),('hits', 'label collisions'), ('clipped', 'label outside SVG viewport'),
                                   ('invalid', 'invalid number with unit'), ('smallLabels', 'text below 11px'),
                                   ('contrast', 'low-contrast text on solid fill')):
                        extra = [r for r in narrow[k] if r not in m[k]]
                        if extra:
                            warnings += needs_review(k, extra)
                            print(f"inspect 320px touch: {why} {extra[:4]}")
                            if k == "hits":
                                print("窄屏標籤相碰。優先換行或增加間距，保留完整名稱。")
                    if page.locator(".viz-tweaks-toggle").count():
                        resize(320, 568)
                        issue = page.evaluate(TWEAK_VIEW)
                        if issue:
                            warnings += 1
                            print(f"inspect 320×568 touch: {issue}")
                    resize(360)
                    failures.extend(f"touch resize: {msg}" for msg in errors[prior:])
                built_in = page.locator(".vf, .viz-compare, .viz-carousel, .viz-tweaks-toggle, viz-waterfall, viz-calendar, viz-flame-chart, viz-stack-trace, dash-table").count()
                has_toggle = page.locator("[data-viz-theme-toggle]").count()
                if not errors and width in (800, 360) and (test is not None or built_in or has_toggle):
                    prior=len(errors)
                    if test is not None:
                        try:
                            checks = exercise(page, test)
                            passed_tests += 1
                            print(f"test {label}: {', '.join(checks)[:180]} passed")
                        except PlaywrightError as exc:
                            failures.append(f"{label} test: {str(exc)[:300]}")
                    probes=page.evaluate(PROBE) if built_in else []
                    if has_toggle:
                        probes += page.evaluate(THEME_PROBE)
                    view_updates = view_tried = 0
                    for probe in probes:
                        if probe.get('advice'):
                            if width==800 or probe.get('view'):
                                print(f'check {label}:' if probe.get('view') else 'check:',probe['summary'])
                                if probe.get('review'):
                                    warnings += 1
                            continue
                        if probe.get('failure'):
                            failures.append(label+' '+probe['summary'])
                            continue
                        state = "updated" if probe["changed"] else "no visible change"
                        if probe["type"] == "tweak" and probe["tested"]:
                            state = "verified" if probe["changed"] else "review"
                            view_updates += probe["verified"]
                            view_tried += probe["tested"]
                            verified_edits += probe["verified"]
                            tested_edits += probe["tested"]
                        else:
                            # A panel with no available edits only checks opening and closing.
                            view_updates += int(probe["changed"])
                            view_tried += 1
                        if width==800 or not probe["changed"] or probe['type']=='day':
                            print(f"probe {probe['type']} {state} {probe['summary']}")
                    updates += view_updates
                    tried += view_tried
                    if width==360 and view_tried:
                        print(f"360px controls: {view_updates}/{view_tried} checks")
                    failures.extend(f"{label} interaction: {msg}" for msg in errors[prior:])
                    after=page.evaluate(METRICS)
                    for key,reason in (('partial','partial diagram'), ('controlHits','overlapping controls'), ('cut','clipped HTML text'),('hits','possible SVG label collisions'),
                                       ('smallLabels','text below 11px'),('invalid','invalid number with unit'),
                                       ('clipped','label outside SVG viewport'),('contrast','low-contrast text on solid fill')):
                        extra=[x for x in after[key] if x not in m[key]]
                        if extra:
                            warnings += needs_review(key, extra)
                            print(f"inspect {label} interaction: {reason} {extra}")
                    if after['width']>width+1:
                        failures.append(f"{label} interaction overflow")
                    failures.extend(f"{label} interaction: {msg}" for msg in after['errors'])
                if errors:
                    failures.extend(error_lines(page, path))
                page.context.close()
        finally:
            browser.close()
    if not failures and preview is not None:
        try:
            image = save_preview(path, preview)
        except OSError as exc:
            failures.append(f"PNG: {exc}")
        else:
            uri = image.as_uri().replace("(", "%28").replace(")", "%29")
            print(f"PNG · {image}")
            print(f"![圖表預覽]({uri})")
            print(f"[開啟 PNG]({uri})")
    for failure in dict.fromkeys(failures):
        print("FAIL", failure, file=sys.stderr)
    if not failures:
        print(f"OK: {path.resolve()} ({path.stat().st_size} bytes). Chromium · 3 views + 320px touch · no page overflow or JS error.")
        edits = f" (design edits {verified_edits}/{tested_edits})" if tested_edits else ""
        print(f"Built-in checks {updates}/{tried}{edits} · custom tests {passed_tests} views · review flags {warnings}.")
        if not tried and not passed_tests and has_controls and not any_enabled:
            print("無可切換項。所有可見控件皆停用，僅檢查畫面和程式錯誤。")
        if not warnings and updates==tried and (tried or passed_tests or not any_enabled):
            filename=path.name.replace("[",r"\[").replace("]",r"\]")
            print("READY · 已驗證以上操作與版面。資料和要求吻合就交付這一版。不要重寫或再截圖。")
            print(f"[{filename}]({path.resolve().as_uri().replace('(', '%28').replace(')', '%29')})")
        elif not tried and not passed_tests and any_enabled:
            print("自訂控制項尚未驗證。可用 --test 提供操作與斷言，無須截圖。")
    return int(bool(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    parser.add_argument("--shots", type=Path)
    parser.add_argument("--png", action="store_true", help="save a 2x PNG of the initial view beside the HTML after verification, replacing any same-name preview")
    parser.add_argument("--one-page", action="store_true", help="check single-sheet printing offline in both A4 printer orientations")
    parser.add_argument("--offline", action="store_true", help="check a standalone page without external resources")
    parser.add_argument("--test", help="offline JS function returning true or named boolean checks on desktop and touch")
    args = parser.parse_args()
    if not args.html.is_file():
        parser.error(f"file not found: {args.html}")
    return check(args.html, args.shots, offline=args.offline, test=args.test, one_page=args.one_page, png=args.png)


if __name__ == "__main__":
    raise SystemExit(main())
