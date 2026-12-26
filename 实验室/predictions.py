"""Single-change SQLite experiments. Both SQL fragments and fixtures are server owned."""
from decimal import Decimal, InvalidOperation
import re

from engine import TABLES, TOPICS, execute
from reviews import classify

# Each template has exactly one replaceable span. No student or model text is SQL.
# The default observation is the first column of the first result row.
def scenarios(n):
    return {
        "01.01":("customers","SELECT «name|customer_id, name» FROM customers","列数"),
        "01.02":("invoices","SELECT amount AS «票额|含税价» FROM invoices","第一列表头"),
        "01.03":("customers",f"SELECT name FROM customers WHERE balance «>|>=» {n}","行数"),
        "01.04":("customers",f"SELECT name FROM customers WHERE «city='宁波' OR city='杭州'|(city='宁波' OR city='杭州')» AND balance>{n}","行数"),
        "01.05":("orders",f"SELECT id FROM orders WHERE amount BETWEEN {n} AND «{n}|{n+1}»","行数"),
        "01.06":("customers","SELECT branch FROM customers WHERE branch LIKE '城«%|_»'","行数"),
        "01.07":("orders","SELECT id FROM orders WHERE status «=|IS» NULL","行数"),
        "01.08":("customers","SELECT DISTINCT city«, branch|» FROM customers","行数"),
        "01.09":("customers","SELECT customer_id FROM customers ORDER BY balance DESC, customer_id «ASC|DESC» LIMIT 1","首名客户号"),
        "01.10":("customers","SELECT customer_id FROM customers ORDER BY balance, customer_id «DESC|ASC» LIMIT 1 OFFSET 1","第二名客户号"),
        "02.01":("invoices","SELECT amount / «2|2.0» AS half FROM invoices ORDER BY amount LIMIT 1","计算值"),
        "02.02":("customers","SELECT substr(name,1,«1|2») AS label FROM customers WHERE customer_id=1","显示的文字"),
        "02.03":("orders","SELECT id FROM orders WHERE day «<|<=» '2027-01-01'","行数"),
        "02.04":("books","SELECT amount FROM books ORDER BY «amount|CAST(amount AS TEXT)» LIMIT 1","首笔金额"),
        "02.05":("customers",f"SELECT CASE WHEN balance «>|>=» {n} THEN '入选' ELSE '候补' END AS result FROM customers WHERE customer_id=1","标签文字"),
        "02.06":("orders","SELECT COALESCE(status, '«待查|未登记»') AS tag FROM orders WHERE id=13","显示的文字"),
        "02.07":("orders",f"SELECT COUNT(*) FROM orders WHERE amount «>|>=» {n}","订单数"),
        "03.01":("orders","SELECT COUNT(«*|status») AS total FROM orders","计数"),
        "03.02":("orders","SELECT SUM(amount) AS total FROM orders WHERE status «= '已付'|IS NOT NULL»","合计金额"),
        "03.03":("customers","SELECT COUNT(*) AS total FROM customers GROUP BY «city|branch»","分组数"),
        "03.04":("orders","SELECT customer_id FROM orders GROUP BY customer_id HAVING COUNT(*) «>|>=» 2","分组数"),
        "03.05":("orders","SELECT ROUND(100.0*SUM(CASE WHEN status='已付' THEN 1 ELSE 0 END)/COUNT(«*|status»),2) AS pct FROM orders","百分数（不写 %）"),
        "03.06":("orders","SELECT SUM(«|DISTINCT »amount) AS total FROM orders WHERE customer_id=1","合计金额"),
        "04.01":("customers orders","SELECT o.id FROM customers c JOIN orders o ON c.customer_id=o.customer_id WHERE c.customer_id=«1|3»","行数"),
        "04.02":("customers orders","SELECT COUNT(«*|o.id») FROM customers c LEFT JOIN orders o USING(customer_id)","计数"),
        "04.03":("customers orders","SELECT c.name FROM customers c LEFT JOIN orders o ON c.customer_id=o.customer_id «AND|WHERE» o.status='已付'","行数"),
        "04.04":("bank books","SELECT * FROM bank «RIGHT|FULL» JOIN books USING(id)","行数"),
        "04.05":("invoices customers","SELECT * FROM customers CROSS JOIN invoices WHERE customer_id «<|<=» 2","行数"),
        "04.06":("staff","SELECT s.name,b.name FROM staff s «INNER|LEFT» JOIN staff b ON s.parent_id=b.id","行数"),
        "04.07":("customers orders","SELECT SUM(«|DISTINCT »c.balance) FROM customers c JOIN orders o USING(customer_id)","合计金额"),
        "04.08":("customers orders","SELECT c.name FROM customers c LEFT JOIN orders o USING(customer_id) WHERE o.«amount|id» IS NULL","行数"),
        "05.01":("bank books","SELECT id FROM bank UNION« ALL|» SELECT id FROM books","行数"),
        "05.02":("bank books","SELECT id FROM bank «INTERSECT|EXCEPT» SELECT id FROM books","行数"),
        "05.03":("orders","SELECT id FROM orders o WHERE amount > (SELECT AVG(amount) FROM orders x «|WHERE x.customer_id=o.customer_id»)","行数"),
        "05.04":("customers orders","SELECT name FROM customers WHERE «|NOT »EXISTS (SELECT 1 FROM orders o WHERE o.customer_id=customers.customer_id)","行数"),
        "05.05":("orders","WITH t AS (SELECT SUM(amount) s FROM orders GROUP BY «id|customer_id») SELECT ROUND(AVG(s),2) FROM t","均值"),
        "05.06":("staff","WITH RECURSIVE team(id) AS (SELECT «1|2» UNION ALL SELECT s.id FROM staff s JOIN team t ON s.parent_id=t.id) SELECT id FROM team","行数"),
        "05.07":("bank books","SELECT id FROM books WHERE id «IN|NOT IN» (SELECT id FROM bank)","行数"),
        "06.01":("orders","SELECT SUM(amount) OVER(«|PARTITION BY customer_id») AS total FROM orders ORDER BY id","首行合计"),
        "06.02":("customers","SELECT «RANK|DENSE_RANK»() OVER(ORDER BY balance DESC) AS pos FROM customers ORDER BY balance LIMIT 1","最低余额的排名"),
        "06.03":("orders","SELECT «LAG|LEAD»(id) OVER(ORDER BY id) AS adjacent FROM orders ORDER BY id LIMIT 1 OFFSET 1","相邻订单号"),
        "06.04":("orders","SELECT SUM(amount) OVER(ORDER BY id ROWS BETWEEN «1 PRECEDING|UNBOUNDED PRECEDING» AND CURRENT ROW) AS total FROM orders ORDER BY id DESC LIMIT 1","末行累计值"),
        "06.05":("orders","SELECT LAST_VALUE(id) OVER(ORDER BY id ROWS BETWEEN UNBOUNDED PRECEDING AND «CURRENT ROW|UNBOUNDED FOLLOWING») AS last FROM orders ORDER BY id LIMIT 1","首行窗口末值"),
        "06.06":("events","SELECT COUNT(«|DISTINCT »day) FROM events WHERE action='登录'","计数"),
        "06.07":("orders","SELECT id FROM orders ORDER BY day,id «ASC|DESC» LIMIT 1","首笔订单号"),
        "07.01":("bank",f"INSERT OR IGNORE INTO bank VALUES(«1|9»,{n}); SELECT COUNT(*) FROM bank","流水条数"),
        "07.02":("","CREATE TABLE t(x INTEGER CHECK(x>=0)); INSERT OR IGNORE INTO t VALUES(«-1|0»); SELECT COUNT(*) FROM t","保存的行数"),
        "07.03":("","CREATE TABLE t(a,b,UNIQUE(a,b)); INSERT OR IGNORE INTO t VALUES(1,1),(1,«1|2»); SELECT COUNT(*) FROM t","保存的行数"),
        "07.04":("invoices","ALTER TABLE invoices RENAME COLUMN amount TO «cost|fee»; SELECT * FROM invoices","末列表头"),
        "07.05":("","CREATE TABLE t(cost INTEGER NOT NULL); INSERT OR IGNORE INTO t VALUES(«0|NULL»); SELECT COUNT(*) FROM t","保存的行数"),
        "08.01":("invoices",f"INSERT INTO invoices VALUES ('松竹',{n})«|,('远山',{n+1})»; SELECT COUNT(*) FROM invoices","发票张数"),
        "08.02":("orders","UPDATE orders SET status='待核' WHERE «id=11|customer_id=1»; SELECT COUNT(*) FROM orders WHERE status='待核'","待核笔数"),
        "08.03":("orders","DELETE FROM orders WHERE status «<> '已付'|IS NOT '已付'»; SELECT COUNT(*) FROM orders","剩余行数"),
        "08.04":("books",f"INSERT INTO books VALUES(«1|9»,{n}) ON CONFLICT(id) DO UPDATE SET amount=excluded.amount; SELECT COUNT(*) FROM books","总账条数"),
        "08.05":("orders",f"UPDATE orders SET amount=0 WHERE «id=11|amount={n}»; SELECT COUNT(*) FROM orders WHERE amount=0","零金额笔数"),
        "09.01":("bank","BEGIN; UPDATE bank SET amount=amount-10 WHERE id=1; «ROLLBACK|COMMIT»; SELECT amount FROM bank WHERE id=1","期末金额"),
        "09.02":("bank","BEGIN; SAVEPOINT s; DELETE FROM bank; «ROLLBACK TO|RELEASE» s; COMMIT; SELECT COUNT(*) FROM bank","剩余行数"),
        "09.03":("bank","BEGIN; UPDATE bank SET amount=amount+1 WHERE id=1; «|ROLLBACK;» SELECT amount FROM bank WHERE id=1","查询时的金额"),
        "09.04":("bank","BEGIN; DELETE FROM bank WHERE id=1; «COMMIT|ROLLBACK»; SELECT SUM(amount) FROM bank","余额合计"),
        "10.01":("orders",f"«|CREATE INDEX ix ON orders(amount);» EXPLAIN QUERY PLAN SELECT * FROM orders WHERE amount={n}","SEARCH 节点数"),
        "10.02":("orders","CREATE INDEX ix ON orders(«customer_id,day|day,customer_id»); EXPLAIN QUERY PLAN SELECT * FROM orders WHERE day='2026-12-31'","SEARCH 节点数"),
        "10.03":("customers","CREATE INDEX ix ON customers(city,name); EXPLAIN QUERY PLAN SELECT «name|balance» FROM customers WHERE city='宁波'","COVERING 节点数"),
        "10.04":("orders","CREATE INDEX ix ON orders(day); EXPLAIN QUERY PLAN SELECT * FROM orders WHERE «day|date(day)»='2026-12-31'","SEARCH 节点数"),
        "10.05":("orders","CREATE INDEX ix ON orders(«amount|customer_id»); EXPLAIN QUERY PLAN SELECT * FROM orders WHERE customer_id=1","SEARCH 节点数"),
        "11.01":("orders","CREATE VIEW v AS SELECT id FROM orders WHERE status='已付'; UPDATE orders SET status='«已付|取消»' WHERE id=11; SELECT COUNT(*) FROM v","视图行数"),
        "11.02":("customers","CREATE VIEW v AS SELECT substr(name,1,«1|2») || '＊' AS display FROM customers WHERE customer_id=1; SELECT display FROM v","显示的文字"),
        "11.03":("bank","CREATE TABLE log(x); CREATE TRIGGER tr AFTER UPDATE ON bank BEGIN INSERT INTO log VALUES(«OLD|NEW».amount); END; UPDATE bank SET amount=amount+5 WHERE id=1; SELECT x FROM log","日志金额"),
        "11.04":("customers","CREATE VIEW v AS SELECT «|DISTINCT »city FROM customers; SELECT COUNT(*) FROM v","视图行数"),
        "12.01":("bank books","SELECT b.id FROM bank b JOIN books t ON b.id=t.id «|AND b.amount=t.amount»","匹配行数"),
        "12.02":("budgets","SELECT COUNT(spent*1.0/«quota|COALESCE(NULLIF(quota,0),1)») FROM budgets","非空比率数"),
        "12.03":("ledger","SELECT SUM(CASE WHEN side='借' THEN amount ELSE «0|-amount» END) FROM ledger","计算值"),
        "12.04":("events","SELECT COUNT(«|DISTINCT »user_id) FROM events WHERE action='登录'","计数"),
        "12.05":("budgets","SELECT dept FROM budgets WHERE spent «>|>=» quota","行数")
    }


def experiment(body):
    key,turn = body["key"],body["turn"]
    if key not in TOPICS or type(turn) is not int or not 0<=turn<=100000:
        raise ValueError("请重新打开预测实验。")
    focus = body.get("focus")
    n = 51 + 2*(turn%73)
    data = {
        "customers":[[1,"许青","宁波","城东",n],[2,"余晴","宁波","城西",n],[3,"陆月","杭州","城北支行",n-1]],
        "invoices":[["松竹",n],["远山",n+2]],
        "orders":[[11,1,n,"已付","2026-12-31"],[12,1,n,"已付","2026-12-31"],
                  [13,2,n+1,None,"2027-01-01"],[14,2,None,"待付","2027-01-02"]],
        "bank":[[i,n+i-1] for i in range(1,6)],"books":[[1,9],[2,n+1],[6,100]],
        "staff":[[1,"陈敏",None],[2,"张平",1],[3,"叶城",2]],
        "events":[[1,"登录","2026-12-01"],[1,"登录","2026-12-01"],[1,"登录","2026-12-02"]],
        "budgets":[["前台",0,n],["技术",n,n],["研发",n,n-1]],
        "ledger":[["A01","借",n],["A01","贷",n-1]]
    }
    if turn%4>=2:
        data["orders"][1][2]=n+2
        data["orders"][2][3]="已付"
        data["customers"][2][2]="宁波"
        data["customers"][2][4]=n
        data["invoices"][0][1]=n+1
    options = scenarios(n)
    selected = options[key]
    if focus in ("order","alias"):
        selected = options["01.09" if focus=="order" else "01.02"]
    elif focus=="sum" and key=="03.03":
        selected = ("customers","SELECT SUM(«|DISTINCT »balance) FROM customers WHERE city='宁波'","合计金额")
    elif focus=="group" and key=="03.06":
        data["orders"][1][4]="2027-01-01"
        selected = ("orders","SELECT COUNT(*) FROM orders GROUP BY customer_id«|,strftime('%Y',day)»","分组数")
    elif focus is not None and focus!=classify(key) and not (key=="03.06" and focus=="sum"):
        raise ValueError("复习方向不匹配。")
    names,template,metric = selected
    left,a,b,right = re.fullmatch(r"([^«]*)«([^|]*)\|([^»]*)»([^»]*)",template).groups()
    if turn%2:
        a,b=b,a
    sample = {name:data[name] for name in names.split()}
    return dict(key=key,metric=metric,sample=sample,parts=[left,a,b,right])


def observe(spec,slot):
    left,a,b,right = spec["parts"]
    sql = left+(a if slot=="a" else b)+right
    task = dict(key="prediction",tables=list(spec["sample"]),practice=False)
    result = execute(task,sql,spec["sample"])[0][-1]
    rows,cols = result["rows"],result["columns"]
    metric = spec["metric"]
    if metric in ("行数","分组数","匹配行数"):
        value = len(rows)
    elif metric=="列数":
        value = len(cols)
    elif metric in ("第一列表头","末列表头"):
        value = cols[0 if metric=="第一列表头" else -1]
    elif metric.endswith("节点数"):
        token = metric.split()[0]
        value = sum(token in row[-1].split() for row in rows)
    else:
        value = rows[0][0]
    observation = dict(value=value,output=result)
    # For aggregate comparisons the final sum alone hides which orders qualified.
    if sql.startswith("SELECT SUM(") and " FROM orders WHERE " in sql:
        where=sql.split(" FROM orders WHERE ",1)[1]
        detail="SELECT id,customer_id,amount,status FROM orders WHERE "+where+" ORDER BY id"
        trace=execute(task,detail,spec["sample"])[0][-1]
        observation["filtered"]=[dict(zip(trace["columns"],row)) for row in trace["rows"]]
    return observation


def prediction(body):
    spec = experiment(body)
    spec["a"] = observe(spec,"a")
    if "guess" not in body:
        return spec
    guess=body["guess"]
    if not isinstance(guess,str) or not 1<=len(guess.strip())<=40:
        raise ValueError("请先填入预测值，最多 40 个字符。")
    guess=guess.strip()
    observed=observe(spec,"b")
    value=observed["value"]
    if isinstance(value,str):
        match = guess==value
    else:
        try:
            number=Decimal(guess)
        except InvalidOperation:
            raise ValueError("请填写一个数值，不含单位。") from None
        if not number.is_finite():
            raise ValueError("请填写一个有限数值。")
        match = number==Decimal(str(value))
    return dict(**spec,b=observed,guess=guess,matched=match)
