"use strict";

function createTutor(config){
  // Volatile, topic-specific drafts. Never put the credential or chats in storage.
  const sessions=new Map();
  let session, active=false;
  const toggle=$("tutorToggle"), panel=$("tutorPanel");
  toggle.hidden=false;
  $("tutorModel").textContent=config.model;
  toggle.onclick=()=>{
    if(busy) return;
    active=!active;
    toggle.setAttribute("aria-pressed",String(active));
    toggle.textContent=active?"返回原题":"DeepSeek 探究";
    panel.hidden=!active;
    openEditor();
  };

  function open(topic){
    if(!sessions.has(topic)){
      sessions.set(topic,{topic,sql:"",changes:{},messages:[],previous:[],input:"",pending:false,status:""});
    }
    session=sessions.get(topic);
    $("reply").value=session.input;
    render();
    return session;
  }

  function render(){
    const log=$("dialogue");
    log.replaceChildren();
    if(!session.messages.length){
      log.append(el("p","点「出一道题」围绕本节展开实验，或直接向私教提问。运行 SQL 后可请它结合结果追问。"));
    }
    for(const message of session.messages){
      const row=el("div",undefined,"turn "+message.role);
      row.append(el("b",message.role==="user"?"我":"私教"),el("p",message.content));
      log.append(row);
    }
    log.scrollTop=log.scrollHeight;
    $("newQuestion").textContent=session.messages.length?"换一道题":"出一道题";
    $("tutorStatus").textContent=session.status;
    update();
  }

  function resultSummary(){
    if(!output) return $("feedback").hidden?"":$("feedback").textContent.slice(0,600);
    const groups=output.results;
    const preview=groups.slice(-4).map(r=>r.rows?
      {statement:r.number,columns:r.columns,count:r.rows.length,firstRows:r.rows.slice(0,5)}:
      {statement:r.number,changed:r.changed});
    const summary=JSON.stringify({totalStatements:groups.length,lastResults:preview});
    return summary.length>3500?summary.slice(0,3450)+"…（节选）":summary;
  }
  function update(){
    const waiting=session.pending;
    $("reply").readOnly=waiting;
    $("newQuestion").disabled=busy||waiting;
    $("reviewRun").disabled=busy||waiting||!resultSummary();
    $("sendReply").disabled=busy||waiting||!$("reply").value.trim();
  }

  async function ask(mode){
    const s=session;
    if(!active||busy||s.pending) return;
    const message=s.input.trim();
    if(mode==="reply"&&!message) return;
    if(!config.configured){
      $("tutorStatus").textContent="服务端尚未启用 DeepSeek。";
      return;
    }
    const history=mode==="new"?s.previous:s.messages;
    const body={key:s.topic,mode,message,changes:s.changes,
      history:history.slice(-10).map(m=>({role:m.role,content:m.context||m.content}))};
    if(mode!=="new"){
      body.sql=s.sql;
      body.result=resultSummary();
    }
    s.pending=true;
    s.status="正在等待 DeepSeek 回复…";
    render();
    try{
      const data=await api("tutor",body);
      if(mode==="new"){
        s.messages=[];
        s.previous.push({role:"assistant",content:data.reply});
        s.previous=s.previous.slice(-4);
      }
      const note=mode==="review"?"请点评本次运行。"+message:message;
      if(note){
        const context=body.result?note+"\n当时的 SQL 节选："+body.sql.slice(0,360)+"\n当时的运行节选："+body.result.slice(0,360):note;
        s.messages.push({role:"user",content:note,context});
      }
      s.messages.push({role:"assistant",content:data.reply});
      s.input="";
      s.status=mode!=="new"&&body.sql!==s.sql?"此回复对应发送时的 SQL。":"";
      if(mode==="new"&&s.sql.trim()){
        s.status="编辑器保留了之前的草稿，请按新题意修改后重新运行。";
        if(s===session&&active&&!busy){pinned=null;refresh();}
      }
      if(s===session) $("reply").value="";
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
  return {get active(){return active;},open,update,remember(sql,changes){Object.assign(session,{sql,changes});}};
}
