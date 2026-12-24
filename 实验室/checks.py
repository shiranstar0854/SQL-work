"""Small, reproducible counterexamples. All changes apply to fresh course fixtures."""
from collections import Counter

# Each variant changes one field of a course row. Row numbers here are 1-based.
# Chapter 7 probes the table the learner created instead of unrelated input rows.
CASES = {
    "01.10":[("同额排序","customers",2,"balance",12800),("异地同名","customers",4,"city","南京")],
    "02.07":[("临界金额","orders",1,"amount",499),("缺失金额","orders",3,"amount",None)],
    "03.06":[("同一客户两笔同额","orders",1,"amount",500),("客户只剩未付订单","orders",5,"status","待付")],
    "04.08":[("订单未绑定客户","orders",3,"customer_id",None),("同名客户分别下单","orders",4,"customer_id",4)],
    "05.07":[("总账新增缺口","bank",2,"id",7),("缺口补齐","bank",3,"id",4)],
    "06.07":[("日期与编号逆序","orders",1,"day","2026-12-30"),("同日订单","orders",1,"day","2026-12-02")],
    "07.05":[("零金额",None,2,"amount",0),("其他负金额",None,2,"amount",-27)],
    "08.05":[("同额的其他订单","orders",2,"amount",100),("冲正前状态改变","orders",1,"status","待付")],
    "09.04":[("转出方余额改变","customers",1,"balance",2680),("转入方余额改变","customers",2,"balance",9000)],
    "10.05":[("新增已付订单","orders",3,"status","已付"),("撤销已付状态","orders",1,"status",None)],
    "11.04":[("同名客户变更城市","customers",4,"city","宁波"),("未登记城市","customers",2,"city",None)],
    "12.05":[("零预算零支出","budgets",4,"spent",0),("同额部门排序","budgets",2,"spent",11500)],
}


def variants(key, tables):
    for label,table,n,field,value in CASES[key]:
        if table is None:
            yield label,f"在 entries 尝试插入 (2, {value})",{},value
            continue
        spec = tables[table]
        rows = [row.copy() for row in spec["rows"]]
        column = spec["fields"].index(field)
        before = rows[n-1][column]
        rows[n-1][column] = value
        change = f"{table} 第 {n} 行 · {field} 从 {before} 改为 {value if value is not None else 'NULL'}"
        yield label,change,{table:rows},None


def difference(actual, expected, *, ordered=True, headers=True):
    """Return a hint about the first discrepancy without disclosing the reference output."""
    if "rows" not in actual:
        return "缺少查询结果，请检查最后一条语句。"
    columns = actual["columns"]
    if len(columns)!=len(expected["columns"]):
        return f"返回了 {len(columns)} 列，题目要求 {len(expected['columns'])} 列。"
    if headers and columns!=expected["columns"]:
        i = next(i for i,c in enumerate(columns) if c!=expected["columns"][i])
        return f"第 {i+1} 列「{columns[i]}」与要求不符，请核对列名和列顺序。"
    rows, target = actual["rows"],expected["rows"]
    if rows==target:
        return ""
    extra = Counter(rows)-Counter(target)
    missing = Counter(target)-Counter(rows)
    if not extra and not missing:
        if not ordered:
            return ""
        pos = next(i for i,(a,b) in enumerate(zip(rows,target),1) if a!=b)
        return f"记录内容一致，从第 {pos} 行起顺序有偏差。检查排序方向和并列条件。"
    if len(rows)!=len(target):
        clue = "有记录重复出现。" if any(rows.count(row)>1 for row in extra) else ""
        return f"返回 {len(rows)} 行，要求 {len(target)} 行。{clue}核对筛选和分组范围。"
    row = next(iter(extra))
    # Only identify a single cell when the key unambiguously identifies both rows.
    same = [r for r in target if r[0]==row[0]]
    if len(same)==1 and sum(r[0]==row[0] for r in rows)==1:
        i = next(i for i,x in enumerate(row) if x!=same[0][i])
        return f"「{columns[0]}」为 {row[0]} 的记录中，「{columns[i]}」有偏差。"
    return f"行数一致，结果中有 {sum(extra.values())} 条记录未匹配，先核对第 {rows.index(row)+1} 行。"
