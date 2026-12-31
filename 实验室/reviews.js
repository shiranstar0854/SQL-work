"use strict";

// Dates belong to the learner's local calendar, including across DST boundaries.
function reviewDay(offset=0){
  const d=new Date();
  d.setDate(d.getDate()+offset);
  return [d.getFullYear(),String(d.getMonth()+1).padStart(2,"0"),String(d.getDate()).padStart(2,"0")].join("-");
}

function createNotebook(data){
  const source=data.reviewTopics, prefix="review-v2:", hub=$("reviewHub");
  const storagePrefix="sql-course:"+prefix;
  const labels={retry:"独立复测",explain:"原理辨析",transfer:"跨行业迁移"};
  const delay=[1,3,7,14];
  const title=k=>topics.find(t=>t.key===k)?.title;
  const id=r=>r.code+":"+r.focus;
  const cards=new Map();
  const localOnly=new Set();
  let listPanel;
  const archived=[];
  const fresh=(key,code,focus,name,date)=>({key,code,focus,name,date,due:date,round:0,turn:0,
    step:"retry",times:1,failed:0,events:[]});
  for(const old of data.previousMistakes||[]){
    const {key,date,resolved}=old;
    if(!source[key]) continue;
    const item=fresh(key,key+"/base",source[key].focus,source[key].name,date);
    item.legacy=true;
    if(resolved) archived.push(item);
    else cards.set(id(item),item);
  }
  function normalize(r){
    if(!r||!Object.hasOwn(source,r.key)||![r.key+"/base",r.key+"/alt"].includes(r.code)||
       !Object.hasOwn(labels,r.step)||!Array.isArray(r.events)||typeof r.due!=="string") return;
    const topic=source[r.key];
    if(topic.previousFocus && r.focus===topic.previousFocus){
      // A different concept needs a new retry, but historical rounds still count.
      return {...r,focus:topic.focus,name:topic.name,step:"retry"};
    }
    return r.focus===topic.focus ? {...r,name:topic.name} : r;
  }
  // Leave the old snapshot intact for rollback. A newer card always takes priority.
  const saved=store.get("review-v1");
  for(const r of Array.isArray(saved)?saved:[]){
    const item=normalize(r);
    if(item) cards.set(id(item),item);
  }
  function readCard(key){
    if(localOnly.has(key)) return cards.get(key);
    const item=normalize(store.get(prefix+key));
    if(item && id(item)===key) cards.set(key,item);
    return cards.get(key);
  }
  try{
    for(let i=0;i<localStorage.length;i++){
      const k=localStorage.key(i);
      if(k?.startsWith(storagePrefix)) readCard(k.slice(storagePrefix.length));
    }
  }catch{ /* Storage unavailable. Keep this page usable. */ }
  window.addEventListener("storage",e=>{
    if(!e.key?.startsWith(storagePrefix)||e.storageArea!==localStorage) return;
    readCard(e.key.slice(storagePrefix.length));
    render();
    if(listPanel?.isConnected && $("modal").open) open();
  });
  async function persist(item,change){
    const key=id(item);
    function write(){
      const old=readCard(key);
      const r={...(old||item)};
      const event=change(r,old);
      if(!event) return {stale:true};
      r.events=[...r.events.slice(-11),reviewDay()+"　"+event];
      cards.set(key,r);
      render();
      if(localOnly.has(key)) return {card:r,saved:false};
      try{
        localStorage.setItem(storagePrefix+key,JSON.stringify(r));
        return {card:r,saved:true};
      }catch{
        // A quota error must not make the next step reload an older saved attempt.
        localOnly.add(key);
        return {card:r,saved:false};
      }
    }
    // Serialize same-card changes. Different cards never share a write.
    try{
      if(navigator.locks) return await navigator.locks.request(storagePrefix+key,write);
    }catch(e){
      if(e.name!=="SecurityError") throw e;
    }
    return write();
  }
  function sorted(){
    const list=[...cards.values()], today=reviewDay();
    return list.sort((a,b)=>Number(b.due<=today)-Number(a.due<=today)||
      (b.times+b.failed)-(a.times+a.failed)||a.due.localeCompare(b.due));
  }
  function render(){
    const list=sorted(), due=list.filter(r=>r.due<=reviewDay());
    const info=el("div");
    info.append(el("strong","错题与复习"),el("span",list.length?
      "今日待复习 "+due.length+" 项　·　"+(due.length?"建议先练「"+due[0].name+"」":"下次 "+list.map(r=>r.due).sort()[0]):
      "深度验证发现差异后，可把题目加入错题本。"));
    hub.replaceChildren(info,button("打开错题本",open,"review-link"));
    hub.hidden=false;
  }
  function offer(parent,key,out){
    const focus=out.reviewFocus, code=out.challenge||key+"/base";
    const item=fresh(key,code,focus.id,focus.name,reviewDay());
    const box=el("div",undefined,"review-offer"), msg=el("span","复习方向 · "+focus.name);
    const collect=button("加入错题本",async()=>{
      collect.disabled=true;
      const {saved}=await persist(item,(r,old)=>{
        if(old){
          r.times++;
          r.turn++;
          r.interval=0;
          r.step="retry";
          r.due=reviewDay();
        }
        return "收录深度验证差异";
      });
      out.collected=true;
      msg.textContent=saved?"已收录 · "+item.name:"仅本页有效，浏览器未能保存错题。";
      collect.remove();
    },"review-link");
    collect.title="只记题号、复习方向和复测情况，不保存 SQL 或表数据";
    box.append(msg);
    if(!out.collected) box.append(collect);
    box.append(button("错题本",open));
    parent.append(box);
  }
  function panel(title){
    const body=dialog(title);
    $("modal").scrollTop=0;
    const frame=el("div",undefined,"review-panel");
    body.append(frame);
    return frame;
  }
  function open(){
    const box=panel("我的错题本");
    listPanel=box;
    const items=sorted(), due=items.filter(r=>r.due<=reviewDay());
    const summary=el("div",undefined,"review-summary");
    summary.append(el("strong",due.length+" 项待复习"),el("span","共 "+items.length+" 项　·　优先复习反复出错的题目"));
    box.append(summary,el("p","按出错条件归类，不凭一次失误判断掌握程度。新记录只存当前浏览器，不保存 SQL 和表数据。清除站点数据会清除这些记录。"));
    if(!items.length) box.append(el("div","暂无待练题目。运行「深度验证」后，可在结果上方选择「加入错题本」。","review-empty"));
    const groups=new Map();
    for(const r of items){
      if(!groups.has(r.focus)) groups.set(r.focus,[]);
      groups.get(r.focus).push(r);
    }
    for(const group of groups.values()){
      box.append(el("h3",group[0].name+" · "+group.length));
      for(const r of group){
        const card=el("section",undefined,"review-card"), intro=el("div");
        intro.append(el("strong",r.key+"　"+title(r.key)+(r.code.endsWith("/alt")?" · 变式题":"")),
          el("small",(r.legacy?"本机历史 · ":"")+r.date+" 收录　·　"+(r.due<=reviewDay()?"现可复习":r.due+" 复习")));
        const start=button(r.due>reviewDay()&&r.step==="retry"?"提前练习":labels[r.step],()=>practice(r),"primary");
        const actions=el("div",undefined,"review-actions");
        actions.append(button("预测实验",()=>predict(r,open),"review-link"),start);
        card.append(intro,actions);
        const details=el("details"), proof=assessments[r.key];
        details.append(el("summary","收录 "+r.times+" 次 · 未通过 "+r.failed+" 次 · 完成 "+r.round+" 轮"),
          el("div",proof?"原课程复核 · "+proof.date+" "+proof.state:"原课程暂无私教复核"));
        for(const line of r.events.slice().reverse()) details.append(el("div",line));
        const a=el("a","回到原实验 ↗","review-link");
        a.href="#"+r.key;
        a.onclick=()=>$("modal").close();
        details.append(a);
        card.append(details);
        box.append(card);
      }
    }
    if(archived.length){
      const done=el("details");
      done.append(el("summary","本机已复核的历史记录 · "+archived.length));
      for(const r of archived) done.append(el("div",r.date+"　"+r.key+"　"+r.name+" · 已复核"));
      box.append(done);
    }
    box.append(el("p","每轮从空白独立作答，完成原理辨析和迁移后，按 1、3、7、14 天复习。提前练习不缩短间隔。通过只说明本轮样本符合要求，掌握仍需私教复核。"));
  }
  function predict(r,back){
    openPrediction(r.key,{focus:r.focus,turn:r.turn,back,
      note:async matched=>(await persist(r,()=>matched?"预测与实测相符":"预测与实测有差异")).saved});
  }
  async function practice(r){
    const step=r.step;
    const frame=panel(labels[step]+" · "+r.key);
    const nav=el("div",undefined,"review-nav");
    nav.append(button("‹ 错题本",open,"review-link"),el("span",r.name+"　·　第 "+(r.round+1)+" 轮"));
    const task=el("div"), report=el("div");
    report.setAttribute("role","status");
    frame.append(nav,task,report);
    const request={key:r.key,challenge:r.code,focus:r.focus,review:step,turn:r.turn};
    const active=()=>frame.isConnected&&$("modal").open;
    function showData(sample){
      for(const [name,rows] of Object.entries(sample)){
        const spec=tables[name], wrap=el("div",undefined,"scroll");
        wrap.append(dataTable(spec.fields,rows));
        task.append(el("b",spec.label+" · "+name),wrap);
      }
    }
    task.textContent="准备本轮样本…";
    let prompt;
    try{prompt=await api("explore",request);}
    catch(e){task.textContent=e.message;return;}
    if(!active()) return;
    task.replaceChildren(el("h3",prompt.goal||prompt.question));
    const controls=[];
    let input;
    if(step==="explain"){
      task.append(button("做个预测实验",()=>predict(r,()=>practice(r)),"review-link"));
      prompt.choices.forEach((choice,i)=>{
        const option=button(choice,()=>submit({choice:i}),"review-option");
        task.append(option);
        controls.push(option);
      });
    }else{
      showData(prompt.sample);
      input=el("textarea");
      input.placeholder="从空白写起。这里不会改动原实验草稿。";
      input.setAttribute("aria-label","复测 SQL");
      input.spellcheck=false;
      input.maxLength=6000;
      const submitButton=button("提交复测",()=>submit({sql:input.value}),"primary");
      task.append(input,submitButton);
      controls.push(input,submitButton);
      input.oninput=()=>report.replaceChildren();
    }
    async function submit(answer){
      if(input&&!input.value.trim()){report.textContent="请先写下 SQL。";return;}
      controls.forEach(n=>n.disabled=true);
      report.replaceChildren(el("p","正在核对…"));
      let result;
      try{result=await api("explore",{...request,...answer});}
      catch(e){
        report.textContent=e.message;
        controls.forEach(n=>n.disabled=false);
        return;
      }
      if(!active()) return;
      report.replaceChildren();
      const passed=result.passed===true;
      const message=passed?"通过":step==="explain"?"再想想，可以回到原实验验证。":"待修正";
      report.append(el("strong",labels[step]+" · "+message,passed?"review-link":"issue"));
      if(result.feedback) report.append(el("div",result.feedback));
      if(result.sample){
        report.append(el("b","本次未通过的样本"));
        for(const [name,rows] of Object.entries(result.sample)){
          const wrap=el("div",undefined,"scroll");
          wrap.append(dataTable(tables[name].fields,rows));
          report.append(el("small",name),wrap);
        }
      }
      if(result.results){
        if(!result.sample) report.append(el("small","题面数据的查询结果"));
        renderResults(report,result.results);
      }
      const update=await persist(r,current=>{
        if(current.turn!==request.turn||current.step!==step) return;
        let event=labels[step]+" · "+message;
        if(!passed){
          current.failed++;
          current.due=reviewDay();
          current.interval=0;
        }else if(step==="transfer"){
          current.round++;
          current.turn++;
          current.step="retry";
          if(current.due<=reviewDay()){
            const level=current.interval||0;
            current.due=reviewDay(delay[level]);
            current.interval=Math.min(level+1,delay.length-1);
          }
          event+=" · 下次 "+current.due;
        }else{
          current.step=step==="retry"?"explain":"transfer";
        }
        return event;
      });
      if(!active()) return;
      if(update.stale){
        report.append(el("p","另一页面已更新复习进度，本次未重复计入。"),button("查看错题本",open));
        return;
      }
      const current=update.card;
      if(!passed){
        controls.forEach(n=>n.disabled=false);
      }else if(step==="transfer"){
        report.append(el("p","本轮完成。下次复习 "+current.due+"。辨析通过不等于能独立解释，掌握仍待私教复核。"),button("查看错题本",open,"review-link"));
      }else{
        report.append(button("继续 · "+labels[current.step],()=>practice(current),"primary"));
      }
      if(!update.saved) report.append(el("p","浏览器未能保存，本次复习只在当前页面有效。"));
      report.scrollIntoView({block:"nearest"});
    }
  }
  return {open,render,offer};
}
