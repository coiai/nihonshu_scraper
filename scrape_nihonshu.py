import requests
from bs4 import BeautifulSoup
import csv
import re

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

kana_re = re.compile(r'^[ぁ-んァ-ンー・･ｦ-ﾟ\s]+$')
loc_hint_re = re.compile(r'[市町村郡区道府県都]')

def log(msg: str):
    print(f"[LOG] {msg}")

def fetch_html() -> str:
    log("Requesting Wikipedia API...")
    res = requests.get(API_URL, headers=HEADERS, params=PARAMS)
    log(f"Response status: {res.status_code}")
    res.raise_for_status()
    data = res.json()
    if "parse" not in data or "text" not in data["parse"]:
        raise RuntimeError("Invalid API response structure.")
    html = data["parse"]["text"]
    log(f"HTML length: {len(html)}")
    return html

def split_main_and_kana(text: str):
    """
    「名前（かな）」 or 「名前(かな)」を
    main, kana, rest に分解する。
    かっこ内がかな以外を含む場合は kana 扱いしない。
    """
    text = text.strip()
    for op, cl in (("（", "）"), ("(", ")")):
        if op in text and cl in text and text.index(op) < text.index(cl):
            i = text.index(op)
            j = text.index(cl, i + 1)
            main = text[:i].strip()
            inside = text[i + 1:j].strip()
            rest = text[j + 1 :].strip()
            if kana_re.match(inside):
                return main, inside, rest
            else:
                return (main or text), "", rest
    return text, "", ""

def parse_brewery_and_location(txt: str):
    """
    酒蔵行テキストから brewery, location を推定。
    - brewery: 先頭〜最初のかっこの前
    - location: 全かっこの中で、ひらがな以外かつ 市/町/村/郡/区/道/府/県/都 を含む最後のもの
    """
    txt = txt.strip()
    if not txt:
        return "", ""

    # brewery 名（最初のかっこの前）
    first_paren_pos = min(
        [p for p in [txt.find("（"), txt.find("(")] if p != -1] or [-1]
    )
    if first_paren_pos == -1:
        brewery = txt
    else:
        brewery = txt[:first_paren_pos].strip()

    # location 候補を全部見る
    loc = ""
    for inside in re.findall(r"[（(]([^）)]+)[）)]", txt):
        inside = inside.strip()
        # かなだけなら無視（ふりがな等）
        if kana_re.match(inside):
            continue
        # 地名っぽいなら候補に（最後の候補が優先される）
        if loc_hint_re.search(inside):
            loc = inside

    return brewery, loc

def main():
    html = fetch_html()
    soup = BeautifulSoup(html, "html.parser")

    content = soup.find("div", class_="mw-parser-output") or soup
    log(f"Using content tag: {content.name}")

    # 「銘柄一覧」h2 を確認
    meigara_h2 = None
    for h2 in content.find_all("h2"):
        if "銘柄一覧" in h2.get_text():
            meigara_h2 = h2
            break
    if not meigara_h2:
        raise RuntimeError("銘柄一覧セクションが見つかりませんでした。")
    log(f"'銘柄一覧' h2 OK")

    rows = []

    # 全 h3（都道府県）を走査
    h3_list = content.find_all("h3")
    log(f"Found {len(h3_list)} <h3> tags (prefecture candidates).")

    for h3 in h3_list:
        pref_text = h3.get_text(" ", strip=True).replace("[編集]", "").strip()
        if not pref_text:
            continue

        # この h3 が「銘柄一覧」内か確認
        parent_h2 = h3.find_previous("h2")
        if not parent_h2 or "銘柄一覧" not in parent_h2.get_text(" ", strip=True):
            continue

        prefecture = pref_text
        log(f"[PREF] {prefecture}")

        # h3 を含む見出しコンテナ（mw-heading3）の次の兄弟から見る
        heading_container = h3.parent
        if "mw-heading" not in " ".join(heading_container.get("class", [])):
            heading_container = h3

        tag = heading_container.next_sibling
        current_brewery = ""
        current_location = ""
        local_count = 0
        step = 0

        while tag:
            step += 1
            if step > 8000:
                log(f"  [WARN] step limit under {prefecture}, break.")
                break

            if not getattr(tag, "name", None):
                tag = tag.next_sibling
                continue

            # 次の県 or セクションで終了
            if tag.name in ("h3", "h2"):
                break

            # 酒蔵行候補
            if tag.name in ("p", "div"):
                txt = " ".join(tag.stripped_strings).strip()
                if txt:
                    brewery, loc = parse_brewery_and_location(txt)
                    # brewery がそれなりにあれば更新
                    if brewery:
                        current_brewery = brewery
                        if loc:
                            current_location = loc
                tag = tag.next_sibling
                continue

            # 銘柄リスト（直前に brewery 情報がある前提）
            if tag.name == "ul" and current_brewery:
                for li in tag.find_all("li", recursive=False):
                    raw = " ".join(li.stripped_strings).strip()
                    if not raw:
                        continue
                    brand, brand_kana, _ = split_main_and_kana(raw)
                    rows.append([
                        prefecture,
                        current_brewery,
                        current_location,
                        brand,
                        brand_kana,
                    ])
                    local_count += 1
                tag = tag.next_sibling
                continue

            tag = tag.next_sibling

        log(f"  [PREF DONE] {prefecture}: {local_count} rows")

    log(f"Total extracted rows: {len(rows)}")

    # CSV 出力
    with open("nihonshu_meigara.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["prefecture", "brewery", "location", "brand", "brand_kana"])
        writer.writerows(rows)

    print(f"{len(rows)} rows written.")

if __name__ == "__main__":
    main()