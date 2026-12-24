"""Small, independent fixtures for the optional lesson checks and tutor variants."""


def samples(key, base):
    chapter = key[:2]

    def add(name,*rows):
        return {**base,name:base[name]+list(rows)}

    def change(name,index,col,value):
        rows = base[name].copy()
        rows[index] = rows[index].copy()
        rows[index][col] = value
        return {**base,name:rows}

    if chapter=="07":
        if key=="07.02":
            # CHECK / UNIQUE / default probes run against the learner's new table.
            return
        if key=="07.04":
            yield "增加一笔同名发票",add("invoices",["华为",350])
        elif key=="07.01":
            yield "仅保留账户持有人",{"customers":base["customers"][:1]}
        else:
            yield "只保留目标订单",{"orders":base["orders"][:1]}
        return
    if chapter=="09":
        if key=="09.02":
            yield "已有额外账目",add("books",[7,990])
        else:
            yield "目标客户的期初余额变化",change("customers",0 if key=="09.01" else 1,4,3275)
        return
    if chapter=="10":
        yield "新增同日订单" if "orders" in base else "同城新客户", (
            add("orders",[109,1,500,"已付","2026-12-02"]) if "orders" in base else
            add("customers",[7,"余晴","杭州","滨江支行",12801]))
        return
    if "invoices" in base:
        yield "提取额包含小数",add("invoices",["远山",9347])
        yield "同一供应商两笔不同金额",add("invoices",["华为",1])
        yield "两笔金额相同",add("invoices",["新月",8500])
    if "customers" in base:
        yield "同城新增网点与并列余额",add("customers",[7,"陈晨","杭州","城南支行",12800])
        yield "异地同名客户",add("customers",[8,"林悦","苏州","高新支行",12801])
        yield "余额恰好在分界附近",change("customers",0,4,12799)
    if "orders" in base:
        yield "原先未下单的客户有两笔同额订单",add("orders",
            [109,4,500,"已付","2026-12-02"],[110,4,500,"已付","2026-12-02"])
        yield "同一客户的状态缺失",add("orders",[109,1,501,None,"2026-12-02"])
        yield "编号靠后但日期更早",add("orders",[109,2,99,"待付","2026-12-01"])
        yield "月末临界记录",add("orders",[109,1,900,"取消","2026-12-31"])
        yield "没有已付订单",{"orders":[[i,c,a,"待付" if s=="已付" else s,d] for i,c,a,s,d in base["orders"]]}
        if chapter=="04":
            yield "未关联客户的订单",add("orders",[109,None,10,"已付","2026-12-02"])
            yield "新客户只有一笔金额为空的订单",add("orders",[109,6,None,"待付","2026-12-02"])
    if "books" in base:
        yield "总账多一笔同额流水",add("books",[7,120])
        if "bank" in base:
            yield "银行新增未匹配流水",add("bank",[7,360])
            yield "两边完全一致",{"books":base["books"],"bank":base["books"]}
        else:
            yield "原来没有编号 1",{"books":[r for r in base["books"] if r[0]!=1]}
    if "staff" in base:
        yield "组织树再加一层",add("staff",[7,"方远",6])
        yield "只有根节点",{"staff":base["staff"][:1]}
    if "events" in base:
        yield "同日重复登录",add("events",[1,"登录","2026-12-02"])
        yield "新用户跨月连续登录",add("events",[4,"登录","2026-12-31"],[4,"登录","2027-01-01"])
    if "ledger" in base:
        yield "一张凭证有多条同额借方",add("ledger",["A02","借",90])
        yield "只有贷方的新凭证",add("ledger",["A04","贷",50])
    if "budgets" in base:
        yield "预算和支出均为零",change("budgets",3,2,0)
        yield "需要四舍五入的比例",add("budgets",["人事部",3,2])
