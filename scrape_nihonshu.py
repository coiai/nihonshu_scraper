import requests
from bs4 import BeautifulSoup
import csv

API_URL = "https://ja.wikipedia.org/w/api.php"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

PARAMS = {
    "action": "parse",
    "page": "日本酒の銘柄一覧",
    "prop": "text",
    "format": "json",
    "formatversion": 2,
}

def log(msg: str):
    print(f"[LOG] {msg}")

def fetch_html() -> str:
    log("Requesting Wikipedia API...")
    res = requests.get(API_URL, headers=HEADERS, params=PARAMS)
    log(f"Response status: {res.status_code}")
    res.raise_for_status()
    data = res.json()
    if "parse" not in data or "text" not in data["parse"]:
        log(f"Unexpected JSON keys: {list(data.keys())}")
        raise RuntimeError("Invalid API response structure.")
    html = data["parse"]["text"]
    log(f"HTML length: {len(html)}")
    return html

def main():
    html = fetch_html()
    soup = BeautifulSoup(html, "html.parser")

    # コンテンツ本体
    content = soup.find("div", class_="mw-parser-output") or soup
    log(f"Using content tag: {content.name}")

    # h2一覧（デバッグ用）
    h2_list = content.find_all("h2")
    log(f"Found {len(h2_list)} <h2> tags:")
    for i, h2 in enumerate(h2_list, start=1):
        log(f"  h2[{i}]: {h2.get_text(' ', strip=True)}")

    # 「銘柄一覧」h2の確認
    meigara_h2 = None
    for h2 in h2_list:
        if "銘柄一覧" in h2.get_text():
            meigara_h2 = h2
            break
    if not meigara_h2:
        log("ERROR: '銘柄一覧' h2 not found.")
        raise RuntimeError("銘柄一覧セクションが見つかりませんでした。")
    log(f"'銘柄一覧' h2 OK: {meigara_h2.get_text(' ', strip=True)}")

    rows = []

    # 「銘柄一覧」配下の h3 を都道府県とみなし、その区間内の li を全部拾う
    h3_list = content.find_all("h3")
    log(f"Found {len(h3_list)} <h3> tags (prefecture candidates).")

    for h3 in h3_list:
        h3_text = h3.get_text(" ", strip=True).replace("[編集]", "").strip()
        if not h3_text:
            continue

        # この h3 が属している直近の h2 を確認し、「銘柄一覧」配下だけ対象に
        parent_h2 = h3.find_previous("h2")
        if not parent_h2:
            continue
        if "銘柄一覧" not in parent_h2.get_text(" ", strip=True):
            continue

        prefecture = h3_text
        log(f"[PREF] {prefecture}")

        # h3 から次の h3/h2 までの範囲をスキャン
        tag = h3.next_sibling
        local_count = 0
        step = 0

        while tag:
            step += 1
            if step > 5000:
                log(f"  [WARN] step limit under {prefecture}, breaking.")
                break

            # テキストノードなどはスキップ（ただし中にliはないのでOK）
            if not getattr(tag, "name", None):
                tag = tag.next_sibling
                continue

            # 次の都道府県 or 次セクションに到達したら終了
            if tag.name in ("h3", "h2"):
                break

            # この範囲内にある li をすべて拾う（ネストも含めて）
            for li in tag.find_all("li"):
                entry = " ".join(li.stripped_strings).strip()
                if entry:
                    rows.append([prefecture, entry])
                    local_count += 1

            tag = tag.next_sibling

        log(f"  [PREF DONE] {prefecture}: {local_count} rows")

    log(f"Total extracted rows: {len(rows)}")

    # CSV 出力
    with open("nihonshu_meigara.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["prefecture", "entry_raw"])
        writer.writerows(rows)

    print(f"{len(rows)} rows written.")

if __name__ == "__main__":
    main()