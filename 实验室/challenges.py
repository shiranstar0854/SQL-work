"""Checked output requirements. Only local course SQL and reviewed variants are executable."""
import re
import secrets
import sqlite3
import time

from checks import difference
from engine import TABLES, TOPICS, execute, run
import counterexamples as examples
from lesson_cases import samples

# These describe the required result shape of the lesson's existing starter.
# DeepSeek asks the open-ended business question using the current data.
GOALS = {
    "01.01":"列出所有客户的编号和姓名。",
    "01.02":"依次输出三张 vendor、amount 清单。第二张表头用「供应商」「采购金额」，其余用原名。",
    "01.03":"列出余额至少 12800 的客户编号、姓名、余额。",
    "01.04":"列出杭州或南京且余额超过一万的客户姓名、城市、余额。",
    "01.05":"取客户 1、2 金额在 100 至 900（含）之间的订单，列出订单号、客户号、金额。",
    "01.06":"列出网点名以「城」开头的客户姓名和网点。",
    "01.07":"分别用等号及空值判断筛选状态为 NULL 的订单，依次输出两组全列结果。",
    "01.08":"先列出每条客户记录的城市，再输出不重复的城市。",
    "01.09":"余额降序、同额客户号升序，取前三位的编号、姓名、余额。",
    "02.01":"按每千元提取 3 元，依次列出 vendor、amount、金额乘 3 后除以 1000 和 1000.0 的值。",
    "02.02":"输出客户标签「编号 · 姓名」及姓名的第一个字。",
    "02.03":"列出 2026 年 12 月订单的编号、日期、当月首日。",
    "02.04":"按金额先作文本、再作数值升序，分别列出订单号和金额。同额按编号升序。",
    "02.05":"列出姓名、余额、分层。至少两万记「两万及以上」，否则至少 12800 记「达标」，其余「其他」。",
    "02.06":"列出订单号、原始状态和展示状态，缺失时展示「待核查」。",
    "03.01":"返回一行，依次统计总订单数、状态非空数、不同的非空状态数。",
    "03.02":"只统计已付订单，依次输出总额、平均金额、最小和最大金额。",
    "03.03":"按城市汇总，列出城市、客户记录数和余额总额。",
    "03.04":"列出至少有两笔订单的客户号和订单数。",
    "03.05":"以全部订单为分母，计算已付订单的百分比，四舍五入到两位小数。",
    "04.01":"按客户号配对客户和订单，仅列出匹配的姓名、订单号、金额。",
    "04.02":"每位客户一行，列出客户号、姓名和实际订单数，保留未下单客户。",
    "04.03":"列出全部客户号和匹配的已付订单号，没有匹配时保留客户。",
    "04.04":"按编号完整对账，依次列出银行编号、总账编号、银行金额、总账金额。",
    "04.05":"列出每一对供应商和客户编号组合，保留明细。",
    "04.06":"列出所有员工姓名和直属领导姓名，保留无上级者。",
    "04.07":"分别输出客户原始余额合计和左连接全部订单后的余额合计。",
    "05.01":"合并 bank 与 books 编号，先保留重复再去重，输出两组结果。",
    "05.02":"先列出两边都有的编号，再列出仅 bank 有的编号。",
    "05.03":"依次列出高于平台平均金额和高于各自客户平均金额的订单，保留全部列。",
    "05.04":"用两种方法分别列出有已付订单的客户姓名，每个客户保留一条。",
    "05.05":"用两种方法分别求下过单的客户各自订单总额的平均值。",
    "05.06":"从组织根节点开始，列出编号、名称、深度，根深度为 0，按深度、编号升序。",
    "06.01":"按客户号和订单号升序，列出订单号、客户号、金额和该客户订单总额。",
    "06.02":"按余额降序，列出姓名、余额、逐行序号、跳号排名、连续排名。",
    "06.03":"按客户分区、日期和编号升序，列出客户号、日期、金额、上笔和下笔金额。",
    "06.04":"按日期、编号升序累计全平台订单，输出日期、金额、累计金额。",
    "06.05":"按日期、编号升序，列出订单号、金额、当前行止的末笔金额和全周期末笔金额。",
    "06.06":"按用户找连续登录区间，输出用户号、开始日、结束日、天数，同日只算一次。",
    "07.01":"建立 accounts，account_no 唯一，customer_id 引用有效客户。给客户 1 登记 A001、A002，列出账号和客户号。",
    "07.02":"建立 claims，code 唯一、vendor 非空、amount 非负且默认 0。登记 F01、远山，省略金额，列出单号、供应商、金额。",
    "07.03":"建立 lines，order_id 引用订单，与 line_no 联合唯一。为 101 登记两行，行号 1、2，amount 为 60、40，依次列出这三列。",
    "07.04":"先查询 vendor、amount，再将 vendor 重命名为 supplier 并查询两列，使用实际表头。",
    "08.01":"为远山纸业、启辰运输分别补录 960、2800，列出全部供应商、金额。",
    "08.02":"把待付订单改为已付，分别列出更新前和更新后的订单号、状态。",
    "08.03":"先列出取消订单，再清除这些订单并列出剩余订单。两次都输出全部列。",
    "08.04":"向 books 登记编号 1、金额 120，存在时覆盖金额，列出全部编号和金额。",
    "09.01":"在事务中给客户 1 扣减 100，分别查询撤销前和撤销后的余额。",
    "09.02":"向 books 依次登记 (8,200)、(9,300)，用保存点撤销后一笔，提交后列出编号、金额。",
    "09.03":"给客户 2 增加 100，在开启事务前、更新后和提交后各查询一次该客户余额。",
    "10.01":"查询金额为 500 的整行订单，对照 amount 单列索引创建前后的两份查询计划。",
    "10.02":"建立按客户号、日期排列的联合索引。依次看仅查 2026-12-02 和再限定客户 1 的整行订单计划。",
    "10.03":"建立城市、姓名联合索引。依次看杭州客户只取姓名和取整行的查询计划。",
    "10.04":"为订单日期建索引，先用月份函数再用日期范围查 2026 年 12 月订单号，输出两份计划。",
    "11.01":"建立已付订单视图，先查订单号和金额，把 101 改成取消后再查一次。",
    "11.02":"先通过视图列出姓名首字加「＊」和城市，再列出原表姓名与城市。",
    "11.03":"用状态更新触发器写入 audit 表的 order_id、previous、current。将 103 改为已付，列出订单号、旧状态、新状态。",
    "12.01":"按编号全量对账，列出编号、银行金额、总账金额和类别（银行缺失、总账缺失、金额不符、一致）。",
    "12.02":"列出部门、预算、支出、执行率百分数（保留一位小数，零预算留空），按执行率降序。",
    "12.03":"逐张凭证列出编号和借方减贷方的净额。",
    "12.04":"按首次登录日分组，输出首登日期、首登人数和次日再次登录人数。",
}

# Additional tasks use server-owned queries, never SQL supplied by a model.
OPTIONS = {
    "01.01":("列出每位客户的编号、所在城市和网点。","SELECT customer_id,city,branch FROM customers"),
    "01.02":("为对账单输出「采购金额」「供应商」两列，按此顺序使用中文表头。",
             "SELECT amount AS 采购金额,vendor AS 供应商 FROM invoices"),
    "01.03":("列出余额严格超过 12800 的客户号和余额。","SELECT customer_id,balance FROM customers WHERE balance>12800"),
    "01.08":("列出不重复的城市、网点组合，按城市、网点升序。",
             "SELECT DISTINCT city,branch FROM customers ORDER BY city,branch"),
    "02.01":("每千元提取 3 元。按供应商、金额升序列出 vendor、金额乘 3 后除以 1000.0 和 1000 的值。",
             "SELECT vendor,amount*3/1000.0,amount*3/1000 FROM invoices ORDER BY vendor,amount"),
    "03.03":("按网点汇总，列出网点、客户记录数和余额总额。",
             "SELECT branch,COUNT(*),SUM(balance) FROM customers GROUP BY branch"),
    "04.02":("保留每位客户，列出客户号、左连接后的行数、实际订单数。",
             "SELECT c.customer_id,COUNT(*),COUNT(o.id) FROM customers c LEFT JOIN orders o ON c.customer_id=o.customer_id GROUP BY c.customer_id"),
    "05.02":("列出仅 books 存在的流水编号。","SELECT id FROM books EXCEPT SELECT id FROM bank"),
    "06.02":("余额降序、同额按编号升序展示客户号、余额、跳号排名和连续排名，同额同名次。",
             "SELECT customer_id,balance,RANK() OVER(ORDER BY balance DESC),DENSE_RANK() OVER(ORDER BY balance DESC) FROM customers ORDER BY balance DESC,customer_id"),
    "12.03":("仅列出借贷不平的凭证编号和借方减贷方的净额。",
             "SELECT voucher,SUM(CASE WHEN side='借' THEN amount ELSE -amount END) AS diff FROM ledger GROUP BY voucher HAVING diff<>0"),
}

ORDERED = {"01.09","02.04","05.06","06.01","06.02","12.02"}
HEADERS = {"01.02","07.04"}

# SQLite reports the operation and its first argument while preparing a statement.
# This is supplementary evidence, not a replacement for comparing the output.
OPERATIONS = {
    "07.01":[(sqlite3.SQLITE_CREATE_TABLE,"accounts"),(sqlite3.SQLITE_INSERT,"accounts")],
    "07.02":[(sqlite3.SQLITE_CREATE_TABLE,"claims"),(sqlite3.SQLITE_INSERT,"claims")],
    "07.03":[(sqlite3.SQLITE_CREATE_TABLE,"lines"),(sqlite3.SQLITE_INSERT,"lines")],
    "07.04":[(sqlite3.SQLITE_ALTER_TABLE,None)],
    "08.01":[(sqlite3.SQLITE_INSERT,"invoices")],
    "08.02":[(sqlite3.SQLITE_UPDATE,"orders")],
    "08.03":[(sqlite3.SQLITE_DELETE,"orders")],
    "08.04":[(sqlite3.SQLITE_INSERT,"books")],
    "09.01":[(sqlite3.SQLITE_TRANSACTION,"BEGIN"),(sqlite3.SQLITE_TRANSACTION,"ROLLBACK"),
             (sqlite3.SQLITE_UPDATE,"customers")],
    "09.02":[(sqlite3.SQLITE_SAVEPOINT,"ROLLBACK"),(sqlite3.SQLITE_TRANSACTION,"COMMIT")],
    "09.03":[(sqlite3.SQLITE_TRANSACTION,"BEGIN"),(sqlite3.SQLITE_TRANSACTION,"COMMIT"),
             (sqlite3.SQLITE_UPDATE,"customers")],
    "11.01":[(sqlite3.SQLITE_CREATE_VIEW,None),(sqlite3.SQLITE_UPDATE,"orders")],
    "11.02":[(sqlite3.SQLITE_CREATE_VIEW,None)],
    "11.03":[(sqlite3.SQLITE_CREATE_TRIGGER,None),(sqlite3.SQLITE_UPDATE,"orders")],
}


def rule(key, code):
    topic = TOPICS[key]
    if code==key+"/alt" and key in OPTIONS:
        return OPTIONS[key]
    if code!=key+"/base":
        raise ValueError("题目与本节不匹配，请重新出题。")
    if topic["practice"]:
        return topic["question"],topic["answer"]
    return GOALS[key],topic["sql"]


def prepare(key, changes, previous):
    codes = [key+"/base"]
    if key in OPTIONS:
        codes.append(key+"/alt")
    code = secrets.choice([c for c in codes if c!=previous] or codes)
    goal,sql = rule(key,code)
    try:
        results,_ = execute(TOPICS[key],sql,changes)
    except (ValueError,sqlite3.Error) as exc:
        raise ValueError("当前样本无法完成本节核对，请检查样本行数和关联编号后再试。") from exc
    if not any("rows" in r for r in results):
        raise ValueError("当前任务缺少可核对的输出。")
    return {"id":code,"goal":goal}


def plan_shape(result):
    # Query-plan node IDs and generated index names vary by SQLite version.
    shapes = []
    for row in result["rows"]:
        detail = str(row[-1])
        action = re.match(r"(SCAN|SEARCH) (\S+)",detail)
        if not action:
            continue
        shapes.append((*action.groups(),"COVERING" in detail,"INDEX" in detail))
    return shapes


def explore(key, sql, changes, code=None, *, deep=False, replay=False):
    topic = TOPICS[key]
    if code is None:
        return {"results":execute({**topic,"practice":False},sql,changes)[0]}
    _,reference = rule(key,code)
    if topic["practice"]:
        return run(key,sql,changes,deep=not replay,replay=replay)
    until = time.monotonic()+examples.DEEP_SECONDS
    def evaluate(data):
        return grade(topic,sql,data,code,reference,until,replay)
    output = {"results":[]}
    try:
        output = evaluate(changes)
        if deep and not replay and output.get("passed") is not None:
            item = dict(label="当前数据",passed=output["passed"],feedback=output["feedback"])
            output["checks"] = [item]
            failure = None if item["passed"] else (item,changes,output["mismatch"])
            base = {name:TABLES[name]["rows"] for name in topic["tables"]}
            examples.verify(output,key,sql,base,changes,evaluate,failure,until,samples=samples(key,base))
    except TimeoutError:
        output.update(passed=False,verdict="incomplete",feedback="已达到验证时间或计算上限，验证未完成。")
    return output


def grade(topic,sql,changes,code,reference,until,replay):
    key = topic["key"]
    actions = set()
    inspection = {}
    results = execute(topic,sql,changes,observed=actions,until=until,inspection=inspection)[0]
    actual = [r for r in results if "rows" in r]
    try:
        expected = [r for r in execute(topic,reference,changes,until=until)[0] if "rows" in r]
    except (ValueError,sqlite3.Error):
        return dict(results=results,passed=None,feedback="样本变动后无法核对这道题，请检查数据或换题。")
    evidence = {}
    if len(actual)!=len(expected):
        hint = f"需要 {len(expected)} 组查询结果，本次得到 {len(actual)} 组。"
    else:
        hint = ""
        for i,(a,b) in enumerate(zip(actual,expected),1):
            if key.startswith("10."):
                if a["columns"]!=b["columns"] or plan_shape(a)!=plan_shape(b):
                    hint = "请核对计划的访问对象、扫描方式与索引覆盖情况。"
            else:
                ordered = key in ORDERED or code in ("01.08/alt","02.01/alt")
                hint = difference(a,b,ordered=ordered,headers=key in HEADERS)
            if hint:
                if not key.startswith("10."):
                    if key not in HEADERS and len(a["columns"])==len(b["columns"]):
                        a = {**a,"columns":b["columns"]}
                    kind = examples.category(a,b)
                    evidence["mismatch"] = f"{i}/{kind}"
                    if replay:
                        evidence["difference"] = examples.first_difference(a,b)
                        evidence["difference"]["label"] = f"第 {i} 组 · "+evidence["difference"]["label"]
                hint = f"第 {i} 组 · "+hint
                break
    required = OPERATIONS.get(key,[])
    if key.startswith("10."):
        required = [(sqlite3.SQLITE_CREATE_INDEX,None)]
    for op,name in required:
        if not hint and not any(a==op and (not name or (arg or "").lower()==name.lower()) for a,arg in actions):
            hint = "输出相符，但缺少要求的数据库操作，请检查操作对象和执行步骤。"
    hint = hint or inspection["issue"]
    if hint and not evidence:
        evidence["mismatch"] = "operation" if required else "groups"
    if "timeline" in inspection:
        evidence["timeline"] = inspection["timeline"]
    scope = "计划特征" if key.startswith("10.") else "核对项"
    return dict(results=results,passed=not hint,
                feedback=hint or f"当前样本的{scope}符合要求。",**evidence)
