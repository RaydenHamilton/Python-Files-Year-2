import requests
from bs4 import BeautifulSoup
import csv

url = "https://nbdcc.ca/jm-ajax/get_listings/"

# Open CSV file for writing
with open("nbdcc_listings.csv", "w", newline="", encoding="utf-8") as csvfile:
    writer = csv.writer(csvfile)
    # Write header row
    writer.writerow(["Company", "Link"])

    # Loop through pages (example: 1 to 30)
    for page in range(1, 41):
        data = {
            "lang": "",
            "search_keywords": "",
            "search_location": "",
            "filter_job_type[]": "",
            "per_page": "20",
            "orderby": "name",
            "featured_first": "false",
            "order": "asc",
            "page": str(page),
            "show_pagination": "false",
            "form_data": "search_keywords=&search_location=&filter_job_type[]="
        }

        response = requests.post(url, data=data)
        json_data = response.json()

        # Stop if no more jobs found
        if not json_data.get("found_jobs"):
            break

        html_content = json_data["html"]
        soup = BeautifulSoup(html_content, "html.parser")

        for li in soup.find_all("li", class_="job_listing"):
            company = li.find("h3").text.strip()
            link = li.find("a")["href"]
            writer.writerow([company, link])

print("Saved all listings to nbdcc_listings.csv")
