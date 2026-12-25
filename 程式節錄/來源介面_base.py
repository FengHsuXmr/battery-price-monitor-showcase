# Copyright (c) 2026 本專案作者。保留一切權利，僅供展示，不得複製或使用；詳見 LICENSE。
"""資料來源共用介面。每個來源各自獨立，互不影響。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import requests

# 表明身分的 User-Agent；只抓公開頁面，不處理登入、付費牆或驗證碼
標頭 = {"User-Agent": "Mozilla/5.0 (compatible; battery-price-monitor/1.0)"}
逾時秒數 = 30


class 休市(Exception):
    """該日為非交易日，來源本來就沒有資料。"""


class 未發布(Exception):
    """當日資料尚未公布，下次執行再抓。"""


@dataclass(frozen=True)
class 報價:
    item: str
    spec: str
    quote_date: date
    price: float
    currency: str
    unit: str
    tax_included: bool
    kind: str            # 現貨 / 期貨
    source: str
    contract: str | None = None


class 來源:
    """子類別實作 fetch_day；有資料回傳清單，非交易日丟 休市，尚未公布丟 未發布，其餘例外視為抓取失敗。"""

    name: str = ""
    間隔秒數: float = 0.4  # 每次請求間的禮貌間隔

    def fetch_day(self, d: date, today: date) -> list[報價]:
        raise NotImplementedError


def 下載(url: str, headers_extra: dict | None = None, **kw) -> requests.Response:
    return requests.get(url, headers={**標頭, **(headers_extra or {})}, timeout=逾時秒數, **kw)


def 轉數字(text) -> float | None:
    """把 '2,865.00' 這類字串轉成數字；空白或無法解析時回傳 None（不可當成 0）。"""
    if text is None:
        return None
    s = str(text).replace(",", "").strip()
    if s in ("", "-", "--"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def 挑主力合約(候選: list[dict]) -> dict | None:
    """候選為 {'contract','settle','volume'}；取成交量最大且有結算價者。"""
    有效 = [c for c in 候選 if c["settle"] and c["settle"] > 0 and c["volume"] and c["volume"] > 0]
    return max(有效, key=lambda c: c["volume"]) if 有效 else None
