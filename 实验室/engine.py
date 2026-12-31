"""One disposable SQLite connection per run. Only the lesson's sample tables are loaded."""
import json
import sqlite3
import time
from pathlib import Path
from checks import difference, variants
import counterexamples as examples
import operation_checks

ROOT = Path(__file__).resolve().parents[1]
CHAPTERS = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "课程").glob("*.json"))]
TOPICS = {}
for chapter in CHAPTERS:
    for n, item in enumerate(chapter["topics"], 1):
        item["key"] = f"{chapter['id']}.{n:02d}"
        item["practice"] = "answer" in item
        TOPICS[item["key"]] = item


def sample(label, fields, rows):
    schema = fields.split(", ")
    return dict(label=label, schema=fields, fields=[x.split()[0] for x in schema],
                numeric=[x.split()[1] != "TEXT" for x in schema], rows=rows)


TABLES = {
    "customers": sample("银行客户", "customer_id INTEGER PRIMARY KEY, name TEXT, city TEXT, branch TEXT, balance INTEGER", [
        [1,"陈晨","杭州","城东支行",12800], [2,"王宁","杭州","滨江支行",6350],
        [3,"林悦","南京","湖滨支行",24600], [4,"陈晨","杭州","城东支行",12800],
        [5,"赵明","苏州","高新支行",8900], [6,"周雨","南京","湖滨支行",15200]]),
    "invoices": sample("采购发票", "vendor TEXT, amount INTEGER", [["华为",12000],["联想",8500]]),
    "orders": sample("平台订单", "id INTEGER PRIMARY KEY, customer_id INTEGER, amount INTEGER, status TEXT, day TEXT", [
        [101,1,100,"已付","2026-11-30"], [102,1,500,"已付","2026-12-02"],
        [103,2,900,"待付","2026-12-02"], [104,3,90,None,"2026-12-03"],
        [105,2,500,"已付","2026-12-08"], [106,1,320,"取消","2026-12-09"],
        [107,5,1400,"已付","2026-12-28"], [108,3,600,"已付","2027-01-01"]]),
    "staff": sample("组织名册", "id INTEGER PRIMARY KEY, name TEXT, parent_id INTEGER", [
        [1,"周岚",None],[2,"程天",1],[3,"方远",1],[4,"林杉",2],[5,"许宁",2],[6,"郭文",4]]),
    "bank": sample("银行流水", "id INTEGER PRIMARY KEY, amount INTEGER", [[1,120],[2,360],[3,80],[5,900]]),
    "books": sample("会计总账", "id INTEGER PRIMARY KEY, amount INTEGER", [[1,100],[2,360],[4,80],[5,900]]),
    "ledger": sample("凭证分录", "voucher TEXT, side TEXT, amount INTEGER", [
        ["A01","借",200],["A01","贷",200],["A02","借",90],["A02","贷",70],["A03","借",40],["A03","贷",60]]),
    "budgets": sample("部门预算", "dept TEXT, quota INTEGER, spent INTEGER", [
        ["采购部",20000,21500],["财务部",10000,8600],["运营部",8000,9500],["项目组",0,320],["办公室",6000,6000]]),
    "events": sample("用户事件", "user_id INTEGER, action TEXT, day TEXT", [
        [1,"登录","2026-12-01"],[1,"登录","2026-12-01"],[1,"登录","2026-12-02"],
        [1,"登录","2026-12-04"],[2,"登录","2026-12-01"],[2,"下单","2026-12-02"],
        [3,"登录","2026-12-02"],[3,"登录","2026-12-03"],[3,"登录","2026-12-04"]])
}


def statements(sql):
    start = 0
    for i, c in enumerate(sql):
        if c == ";" and sqlite3.complete_statement(sql[start:i+1]):
            yield sql[start:i+1].strip()
            start = i + 1
    if sql[start:].strip():
        yield sql[start:].strip()


def authorize(action, first, second, schema, source):
    if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH, sqlite3.SQLITE_PRAGMA,
                  sqlite3.SQLITE_CREATE_VTABLE, sqlite3.SQLITE_DROP_VTABLE):
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_FUNCTION and (second or "").lower() in {
            "load_extension", "readfile", "writefile", "fts3_tokenizer", "edit", "shell", "eval"}:
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def seed(db, topic, changes):
    db.execute("PRAGMA temp_store=MEMORY")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA max_page_count=1024")
    for name in topic["tables"]:
        spec = TABLES[name]
        rows = changes.get(name, spec["rows"])
        if not isinstance(rows, list) or not 1 <= len(rows) <= 40:
            raise ValueError("每张表请保留 1 至 40 行。")
        for row in rows:
            if not isinstance(row, list) or len(row) != len(spec["fields"]):
                raise ValueError("请检查每行的列数。")
            for value, numeric in zip(row,spec["numeric"]):
                if value is None:
                    continue
                if numeric and (type(value) not in (int,float) or not abs(value) <= 10**12):
                    raise ValueError("数值列请填写数字或 NULL。")
                if not numeric and (not isinstance(value,str) or len(value)>100):
                    raise ValueError("文本列最多 100 字。")
        db.execute(f"CREATE TABLE {name} ({spec['schema']})")
        db.executemany(f"INSERT INTO {name} VALUES ({','.join('?' for _ in spec['fields'])})", rows)


def check_effect(db, chapter, actions, trial=None):
    # Check the resulting objects or stored values, not just the displayed result.
    if chapter == "07":
        fields = db.execute("PRAGMA table_info(entries)").fetchall()
        if len(fields)!=2 or fields[0][1:3]!=("id","INTEGER") or not fields[0][5] or fields[1][1:4]!=("amount","INTEGER",1):
            return False
        if db.execute("SELECT * FROM entries").fetchall()!=[(1,80)]:
            return False
        for amount in ((-1,None,90) if trial is None else (trial,)):
            allowed = amount is not None and amount>=0
            try:
                db.execute("INSERT INTO entries VALUES(2,?)",(amount,))
                if not allowed or db.execute("SELECT amount FROM entries WHERE id=2").fetchone()!=(amount,):
                    return False
            except sqlite3.IntegrityError:
                if allowed:
                    return False
    if chapter == "08":
        return (sqlite3.SQLITE_UPDATE,"orders") in actions and db.execute("SELECT status FROM orders WHERE id=101").fetchone()==("已退款",)
    if chapter == "09":
        return all((sqlite3.SQLITE_TRANSACTION, op) in actions for op in ("BEGIN","COMMIT")) and not db.in_transaction
    if chapter == "10":
        return (db.execute("SELECT tbl_name FROM sqlite_master WHERE type='index' AND name='ix_status'").fetchone()==("orders",)
                and [r[2] for r in db.execute("PRAGMA index_info(ix_status)")]==["status"])
    if chapter == "11":
        return db.execute("SELECT type FROM sqlite_master WHERE name='client_city'").fetchone()==("view",) and (sqlite3.SQLITE_READ,"client_city") in actions
    return True


def execute(topic, sql, changes, *, trial=None, observed=None, until=None, inspection=None):
    if until is not None and time.monotonic()>=until:
        raise TimeoutError
    if not isinstance(sql, str) or not 1 <= len(sql.strip()) <= 6000:
        raise ValueError("请输入不超过 6000 字的 SQL。")
    if not isinstance(changes,dict):
        raise ValueError("输入数据格式错误。")
    db = sqlite3.connect(":memory:", isolation_level=None)
    try:
        seed(db,topic,changes)
        for limit, value in [(sqlite3.SQLITE_LIMIT_LENGTH,32768),(sqlite3.SQLITE_LIMIT_COLUMN,32),
                (sqlite3.SQLITE_LIMIT_COMPOUND_SELECT,10),(sqlite3.SQLITE_LIMIT_EXPR_DEPTH,50),
                (sqlite3.SQLITE_LIMIT_VDBE_OP,10000),(sqlite3.SQLITE_LIMIT_TRIGGER_DEPTH,5),
                (sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER,100)]:
            db.setlimit(limit,value)
        actions = set()
        def guard(action, first, second, schema, source):
            actions.add((action,first))
            return authorize(action,first,second,schema,source)
        db.set_authorizer(guard)
        deadline = time.monotonic()+1.2
        if until is not None:
            deadline = min(deadline,until)
        budget = 1000
        def stop():
            nonlocal budget
            budget -= 1
            return budget <= 0 or time.monotonic() > deadline
        db.set_progress_handler(stop,1000)
        results,steps,timeline = [],[],[]
        key = topic["key"]
        track = key.startswith("09.") and (inspection is not None or topic["practice"])
        for i, statement in enumerate(statements(sql),1):
            if i > 16:
                raise ValueError("请一次运行不超过 16 条语句。")
            try:
                before = db.total_changes
                cursor = db.execute(statement)
                if cursor.description:
                    data = cursor.fetchmany(101)
                    if len(data)>100:
                        raise ValueError("结果超过 100 行，请用 LIMIT 缩小范围。")
                    results.append(dict(columns=[d[0] for d in cursor.description],rows=data,number=i))
                elif cursor.rowcount >= 0:
                    results.append(dict(changed=cursor.rowcount,number=i))
                if track and db.total_changes!=before:
                    probe = "SELECT * FROM books" if key=="09.02" else "SELECT customer_id,balance FROM customers"
                    steps.append((db.in_transaction,db.execute(probe).fetchmany(101)))
                    timeline.append(f"第 {i} 条写入 · "+("事务内" if db.in_transaction else "事务外"))
                elif track and cursor.description:
                    timeline.append(f"第 {i} 条查询 · "+("事务内" if db.in_transaction else "事务外"))
            except sqlite3.Error as exc:
                if until is not None and getattr(exc,"sqlite_errorcode",None)==sqlite3.SQLITE_INTERRUPT:
                    raise TimeoutError from exc
                raise ValueError(f"第 {i} 条语句 · {exc}") from exc
        if not results:
            results.append({"changed":None,"number":1})
        if len(json.dumps(results,ensure_ascii=False)) > 250000:
            raise ValueError("输出过大，请减少列数或行数。")
        if observed is not None:
            observed.update(actions)
        if inspection is not None:
            if track:
                inspection["timeline"] = timeline
            try:
                inspection["issue"] = operation_checks.check(db,key,actions.copy(),results,steps,changes)
            except sqlite3.Error as exc:
                if getattr(exc,"sqlite_errorcode",None)==sqlite3.SQLITE_INTERRUPT:
                    raise TimeoutError from exc
                inspection["issue"] = "请检查实际建立的表、字段和操作对象是否符合要求。"
        db.set_authorizer(None)
        effect = True
        if topic["practice"]:
            effect = check_effect(db,topic["key"][:2],actions,trial)
            if key=="09.04":
                effect = effect and bool(steps) and all(inside for inside,_ in steps)
            if topic["key"][:2] in ("08","09","11"):
                statement = {"08":"SELECT id,status FROM orders ORDER BY id",
                             "09":"SELECT customer_id,balance FROM customers ORDER BY customer_id",
                             "11":"SELECT * FROM client_city ORDER BY customer_id"}[topic["key"][:2]]
                effect = effect and db.execute(statement).fetchmany(101)==results[-1].get("rows")
                if key=="11.04" and effect:
                    db.set_authorizer(authorize)
                    db.execute("UPDATE customers SET city=CASE WHEN city='宁波' THEN '嘉兴' ELSE '宁波' END")
                    effect = db.execute(statement).fetchmany(101)==db.execute(
                        "SELECT customer_id,city FROM customers ORDER BY customer_id").fetchmany(101)
        return results,effect
    finally:
        db.close()


def assess(topic, sql, changes, trial=None, until=None, replay=False):
    results,effect = execute(topic,sql,changes,trial=trial,until=until)
    output = {"results":results}
    if topic["practice"]:
        expected = execute(topic,topic["answer"],changes,until=until)[0][-1]
        hint = difference(results[-1],expected)
        if hint and topic["key"] in examples.SUPPORTED:
            output["mismatch"] = examples.category(results[-1],expected)
            if replay:
                output["difference"] = examples.first_difference(results[-1],expected)
        if not hint and not effect:
            hint = "显示结果匹配，请检查题目要求的约束或数据库操作。"
        output.update(passed=not hint,feedback=hint or "本组数据验证通过。")
    return output


def run(key,sql,changes,*,deep=False,replay=False):
    topic = TOPICS[key]
    if not deep or not topic["practice"]:
        return assess(topic,sql,changes,replay=replay)
    until = time.monotonic()+examples.DEEP_SECONDS
    def evaluate(data,trial=None):
        return assess(topic,sql,data,trial,until)

    checks = []
    output = {"results":[],"checks":checks}
    try:
        output.update(evaluate(changes))
        checks.append(dict(label="当前数据",passed=output["passed"],feedback=output["feedback"]))
        failure = None if output["passed"] else (checks[0],changes,output.get("mismatch"))
        for label,change,sample,trial in variants(key,TABLES):
            try:
                case = evaluate(sample,trial)
            except (ValueError,sqlite3.Error) as exc:
                case = dict(passed=False,feedback=str(exc))
            item = dict(label=label,change=change,passed=case["passed"],feedback=case["feedback"])
            checks.append(item)
            if not failure and not item["passed"]:
                failure = (item,sample,case.get("mismatch"))
        if key in examples.SUPPORTED:
            base = {name:TABLES[name]["rows"] for name in topic["tables"]}
            examples.verify(output,key,sql,base,changes,evaluate,failure,until)
        else:
            count = sum(c["passed"] for c in checks)
            note = failure[0]["label"]+" · "+failure[0]["feedback"] if failure else "当前数据与两组补充检查均通过。"
            output.update(passed=not failure,feedback=f"深度验证 {count}/{len(checks)}　{note}")
    except TimeoutError:
        output.update(passed=False,verdict="incomplete",feedback="已达到验证时间或计算上限，验证未完成。请简化查询后重试。")
    return output
