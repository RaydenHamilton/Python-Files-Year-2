"""
nbdcc_full_scraper.py

Full pipeline:
1) Pulls listings from https://nbdcc.ca/jm-ajax/get_listings/ by POSTing filters + pages.
2) Parses listing HTML returned in JSON, extracts listing URLs & company names.
3) Visits each listing URL to extract owner, phone, email, website.
4) If no email on listing page, crawls business website (same-domain) up to max_site_pages to find emails.
5) Writes results to CSV.

Usage:
  pip install requests beautifulsoup4
  python nbdcc_full_scraper.py

Adjust configuration under CONFIG section.
"""

import requests
from bs4 import BeautifulSoup
import csv
import re
import time
from urllib.parse import urljoin, urlparse
import sys
import collections
import json

# ---------- CONFIG ----------
BASE_DOMAIN = "https://nbdcc.ca"
AJAX_ENDPOINT = BASE_DOMAIN + "/jm-ajax/get_listings/"
OUTPUT_CSV = "nbdcc_listings_full.csv"
# How many listings pages to try (will stop early if none found). You can set to 30 as site indicated.
MAX_LISTING_PAGES = 30
PER_PAGE = 20
sleep_seconds = 1.2                 # polite delay between requests
max_site_pages = 8                  # how many pages to crawl on a given business website
user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140 Safari/537.36"
timeout = 12

# Regex for emails and phones
EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
PHONE_RE = re.compile(r"(\(?\d{3}\)?[\s\-.\u00A0]?\d{3}[\s\-.\u00A0]?\d{4})")

HEADERS = {"User-Agent": user_agent}

# ---------- helper functions ----------
def polite_get(url, method="get", data=None, headers=None):
    """Get or post with basic error handling."""
    try:
        if method.lower() == "post":
            r = requests.post(url, data=data, headers=headers or HEADERS, timeout=timeout)
        else:
            r = requests.get(url, headers=headers or HEADERS, timeout=timeout)
        time.sleep(sleep_seconds)
        return r
    except Exception as e:
        print(f"[ERR] Request failed for {url}: {e}")
        return None

def parse_listings_from_json_response(resp):
    """Given response object from AJAX endpoint, return list of (company_name, listing_url)"""
    try:
        j = resp.json()
    except Exception as e:
        print("[ERR] JSON parse failed:", e)
        return []
    html = j.get("html", "")
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for li in soup.find_all("li", class_=lambda x: x and "job_listing" in x):
        a = li.find("a", href=True)
        name_tag = li.find(["h3","h2"])
        name = name_tag.get_text(strip=True) if name_tag else ""
        url = urljoin(BASE_DOMAIN, a["href"]) if a else ""
        rows.append((name, url))
    return rows

def extract_emails_from_text(text):
    return list({m.group(0) for m in EMAIL_RE.finditer(text)})

def extract_phone_from_text(text):
    m = PHONE_RE.search(text)
    return m.group(0) if m else ""

def extract_listing_details(listing_html_text, listing_url):
    """Extract owner, phone, email, website from listing page HTML text."""
    soup = BeautifulSoup(listing_html_text, "html.parser")
    # Company website: find link with 'http' and not pointing back to nbdcc
    site = ""
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith("http") and urlparse(href).netloc and "nbdcc.ca" not in urlparse(href).netloc:
            site = href
            break

    # Owner: in the provided sample the owner appears after the person icon character inside span.et-pb-icon
    owner = ""
    for icon in soup.find_all("span", class_="et-pb-icon"):
        if "" in icon.text:
            # owner likely in next_sibling text
            nxt = icon.next_sibling
            if nxt and isinstance(nxt, str) and nxt.strip():
                owner = nxt.strip()
            else:
                # fallback: look for text nearby
                parent_text = icon.parent.get_text(" ", strip=True)
                # remove 'Owner' if present
                parent_text = parent_text.replace("Owner", "").strip()
                owner = parent_text
            break

    # Phone: search tel: or phone pattern
    phone = ""
    tel_a = soup.select_one('a[href^="tel:"]')
    if tel_a:
        phone = tel_a.get_text(strip=True)
    else:
        phone = extract_phone_from_text(soup.get_text(" "))

    # Email: mailto or any visible text with @
    email = ""
    mailto = soup.select_one('a[href^="mailto:"]')
    if mailto:
        email = mailto.get_text(strip=True) or mailto['href'].replace('mailto:', '')
    else:
        # search visible text
        emails = extract_emails_from_text(soup.get_text(" "))
        if emails:
            email = ", ".join(emails)

    return {"owner": owner, "phone": phone, "email": email, "website": site}

def same_domain(url1, url2):
    return urlparse(url1).netloc == urlparse(url2).netloc

def crawl_website_for_emails(start_url, max_pages=max_site_pages):
    """Crawl internal pages of a website (same domain) and collect emails. Limited depth/pages."""
    to_visit = collections.deque([start_url])
    visited = set()
    found_emails = set()
    domain = urlparse(start_url).netloc

    while to_visit and len(visited) < max_pages:
        url = to_visit.popleft()
        if url in visited:
            continue
        visited.add(url)
        r = polite_get(url)
        if not r or r.status_code != 200:
            continue
        text = r.text
        # extract emails
        for e in extract_emails_from_text(text):
            found_emails.add(e)

        soup = BeautifulSoup(text, "html.parser")
        # enqueue internal links
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if href.startswith("#") or href.startswith("mailto:") or href.startswith("tel:"):
                continue
            new_url = urljoin(url, href)
            if urlparse(new_url).netloc == domain and new_url not in visited:
                to_visit.append(new_url)

    return list(found_emails)

# ---------- MAIN pipeline ----------
def main():
    print("Starting full scraping pipeline...")
    listings = []  # list of dicts: {company, listing_url}

    # Step 1: fetch listing pages via POST to AJAX endpoint
    for page in range(1, MAX_LISTING_PAGES + 1):
        data = {
            "lang": "",
            "search_keywords": "",
            "search_location": "",
            "filter_job_type[]": "",
            "per_page": str(PER_PAGE),
            "orderby": "name",
            "featured_first": "false",
            "order": "asc",
            "page": str(page),
            "show_pagination": "false",
            "form_data": "search_keywords=&search_location=&filter_job_type[]="
        }
        print(f"[LISTINGS] Requesting page {page} ...")
        r = polite_get(AJAX_ENDPOINT, method="post", data=data)
        if not r:
            print("[WARN] No response, stopping.")
            break
        try:
            j = r.json()
        except Exception as e:
            print("[ERR] Invalid JSON on listings response:", e)
            break

        if not j.get("found_jobs", False):
            print("[INFO] No jobs/listings found on page", page)
            break

        page_rows = parse_listings_from_json_response(r)
        if not page_rows:
            print("[INFO] No parsed rows from page", page)
            break

        for name, link in page_rows:
            listings.append({"company": name, "listing_url": link})

        # stop early if we reached last page marker
        if page >= j.get("max_num_pages", page):
            print("[INFO] reached max_num_pages indicated by server.")
            break

    print(f"[INFO] Got {len(listings)} listings. Proceeding to detail scraping...")

    # Step 2: visit each listing URL and enrich
    results = []
    for i, item in enumerate(listings, 1):
        company = item["company"]
        listing_url = item["listing_url"]
        print(f"[DETAILS] ({i}/{len(listings)}) {company} -> {listing_url}")

        r = polite_get(listing_url)
        if not r or r.status_code != 200:
            print("[WARN] Failed to fetch listing page.")
            results.append({
                "company": company, "listing_url": listing_url,
                "website": "", "owner": "", "phone": "", "emails": "", "notes": "listing fetch failed"
            })
            continue

        details = extract_listing_details(r.text, listing_url)
        website = details.get("website", "")
        owner = details.get("owner", "")
        phone = details.get("phone", "")
        email = details.get("email", "")

        notes = []
        # Step 3: if no email found on listing page, try business website
        if not email and website:
            print(f"[WEBSITE] Crawling site to find emails: {website}")
            try:
                site_emails = crawl_website_for_emails(website, max_pages=max_site_pages)
                if site_emails:
                    email = ", ".join(site_emails)
                    notes.append("email from website")
            except Exception as e:
                notes.append(f"website crawl failed: {e}")

        # put result
        results.append({
            "company": company,
            "listing_url": listing_url,
            "website": website,
            "owner": owner,
            "phone": phone,
            "emails": email,
            "notes": "; ".join(notes)
        })

    # Step 4: write CSV
    if not results:
        print("[ERR] No results to write.")
        return

    fieldnames = ["company", "listing_url", "website", "owner", "phone", "emails", "notes"]
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in results:
            writer.writerow(row)

    print("Done. Saved to", OUTPUT_CSV)

if __name__ == "__main__":
    main()
