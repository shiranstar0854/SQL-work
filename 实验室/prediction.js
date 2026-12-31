"use strict";

// This dialog owns its sample and conversation. It never opens or modifies an editor draft.
async function openPrediction(key,{turn=0,focus,back,note}={}){
  const body=dialog("预测实验 · "+key);
  const frame=el("section",undefined,"prediction");
  body.append(frame);
  $("modal").onclose=()=>{
    frame.remove();
    $("modal").onclose=null;
  };
  $("modal").scrollTop=0;
  const active=()=>frame.isConnected&&$("modal").open;
  const request={experiment:"predict",key,turn,focus};
  const top=el("div",undefined,"forecast-bar");
  const title=topics.find(t=>t.key===key).title.replace(/^练习 · /,"");
  top.append(back?button("‹ 返回复习",back,"review-link"):el("b",title),
    button("换一组",()=>openPrediction(key,{turn:(turn+1)%100000,focus,back,note}),"review-link"));
  const intro=el("div","正在运行 A 组…");
  frame.append(top,intro);
  let example;
  try{example=await api("explore",request);}
  catch(e){if(active()) intro.textContent=e.message;return;}
  if(!active()) return;
  const {sample,parts,metric}=example;
  intro.replaceChildren();
  const source=el("details");
  source.open=true;
  source.append(el("summary",Object.keys(sample).length?"两组使用相同的初始数据":"两组分别从空白数据库开始"));
  for(const [name,rows] of Object.entries(sample)){
    const table=el("div",undefined,"scroll");
    table.append(dataTable(tables[name].fields,rows));
    source.append(el("small",tables[name].label+" · "+name+" · "+rows.length+" 行"),table);
  }
  intro.append(source);
  const pair=el("div",undefined,"forecast-pair");
  function renderSide(slot,tag,trial){
    const side=el("div",undefined,"forecast-side");
    const sql=el("pre"), mark=el("mark",parts[slot]);
    if(!parts[slot]) mark.title="这里没有 SQL 片段";
    sql.append(parts[0],mark,parts[3]);
    const value=el("strong"), output=el("details");
    output.append(el("summary","查看查询输出"));
    const result=el("div");
    output.append(result);
    function reveal(observed){
      value.textContent=metric+"　"+observed.value;
      output.hidden=false;
      renderResults(result,[observed.output]);
      if(observed.filtered){
        result.append(el("small","筛选后、聚合前的订单"));
        const fields=["id","customer_id","amount","status"];
        renderResults(result,[{columns:fields,rows:observed.filtered.map(r=>fields.map(k=>r[k]))}]);
      }
    }
    value.textContent=metric+"　？";
    output.hidden=true;
    if(trial) reveal(trial);
    side.append(el("b",tag),sql,value,output);
    pair.append(side);
    return reveal;
  }
  renderSide(1,"A · 已运行",example.a);
  const reveal=renderSide(2,"B · 只改高亮处");
  frame.append(pair);
  if(!parts[1]||!parts[2]) frame.append(el("small","黄色竖线标出另一组增减片段的位置。"));
  const entry=el("div",undefined,"forecast-entry");
  const guess=el("input"), reason=el("textarea"), error=el("div",undefined,"issue");
  guess.placeholder="填写预测值";
  guess.setAttribute("aria-label","B 组预测值");
  guess.maxLength=40;
  reason.maxLength=500;
  reason.placeholder="我这样判断是因为……（可选，只在请私教反馈时发送）";
  reason.setAttribute("aria-label","预测理由");
  const run=button("运行 B 验证",verify,"primary");
  const line=el("div",undefined,"forecast-bar");
  line.append(el("b","B 的"+metric+"是多少？"),guess,run);
  error.setAttribute("role","alert");
  entry.append(line,reason,error);
  frame.append(entry);
  guess.onkeydown=e=>{if(e.key==="Enter"&&!e.isComposing) run.click();};
  async function verify(){
    if(!guess.value.trim()){error.textContent="先写下你的预测，再观察结果。";guess.focus();return;}
    const check={...request,guess:guess.value.trim()};
    const initial=reason.value.trim();
    guess.disabled=reason.disabled=run.disabled=true;
    error.textContent="";
    let trial;
    try{trial=await api("explore",check);}
    catch(e){
      if(!active()) return;
      error.textContent=e.message;
      guess.disabled=reason.disabled=run.disabled=false;
      return;
    }
    if(!active()) return;
    reveal(trial.b);
    pair.children[1].querySelector("b").textContent="B · 已运行";
    const result=el("div",undefined,"forecast-answer");
    result.setAttribute("role","status");
    result.classList.toggle("different",!trial.matched);
    result.append(el("b",trial.matched?"预测相符":"预测有差异"),
      el("span","我的预测 "+trial.guess+"　·　B 实测 "+trial.b.value));
    if(initial) result.append(el("div","最初的理由　"+initial));
    if(note){
      const save=button("记到错题本",async()=>{
        save.disabled=true;
        const ok=await note(trial.matched);
        save.replaceWith(el("small",ok?"已记下预测是否相符，复习时间不变。":"浏览器未能保存，本页暂时可见。"));
      },"review-link");
      result.append(save);
    }
    entry.replaceChildren(result);
    const question=String(trial.a.value)===String(trial.b.value)?
      "改了高亮处，观测值为什么没变？":"哪条记录或哪一步操作能解释这次变化？";
    entry.append(el("h3",question));
    attachDiscussion(entry,{...check,reason:initial},active);
    result.scrollIntoView({block:"center"});
  }
}

function attachDiscussion(entry,context,active){
  const box=el("section",undefined,"case-chat");
  const log=el("div",undefined,"case-log"), input=el("textarea");
  const status=el("small"), history=[];
  const actions=el("div",undefined,"case-actions");
  const send=button("请私教反馈",()=>ask(input.value.trim()),"primary");
  const help=helpActions(choice=>ask(input.value.trim(),choice));
  let pending=false;
  log.setAttribute("aria-live","polite");
  status.setAttribute("role","status");
  input.maxLength=800;
  input.placeholder="用自己的话讲讲原因，或者追问不明白的地方。";
  input.setAttribute("aria-label","我的解释或追问");
  function update(){
    help.disabled=pending;
    send.disabled=pending||(!input.value.trim()&&(!context.reason||history.length>0));
    input.readOnly=pending;
    log.hidden=!history.length;
  }
  function append(role,content,local=false){
    history.push({role,content});
    const row=el("div",undefined,"turn "+role);
    row.append(el("b",role==="user"?"我":local?"引导":"私教"),tutor.bubble(content));
    log.append(row);
    log.hidden=false;
    log.scrollTop=log.scrollHeight;
  }
  async function ask(message,choice="auto"){
    if(pending||!active()) return;
    if(!tutor?.askPrediction){status.textContent="私教暂不可用，仍可在这里写下解释。";return;}
    const text=message||helpLabels[choice]||"请对照实测结果，看看我最初的理由是否说得通。";
    pending=true;
    update();
    status.textContent="正在请 DeepSeek 核对实测结果…";
    try{
      const response=await tutor.askPrediction({...context,help:choice,message:text,history:history.slice(-6)},active);
      if(!active()) return;
      if(!response){status.textContent="已取消，解释仍留在这里。";return;}
      append("user",helpText(message,choice)||text);
      append("assistant",response.reply,response.local);
      if(message===input.value.trim()) input.value="";
      status.textContent=response.local?"本次使用实验室引导。":"";
    }catch(e){if(active()) status.textContent=e.message;}
    finally{pending=false;update();}
  }
  input.oninput=update;
  input.onkeydown=e=>{if((e.ctrlKey||e.metaKey)&&e.key==="Enter") send.click();};
  actions.append(help,send);
  box.append(el("small","可只在这里写下解释。点击下方按钮才会将本次模拟实验、预测、最初理由和近期发言发送给 DeepSeek。换组或退出时清空。"),
             log,input,actions,status);
  entry.append(box);
  update();
}
