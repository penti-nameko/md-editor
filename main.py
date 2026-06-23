import sys
import re
import markdown
from markdown.preprocessors import Preprocessor
from markdown.extensions import Extension
from PyQt6.QtWidgets import QApplication, QMainWindow, QSplitter, QPlainTextEdit, QFileDialog, QSizePolicy
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtCore import Qt
from pygments.formatters import HtmlFormatter


# =========================================================================
# Qiita拡張: ":::note info/warn/alert ... :::" 記法をHTMLに変換する
# Qiita公式チートシート（https://qiita.com/Qiita/items/c686397e4a0f4f11683d）
# に準拠した「Note - 補足説明」記法をサポートするためのプリプロセッサ。
# =========================================================================
class QiitaNotePreprocessor(Preprocessor):
    # :::note, :::note info, :::note warn, :::note alert に対応
    NOTE_START_RE = re.compile(r'^:::note(?:\s+(info|warn|alert))?\s*$')
    NOTE_END_RE = re.compile(r'^:::\s*$')

    # noteの種類ごとに付けるCSSクラスとラベル
    NOTE_LABELS = {
        'info': 'qiita-note-info',
        'warn': 'qiita-note-warn',
        'alert': 'qiita-note-alert',
    }

    def run(self, lines):
        new_lines = []
        i = 0
        n = len(lines)
        while i < n:
            start_match = self.NOTE_START_RE.match(lines[i])
            if start_match:
                note_type = start_match.group(1) or 'info'
                css_class = self.NOTE_LABELS.get(note_type, 'qiita-note-info')
                body = []
                i += 1
                # 終端の ":::" まで取り込む
                while i < n and not self.NOTE_END_RE.match(lines[i]):
                    body.append(lines[i])
                    i += 1
                # 終端の ":::" をスキップ
                if i < n:
                    i += 1

                # note内部もMarkdownとして処理させるため、
                # HTMLブロックの前後に空行を入れてmarkdown.markdown()に再帰処理させる
                new_lines.append('')
                new_lines.append(f'<div class="qiita-note {css_class}" markdown="1">')
                new_lines.append('')
                new_lines.extend(body)
                new_lines.append('')
                new_lines.append('</div>')
                new_lines.append('')
            else:
                new_lines.append(lines[i])
                i += 1
        return new_lines


class QiitaNoteExtension(Extension):
    def extendMarkdown(self, md):
        md.preprocessors.register(QiitaNotePreprocessor(md), 'qiita_note', 26)


# =========================================================================
# Qiita拡張: コードブロックのファイル名表記 ```lang:filename.ext を
# 通常の ```lang として fenced_code / codehilite に渡しつつ、
# ファイル名をキャプションとして表示するためのプリプロセッサ。
# 例:
#   ```python:qiita.py
#   print('Hello')
#   ```
# =========================================================================
class QiitaCodeFilenamePreprocessor(Preprocessor):
    FENCE_RE = re.compile(r'^(?P<fence>```|~~~)(?P<lang>[\w+-]*):(?P<filename>[^\s`]+)\s*$')

    def run(self, lines):
        new_lines = []
        for line in lines:
            m = self.FENCE_RE.match(line)
            if m:
                fence = m.group('fence')
                lang = m.group('lang')
                filename = m.group('filename')
                # ファイル名をキャプションとして先に出力（HTMLブロックとして空行で区切る）
                new_lines.append('')
                new_lines.append(f'<div class="qiita-code-filename">{filename}</div>')
                new_lines.append('')
                # 言語指定だけを残した通常のfenced codeに変換
                new_lines.append(f'{fence}{lang}')
            else:
                new_lines.append(line)
        return new_lines


class QiitaCodeFilenameExtension(Extension):
    def extendMarkdown(self, md):
        # qiita_note(優先度26)より前に処理して、コードブロックの中身を壊さないようにする
        md.preprocessors.register(QiitaCodeFilenamePreprocessor(md), 'qiita_code_filename', 27)


# =========================================================================
# Qiita拡張: "- [ ] タスク" / "- [x] タスク" のタスクリスト（チェックボックス）記法。
# python-markdown標準には無いため、リスト行を直接HTMLのチェックボックスに変換する。
# =========================================================================
class QiitaTaskListPreprocessor(Preprocessor):
    TASK_RE = re.compile(r'^(?P<indent>\s*)[-*+]\s+\[(?P<check>[ xX])\]\s+(?P<text>.*)$')

    def run(self, lines):
        new_lines = []
        for line in lines:
            m = self.TASK_RE.match(line)
            if m:
                indent = m.group('indent')
                checked = 'checked' if m.group('check').lower() == 'x' else ''
                text = m.group('text')
                checkbox = (
                    f'{indent}- <input type="checkbox" disabled {checked}> {text}'
                )
                new_lines.append(checkbox)
            else:
                new_lines.append(line)
        return new_lines


class QiitaTaskListExtension(Extension):
    def extendMarkdown(self, md):
        # リスト構文がfenced_code等で解釈される前に変換する
        md.preprocessors.register(QiitaTaskListPreprocessor(md), 'qiita_task_list', 28)


# Markdownエディタ本体のクラス
class MarkdownEditor(QMainWindow):
    def __init__(self):
        super().__init__()
        # ウィンドウのタイトルと初期サイズを設定
        self.setWindowTitle("Python Markdown Editor (Qiita風プレビュー)")
        self.setGeometry(100, 100, 1200, 650)

        # Pygmentsを使って、コードハイライト用のCSSスタイルを生成
        # これにより、プレビュー画面のソースコードが色分けされる。
        # 'github'スタイルはPygmentsのバージョンによっては提供されないため、
        # 利用できない場合はGitHub風の見た目に近い'friendly'にフォールバックする。
        try:
            self.code_css = HtmlFormatter(style='github').get_style_defs('.codehilite')
        except Exception:
            self.code_css = HtmlFormatter(style='friendly').get_style_defs('.codehilite')

        # 画面を左右に分割するスプリッターを作成（水平方向）
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # 1. 左側：Markdownテキストの入力エリア
        # Macでの自動記号変換を防ぐため、QPlainTextEditを使用
        self.editor = QPlainTextEdit()
        # プレースホルダーテキストには、Qiitaチートシートを参照した
        # よく使う記法のサンプルを初期表示しておく（参考用）
        self.editor.setPlainText(self.qiita_cheatsheet_sample())
        # テキストが変更されるたびにプレビューを更新するシグナル・スロットを設定
        self.editor.textChanged.connect(self.update_preview)
        # スプリッターにエディタを追加
        splitter.addWidget(self.editor)

        # 2. 右側：Markdownのプレビュー表示エリア
        # QtWebEngineViewを使用して、HTMLをレンダリング（表示）する
        self.preview = QWebEngineView()
        # プレビュー画面が自動的にサイズ調整されるように設定
        self.preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        # スプリッターにプレビューを追加
        splitter.addWidget(self.preview)

        # 初期表示の幅を左右5:5に設定
        splitter.setSizes([600, 600])
        # スプリッターをメインウィンドウの中央に配置
        self.setCentralWidget(splitter)

        # 初期状態のプレビューを表示
        self.update_preview()

    # Qiitaのチートシートを参考にしたサンプル本文（編集の出発点・記法リファレンス代わり）
    def qiita_cheatsheet_sample(self):
        return (
            "# Qiita風 Markdown エディタ\n"
            "\n"
            "ここに記事を書くと右側にQiita風のプレビューが表示されます。\n"
            "\n"
            "## 基本的な装飾\n"
            "\n"
            "**太字** や *イタリック* 、~~取り消し線~~ が使えます。\n"
            "\n"
            "## コードブロック（ファイル名つき）\n"
            "\n"
            "```python:qiita.py\n"
            "print('The best way to log and share programmers knowledge.')\n"
            "```\n"
            "\n"
            "## Note記法（補足説明）\n"
            "\n"
            ":::note info\n"
            "これは補足情報です。infoは省略可能です。\n"
            ":::\n"
            "\n"
            ":::note warn\n"
            "これは警告メッセージです。\n"
            ":::\n"
            "\n"
            ":::note alert\n"
            "これはより強い警告メッセージです。\n"
            ":::\n"
            "\n"
            "## リスト・タスクリスト\n"
            "\n"
            "- [ ] 未完了タスク\n"
            "- [x] 完了タスク\n"
            "\n"
            "## テーブル\n"
            "\n"
            "| 項目 | 説明 |\n"
            "| --- | --- |\n"
            "| Qiita | プログラマ向け情報共有サービス |\n"
            "\n"
            "## 折りたたみ（details）\n"
            "\n"
            "<details><summary>クリックして開く</summary>\n"
            "\n"
            "折りたたまれた本文です。\n"
            "</details>\n"
            "\n"
            "## 脚注\n"
            "\n"
            "本文中に脚注をつけられます[^note1]。\n"
            "\n"
            "[^note1]: これが脚注の内容です。\n"
        )

    # MarkdownテキストをHTMLに変換し、プレビュー画面を更新するメソッド
    def update_preview(self):
        # エディタから現在のテキストを取得
        md_text = self.editor.toPlainText()

        # Markdown変換の設定
        # codehilite拡張のオプション（行番号オフ、言語の自動推測オフ）
        extension_configs = {
            'codehilite': {
                'linenums': False,  # 行番号を表示する場合はTrueに
                'guess_lang': False,  # 言語の自動推測をオフにして挙動を安定させる
            }
        }

        # MarkdownをHTMLに変換
        # 標準拡張: 'extra'（テーブル・脚注・略語など）, 'codehilite'（ハイライト）,
        #          'fenced_code'（```で囲む形式）, 'sane_lists', 'nl2br'
        # Qiita独自拡張: QiitaNoteExtension（:::note記法）,
        #               QiitaCodeFilenameExtension（```lang:filename記法）
        html_content = markdown.markdown(
            md_text,
            extensions=[
                'extra',          # tables, footnotes, abbr など（GFM互換の土台）
                'codehilite',
                'fenced_code',
                'sane_lists',
                'nl2br',
                QiitaCodeFilenameExtension(),
                QiitaNoteExtension(),
                QiitaTaskListExtension(),
            ],
            extension_configs=extension_configs,
        )

        # HTMLの完全な構造を作成し、生成したCSS（self.code_css）と
        # プレビュー画面の見た目を整えるための基本的なCSSを埋め込む
        # MathJaxはCDNから読み込み、Qiitaと同様に $`...`$ ／ ```math``` の数式表示に対応させる
        full_html = f"""
        <html>
        <head>
            <meta charset="utf-8">
            <script>
                window.MathJax = {{
                    tex: {{
                        inlineMath: [['$`', '`$']],
                        processEscapes: true
                    }},
                    options: {{
                        skipHtmlTags: ['script', 'noscript', 'style', 'textarea', 'pre']
                    }}
                }};
            </script>
            <script src="https://cdnjs.cloudflare.com/ajax/libs/mathjax/3.2.2/es5/tex-mml-chtml.js"></script>
            <style>
                /* 基本的なスタイリング（Qiitaの記事ページに寄せた配色・余白） */
                body {{
                    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif, "Apple Color Emoji", "Segoe UI Emoji";
                    font-size: 16px;
                    line-height: 1.6;
                    word-wrap: break-word;
                    padding: 30px;
                    color: #24292e;
                    background-color: #fff;
                }}
                /* 見出しのスタイル */
                h1, h2, h3, h4 {{ margin-top: 24px; margin-bottom: 16px; font-weight: 600; line-height: 1.25; }}
                h1 {{ padding-bottom: 0.3em; font-size: 2em; border-bottom: 1px solid #eaecef; }}
                h2 {{ padding-bottom: 0.3em; font-size: 1.5em; border-bottom: 1px solid #eaecef; }}
                /* コードブロック（全体）のスタイル */
                .codehilite {{
                    background-color: #f6f8fa;
                    padding: 16px;
                    overflow: auto;
                    font-size: 85%;
                    line-height: 1.45;
                    border-radius: 3px;
                }}
                /* インラインコードとコードブロック内のフォントスタイル */
                code, pre {{ font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace; font-size: 12px; }}
                /* インラインコード（``で囲む）のスタイル */
                :not(pre) > code {{
                    padding: 0.2em 0.4em;
                    margin: 0;
                    font-size: 85%;
                    background-color: rgba(27,31,35,0.05);
                    border-radius: 3px;
                }}
                /* テーブル（Qiita風） */
                table {{ border-collapse: collapse; width: 100%; margin-bottom: 16px; }}
                table th, table td {{ border: 1px solid #dfe2e5; padding: 6px 13px; }}
                table th {{ background-color: #f6f8fa; font-weight: 600; }}
                table tr:nth-child(2n) {{ background-color: #f6f8fa; }}
                /* コードブロックのファイル名キャプション（```lang:filename） */
                .qiita-code-filename {{
                    background-color: #555;
                    color: #fff;
                    font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
                    font-size: 12px;
                    padding: 4px 12px;
                    border-radius: 3px 3px 0 0;
                    margin-bottom: -16px;
                    margin-top: 16px;
                }}
                /* Note記法（補足説明） */
                .qiita-note {{
                    padding: 12px 16px;
                    margin: 16px 0;
                    border-radius: 3px;
                }}
                .qiita-note p {{ margin: 0; }}
                .qiita-note-info {{ background-color: #e3f2fd; border-left: 4px solid #2196f3; }}
                .qiita-note-warn {{ background-color: #fff8e1; border-left: 4px solid #ffb300; }}
                .qiita-note-alert {{ background-color: #ffebee; border-left: 4px solid #e53935; }}
                /* 引用 */
                blockquote {{
                    margin: 0 0 16px 0;
                    padding: 0 1em;
                    color: #6a737d;
                    border-left: 0.25em solid #dfe2e5;
                }}
                /* details/summary（折りたたみ） */
                details {{
                    border: 1px solid #dfe2e5;
                    border-radius: 3px;
                    padding: 8px 16px;
                    margin-bottom: 16px;
                }}
                summary {{ font-weight: 600; cursor: pointer; }}
                /* 脚注 */
                .footnote {{ font-size: 85%; color: #6a737d; }}

                /* Pygmentsが生成した、色分け用のCSSルールをここに挿入 */
                {self.code_css}
            </style>
        </head>
        <body>
            {html_content}
        </body>
        </html>
        """

        # 完成したHTMLをプレビュー画面にセット
        self.preview.setHtml(full_html)


# アプリケーションの実行エントリーポイント
if __name__ == "__main__":
    # QApplicationインスタンスを作成
    app = QApplication(sys.argv)

    # メインウィンドウ（MarkdownEditor）のインスタンスを作成
    window = MarkdownEditor()

    # ウィンドウを表示
    window.show()

    # アプリケーションのメインイベントループを開始し、終了コードを返す
    sys.exit(app.exec())