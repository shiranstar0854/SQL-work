// Run with playwright-cli on a local lab. SQLite is real, tutor replies are simulated.
async page=>{
  const origin=page.url().split("/").slice(0,3).join("/");
  if(!/^http:\/\/127\.0\.0\.1:\d+$/.test(origin)) throw Error("Use a local lab");
  const context=await page.context().browser().newContext();
  context.setDefaultTimeout(5000);
  const p=await context.newPage(), requests=[], errors=[];
  const sql=p.locator("#sql"), toggle=p.locator("#tutorToggle");
  p.on("pageerror",e=>errors.push(e.message));
  let hold=false, release;
  await p.route("**/api/tutor",async route=>{
    if(route.request().method()!=="POST") return route.continue();
    requests.push(route.request().postDataJSON());
    if(hold) await new Promise(resolve=>{release=resolve;});
    await route.fulfill({json:{reply:"模拟回复"+requests.length,local:false}});
  });
  async function ask(){
    const n=requests.length+1;
    await p.locator("#reply").fill("逐行解释一下");
    await p.locator("#sendReply").click();
    if(!hold) await p.getByText("模拟回复"+n,{exact:true}).waitFor();
    return requests.at(-1);
  }
  async function run(){
    await p.locator("#run").click();
    await p.locator("#sql:not([readonly])").waitFor();
  }
  try{
    await p.goto(origin+"/#03.04");
    await toggle.waitFor();
    const draft=(await sql.inputValue()).replace(">= 2","> 2");
    await sql.fill(draft);
    await run();
    await toggle.click();
    let turn=await ask();
    if(turn.sql!==draft||turn.key!=="03.04"||JSON.parse(turn.result).lastResults[0].count!==1)
      throw Error("Lost original query or execution");
    await p.locator("#edit").click();
    await p.getByRole("textbox",{name:"customer_id",exact:true}).first().fill("7");
    await p.getByRole("button",{name:"应用数据"}).click();
    turn=await ask();
    if(turn.result||turn.previousRun||!turn.dataChanged||turn.changes.orders[0][1]!==7) throw Error("Old data evidence");
    await run();
    turn=await ask();
    if(JSON.parse(turn.result).lastResults[0].count!==0) throw Error("Expected empty result");
    if(turn.previousRun?.sameData!==false||turn.previousRun.sql!==draft||
       JSON.parse(turn.previousRun.result).lastResults[0].count!==1) throw Error("Missing earlier preview");
    await sql.fill("SELEC * FROM orders");
    await run();
    if(!/syntax error/i.test((await ask()).result)) throw Error("Missing syntax error");
    await sql.fill(draft);
    if((await ask()).result) throw Error("Old error survived edit");
    hold=true;
    const sent=p.waitForRequest(req=>req.url().endsWith("/api/tutor"));
    await ask();
    await sent;
    await sql.fill(draft+" ");
    await sql.fill(draft);
    release();
    await p.getByText("编辑器或运行状态已变化，请重新发送。").waitFor();
    if(await p.getByText("模拟回复6",{exact:true}).count()) throw Error("Stale reply");
    hold=false;
    await toggle.click();
    if(await sql.inputValue()!==draft) throw Error("Original draft modified");
    await p.locator("#edit").click();
    if(await p.getByRole("textbox",{name:"customer_id",exact:true}).first().inputValue()!=="1")
      throw Error("Experiment modified the original data");
    await p.getByRole("button",{name:"关闭",exact:true}).click();
    await toggle.click();
    await p.locator("#next").click();
    turn=await ask();
    if(turn.key!=="03.05"||turn.history.length||turn.result||turn.previousRun||!turn.sql.includes("CASE WHEN"))
      throw Error("Cross-topic state");
    await p.locator("#next").click();
    turn=await ask();
    if(turn.key!=="03.06"||turn.sql||turn.history.length||turn.result||errors.length)
      throw Error("Practice context or script error "+errors.join());
    return "PASS · 8 turns, real SQLite, data edits, syntax error, stale reply, isolated originals, topic switch";
  }finally{
    release?.();
    await context.close();
  }
}
