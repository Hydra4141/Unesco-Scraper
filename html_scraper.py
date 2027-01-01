import html
import re
from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup
from selenium import webdriver

BASE_DIR = Path(__file__).resolve().parent
PAGES_DIR = BASE_DIR / "pages"
DATA_DIR = BASE_DIR / "data"
COLUMNS = ["restaurant", "rating", "review_date", "visit_date", "review", "source_file"]

CARD_SELECTOR = "[data-test-target='HR_CC_CARD'], [data-automation='reviewCard'], div.review-container"
TEXT_SELECTOR = "[data-test-target='review-body'], [data-automation^='reviewText'], p.partial_entry"


def parse_rating(card):
    for node in card.select("svg title, svg[aria-label], [data-automation='bubbleRatingImage'], span.ui_bubble_rating"):
        label = " ".join([node.get("aria-label", ""), node.get_text(" "), *node.get("class", [])])
        match = re.search(r"([1-5])(?:\.0)? of 5|bubble_([1-5])0", label)
        if match:
            return int(match.group(1) or match.group(2))
    return None


def parse_page(soup, source_file):
    heading = soup.select_one("h1")
    restaurant = heading.get_text(strip=True) if heading else Path(source_file).stem
    rows = []
    for card in soup.select(CARD_SELECTOR):
        text = card.get_text(" ", strip=True)
        body = card.select_one(TEXT_SELECTOR)
        written = re.search(r"(?:Written|Reviewed) ([A-Z][a-z]+ \d{1,2}, \d{4})", text)
        old_date = card.select_one("span.ratingDate")
        visit = re.search(r"Date of visit:\s*([A-Z][a-z]+ \d{4})", text) or re.search(
            r"\b([A-Z][a-z]{2,8} \d{4})\s*•", text
        )
        review_date = written.group(1) if written else None
        if review_date is None and old_date:
            review_date = old_date.get("title")
        rows.append(
            {
                "restaurant": restaurant,
                "rating": parse_rating(card),
                "review_date": review_date,
                "visit_date": visit.group(1) if visit else None,
                "review": body.decode_contents() if body else None,
                "source_file": source_file,
            }
        )
    return rows


def read_pages(files):
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    options.add_experimental_option("prefs", {"profile.managed_default_content_settings.javascript": 2})
    driver = webdriver.Chrome(options=options)
    rows = []
    try:
        for file in files:
            driver.get(file.as_uri())
            found = parse_page(BeautifulSoup(driver.page_source, "html.parser"), file.name)
            print(f"{file.name}: {len(found)} yorum kartı")
            rows.extend(found)
    finally:
        driver.quit()
    return rows


def clean_reviews(raw_df):
    df = raw_df.copy()
    df["review"] = (
        df["review"]
        .astype("string")
        .str.replace(r"(?s)<!--.*?-->|</?[a-zA-Z][^>]*>", " ", regex=True)
        .map(html.unescape, na_action="ignore")
        .astype("string")
        .str.replace(r"\s+", " ", regex=True)
        .str.strip()
        .replace("", pd.NA)
    )
    df["rating"] = pd.to_numeric(df["rating"], errors="coerce").astype("Int64")
    df["review_date"] = pd.to_datetime(df["review_date"], format="mixed", errors="coerce").dt.strftime("%Y-%m-%d")
    visit = df["visit_date"].astype("string").str.replace(r"^([A-Za-z]{3})[a-z]*", r"\1", regex=True)
    df["visit_date"] = pd.to_datetime(visit, format="%b %Y", errors="coerce").dt.strftime("%Y-%m")
    df = df.dropna(subset=["rating", "review"])
    return df.drop_duplicates(subset=["restaurant", "review"]).reset_index(drop=True)


def main():
    PAGES_DIR.mkdir(exist_ok=True)
    files = sorted(PAGES_DIR.glob("*.htm*"))
    if not files:
        print(f"HTML dosyalarını şu klasöre koyun: {PAGES_DIR}")
        return

    raw_df = pd.DataFrame(read_pages(files), columns=COLUMNS)
    clean_df = clean_reviews(raw_df)
    if clean_df.empty:
        print("Yorum bulunamadı, dosyalar değiştirilmedi.")
        return

    DATA_DIR.mkdir(exist_ok=True)
    raw_df.to_csv(DATA_DIR / "raw_reviews.csv", index=False, encoding="utf-8-sig")
    clean_df.to_csv(DATA_DIR / "burgos_reviews.csv", index=False, encoding="utf-8-sig")
    clean_df.to_excel(DATA_DIR / "burgos_reviews.xlsx", index=False)
    print(f"Ham satır: {len(raw_df)} | Temiz satır: {len(clean_df)}")


if __name__ == "__main__":
    main()
