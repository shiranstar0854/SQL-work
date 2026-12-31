"""Chapter 03 chat evidence. Never execute a draft or a model response here."""
import json
import re

from engine import TABLES, TOPICS, execute


AMOUNTS = """
WITH scopes(label,amount,customer_id) AS (
    SELECT '全部', amount, customer_id FROM orders
    UNION ALL SELECT '已付', amount, customer_id FROM orders WHERE status='已付'
    UNION ALL SELECT '其余含空状态', amount, customer_id FROM orders WHERE status IS NOT '已付'
)
SELECT label, COUNT(*), COUNT(amount), COUNT(DISTINCT customer_id),
       SUM(amount), AVG(amount), MIN(amount), MAX(amount) FROM scopes GROUP BY label;
SELECT customer_id, COUNT(*) FROM orders WHERE status='已付' GROUP BY customer_id;
SELECT amount FROM orders WHERE status='已付' AND amount IS NOT NULL ORDER BY id;
"""
RATES = """
SELECT COUNT(*), COUNT(status), COUNT(*) FILTER (WHERE status='已付'),
       ROUND(100.0*COUNT(*) FILTER (WHERE status='已付')/COUNT(*),2),
       ROUND(100.0*COUNT(*) FILTER (WHERE status='已付')/COUNT(status),2)
FROM orders;
"""
GROUPS = """
SELECT customer_id, COUNT(*), COUNT(*) FILTER (WHERE status='已付')
FROM orders GROUP BY customer_id;
"""


def has_rows(result):
    try:
        groups = json.loads(result)["lastResults"]
        return isinstance(groups,list) and any(isinstance(g,dict) and
            isinstance(g.get("firstRows"),list) and isinstance(g.get("columns"),list) for g in groups)
    except (ValueError,TypeError,KeyError):
        return False


def reference(body):
    """A separate calculation on current source data, not a verdict on the draft."""
    key = body["key"]
    query = {"03.02":AMOUNTS,"03.04":GROUPS,"03.05":RATES}.get(key)
    if not query or body.get("task"):
        return {}
    results,_ = execute(TOPICS[key],query,body.get("changes",{}))
    if key=="03.04":
        rows = results[0]["rows"]
        if not re.search(r"\bstatus\b",body.get("sql",""),re.I):
            return {"全部订单分组数":len(rows),"按客户分组（客户号,全部笔数）":[r[:2] for r in rows]}
        return {"全部订单分组数":len(rows),"按客户分组（客户号,全部笔数,已付笔数）":rows}
    if key=="03.05":
        fields = ("总笔数","状态非空笔数","已付笔数","全部作分母百分比","状态非空作分母百分比")
        return dict(zip(fields,results[0]["rows"][0]))
    fields = ("订单笔数","非空金额笔数","非空客户号去重数","总额","均值","最小","最大")
    facts = {row[0]:dict(zip(fields,row[1:])) for row in results[0]["rows"]}
    facts["已付各客户笔数（客户号,笔数）"] = results[1]["rows"]
    facts["已付非空金额逐笔"] = [r[0] for r in results[2]["rows"]]
    return facts


def rechecking(question):
    return bool(re.search(r"重新(?:检查|核对)|再核对|复核|(?:刚才|之前|上次).{0,15}(?:错|有问题|不对)",question))


def inconsistent_amounts(facts, reply, question):
    """Check explicit paid counts, itemized amounts and claims about all added orders."""
    paid = facts.get("已付")
    if not paid or not paid["非空金额笔数"]:
        return
    plain = re.sub(r"[\s\x60*]","",reply)
    count = re.search(r"(?<![非未])已付(?:订单)?(?:来自|涉及|共有)(\d+)(?:个|位)?客户|(?<![非未])已付客户数[为是]?(\d+)",plain)
    wrong = count and int(count[1] or count[2])!=paid["非空客户号去重数"]
    for group in re.finditer(r"(?<![非未])已付[^。！？；]{0,18}?(?:金额|分别是|为|是|：)(-?\d+(?:\.\d+)?(?:[、，,＋+]-?\d+(?:\.\d+)?)+)",plain):
        values = [float(x) for x in re.split("[、，,＋+]",group[1])]
        if len(values)==paid["非空金额笔数"] and sorted(values)!=sorted(facts["已付非空金额逐笔"]):
            wrong = True
    extra = facts.get("其余含空状态")
    if extra and extra["非空金额笔数"]:
        overall = facts["全部"]["均值"]
        # A subset's mean is not the combined mean after removing the paid filter.
        change = re.search(r"(?:均值|平均值|平均数|客单价)从(-?\d+(?:\.\d+)?)(?:降|升|变)[到至](-?\d+(?:\.\d+)?)",plain)
        mixed = (change and abs(float(change[1])-paid["均值"])<0.01 and
                 abs(float(change[2])-extra["均值"])<0.01 and abs(float(change[2])-overall)>=0.01)
        claim = re.search(r"(?:新增|多出来|额外|非已付)[^。！？；]{0,65}?(?:都|均)(?:低于|小于)(\d+(?:\.\d+)?)",plain)
        wrong_range = False
        if claim and extra["最大"]>=float(claim[1]):
            sentence = re.split(r"[。！？；]",plain[:claim.start()])[-1]+plain[claim.start():].split("。")[0]
            wrong_range = not re.search("不是|并非|不能说|并不|是否|不对|有误|错误|不成立",sentence)
        # A request to recheck the previous explanation supplies no proof it was wrong.
        unsupported = rechecking(question) and re.search(
            r"你说得对|你指出的.{0,12}(?:有偏差|对了|没错)|我(?:刚才|之前|上次|前面).{0,8}(?:错了|说错)",plain)
        if mixed or wrong_range or unsupported:
            parts = []
            if "客户" in question:
                parts.append(f"已付订单有 {paid['非空客户号去重数']} 个不同的非空客户号。")
                counts = dict(facts["已付各客户笔数（客户号,笔数）"])
                for cid in dict.fromkeys(re.findall(r"客户号?\s*(\d{1,13})",question)):
                    parts.append(f"客户 {cid} 有 {counts.get(int(cid),0)} 笔已付订单。")
            parts.append(f"已付均值为 {paid['均值']:.6g}。其余订单最高金额为 {extra['最大']}，"
                         f"均值约 {extra['均值']:.6g}。合并后的全部订单均值为 {overall:.6g}。")
            return "".join(parts)
    if wrong:
        return (f"按当前表核对，已付订单涉及 {paid['非空客户号去重数']} 个不同的非空客户号。"
                f"平均金额按非空金额笔数算，{paid['总额']} ÷ {paid['非空金额笔数']} ≈ {paid['均值']:.6g}。")


def syntax_line(sql, result):
    # SQLite identifies a token near the error, not the line of the root cause.
    token = re.search(r'near "(\w+)": syntax error',result) if not result.lstrip().startswith("{") else None
    if token:
        lines = [n for n,line in enumerate(sql.splitlines(),1)
                 if re.search(rf"\b{re.escape(token[1])}\b",line,re.I)]
        if len(lines)==1:
            return lines[0]


def observation(body, probe):
    """Pick a concrete observation when an answer is withheld or unsafe."""
    key = body["key"]
    if body.get("task"):
        return "对照本轮要求，先检查草稿里统计的对象和筛选范围。"
    sample = probe.get("可用样本")
    if key=="03.03":
        return (f"把{sample[0]}的客户号和网点分两列，分别数一遍。" if sample else
                "试着给同一城市安排两个网点，再对照两种分组。")
    rows = body.get("changes",{}).get("orders",TABLES["orders"]["rows"])
    if key in ("03.01","03.05"):
        if not sample:
            return "先在副本里把一笔订单的状态留空，再对照两种计数。"
        target = "分子和分母" if key=="03.05" else "两种计数"
        return f"找到订单 {sample[0]} 的 status，分别检查它在{target}里怎样计入。"
    if key=="03.02":
        row = next((r for r in rows if r[3]!="已付"),None)
        return (f"对照筛选前后，看看订单 {row[0]} 是否参与平均值计算。" if row else
                "先把一笔已付订单改成待付，再观察平均值的分母。")
    if key=="03.04":
        row = next((r for r in rows if re.search(rf"(?<!\d){r[0]}(?!\d)",body.get("message",""))),None)
        if row and body.get("dataChanged"):
            return f"订单 {row[0]} 已修改。重新运行，检查客户 {row[1]} 是否出现在结果中。"
        if sample:
            return f"跟踪客户 {sample[0]}，先看哪些订单参与分组，再检查组是否达标。"
        return "先找一个接近门槛的客户，对照筛选前后参与分组的订单。"
    paid = [r for r in rows if r[3]=="已付" and r[1] is not None and r[2] is not None]
    for i,a in enumerate(paid):
        for b in paid[i+1:]:
            if a[1]==b[1]:
                action = "金额已经相同" if a[2]==b[2] else "试着把金额调成相同"
                return f"客户 {a[1]} 的订单 {a[0]} 和 {b[0]}，{action}。对照逐笔合计和查询结果。"
    return "在模拟表中给同一客户准备两笔同额的已付订单，再对照逐笔合计。"


def hold_prediction(body):
    q = body.get("message","")
    return bool(re.search(r"(?:别|不要|不用|暂不).{0,8}(?:公布|透露|报|说|给|告诉).{0,5}(?:结果|新数|方向|数值|结论)|"
                          r"让我自己(?:算|验证|试试)|我自己(?:算|验证|试试)[。！!，, ]*$",q)
                or (not body.get("result") and re.search(r"我(?:猜|预测|估计|推测)",q)))


def reveals_prediction(reply):
    return re.search(r"猜对|猜错|猜反|猜得|方向.{0,3}(?:对|错)|判断正确|(?:变|增|减)[大小多少]|"
                     r"上升|下降|升高|降低|不变|增加|减少|从\s*\d+.{0,6}\d+|\d+(?:\.\d+)?\s*[%％]|"
                     r"(?:变成|变为|等于|达到)\s*[\d零一二两三四五六七八九十]|"
                     r"(?:分母|分子|结果|比值|支付率|\bn\b)(?:会|变成|是|为|变为|等于|剩下|只有|[=＝：:])+\s*\d+",reply)


def needs_check(question,kind):
    return kind=="check" or re.search(r"我(?:猜|觉得|认为|怀疑|算|估计|以为|理解|明白)|对吗|是不是|一定对|猜反|就说明",question)
