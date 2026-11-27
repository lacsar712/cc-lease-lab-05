from __future__ import annotations

from app.db import 连接
from app.services import 校验, 说明


def _摘要(列表: list[str], 空: str) -> str:
    return "；".join(列表) if 列表 else 空


def 跑一次() -> dict:
    conn = 连接()
    try:
        # 读集分叉：现行业（租约表）只计合法租约；影子轨单独从只读归档取
        租约总数 = conn.execute("SELECT COUNT(*) FROM 租约").fetchone()[0]
        生效 = conn.execute(
            "SELECT COUNT(*) FROM 租约 WHERE 状态 IN ('生效中','已续约')"
        ).fetchone()[0]
        待回收 = conn.execute("SELECT COUNT(*) FROM 回收匣 WHERE 状态='待回收'").fetchone()[0]
        池已占合计 = conn.execute("SELECT COALESCE(SUM(已占),0) FROM 资源池").fetchone()[0]
        占用按租约 = conn.execute(
            "SELECT COUNT(*) FROM 租约 WHERE 状态 IN ('生效中','已续约','待生效')"
        ).fetchone()[0]
        影子 = conn.execute(
            """SELECT 影子号,租约号,池键,来源 FROM 停用影子归档
               WHERE 影子状态='拒申影子' ORDER BY 影子号"""
        ).fetchall()
        切流拒申 = conn.execute(
            """SELECT 流水号,池键,租约号,拒因 FROM 停用切流册
               WHERE 动作='拒申' ORDER BY 流水号"""
        ).fetchall()

        差异 = []
        if int(池已占合计) != int(占用按租约):
            差异.append(f"池已占合计 {池已占合计} 与未回收租约数 {占用按租约} 不一致")
        禁用池租约 = conn.execute(
            """SELECT l.租约号 FROM 租约 l JOIN 资源池 p ON l.池键=p.池键
               WHERE p.启用=0 AND l.状态 IN ('生效中','已续约')"""
        ).fetchall()
        if 禁用池租约:
            差异.append(
                "禁用池仍有生效租约: " + ",".join(r["租约号"] for r in 禁用池租约)
            )
        待生效过期 = conn.execute(
            """SELECT 租约号 FROM 租约 WHERE 状态='待生效'
               AND 到期时刻 < datetime('now')"""
        ).fetchall()
        if 待生效过期:
            差异.append("待生效但已过期: " + ",".join(r["租约号"] for r in 待生效过期))

        # 影子轨差异：拒申影子不得被读成合法待生效，须在报告中指名
        for r in 影子:
            差异.append(
                f"停用池拒申影子 {r['租约号']}（来源切流流水 {r['来源']}）未落为合法待生效"
            )

        对齐 = len(差异) == 0
        结论 = "租账互证通过" if 对齐 else "租账互证发现差异"
        摘要 = _摘要(差异, "资源池占用与租约台账一致")
        时刻 = 校验.此刻()

        # 两轨旁证，读引用分列：切流轨读切流册，影子轨读只读归档
        切流条 = [f"拒申流水 {r['流水号']} 池 {r['池键']} 租约 {r['租约号']}" for r in 切流拒申]
        影条 = [f"影子 {r['租约号']} 来源 {r['来源']} 只读归档" for r in 影子]
        切流摘要 = _摘要(切流条, "无停用拒申切流")
        影子摘要 = _摘要(影条, "无停用拒申影子")

        conn.execute(
            """INSERT INTO 互证报告(时刻,结论,差异摘要,租约总数,生效中数,待回收数,池已占合计,是否对齐,
               停用拒申影子数,切流轨摘要,影子轨摘要)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                时刻,
                结论,
                摘要,
                租约总数,
                生效,
                待回收,
                池已占合计,
                1 if 对齐 else 0,
                len(影子),
                切流摘要,
                影子摘要,
            ),
        )
        报告号 = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            """INSERT INTO 互证旁证轨(报告号,轨,条数,摘要,只读) VALUES (?,?,?,?,?)""",
            (报告号, "切流轨", len(切流拒申), 切流摘要, 0),
        )
        conn.execute(
            """INSERT INTO 互证旁证轨(报告号,轨,条数,摘要,只读) VALUES (?,?,?,?,?)""",
            (报告号, "影子轨", len(影子), 影子摘要, 1),
        )
        conn.execute(
            "INSERT INTO 操作留痕(时刻,操作,详情) VALUES (?,?,?)",
            (时刻, "跑租账互证", 摘要),
        )
        conn.commit()
        return {
            "报告号": 报告号,
            "时刻": 时刻,
            "结论": 结论,
            "差异摘要": 摘要,
            "是否全部对齐": 对齐,
            "租约总数": 租约总数,
            "生效中数": 生效,
            "待回收数": 待回收,
            "池已占合计": 池已占合计,
            "按租约计占用": 占用按租约,
            "待生效影子数": len(影子),
            "影子轨": "只读归档",
            "切流轨摘要": 切流摘要,
            "影子轨摘要": 影子摘要,
        }
    finally:
        conn.close()
