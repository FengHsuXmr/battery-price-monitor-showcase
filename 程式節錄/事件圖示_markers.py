# Copyright (c) 2026 本專案作者。保留一切權利，僅供展示，不得複製或使用；詳見 LICENSE。
"""把重大事件對到圖表上的交易日，並產生圖示疊加層。只讀取資料，不修改原圖。"""
from __future__ import annotations

import json
import sqlite3
from bisect import bisect_left
from datetime import datetime, time, timedelta
from functools import lru_cache
from pathlib import Path

import pandas as pd

from .. import config
from . import settings, store

最長順延天數 = 12     # 農曆年、國慶長假最長約 10 天；更久表示那段期間沒有報價，不硬套日期


def 台灣時間(utc: str) -> datetime:
    return datetime.fromisoformat(utc).astimezone(config.時區)


def 對應交易日(utc: str, 交易日: list[str], 收盤: time) -> str | None:
    """收盤後或休市日的事件標在下一個交易日；尚無後續報價或相隔太久時回傳 None。交易日須由小到大。"""
    t = 台灣時間(utc)
    起 = t.date() + timedelta(days=1 if t.time() > 收盤 else 0)
    i = bisect_left(交易日, 起.isoformat())
    if i == len(交易日):
        return None
    差 = datetime.fromisoformat(交易日[i]).date() - 起
    return 交易日[i] if 差.days <= 最長順延天數 else None


def _報價(conn: sqlite3.Connection, 品項: str) -> dict[str, list[tuple[str, float]]]:
    出: dict[str, list] = {}
    for r in conn.execute("SELECT source, quote_date, price FROM prices WHERE item=? AND status<>'待確認' "
                          "ORDER BY quote_date", (品項,)):
        出.setdefault(r["source"], []).append((r["quote_date"], r["price"]))
    return 出


def 漲跌幅(報價: list[tuple[str, float]], 日: str, n: int) -> float | None:
    """圖示日期的價格到之後第 n 個交易日；任一邊沒有報價就是 None。"""
    i = bisect_left(報價, (日,))
    if i >= len(報價) or 報價[i][0] != 日 or i + n >= len(報價) or not 報價[i][1]:
        return None
    return 報價[i + n][1] / 報價[i][1] - 1


def 圖表事件(conn: sqlite3.Connection, 品項: str, 顯示來源: list[str], 設定=None) -> tuple[list[dict], int]:
    """回傳（圖示資料, 還沒有後續報價而未標出的則數）。日期以該品項所有來源的報價日為準。"""
    設定 = 設定 or settings.讀取()
    store.建表(conn)
    報價 = _報價(conn, 品項)
    交易日 = sorted({r[0] for r in conn.execute("SELECT DISTINCT quote_date FROM prices WHERE item=?", (品項,))})
    出, 未標 = [], 0
    for e in store.讀事件(conn, 只重大=True):
        if 品項 not in 設定.圖表品項對應(e["items"]):
            continue
        t = 台灣時間(e["published_at"])
        if e["origin"] == "自動" and t.date().isoformat() < 設定.圖示起始日:
            continue
        日 = 對應交易日(e["published_at"], 交易日, 設定.收盤時間)
        if 日 is None:
            未標 += bool(交易日) and t.date().isoformat() >= 交易日[-1]
            continue
        變 = []
        for 源 in 顯示來源:
            if 源 in 報價:
                變.append({"source": 源, "d1": 漲跌幅(報價[源], 日, 1), "d5": 漲跌幅(報價[源], 日, 5)})
        出.append({"id": e["id"], "date": 日, "published": t.strftime("%Y/%m/%d %H:%M"), "title": e["title_zh"] or e["title"],
                  "direction": e["direction"] or "方向不明", "note": e["note"] or "事記尚未撰寫。",
                  "source": e["source"], "url": e["url"] if e["url"].startswith(("http://", "https://")) else "",
                  "changes": 變})
    return sorted(出, key=lambda x: (x["date"], x["published"])), 未標


@lru_cache(maxsize=1)
def _程式() -> str:
    return (Path(__file__).parent / "markers.js").read_text(encoding="utf-8")


def 疊加層(圖鍵: str, 事件: list[dict], 開啟: int | None = None, 次: int = 0) -> str:
    """圖鍵：包住圖表的 st.container 的 key（限英數字與底線）。新聞文字以 JSON 傳入，由程式用純文字方式放進畫面。"""
    資料 = json.dumps({"key": 圖鍵, "events": 事件, "open": 開啟, "nonce": 次}, ensure_ascii=False).replace("<", "\\u003c")
    資料 = 資料.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return f"<div></div><script>{_程式()}\nwindow.__newsMarkers.set({資料});</script>"
