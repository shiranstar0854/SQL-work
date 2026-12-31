"""Bounded, reproducible SQLite exercises. Never execute SQL to generate fixtures."""
from collections import Counter
from datetime import date, timedelta
import re
import sqlite3
import time

SUPPORTED = {"01.10","02.07","03.06","04.08","05.07","06.07","12.05"}
MAX_CASES = 15
MAX_REDUCTIONS = 32
DEEP_SECONDS = 2.5


def mutations(key, data):
    """Each candidate is a fresh change relative to the same course snapshot."""
    def append(name, *rows):
        return {**data,name:data[name]+list(rows)}

    def replace(name, index, field, value):
        rows = data[name].copy()
        rows[index] = rows[index].copy()
        rows[index][field] = value
        return {**data,name:rows}

    if key=="01.10":
        rows = data["customers"]
        first = next(r for r in rows if r[2]=="杭州")
        cid = max(r[0] for r in rows)+1
        for label,city,balance in [
            ("同名同额新客户","杭州",first[4]),("零余额客户","杭州",0),
            ("异地高余额","宁波",max(r[4] for r in rows)+1),
            ("同城更高余额","杭州",first[4]+1),("城市未登记",None,first[4])]:
            yield label,append("customers",[cid,first[1],city,"新城支行",balance])
        yield "没有杭州客户",{"customers":[r for r in rows if r[2]!="杭州"]}
        yield "最低余额并列",append("customers",[cid,"刘云","杭州","城东支行",min(r[4] for r in rows if r[2]=="杭州")])
    elif key in ("02.07","03.06","04.08","06.07"):
        rows = data["orders"]
        oid = max(r[0] for r in rows)+1
        first = next(r for r in rows if r[3]=="已付")
        cid,amount,day = first[1],first[2],date.fromisoformat(first[4])
        def order(value, owner=cid, status="已付", when=day):
            return append("orders",[oid,owner,value,status,when.isoformat()])

        if key=="02.07":
            for value in (499,500,501,0,1,1000,max(r[2] for r in rows)+1):
                yield f"新增金额 {value}",order(value)
            yield "新订单缺失金额",order(None)
            yield "取消订单也要分类",order(501,status="取消")
        elif key=="03.06":
            yield "同一客户跨年度付款",order(amount*2,when=date(day.year+1,1,2))
            yield "同日多笔付款",order(amount+1)
            yield "金额相同但状态不同",order(amount,status="待付")
            yield "已付客户仅有零元订单",order(0,owner=max(r[1] for r in rows)+1)
            yield "同一客户三笔同额",append("orders",[oid,cid,amount,"已付",first[4]],[oid+1,cid,amount,"已付",first[4]])
            yield "已付金额未登记",order(None)
            yield "只有取消和待付订单",{"orders":[r for r in rows if r[3] in ("取消","待付")]}
            yield "另一位客户多笔已付",order(amount,owner=next(r[1] for r in rows if r[1]!=cid))
        elif key=="04.08":
            customers = data["customers"]
            missing = [c for c in customers if c[0] not in {r[1] for r in rows}]
            owner = missing[-1][0]
            for label,value,state in [("有订单但金额为空",None,"待付"),("只有取消订单",amount,"取消"),
                                      ("只有零元订单",0,"已付"),("有订单但状态为空",amount,None)]:
                yield label,order(value,owner,state)
            yield "所有客户均有订单",append("orders",*[
                [oid+i,c[0],amount,"已付",first[4]] for i,c in enumerate(missing)])
            yield "新增同名未下单客户",append("customers",[max(c[0] for c in customers)+1,*missing[0][1:]])
            yield "全部订单暂未关联",{"customers":customers,"orders":[[oid,None,amount,"待付",first[4]]]}
        else:
            yield "同日增加订单",order(amount+1)
            yield "新增更早订单",order(amount,when=day-timedelta(days=1))
            yield "次年第一笔",order(1,when=date(day.year+1,1,1))
            yield "同日订单金额逆序",order(0)
            yield "同日三笔并列",append("orders",[oid,*first[1:]],[oid+1,*first[1:]])
            yield "另一客户同日下单",order(amount,owner=rows[2][1])
            yield "单笔订单",{"orders":[first]}
    elif key=="05.07":
        books,bank = data["books"],data["bank"]
        uid = max(r[0] for r in books+bank)+1
        yield "两边编号相同金额不同",{"books":books,"bank":[[i,v+1] for i,v in books]}
        yield "仅总账新增同额流水",append("books",[uid,bank[0][1]])
        yield "仅银行新增流水",append("bank",[uid,books[-1][1]])
        yield "总账新流水金额为空",append("books",[uid,None])
        yield "总账较小编号缺口",append("books",[min(r[0] for r in books+bank)-1,0])
        yield "已匹配流水金额为空",replace("bank",0,1,None)
        yield "两边完全没有共同编号",{"books":books,"bank":[[uid,bank[0][1]]]}
    elif key=="12.05":
        quota = data["budgets"][0][1]
        delta = data["budgets"][0][2]-quota
        for label,limit,spent in [("超支一元",quota,quota+1),("结余一元",quota,quota-1),
                ("刚好用完",quota,quota),("零预算超支一元",0,1),("并列但预算不同",1,delta+1),
                ("支出未填",quota,None),("超支额超过原最高值",quota,quota+delta+1)]:
            yield label,append("budgets",["人事部",limit,spent])
        yield "所有部门均未超支",{"budgets":[[n,q,q] for n,q,_ in data["budgets"]]}


def boundaries(data, sql):
    # Only read integer literals, never interpolate a fragment of the draft into SQL.
    for name,(field,index) in {"customers":("balance",4),"orders":("amount",2),
                               "budgets":("spent",2),"books":("amount",1)}.items():
        if name not in data:
            continue
        pattern = rf"\b{field}\s*(?:<>|[<>!=]=?|between\s+)\s*(\d{{1,10}})\b"
        for match in re.finditer(pattern,sql,re.I):
            limit = int(match[1])
            for value in (limit,limit-1,limit+1):
                if value<0 or value==data[name][0][index]:
                    continue
                rows = data[name].copy()
                rows[0] = rows[0].copy()
                rows[0][index] = value
                yield f"草稿边界 · {name}.{field} = {value}",{**data,name:rows}


def omissions(current):
    """Remove one actual record at a time, without creating orphaned orders."""
    for name,rows in current.items():
        if len(rows)<2:
            continue
        for index in dict.fromkeys((0,len(rows)-1)):
            if name=="customers" and any(r[1]==rows[index][0] for r in current.get("orders",[])):
                continue
            yield f"当前样本 · 移除 {name} 第 {index+1} 行",{
                **current,name:rows[:index]+rows[index+1:]}


def scenarios(key, data, sql, current):
    # SQL hints prioritize cases. Only differences in actual execution affect the verdict.
    priorities = [(r"strftime|substr|year","跨年度"),(r"count\s*\(","金额为空"),
                  (r"distinct","同额"),(r"rank\s*\(","同日"),(r"null","为空")]
    labels = [label for pattern,label in priorities if re.search(pattern,sql,re.I)]
    cases = list(mutations(key,data))
    cases.extend(omissions(current))
    for label,sample in boundaries(data,sql):
        if len(cases)>=MAX_CASES:
            break
        if not any(other==sample for _,other in cases):
            cases.append((label,sample))
    cases.sort(key=lambda case: not any(word in case[0] for word in labels))
    return cases[:MAX_CASES]


def size(data):
    return sum(map(len,data.values()))


def category(actual, expected):
    if actual.get("columns")!=expected["columns"]:
        return "columns"
    rows, target = actual["rows"], expected["rows"]
    if len(rows)!=len(target):
        return "extra" if len(rows)>len(target) else "missing"
    return "order" if Counter(rows)==Counter(target) else "values"


def first_difference(actual, expected):
    """For an explicit replay, return just the first differing output, never SQL."""
    if actual.get("columns")!=expected["columns"]:
        return dict(label="列名与顺序",actual=actual.get("columns"),expected=expected["columns"])
    rows,target = actual["rows"],expected["rows"]
    index = next((i for i,(a,b) in enumerate(zip(rows,target)) if a!=b),min(len(rows),len(target)))
    return dict(label=f"第 {index+1} 行",actual=rows[index] if index<len(rows) else None,
                expected=target[index] if index<len(target) else None)


def reduce_case(data, kind, evaluate, until):
    """Greedy row removal. Keep each table runnable and preserve the type of failure."""
    calls = 0
    while calls < MAX_REDUCTIONS:
        before = size(data)
        for name in reversed(data):
            for i in reversed(range(len(data[name]))):
                if len(data[name])<=1:
                    break
                if calls>=MAX_REDUCTIONS or time.monotonic()>=until:
                    return data,False
                row = data[name][i]
                if name=="customers" and any(r[1]==row[0] for r in data.get("orders",[])):
                    continue
                trial = {**data,name:data[name][:i]+data[name][i+1:]}
                calls += 1
                try:
                    if evaluate(trial).get("mismatch")==kind:
                        data = trial
                except (ValueError,sqlite3.Error):
                    # Never replace a result discrepancy with a query error.
                    continue
        if size(data)==before:
            return data,True
    return data,False


def verify(output, key, sql, base, changes, evaluate, failure, until, *, samples=None):
    """Keep the three original checks separate. Stop searching at the first witness."""
    dynamic = []
    output["dynamic"] = dynamic
    if not failure:
        current = {name:changes.get(name,rows) for name,rows in base.items()}
        for label,sample in (scenarios(key,base,sql,current) if samples is None else samples):
            try:
                case = evaluate(sample)
            except (ValueError,sqlite3.Error) as exc:
                case = dict(passed=False,feedback=str(exc))
            item = dict(label=label,passed=case["passed"],feedback=case["feedback"])
            dynamic.append(item)
            if not case["passed"]:
                failure = item,sample,case.get("mismatch")
                break
    if not failure:
        n = len(output["checks"])
        extra = f" · 动态 {len(dynamic)}/{len(dynamic)}" if dynamic else ""
        output.update(passed=True,verdict="clear",
                      feedback=f"基础 {n}/{n}{extra}　已测样本中未发现反例。")
        return
    item,sample,kind = failure
    if kind:
        output["mismatch"] = kind
    output.update(passed=False,verdict="found" if kind else "error",
                  feedback=("发现反例" if kind else "执行异常")+" · "+item["label"]+" · "+item["feedback"])
    data = {name:sample.get(name,rows) for name,rows in base.items()}
    witness = dict(label=item["label"],data=data,before=size(data),complete=False)
    output["witness"] = witness
    if kind:
        try:
            smaller,complete = data,False
            if key[:2] not in ("07","08","09","10","11") and "staff" not in data:
                smaller,complete = reduce_case(data,kind,evaluate,until)
            # Never claim a smaller witness unless it still reproduces the failure.
            result = evaluate(smaller)
            if result.get("mismatch")==kind:
                witness.update(data=smaller,complete=complete)
                witness["baseline"] = dict(results=result["results"],passed=False,feedback=result["feedback"])
        except (TimeoutError,ValueError,sqlite3.Error):
            # Reduction is optional. The full failed input is already a witness.
            pass
