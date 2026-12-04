"""locked_targets.basis_date(直近に取り込んだ決算短信の開示日)が一定期間
より古い銘柄を抽出する。

J-Quants無料プランは新規開示の反映に最大12週間ほど遅延することがあり、
Notion側の更新を補助シグナルとして使う日次チェック(check_notion_disclosures.py)
だけでは、ユーザーのNotion更新自体が遅れているケースを取りこぼす
(2026-11-26に旭化成・みずほFG・理研ビタミンで実際に発生)。

四半期ごとの開示サイクル(おおよそ91日)を踏まえ、basis_dateからの経過日数が
しきい値(デフォルト75日)を超えた銘柄だけを抽出することで、「そろそろ次の
開示が出ているはず」な銘柄に絞り込む。この少数リストについてのみEDINET DBの
get_earningsで直接最新の予想配当を確認すれば、Notion更新に依存せず
J-Quants未反映の配当予想修正を検知できる。

また、stocks.json内で「画面に表示される予想配当(forecast_dividend)」と
「買いラインが実際に計算されているロック済み基準値(locked_targets.
forecast_dividend_basis)」が食い違っているケースも毎回チェックする(API呼び出し
不要・ローカル比較のみ)。原因は主に2パターン:
  (a) history_seed.jsonの手動補正(current_dividend_forecast)が、その後の
      新規開示によるロック引き直しに追従せず古いまま残っている
  (b) 手動補正が無い銘柄で、EDINET有報データが取得できなかった日にJ-Quants
      Free側の遅延値へ表示が巻き戻ってしまう(2026-12-01に4063で発生)
どちらも「新しい開示を正しく検知できているのに表示だけ古い/間違っている」
という同じ症状なので、この一括チェックで両方を検出できる。

使い方:
  python watchlist_v2/find_stale_basis.py [しきい値日数（デフォルト84=12週間）]
      対象銘柄を抽出。表示/ロック基準の不一致も同時に出力。

  python watchlist_v2/find_stale_basis.py --mark-checked CODE1,CODE2,...
      EDINET DBで確認済み(配当予想が一致、または手動で引き直し済み)の銘柄コードを
      その時点のbasis_dateと確認日付(checked_at)とともに記録する。

出力は経過日数の降順。EDINET DBで確認する際のedinet_codeも併記する。
しきい値超えが多い場合、呼び出し側(Claude自身)は経過日数の多い方から
1日あたり決まった件数(日次ルーティンでは15件)だけEDINET DBで確認し、
数日かけてバックログを消化する運用とする。確認が終わった銘柄は必ず
--mark-checkedで記録すること(記録しないと翌日も同じ銘柄を再確認してしまう)。

【株式分割がある銘柄のEDINET DB確認ルール(2026-12-03追加)】
get_earningsのforecastDividendPerShare(素の値)とadjustedForecastDividendPerShare
(分割調整後)は、分割の効力発生日前後で意味が逆転する。どちらを採用するかは
forecastShareBasisで判定する:
  - forecastShareBasis='pre_split'または'indeterminate'(分割効力発生前の開示)
    → 素の値は分割前基準。adjustedForecastDividendPerShare(分割後基準)を採用する。
  - forecastShareBasisフィールドが無い(=分割が既に効力発生済みで該当なし)の場合、素の値が
    既に分割後基準であることが多いが、【下記の例外に該当する場合は素の値だけでは判断できない】。
    (2026-12-03に5334日本特殊陶業でこの「素の値=正しい」という前提を誤って適用し、
    実際は下記の例外(分割を跨ぐ期)に該当していたため119→59.5と誤って修正してしまい、
    2026-12-04に119.0へ再訂正した。詳細は下記の【重要な例外】を参照。)
  - interimDividendPerShare(中間配当)は、記録日が分割効力発生日より前なら分割前基準の
    ままであることがあるため、通期予想(forecastDividendPerShare)と単純に比較しない。
  - 可能な場合は get_events(event_type="dividend_revision,earnings_revision") の
    metadata.dividend_direction(increase/decrease)で、採用しようとしている値の方向性が
    実際の開示の増減方向と整合するか必ず検証する(数値だけで判断しない)。
  - 【重要な例外・2026-12-04判明、同日に5334で誤適用を発見して再訂正】分割を跨ぐ期は、
    forecastDividendPerShare(素の値)が「年間合計」ではなく「期末配当のみ」を指している
    ことがある(3277サンセイランディックで発見、5334日本特殊陶業・1925大和ハウス工業でも
    同型を確認: 期中に分割があると、中間配当(分割前基準の実績)と期末配当(分割後基準の
    予想)を会社自身が単純合算できない。この場合adjustedForecastDividendPerShareの方が
    「中間÷分割比率＋期末(素の値)」で計算された、分割後1株あたりの実質合計に相当し、正しい。
    forecastShareBasisが無い(絶対に素の値=正しいと思い込まない)場合でも、分割効力発生日が
    直近の中間期末日の直後(=期を跨ぐ分割)なら、必ずこのパターンを疑う。
    【簡易検証法】interimDividendPerShare(中間配当、分割前基準のことが多い)÷分割比率
    ＋forecastDividendPerShare(素の値)を計算し、adjustedForecastDividendPerShareと一致するか
    確認する。一致すればadjusted値(=この合計)が正しい年間予想。また、年間合計は必ず
    「中間配当の分割後換算額」以上でなければならない(年間=中間+期末、期末≧0の恒等式)ので、
    素の値が中間配当の分割後換算額を下回っていたら、素の値を年間合計として採用するのは
    理論上あり得ない(5334はこれで発覚: 中間119÷2=59.5分割後換算に対し、素の値も59.5だと
    期末配当が0円になってしまい不自然)。forecastShareBasisの前後関係だけで機械的に
    判断せず、疑わしい場合は決算短信本体(pdfUrl)の「配当の状況」欄と脚注、または会社の
    適時開示・ニュースリリースの「年間配当予想」記載を必ず確認する(Web検索も有効)。

【再確認の期限切れ(RECHECK_AFTER_DAYS)】
basis_dateが変わらない限り永久にスキップし続けると、「確認済み」とマーク
した後にJ-Quantsの開示一覧がまだ新しい開示を認識していない状態で会社側が
さらに別の開示(増配の修正等)を出した場合、それを二度と検知できない
(2026-12-01に8316三井住友FGで実際に発生: 2026-07-31時点では確認済みだったが
2026-11-13の増配修正を見逃していた)。これを防ぐため、--mark-checkedは
basis_dateに加えて確認日付(checked_at)も記録し、RECHECK_AFTER_DAYS(60日)
を過ぎたら、basis_dateが変わっていなくても一覧に再度出す(API呼び出しが
増えるが、見逃しを防ぐためのトレードオフ)。旧形式(文字列のみ)の記録は
確認日付不明として扱い、次回実行時に必ず再確認対象になる。
"""
from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

STOCKS_FILE = Path(__file__).resolve().parent / "stocks.json"
EDINET_CODES_FILE = Path(__file__).resolve().parent / "edinet_codes.json"
CHECKED_STATE_FILE = Path(__file__).resolve().parent / ".stale_basis_checked.json"

RECHECK_AFTER_DAYS = 60


def load_checked_state() -> dict[str, dict]:
    """{code: {"basis_date": ..., "checked_at": ...}} を返す。

    旧形式({code: "YYYY-MM-DD"})はcheck_at不明として扱い、呼び出し側で
    必ず再確認対象になるようchecked_atを古い日付で補完する。
    """
    if not CHECKED_STATE_FILE.exists():
        return {}
    raw = json.loads(CHECKED_STATE_FILE.read_text(encoding="utf-8"))
    state = {}
    for code, value in raw.items():
        if isinstance(value, str):
            state[code] = {"basis_date": value, "checked_at": "2000-01-01"}
        else:
            state[code] = value
    return state


def mark_checked(codes: list[str]) -> None:
    data = json.loads(STOCKS_FILE.read_text(encoding="utf-8"))
    stocks = {s["code"]: s for s in data["stocks"]}
    state = load_checked_state()
    today_str = date.today().strftime("%Y-%m-%d")
    for code in codes:
        stock = stocks.get(code)
        if not stock:
            print(f"  {code}: stocks.jsonに見つからないためスキップ")
            continue
        basis_date = (stock.get("locked_targets") or {}).get("basis_date")
        if not basis_date:
            continue
        state[code] = {"basis_date": basis_date, "checked_at": today_str}
    CHECKED_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"確認済みとして記録: {len(codes)}件")


def find_display_mismatches() -> list[dict]:
    """forecast_dividend(表示値)とlocked_targets.forecast_dividend_basis(買いライン
    の計算基準)の不一致を検出する。API呼び出し不要、stocks.jsonのみで判定できる。"""
    data = json.loads(STOCKS_FILE.read_text(encoding="utf-8"))
    mismatches = []
    for s in data["stocks"]:
        locked = s.get("locked_targets") or {}
        basis = locked.get("forecast_dividend_basis")
        fd = s.get("forecast_dividend")
        if basis is None or fd is None:
            continue
        if float(basis) != float(fd):
            mismatches.append({
                "code": s["code"],
                "name": s["name"],
                "forecast_dividend": fd,
                "forecast_dividend_basis": basis,
                "basis_date": locked.get("basis_date"),
            })
    return mismatches


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--mark-checked":
        if len(sys.argv) < 3:
            print("使い方: python watchlist_v2/find_stale_basis.py --mark-checked CODE1,CODE2,...")
            sys.exit(1)
        mark_checked(sys.argv[2].split(","))
        return

    mismatches = find_display_mismatches()
    print(f"表示値とロック済み基準値の不一致: {len(mismatches)}件")
    for m in mismatches:
        print(
            f"  {m['code']} {m['name']}: 表示={m['forecast_dividend']}円"
            f" ロック済み基準={m['forecast_dividend_basis']}円(基準日{m['basis_date']})"
        )
    print()

    threshold_days = int(sys.argv[1]) if len(sys.argv) > 1 else 84

    data = json.loads(STOCKS_FILE.read_text(encoding="utf-8"))
    edinet_codes: dict[str, str] = json.loads(EDINET_CODES_FILE.read_text(encoding="utf-8"))
    checked_state = load_checked_state()
    today = date.today()

    stale = []
    already_checked_count = 0
    for s in data["stocks"]:
        locked = s.get("locked_targets") or {}
        basis_date = locked.get("basis_date")
        if not basis_date:
            continue
        bd = date.fromisoformat(basis_date)
        days = (today - bd).days
        if days < threshold_days:
            continue
        checked = checked_state.get(s["code"])
        if checked and checked.get("basis_date") == basis_date:
            checked_at = date.fromisoformat(checked["checked_at"])
            if today - checked_at < timedelta(days=RECHECK_AFTER_DAYS):
                already_checked_count += 1
                continue
        stale.append({
            "code": s["code"],
            "name": s["name"],
            "basis_date": basis_date,
            "days": days,
            "forecast_dividend_basis": locked.get("forecast_dividend_basis"),
            "edinet_code": edinet_codes.get(s["code"]),
        })

    stale.sort(key=lambda x: x["days"], reverse=True)

    print(
        f"基準日から{threshold_days}日以上経過した銘柄: {len(stale)}件"
        f"(確認済みのため除外: {already_checked_count}件)"
    )
    for x in stale:
        weeks = x["days"] / 7
        print(
            f"  {x['code']} {x['name']}: 基準日{x['basis_date']}"
            f"（{x['days']}日/{weeks:.1f}週経過） 現在の予想配当基準={x['forecast_dividend_basis']}"
            f" edinet_code={x['edinet_code']}"
        )


if __name__ == "__main__":
    main()
