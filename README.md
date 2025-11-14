# 任意の作業ディレクトリに移動
cd nihonshu_scraper

# 仮想環境の作成と有効化（macOS/Linux）
python3 -m venv venv
source venv/bin/activate

# 依存ライブラリのインストール
pip install -U pip
pip install requests beautifulsoup4

# 実行
python scrape_nihonshu.py

# 成功するとカレントディレクトリに CSV ができます
ls -lah nihonshu_meigara.csv