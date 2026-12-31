"use strict";

function createTutor(config){
  // Volatile, topic-specific drafts. Never put the credential or chats in storage.
  const sessions=new Map();
  let suggestEnabled=false, suggestTimer;
  let session, active=false, reviewing=false;
  const inspect=$("inspectSQL"), reviewStatus=$("reviewStatus");
  inspect.hidden=false;
  const toggle=$("tutorToggle"), panel=$("tutorPanel");
  const shortcuts=helpActions(help=>ask("reply",help));
  panel.querySelector(".compose").after(shortcuts);
  toggle.hidden=false;
  $("tutorModel").textContent=config.model;
  function invite(){
    return new Promise(resolve=>{
      // A second dialog keeps the underlying experiment, draft and observations intact.
      const prompt=el("dialog"),content=el("div",undefined,"invite-form");
      content.append(el("h2","验证 AI 邀请码"));
      prompt.append(content);
      document.body.append(prompt);
      const owner=$("modal").open?$("modal"):null;
      const dismiss=()=>prompt.close();
      owner?.addEventListener("close",dismiss,{once:true});
      const input=el("input"), error=el("p");
      input.type="password";
      input.autocomplete="off";
      input.maxLength=256;
      input.placeholder="输入站主提供的邀请码";
      input.setAttribute("aria-label","AI 邀请码");
      const submit=button("验证并继续",async()=>{
        if(!input.value.trim()||submit.disabled) return;
        submit.disabled=true;
        try{
          await api("invite",{code:input.value.trim()});
          config.authorized=true;
          if(prompt.open) prompt.close();
        }catch(e){error.textContent=e.message;submit.disabled=false;}
      },"primary");
      input.onkeydown=e=>{if(e.key==="Enter")submit.click();};
      const tools=el("div",undefined,"row");
      tools.append(button("取消",dismiss),submit);
      content.append(el("p","验证后 24 小时内可用。继续会将当前题目、模拟表样本、草稿与运行摘要等发送给 DeepSeek。请勿输入真实客户信息。"),input,error,tools);
      prompt.addEventListener("close",()=>{
        input.value="";
        owner?.removeEventListener("close",dismiss);
        prompt.remove();
        resolve(config.authorized===true);
      },{once:true});
      prompt.showModal();
      input.focus();
    });
  }
  async function requestAI(path,payload,valid){
    if(!config.configured) throw Error("服务端尚未启用 DeepSeek，SQL 实验仍可使用。");
    if(online&&!config.authorized&&!(await invite())) return;
    if(!valid()) return;
    try{return await api(path,payload);}
    catch(e){if(e.status===401) config.authorized=false;throw e;}
  }
  toggle.onclick=()=>{
    if(busy) return;
    active=!active;
    toggle.setAttribute("aria-pressed",String(active));
    toggle.textContent=active?"返回原题":"DeepSeek 探究";
    panel.hidden=!active;
    // Carry the visible lesson into the pilot without writing back its experiment.
    const original=active&&current.key.startsWith("03.")?
      {sql:$("sql").value,changes:structuredClone(changes),output,runError}:null;
    openEditor(original);
    if(original&&!session.task&&session.sql===original.sql&&
       session.dataKey===JSON.stringify(original.changes)){
      output=original.output;
      runError=original.runError;
      status(runError||output?.feedback,output?.passed);
      drawOutput();
      controls();
    }
  };

  function open(topic,original){
    const pilot=topic.startsWith("03.");
    const saved=original||store.get(topic);
    if(!sessions.has(topic)){
      const changes=saved?.changes||{};
      const sql=pilot?(saved?.sql??records[topic]?.sql??current.sql??""):"";
      sessions.set(topic,{topic,sql,changes,messages:[],previous:[],input:"",pending:false,status:"",
        task:"",dataChanged:false,dataKey:JSON.stringify(changes),version:0});
    }
    session=sessions.get(topic);
    if(pilot&&!session.task){
      // Re-sync untouched copies only. Keep an edited experiment when returning.
      const snapshot=JSON.stringify([session.sql,session.changes]);
      session.baseline??=snapshot;
      if(original&&session.baseline===snapshot){
        session.sql=original.sql;
        session.changes=original.changes;
        session.baseline=JSON.stringify([session.sql,session.changes]);
      }
    }
    $("reply").value=session.input;
    render();
    showSuggestions();
    return session;
  }

  const suggestions=$("suggestions"), suggestToggle=$("suggestToggle");
  suggestToggle.onclick=()=>{
    suggestEnabled=!suggestEnabled;
    showSuggestions();
  };
  function showSuggestions(){
    clearTimeout(suggestTimer);
    suggestions.hidden=!suggestEnabled;
    suggestToggle.setAttribute("aria-pressed",String(suggestEnabled));
    suggestToggle.textContent=suggestEnabled?"关闭章节推荐":"开启章节推荐";
    suggestions.replaceChildren();
    if(!suggestEnabled) return;
    const s=session;
    if(s.questions){
      if(s.focus) suggestions.append(el("small",s.focus,"focus"));
      for(const [kind,question] of Object.entries(s.questions)){
        const b=button("",()=>{
          $("reply").value=s.input=question;
          $("reply").focus();
          update();
        });
        b.disabled=s.pending;
        b.append(el("b",kind),el("span",question));
        if(s.local?.includes(kind)) b.title="此题由当前实验数据补充生成";
        suggestions.append(b);
      }
      return;
    }
    suggestions.append(el("small","正在准备「"+current.title+"」的推荐问题…"));
    if(s.loading) return;
    const version=s.version;
    const valid=()=>active&&s===session&&suggestEnabled&&version===s.version&&!document.body.classList.contains("at-home");
    suggestTimer=setTimeout(async()=>{
      if(!valid()) return;
      s.loading=true;
      try{
        const data=await requestAI("questions",{key:s.topic,changes:s.changes},valid);
        if(data&&valid()){
          s.questions=data.questions;
          s.focus=data.focus;
          s.local=data.local;
        }
        else if(valid()) suggestEnabled=false;
      }catch(e){
        if(valid()){
          suggestions.replaceChildren(el("small",e.message),button("重试",showSuggestions));
          return;
        }
      }finally{s.loading=false;}
      if(s===session&&active) showSuggestions();
    },350);
  }

  function bubble(value){
    const box=el("div",undefined,"bubble");
    value.split(/```(?:sql|sqlite)?\s*\n([\s\S]*?)```/gi).forEach((part,i)=>{
      if(i%2===0){
        if(!part.trim()) return;
        const p=el("p");
        for(const token of part.trim().split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/g)){
          if(/^`[^`\n]+`$/.test(token)) p.append(el("code",token.slice(1,-1)));
          else if(/^\*\*[^*\n]+\*\*$/.test(token)) p.append(el("strong",token.slice(2,-2)));
          else p.append(token);
        }
        box.append(p);
        return;
      }
      const pre=el("pre");
      for(const token of part.split(/(\b(?:select|from|where|as|join|on|left|inner|group|by|order|having|desc|asc|count|sum|avg|limit|and|or|case|when|end|null|update|insert|into|values|distinct)\b)/gi)){
        pre.append(el("span",token));
      }
      const copy=button("复制 SQL",async()=>{
        try{await navigator.clipboard.writeText(part);copy.textContent="已复制";}
        catch{copy.textContent="请手动复制";}
      });
      box.append(copy,pre);
    });
    return box;
  }

  function render(){
    $("challenge").hidden=!session.challenge;
    $("goal").textContent=session.challenge?.goal||"";
    const log=$("dialogue");
    log.replaceChildren();
    if(!session.messages.length){
      log.append(el("p","点「出一道题」围绕本节展开实验，或直接向私教提问。运行 SQL 后可请它结合结果追问。"));
    }
    for(const message of session.messages){
      const row=el("div",undefined,"turn "+message.role);
      row.append(el("b",message.role==="user"?"我":message.local?"引导":"私教"),bubble(message.content));
      log.append(row);
    }
    log.scrollTop=log.scrollHeight;
    $("newQuestion").textContent=session.messages.length?"换一道题":"出一道题";
    $("tutorStatus").textContent=session.status;
    update();
  }

  function resultSummary(){
    if(output&&output.sql!==$("sql").value) return "";
    if(!output) return runError.slice(0,600);
    const groups=output.results;
    const preview=groups.slice(-4).map(r=>r.rows?
      {statement:r.number,columns:r.columns,count:r.rows.length,firstRows:r.rows.slice(0,8)}:
      {statement:r.number,changed:r.changed});
    if(current.key==="02.01"){
      const invoices=changes.invoices||tables.invoices.rows;
      const sample=invoices.find(([,v])=>Number.isInteger(v)&&v*3%1000!==0);
      if(sample) for(const [i,r] of groups.slice(-4).entries()){
        const fields=r.columns?.map(c=>c.toLowerCase());
        if(!fields?.includes("vendor")) continue;
        const index=r.rows.findIndex(row=>row[fields.indexOf("vendor")]===sample[0]&&
          (!fields.includes("amount")||row[fields.indexOf("amount")]===sample[1]));
        if(index>=8) preview[i].focusRow=r.rows[index];
      }
    }
    // Keep the JSON parseable. Remove whole rows, then older groups, never cut a string.
    const info={passed:output.passed,feedback:output.feedback,totalStatements:groups.length,lastResults:preview};
    while(JSON.stringify(info).length>3500){
      const largest=preview.filter(r=>r.firstRows?.length).sort((a,b)=>b.firstRows.length-a.firstRows.length)[0];
      if(largest) largest.firstRows.pop();
      else if(preview.length>1) preview.shift();
      else return JSON.stringify({totalStatements:groups.length,lastResults:[],feedback:"输出列过长，无法展示。"});
    }
    return JSON.stringify(info);
  }
  function update(){
    inspect.disabled=busy||reviewing||!$("sql").value.trim()||!!(active&&session?.pending);
    if(!active||!session) return;
    $("deepCheck").hidden=!session.challenge;
    $("deepCheck").disabled=busy||session.pending||!$("sql").value.trim();
    const waiting=session.pending;
    shortcuts.disabled=busy||waiting;
    for(const b of suggestions.querySelectorAll("button")) b.disabled=waiting;
    $("reply").readOnly=waiting;
    $("newQuestion").disabled=busy||waiting;
    $("reviewRun").disabled=busy||waiting||!resultSummary();
    $("sendReply").disabled=busy||waiting||!$("reply").value.trim();
  }

  function preview(data,snapshot,valid){
    const content=dialog("SQL 修改预览");
    content.append(el("p",data.summary));
    if(!data.edits.length) return;
    const diff=el("div",undefined,"sql-diff");
    const edits=new Map(data.edits.map(e=>[e.line,e]));
    const add=(n,mark,line,cls)=>{
      const row=el("div",undefined,cls);
      row.append(el("span",String(n)),el("span",mark),el("code",line));
      diff.append(row);
    };
    snapshot.split("\n").forEach((line,i)=>{
      const e=edits.get(i+1);
      if(!e) return add(i+1,"",line,"same");
      add(i+1,"−",line,"removed");
      e.after.split("\n").forEach(s=>add("","+",s,"added"));
    });
    const actions=el("div",undefined,"row");
    actions.append(button("取消",()=>$("modal").close()),button("应用修改",()=>{
      $("modal").close();
      if(!valid()) {reviewStatus.textContent="草稿或数据已变化，请重新检查。";return;}
      $("sql").value=data.sql;
      refresh();
      $("sql").focus();
      reviewStatus.textContent="建议已写入草稿，请手动运行验证。";
    },"primary"));
    content.append(el("h3",data.edits.map(e=>"第 "+e.line+" 行").join("、")+" · 修改前后"),diff,
      el("small","红色为原行，绿色为建议行。应用后不会自动执行。"),actions);
    diff.querySelector(".removed")?.scrollIntoView({block:"nearest"});
  }

  inspect.onclick=async()=>{
    if(inspect.disabled) return;
    const snapshot=$("sql").value, version=revision;
    const valid=()=>version===revision&&snapshot===$("sql").value&&!busy;
    const dynamic=active&&(!current.key.startsWith("03.")||!!session.task);
    const payload={key:current.key,sql:snapshot,changes,result:resultSummary(),dynamic,
      task:dynamic?session.task||current.title:undefined};
    reviewing=true;
    reviewStatus.textContent="正在核对题意、草稿和运行结果…";
    update();
    try{
      const data=await requestAI("sql-review",payload,valid);
      reviewStatus.textContent="";
      if(!valid()) {reviewStatus.textContent="内容已变化，本次建议已失效。";return;}
      if(data&&!$("modal").open) preview(data,snapshot,valid);
    }catch(e){reviewStatus.textContent=valid()?e.message:"";}
    finally{reviewing=false;update();}
  };
  update();

  async function ask(mode,help="auto"){
    const s=session;
    if(!active||busy||s.pending) return;
    const typed=s.input.trim();
    const message=mode==="new"?"":typed||helpLabels[help]||"";
    if(mode==="reply"&&!message) return;
    if(!config.configured){
      $("tutorStatus").textContent="服务端尚未启用 DeepSeek。";
      return;
    }
    const history=mode==="new"?s.previous:s.messages;
    const version=s.version, editorRevision=revision;
    const body={key:s.topic,mode,message,help,changes:s.changes,dataChanged:s.dataChanged,
      history:history.slice(-10).map(m=>({role:m.role,content:m.content}))};
    if(mode==="new") body.previousChallenge=s.challenge?.id;
    else{
      body.task=s.task;
      body.sql=$("sql").value;
      body.result=resultSummary();
      // Only compare completed previews discussed in this topic. Never reuse one as current.
      const last=s.lastDiscussed;
      if(last&&output&&(last.sql!==body.sql||last.dataKey!==s.dataKey)){
        body.previousRun={sql:last.sql,result:last.result,sameData:last.dataKey===s.dataKey};
      }
    }
    s.pending=true;
    s.status="正在等待 DeepSeek 回复…";
    render();
    try{
      const valid=()=>active&&s===session&&version===s.version&&revision===editorRevision;
      const data=await requestAI("tutor",body,valid);
      if(!valid()){
        s.status="编辑器或运行状态已变化，请重新发送。";
        return;
      }
      if(!data){s.status="";return;}
      s.dataChanged=false;
      if(mode==="new"){
        if(s===session) revision++;
        s.lastDiscussed=null;
        s.challenge=data.challenge;
        s.task=data.challenge?data.challenge.goal+"\n思考题："+data.reply:data.reply;
        s.messages=[];
        s.previous.push({role:"assistant",content:data.reply});
        s.previous=s.previous.slice(-4);
      }
      const note=mode==="review"?"请点评本次运行。"+message:helpText(typed,help);
      if(mode!=="new"&&note) s.messages.push({role:"user",content:note});
      s.messages.push({role:"assistant",content:data.reply,local:data.local});
      s.status=data.local?"本轮使用实验室提示。":"";
      if(mode==="new"){
        if(s.sql.trim()) s.status="编辑器保留了之前的草稿，请按新题意修改后重新运行。";
        if(s===session&&active&&!busy){pinned=null;refresh();}
      }
      if(mode!=="new"){
        if(s.topic.startsWith("03.")&&output){
          s.lastDiscussed=body.sql.length+body.result.length<=1800?
            {sql:body.sql,result:body.result,dataKey:s.dataKey}:null;
        }
        s.input="";
        if(s===session) $("reply").value="";
      }
    }catch(error){
      s.status=error.message||"请求失败，请检查本机服务。";
    }finally{
      s.pending=false;
      if(s===session&&active) render();
    }
  }
  $("reply").oninput=()=>{session.input=$("reply").value;update();};
  $("reply").onkeydown=e=>{
    if((e.ctrlKey||e.metaKey)&&e.key==="Enter"){e.preventDefault();ask("reply");}
  };
  $("newQuestion").onclick=()=>ask("new");
  $("sendReply").onclick=()=>ask("reply");
  $("reviewRun").onclick=()=>ask("review");
  function remember(sql,changes){
    const s=session, key=JSON.stringify(changes);
    Object.assign(s,{sql,changes});
    if(key===s.dataKey) return;
    s.dataKey=key;
    s.dataChanged=true;
    s.version++;
    s.questions=null;
    s.status="数据已更新，请用新样本验证。";
    render();
    showSuggestions();
  }
  function caseChat({key,challenge,draft,witness,initial}){
    const box=el("section",undefined,"case-chat"),log=el("div",undefined,"case-log");
    log.setAttribute("aria-live","polite");
    const input=el("textarea"), hint=el("small"), actions=el("div",undefined,"case-actions");
    const proof=el("details");
    proof.hidden=true;
    input.placeholder="写下你的猜想，或直接问哪里没看懂…";
    input.setAttribute("aria-label","反例提问");
    input.maxLength=800;
    const guide=helpActions(help=>askCase(input.value.trim(),help));
    const send=button("发送",()=>askCase(input.value.trim()),"primary");
    const history=[];
    let version=0,pending=false,locked=false,trial,full,dataChanged=false;
    function updateCase(){
      guide.disabled=pending||locked||!trial;
      send.disabled=guide.disabled||!input.value.trim();
      input.readOnly=pending;
    }
    function append(role,content,local=false){
      const row=el("div",undefined,"turn "+role);
      row.append(el("b",role==="user"?"我":local?"引导":"私教"),bubble(content));
      log.append(row);
      log.scrollTop=log.scrollHeight;
      history.push({role,content});
    }
    function summary(data){
      if(!data) return;
      return {passed:data.passed,feedback:data.feedback,difference:data.difference,timeline:data.timeline,
        results:data.results.slice(-4).map(r=>r.rows?
          {columns:r.columns,count:r.rows.length,rows:r.rows.slice(0,8)}:{changed:r.changed})};
    }
    async function askCase(typed,help="auto"){
      const question=typed||helpLabels[help];
      if(!question||!trial||pending||locked) return;
      const token=version;
      const valid=()=>box.isConnected&&$("modal").open&&token===version&&current.key===key;
      const body={mode:"case",help,key,challenge,sql:trial.sql,changes:trial.sample,
        message:question,dataChanged,history:history.slice(-8),label:witness.label,
        originalSql:draft,initial:summary(initial),baseline:summary(witness.baseline),
        originalSample:witness.data,attempt:summary(trial.data),full};
      if(new TextEncoder().encode(JSON.stringify(body)).length>64000){
        hint.textContent="实验内容过长，请缩小样本后再提问。";return;
      }
      pending=true;
      updateCase();
      hint.textContent="DeepSeek 正在核对本次反例…";
      try{
        const response=await requestAI("tutor",body,valid);
        if(!valid()) return;
        if(!response){hint.textContent="已取消提问，可继续运行反例。";return;}
        append("user",helpText(typed,help));
        append("assistant",response.reply,response.local);
        dataChanged=false;
        if(input.value.trim()===typed) input.value="";
        hint.textContent=response.local?"本轮使用实验室引导。":"";
      }catch(error){if(valid()) hint.textContent=error.message;}
      finally{pending=false;updateCase();}
    }
    function invalidate(){
      version++;
      dataChanged=history.length>0;
      trial=full=null;
      proof.hidden=true;
      proof.replaceChildren();
      hint.textContent="请先运行当前反例，再向私教提问。";
      updateCase();
    }
    input.oninput=updateCase;
    input.onkeydown=e=>{
      if((e.ctrlKey||e.metaKey)&&e.key==="Enter"){e.preventDefault();send.click();}
    };
    actions.append(guide,send);
    box.append(el("strong","DeepSeek 反例私教"),el("small","点击快捷按钮或发送时，提交本题、模拟数据、前后 SQL、运行摘要、复测失败的小样本与近期对话。关闭窗口后清空。"),
      proof,log,input,actions,hint);
    invalidate();
    return {box,invalidate,
      lock(value){
        if(value&&pending){version++;hint.textContent="正在重新运行，之前的回复已失效。";}
        locked=value;updateCase();
      },
      observe(record){
        version++;
        if(record.full){
          full={passed:record.data.passed,feedback:record.data.feedback};
          proof.replaceChildren();
          proof.hidden=true;
          proof.open=false;
          const w=record.data.witness;
          if(w?.baseline && key!=="07.02" && Object.values(w.data).every(rows=>rows.length<=8)
             && JSON.stringify(w.data).length<=3500){
            full.sample=w.data;
            full.sampleFeedback=w.baseline.feedback;
            proof.append(el("summary","查看复测失败的小样本"),el("small","仅用于定位差异。"+full.sampleFeedback));
            for(const [name,rows] of Object.entries(full.sample)){
              const wrap=el("div",undefined,"scroll");
              wrap.append(dataTable(tables[name].fields,rows));
              proof.append(el("b",name),wrap);
            }
            proof.hidden=false;
          }
          hint.textContent=trial?"已附上全部复测反馈。":"复测已完成。再点「运行反例」，就能请私教对照两次结果。";
        }else{
          trial=record;
          hint.textContent="可以问这次运行，也可以直接说出你的判断。";
        }
        updateCase();
      }};
  }
  function askPrediction(payload,valid){
    return requestAI("tutor",{...payload,mode:"prediction"},valid);
  }
  return {get active(){return active;},get challenge(){return session?.challenge?.id;},
    open,update,remember,caseChat,askPrediction,bubble};
}
