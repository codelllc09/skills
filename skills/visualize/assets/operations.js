// Keep simulated UI state local. Buttons perform exactly one transition.
function operationFigures(kit) {
  "use strict";
  const {frame,$,tr,num,clockMinute,hm}=kit;
  function button(name,probe,act) {
    const el=$('button','btn vo-action',name);
    el.type='button';el.dataset.vizProbe=probe;el.onclick=act;
    return el;
  }
  function queue(cfg,host) {
    const items=cfg.items??cfg.waiting??cfg.queue;
    const token=v=>(typeof v==='string'&&!!v.trim())||Number.isFinite(v);
    if(!Array.isArray(items)||!items.every(token)||(cfg.current!=null&&!token(cfg.current)))
      throw Error('queue: use an array of tickets or names and an optional current ticket');
    const {root,out}=frame(cfg,host);
    root.classList.add('vo-queue');
    const waiting=items.slice();
    let current=cfg.current??null;
    const nowTitle=cfg.currentLabel??tr('目前號碼','当前号码','Now serving');
    const nextTitle=cfg.queueLabel??tr('等候隊列','等候队列','Waiting');
    const empty=cfg.empty??tr('暫無','暂无','None');
    const done=cfg.done??tr('無人等候','无人等候','No one waiting');
    const labels=cfg.actions??tr(['叫下一位','完成','過號'],['叫下一位','完成','过号'],['Call next','Complete','Send to back']);
    if(!Array.isArray(labels)||labels.length!==3||labels.some(v=>typeof v!=='string'||!v.trim()))
      throw Error('queue: actions are [call, complete, return to queue]');
    const panel=$('div','vo-panel'),counter=$('div','vo-counter'),value=$('strong','vo-now');
    const list=$('ol','vo-list'),queue=$('div','vo-wait'),footer=$('div','vo-footer');
    counter.append($('span','',nowTitle),value);
    queue.append($('span','',nextTitle),list);
    panel.append(counter,queue);panel.setAttribute('aria-live','polite');panel.setAttribute('aria-atomic','true');
    const actions=labels.map((label,i)=>button(label,['call','done','return'][i],()=>{
      if(i===0){
        if(current!=null||!waiting.length)return;
        current=waiting.shift();
      }else{
        if(current==null)return;
        if(i===2)waiting.push(current);
        current=null;
      }
      refresh();
    }));
    function refresh(){
      const focused=actions.find(el=>el===document.activeElement);
      value.textContent=current??empty;
      counter.classList.toggle('vo-idle',current==null);
      list.replaceChildren(...(waiting.length?waiting.map(t=>$('li','',t)):[$('li','vo-empty',done)]));
      actions[0].disabled=current!=null||!waiting.length;
      actions[1].disabled=actions[2].disabled=current==null;
      for(const action of actions)action.classList.remove('vo-next');
      const next=actions.find(el=>!el.disabled);
      if(next)next.classList.add('vo-next');
      if(focused?.disabled)(next??counter).focus({preventScroll:true});
      if(typeof cfg.onChange==='function')cfg.onChange({current,waiting:waiting.slice()});
    }
    counter.tabIndex=-1;footer.append(...actions);
    if(cfg.reset){
      footer.append(button(typeof cfg.reset==='string'?cfg.reset:tr('重設','重置','Reset'),'queueReset',()=>{
        waiting.splice(0,waiting.length,...items);current=cfg.current??null;refresh();
      }));
    }
    out.append(panel,footer);refresh();
    return {root,get state(){return {current,waiting:waiting.slice()}}};
  }

  function order(cfg,host) {
    const rows=cfg.items??cfg.tasks??cfg.rows;
    const start=clockMinute(cfg.start??0),gap=cfg.gap??0;
    if(!Number.isSafeInteger(gap)||gap<0||!Array.isArray(rows)||rows.length<1)throw Error('order: items [[name,minutes],…], gap in minutes');
    const plan=rows.map((r,id)=>{
      if(!Array.isArray(r)||!String(r[0]??'').trim()||!Number.isSafeInteger(r[1])||r[1]<=0)
        throw Error('order: each item needs a name and positive whole minutes');
      return {name:r[0],minutes:r[1],id};
    });
    const stop=plan.reduce((t,r)=>t+r.minutes,start)+gap*(rows.length-1);
    if(!Number.isSafeInteger(stop))throw Error('order: duration too large');
    const {root,out}=frame(cfg,host);
    root.classList.add('vo-order');
    const rest=cfg.gapLabel??tr('休息','休息','Break'),unit=tr(' 分鐘',' 分钟',' min');
    const earlier=cfg.up??tr('上移','上移','Earlier'),later=cfg.down??tr('下移','下移','Later');
    const stamp=t=>hm(t)+(t>=1440?' (+'+Math.floor(t/1440)+tr('天','天','d')+')':'');
    const times=(a,b)=>stamp(a)+'–'+stamp(b);
    const heading=$('div','vo-overview'),strip=$('div','vo-strip'),list=$('ol','vo-plan');
    const headingTime=$('strong','',times(start,stop));
    heading.append(headingTime,$('span','',num(stop-start)+unit));
    const status=$('div','vo-sr');status.setAttribute('role','status');
    strip.setAttribute('aria-hidden','true');out.append(heading,strip,list,status);
    const move=(i,offset)=>{
      const next=i+offset;
      if(next<0||next>=plan.length)return;
      const byKeyboard=document.activeElement===plan[i][offset===1?'down':'up'];
      [plan[i],plan[next]]=[plan[next],plan[i]];
      render();
      const item=plan[next];
      status.textContent=item.name+' · '+(next+1)+' / '+plan.length+' · '+item.time.textContent;
      if(byKeyboard){
        let button=offset===1?item.down:item.up;
        if(button.disabled)button=offset===1?item.up:item.down;
        button.focus({preventScroll:true});button.scrollIntoView({block:'nearest'});
      }
    };
    for(const item of plan){
      const line=$('li','vo-entry'),detail=$('div','vo-text'),tools=$('div','vo-moves');
      const name=$('strong','',item.name),amount=$('span','vo-minutes',num(item.minutes)+unit);
      const time=$('span','vo-time');
      const up=button(earlier,'earlier',()=>move(plan.indexOf(item),-1));
      const down=button(later,'later',()=>move(plan.indexOf(item),1));
      for(const b of [up,down])b.setAttribute('aria-label',b.textContent+' · '+item.name);
      tools.append(up,down);detail.append(name,amount);
      line.append(time,detail,tools);
      line.style.setProperty('--task-ink',item.id%3===0?'var(--primary)':item.id%3===1?'var(--viz-series-2)':'var(--muted-foreground)');
      Object.assign(item,{line,time,up,down});
    }
    function render(){
      let now=start;
      const steps=[],marks=[],schedule=[];
      function mark(minutes,ink){
        const el=$('span',ink?'':'vo-gap');el.style.flex=minutes+' 1 0';
        if(ink)el.style.background=ink;
        marks.push(el);
      }
      plan.forEach((r,i)=>{
        const first=now;now+=r.minutes;
        r.time.textContent=times(first,now);
        r.up.disabled=i===0;r.down.disabled=i===plan.length-1;
        steps.push(r.line);mark(r.minutes,r.line.style.getPropertyValue('--task-ink'));
        schedule.push({id:r.id,name:r.name,start:first,end:now});
        if(i<plan.length-1&&gap>0){
          const space=$('li','vo-break');
          space.append($('span','vo-time',times(now,now+gap)),$('span','',rest+' · '+num(gap)+unit));
          steps.push(space);mark(gap);now+=gap;
        }
      });
      strip.replaceChildren(...marks);list.replaceChildren(...steps);
      if(typeof cfg.onChange==='function')cfg.onChange(schedule);
    }
    render();return {root};
  }
  return {queue,order};
}
