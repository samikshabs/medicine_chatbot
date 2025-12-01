# extract.py
"""
Use DuckDuckGo image search to download test images
for a subset of drugs from shortlist.csv (built from DrugBank).

Again: OFFLINE dataset-building script, not used in Flask.
"""

import os
import requests
import pandas as pd
from duckduckgo_search import DDGS

# Load shortlist from DrugBank-based reduce_drugs.py
df = pd.read_csv("shortlist.csv")

# For a quick test run, we can restrict to last N entries
df = df.tail(50)

output_folder = "scraped_images"
os.makedirs(output_folder, exist_ok=True)

import time

with DDGS() as ddgs:
    for index, row in df.iterrows():
        product = row["drug"]
        query = f"{product} back of tablet"
        print(f"🔍 Searching for {query}")

        try:
            results = ddgs.images(query, max_results=1)
        except Exception as e:
            print(f"⚠️ Rate limit / network error — skipping: {e}")
            continue

        safe_name = product[:30].replace('/', '').replace(' ', '_')

        for i, result in enumerate(results):
            try:
                img_url = result.get("image")
                img_data = requests.get(img_url, timeout=10).content
                filename = f"{output_folder}/{safe_name}_{i}.jpg"
                with open(filename, "wb") as f:
                    f.write(img_data)
                print(f"✅ Saved {filename}")
            except Exception as e:
                print(f"❌ Error downloading image: {e}")

        time.sleep(2)   # <- avoid rate limiting


print("🎉 Test run complete. Images saved in:", output_folder)
