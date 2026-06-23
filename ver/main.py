import sys
import markdown
from PyQt6.QtWidgets import QApplication, QMainWindow, QSplitter, QTextEdit
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtCore import Qt

class MarkdownEditor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Python Markdown Editor")
        self.setGeometry(100, 100, 1000, 600)

        # 画面を左右に分割するスプリッター
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # 左側：Markdown入力エリア
        self.editor = QTextEdit()
        self.editor.setPlaceholderText("ここにMarkdownを入力してください...")
        self.editor.textChanged.connect(self.update_preview) # 文字が変わるたびにプレビューを更新
        splitter.addWidget(self.editor)

        # 右側：プレビュー表示エリア（Webブラウザの仕組みを利用）
        self.preview = QWebEngineView()
        splitter.addWidget(self.preview)

        # 初期表示の幅を5:5にする
        splitter.setSizes([500, 500])
        self.setCentralWidget(splitter)
        
        # 初期状態のプレビューを更新
        self.update_preview()

    def update_preview(self):
        # 1. 入力されたテキストを取得
        md_text = self.editor.toPlainText()
        
        # 2. MarkdownをHTMLに変換（拡張機能でテーブルやコードハイライトに対応）
        html_content = markdown.markdown(md_text, extensions=['extra', 'codehilite'])
        
        # 3. 見た目を整えるための簡単なCSSを適用
        full_html = f"""
        <html>
        <head>
            <style>
                body {{ font-family: sans-serif; line-height: 1.6; padding: 20px; color: #333; }}
                pre {{ background-fcolor: #f4f4f4; padding: 10px; border-radius: 5px; }}
                code {{ font-family: monospace; }}
                table {{ border-collapse: collapse; width: 100%; }}
                th, td {{ border: 1px solid #ddd; padding: 8px; }}
                th {{ background-color: #f2f2f2; }}
            </style>
        </head>
        <body>
            {html_content}
        </body>
        </html>
        """
        
        # 4. プレビュー画面にセット
        self.preview.setHtml(full_html)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MarkdownEditor()
    window.show()
    sys.exit(app.exec())