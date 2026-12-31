"""Behavioral checks in the disposable connection, after recording student actions."""
from collections import Counter
import sqlite3


def accepts(db, statement, values):
    try:
        return db.execute(statement,values).rowcount==1
    except sqlite3.IntegrityError:
        return False


def constraints(db,key):
    if key=="07.01":
        ins = "INSERT INTO accounts(account_no,customer_id) VALUES(?,?)"
        missing = db.execute("SELECT MAX(customer_id)+1 FROM customers").fetchone()[0]
        if (accepts(db,ins,("A001",1)) or accepts(db,ins,("A003",missing)) or
                not accepts(db,ins,("A003",1))):
            return "请核对重复账号、客户引用与同一客户的多个账户。"
    if key=="07.02":
        ins = "INSERT INTO claims(code,vendor,amount) VALUES(?,?,?)"
        if accepts(db,ins,("F01","另一家",1)):
            return "重复单号仍能登记，请检查唯一性。"
        if accepts(db,ins,("F02",None,1)):
            return "空供应商仍能登记，请检查非空约束。"
        if accepts(db,ins,("F03","远山",-1)) or not accepts(db,ins,("F03","远山",9)):
            return "请对比同一张新报销单填负数和正数时的表现。"
        if (not accepts(db,"INSERT INTO claims(code,vendor) VALUES(?,?)",("F04","新月")) or
                db.execute("SELECT amount FROM claims WHERE code='F04'").fetchone()!=(0,)):
            return "请检查另一张单据省略金额时的默认值。"
    if key=="07.03":
        ins = "INSERT INTO lines(order_id,line_no,amount) VALUES(?,?,?)"
        missing = db.execute("SELECT MAX(id)+1 FROM orders").fetchone()[0]
        if (accepts(db,ins,(101,1,17)) or accepts(db,ins,(missing,3,17)) or
                not accepts(db,ins,(101,3,17))):
            return "请检查同一订单的重复行号、不同分录和不存在的订单号。"
    if key=="07.04":
        cols = [d[0] for d in db.execute("SELECT * FROM invoices LIMIT 0").description]
        if "supplier" not in cols or "vendor" in cols:
            return "检查原表中的字段是否真的改名。"
    return ""


def check(db,key,actions,results,steps,initial):
    if key=="transfer-trigger":
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND tbl_name='bank'").fetchone():
            return "请核对触发器绑定的流水表。"
        query = "SELECT id,previous,current FROM audit"
        before = db.execute(query).fetchmany(101)
        if before!=results[-1].get("rows") or len(before)!=1:
            return "请核对查询输出和审计表的实际内容。"
        amounts = dict(initial["bank"])
        amounts[1] += 5
        if db.execute("SELECT id,amount FROM bank ORDER BY id").fetchmany(101)!=sorted(amounts.items()):
            return "请核对目标流水金额，保留其他流水。"
        old = amounts[2]
        db.execute("UPDATE bank SET amount=amount-3 WHERE id=2")
        if Counter(db.execute(query).fetchmany(101))!=Counter(before+[(2,old,old-3)]):
            return "另一笔流水更新后，请核对新增审计记录中的编号和新旧金额。"
        return ""
    if key.startswith("07."):
        return constraints(db,key)
    if key.startswith("08."):
        query = {"08.01":"SELECT * FROM invoices","08.02":"SELECT id,status FROM orders",
                 "08.03":"SELECT * FROM orders","08.04":"SELECT * FROM books"}[key]
        if Counter(db.execute(query).fetchmany(101))!=Counter(results[-1].get("rows",[])):
            return "最后一次查询与写入后的实际表内容不一致。"
    if key.startswith("09."):
        if db.in_transaction or not steps or not all(inside for inside,_ in steps):
            return "请检查数据修改是否都在事务内，以及事务是否已经结束。"
        if key=="09.02":
            if not any((9,300) in rows for _,rows in steps):
                return "未观察到保存点撤销前的第二笔登记。"
            if Counter(db.execute("SELECT * FROM books").fetchmany(101))!=Counter(results[-1].get("rows",[])):
                return "请检查保存点撤销后实际保留的账目。"
        elif key in ("09.01","09.03"):
            cid = 1 if key=="09.01" else 2
            reads = [r["rows"] for r in results if "rows" in r]
            actual = db.execute("SELECT balance FROM customers WHERE customer_id=?",(cid,)).fetchmany(2)
            if len(reads)<2 or actual!=reads[-1] or not any([(v,) for k,v in rows if k==cid]==reads[0 if cid==1 else 1]
                                           for _,rows in steps):
                return "查询展示的余额与事务内实际修改或结束后的余额不一致。"
    if key.startswith("11."):
        if key=="11.03":
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND tbl_name='orders'").fetchone():
                return "检查触发器是否仍绑定到订单表。"
            query = "SELECT order_id,previous,current FROM audit"
            before = Counter(db.execute(query).fetchmany(101))
            db.execute("UPDATE orders SET status='取消' WHERE id=103")
            after = Counter(db.execute(query).fetchmany(101))
            if after!=before+Counter([(103,"已付","取消")]):
                return "再次改变订单状态后，审计表没有记录对应的新旧值。"
            return ""
        views = [name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='view'")
                 if (sqlite3.SQLITE_READ,name) in actions]
        if not views:
            return "未查到被实际读取的视图，请检查查询对象。"
        if key=="11.01":
            db.execute("UPDATE orders SET status='已付' WHERE id=101")
            expected = db.execute("SELECT id,amount FROM orders WHERE status='已付'").fetchmany(101)
        else:
            db.execute("UPDATE customers SET name='沈禾',city='宁波' WHERE customer_id=1")
            expected = db.execute("SELECT substr(name,1,1)||'＊',city FROM customers").fetchmany(101)
        for view in views:
            quoted = '"'+view.replace('"','""')+'"'
            if Counter(db.execute("SELECT * FROM "+quoted).fetchmany(101))==Counter(expected):
                return ""
        return "修改源记录后，视图的列或内容未按要求变化。"
    return ""
