import argparse
import html
import os
import random
import re
import time
from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

BASE = "https://www.tripadvisor.com"

GEO_ID = "g187491"
CITY_SLUG = "burgos"
LIST_URL = BASE + "/Restaurants-g187491-Burgos_Province_of_Burgos_Castile_and_Leon.html"
FALLBACK_URLS = [
    BASE
    + "/Restaurant_Review-g187491-d998683-Reviews-Restaurante_Ojeda-Burgos_Province_of_Burgos_Castile_and_Leon.html",
]

MAX_RESTAURANTS = 5
MAX_REVIEWS_PER_RESTAURANT = 30
PAGE_SIZE = 15
OUTPUT_DIR = Path(__file__).resolve().parent / "data"
COLUMNS = ["restaurant", "rating", "review_date", "visit_date", "review", "url"]

CARD_SELECTOR = (
    "[data-test-target='HR_CC_CARD'], "
    "[data-automation='reviewCard'], "
    "div.review-container"
)
TEXT_SELECTOR = (
    "[data-test-target='review-body'], "
    "[data-automation^='reviewText'], "
    "p.partial_entry"
)
RATING_SELECTOR = (
    "[data-automation='bubbleRatingImage'], "
    "svg title, "
    "svg[aria-label], "
    "span.ui_bubble_rating"
)

BLOCK_MARKERS = (
    "captcha-delivery",
    "access is temporarily restricted",
    "unusual activity",
    "verify you are a human",
    "security check",
    "please enable js and disable any ad blocker",
)


def is_blocked(driver):
    try:
        page = driver.page_source.lower()
        return any(marker in page for marker in BLOCK_MARKERS)
    except WebDriverException:
        return False


def accept_cookies(driver):
    selectors = [
        "#onetrust-accept-btn-handler",
        "button#onetrust-accept-btn-handler",
        "button[aria-label*='Accept']",
        "button[aria-label*='accept']",
    ]

    for selector in selectors:
        try:
            button = WebDriverWait(driver, 2).until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, selector))
            )
            button.click()
            time.sleep(1)
            return
        except (TimeoutException, WebDriverException):
            continue


def expand_reviews(driver):
    script = """
    for (const el of document.querySelectorAll('button, span[role="button"], a')) {
        const txt = (el.innerText || el.textContent || '').trim().toLowerCase();
        if (txt === 'read more' || txt === 'more' || txt === 'show more') {
            try { el.click(); } catch (e) {}
        }
    }
    """
    try:
        driver.execute_script(script)
    except WebDriverException:
        pass


def wait_for_manual_verification(driver, timeout=300):
    if not is_blocked(driver):
        return

    print(
        "\nDoğrulama/engel ekranı çıktı. Açık Chrome penceresinde kontrol edin "
        "(gerekirse ağı/IP'yi değiştirip sayfayı yenileyin)."
    )

    try:
        WebDriverWait(driver, timeout, poll_frequency=3).until(
            lambda d: not is_blocked(d)
        )
        time.sleep(random.uniform(3, 6))
        print("Engel kalktı, devam ediliyor.")
    except TimeoutException as exc:
        raise RuntimeError(
            "Doğrulama/engel 5 dakika içinde kalkmadı."
        ) from exc


def normalize_compare_url(url):
    return (url or "").split("#")[0].split("?")[0].rstrip("/")


def open_page(driver, url, attached_session=False, wait_for_cards=False):
    current_url = ""
    try:
        current_url = normalize_compare_url(driver.current_url)
    except WebDriverException:
        pass

    if not (attached_session and current_url == normalize_compare_url(url)):
        driver.get(url)

    try:
        WebDriverWait(driver, 30).until(
            lambda d: d.execute_script("return document.readyState") == "complete"
        )
    except (TimeoutException, WebDriverException):
        pass

    wait_for_manual_verification(driver)
    accept_cookies(driver)

    try:
        WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "body"))
        )
    except (TimeoutException, WebDriverException):
        pass

    wait_for_manual_verification(driver)

    if wait_for_cards:
        try:
            WebDriverWait(driver, 15).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, CARD_SELECTOR))
            )
        except (TimeoutException, WebDriverException):
            pass

    for _ in range(5):
        try:
            driver.execute_script("window.scrollBy(0, 700);")
        except WebDriverException:
            break
        time.sleep(random.uniform(0.8, 1.5))

    expand_reviews(driver)
    time.sleep(random.uniform(4, 7))

    if is_blocked(driver):
        raise RuntimeError(f"Sayfa hâlâ engelli: {url}")

    return BeautifulSoup(driver.page_source, "html.parser")


def normalize_restaurant_url(href):
    marker = f"/Restaurant_Review-{GEO_ID}-"
    if not href or marker not in href:
        return None
    clean = href.replace(BASE, "").split("#")[0].split("?")[0]
    clean = re.sub(r"-or\d+-", "-", clean)
    if not clean.startswith("/"):
        clean = "/" + clean
    return BASE + clean


def find_restaurants(driver, attached_session=False):
    soup = open_page(driver, LIST_URL, attached_session=attached_session)
    urls = []
    for link in soup.select(f"a[href*='/Restaurant_Review-{GEO_ID}-']"):
        url = normalize_restaurant_url(link.get("href"))
        if url and url not in urls:
            urls.append(url)
    return urls[:MAX_RESTAURANTS] or FALLBACK_URLS


def extract_rating_from_text(text):
    if not text:
        return None
    for pattern in (
        r"([1-5](?:\.\d)?)\s*(?:of|out of)\s*5",
        r"([1-5](?:\.\d)?)\s*bubbles?",
        r"bubble_([1-5]0)",
    ):
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            value = float(match.group(1))
            return value / 10 if value > 5 else value
    return None


def parse_rating(card, soup=None):
    for node in card.select(RATING_SELECTOR):
        candidates = [
            node.get("aria-label"),
            node.get("title"),
            " ".join(node.get("class", [])),
            node.get_text(" ", strip=True),
        ]
        labelled_by = node.get("aria-labelledby")
        if labelled_by and soup is not None:
            for ref_id in labelled_by.split():
                ref = soup.find(id=ref_id)
                if ref:
                    candidates.append(ref.get_text(" ", strip=True))

        for candidate in candidates:
            rating = extract_rating_from_text(candidate)
            if rating is not None:
                return rating
    return None


def extract_review_body(card):
    body = card.select_one(TEXT_SELECTOR)
    if body:
        content = body.decode_contents()
        if content and content.strip():
            return content

    candidates = [
        el.get_text(" ", strip=True)
        for el in card.select("div, p, span")
        if not el.find(["svg", "button"])
    ]
    candidates = [
        t
        for t in candidates
        if len(t) >= 40 and not t.lower().startswith("date of visit:")
    ]
    return max(candidates, key=len) if candidates else None


def parse_dates(card, full_text):
    written = re.search(
        r"(?:Written|Reviewed)\s+([A-Z][a-z]+\s+\d{1,2},\s*\d{4}|\d{1,2}\s+[A-Z][a-z]+\s+\d{4})",
        full_text,
    )
    old_written = card.select_one("span.ratingDate")
    review_date = written.group(1) if written else None
    if not review_date and old_written:
        review_date = old_written.get("title") or old_written.get_text(strip=True)

    visit = re.search(r"Date of visit:\s*([A-Z][a-z]+\s+\d{4})", full_text) or re.search(
        r"\b([A-Z][a-z]{2,8}\s+\d{4})\s*[•·|]", full_text
    )
    visit_date = visit.group(1) if visit else None
    if not review_date and visit_date:
        review_date = visit_date
    return review_date, visit_date


def parse_reviews(soup, restaurant, url):
    cards = soup.select(CARD_SELECTOR)
    print(f"  Bulunan kart sayısı: {len(cards)}")
    rows = []
    for card in cards:
        full_text = card.get_text(" ", strip=True)
        body = extract_review_body(card)
        review_date, visit_date = parse_dates(card, full_text)
        rows.append(
            {
                "restaurant": restaurant,
                "rating": parse_rating(card, soup=soup),
                "review_date": review_date,
                "visit_date": visit_date,
                "review": body,
                "url": url,
            }
        )
    return rows


def scrape_restaurant(driver, url, attached_session=False):
    rows, seen = [], set()
    for offset in range(0, MAX_REVIEWS_PER_RESTAURANT, PAGE_SIZE):
        page_url = url.replace("-Reviews-", f"-Reviews-or{offset}-") if offset else url
        try:
            soup = open_page(
                driver, page_url, attached_session=attached_session, wait_for_cards=True
            )
        except RuntimeError as exc:
            print(f"  Sayfa atlandı (offset={offset}): {exc}")
            break

        heading = soup.select_one("h1")
        name = heading.get_text(strip=True) if heading else url
        new_rows = []
        for r in parse_reviews(soup, name, url):
            key = (r["review_date"], r["review"])
            if r["review"] and key not in seen:
                seen.add(key)
                new_rows.append(r)
        if not new_rows:
            if not offset:
                OUTPUT_DIR.joinpath("debug_page.html").write_text(
                    driver.page_source, encoding="utf-8"
                )
                print("Yorum bulunamadı, sayfa data/debug_page.html dosyasına kaydedildi.")
            break
        rows.extend(new_rows)
        print(f"  Bu sayfadan eklenen yorum: {len(new_rows)} (Toplam: {len(rows)})")
    return rows[:MAX_REVIEWS_PER_RESTAURANT]


def parse_html_files(html_files):
    rows = []
    for path in html_files:
        p = Path(path)
        if not p.exists():
            print(f"HTML dosyası bulunamadı: {p}")
            continue
        soup = BeautifulSoup(p.read_text(encoding="utf-8", errors="ignore"), "html.parser")
        heading = soup.select_one("h1")
        name = heading.get_text(strip=True) if heading else p.stem
        rows.extend(parse_reviews(soup, name, f"file://{p.resolve()}"))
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
    df["rating"] = pd.to_numeric(df["rating"], errors="coerce")
    df["review_date"] = pd.to_datetime(
        df["review_date"], format="mixed", errors="coerce"
    ).dt.date
    visit = df["visit_date"].astype("string").str.replace(
        r"^([A-Za-z]{3})[a-z]*", r"\1", regex=True
    )
    df["visit_date"] = pd.to_datetime(
        visit, format="%b %Y", errors="coerce"
    ).dt.strftime("%Y-%m")
    df = df.dropna(subset=["review"])
    return df.drop_duplicates(subset=["restaurant", "review"]).reset_index(drop=True)


def export_datasets(rows, city_slug=CITY_SLUG):
    raw_df = pd.DataFrame(rows, columns=COLUMNS)
    clean_df = clean_reviews(raw_df)

    raw_df.to_csv(
        OUTPUT_DIR / "raw_reviews.csv",
        index=False,
        encoding="utf-8-sig",
    )
    clean_df.to_csv(
        OUTPUT_DIR / f"{city_slug}_reviews.csv",
        index=False,
        encoding="utf-8-sig",
    )
    xlsx_path = OUTPUT_DIR / f"{city_slug}_reviews.xlsx"
    try:
        clean_df.to_excel(
            xlsx_path,
            index=False,
            engine="openpyxl",
        )
        print(f"Excel kaydedildi: {xlsx_path}")
    except Exception as exc:
        print(f"Excel kaydedilemedi: {exc}")

    print(f"Ham satır: {len(raw_df)} | Temiz satır: {len(clean_df)}")


def build_driver():
    options = Options()
    debugger_address = os.getenv("CHROME_DEBUGGER_ADDRESS", "").strip()

    if debugger_address:
        options.add_experimental_option("debuggerAddress", debugger_address)
        return webdriver.Chrome(options=options)

    options.add_argument("--window-size=1366,900")
    options.add_argument("--start-maximized")
    options.add_argument("--lang=en-US")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)

    chrome_profile = Path(__file__).resolve().parent / "chrome_tripadvisor_profile"
    chrome_profile.mkdir(exist_ok=True)
    options.add_argument(f"--user-data-dir={chrome_profile.resolve()}")

    driver = webdriver.Chrome(options=options)
    try:
        driver.execute_cdp_cmd(
            "Page.addScriptToEvaluateOnNewDocument",
            {
                "source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
            },
        )
    except WebDriverException:
        pass
    return driver


def parse_args():
    parser = argparse.ArgumentParser(
        description="UNESCO Projesi - TripAdvisor restoran yorum kazıyıcı"
    )
    parser.add_argument(
        "--from-html",
        nargs="+",
        help="Canlı Selenium engeli durumunda yerel HTML dosyalarından CSV/XLSX üretir.",
    )
    parser.add_argument(
        "--skip-list",
        action="store_true",
        help="Şehir listesini atlayıp doğrudan FALLBACK_URLS üzerinden ilerler.",
    )
    parser.add_argument(
        "--city-slug",
        default=CITY_SLUG,
        help="Çıktı dosyaları için şehir öneki (varsayılan: burgos).",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    OUTPUT_DIR.mkdir(exist_ok=True)
    rows = []

    if args.from_html:
        rows = parse_html_files(args.from_html)
    else:
        driver = None
        attached_session = bool(os.getenv("CHROME_DEBUGGER_ADDRESS", "").strip())

        try:
            driver = build_driver()
            driver.set_page_load_timeout(90)

            if args.skip_list:
                urls = FALLBACK_URLS
            else:
                try:
                    urls = find_restaurants(driver, attached_session=attached_session)
                except RuntimeError as exc:
                    print(f"Liste sayfası engellendi, yedek URL kullanılıyor: {exc}")
                    urls = FALLBACK_URLS

            for idx, url in enumerate(urls):
                print(f"Çekiliyor: {url}")

                try:
                    rows.extend(
                        scrape_restaurant(driver, url, attached_session=attached_session)
                    )
                except RuntimeError as exc:
                    print(f"Bu restoran atlandı: {exc}")

                if idx < len(urls) - 1:
                    time.sleep(random.uniform(15, 25))
        finally:
            if driver is not None and not attached_session:
                driver.quit()

    if rows:
        export_datasets(rows, city_slug=args.city_slug)
    else:
        print("Hiç veri çekilemedi.")


if __name__ == "__main__":
    main()