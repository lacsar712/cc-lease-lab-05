from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.db import 连接

建表 = """
CREATE TABLE IF NOT EXISTS 用户 (
  账号 TEXT PRIMARY KEY,
  密码哈希 TEXT NOT NULL,
  角色 TEXT NOT NULL DEFAULT '管理员'
);
CREATE TABLE IF NOT EXISTS 租账规 (
  键 TEXT PRIMARY KEY,
  值 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 资源池 (
  池键 TEXT PRIMARY KEY,
  名称 TEXT NOT NULL,
  容量 INTEGER NOT NULL DEFAULT 100,
  已占 INTEGER NOT NULL DEFAULT 0,
  启用 INTEGER NOT NULL DEFAULT 1,
  说明 TEXT NOT NULL DEFAULT '',
  拒申原因 TEXT NOT NULL DEFAULT '',
  拒申次数 INTEGER NOT NULL DEFAULT 0,
  更新时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 租约 (
  租约号 TEXT PRIMARY KEY,
  池键 TEXT NOT NULL,
  租户 TEXT NOT NULL,
  状态 TEXT NOT NULL DEFAULT '待生效',
  申领时 TEXT NOT NULL,
  生效时 TEXT NOT NULL DEFAULT '',
  到期时刻 TEXT NOT NULL,
  续约次数 INTEGER NOT NULL DEFAULT 0,
  更新时 TEXT NOT NULL,
  FOREIGN KEY (池键) REFERENCES 资源池(池键)
);
CREATE TABLE IF NOT EXISTS 心跳 (
  心跳号 TEXT PRIMARY KEY,
  租约号 TEXT NOT NULL,
  时刻 TEXT NOT NULL,
  结果 TEXT NOT NULL DEFAULT '成功',
  延迟毫秒 INTEGER NOT NULL DEFAULT 0,
  说明 TEXT NOT NULL DEFAULT '',
  FOREIGN KEY (租约号) REFERENCES 租约(租约号)
);
CREATE TABLE IF NOT EXISTS 回收匣 (
  回收号 TEXT PRIMARY KEY,
  租约号 TEXT NOT NULL,
  池键 TEXT NOT NULL,
  租户 TEXT NOT NULL,
  原因 TEXT NOT NULL DEFAULT '到期未续',
  状态 TEXT NOT NULL DEFAULT '待回收',
  入匣时 TEXT NOT NULL,
  处置时 TEXT NOT NULL DEFAULT '',
  FOREIGN KEY (租约号) REFERENCES 租约(租约号),
  FOREIGN KEY (池键) REFERENCES 资源池(池键)
);
CREATE TABLE IF NOT EXISTS 互证报告 (
  报告号 INTEGER PRIMARY KEY AUTOINCREMENT,
  时刻 TEXT NOT NULL,
  结论 TEXT NOT NULL,
  差异摘要 TEXT NOT NULL DEFAULT '',
  租约总数 INTEGER NOT NULL,
  生效中数 INTEGER NOT NULL,
  待回收数 INTEGER NOT NULL,
  池已占合计 INTEGER NOT NULL,
  是否对齐 INTEGER NOT NULL,
  停用拒申影子数 INTEGER NOT NULL DEFAULT 0,
  切流轨摘要 TEXT NOT NULL DEFAULT '',
  影子轨摘要 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 停用切流册 (
  流水号 INTEGER PRIMARY KEY AUTOINCREMENT,
  时刻 TEXT NOT NULL,
  动作 TEXT NOT NULL,
  池键 TEXT NOT NULL,
  池启用 INTEGER NOT NULL,
  租约号 TEXT NOT NULL DEFAULT '',
  租户 TEXT NOT NULL DEFAULT '',
  拒因 TEXT NOT NULL DEFAULT '',
  详情 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 停用影子归档 (
  影子号 INTEGER PRIMARY KEY AUTOINCREMENT,
  时刻 TEXT NOT NULL,
  租约号 TEXT NOT NULL,
  池键 TEXT NOT NULL,
  租户 TEXT NOT NULL,
  拟落状态 TEXT NOT NULL,
  影子状态 TEXT NOT NULL DEFAULT '拒申影子',
  拒因 TEXT NOT NULL,
  来源 INTEGER NOT NULL,
  只读 INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS 互证旁证轨 (
  旁证号 INTEGER PRIMARY KEY AUTOINCREMENT,
  报告号 INTEGER NOT NULL,
  轨 TEXT NOT NULL,
  条数 INTEGER NOT NULL DEFAULT 0,
  摘要 TEXT NOT NULL DEFAULT '',
  只读 INTEGER NOT NULL DEFAULT 0,
   FOREIGN KEY (报告号) REFERENCES 互证报告(报告号)
);
CREATE TABLE IF NOT EXISTS 操作留痕 (
  编号 INTEGER PRIMARY KEY AUTOINCREMENT,
  时刻 TEXT NOT NULL,
  操作 TEXT NOT NULL,
  租约号 TEXT NOT NULL DEFAULT '',
  池键 TEXT NOT NULL DEFAULT '',
  详情 TEXT NOT NULL DEFAULT ''
);
"""


def _补列(conn) -> None:
    """旧库补列：CREATE TABLE IF NOT EXISTS 不会给既有表加列。"""
    需 = [
        ("资源池", "拒申原因", "TEXT NOT NULL DEFAULT ''"),
        ("资源池", "拒申次数", "INTEGER NOT NULL DEFAULT 0"),
        ("互证报告", "停用拒申影子数", "INTEGER NOT NULL DEFAULT 0"),
        ("互证报告", "切流轨摘要", "TEXT NOT NULL DEFAULT ''"),
        ("互证报告", "影子轨摘要", "TEXT NOT NULL DEFAULT ''"),
    ]
    for 表, 列, 定义 in 需:
        已有 = {r["name"] for r in conn.execute(f"PRAGMA table_info({表})").fetchall()}
        if 列 not in 已有:
            conn.execute(f"ALTER TABLE {表} ADD COLUMN {列} {定义}")


def 此刻() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _留痕(conn, 操作: str, 租约号: str = "", 池键: str = "", 详情: str = "") -> None:
    conn.execute(
        "INSERT INTO 操作留痕(时刻,操作,租约号,池键,详情) VALUES (?,?,?,?,?)",
        (此刻(), 操作, 租约号, 池键, 详情),
    )


def 初始化库() -> None:
    conn = 连接()
    try:
        conn.executescript(建表)
        _补列(conn)
        n = conn.execute("SELECT COUNT(*) FROM 用户").fetchone()[0]
        if n == 0:
            conn.execute(
                "INSERT INTO 用户(账号,密码哈希,角色) VALUES (?,?,?)",
                ("admin", "123456", "管理员"),
            )
            规 = [
                ("默认租期分钟", "120"),
                ("心跳宽限分钟", "15"),
                ("回收策略", "到期进匣待处置"),
                ("允许超额申领", "0"),
            ]
            for 键, 值 in 规:
                conn.execute("INSERT INTO 租账规(键,值) VALUES (?,?)", (键, 值))
            t0 = datetime.now(timezone.utc)
            def iso(dt):
                return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

            池们 = [
                ("pool-compute", "计算槽池", 64, 12, 1, "GPU 切片共享池"),
                ("pool-storage", "对象存储池", 200, 45, 1, "温存桶配额"),
                ("pool-net", "出口带宽池", 80, 30, 1, "跨区带宽租约"),
                ("pool-db", "只读连接池", 32, 8, 1, "分析库连接"),
                ("pool-msg", "消息主题池", 120, 0, 0, "维护中暂禁申领"),
            ]
            for 池键, 名称, 容量, 已占, 启用, 说明 in 池们:
                conn.execute(
                    """INSERT INTO 资源池(池键,名称,容量,已占,启用,说明,更新时)
                       VALUES (?,?,?,?,?,?,?)""",
                    (池键, 名称, 容量, 已占, 启用, 说明, iso(t0)),
                )

            租约样 = [
                (
                    "ls-active-01",
                    "pool-compute",
                    "team-ml",
                    "生效中",
                    iso(t0 - timedelta(hours=2)),
                    iso(t0 - timedelta(hours=2)),
                    iso(t0 + timedelta(hours=1)),
                    2,
                ),
                (
                    "ls-wait-02",
                    "pool-storage",
                    "team-etl",
                    "待生效",
                    iso(t0 - timedelta(minutes=30)),
                    "",
                    iso(t0 + timedelta(hours=3)),
                    0,
                ),
                (
                    "ls-renew-03",
                    "pool-net",
                    "svc-gateway",
                    "已续约",
                    iso(t0 - timedelta(days=1)),
                    iso(t0 - timedelta(days=1)),
                    iso(t0 + timedelta(minutes=40)),
                    5,
                ),
                (
                    "ls-over-04",
                    "pool-db",
                    "biz-report",
                    "生效中",
                    iso(t0 - timedelta(hours=5)),
                    iso(t0 - timedelta(hours=5)),
                    iso(t0 - timedelta(minutes=20)),
                    1,
                ),
            ]
            for row in 租约样:
                conn.execute(
                    """INSERT INTO 租约(租约号,池键,租户,状态,申领时,生效时,到期时刻,续约次数,更新时)
                       VALUES (?,?,?,?,?,?,?,?,?)""",
                    (*row, iso(t0)),
                )

            conn.execute(
                """INSERT INTO 心跳(心跳号,租约号,时刻,结果,延迟毫秒,说明) VALUES (?,?,?,?,?,?)""",
                (
                    "hb-0001",
                    "ls-active-01",
                    iso(t0 - timedelta(minutes=5)),
                    "成功",
                    42,
                    "定时续约",
                ),
            )
            conn.execute(
                """INSERT INTO 心跳(心跳号,租约号,时刻,结果,延迟毫秒,说明) VALUES (?,?,?,?,?,?)""",
                (
                    "hb-0002",
                    "ls-renew-03",
                    iso(t0 - timedelta(minutes=2)),
                    "成功",
                    38,
                    "宽限内续命",
                ),
            )
            conn.execute(
                """INSERT INTO 租约(租约号,池键,租户,状态,申领时,生效时,到期时刻,续约次数,更新时)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    "ls-old-99",
                    "pool-compute",
                    "team-legacy",
                    "生效中",
                    iso(t0 - timedelta(days=2)),
                    iso(t0 - timedelta(days=2)),
                    iso(t0 - timedelta(hours=8)),
                    0,
                    iso(t0 - timedelta(hours=6)),
                ),
            )
            conn.execute(
                """INSERT INTO 回收匣(回收号,租约号,池键,租户,原因,状态,入匣时,处置时) VALUES (?,?,?,?,?,?,?,?)""",
                (
                    "rc-9001",
                    "ls-old-99",
                    "pool-compute",
                    "team-legacy",
                    "心跳超时",
                    "待回收",
                    iso(t0 - timedelta(hours=6)),
                    "",
                ),
            )
            conn.execute(
                """INSERT INTO 互证报告(时刻,结论,差异摘要,租约总数,生效中数,待回收数,池已占合计,是否对齐) VALUES (?,?,?,?,?,?,?,?)""",
                (
                    iso(t0 - timedelta(hours=1)),
                    "池占用与生效租约基本一致",
                    "消息主题池禁用但无生效租约",
                    4,
                    2,
                    1,
                    95,
                    1,
                ),
            )
            _留痕(conn, "系统播种", 详情="初始资源池与样例租约")
            # 初始即停用的池：补一条基线指纹进切流册，令停用设置与互证有据可查
            for 池键, _名称, _容量, _已占, 启用, _说明 in 池们:
                if 启用 == 0:
                    conn.execute(
                        """INSERT INTO 停用切流册(时刻,动作,池键,池启用,拒因,详情)
                           VALUES (?,?,?,?,?,?)""",
                        (iso(t0), "停用指纹", 池键, 0, "", "系统播种即停用"),
                    )
        conn.commit()
    finally:
        conn.close()