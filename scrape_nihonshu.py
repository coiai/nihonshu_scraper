import argparse
from bs4 import BeautifulSoup
import csv
import re
from pathlib import Path

kana_re = re.compile(r'^[ぁ-んァ-ンー・･ｦ-ﾟ\s]+$')
loc_hint_re = re.compile(r'[市町村郡区道府県都]')

def log(msg: str):
    print(f"[LOG] {msg}")

def load_html(html_path: str) -> str:
    """Load HTML from local file."""
    log(f"Loading HTML from: {html_path}")
    with open(html_path, 'r', encoding='utf-8') as f:
        html = f.read()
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
    - brewery: 先頭〜最後の地名かっこの前（地名かっこがない場合は全体）
    - location: 全かっこの中で、ひらがな以外かつ 市/町/村/郡/区/道/府/県/都 を含む最後のもの
    """
    txt = txt.strip()
    if not txt:
        return "", ""

    # location 候補を全部見る（地名を含むかっこを探す）
    loc = ""
    last_location_paren_end = -1
    for match in re.finditer(r"[（(]([^）)]+)[）)]", txt):
        inside = match.group(1).strip()
        # かなだけなら無視（ふりがな等）
        if kana_re.match(inside):
            continue
        # 地名っぽいなら候補に（最後の候補が優先される）
        if loc_hint_re.search(inside):
            loc = inside
            last_location_paren_end = match.end()

    # brewery 名（最後の地名かっこの前まで、地名かっこがない場合は全体）
    if last_location_paren_end > 0:
        brewery = txt[:match.start()].strip()
    else:
        brewery = txt.strip()

    return brewery, loc

def is_prefecture_heading_container(tag):
    """Check if tag is a prefecture-level heading container (mw-heading3 div)."""
    if not tag or not getattr(tag, "name", None):
        return False
    if tag.name != "div":
        return False
    classes = tag.get("class", [])
    return "mw-heading" in classes and "mw-heading3" in classes

def is_brewery_start(tag):
    """Check if tag is a brewery start (p tag containing b as direct child)."""
    if not tag or tag.name != "p":
        return False
    return tag.find("b", recursive=False) is not None

def gather_brewery_lists(start_tag):
    """
    Gather all ul and dl tags following a brewery p tag until:
    - Next brewery (p tag with b)
    - Next prefecture heading (h2/h3 or mw-heading3 div)
    Uses document-order traversal to respect brewery boundaries.
    Returns list of (list_type, items) where list_type is 'ul' or 'dl'
    """
    lists = []
    processed_tags = set()
    
    for element in start_tag.next_elements:
        if not getattr(element, "name", None):
            continue
        
        if id(element) in processed_tags:
            continue
        
        if element.name == "p" and element.find("b", recursive=False):
            break
        
        if element.name in ("h2", "h3"):
            break
        if is_prefecture_heading_container(element):
            break
        
        if element.name == "ul":
            processed_tags.add(id(element))
            items = []
            for li in element.find_all("li", recursive=False):
                raw = " ".join(li.stripped_strings).strip()
                if raw:
                    items.append(raw)
            if items:
                lists.append(("ul", items))
        
        elif element.name == "dl":
            processed_tags.add(id(element))
            items = []
            for dd in element.find_all("dd", recursive=False):
                raw = " ".join(dd.stripped_strings).strip()
                if raw:
                    items.append(raw)
            if items:
                lists.append(("dl", items))
    
    return lists

def process_brewery_block(p_tag, prefecture, rows):
    """Process a single brewery block (p tag + following ul/dl lists)."""
    txt = " ".join(p_tag.stripped_strings).strip()
    if not txt:
        return 0
    
    txt = txt.replace("[編集]", "").strip()
    
    brewery, location = parse_brewery_and_location(txt)
    if not brewery:
        return 0
    
    lists = gather_brewery_lists(p_tag)
    if not lists:
        return 0
    
    count = 0
    for list_type, items in lists:
        for raw in items:
            raw = re.sub(r'\[\d+\]', '', raw).strip()
            if not raw:
                continue
            
            if raw.startswith("出典:"):
                continue
            
            brand, brand_kana, _ = split_main_and_kana(raw)
            rows.append([
                prefecture,
                brewery,
                location,
                brand,
                brand_kana,
            ])
            count += 1
    
    return count

def main():
    parser = argparse.ArgumentParser(description='Scrape Japanese sake brands from Wikipedia HTML')
    parser.add_argument('--html', type=str, default='日本酒の銘柄一覧 - Wikipedia.html',
                        help='Path to the HTML file (default: 日本酒の銘柄一覧 - Wikipedia.html)')
    args = parser.parse_args()
    
    html = load_html(args.html)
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

        local_count = 0
        processed_p_tags = set()
        seen_current_h3 = False
        
        for element in heading_container.next_elements:
            if not getattr(element, "name", None):
                continue

            if element.name == "h3":
                if not seen_current_h3 and element == h3:
                    seen_current_h3 = True
                    continue
                else:
                    break
            
            if element.name == "h2":
                break
            if is_prefecture_heading_container(element):
                break

            if element.name == "p" and element.find("b", recursive=False):
                if id(element) not in processed_p_tags:
                    processed_p_tags.add(id(element))
                    local_count += process_brewery_block(element, prefecture, rows)

        log(f"  [PREF DONE] {prefecture}: {local_count} brands")

    log(f"Total extracted rows: {len(rows)}")

    # CSV 出力
    with open("nihonshu_meigara.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["prefecture", "brewery", "location", "brand", "brand_kana"])
        writer.writerows(rows)

    print(f"{len(rows)} rows written to nihonshu_meigara.csv")

if __name__ == "__main__":
    main()
