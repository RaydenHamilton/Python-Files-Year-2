import csv
import requests
from bs4 import BeautifulSoup
import re
import time

input_file = "nbdcc_listings.csv"
output_file = "nbdcc_listings_full.csv"

# Regex patterns for email and phone
email_pattern = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
phone_pattern = re.compile(r"(\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4})")

with open(input_file, newline="", encoding="utf-8") as infile, \
     open(output_file, "w", newline="", encoding="utf-8") as outfile:
    
    reader = csv.reader(infile)
    writer = csv.writer(outfile)
    
    # Write new header
    header = next(reader)
    writer.writerow(header + ["Email", "Phone"])
    
    for row in reader:
        company, url = row
        print(f"Processing {company} - {url}")
        
        try:
            res = requests.get(url)
            if res.status_code == 200:
                soup = BeautifulSoup(res.text, "html.parser")
                
                # Get text of the page
                page_text = soup.get_text(separator=" ")
                
                # Search for email and phone
                email = email_pattern.search(page_text)
                email = email.group(0) if email else ""
                
                phone = phone_pattern.search(page_text)
                phone = phone.group(0) if phone else ""
                
                writer.writerow([company, url, email, phone])
            else:
                writer.writerow([company, url, "", ""])
        except Exception as e:
            print(f"Error processing {url}: {e}")
            writer.writerow([company, url, "", ""])
        
        time.sleep(1)  # be polite, avoid hammering the server
