"""stocks.jsonから、ユーザー指定フォーマット(1シート・25列)のExcelを書き出す。

並び順は「総合判定(監視継続→条件付き監視→除外候補)→優先度スコア降順」、同点は登録順。
買い1/2/3・確定値基準日は確定値(locked_targets)、買付状況は買付判定(target_yield)の値。

使い方:
  python watchlist_v2/export_watchlist_xlsx.py [出力先パス]
  (省略時は watchlist_v2/高配当株ウォッチリスト.xlsx)
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

STOCKS_FILE = Path(__file__).resolve().parent / "stocks.json"
DEFAULT_OUT = Path(__file__).resolve().parent / "高配当株ウォッチリスト.xlsx"

HEADERS = [
    "コード", "銘柄名", "業種", "景気サイクル", "決算月", "株価", "前日比%", "予想配当",
    "配当利回り%", "第1段階", "第2段階", "総合判定", "優先度スコア", "増配余力", "成長余力",
    "配当性向%", "配当CAGR%", "期待IRR%", "目標株価(第3段階)", "買付状況", "買い1", "買い2",
    "買い3", "確定値基準日", "所感",
]
WIDTHS = [8, 20, 14, 10, 6, 9, 8, 8, 9, 7, 7, 10, 8, 7, 7, 9, 9, 8, 12, 14, 9, 9, 9, 11, 30]
NUM_FORMATS = {
    "株価": "#,##0.0", "前日比%": "0.00%", "予想配当": "#,##0.0", "配当利回り%": '0.00"%"',
    "配当性向%": '0.00"%"', "配当CAGR%": '0.00"%"', "期待IRR%": '0.00"%"',
    "目標株価(第3段階)": "#,##0.0", "買い1": "#,##0.0", "買い2": "#,##0.0", "買い3": "#,##0.0",
}
LEFT_COLUMNS = {"銘柄名", "業種", "所感"}
RATING_ORDER = {"監視継続": 0, "条件付き監視": 1, "除外候補": 2}
RATING_FILL = {"監視継続": "D9EAD3", "条件付き監視": "FFF2CC", "除外候補": "F4CCCC"}
THIN = Side(style="thin", color="000000")


def row_of(s: dict) -> list:
    p = s.get("priority_score") or {}
    e = s.get("expected_irr") or {}
    t = s.get("target_yield") or {}
    lk = s.get("locked_targets") or {}
    return [
        s["code"], s["name"], s.get("industry"), s.get("cycle"), s.get("fiscal_year_end_month"),
        s.get("price"), s.get("price_change_pct"), s.get("forecast_dividend"), s.get("dividend_yield_pct"),
        s["step1"]["overall"], s["step2"]["overall"], s.get("rating"),
        p.get("total_score"), p.get("income_score"), p.get("growth_score"),
        p.get("payout_ratio_pct"), p.get("dividend_cagr_pct"), e.get("expected_irr_pct"),
        (s.get("step3") or {}).get("target_price"), t.get("buy_status"),
        lk.get("buy1"), lk.get("buy2"), lk.get("buy3"), lk.get("basis_date"), s.get("comment"),
    ]


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT
    stocks = json.loads(STOCKS_FILE.read_text(encoding="utf-8"))["stocks"]
    stocks = sorted(
        stocks,
        key=lambda s: (
            RATING_ORDER.get(s.get("rating"), 9),
            -((s.get("priority_score") or {}).get("total_score") if (s.get("priority_score") or {}).get("total_score") is not None else -1),
        ),
    )

    wb = Workbook()
    ws = wb.active
    ws.title = "ウォッチリスト"
    last_col = get_column_letter(len(HEADERS))
    ws["A1"] = f"高配当株ウォッチリスト（生成日時: {datetime.now():%Y-%m-%d %H:%M}／全{len(stocks)}銘柄）"
    ws["A1"].font = Font(bold=True, size=13)
    ws.merge_cells(f"A1:{last_col}1")

    border = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
    head_fill = PatternFill("solid", fgColor="2C3E6B")
    for i, h in enumerate(HEADERS, 1):
        c = ws.cell(3, i, h)
        c.font = Font(bold=True, size=10, color="FFFFFF")
        c.fill = head_fill
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = border

    for r, s in enumerate(stocks, 4):
        for i, (h, v) in enumerate(zip(HEADERS, row_of(s)), 1):
            c = ws.cell(r, i, v)
            c.font = Font(size=10)
            c.border = border
            c.alignment = Alignment(
                horizontal="left" if h in LEFT_COLUMNS else "center", vertical="center", wrap_text=True
            )
            if h in NUM_FORMATS:
                c.number_format = NUM_FORMATS[h]
            if h == "総合判定" and v in RATING_FILL:
                c.fill = PatternFill("solid", fgColor=RATING_FILL[v])

    for i, w in enumerate(WIDTHS, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A4"
    ws.auto_filter.ref = f"A3:{last_col}{3 + len(stocks)}"
    wb.save(out)
    print(f"出力完了: {len(stocks)}銘柄 -> {out}")


if __name__ == "__main__":
    main()
