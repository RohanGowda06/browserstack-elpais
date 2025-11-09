# scraper.py
import os
import time
import json
import string
import argparse
import requests
import urllib.parse
from collections import Counter
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException, NoSuchElementException

BASE = "https://elpais.com"
OUT_DIR = "outputs"
IMAGES_DIR = os.path.join(OUT_DIR, "images")
os.makedirs(IMAGES_DIR, exist_ok=True)

# ---------------------------
# Translation (Google unofficial)
# ---------------------------
def translate_text(text, source="es", target="en"):
    """Translate text using unofficial Google Translate endpoint."""
    try:
        if not text:
            return ""
        q = urllib.parse.quote(text)
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl={source}&tl={target}&dt=t&q={q}"
        r = requests.get(url, timeout=10)
        r.raise_for_status()
        data = r.json()
        translated = "".join([seg[0] for seg in data[0] if seg and seg[0]])
        return translated.strip()
    except Exception as e:
        print("Translation error:", e)
        return ""

# ---------------------------
# Save image locally
# ---------------------------
def save_image_from_src(src_url, name):
    if not src_url:
        return None
    try:
        r = requests.get(src_url, stream=True, timeout=20)
        r.raise_for_status()
        ext = os.path.splitext(src_url.split("?")[0])[1] or ".jpg"
        if not ext.startswith("."):
            ext = "." + ext
        path = os.path.join(IMAGES_DIR, f"{name}{ext}")
        with open(path, "wb") as f:
            for chunk in r.iter_content(1024):
                f.write(chunk)
        return path
    except Exception as e:
        print(f"Failed to download image {src_url}: {e}")
        return None

# ---------------------------
# Driver Setup (Local / BrowserStack) - W3C bstack:options approach
# ---------------------------
def get_driver():
    import json, os
    from selenium.webdriver import Remote
    from selenium.webdriver.chrome.options import Options as ChromeOptions

    run_on_bs = os.environ.get("RUN_ON_BS", "false").lower() == "true"
    if run_on_bs:
        bs_user = os.environ.get("BROWSERSTACK_USER")
        bs_key = os.environ.get("BROWSERSTACK_KEY")
        idx = int(os.environ.get("BS_CAP_INDEX", "0"))

        if not bs_user or not bs_key:
            raise RuntimeError("Set BROWSERSTACK_USER and BROWSERSTACK_KEY environment variables")

        # Load capability set
        with open("browserstack.json") as f:
            all_caps = json.load(f).get("capabilities", [])
        if not all_caps:
            raise RuntimeError("browserstack.json must contain a 'capabilities' list")
        cap = all_caps[idx % len(all_caps)]

        chrome_opts = ChromeOptions()

        # Minimal, schema-safe bstack:options
        bstack_options = {
            "userName": bs_user,
            "accessKey": bs_key,
            "buildName": cap.get("build", "browserstack-scraper-build"),
            "sessionName": cap.get("name", "Scraper test")
        }
        if cap.get("os"):
            bstack_options["os"] = cap.get("os")
        if cap.get("os_version"):
            bstack_options["osVersion"] = cap.get("os_version")
        if cap.get("real_mobile") is not None:
            # keep boolean flag but avoid other mobile keys in bstack:options
            bstack_options["realMobile"] = cap.get("real_mobile")

        # Top-level browser/device capabilities (set only when present)
        # For desktop browsers:
        if cap.get("browserName"):
            chrome_opts.set_capability("browserName", cap.get("browserName"))
        if cap.get("browser_version") or cap.get("browserVersion"):
            chrome_opts.set_capability("browserVersion", cap.get("browser_version") or cap.get("browserVersion"))

        # For mobile real devices: set deviceName/platformName as top-level if provided
        # (do NOT put 'device' inside bstack:options)
        if cap.get("device"):
            # device likely looks like "iPhone 15 Pro" or "Samsung Galaxy S24"
            chrome_opts.set_capability("deviceName", cap.get("device"))
            # platformName mapping: if os contains 'iOS' or 'Android' use those; otherwise try os field
            plat = None
            if cap.get("os") and "android" in cap.get("os").lower():
                plat = "Android"
            elif cap.get("os") and "ios" in cap.get("os").lower():
                plat = "iOS"
            elif cap.get("os_version") and cap.get("os_version").isdigit():
                plat = cap.get("os")
            if plat:
                chrome_opts.set_capability("platformName", plat)

        # Attach safe bstack:options
        chrome_opts.set_capability("bstack:options", bstack_options)

        driver = Remote(
            command_executor="https://hub-cloud.browserstack.com/wd/hub",
            options=chrome_opts
        )
        return driver

    # local fallback
    from selenium.webdriver.chrome.options import Options
    chrome_opts = Options()
    chrome_opts.add_argument("--headless=new")
    chrome_opts.add_argument("--no-sandbox")
    chrome_opts.add_argument("--disable-dev-shm-usage")
    chrome_opts.add_argument("--window-size=1366,768")
    return webdriver.Chrome(options=chrome_opts)

# ---------------------------
# Find Opinion article links (improved)
# ---------------------------
def find_opinion_links(driver):
    """Collects up to 5 article URLs from the Opinion section."""
    driver.get(BASE)
    time.sleep(1.0)

    # Step 1: find Opinion landing pages
    anchors = driver.find_elements(By.CSS_SELECTOR, "a[href*='opinion'], a[href*='opinión']")
    landing_urls = []
    for a in anchors:
        h = (a.get_attribute("href") or "").strip()
        if h.startswith("http") and h not in landing_urls:
            landing_urls.append(h)

    # Fallback: search homepage
    if not landing_urls:
        for a in driver.find_elements(By.CSS_SELECTOR, "a[href]"):
            h = (a.get_attribute("href") or "").strip()
            if "/opinion" in h.lower() and h.startswith("http") and h not in landing_urls:
                landing_urls.append(h)

    article_links = []
    # Visit landing pages and extract real article links
    for landing in landing_urls:
        try:
            driver.get(landing)
            time.sleep(1.5)
            # Prefer anchors that end with .html and contain /opinion/
            candidates = driver.find_elements(By.CSS_SELECTOR, "a[href*='/opinion/'][href$='.html']")
            for a in candidates:
                h = (a.get_attribute("href") or "").strip()
                if not h or h in article_links:
                    continue
                lower = h.lower()
                if any(x in lower for x in ["/autor/", "/videos/", "/hemeroteca/", "/noticias/", "/busqueda/"]):
                    continue
                article_links.append(h)

            # If not enough, look for anchors containing '/opinion/' with deep path or digits
            if len(article_links) < 5:
                more = driver.find_elements(By.CSS_SELECTOR, "a[href*='/opinion/']")
                for a in more:
                    h = (a.get_attribute("href") or "").strip()
                    if not h or h in article_links:
                        continue
                    lower = h.lower()
                    if any(x in lower for x in ["/autor/", "/videos/", "/hemeroteca/", "/noticias/", "/busqueda/"]):
                        continue
                    path_parts = [p for p in h.split("/") if p]
                    if h.endswith(".html") or len(path_parts) >= 6 or any(seg.isdigit() and len(seg) >= 3 for seg in path_parts) or any(char.isdigit() for char in h):
                        article_links.append(h)
                    if len(article_links) >= 5:
                        break

            # Last fallback: anchors ending with .html anywhere
            if len(article_links) < 5:
                fallback = driver.find_elements(By.CSS_SELECTOR, "a[href$='.html']")
                for a in fallback:
                    h = (a.get_attribute("href") or "").strip()
                    if h and h.startswith("http") and h not in article_links:
                        lower = h.lower()
                        if any(x in lower for x in ["/autor/", "/videos/", "/hemeroteca/", "/noticias/", "/busqueda/"]):
                            continue
                        article_links.append(h)
                    if len(article_links) >= 5:
                        break

        except Exception:
            continue
        if len(article_links) >= 5:
            break

    seen = []
    for u in article_links:
        if u not in seen:
            seen.append(u)
    return seen[:5]

# ---------------------------
# Extract title/content/image from article
# ---------------------------
def extract_article(driver, url, index):
    out = {"url": url, "spanish_title": "", "spanish_content": "", "image_path": None}
    try:
        driver.get(url)
        time.sleep(1.0)
        # Title
        try:
            h1 = driver.find_element(By.TAG_NAME, "h1")
            out["spanish_title"] = h1.text.strip()
        except Exception:
            try:
                meta = driver.find_element(By.CSS_SELECTOR, "meta[property='og:title']")
                out["spanish_title"] = meta.get_attribute("content") or ""
            except Exception:
                out["spanish_title"] = ""

        # Content
        paragraphs = []
        try:
            article_el = driver.find_element(By.TAG_NAME, "article")
            ps = article_el.find_elements(By.TAG_NAME, "p")
            for p in ps:
                t = p.text.strip()
                if t:
                    paragraphs.append(t)
        except Exception:
            ps = driver.find_elements(By.CSS_SELECTOR, "p")
            for p in ps:
                t = p.text.strip()
                if t:
                    paragraphs.append(t)
        out["spanish_content"] = "\n\n".join(paragraphs).strip()

        # Image
        img_src = None
        try:
            fig = driver.find_element(By.CSS_SELECTOR, "figure img")
            img_src = fig.get_attribute("src")
        except Exception:
            try:
                imgmeta = driver.find_element(By.CSS_SELECTOR, "meta[property='og:image']")
                img_src = imgmeta.get_attribute("content")
            except Exception:
                img_src = None
        if img_src:
            out["image_path"] = save_image_from_src(img_src, f"article_{index+1}")

    except TimeoutException:
        print("Timeout loading:", url)
    except Exception as e:
        print("Error extracting article:", url, e)
    return out

def clean_and_tokenize(s):
    s = s.lower()
    s = s.translate(str.maketrans("", "", string.punctuation))
    return s.split()

# ---------------------------
# Main script
# ---------------------------
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only-local", action="store_true", help="force local run")
    args = parser.parse_args()

    driver = get_driver()
    try:
        links = find_opinion_links(driver)
        if not links:
            print("No Opinion article links found.")
            return

        results = []
        for i, link in enumerate(links):
            print(f"\n=== Article {i+1} ===\n{link}")
            art = extract_article(driver, link, i)
            print("Title (ES):", art["spanish_title"][:250] or "(no title found)")
            print("Saved image:", art["image_path"])
            results.append(art)
            time.sleep(1.0)

        # Translate titles
        translated = []
        for art in results:
            t = translate_text(art["spanish_title"])
            translated.append(t)
            print("\nTranslated title (EN):", t)

        # Word frequency
        tokens = []
        for t in translated:
            tokens.extend(clean_and_tokenize(t))
        counts = Counter(tokens)
        print("\nWords repeated more than twice across all translated headers:")
        for w, c in counts.most_common():
            if c > 2:
                print(f"{w} -> {c}")

    finally:
        try:
            driver.quit()
        except Exception:
            pass

if __name__ == "__main__":
    main()
