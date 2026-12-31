// playwright-cli run-code --filename=tests/reviews.browser.js on a running local lab.
// Use a separate browser context so that even a failed test cannot alter real drafts.
async page=>{
  const origin=page.url().split("/").slice(0,3).join("/");
  if(!/^http:\/\/127\.0\.0\.1:\d+$/.test(origin)) throw Error("Use a local lab");
  const legacy=JSON.stringify([{key:"01.06",code:"01.06/base",name:"投影与重复行",focus:"columns",
    round:2,turn:3,times:2,failed:1,events:["曾复习"],date:"2025-01-01",due:"2025-01-02",step:"transfer"}]);
  const context=await page.context().browser().newContext({storageState:{cookies:[],origins:[
    {origin,localStorage:[{name:"sql-course:review-v1",value:legacy}]}
  ]}});
  const errors=[];
  context.on("page",p=>p.on("pageerror",e=>errors.push(e.message)));
  context.setDefaultTimeout(5000);
  const button=(p,name)=>p.getByRole("button",{name,exact:true});
  const click=(p,name)=>button(p,name).click();
  const card=(p,key)=>p.locator(".review-card").filter({hasText:key});
  const good="SELECT customer_id,SUM(amount) AS paid_total FROM orders WHERE status='已付' GROUP BY customer_id ORDER BY customer_id";
  async function prepare(p,key,sql){
    await p.goto(origin+"/#"+key);
    await p.getByRole("textbox",{name:"SQL 编辑器"}).fill(sql);
    await click(p,"深度验证");
    await button(p,"加入错题本").waitFor();
  }
  async function save(p){
    await click(p,"加入错题本");
    await p.getByText(/已收录 ·/).waitFor();
  }
  async function history(p){
    await click(p,"学习记录");
    await click(p,"错题本与复习");
  }
  try{
    const a=await context.newPage(), b=await context.newPage();
    const incorrect=good.replace("SUM(amount)","SUM(DISTINCT amount)");
    await Promise.all([prepare(a,"03.06",incorrect),prepare(b,"05.06","SELECT id,name,0 FROM staff ORDER BY id")]);
    await Promise.all([save(a),save(b)]);
    await click(a,"错题本");
    await card(a,"05.06").waitFor();
    await card(a,"01.06").getByText(/完成 2 轮/).waitFor();
    await a.getByText(/LIKE 与前缀匹配 ·/).waitFor();
    await a.getByText(/递归与层级深度 ·/).waitFor();
    await b.reload();
    await history(b);
    await card(b,"05.06").waitFor();
    // Both tabs answer the same round. Only the first successful retry advances it.
    for(const p of [a,b]){
      await click(card(p,"03.06"),"独立复测");
      await p.getByRole("textbox",{name:"复测 SQL"}).fill(good);
    }
    await click(a,"提交复测");
    await button(a,"继续 · 原理辨析").waitFor();
    await click(b,"提交复测");
    await b.getByText(/未重复计入/).waitFor();
    await click(a,"继续 · 原理辨析");
    await a.getByRole("button",{name:/两笔各计一次/}).click();
    await click(a,"继续 · 跨行业迁移");
    await a.getByRole("textbox",{name:"复测 SQL"}).fill("SELECT voucher,sum(amount) FROM ledger WHERE side='借' GROUP BY voucher ORDER BY voucher");
    await click(a,"提交复测");
    await click(a,"查看错题本");
    await card(a,"03.06").getByText(/完成 1 轮/).waitFor();
    await click(b,"关闭");
    await prepare(b,"03.06",incorrect);
    await save(b);
    await card(a,"03.06").getByText(/收录 2 次.*完成 1 轮/).waitFor();
    await click(a,"关闭");
    await Promise.all([prepare(a,"03.06",incorrect),prepare(b,"03.06",incorrect)]);
    await Promise.all([save(a),save(b)]);
    await a.reload();
    await history(a);
    await card(a,"03.06").getByText(/收录 4 次.*完成 1 轮/).waitFor();
    await card(a,"05.06").waitFor();
    const storage=(await context.storageState()).origins.find(r=>r.origin===origin).localStorage;
    if(storage.find(x=>x.name==="sql-course:review-v1")?.value!==legacy) throw Error("Legacy snapshot changed");
    // A failed write must not resurrect the older retry step during this session.
    await a.evaluate(()=>{
      Storage.prototype.setItem=()=>{throw new DOMException("Simulated quota","QuotaExceededError");};
    });
    await click(card(a,"03.06"),"独立复测");
    await a.getByRole("textbox",{name:"复测 SQL"}).fill(good);
    await click(a,"提交复测");
    await a.getByText(/本次复习只在当前页面有效/).waitFor();
    await click(a,"继续 · 原理辨析");
    await a.getByRole("button",{name:/两笔各计一次/}).click();
    await button(a,"继续 · 跨行业迁移").waitFor();
    if(errors.length) throw Error(errors.join(", "));
    return "PASS · legacy, distinct cards, concurrent collection, stale submissions, one full round, live sync, reload, quota failure";
  }finally{
    await context.close();
  }
}
