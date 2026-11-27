import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

数据目录 = Path(os.environ.get("数据目录", Path(__file__).resolve().parent.parent / "data"))
夹具目录 = Path(os.environ.get("夹具目录", Path(__file__).resolve().parent.parent.parent / "fixtures"))
库路径 = 数据目录 / "租约台.db"


def 连接() -> sqlite3.Connection:
    数据目录.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(库路径, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


class 可提交失败(ValueError):
    """业务拒收：写事务捕获后仍提交已落库的旁证，再把拒因抛给调用方。"""


@contextmanager
def 写事务():
    """独占写事务：BEGIN IMMEDIATE 立刻取写锁，联查与写入同成同败。"""
    conn = 连接()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except 可提交失败:
        conn.commit()
        raise
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()

