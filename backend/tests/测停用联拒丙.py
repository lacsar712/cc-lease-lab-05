"""争用失败测丙：两个会话同时改停用与申领，并打各留一行脏约，争用支必须见红。

丙口只认三件事：
1. 两路并发（停用 / 申领）落在同一池上，终态必须是「池停用且无新待生效租约」或
   「停用被联锁挡下且拒因双写」二者之一，不许静默成功留下脏租约。
2. 并发落败的一方必须写清拒因（停用拒申 / 申领已先行），空口成功才算红。
3. 两轨互证：切流册与影子归档的行数必须互相指得清，不许混页。
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

import pytest

from app import db, seed
from app.db import 连接
from app.services import 互证, 说明, 资源, 租约

夹具根 = Path(__file__).resolve().parents[2] / "fixtures"


@pytest.fixture()
def 库(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "数据目录", tmp_path)
    monkeypatch.setattr(db, "库路径", tmp_path / "租约台.db")
    monkeypatch.setattr(db, "夹具目录", 夹具根)
    seed.初始化库()
    资源.登记({"池键": "pool-race", "名称": "争用池", "容量": 20})
    return tmp_path


def _跑并发(池键: str, 租约号: str, 并发轮: int = 12) -> dict:
    枪 = threading.Barrier(2)
    果 = {}

    def 停用路():
        枪.wait()
        try:
            果["停用"] = 资源.改启用(池键, False)
        except Exception as e:  # noqa: BLE001 - 落败也要留证据
            果["停用错"] = f"{type(e).__name__}: {e}"

    def 申领路():
        枪.wait()
        try:
            果["租约"] = 租约.申领(
                {"池键": 池键, "租户": "team-race", "立即生效": False, "租约号": 租约号}
            )
        except Exception as e:  # noqa: BLE001
            果["申领错"] = f"{type(e).__name__}: {e}"

    t1 = threading.Thread(target=停用路)
    t2 = threading.Thread(target=申领路)
    t1.start(); t2.start(); t1.join(); t2.join()
    return 果


def _留痕编号(操作: str, 租约号: str = "", 详情: str = "") -> list[int]:
    conn = 连接()
    try:
        if 租约号:
            rows = conn.execute(
                "SELECT 编号 FROM 操作留痕 WHERE 操作=? AND 租约号=?", (操作, 租约号)
            ).fetchall()
        elif 详情:
            rows = conn.execute(
                "SELECT 编号 FROM 操作留痕 WHERE 操作=? AND 详情=?", (操作, 详情)
            ).fetchall()
        else:
            rows = conn.execute("SELECT 编号 FROM 操作留痕 WHERE 操作=?", (操作,)).fetchall()
        return [int(r["编号"]) for r in rows]
    finally:
        conn.close()


def test_丙_停用与申领并发不许静默落脏约(库):
    池键 = "pool-race"
    脏 = 0
    静默 = []
    for i in range(12):
        租约号 = f"ls-race-{i:02d}"
        果 = _跑并发(池键, 租约号)
        池行 = 资源.一条(池键)
        新约 = [r for r in 说明.租约列表() if r["租约号"] == 租约号]
        待生效 = [r for r in 新约 if r["状态"] == "待生效"]
        停用留 = _留痕编号("切换池启用", 详情="禁用")
        申领留 = _留痕编号("申领租约", 租约号=租约号)

        # 停用先落定、申领后落定，却还留下待生效租约 = 脏约
        if 停用留 and 申领留 and min(停用留) < max(申领留) and 待生效:
            脏 += 1
        # 两路都没报错又没按预期收敛 = 静默
        if not 果.get("停用错") and not 果.get("申领错") and 池行["启用"] == 1:
            静默.append(("停用未成且无错", 租约号))
        # 申领成功但没落出任何租约记录 = 静默
        if 果.get("租约") and not 新约:
            静默.append(("申领报成但无租约", 租约号))
        # 申领落败却没有任何拒因 = 静默
        if 果.get("申领错") and "停用" not in 果["申领错"]:
            静默.append((果["申领错"], 租约号))

        # 复原：下一轮把灯开回来、收掉本轮租约
        if 池行["启用"] == 0:
            资源.改启用(池键, True)
        for r in 新约:
            if r["状态"] != "已回收":
                try:
                    租约.标记回收(租约号)
                except ValueError:
                    pass

    assert 脏 == 0, f"并打后停用池上留了 {脏} 行脏待生效租约"
    assert not 静默, f"并发支出现静默成功/空口失败: {静默}"

    # 两轨互证：切流册与影子归档须互为旁证，不许混页
    conn = 连接()
    try:
        切流 = conn.execute("SELECT * FROM 停用切流册 WHERE 池键=?", (池键,)).fetchall()
        影 = conn.execute("SELECT * FROM 停用影子归档 WHERE 池键=?", (池键,)).fetchall()
    finally:
        conn.close()
    拒申流水 = {r["流水号"] for r in 切流 if r["动作"] == "拒申"}
    影来源 = {r["来源"] for r in 影}
    assert 影来源 <= 拒申流水, "影子归档引用了切流册不存在的来源（两轨混页）"
    for r in 影:
        assert r["只读"] == 1
        assert r["影子状态"] == "拒申影子"


def 在事务内开火锁(池键: str) -> None:
    """另一会话在联锁点抢跑：成功则说明停用能挤进申领事务（联锁失效）。"""
    try:
        c = sqlite3.connect(str(db.库路径), timeout=0)
        c.execute("BEGIN IMMEDIATE")
        c.execute(
            "UPDATE 资源池 SET 启用=0, 更新时=? WHERE 池键=?",
            ("1999-01-01T00:00:00Z", 池键),
        )
        c.commit()
        c.close()
        raise AssertionError("联锁失效：另一会话的停用挤进了申领事务")
    except sqlite3.OperationalError:
        pass  # 联锁生效：停用被挡在申领事务之外


def test_丙_真交错联锁_停用须被挡在申领事务外(库, monkeypatch):
    """把停用动作精确插在申领事务读到启用之后、写入租约之前。"""
    池键 = "pool-race"
    资源.改启用(池键, True)
    真实 = 说明.租账规
    状态 = {"已开火": False}

    def 钩():
        在事务内开火锁(池键)
        return 真实()

    monkeypatch.setattr(说明, "租账规", 钩)
    租约.申领(
        {"池键": 池键, "租户": "team-inline", "立即生效": False, "租约号": "ls-race-lock", "租期分钟": 30}
    )
    # 申领事务持锁期间停用被挡下，故申领成单时池仍启用
    assert 资源.一条(池键)["启用"] == 1
    assert [r for r in 说明.租约列表() if r["租约号"] == "ls-race-lock"]


def test_丙_并发后互证须报停用拒申差异(库):
    租约号 = "ls-race-x"
    _跑并发("pool-race", 租约号)
    rep = 互证.跑一次()
    assert rep["是否全部对齐"] is False
    assert "停用" in rep["差异摘要"]
