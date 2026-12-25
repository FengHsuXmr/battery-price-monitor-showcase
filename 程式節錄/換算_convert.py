# Copyright (c) 2026 本專案作者。保留一切權利，僅供展示，不得複製或使用；詳見 LICENSE。
"""換算為「台幣／公噸、未稅」。所有步驟都保留依據，方便對帳。"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from . import db
from .fx import 查匯率

# 重量單位換算成公噸的倍數（價格是「每單位」，所以 每公斤價 × 1000 = 每公噸價）
每公噸含幾單位 = {"公噸": 1, "噸": 1, "吨": 1, "mt": 1, "t": 1, "tonne": 1, "公斤": 1000, "kg": 1000,
              "磅": 2204.62262185, "lb": 2204.62262185}


class 換算錯誤(Exception):
    pass


def 換成每公噸(price: float, unit: str) -> float:
    key = unit.strip().lower() if unit.strip().isascii() else unit.strip()
    if key not in 每公噸含幾單位:
        raise 換算錯誤(f"不認得的單位「{unit}」，無法換算成公噸")
    return price * 每公噸含幾單位[key]


def 查稅率(conn: sqlite3.Connection, currency: str, d: str) -> tuple[float, str]:
    row = conn.execute("SELECT rate, effective_from FROM tax_rates WHERE currency = ? AND effective_from <= ? "
                       "ORDER BY effective_from DESC LIMIT 1", (currency, d)).fetchone()
    if row is None:
        raise 換算錯誤(f"找不到 {currency} 在 {d} 適用的稅率，請到稅率設定新增")
    return row["rate"], row["effective_from"]


@dataclass
class 台幣價:
    原幣未稅: float
    台幣未稅: float | None      # 沒有匯率時為 None（不可用 0 或推估值代替）
    匯率: float | None         # 1 原幣兌多少台幣
    匯率日期: str | None        # 實際使用的匯率日期（交叉匯率時取兩者中較早的日期）
    匯率說明: str
    稅率: float
    暫估: bool                 # 匯率過舊或缺匯率


def _臺銀(conn, currency: str, d: str):
    """臺灣銀行牌告匯率，依設定取即期賣出、即期買入或買賣中價。"""
    採用 = db.讀設定(conn, "臺銀匯率採用")
    買 = 查匯率(conn, f"臺銀 {currency} 即期買入", d)
    賣 = 查匯率(conn, f"臺銀 {currency} 即期賣出", d)
    if 買 is None or 賣 is None:
        return None
    if 採用 == "即期買入":
        return 買[0], 買[1], f"臺銀 {currency} 即期買入 {買[0]}（{買[1]}）"
    if 採用 == "買賣中價":
        if 買[1] != 賣[1]:
            return None
        return (買[0] + 賣[0]) / 2, 買[1], f"臺銀 {currency} 即期買賣中價 =（{買[0]} + {賣[0]}）÷ 2（{買[1]}）"
    return 賣[0], 賣[1], f"臺銀 {currency} 即期賣出 {賣[0]}（{賣[1]}）"


def _央行(conn, currency: str, d: str):
    美元 = 查匯率(conn, "USD/TWD", d)
    if 美元 is None:
        return None
    if currency == "USD":
        return 美元[0], 美元[1], f"央行 NTD/USD {美元[0]}（{美元[1]}）"
    人民幣 = 查匯率(conn, "USD/CNY", d)
    if 人民幣 is None:
        return None
    return 美元[0] / 人民幣[0], min(美元[1], 人民幣[1]), (
        f"央行交叉匯率 = NTD/USD {美元[0]}（{美元[1]}）÷ CNY/USD {人民幣[0]}（{人民幣[1]}）")


def 原幣兌台幣(conn: sqlite3.Connection, currency: str, d: str):
    """回傳 (匯率, 匯率日期, 說明)；查不到回傳 None。

    兩個來源中取「匯率日期較接近報價日」者；日期相同時依設定「匯率優先來源」決定。
    臺銀網站只有 2025 年起的資料，更早的日期會自動使用央行匯率。
    """
    if currency == "TWD":
        return 1.0, d, "台幣報價，無須換算"
    if currency not in ("USD", "CNY"):
        raise 換算錯誤(f"尚未支援幣別 {currency}")
    優先 = db.讀設定(conn, "匯率優先來源")
    候選 = [(_臺銀(conn, currency, d), "臺銀"), (_央行(conn, currency, d), "央行")]
    候選 = [(r, 名) for r, 名 in 候選 if r is not None]
    if not 候選:
        return None
    return max(候選, key=lambda x: (x[0][1], x[1] == 優先))[0]


def 換算台幣未稅(conn: sqlite3.Connection, price: float, currency: str, tax_included: bool, quote_date: str) -> 台幣價:
    稅率 = 查稅率(conn, currency, quote_date)[0] if tax_included else 0.0
    未稅 = price / (1 + 稅率)
    fx = 原幣兌台幣(conn, currency, quote_date)
    if fx is None:
        return 台幣價(未稅, None, None, None, "查無匯率", 稅率, True)
    率, 日期, 說明 = fx
    過舊 = (date.fromisoformat(quote_date) - date.fromisoformat(日期)).days > int(db.讀設定(conn, "匯率過舊天數"))
    return 台幣價(未稅, 未稅 * 率, 率, 日期, 說明, 稅率, 過舊)
