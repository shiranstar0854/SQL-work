// playwright-cli run-code --filename=tests/coaching.browser.js on the local lab.
// Real SQLite and UI. Intercept only the external tutor path to inspect its payload.
async page=>{
  const origin=page.url().split("/").slice(0,3).join("/");
  if(!/^http:\/\/127\.0\.0\.1:\d+$/.test(origin)) throw Error("Use a local lab");
  const context=await page.context().browser().newContext({viewport:{width:390,height:844}});
  context.setDefaultTimeout(5500);
  const p=await context.newPage(), requests=[],errors=[];
  p.on("pageerror",e=>errors.push(e.message));
  await p.route("**/api/tutor",async route=>{
    const req=route.request();
    if(req.method()!=="POST") return route.continue();
    requests.push(req.postDataJSON());
    await route.fulfill({json:{local:false,reply:"模拟私教回复"+requests.length}});
  });
  const btn=(name,root=p)=>root.getByRole("button",{name,exact:true});
  const input=name=>p.getByRole("textbox",{name,exact:true});
  const modal=p.getByRole("dialog");
  const kinds={"给点提示":"hint","直接讲解":"explain","核对我的理解":"check","发送":"auto"};
  async function send(mode,name,box,message=""){
    const root=mode==="reply"?p:modal, n=requests.length+1;
    if(message) await input(box).fill(message);
    const b=btn(name,root);
    const rect=await b.boundingBox();
    if(!rect||rect.x<0||rect.x+rect.width>390) throw Error("Offscreen control "+name);
    await b.click();
    await root.getByText("模拟私教回复"+n,{exact:true}).waitFor();
    const latest=requests.at(-1);
    if(requests.length!==n||latest.mode!==mode||latest.help!==kinds[name]||
       latest.message!==(message||name)||await input(box).inputValue()) throw Error("Incorrect turn "+n);
  }
  try{
    await p.goto(origin+"/#03.06");
    await p.getByRole("button",{name:/DeepSeek 探究/}).click();
    await send("reply","给点提示","我的回答或问题","我不明白");
    await send("reply","发送","我的回答或问题","为什么？");
    await send("reply","核对我的理解","我的回答或问题","按客户汇总。");
    await btn("预测实验").click();
    await input("B 组预测值").fill("51");
    await btn("运行 B 验证").click();
    await btn("直接讲解",modal).waitFor();
    await send("prediction","直接讲解","我的解释或追问");
    await send("prediction","核对我的理解","我的解释或追问","我看的是金额。");
    await btn("换一组",modal).click();
    await input("B 组预测值").fill("106");
    await btn("运行 B 验证").click();
    await btn("给点提示",modal).waitFor();
    await send("prediction","给点提示","我的解释或追问");
    if(requests.at(-1).history.length) throw Error("Stale prediction history");
    await btn("关闭").click();
    await p.goto(origin+"/#04.08");
    if(await p.getByRole("button",{name:/返回原题/}).isVisible()) await p.getByRole("button",{name:/返回原题/}).click();
    const sql="SELECT c.customer_id,c.name FROM customers c LEFT JOIN orders o USING(customer_id) GROUP BY c.customer_id HAVING COUNT(o.amount)=0 ORDER BY c.customer_id";
    await input("SQL 编辑器").fill(sql);
    await btn("深度验证").click();
    await btn("进入反例实验").click();
    if(!await btn("给点提示",modal).isDisabled()) throw Error("No evidence yet");
    await input("反例 SQL").fill(sql.replace("o.amount","*"));
    await btn("运行反例").click();
    await btn("复测全部").click();
    await modal.getByText("查看复测失败的小样本").click();
    await modal.locator(".case-chat table").getByText("王宁").waitFor();
    await send("case","直接讲解","反例提问","为何全部复测失败？");
    if(requests.at(-1).full.sample.orders[0][0]!==101) throw Error("Missing full evidence");
    await input("反例 SQL").fill(sql.replace("o.amount","o.id"));
    if(!await btn("核对我的理解",modal).isDisabled()) throw Error("Stale result");
    await btn("运行反例").click();
    await send("case","核对我的理解","反例提问","改成按订单编号判断。");
    if(requests.at(-1).full) throw Error("Old full evidence");
    await btn("返回原实验").click();
    if(await input("SQL 编辑器").inputValue()!==sql || errors.length) throw Error("Draft or script error "+errors.join());
    return "PASS · 3 surfaces, "+requests.length+" turns, 390px, one-turn buttons, evidence, reset, unchanged draft";
  }finally{
    await context.close();
  }
}
