"""render.pyが出力するrendered.html(断片)を、Artifactとして公開できる完全なHTML文書に包む。

claude-artifactsのpublish_filesは文書を自動で包まないため、従来のArtifactツールが付けていた
ラッパー(doctype・文字コード・viewport・基本CSS)をここで付ける。

使い方:
  python watchlist_v2/wrap_for_publish.py <出力先パス>
"""
from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent / "rendered.html"

PREFIX = (
    '<!doctype html><html lang="ja"><head><meta charset=utf8>'
    '<meta name=viewport content="width=device-width,initial-scale=1,viewport-fit=cover">'
    '<style>:root{color-scheme:light;box-sizing:border-box;padding-top:env(safe-area-inset-top,0px);'
    'padding-bottom:env(safe-area-inset-bottom,0px)}html{scroll-padding-top:env(safe-area-inset-top,0px)}'
    'body{margin:0;padding:0;font:14px -apple-system,BlinkMacSystemFont,sans-serif;background:#fff;color:#000}'
    'img{max-width:100%}[hidden]:not([hidden=until-found i]){display:none!important}</style></head><body>\n'
)
SEARCH_META = (
    '<meta name="claude:search" content="日本の高配当株のウォッチリスト。各銘柄の株価・予想配当・配当利回り・'
    '第1〜3段階の判定・分割買いライン(買い1〜3)をスマホ向けのカード形式で一覧できる。銘柄名やコードでの検索と、'
    '総合判定での絞り込みができる。配当株スクリーニング、高配当株リストとも。">\n'
)
SUFFIX = "\n</body></html>\n"


def main() -> None:
    out = Path(sys.argv[1])
    body = SRC.read_text(encoding="utf-8")
    title_end = body.index("</title>") + len("</title>")
    wrapped = PREFIX + body[:title_end] + "\n" + SEARCH_META + body[title_end:].lstrip("\n") + SUFFIX
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(wrapped, encoding="utf-8")
    print(f"出力完了: {out} ({len(wrapped):,}文字)")


if __name__ == "__main__":
    main()
