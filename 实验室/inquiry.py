"""Probe the current sandbox before generating an inquiry. Never run model SQL."""
from engine import TABLES, TOPICS, execute


# A row qualifies only if it exposes the target contrast. These statements stay
# on the server. They return source values, never the expected exercise output.
PROBES = {
    "01.01": ("同名客户与客户号", "SELECT name FROM customers GROUP BY name HAVING COUNT(*)>1"),
    "01.03": ("余额边界的两种取法", "SELECT balance FROM customers WHERE balance=12800"),
    "01.04": ("括号范围与余额门槛", "SELECT city,balance FROM customers WHERE city='杭州' AND balance<=10000"),
    "01.05": ("调整金额区间上限", "SELECT amount FROM orders WHERE customer_id IN (1,2) AND amount BETWEEN 501 AND 900"),
    "01.06": ("前缀与固定长度的模式", "SELECT branch FROM customers WHERE (branch LIKE '城%')<>(branch LIKE '__支行')"),
    "01.08": ("按城市和按城市与网点组合核对记录", "SELECT city FROM customers GROUP BY city HAVING COUNT(DISTINCT branch)>1"),
    "01.09": ("同额客户的分页顺序", "SELECT balance FROM customers GROUP BY balance HAVING COUNT(*)>1"),
    "01.10": ("杭州客户的余额排序与同额次序", "SELECT balance FROM customers WHERE city='杭州' GROUP BY balance HAVING COUNT(*)>1"),
    "02.01": ("每千元提取3元，比较 amount 乘3后分别除以1000和1000.0",
              "SELECT vendor,amount FROM invoices WHERE amount*3/1000 <> amount*3/1000.0"),
    "02.02": ("姓氏与客户标签", "SELECT substr(name,1,1) AS 姓 FROM customers GROUP BY 1 HAVING COUNT(DISTINCT customer_id)>1"),
    "02.03": ("账期结束日的包含与排除", "SELECT day FROM orders WHERE day='2027-01-01'"),
    "02.05": ("两个金额门槛的先后次序", "SELECT balance FROM customers WHERE balance>=20000"),
    "02.06": ("原始状态与报表展示", "SELECT id FROM orders WHERE status IS NULL"),
    "02.07": ("金额分类的边界", "SELECT amount FROM orders WHERE amount=500"),
    "03.01": ("统计行与统计状态字段", "SELECT id FROM orders WHERE status IS NULL"),
    "03.02": ("全部订单与已付订单的总额", "SELECT status FROM orders WHERE status IS NOT '已付' AND (SELECT SUM(amount)<>SUM(amount) FILTER(WHERE status='已付') FROM orders)"),
    "03.03": ("城市和支行的分组粒度", "SELECT city FROM customers GROUP BY city HAVING COUNT(DISTINCT branch)>1"),
    "03.04": ("两笔门槛与付款范围", "SELECT customer_id FROM orders GROUP BY customer_id HAVING COUNT(*)>=2 AND COUNT(*) FILTER(WHERE status='已付')<2"),
    "03.05": ("支付率的两种分母", "SELECT id FROM orders WHERE status IS NULL AND EXISTS(SELECT 1 FROM orders WHERE status='已付')"),
    "03.06": ("逐笔金额与客户日结", "SELECT customer_id FROM orders WHERE status='已付' GROUP BY customer_id HAVING COUNT(*)>1"),
    "04.01": ("客户和订单的匹配次数", "SELECT customer_id FROM orders JOIN customers USING(customer_id) GROUP BY 1 HAVING COUNT(*)>1"),
    "04.02": ("左连接后两种计数对象", "SELECT customer_id FROM customers EXCEPT SELECT customer_id FROM orders"),
    "04.03": ("已付条件放在连接与筛选位置", "SELECT customer_id FROM customers EXCEPT SELECT customer_id FROM orders WHERE status='已付'"),
    "04.04": ("核对两边的流水范围", "SELECT id FROM bank EXCEPT SELECT id FROM books"),
    "04.05": ("增加一家供应商前后的配对数", "SELECT vendor FROM invoices WHERE EXISTS(SELECT 1 FROM customers)"),
    "04.06": ("直属领导与人员保留范围", "SELECT id FROM staff WHERE parent_id IS NULL"),
    "04.08": ("客户名单与下单范围", "SELECT customer_id FROM customers EXCEPT SELECT customer_id FROM orders"),
    "05.04": ("存在性检查和直接连接的计数", "SELECT customer_id FROM orders JOIN customers USING(customer_id) WHERE status='已付' GROUP BY 1 HAVING COUNT(*)>1"),
    "05.05": ("逐客户合计的均值与逐单均值", "SELECT customer_id FROM orders GROUP BY customer_id HAVING COUNT(*)>1 AND (SELECT SUM(amount) FROM orders)<>0"),
    "05.06": ("更换组织树遍历起点", "SELECT id FROM staff WHERE id=2 AND parent_id IS NOT NULL"),
    "05.07": ("总账与银行记录的核对方向", "SELECT id FROM books EXCEPT SELECT id FROM bank"),
    "06.01": ("客户分区与全体合计", "SELECT customer_id FROM orders GROUP BY 1 HAVING SUM(amount)<>(SELECT SUM(amount) FROM orders)"),
    "06.02": ("余额并列后的名次", "SELECT balance FROM customers GROUP BY 1 HAVING COUNT(*)>1 AND balance>(SELECT MIN(balance) FROM customers)"),
    "06.03": ("同一客户的前后两笔", "SELECT customer_id FROM orders GROUP BY 1 HAVING COUNT(*)>1"),
    "06.04": ("历史累计与相邻两笔", "SELECT day FROM (SELECT day,SUM(amount) OVER(ORDER BY day,id) a,SUM(amount) OVER(ORDER BY day,id ROWS 1 PRECEDING) b FROM orders) WHERE a<>b"),
    "06.05": ("当前窗口与全周期的末笔金额", "SELECT amount FROM orders WHERE amount<>(SELECT amount FROM orders ORDER BY day DESC,id DESC LIMIT 1)"),
    "06.06": ("登录日期的重复性", "SELECT day FROM events WHERE action='登录' GROUP BY user_id,day HAVING COUNT(*)>1"),
    "06.07": ("客户内编号与整体编号", "SELECT customer_id FROM orders GROUP BY 1 HAVING COUNT(*)>1 AND (SELECT COUNT(DISTINCT customer_id) FROM orders)>1"),
    "07.01": ("账号和客户号的唯一性", "SELECT customer_id FROM customers WHERE customer_id=1"),
    "07.02": ("报销单的零金额与负金额", "SELECT vendor FROM invoices"),
    "07.03": ("同一张订单的分录编号", "SELECT id FROM orders WHERE id=101"),
    "07.05": ("分录的主键与金额限制", "SELECT voucher FROM ledger"),
    "08.01": ("补录前后供应商与金额", "SELECT vendor FROM invoices"),
    "08.03": ("清理前后的订单范围", "SELECT status FROM orders WHERE status='取消'"),
    "08.04": ("重复登记时覆盖与累加", "SELECT id FROM books WHERE id=1 AND amount<>0"),
    "08.05": ("单笔冲正的影响范围", "SELECT status FROM orders WHERE id=101 AND status<>'已退款'"),
    "09.02": ("局部回滚与整批回滚", "SELECT id FROM books WHERE NOT EXISTS(SELECT 1 FROM books WHERE id IN(8,9))"),
    "09.04": ("转账前后的余额与总额", "SELECT customer_id FROM customers WHERE customer_id IN (1,2) AND (SELECT COUNT(balance) FROM customers WHERE customer_id IN(1,2))=2"),
    "10.05": ("状态索引前后的访问计划", "SELECT status FROM orders WHERE status='已付'"),
    "11.03": ("修改前后的审计记录", "SELECT id FROM orders WHERE id=103 AND status IS NOT '已付'"),
    "11.04": ("视图与原表的可见字段", "SELECT city FROM customers"),
    "12.01": ("流水缺失与金额核对", "SELECT id FROM bank FULL JOIN books USING(id) WHERE bank.amount IS NOT books.amount"),
    "12.02": ("零预算与正预算的执行率", "SELECT dept FROM budgets WHERE quota=0 AND EXISTS(SELECT 1 FROM budgets WHERE quota>0)"),
    "12.03": ("整本账与单张凭证的平衡", "SELECT voucher FROM ledger GROUP BY 1 HAVING SUM(CASE WHEN side='借' THEN amount ELSE -amount END)<>0 AND (SELECT SUM(CASE WHEN side='借' THEN amount ELSE -amount END) FROM ledger)=0"),
    "12.04": ("同日重复登录与次日回访", "SELECT day FROM events WHERE action='登录' GROUP BY user_id,day HAVING COUNT(*)>1"),
    "12.05": ("零预算与超支判断", "SELECT dept FROM budgets WHERE quota=0 AND spent>0"),
}

# These lessons already include two queries in their public starter SQL.
PAIRS = {
    "01.02":"报表表头与源字段", "01.07":"两种空值筛选",
    "02.04":"按文本和数值排序", "04.07":"连接前后的余额合计", "05.01":"合并两表的重复编号",
    "05.02":"两种集合运算的方向", "05.03":"全体与客户各自的均值门槛",
    "07.04":"重命名前后的表头", "08.02":"状态更新前后", "09.01":"扣款与回滚后的余额",
    "09.03":"事务开始前与提交前的可见值", "10.01":"增加索引前后的计划",
    "10.02":"联合索引的条件组合", "10.03":"改变输出列的访问计划",
    "10.04":"日期函数与区间条件的计划", "11.01":"更新前后的报表视图",
    "11.02":"脱敏视图与原表",
}


def order_matches(sample):
    """Count real matches and preserved rows independently of the student's draft."""
    topic = dict(TOPICS["04.08"],practice=False)
    sql = ("SELECT c.customer_id, COUNT(o.id), COUNT(*) FROM customers c "
           "LEFT JOIN orders o ON o.customer_id=c.customer_id GROUP BY c.customer_id")
    rows = execute(topic,sql,sample)[0][0]["rows"]
    return [{"客户号":cid,"实际订单数":orders,"左连接行数":joined} for cid,orders,joined in rows]


def contrast(key, changes):
    topic = dict(TOPICS[key], practice=False)
    if key in PROBES:
        axis, sql = PROBES[key]
        def sample(data):
            return execute(topic, sql, data)[0][0]["rows"]
        rows = sample(changes)
        if rows and TOPICS[key]["practice"]:
            return {"变量":axis, "已核对":"存在可检验样本，不能透露练习答案"}
        if rows:
            # A witness may be outside the eight rows included in the usual preview.
            return {"变量":axis, "可用样本":list(rows[0])}
        if key=="02.01":
            data = changes.get("invoices", TABLES["invoices"]["rows"])
            vendor, amount = data[0]
            candidate = int(amount or 0)+1
            if candidate>10**12 or candidate%1000==0:
                candidate -= 2
            trial = [[vendor,candidate], *data[1:]]
            if sample({"invoices":trial}):
                return {"变量":axis, "建议改值":{"行":1,"amount":candidate}}
    else:
        axis = PAIRS[key]
        results,_ = execute(topic,topic["sql"],changes)
        a,b = [r for r in results if "rows" in r][:2]
        if a["rows"]!=b["rows"] or (key in ("01.02","07.04") and a["columns"]!=b["columns"]):
            return {"变量":axis, "已核对":"本节两次查询可作对照"}
    return {"变量":axis, "需构造反例":True}
