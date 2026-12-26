"use strict";

const states=["已掌握","探索中","待验证","待复习","未学习"];
const stages=["情境","观察","探索","归纳","实践","迁移"];
// Optional parent topics within a chapter. They guide study without locking lessons.
const parents={
  "01.04":"01.03","01.05":"01.03","01.06":"01.03","01.07":"01.03",
  "03.04":"03.03","03.05":"03.03",
  "04.02":"04.01","04.03":"04.02","04.04":"04.02","04.07":"04.01",
  "05.04":"05.03","05.06":"05.05",
  "06.02":"06.01","06.03":"06.01","06.04":"06.01","06.05":"06.04","06.06":"06.03",
  "07.03":"07.01","08.04":"08.01","09.02":"09.01","09.03":"09.01",
  "10.02":"10.01","10.03":"10.02","10.04":"10.01","11.02":"11.01"
};
let selectedChapter;

function resumeTopic() {
  const last=store.get("where");
  const recent=[...Object.entries(records),...Object.entries(guided),...Object.entries(assessments)]
    .sort((a,b)=>b[1].date.localeCompare(a[1].date));
  return current || topics.find(t=>t.key===last) || topics.find(t=>t.key===recent[0]?.[0]) || topics[0];
}

function showHome() {
  document.body.classList.add("at-home");
  document.title="学习首页 · SQL 实验室";
  const topic=resumeTopic(), key=topic.key;
  selectedChapter=chapters.find(ch=>ch.topics.includes(topic));
  $("workspaceLink").href=$("resume").href="#"+key;
  const returning=current || store.get("where") || recorded(key);
  $("resume").replaceChildren(returning?"继续学习":"开始第一个实验",icon("arrow"));
  $("workspaceLink").hidden=false;
  $("locationLabel").textContent="第 "+selectedChapter.id+" 章　"+selectedChapter.name+"　 /　"+key;
  $("resumeTitle").textContent=topic.title;
  const info=$("stageInfo"), review=assessments[key];
  info.replaceChildren();
  if(review?.step && review.state!=="已掌握"){
    const steps=el("ol");
    steps.setAttribute("aria-label","探究阶段 "+review.step+" / 6");
    stages.forEach((label,i)=>{
      const step=el("li",label,i<review.step?"lit":"");
      if(i+1===review.step) step.setAttribute("aria-current","step");
      steps.append(step);
    });
    info.append(steps);
  } else {
    const kind=topic.practice?"章末练习":tables[topic.tables[0]].label;
    info.textContent=kind+"　·　"+(review?.stage || (recorded(key)?stateOf(key):"尚未记录"));
  }
  const n=topics.filter(t=>recorded(t.key)).length;
  $("recordCount").replaceChildren(el("strong",n),el("span","/ "+topics.length)," 个主题有记录");
  $("recordMeter").max=topics.length;
  $("recordMeter").value=n;
  $("states").replaceChildren(...states.map(label=>{
    const cell=el("div");
    cell.dataset.state=label;
    cell.append(el("b",topics.filter(t=>stateOf(t.key)===label).length),el("span",label));
    return cell;
  }));
  const exercises=topics.filter(t=>t.practice).length;
  $("catalogSize").textContent=chapters.length+" 章　"+(topics.length-exercises)+" 个实验　"+exercises+" 道练习";
  $("treeSearch").value="";
  $("treeSearch").oninput=renderTree;
  $("evidence").onclick=()=>showEvidence();
  $("loading").hidden=true;
  $("overview").hidden=false;
  notebook?.render();
  renderTree();
  window.scrollTo(0,0);
}

function showEvidence(key) {
  const body=dialog("学习进度依据");
  body.append(el("p","浏览和运行不计入进度。保存记录后显示为探索中，练习通过后待验证。掌握与复习状态以私教复核为准。"));
  for(const t of topics.filter(t=>key?t.key===key:recorded(t.key))){
    const item=el("div",undefined,"entry"), a=assessments[t.key];
    item.append(el("b",t.key+"　"+t.title+"　·　"+stateOf(t.key)));
    if(a) item.append(el("div",a.date+"　"+a.stage),el("div",a.evidence),el("div",a.assessment));
    for(const [source,r] of [["统一实验室",records[t.key]],["原版实验",guided[t.key]]]){
      if(r) item.append(el("div",source+"　"+r.date.replace("T"," ")+(r.note?"　"+r.note:"")));
    }
    body.append(item);
  }
}

function renderTree(){
  const query=$("treeSearch").value.toLowerCase().trim();
  const list=$("branchList"), panel=$("branch");
  list.replaceChildren();
  panel.replaceChildren();
  const matches=(ch,t)=>[ch.id,ch.name,t.key,t.title,t.question].join(" ").toLowerCase().includes(query);
  const found=chapters.filter(ch=>ch.topics.some(t=>matches(ch,t)));
  if(!found.length){
    panel.append(el("p","没有找到相关主题，试试章节编号或 SQL 关键字。"));
    return;
  }
  if(!found.includes(selectedChapter)) selectedChapter=found[0];
  for(const ch of found){
    const tab=button("",()=>{
      selectedChapter=ch;
      renderTree();
      list.querySelector('[aria-pressed="true"]').focus({preventScroll:true});
    });
    tab.setAttribute("aria-pressed",ch===selectedChapter);
    tab.append(el("b",ch.id),ch.name,el("small",ch.topics.filter(t=>recorded(t.key)).length+" / "+ch.topics.length));
    tab.title="有记录的主题数 / 全章主题数";
    list.append(tab);
  }
  const ch=selectedChapter;
  const heading=el("div",undefined,"row branch-head");
  heading.append(el("h2","第 "+ch.id+" 章　"+ch.name));
  const practice=ch.topics.find(t=>t.practice);
  if(practice) {
    const shortcut=el("a","章末练习");
    shortcut.append(icon("arrow"));
    shortcut.href="#"+practice.key;
    heading.append(shortcut);
  }
  panel.append(heading);
  const group=el("div",undefined,"nodes"), resumeKey=resumeTopic().key;
  for(const t of ch.topics.filter(t=>matches(ch,t))){
    const state=stateOf(t.key);
    const row=el("div",undefined,"node");
    const link=el("a");
    link.href="#"+t.key;
    link.append(el("span",t.key),t.title);
    const parent=ch.topics.find(p=>p.key===parents[t.key]);
    if(parent){
      row.classList.add("child");
      const pre=el("a","前置 "+parent.key,"prereq");
      pre.href="#"+parent.key;
      pre.title=parent.title;
      row.append(pre);
    }
    row.prepend(link);
    if(t.key===resumeKey) row.classList.add("resume-node");
    const badge=recorded(t.key)?button(state,()=>showEvidence(t.key)):el("span",state);
    badge.className="status-label";
    badge.dataset.state=state;
    if(recorded(t.key)) badge.title="查看学习依据";
    row.append(badge,icon("chev"));
    group.append(row);
  }
  panel.append(group);
  revealChapter();
}

function revealChapter(){
  const list=$("branchList"), tab=list.querySelector('[aria-pressed="true"]');
  if(!tab || list.scrollWidth<=list.clientWidth) return;
  const offset=tab.getBoundingClientRect().left-list.getBoundingClientRect().left;
  if(offset<0 || offset+tab.offsetWidth>list.clientWidth) {
    list.scrollLeft+=offset-(list.clientWidth-tab.offsetWidth)/2;
  }
}
window.addEventListener("resize",revealChapter);
