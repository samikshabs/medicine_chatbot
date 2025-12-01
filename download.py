# download.py
"""
Use SerpAPI + Google Images to download packaging images
for drugs listed in shortlist.csv (built from DrugBank).

This is an OFFLINE dataset-building script.
Not part of the Flask backend.
"""

import os
import requests
import pandas as pd

# ⚠️ Do NOT hard-code API keys in real projects.
# Set SERPAPI_KEY as an environment variable.
API_KEY = os.getenv("SERPAPI_KEY")

if not API_KEY:
    raise RuntimeError(
        "SERPAPI_KEY environment variable is not set. "
        "Get a key from https://serpapi.com and export SERPAPI_KEY."
    )

# Load shortlist generated from reduce_drugs.py
df = pd.read_csv("shortlist.csv")

output_folder = "images"
os.makedirs(output_folder, exist_ok=True)

for index, row in df.iterrows():
    product = row["drug"]
    query = f"{product} back of tablet"
    print(f"🔍 Searching for {query}")

    params = {
        "engine": "google",
        "q": query,
        "tbm": "isch",
        "api_key": API_KEY,
    }

    try:
        response = requests.get("https://serpapi.com/search", params=params, timeout=20)
        response.raise_for_status()
        results = response.json()
    except Exception as e:
        print(f"❌ Error calling SerpAPI: {e}")
        continue

    if "images_results" in results:
        for i, image in enumerate(results["images_results"][:5]):
            try:
                img_url = image.get("original") or image.get("thumbnail")
                if not img_url:
                    continue

                img_data = requests.get(img_url, timeout=10).content
                safe_name = (
                    str(product)[:30]
                    .replace("/", "")
                    .replace(" ", "")
                    .replace("\\", "")
                )
                filename = os.path.join(output_folder, f"{safe_name}_{i}.jpg")
                with open(filename, "wb") as f:
                    f.write(img_data)
                print(f"✅ Saved image {i + 1} → {filename}")
            except Exception as e:
                print(f"❌ Error downloading image: {e}")
    else:
        print("⚠️ No images found.")

print("🎉 Done.")
