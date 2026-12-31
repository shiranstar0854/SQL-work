"use strict";
const $ = id => document.getElementById(id);
function el(tag,text,cls) {
  const n=document.createElement(tag);
  if (text!==undefined) n.textContent=text;
  if (cls) n.className=cls;
  return n;
}
function button(text,fn,cls) {
  const b=el("button",text,cls);
  b.type="button";
  b.onclick=fn;
  return b;
}
// Each shortcut sends one turn. Regular Send always returns to automatic guidance.
const helpLabels={hint:"给点提示",explain:"直接讲解",check:"核对我的理解"};
function helpActions(send){
  const group=el("fieldset",undefined,"help-actions");
  group.setAttribute("aria-label","本轮帮助方式，点击即发送");
  for(const [help,label] of Object.entries(helpLabels)){
    const action=button(label,()=>send(help));
    action.title="点击发送当前输入，仅本次使用「"+label+"」";
    group.append(action);
  }
  return group;
}
function helpText(message,help){
  return helpLabels[help] ? helpLabels[help]+(message?" · "+message:"") : message;
}
function icon(id) {
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  const use=document.createElementNS(svg.namespaceURI,"use");
  use.setAttribute("href","#"+id);
  svg.append(use);
  svg.setAttribute("aria-hidden","true");
  return svg;
}
async function api(path,payload) {
  const res=await fetch("/api/"+path,payload?{
    method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)
  }:{});
  if(res.status===429) throw Error("请求过于频繁，请稍后再试。");
  const value=await res.json().catch(()=>({error:"服务暂时无法响应。"}));
  if(!res.ok||value.error) throw Object.assign(Error(value.error||"请求失败，请稍后再试。"),{status:res.status});
  return value;
}
const store={
  get(k){try{return JSON.parse(localStorage.getItem("sql-course:"+k))}catch{return null}},
  set(k,v){try{localStorage.setItem("sql-course:"+k,JSON.stringify(v))}catch{$("local").textContent="浏览器未允许保存草稿"}}
};
let chapters,topics,tables,records,current,source,changes={},busy=false,output,pinned;
let tutor,originals,online=false;
let revision=0,runError="";
const expanded=new Set();
let assessments={},guided={};
let notebook;
const recorded=key=>Boolean(records[key]||guided[key]||assessments[key]);
function stateOf(key) {
  return assessments[key]?.state || (records[key]?.passed ? "待验证" : recorded(key) ? "探索中" : "未学习");
}
const baseSQL=()=>tutor?.active?"":current.sql||"";
function navigation(reveal=false) {
  const search=$("search").value.trim().toLowerCase();
  const nav=$("chapters");
  const old=nav.scrollTop;
  nav.replaceChildren();
  for(const ch of chapters) {
    const label=ch.id+" "+ch.name;
    const match=label.toLowerCase().includes(search);
    const list=ch.topics.filter(t=>match||(t.key+" "+t.title+" "+(t.sql||"")+" "+t.question).toLowerCase().includes(search));
    if(!list.length) continue;
    const open=search!==""||expanded.has(ch.id);
    const toggle=button("",()=>{
      if(search) {
        $("search").value="";
        expanded.add(ch.id);
      } else if(open) expanded.delete(ch.id);
      else expanded.add(ch.id);
      navigation();
    },"chapter");
    toggle.classList.toggle("active",current.key.startsWith(ch.id+"."));
    toggle.setAttribute("aria-expanded",open);
    toggle.append(el("b",ch.id),ch.name,icon("chev"));
    nav.append(toggle);
    if (!open) continue;
    const group=el("div",undefined,"items");
    for(const t of list) {
      const b=button(t.title,()=>go(t.key),"topic");
      b.dataset.key=t.key;
      if(t===current) { b.classList.add("current");b.setAttribute("aria-current","page"); }
      if(recorded(t.key)) {b.append(icon("check"));b.title="已记录 · "+stateOf(t.key);}
      group.append(b);
    }
    nav.append(group);
  }
  if(!nav.children.length) nav.append(el("small","没有匹配的主题。","center"));
  nav.scrollTop=old;
  if(reveal) nav.querySelector(".current")?.scrollIntoView({block:"nearest"});
  const count=topics.filter(t=>recorded(t.key)).length;
  $("total").textContent=count+" / "+topics.length;
  $("meter").max=topics.length;
  $("meter").value=count;
}
function menu(show) {
  $("side").classList.toggle("open",show);
  $("shade").hidden=!show;
}
function go(key) {
  if(busy) return;
  revision++;
  $("reviewStatus").textContent="";
  const t=topics.find(t=>t.key===key);
  $("modal").close();
  menu(false);
  if(!t) return typeof showHome==="function"?showHome():go(topics[0].key);
  document.body.classList.remove("at-home");
  $("search").value="";
  const ch=chapters.find(c=>c.topics.includes(t));
  if (current && current.key.slice(0,2)!==ch.id) expanded.delete(current.key.slice(0,2));
  expanded.add(ch.id);
  if(t===current) {
    document.title=t.title+" · SQL 实验室";
    return navigation(true);
  }
  current=t;
  $("badge").textContent=t.key;
  $("title").textContent=t.title;
  $("path").replaceChildren("课程目录",icon("chev"),ch.id+" "+ch.name);
  $("classic").href="/guided/"+Number(t.key.slice(-2))+"/";
  $("classic").hidden=!t.key.startsWith("01.") || !originals.includes($("classic").pathname);
  $("prev").disabled=t===topics[0];
  $("next").disabled=t===topics.at(-1);
  $("next").title=topics[topics.indexOf(t)+1]?.title||"已到最后一项";
  document.title=t.title+" · SQL 实验室";
  history.replaceState(null,"","#"+t.key);
  store.set("where",t.key);
  navigation(true);
  openEditor();
  window.scrollTo(0,0);
}
function openEditor(original){
  const t=current, dynamic=!!tutor?.active;
  const draft=dynamic?tutor.open(t.key,original):store.get(t.key);
  changes=draft?.changes||{};
  source=t.tables[0];
  pinned=null;
  $("question").hidden=dynamic;
  $("question").textContent=dynamic?"":t.question;
  $("action").textContent=t.practice&&!dynamic?"运行并验证":"运行 SQL";
  $("tip").hidden=dynamic||!t.practice;
  $("tip").textContent="查看提示";
  $("hint").hidden=true;
  $("hint").textContent=dynamic?"":t.hint||"";
  $("record").hidden=dynamic;
  $("deepCheck").hidden=dynamic&&!tutor.challenge;
  $("deepCheck").title=t.goal&&!dynamic?"按本节核对要求进行检查，普通运行仍可自由探索":"用独立样本验证当前任务";
  $("labGoal").hidden=dynamic||!t.goal;
  $("goalText").textContent=t.goal||"";
  $("record").title=t.practice?"保存前会自动完成深度验证":"";
  $("sql").value=draft?.sql??(dynamic?"":records[t.key]?.sql??baseSQL());
  $("sql").scrollTop=$("sql").scrollLeft=0;
  drawSource();
  refresh();
}
function remember(){
  if(tutor?.active){
    tutor.remember($("sql").value,changes);
    $("draft").textContent="探究草稿";
    return;
  }
  store.set(current.key,{sql:$("sql").value,changes});
  $("draft").textContent=$("sql").value!==baseSQL()?"本机草稿":"";
}
function highlight() {
  const sql=$("sql").value;
  const tokens=/(--[^\n]*|\/\*[\s\S]*?\*\/|'(?:[^']|'')*'|"(?:[^"]|"")*"|\b(?:select|from|as|distinct|where|between|and|or|is|not|null|in|exists|like|order|by|desc|asc|limit|offset|group|having|case|when|then|else|end|on|join|inner|right|left|full|cross|union|all|intersect|except|with|recursive|window|over|partition|rows|preceding|following|current|row|unbounded|insert|into|values|update|set|delete|create|table|view|trigger|index|alter|rename|column|begin|commit|rollback|to|savepoint|explain|query|plan|primary|key|references|unique|check|default|count|sum|avg|max|min|cast)\b|\b\d+(?:\.\d+)?\b)/ig;
  const fragment=document.createDocumentFragment();
  sql.split(tokens).forEach((part,i)=>{
    if(i%2===0) fragment.append(part);
    else fragment.append(el("span",part,/^[-/]/.test(part)?"comment":/^['"]/.test(part)?"str":/^\d/.test(part)?"num":"kw"));
  });
  $("paint").replaceChildren(fragment,"\n");
  $("lines").textContent=sql.split("\n").map((_,i)=>i+1).join("\n")+"\n";
  align();
}
function align(){
  $("lines").scrollTop=$("paint").scrollTop=$("sql").scrollTop;
  $("paint").scrollLeft=$("sql").scrollLeft;
}
function dataTable(fields, rows) {
  const table=el("table");
  const head=table.createTHead().insertRow();
  fields.forEach(f=>head.append(el("th",f)));
  const body=table.createTBody();
  for(const row of rows) {
    const tr=body.insertRow();
    row.forEach(v=>tr.append(el("td",v??"NULL",v===null?"null":"")));
  }
  return table;
}
function drawSource(){
  $("tables").replaceChildren();
  for(const name of current.tables) {
    const b=button(name,()=>{source=name;drawSource();},name===source?"active":"");
    b.title=tables[name].label;
    $("tables").append(b);
  }
  const spec=tables[source], rows=changes[source]||spec.rows;
  $("source").replaceChildren(dataTable(spec.fields,rows));
  $("dataSize").textContent=spec.label+" · "+rows.length+" 行 · "+spec.fields.length+" 列";
  $("restoreData").hidden=!Object.keys(changes).length;
}
function status(text,ok=false) {
  $("feedback").hidden=!text;
  $("feedback").textContent=text||"";
  $("feedback").classList.toggle("ok",ok);
}
function controls(){
  $("tutorToggle").disabled=busy;
  if(tutor) tutor.update();
  for(const id of ["run","edit","reset","restoreData","history","predict"]) $(id).disabled=busy;
  $("sql").readOnly=busy;
  $("pinResult").disabled=busy || !output?.results.length;
  $("deepCheck").disabled=busy||!$("sql").value.trim();
  $("record").disabled=busy || !output || output.passed===false;
}
function refresh(){
  revision++;
  runError="";
  $("reviewStatus").textContent="";
  output=null;
  remember();
  highlight();
  status();
  drawOutput();
  controls();
}
function drawChecks(){
  const checks=$("checks");
  checks.replaceChildren();
  checks.hidden=!output?.checks;
  if(!output?.checks) return;
  const {witness,dynamic,verdict}=output;
  if(output.reviewFocus) notebook?.offer(checks,current.key,output);
  if(witness){
    const card=el("div",undefined,"witness");
    const info=el("div");
    const rows=Object.values(witness.data).reduce((n,list)=>n+list.length,0);
    const detail=current.key==="07.02"?"报销单约束 · claims":
      (rows<witness.before?"从 "+witness.before+" 行缩减至 "+rows+" 行":"可复测样本 · "+rows+" 行")+
      "　"+Object.keys(witness.data).join(" + ");
    info.append(el("strong",witness.label),el("small",detail));
    if(tutor) info.append(el("small","运行反例后，可在窗口下方向 DeepSeek 提问。"));
    card.append(info,button("进入反例实验",()=>replayCase(witness),"primary"));
    checks.append(card);
  }
  const items=el("div",undefined,"check-list");
  for(const c of output.checks){
    const item=el("details",undefined,c.passed?"":"failed");
    item.append(el("summary",(c.passed?"✓ ":"× ")+c.label));
    if(c.change) item.append(el("p",c.change));
    item.append(el("p",c.feedback));
    item.open=!c.passed&&!witness;
    items.append(item);
  }
  if(dynamic?.length){
    const group=el("details",undefined,dynamic.at(-1).passed?"":"failed");
    group.append(el("summary","动态检查　"+dynamic.filter(c=>c.passed).length+"/"+dynamic.length));
    for(const c of dynamic){
      group.append(el("div",(c.passed?"✓ ":"× ")+c.label,c.passed?"":"issue"));
      if(!c.passed) group.append(el("small",c.feedback));
    }
    items.append(group);
  }
  checks.append(items);
  const note=verdict==="incomplete"?"未完成的检查不会记为通过。":
    witness?"遇到首个问题后停止扩展。下方保留当前数据的运行结果。":
    "补充检查使用独立副本，不改动当前数据。展开查看条件。";
  checks.append(el("small",note));
}
function drawOutput(){
  drawChecks();
  $("pinned").hidden=!pinned;
  $("compare").classList.toggle("split",!!pinned);
  $("results").replaceChildren();
  $("pinned").replaceChildren();
  $("rowcount").textContent="";
  if(pinned){
    const bar=el("div","对照 A","caption");
    bar.append(button("取消固定",()=>{pinned=null;drawOutput();}));
    $("pinned").append(bar,el("pre",pinned.sql,"outsql"));
    renderResults($("pinned"),pinned.results);
  }
  if(!output?.results.length){
    const blank=el("div",undefined,"empty");
    blank.append(icon("code"),busy?"正在运行…":output?"暂无运行结果":"运行查询后，在这里查看结果");
    $("results").append(blank);
    return;
  }
  if(pinned) $("results").append(el("div","本次 B","caption"));
  const last=output.results.at(-1);
  $("rowcount").textContent=output.results.length>1?output.results.length+" 组结果":last.rows?last.rows.length+" 行 · "+last.columns.length+" 列":"执行完成";
  renderResults($("results"),output.results);
}
function renderResults(box,results){
  for(const r of results){
    if(results.length>1) box.append(el("div","语句 "+r.number+(r.rows?"　·　"+r.rows.length+" 行":""),"caption"));
    if(r.rows) {
      const wrap=el("div",undefined,"scroll");
      wrap.append(dataTable(r.columns,r.rows));
      if(!r.rows.length) wrap.append(el("small","0 行","center"));
      box.append(wrap);
    }else box.append(el("div",r.changed===null?"执行完成。":"影响 "+r.changed+" 行。","center"));
  }
}
async function execute(save=false,note="",deep=false) {
  if(!current||busy) return;
  if(save&&tutor?.active) return;
  const sql=$("sql").value;
  if(!sql.trim()) return status("请先在编辑器中写一条 SQL。");
  revision++;
  runError="";
  $("reviewStatus").textContent="";
  busy=true;
  if(!save) output=null;
  controls();status();drawOutput();
  try{
    const challenge=tutor?.active?tutor.challenge:deep&&!current.practice?current.key+"/base":undefined;
    const data=await api(tutor?.active||challenge?"explore":save&&!online?"save":"run",
      {key:current.key,sql,changes,note:online?"":note,deep:deep||save,
       challenge});
    output={...data,sql,challenge};
    if(save){
      if(data.passed===false) return status(data.feedback+" 暂未保存。");
      if(online){
        data.entry={key:current.key,title:current.title,sql,note,date:new Date().toISOString(),
          edited:!!Object.keys(changes).length,passed:data.passed??null};
        try{
          localStorage.setItem("sql-course:history",JSON.stringify({...records,[current.key]:data.entry}));
        }catch{
          return status("浏览器未能保存记录，请检查存储权限和剩余空间。");
        }
      }
      records[current.key]=data.entry;
      navigation();
      status("已记录本次 SQL 与笔记，可在「学习记录」回看。",true);
    }else status(data.feedback,data.passed);
  }catch(e){
    const msg=e.message;
    if(!save) runError=msg;
    const clue=/no such column/.test(msg)?"检查原始列名和别名的使用位置。":
      /no such table/.test(msg)?"查看本节模拟数据中的表名。":
      /authorized|prohibited/.test(msg)?"仅支持当前内存库内的操作。":
      /interrupted/.test(msg)?"请缩小查询范围或检查递归终止条件。":"";
    status(msg+(clue?"　"+clue:""));
  }finally{
    busy=false;drawOutput();controls();
    if(location.hash!=="#"+current.key) return go(location.hash.slice(1));
    if(window.innerWidth<761) document.querySelector(".output").scrollIntoView({block:"start"});
  }
}
function dialog(title){
  $("modalTitle").textContent=title;
  $("body").replaceChildren();
  $("modal").showModal();
  return $("body");
}
function cellValue(input,spec,i){
  const v=input.value.trim();
  if(v==="NULL") return null;
  if(!spec.numeric[i]) return v;
  if(!v||!Number.isFinite(Number(v))) throw Error(spec.fields[i]+" 需要数字或 NULL");
  return Number(v);
}
function replayCase(witness){
  // The modal owns its inputs. Never invoke remember(), save, or the main editor's refresh().
  const key=current.key, original=changes, draft=output.sql;
  const challenge=output.challenge, initial=output;
  const body=dialog("反例实验 · "+key);
  const panel=el("div",undefined,"replay");
  body.append(panel);
  $("modal").addEventListener("close",()=>panel.remove(),{once:true});
  const form=el("div"), editor=el("textarea"), tools=el("div",undefined,"row");
  const message=el("div",undefined,"replay-status"), results=el("div");
  message.setAttribute("role","status");
  editor.setAttribute("aria-label","反例 SQL");
  editor.spellcheck=false;
  editor.value=draft;
  const readers=[];
  const compare=el("div",undefined,"trial-compare");
  const caseTutor=tutor?.caseChat({key,challenge,draft,witness,initial});
  function loadRows(){
    form.replaceChildren();
    readers.length=0;
    for(const [name,rows] of Object.entries(witness.data)){
      const spec=tables[name], wrap=el("div",undefined,"scroll");
      const table=dataTable(spec.fields,[]);
      const inputs=rows.map((values,n)=>{
        const row=table.tBodies[0].insertRow();
        return values.map((value,i)=>{
          const input=el("input");
          input.value=value??"NULL";
          input.maxLength=100;
          input.setAttribute("aria-label",name+" 第 "+(n+1)+" 行 "+spec.fields[i]);
          row.insertCell().append(input);
          return input;
        });
      });
      readers.push(data=>{
        data[name]=inputs.map((row,n)=>row.map((input,i)=>
          input.value===String(rows[n][i]??"NULL")?rows[n][i]:cellValue(input,spec,i)));
      });
      wrap.append(table);
      const title=el("div",name+" · "+rows.length+" 行","caption");
      title.append(el("small","左右滑动查看各列","swipe"));
      form.append(title,wrap);
    }
  }
  function clear(){
    message.replaceChildren();
    results.replaceChildren();
    compare.replaceChildren();
    caseTutor?.invalidate();
  }
  form.oninput=editor.oninput=clear;
  function drawComparison(data,sample){
    const first=witness.baseline;
    if(!first) return;
    const same=JSON.stringify(sample)===JSON.stringify(witness.data);
    const label=same?(editor.value===draft?"原样复现":"只改了 SQL"):editor.value===draft?"只改了数据":"数据和 SQL 都有变化";
    const title=el("summary","修正前后对照 · "+label);
    const section=el("details");
    section.append(title);
    section.open=draft!==editor.value||!same;
    const pair=el("div",undefined,"trial-pair");
    for(const [name,trial,query] of [["初始反例",first,draft],["本次运行",data,editor.value]]){
      const cell=el("div");
      cell.append(el("div",name+" · "+(trial.passed===true?"通过":trial.passed===false?"待修正":"未核对"),"caption"),
                  el("pre",query,"outsql"),el("small",trial.feedback));
      renderResults(cell,trial.results);
      pair.append(cell);
    }
    section.append(pair);
    if(!same) section.append(el("small","两次数据不同，不能单凭本次通过判断原问题已修正。"));
    compare.append(section);
  }
  async function runTrial(full){
    message.replaceChildren();
    results.replaceChildren();
    if(!full) compare.replaceChildren();
    const inputs=[...form.querySelectorAll("input"),editor,...tools.querySelectorAll("button")];
    inputs.forEach(n=>n.disabled=true);
    caseTutor?.lock(true);
    message.textContent="正在验证…";
    message.className="replay-status";
    try{
      const sample={};
      if(!full) readers.forEach(read=>read(sample));
      const data=await api(challenge?"explore":"run",{key,challenge,sql:editor.value,
        changes:full?original:sample,deep:full,replay:!full});
      if(!panel.isConnected||!$("modal").open) return;
      if(!full) drawComparison(data,sample);
      caseTutor?.observe({full,sample,sql:editor.value,data});
      message.textContent=(full?"原实验全部检查 · ":"反例数据 · ")+data.feedback;
      message.classList.add(data.passed?"ok":"issue");
      if(data.timeline?.length){
        const timeline=el("details");
        timeline.append(el("summary","查看本次事务状态"));
        for(const step of data.timeline) timeline.append(el("div",step));
        timeline.append(el("small","本次运行结束即关闭内存库，下一次运行会重新载入数据。"));
        results.append(timeline);
      }
      if(data.difference){
        const diff=el("details");
        const d=data.difference, show=row=>row===null?"无此行":JSON.stringify(row);
        diff.append(el("summary","查看首处差异 · "+d.label),el("div","本次　"+show(d.actual)),
                    el("div","预期　"+show(d.expected)));
        results.append(diff);
      }
      if(data.results.length){
        results.append(el("small",full?"原实验数据的运行结果":"反例数据的运行结果"));
        renderResults(results,data.results);
      }
    }catch(e){
      message.textContent=e.message;message.classList.add("issue");
      caseTutor?.invalidate();
    }
    finally{inputs.forEach(n=>n.disabled=false);caseTutor?.lock(false);}
  }
  tools.append(button("重置反例",()=>{loadRows();editor.value=draft;clear();}),
    button("返回原实验",()=>$("modal").close()),
    button("复测全部",()=>runTrial(true)),button("运行反例",()=>runTrial(false),"primary"));
  loadRows();
  form.hidden=key==="07.02";
  panel.append(el("strong",witness.label),
    el("p",form.hidden?"修改建表语句，再运行检查报销单约束。修改仅在窗口内有效。":
      "试着只改一个值，再观察结果。可填 NULL。这里的修改仅在窗口内有效。"),
    form,el("div","SQL 草稿副本","caption"),editor,
    el("small","「复测全部」用这里的 SQL 检查原实验数据和补充样本，不写回草稿或进度。"),
    tools,message,compare,results);
  if(caseTutor) panel.append(caseTutor.box);
}
function editSource(){
  const spec=tables[source];
  const body=dialog("编辑 "+source+" · "+spec.label);
  const wrap=el("div",undefined,"scroll");
  const table=dataTable(spec.fields,[]);
  const rows=table.tBodies[0];
  function add(values) {
    if(rows.rows.length>=40) return;
    const r=rows.insertRow();
    spec.fields.forEach((field,i)=>{
      const input=el("input");
      input.value=values[i]===null?"NULL":values[i]??"";
      input.maxLength=100;
      input.setAttribute("aria-label",field);
      r.insertCell().append(input);
    });
    r.insertCell().append(button("移除",()=>{if(rows.rows.length>1)r.remove();}));
  }
  (changes[source]||spec.rows).forEach(add);
  wrap.append(table);
  const tools=el("div",undefined,"row"),message=el("p");
  tools.append(button("＋ 添加一行",()=>{add([]);wrap.scrollTop=wrap.scrollHeight;}),button("应用数据",()=>{
    try{
      const values=Array.from(rows.rows,r=>Array.from(r.querySelectorAll("input"),(x,i)=>cellValue(x,spec,i)));
      changes[source]=values;
      $("modal").close();drawSource();refresh();
    }catch(e){message.textContent=e.message;}
  },"primary"));
  body.append(el("p","可填 NULL 表示空值。只使用虚构信息，编辑保留在本浏览器的当前主题内。"),wrap,tools,message);
}
function capture(){
  const body=dialog("记录进度 · "+current.title);
  const note=el("textarea");
  note.maxLength=1000;
  note.value=records[current.key]?.note||"";
  note.placeholder="我观察到……因为……（选填）";
  const tools=el("div",undefined,"row");
  tools.append(button(online?"保存到此浏览器":"保存到本机",()=>{$("modal").close();execute(true,note.value.trim());},"primary"));
  const check=current.practice?"保存前会自动深度验证，全部检查通过才记录。":"";
  body.append(el("p",check+(online?"记录仅保存在当前浏览器，清除站点数据后将丢失。":"保存当前 SQL 和观察记录。")+"记录进度不会自动标记为掌握。"),note,tools);
  note.focus();
}
function showHistory(){
  const body=dialog("学习记录");
  if(notebook) body.append(button("错题本与复习",notebook.open,"review-link"));
  body.append(el("p",online?"仅显示此浏览器中每个主题最近保存的记录。":"每个主题分别显示统一实验室和原版实验最近保存的记录。"));
  const entries=[...Object.values(records), ...Object.entries(guided).map(([key,r])=>({...r,key,original:true}))]
    .sort((a,b)=>b.date.localeCompare(a.date));
  if(!entries.length) body.append(el("p","暂无保存的记录。"));
  for(const r of entries){
    const block=el("div",undefined,"entry");
    const topic=topics.find(t=>t.key===r.key);
    const link=el("a",r.key+"　"+topic.title+(r.original?" · 原版实验 ↗":""));
    link.href=r.original?"/guided/"+Number(r.key.slice(-2))+"/":"#"+r.key;
    if(r.original) {link.target="_blank";link.rel="noopener";}
    link.onclick=()=>$("modal").close();
    block.append(link,el("small",r.date.replace("T"," ")+(r.passed?" · 验证通过":"")+(r.edited?" · 修改过模拟数据":"")));
    if(r.sql) block.append(el("pre",r.sql));
    if(r.note) block.append(el("div",r.note));
    body.append(block);
  }
}
$("menu").onclick=()=>menu(true);
$("hideMenu").onclick=$("shade").onclick=()=>menu(false);
$("close").onclick=()=>$("modal").close();
$("search").oninput=()=>navigation();
$("history").onclick=showHistory;
$("predict").onclick=()=>openPrediction(current.key);
$("tip").onclick=()=>{$("hint").hidden=!$("hint").hidden;$("tip").textContent=$("hint").hidden?"查看提示":"收起提示";};
$("prev").onclick=()=>go(topics[topics.indexOf(current)-1].key);
$("next").onclick=()=>go(topics[topics.indexOf(current)+1].key);
$("edit").onclick=editSource;
$("restoreData").onclick=()=>{changes={};drawSource();refresh();};
$("sql").oninput=refresh;
$("sql").onscroll=align;
$("sql").onkeydown=e=>{
  if((e.ctrlKey||e.metaKey)&&e.key==="Enter"){e.preventDefault();execute();}
};
$("run").onclick=()=>execute();
$("deepCheck").onclick=()=>execute(false,"",true);
$("reset").onclick=()=>{$("sql").value=baseSQL();refresh();$("sql").focus();};
$("pinResult").onclick=()=>{pinned=output;drawOutput();};
$("record").onclick=capture;
window.addEventListener("keydown",e=>{if(e.key==="Escape")menu(false);});
window.addEventListener("hashchange",()=>{if(topics&&!busy) go(location.hash.slice(1));});
api("start").then(async data=>{
  // An already running pre-home server still serves these shared editor files.
  if(data.home){
    const css=el("link"), js=el("script");
    css.rel="stylesheet";
    css.href="/home.css";
    js.src="/home.js";
    await Promise.all([css,js].map(node=>new Promise((resolve,reject)=>{
      node.onload=resolve;
      node.onerror=()=>reject(Error("首页资源加载失败"));
      document.head.append(node);
    })));
  }
  chapters=data.chapters;
  topics=chapters.flatMap(c=>c.topics);
  tables=data.tables;
  online=!!data.online;
  records=online?(store.get("history")||{}):data.history;
  $("history").disabled=false;
  originals=data.originals||["/guided/1/","/guided/2/"];
  assessments=data.progress||{};
  guided=data.guided||{};
  if(data.reviewTopics && typeof createNotebook==="function") notebook=createNotebook(data);
  $("engine").textContent="SQLite "+data.version;
  $("engine").className="on";
  if(data.tutor){
    const style=el("link"), script=el("script");
    style.rel="stylesheet";
    style.href="/tutor.css";
    script.src="/tutor.js";
    script.onload=()=>{tutor=createTutor(data.tutor);};
    document.head.append(style,script);
  }
  if(!data.home){
    document.querySelectorAll(".home-link,.brand").forEach(a=>a.href="http://127.0.0.1:8768/");
    const last=Object.values(records).sort((a,b)=>b.date.localeCompare(a.date))[0];
    return go(location.hash.slice(1)||store.get("where")||last?.key||"01.02");
  }
  go(location.hash.slice(1));
}).catch(e=>{$("loading").textContent="无法打开课程，请重新启动 SQL 实验室。"+e.message;});
