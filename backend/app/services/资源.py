from __future__ import annotations

from app.db import 连接, 写事务
from app.services import 校验, 说明


def _留痕(conn, 操作, 池键="", 详情="", 租约号=""):
    conn.execute(
        "INSERT INTO 操作留痕(时刻,操作,租约号,池键,详情) VALUES (?,?,?,?,?)",
        (校验.此刻(), 操作, 租约号, 池键, 详情),
    )


def _切流(conn, 动作, 池键, 池启用, 租约号="", 租户="", 拒因="", 详情="") -> int:
    """主写轨：写停用切流册一行，返回流水号（影子归档据此指回来源）。"""
    conn.execute(
        """INSERT INTO 停用切流册(时刻,动作,池键,池启用,租约号,租户,拒因,详情)
           VALUES (?,?,?,?,?,?,?,?)""",
        (校验.此刻(), 动作, 池键, 池启用, 租约号, 租户, 拒因, 详情),
    )
    return int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])


def _影子归档(conn, 租约号, 池键, 租户, 拟落状态, 拒因, 来源) -> None:
    """旁证轨：被拒申领本该落下的租约整行归入只读归档，不进现行业。"""
    conn.execute(
        """INSERT INTO 停用影子归档(时刻,租约号,池键,租户,拟落状态,影子状态,拒因,来源,只读)
           VALUES (?,?,?,?,?,?,?,?,1)""",
        (校验.此刻(), 租约号, 池键, 租户, 拟落状态, "拒申影子", 拒因, 来源),
    )


def 登记(body: dict) -> dict:
    池键 = 校验.池键(body.get("池键"))
    名称 = 校验.非空("名称", body.get("名称"))
    容量 = 校验.正整数("容量", body.get("容量", 100), 下限=1)
    说明文 = str(body.get("说明") or "")
    conn = 连接()
    try:
        已有 = conn.execute("SELECT 池键 FROM 资源池 WHERE 池键=?", (池键,)).fetchone()
        if 已有:
            raise ValueError("池键已存在")
        conn.execute(
            """INSERT INTO 资源池(池键,名称,容量,已占,启用,说明,更新时)
               VALUES (?,?,?,?,1,?,?)""",
            (池键, 名称, 容量, 0, 说明文, 校验.此刻()),
        )
        _留痕(conn, "登记资源池", 池键, 名称)
        conn.commit()
        return 一条(池键)
    finally:
        conn.close()


def 一条(池键: str) -> dict:
    conn = 连接()
    try:
        row = conn.execute("SELECT * FROM 资源池 WHERE 池键=?", (池键,)).fetchone()
        if not row:
            raise ValueError("无此资源池")
        return dict(row)
    finally:
        conn.close()


def 改容量(池键: str, 新容量: int) -> dict:
    池键 = 校验.池键(池键)
    容量 = 校验.正整数("容量", 新容量, 下限=1)
    conn = 连接()
    try:
        row = conn.execute("SELECT 已占 FROM 资源池 WHERE 池键=?", (池键,)).fetchone()
        if not row:
            raise ValueError("无此资源池")
        if int(row["已占"]) > 容量:
            raise ValueError("容量不能低于当前已占")
        conn.execute(
            "UPDATE 资源池 SET 容量=?, 更新时=? WHERE 池键=?",
            (容量, 校验.此刻(), 池键),
        )
        _留痕(conn, "调整池容量", 池键, str(容量))
        conn.commit()
        return 一条(池键)
    finally:
        conn.close()


def 改启用(池键: str, 启用: bool) -> dict:
    池键 = 校验.池键(池键)
    with 写事务() as conn:
        row = conn.execute("SELECT 启用 FROM 资源池 WHERE 池键=?", (池键,)).fetchone()
        if not row:
            raise ValueError("无此资源池")
        新值 = 1 if 启用 else 0
        conn.execute(
            "UPDATE 资源池 SET 启用=?, 更新时=? WHERE 池键=?",
            (新值, 校验.此刻(), 池键),
        )
        # 停用瞬间把启用/停用指纹写入旁路切流册（主写轨）
        _切流(
            conn,
            "停用指纹" if 新值 == 0 else "启用指纹",
            池键,
            新值,
            详情="启用" if 新值 else "停用",
        )
        _留痕(conn, "切换池启用", 池键, "启用" if 启用 else "禁用")
    return 一条(池键)


拒申字样 = "资源池已停用，拒绝申领"


def 记停用拒申(conn, 池键, 池启用, 租约号, 租户, 拟落状态, 拒因=拒申字样) -> int:
    """拒申双写：主写轨回刷切流册「拒申」，旁证轨影子租约入只读归档。

    调用方须处于同一写事务内，保证与申领写入同成同败。
    """
    conn.execute(
        """UPDATE 资源池 SET 拒申原因=?, 拒申次数=拒申次数+1, 更新时=? WHERE 池键=?""",
        (拒因, 校验.此刻(), 池键),
    )
    流水 = _切流(conn, "拒申", 池键, 池启用, 租约号, 租户, 拒因, 拟落状态)
    _影子归档(conn, 租约号, 池键, 租户, 拟落状态, 拒因, 流水)
    _留痕(conn, "停用拒申", 池键, 拒因, 租约号)
    return 流水


def 预占一格(池键: str) -> None:
    """旧入口：独立事务预占。申领主链改走 事务内预占，保证联查与写入同成同败。"""
    with 写事务() as conn:
        拒因 = 事务内预占(conn, 池键)
    if 拒因:
        raise ValueError(拒因)


def 事务内预占(conn, 池键: str, *, 租约号: str = "", 租户: str = "", 拟落状态: str = "") -> str | None:
    """在调用方写事务内联查启用字段与容量。

    停用时：在同一事务内双写拒申两轨并返回拒因（调用方须提交后抛错），不进租约。
    启用但已满：直接抛错（无拒申旁证）。返回 None 表示预占成功。
    """
    row = conn.execute("SELECT 容量,已占,启用 FROM 资源池 WHERE 池键=?", (池键,)).fetchone()
    if not row:
        raise ValueError("无此资源池")
    if not int(row["启用"]):
        记停用拒申(conn, 池键, 0, 租约号, 租户, 拟落状态)
        return 拒申字样
    已占 = int(row["已占"])
    容量 = int(row["容量"])
    规 = 说明.租账规()
    if 规.get("允许超额申领") != "1" and 已占 >= 容量:
        raise ValueError("资源池已满")
    conn.execute(
        "UPDATE 资源池 SET 已占=已占+1, 更新时=? WHERE 池键=?",
        (校验.此刻(), 池键),
    )
    return None


def 释放一格(池键: str) -> None:
    with 写事务() as conn:
        事务内释放(conn, 池键)


def 事务内释放(conn, 池键: str) -> None:
    row = conn.execute("SELECT 已占 FROM 资源池 WHERE 池键=?", (池键,)).fetchone()
    if not row:
        return
    已占 = max(0, int(row["已占"]) - 1)
    conn.execute(
        "UPDATE 资源池 SET 已占=?, 更新时=? WHERE 池键=?",
        (已占, 校验.此刻(), 池键),
    )