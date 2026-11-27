"""失败测乙：互证不得把停用影子误标成合法待生效，且须按分叉读集取得两轨旁证。

乙口只认三件事：
1. 拒申影子存在于只读归档，但互证的租约读集不得把影子算进待生效/占用。
2. 互证差异摘要必须指名停用池拒申影子（来源=切流册流水），不得标为「对齐」。
3. 互证报告须分别落「切流轨」与「影子轨」两份旁证，且影子轨只读。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app import db, seed
from app.db import 连接
from app.services import 互证, 说明, 租约

夹具根 = Path(__file__).resolve().parents[2] / "fixtures"


@pytest.fixture()
def 库(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "数据目录", tmp_path)
    monkeypatch.setattr(db, "库路径", tmp_path / "租约台.db")
    monkeypatch.setattr(db, "夹具目录", 夹具根)
    seed.初始化库()
    return tmp_path


def _一行(表: str, 条件: str, *参数) -> dict:
    conn = 连接()
    try:
        row = conn.execute(f"SELECT * FROM {表} WHERE {条件}", 参数).fetchone()
        return dict(row) if row else {}
    finally:
        conn.close()


def test_乙_停用影子不得被互证标成合法待生效(库):
    with pytest.raises(ValueError):
        租约.申领(
            {"池键": "pool-msg", "租户": "team-ghost", "立即生效": False, "租约号": "ls-ghost-b"}
        )
    rep = 互证.跑一次()

    # 读集分叉：影子只进归档，不进待生效计数
    assert rep["待生效影子数"] >= 1
    assert rep["影子轨"] == "只读归档"
    待生效 = [r for r in 说明.租约列表("待生效") if r["池键"] == "pool-msg"]
    assert 待生效 == [], f"互证读集把停用影子算成了合法待生效: {待生效}"
    assert rep.get("按租约计占用") == 5, "影子被算进了占用口径"

    # 拒因须指名到影子与切流册来源，不得标对齐
    assert rep["是否全部对齐"] is False
    assert "停用" in rep["差异摘要"]
    assert "ls-ghost-b" in rep["差异摘要"]
    切流流水 = _一行("停用切流册", "租约号=? AND 动作='拒申'", "ls-ghost-b")
    assert "停用" in (切流流水.get("拒因") or "")
    影 = _一行("停用影子归档", "租约号=?", "ls-ghost-b")
    assert 影.get("只读") == 1
    assert str(影.get("来源")) in rep["差异摘要"], "互证未引用切流册来源"


def test_乙_互证落两轨旁证且影子轨只读(库):
    with pytest.raises(ValueError):
        租约.申领(
            {"池键": "pool-msg", "租户": "team-ghost2", "立即生效": True, "租约号": "ls-ghost-b2"}
        )
    rep = 互证.跑一次()

    切流旁证 = _一行("互证旁证轨", "报告号=? AND 轨=?", rep["报告号"], "切流轨")
    影旁证 = _一行("互证旁证轨", "报告号=? AND 轨=?", rep["报告号"], "影子轨")
    assert 切流旁证, "互证缺切流轨旁证"
    assert 影旁证, "互证缺影子轨旁证"
    assert 影旁证["只读"] == 1
    assert 影旁证["条数"] >= 1
    assert "拒申" in 切流旁证["摘要"]
    assert "ls-ghost-b2" in 影旁证["摘要"]

    报告 = _一行("互证报告", "报告号=?", rep["报告号"])
    assert 报告["停用拒申影子数"] >= 1
    assert 报告["是否对齐"] == 0
    assert 报告["切流轨摘要"] == 切流旁证["摘要"]
    assert 报告["影子轨摘要"] == 影旁证["摘要"]
