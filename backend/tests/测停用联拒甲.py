"""失败测甲：停用池申领必须当场拒入，且拒因双写两轨；停用与申领不得交错落脏约。

甲口只认三件事：
1. 停用池上的新申领不得落出待生效租约。
2. 拒入瞬间必须把停用指纹回刷主写轨（停用切流册），并把影子租约归入只读归档（旁证轨）。
3. 停用设置页要读得出拒申原因；申领失败不得白占格。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app import db, seed
from app.db import 连接
from app.services import 夹具, 说明, 资源, 租约

夹具根 = Path(__file__).resolve().parents[2] / "fixtures"


@pytest.fixture()
def 库(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "数据目录", tmp_path)
    monkeypatch.setattr(db, "库路径", tmp_path / "租约台.db")
    monkeypatch.setattr(db, "夹具目录", 夹具根)
    monkeypatch.setattr(夹具, "夹具目录", 夹具根)
    seed.初始化库()
    return tmp_path


def _表行(表: str, 条件: str = "", *参数) -> list[dict]:
    conn = 连接()
    try:
        sql = f"SELECT * FROM {表}" + (f" WHERE {条件}" if 条件 else "")
        return [dict(r) for r in conn.execute(sql, 参数).fetchall()]
    finally:
        conn.close()


def test_甲_停用池申领当场拒并回刷两轨(库):
    已占前 = {r["池键"]: r["已占"] for r in 说明.资源池列表()}
    with pytest.raises(ValueError) as 异:
        租约.申领(
            {"池键": "pool-msg", "租户": "team-off", "立即生效": False, "租约号": "ls-off-a"}
        )
    assert "停用" in str(异.value)

    # 甲口核心：池已停用仍落出待生效租约，必须红
    该池租约 = [r for r in 说明.租约列表() if r["池键"] == "pool-msg"]
    assert 该池租约 == [], f"停用池仍落出待生效租约: {该池租约}"

    # 主写轨：停用瞬间指纹 + 拒申回刷
    切流 = _表行("停用切流册", "池键=?", "pool-msg")
    指纹 = [r for r in 切流 if r["动作"] == "停用指纹"]
    拒申 = [r for r in 切流 if r["动作"] == "拒申"]
    assert 指纹, "停用瞬间须把启用/停用指纹写入旁路切流册"
    assert 指纹[0]["池启用"] == 0
    assert 拒申, "停用后新申领拒回刷缺失"
    assert 拒申[0]["租约号"] == "ls-off-a"
    assert "停用" in 拒申[0]["拒因"]
    assert 拒申[0]["池启用"] == 0

    # 旁证轨：影子租约只入只读归档，来源指回切流册
    影 = _表行("停用影子归档", "租约号=?", "ls-off-a")
    assert 影, "拒申影子未归入只读归档"
    assert 影[0]["影子状态"] == "拒申影子"
    assert 影[0]["只读"] == 1
    assert 影[0]["来源"] == 拒申[0]["流水号"]

    留 = [r for r in 说明.留痕列表() if r["操作"] == "停用拒申"]
    assert 留, "拒申未留痕"

    池行 = [r for r in 说明.资源池列表() if r["池键"] == "pool-msg"][0]
    assert 池行["启用"] == 0
    assert "停用" in (池行.get("拒申原因") or ""), "停用设置处未标出拒申原因"
    assert 池行["拒申次数"] >= 1

    已占后 = {r["池键"]: r["已占"] for r in 说明.资源池列表()}
    assert 已占后 == 已占前, "被拒申领白占了格"


def test_甲_夹具键停用池批量申领整单拒入(库):
    with pytest.raises(ValueError) as 异:
        夹具.批量申领("停用池申领样例")
    assert "停用" in str(异.value)
    assert not [
        r for r in 说明.租约列表() if r["租约号"].startswith("ls-fixture-disabled")
    ]
    assert _表行("停用切流册", "动作=?", "拒申"), "夹具拒申未回刷切流册"


def test_甲_停用与申领交错不得落脏约(库, monkeypatch):
    """单口复现：申领读到启用=1 之后、写入租约之前，另一会话把灯关掉。"""
    pool = "pool-inline"
    资源.登记({"池键": pool, "名称": "交错池", "容量": 10})
    真实租账规 = 说明.租账规
    已开火 = {"否": False}

    def 钩():
        if not 已开火["否"]:
            已开火["否"] = True
            try:  # 另一会话在联查之后抢先把池停用
                c = sqlite3.connect(str(db.库路径), timeout=0)
                c.execute("BEGIN IMMEDIATE")
                c.execute(
                    "UPDATE 资源池 SET 启用=0, 更新时=? WHERE 池键=?",
                    ("1999-01-01T00:00:00Z", pool),
                )
                c.commit()
                c.close()
            except sqlite3.OperationalError:
                pass  # 联锁已生效：停用被挡在申领事务之外
        return 真实租账规()

    monkeypatch.setattr(说明, "租账规", 钩)
    结 = {}
    try:
        结["租约"] = 租约.申领(
            {"池键": pool, "租户": "team-inline", "立即生效": False, "租约号": "ls-inline"}
        )
    except ValueError as e:
        结["错误"] = str(e)

    池行 = 资源.一条(pool)
    待生效 = [
        r for r in 说明.租约列表() if r["池键"] == pool and r["状态"] == "待生效"
    ]
    # 以留痕编号判定先后：停用若发生在申领之前，就不许再有该池待生效租约
    留 = 说明.留痕列表()
    停用留 = [r["编号"] for r in 留 if r["操作"] == "切换池启用" and r["详情"] == "禁用"]
    申领留 = [r["编号"] for r in 留 if r["操作"] == "申领租约" and r["租约号"] == "ls-inline"]
    交错脏 = bool(停用留 and 申领留 and min(停用留) < max(申领留) and 待生效)
    assert not 交错脏, f"停用先于申领落定，却仍落出待生效租约：{待生效}"
    # 若申领被拒，必须写清拒因；若申领成于停用之前，须有成单（二选一，不许静默）
    assert ("错误" in 结) ^ ("租约" in 结)
    if "错误" in 结:
        assert "停用" in 结["错误"]
