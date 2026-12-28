// Sequential processes. Compute from the incoming quantity and round only for display.
function proceduralFigures(kit) {
  "use strict";
  const {scene,$,tr,num,finite,values,noData,frame,observe,svg,measure,clockMinute,hm}=kit;
  function process(cfg,host) {
    const {input,stages,unit='',digits=4,switches=true}=cfg;
    const initialLabel=cfg.startName??tr('投入','投入','Input');
    const finalLabel=cfg.endName??tr('產出','产出','Output');
    const loss=cfg.lossName??tr('損耗','损耗','Loss');
    const controls={};
    if(Array.isArray(input)){
      const [lo,hi,n=lo,step=1]=input;
      if(![lo,hi,n,step].every(finite)||lo<0||hi<=lo||n<lo||n>hi||step<=0||
          [n,hi].some(v=>Math.abs((v-lo)/step-Math.round((v-lo)/step))>1e-7))
        throw Error('process: input [min,max,initial,step] must be nonnegative and aligned');
      controls.amount=[initialLabel,lo,hi,n,step,unit];
    }else if(!finite(input)||input<0)throw Error('process: input must be a nonnegative number or range');
    if(!Number.isInteger(digits)||digits<0||digits>12)throw Error('process: digits must be 0–12');
    if(!Array.isArray(stages)||!stages.length)throw Error('process: provide stages [[name, lossFraction],…]');
    const pct=v=>num(v*100,4)+'%';
    const amount=v=>num(v,digits)+unit;
    const steps=stages.map((row,i)=>{
      if(!Array.isArray(row)||!String(row[0]??'').trim()||!finite(row[1])||row[1]<0||row[1]>1)
        throw Error('process: each [name,lossFraction] needs a rate in [0,1]');
      const [name,rate,enabled=true]=row;
      if(typeof enabled!=='boolean')throw Error('process: optional third field is enabled (boolean)');
      const key='stage'+i;
      if(switches&&rate>0)controls[key]=[name+' '+loss,[pct(rate),tr('關閉','关闭','Off')],enabled?0:1];
      return {key,name,rate,enabled};
    });
    const render=scene({...cfg,controls,groupLabels:true,draw(s,ui){
      const start=s.amount??input, list=$('ol','vp-run');
      let current=start,baseline=start;
      const band=(name,enter,exit,rate)=>{
        const row=$('li','vp-item'),detail=$('div','vp-detail'),track=$('span','vp-strip');
        const label=$('span','vp-name',name);
        if(rate!=null){
          const removed=$('span','vp-loss',loss+' '+pct(rate)+' · ');
          removed.append($('strong','',amount(enter*rate)));
          detail.append(label,removed);
        }else detail.append(label);
        detail.append($('strong','vp-remaining',amount(exit)));
        const keep=$('span','vp-retained'),gone=$('span','vp-discard');
        keep.style.width=(start?exit/start*100:0)+'%';
        gone.style.width=(start?enter*(rate||0)/start*100:0)+'%';
        track.setAttribute('aria-hidden','true');track.append(keep,gone);
        row.append(detail,track);list.append(row);
      };
      band(initialLabel,start,start,null);
      for(const {key,name,rate,enabled} of steps){
        const r=(key in controls?s[key]===0:enabled)?rate:0;
        const enter=current;
        current-=enter*r;
        baseline-=baseline*rate;
        band(name,enter,current,r);
      }
      const rows=[[finalLabel,amount(current)],[tr('良率','良率','Yield'),start?pct(current/start):noData]];
      if(switches&&steps.some(v=>v.rate>0)){
        const delta=current-baseline;
        rows.push([tr('較全開增加','较全开增加','Gain vs all on'),(delta>0?'+':'')+amount(delta)]);
      }else rows.push([tr('合計','合计','Total')+' '+loss,amount(start-current)]);
      const summary=values(rows);summary.classList.add('vp-summary');
      ui.add(list,summary);
    }},host);
    render.root.classList.add('vp-process');
    return render;
  }
  // The hour hand advances continuously, including fractional hours.
  function clocks(cfg,host){
    if(!Array.isArray(cfg.times)||!cfg.times.length||cfg.times.length>24)
      throw Error('clocks: supply 1–24 times in HH:MM format');
    const times=cfg.times.map(clockMinute),delta=times.map((v,i)=>!i?0:v>=times[i-1]?v-times[i-1]:v+1440-times[i-1]);
    if(cfg.labels&&cfg.labels.length!==times.length)throw Error('clocks: one label per time');
    const {root,out}=frame(cfg,host);
    const connect=times.length>1&&cfg.elapsed!==false,night=tr('上午','上午','AM'),day=tr('下午','下午','PM');
    const format=(t,i)=>{
      if(cfg.labels)return cfg.labels[i];
      if(cfg.format!=='12h')return t===1440?'24:00':hm(t);
      const h=Math.floor(t%1440/60),period=h<12?night:day;
      const point=(h%12||12)+':'+hm(t).split(':')[1];
      return /^zh/.test(document.documentElement.lang)?period+' '+point:point+' '+period;
    };
    const dispose=observe(out,width=>{
      const count=times.length,total=Math.min(width,count*244+Math.max(0,count-1)*96);
      const compact=total/count<149;
      const unit=tr('分','分','min');
      const space=connect?Math.max(compact?32:60,...delta.slice(1).map(v=>measure(v+' '+unit,compact?11:14)+(compact?4:16))):6;
      const column=(total-(count-1)*space)/count<68;
      const size=Math.floor(column?Math.min(156,total*.51):Math.min(244,(total-(count-1)*space)/count));
      const tiny=size<116,letter=tiny?11:Math.min(19,Math.max(12,size*.094));
      const strip=$('div','vp-clocks'+(column?' vp-clock-column':''));
      strip.style.setProperty('--face-size',size+'px');
      strip.style.setProperty('--step-width',space+'px');
      strip.style.setProperty('--step-font',(compact?11:14)+'px');
      strip.setAttribute('role','list');
      const r=size/2-2,c=size/2,pi=Math.PI;
      const xy=(m,dist)=>[c+Math.sin(m*pi/30)*dist,c-Math.cos(m*pi/30)*dist];
      const ink='var(--primary)',warm='var(--viz-series-2)',line='var(--muted-foreground)';
      const segment=(type,m,a,b,width,color)=>{
        const [x,y]=xy(m,a),[u,v]=xy(m,b);
        return '<line class="'+type+'" stroke-linecap="round" x1="'+x+'" y1="'+y+'" x2="'+u+'" y2="'+v+'" stroke-width="'+width+'" stroke="'+color+'"/>';
      };
      times.forEach((t,i)=>{
        const m=t%60,h=(t%720)/12,span=delta[i];
        if(i&&connect){
          const arrow=$('div','vp-elapsed');
          const note=span+' '+(compact?unit:tr('分鐘','分钟','min'));
          arrow.setAttribute('aria-label','+'+span+' '+unit);
          arrow.append($('span','',note),$('i'));
          strip.append(arrow);
        }
        const fig=$('figure'),label=format(t,i);
        fig.setAttribute('role','listitem');
        let body='<circle cx="'+c+'" cy="'+c+'" r="'+r+'" fill="var(--background)" stroke="'+ink+'" stroke-width="1.5"/>';
        if(connect&&cfg.sectors!==false&&span>0&&span<=60){
          const k=r-1;
          if(span===60)body+='<circle cx="'+c+'" cy="'+c+'" r="'+k+'" fill="'+warm+'" opacity=".13"/>';
          else body+='<path fill="'+warm+'" opacity=".15" d="M'+c+' '+c+' L'+xy(m-span,k).join(' ')+' A'+k+' '+k+' 0 '+(span>30?1:0)+' 1 '+xy(m,k).join(' ')+'Z"/>';
        }
        for(let j=0;j<60;j++){
          const major=j%5===0;
          if(!major&&size<90||tiny&&j%15===0)continue;
          body+=segment('vp-tick',j,r-2,r-(major?Math.max(4,r*.072):r*.041+1),
            major?1.6:.72,major?ink:line);
        }
        const digitR=r-(tiny?1.5:Math.max(5,r*.072))-letter*.69;
        for(let j=1;j<=12;j++){
          if(tiny&&j%3)continue;
          const [x,y]=xy(j*5,digitR);
          body+='<text x="'+x+'" y="'+(y+letter*.34)+'" text-anchor="middle" style="font-size:'+letter+'px;font-weight:550">'+j+'</text>';
        }
        const hour=Math.max(2.8,r*.062),minute=Math.max(1.8,r*.035);
        const reach=digitR-letter*.7-minute*.52;
        body+=segment('vp-hour',h,-.065*r,reach*.62,hour,ink)+segment('vp-minute',m,-.09*r,reach,minute,warm);
        body+='<circle cx="'+c+'" cy="'+c+'" r="'+(hour*.72)+'" fill="'+ink+'"/>';
        const dial=svg(size,size,body,hm(t));dial.dataset.minutes=String(t);
        fig.append(dial,$('figcaption','',label));strip.append(fig);
      });
      out.replaceChildren(strip);
      if(cfg.legend===true){
        const key=$('div','vp-clock-key');
        key.append($('span','',tr('時針','时针','Hour')),$('span','',tr('分針','分针','Minute')));
        out.append(key);
      }
    });
    return {root,dispose};
  }
  // Derive state from t for repeatable scrubbing. A reply is tested against the
  // newest submission at arrival, not against submissions made later.
  function requests(cfg,host) {
    const rows=cfg.rows??cfg.requests;
    if(!Array.isArray(rows)||!rows.length)throw Error('requests: rows [[name, start, finish, response], …]');
    let latest=0,first=0;
    const list=rows.map((r,i)=>{
      if(!Array.isArray(r)||r.length!==4||!finite(r[1])||!finite(r[2])||r[2]<r[1])
        throw Error('requests: use [name, start, finish, response] with finish >= start');
      latest=Math.max(latest,r[2]);first=Math.min(first,r[1]);
      return {name:r[0],send:r[1],end:r[2],answer:r[3],i};
    }).sort((a,b)=>a.send-b.send||a.i-b.i);
    const [lo,hi]=cfg.domain??[first,latest===first?first+1:latest],step=cfg.step??1,focus=cfg.focus??lo;
    if(![lo,hi,step,focus].every(finite)||hi<=lo||step<=0||focus<lo||focus>hi||list.some(v=>v.send<lo||v.end>hi)||
        [hi,focus].some(v=>Math.abs((v-lo)/step-Math.round((v-lo)/step))>1e-7))
      throw Error('requests: domain must cover all events, step and focus must fit the domain');
    const unit=cfg.unit??' ms',at=v=>num(v,6)+unit;
    const modes=cfg.modes??tr(['全部回應','只採用最新請求'],['全部响应','只采用最新请求'],['All replies','Latest request only']);
    if(!Array.isArray(modes)||modes.length!==2)throw Error('requests: give both policy names');
    const answers=list.slice().sort((a,b)=>a.end-b.end||a.i-b.i);
    let j=0;
    for(const r of answers){
      while(j+1<list.length&&list[j+1].send<=r.end)j++;
      r.isLatest=list[j]===r;
    }
    const controls={time:[cfg.axis??tr('時間','时间','Time'),lo,hi,focus,step,unit],
      policy:[tr('採用規則','采用规则','Reply policy'),modes,cfg.latest?1:0]};
    return scene({...cfg,controls,draw({time,policy},ui){
      const active=list.filter(v=>v.send<=time),pending=active.filter(v=>v.end>time);
      const current=active.at(-1);
      const visible=answers.findLast(v=>v.end<=time&&(!policy||v.isLatest));
      const shown=cfg.clearOnSend&&visible&&visible.end<current?.send?null:visible;
      const empty=cfg.empty??tr('空','空','Empty'),none=tr('無','无','None');
      const waiting=pending.length?pending.map(p=>p.name).join(' · '):none;
      const stats=values([[cfg.inputLabel??tr('最近送出','最近发出','Latest request'),current?.name??none],
                          [cfg.pendingLabel??tr('等待回應','等待响应','In flight'),waiting],
                          [cfg.resultLabel??tr('顯示結果','显示结果','On screen'),shown?.answer??empty]]);
      stats.classList.add('vp-async-stats');
      const flow=$('div','vp-traces');
      const pos=v=>(v-lo)/(hi-lo)*100+'%';
      const axis=$('div','vp-trace-axis');
      axis.append($('span','',at(lo)),$('span','',at(hi)));
      flow.append(axis);
      for(const r of list){
        const row=$('div','vp-trace');
        const state=time<r.send?'future':time<r.end?'pending':policy&&!r.isLatest?'ignored':
          shown===r?'shown':'old';
        const words={
          future:tr('未送出','未发出','Unsent'),pending:tr('等待中','等待中','Waiting'),
          ignored:tr('已忽略','已忽略','Ignored'),shown:tr('顯示中','显示中','Shown'),
          old:tr('已結束','已结束','Finished')
        };
        row.dataset.state=state;
        const head=$('div','vp-trace-head');
        head.append($('strong','',r.name),$('span','',num(r.send,6)+' → '+at(r.end)),$('b','',words[state]));
        const rail=$('div','vp-track'),activity=$('div','vp-activity'),past=$('div','vp-past');
        rail.setAttribute('aria-hidden','true');
        activity.style.left=pos(r.send);activity.style.right=pos(hi-r.end+lo);
        const part=r.end===r.send?Number(time>=r.end):(time-r.send)/(r.end-r.send);
        past.style.width=(Math.min(1,Math.max(0,part))*100)+'%';
        activity.append(past);rail.append(activity);
        const now=$('i');now.style.left=pos(time);rail.append(now);
        row.append(head,rail);
        row.append($('small','vp-reply',time>=r.end?'↳ '+r.answer:''));
        flow.append(row);
      }
      const explanation=policy?tr('回應抵達時，僅採用當時最新的請求。','响应到达时，仅采用当时最新的请求。','Only the newest request at arrival may update the result.'):
        tr('每次回應抵達，立即更新結果。','每次响应到达，立即更新结果。','Every reply updates the result on arrival.');
      const stale=!policy&&shown&&active.some(v=>(v.send>shown.send||v.send===shown.send&&v.i>shown.i)&&v.end<=time);
      const note=$('p','vf-note vp-policy',stale?tr('較早請求的回應覆蓋了新結果。','较早请求的响应覆盖了新结果。','An older request replaced a newer result.'):explanation);
      if(stale)note.classList.add('vp-stale');
      ui.add(stats,flow,note);
    }},host);
  }
  return {process,clocks,requests};
}
