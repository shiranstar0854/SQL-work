"""Stateless reviews. Only server-owned tasks and fixtures are executable."""
import re
import time
from random import Random

from challenges import explore, rule
from checks import difference
from counterexamples import mutations
from engine import TOPICS, TABLES, execute, statements
from lesson_cases import samples


# A focus describes a condition worth testing, never a diagnosis of the student.
CHAPTER = ["columns","boundary","group","match","missing","sequence","constraint",
           "write","transaction","index","view","boundary"]
SPECIAL = {
    "01.02":"alias","01.03":"boundary","01.04":"boundary","01.05":"boundary",
    "01.06":"pattern","01.07":"null","01.08":"columns","01.09":"order","01.10":"order",
    "02.01":"ratio","02.02":"columns","02.03":"date","02.04":"order","02.06":"null",
    "03.01":"count","03.02":"sum","03.05":"ratio","04.02":"count",
    "04.05":"match","04.07":"sum","04.08":"missing","05.03":"group",
    "05.04":"match","05.05":"group","05.06":"hierarchy","06.02":"order","06.06":"date",
    "11.03":"trigger",
    "12.01":"match","12.02":"ratio","12.03":"sum","12.04":"date"
}
# Name, check for understanding, defensible explanation, distractors.
CONCEPTS = {
    "pattern":("LIKE 与前缀匹配","哪对名称最能区分“以城开头”和“包含城”？",
               "城北与北城","城东与城西","北城与南城"),
    "hierarchy":("递归与层级深度","同一上级的两个直属下级，编号不同，深度有什么关系？",
                 "深度相同，都比上级多一层","按编号依次递增","都与上级同层"),
    "trigger":("触发器与新旧值","同一订单从待付改为已付，再改为取消，第二次更新的 OLD.status 是什么？",
               "已付，本次更新前的值","待付，最初的值","取消，本次更新后的值"),
    "columns":("投影与重复行","两行只在未选的编号上不同。只选名称时会怎样？",
               "仍有两行，选列本身不会合并记录","只剩一行，因为显示值相同","由编号是否连续决定"),
    "alias":("输出列与别名","给报表列起别名会改变什么？",
             "改变本次结果表头，原字段仍可用","会永久改名","会更新该列的值"),
    "order":("并列与排序","主排序值相同时，怎样保证两次取到相同的前三行？",
             "用唯一编号补足排序条件","依赖插入顺序","只限制行数"),
    "boundary":("筛选边界","标准写着“至少 500”。哪组样本最能检查等号是否遗漏？",
                "499、500、501，能观察临界值归属","仅 499 和 501，分居两边即可","仅三个高于 500 的值"),
    "ratio":("除法与精度","SQLite 中 1 / 2 得到 0 的原因是什么？",
             "两个操作数都是整数，除法先丢掉了小数部分","结果列没有别名","整数除法会四舍五入"),
    "date":("日期范围","为什么只取月份可能把其他记录也算进去？",
            "不同年份可以有相同月份","月份一定从零开始","同一天只能出现一次"),
    "null":("空值判断","金额为 NULL 时，金额等于零这个判断的结果是什么？",
            "未知，缺失不等于零","为真，缺失自动补零","为假，因为缺失是负数"),
    "count":("计数对象","一组有三行，其中两行金额为空。COUNT(金额) 为多少？",
             "1，只统计非空金额","3，每行都有位置","0，存在空值就跳过整组"),
    "sum":("同额明细与合计","两张不同单据各付 80。按真实支出汇总时如何处理？",
           "两笔各计一次，金额相同并不代表同一单据","只计一笔，因为金额相同","取平均值作为总额"),
    "group":("分组粒度","同一人跨年有两笔记录，要求每人一行。多按年份分组会怎样？",
             "会把这个人拆成两组","仍然一组，因为人没变","早一年的记录自动消失"),
    "match":("关联与行数","左表一行在右表匹配两行，普通左连接产生多少行？",
             "两行，每个匹配各占一行","一行，左表只出现一次","三行，还要保留一条空匹配"),
    "missing":("关联缺失与空值","右表已匹配一行，但金额为空。怎样判断它是否存在？",
               "检查右表必定非空的记录编号","按金额是否为空判断","按金额合计是否为零判断"),
    "sequence":("分区与行序","同组同一天有多笔业务，逐笔编号还需要什么？",
                "稳定的次序，例如日期之后再按唯一编号","仅分区就能保证顺序","给每笔相同序号"),
    "constraint":("表结构与约束","成功写入一条合法记录能说明约束有效吗？",
                  "还应分别尝试违规记录和合法边界","可以，能写就说明约束正确","查询到这一行就足够"),
    "write":("写入范围","两条记录金额相同，只更正其中一笔。如何复核？",
             "按编号核对目标和未改动的另一笔","只核对目标的新值","只比较操作前后总行数"),
    "transaction":("事务边界","自动提交模式下，写入之后才开启事务再回滚，早先写入会怎样？",
                   "保留，写入不在此次事务内","撤销，回滚作用于整个连接","取决于后面有没有查询"),
    "index":("索引与访问方式","查询结果相同，如何判断用了哪个索引？",
             "核对查询计划中实际访问路径","比较返回行数","只要建了索引就一定使用"),
    "view":("视图与源数据","为什么创建视图后还要再次改变源数据？",
            "检查对象能否响应新的变化","查询一次会删除对象","第一次结果总会被缓存")
}


def classify(key, label=""):
    if key=="03.06" and "同额" in label:
        return "sum"
    if key=="03.03" and "并列余额" in label:
        return "sum"
    return SPECIAL.get(key,CHAPTER[int(key[:2])-1])


def legacy(path):
    """Read topic and date only from the local tutor log. Never send the narrative."""
    if not path.is_file():
        return []
    found = []
    for line in path.read_text(encoding="utf-8-sig",errors="replace").splitlines():
        m = re.match(r"\|\s*(\d{4}-\d\d-\d\d)\s*·\s*(\d\d\.\d\d)\s*\|",line)
        if m and m[2] in TOPICS:
            found.append(dict(date=m[1],key=m[2],resolved="复核通过" in line.split("|")[-2]))
    return found


# Reuse the validated operation probes in a different business setting.
PARTNERS = {
    "07.01":"07.02","07.02":"07.01","07.03":"07.01","07.04":"07.01","07.05":"07.02",
    "08.01":"08.04","08.02":"08.04","08.03":"08.04","08.04":"08.02","08.05":"08.04",
    "09.01":"09.02","09.02":"09.01","09.03":"09.02","09.04":"09.02",
    "10.01":"10.03","10.02":"10.03","10.03":"10.02","10.04":"10.03","10.05":"10.03",
    "11.01":"11.02","11.02":"11.01","11.04":"11.01"
}


def transfer(focus, turn, origin):
    """Generate a visible case and a separate control using existing table schemas."""
    x = 31 + turn % 173
    a,b = ("松竹","云杉")
    invoices = {"invoices":[[a,x],[a,x],[b,x+1],[a,x+2]]}
    customers = {"customers":[[1,a,"宁波","东",x],[2,b,"宁波","西",x],[3,a,"青岛","东",x+1]]}
    orders = {"orders":[[21,1,x,"已付","2025-12-25"],[12,1,x,"已付","2026-12-25"],
                        [18,2,None,None,"2026-12-27"],[13,1,x+1,"待付","2026-12-25"]]}
    ledger = {"ledger":[["A","借",x],["B","借",x+2],["A","借",x],["A","贷",x]]}
    bank = {"bank":[[1,x],[2,x],[3,x+1],[4,x+1]],"books":[[2,None],[3,x],[5,x+2]]}
    def task(sample,goal,ref):
        return sample,goal,ref
    if focus=="pattern":
        return task({"invoices":[["海",x],["海丰",x+1],["远海",x],["海丰物流",x]]},
                    "列出供应商名以「海」开头的每张发票的 vendor、amount，按名称、金额升序。",
                    "SELECT vendor,amount FROM invoices WHERE vendor LIKE '海%' ORDER BY vendor,amount")
    if focus=="hierarchy":
        return task({"staff":[[x,"总部",None],[x+2,"研发",x],[x+1,"销售",x],[x+3,"售后",x+1]]},
                    "staff 表表示部门树。找出所有部门的编号和深度，根为 0，按深度、编号升序。",
                    "WITH RECURSIVE tree(id,d) AS (SELECT id,0 FROM staff WHERE parent_id IS NULL "
                    "UNION ALL SELECT s.id,t.d+1 FROM staff s JOIN tree t ON s.parent_id=t.id) "
                    "SELECT id,d FROM tree ORDER BY d,id")
    if focus=="trigger":
        return task(bank,"建立 audit(id,previous,current) 和金额更新触发器，记录每笔银行流水的编号、旧金额、新金额。"
                    "只给编号 1 的流水增加 5，最后按上述列顺序查询 audit。系统会另改一笔验证。",
                    "CREATE TABLE audit(id,previous,current);"
                    "CREATE TRIGGER log AFTER UPDATE OF amount ON bank BEGIN "
                    "INSERT INTO audit VALUES(NEW.id,OLD.amount,NEW.amount); END;"
                    "UPDATE bank SET amount=amount+5 WHERE id=1; SELECT id,previous,current FROM audit")
    if focus=="columns":
        if "invoices" in origin:
            return task(customers,"按客户号升序列出每位客户的城市。","SELECT city FROM customers ORDER BY customer_id")
        return task(invoices,"每张发票一行，只输出供应商，按名称升序。","SELECT vendor FROM invoices ORDER BY vendor")
    if focus=="alias" and "customers" in origin:
        return task(invoices,"按金额、供应商升序列出 amount、vendor，表头为「票额」「企业」。",
                    "SELECT amount AS 票额,vendor AS 企业 FROM invoices ORDER BY amount,vendor")
    if focus=="alias":
        return task(customers,"按客户号升序输出 name、balance，表头为「户名」「存款」。",
                    "SELECT name AS 户名,balance AS 存款 FROM customers ORDER BY customer_id")
    if focus=="order" and "bank" in origin:
        return task({"orders":list(reversed(orders["orders"]))},"按金额降序、同额编号升序列出平台订单 id、amount，取前三条。",
                    "SELECT id,amount FROM orders ORDER BY amount DESC,id LIMIT 3")
    if focus=="order":
        return task({"bank":list(reversed(bank["bank"]))},"按金额降序、同额编号升序列出银行流水 id、amount，取前三条。",
                    "SELECT id,amount FROM bank ORDER BY amount DESC,id LIMIT 3")
    if focus=="boundary":
        return task({"books":[[1,x-1],[2,x],[3,x+1],[4,None]]},f"列出金额至少 {x} 的总账编号，按编号升序。",
                    f"SELECT id FROM books WHERE amount>={x} ORDER BY id")
    if focus=="ratio":
        return task({"bank":bank["bank"]},"每笔银行流水按金额的三分之一分摊。按 id 升序列出 id 和分摊值，保留两位小数。",
                    "SELECT id,round(amount/3.0,2) FROM bank ORDER BY id")
    if focus=="date":
        if "events" in origin:
            return task(orders,"列出 2026 年 12 月订单号，按编号升序。",
                        "SELECT id FROM orders WHERE day LIKE '2026-12-%' ORDER BY id")
        return task({"events":[[x,"登录","2025-12-21"],[x+1,"登录","2026-12-31"],[x,"登录","2027-01-01"]]},
                    "列出 2026 年 12 月的登录用户编号，去重并升序。",
                    "SELECT DISTINCT user_id FROM events WHERE action='登录' AND day LIKE '2026-12-%' ORDER BY user_id")
    if focus=="null":
        return task({"books":[[1,0],[2,None],[3,x]]},"找出没有登记金额的总账编号，按编号升序。",
                    "SELECT id FROM books WHERE amount IS NULL ORDER BY id")
    if focus=="count":
        return task({"invoices":[[a,x],[a,None],[b,None],[a,x]]},"按供应商升序列出供应商、发票张数和有金额的张数。",
                    "SELECT vendor,count(*),count(amount) FROM invoices GROUP BY vendor ORDER BY vendor")
    if focus=="sum" and "ledger" not in origin:
        return task(ledger,"按凭证号升序输出有借方的凭证号及借方金额合计，每笔分录各算一次。",
                    "SELECT voucher,sum(amount) FROM ledger WHERE side='借' GROUP BY voucher ORDER BY voucher")
    if focus in ("sum","group"):
        if "orders" not in origin:
            return task(orders,"每位有已付订单的客户一行，按客户号升序输出客户号、已付总额。",
                        "SELECT customer_id,sum(amount) FROM orders WHERE status='已付' GROUP BY customer_id ORDER BY customer_id")
        return task({"events":[[x,"登录","2025-12-25"],[x,"登录","2026-12-25"],[x,"下单","2026-12-25"],[x+1,"登录","2026-12-26"]]},
                    "每位登录过的用户一行，按用户号升序列出用户号和登录次数。",
                    "SELECT user_id,count(*) FROM events WHERE action='登录' GROUP BY user_id ORDER BY user_id")
    if focus in ("match","missing"):
        if "bank" in origin:
            sample = {**customers,**orders}
            if focus=="missing":
                return task(sample,"找出没有任何订单的客户编号，按编号升序。",
                            "SELECT customer_id FROM customers c WHERE NOT EXISTS(SELECT 1 FROM orders o WHERE o.customer_id=c.customer_id) ORDER BY 1")
            return task(sample,"按客户编号升序列出每位客户编号及订单数，保留没有订单的客户。",
                        "SELECT c.customer_id,count(o.id) FROM customers c LEFT JOIN orders o USING(customer_id) GROUP BY c.customer_id ORDER BY 1")
        if focus=="missing":
            return task(bank,"按编号核对银行与总账，只列银行有、总账没有的 id，按升序排列。",
                        "SELECT id FROM bank EXCEPT SELECT id FROM books ORDER BY id")
        return task(bank,"列出每笔银行流水 id、对应的总账金额，未匹配时保留银行流水，按 id 升序。",
                    "SELECT b.id,t.amount FROM bank b LEFT JOIN books t USING(id) ORDER BY b.id")
    if focus=="sequence":
        return task(customers,"各城市内按余额降序、同额按客户号升序逐行编号。按客户号升序输出客户号和组内序号。",
                    "SELECT customer_id,row_number() OVER(PARTITION BY city ORDER BY balance DESC,customer_id) FROM customers ORDER BY customer_id")
    raise ValueError("此方向暂无迁移任务。")


def record(key, result):
    # Only a completed, reproducible discrepancy counts. Timeouts and free runs do not.
    if not result.get("checks") or result.get("passed") is not False:
        return
    if result.get("verdict") in ("incomplete","error"):
        return
    if any(not c.get("passed") and "第 " in c.get("feedback","") and "条语句 ·" in c["feedback"]
           for c in result["checks"]):
        return
    label = result.get("witness",{}).get("label","")
    mismatch = result.get("mismatch","").split("/")[-1]
    if key not in PARTNERS and key!="11.03":
        failed = next((c for c in result["checks"] if not c.get("passed")), {})
        feedback = failed.get("feedback",result.get("feedback",""))
        if mismatch=="order":
            return "order"
        if mismatch=="columns" and "列「" in feedback:
            return "alias"
        if mismatch=="values" and key in ("03.03","03.06") and re.search("「(?:paid_total|total)」有偏差",feedback):
            return "sum"
    return classify(key,label)


def catalog():
    topics = {key:dict(focus=classify(key),name=CONCEPTS[classify(key)][0]) for key in TOPICS}
    for key in ("01.06","05.06","11.03"):
        topics[key]["previousFocus"] = CHAPTER[int(key[:2])-1]
    return topics


def control(data,turn):
    """Vary membership as well as amounts so constants can't pass by matching visible IDs."""
    changed = {name:[r.copy() for r in rows] for name,rows in data.items()}
    n = 400+turn
    for name,rows in changed.items():
        if name=="invoices":
            rows.append(["海风",n])
        elif name=="staff":
            rows.extend([[n,"客服",rows[-1][0]],[n+1,"专员",n]])
        elif name=="ledger":
            rows.extend([["B","借",n],["C","贷",n],["A","借",n+1]])
        elif name=="customers":
            rows.append([n,"周平","青岛","南",n])
        elif name=="orders":
            # Preserve an unmatched customer alongside a NULL join key. Include both
            # equal and unequal payments in one group and both sides of December.
            rows.extend([[n,3,n,"已付","2027-01-01"],[n+1,3,n,"已付","2026-12-01"],
                         [n+2,1,n+1,"已付","2026-11-30"],[n+3,None,n,"待付","2026-12-31"]])
        elif name=="bank":
            rows.append([n,n])
        elif name=="books":
            rows.extend([[1 if "bank" in data else n,n+1],[n+1,None]])
        elif name=="events":
            rows.extend([[n,"登录","2026-12-01"],[n,"登录","2026-12-01"],[n+1,"下单","2026-12-11"],
                         [n+2,"登录","2026-11-30"],[n+3,"登录","2027-01-01"]])
    return changed


def check_transfer(focus,turn,origin,sql):
    sample,goal,reference = transfer(focus,turn,origin)
    if sql is None:
        return dict(goal=goal,sample=sample)
    trigger = focus=="trigger"
    if not isinstance(sql,str) or len(sql)>6000 or (not trigger and len(list(statements(sql)))!=1):
        raise ValueError("请独立提交一条查询。")
    until = time.monotonic()+2.5
    task = dict(key="transfer-trigger" if trigger else "transfer",tables=list(sample),practice=False)
    other,_,_ = transfer(focus,turn if focus=="boundary" else turn+7,origin)
    cases = [sample,control(other,turn)]
    for i,data in enumerate(cases):
        inspection = {} if trigger else None
        actual = execute(task,sql,data,until=until,inspection=inspection)[0][-1]
        expected = execute(task,reference,data,until=until)[0][-1]
        if i==0:
            visible = actual
        hint = difference(actual,expected,headers=focus=="alias")
        if trigger and not hint:
            hint = inspection["issue"]
        if hint:
            return dict(passed=False,feedback=("补充样本 · " if i else "当前样本 · ")+hint,
                        results=[actual],sample=data)
    return dict(passed=True,feedback="当前样本与补充样本均通过。",results=[visible])


def retry_sample(key,focus,turn):
    """Choose a fresh exercise fixture, never the learner's edited tables."""
    base = {t:TABLES[t]["rows"] for t in TOPICS[key]["tables"]}
    if key in PARTNERS or key=="11.03":
        return base
    n = 200+turn%97
    if key=="03.06":
        dates = ["2026-06-18","2026-06-18" if focus=="sum" else "2027-06-18"]
        return {"orders":base["orders"]+[[109,4,n,"已付",dates[0]],
                                        [110,4,n if focus=="sum" else n+1,"已付",dates[1]]]}
    if key=="04.08":
        return {**base,"orders":base["orders"]+[[109,6,None,"待付","2026-12-18"],
                                                [110,None,n,"已付","2026-12-18"]]}
    if key=="03.03":
        return {"customers":base["customers"]+[[7,"方林","宁波","东门",n],
                                               [8,"方华","宁波","东门" if focus=="sum" else "西门",n]]}
    cases = list((mutations if TOPICS[key]["practice"] else samples)(key,base))
    return cases[turn%len(cases)][1] if cases else base


def review(body):
    key,code = body["key"],body["challenge"]
    step,focus,turn = body["review"],body["focus"],body["turn"]
    goal,_ = rule(key,code)
    if type(turn) is not int or not 0<=turn<=100000 or step not in ("retry","explain","transfer"):
        raise ValueError("请从错题本重新开始。")
    allowed = {classify(key)}
    if key not in PARTNERS and key!="11.03":
        allowed.update(("order","alias"))
    if key in ("03.06","03.03"):
        allowed.add("sum")
    if focus not in allowed:
        raise ValueError("复习方向与题目不匹配。")
    if step=="explain":
        _,question,*choices = CONCEPTS[focus]
        order = [0,1,2]
        Random(turn+int(key.replace(".",""))).shuffle(order)
        if "choice" not in body:
            return dict(question=question,choices=[choices[i] for i in order])
        choice = body["choice"]
        if type(choice) is not int or choice not in range(3):
            raise ValueError("请选择一项。")
        return dict(passed=order[choice]==0)
    sql = body.get("sql")
    try:
        if step=="transfer":
            if key not in PARTNERS:
                return check_transfer(focus,turn,TOPICS[key]["tables"],sql)
            key = PARTNERS[key]
            code = key+"/base"
            goal,_ = rule(key,code)
        sample = retry_sample(key,focus,turn)
        if sql is None:
            return dict(goal=goal,sample=sample)
        result = explore(key,sql,sample,code,deep=True)
        if result.get("verdict")=="incomplete" or result.get("passed") is None:
            raise ValueError("本轮未完成核对，请检查查询后重试。")
        return {k:result[k] for k in ("feedback","passed","results")}
    except TimeoutError:
        raise ValueError("已达到计算上限，请简化查询后重试。") from None
