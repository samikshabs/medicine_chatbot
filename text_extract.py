# filename: text_extract.py  (or ocr_api.py) -- either name is fine with the code below

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import uvicorn
import cv2
import easyocr
import numpy as np
import re
import pandas as pd
from rapidfuzz import process, fuzz
import os
import traceback

app = FastAPI()

# -------------------------------
# Allow frontend requests (CORS)
# -------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # change to your frontend origin in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# -------------------------------
# Utility: Clean extracted text
# -------------------------------
def clean_text(text: str) -> str:
    text = text.lower()
    text = re.sub(r'[^a-z0-9\s]', '', text)  # keep only alphanumeric and space
    text = re.sub(r'\s+', ' ', text).strip()  # collapse multiple spaces
    return text

# -------------------------------
# Utility: Match OCR text to drug
# -------------------------------
def match_drug(ocr_text: str, drug_df: pd.DataFrame, top_n: int = 1):
    if drug_df is None or drug_df.empty:
        return None

    choices = drug_df["product_name"].astype(str).tolist()

    # rapidfuzz returns tuples (choice, score, index)
    results = process.extract(
        ocr_text,
        choices,
        scorer=fuzz.token_sort_ratio,
        limit=top_n
    )

    if not results:
        return None

    best_match, score, index = results[0]
    # index refers to the position in 'choices' list; map back to dataframe index
    # If the drug_df has default integer index in order, this works; otherwise get iloc
    matched_row = drug_df.iloc[index].to_dict()
    matched_row['_score'] = score
    return matched_row

# -------------------------------
# Lifespan / startup: lazy-load heavy resources
# -------------------------------
@app.on_event("startup")
async def startup_event():
    print("\n🚀 Server is starting up...")
    # load easyocr reader and CSV into app.state
    # try to be forgiving if resources are missing
    try:
        # disable GPU checks on machines without CUDA/MPS
        reader = easyocr.Reader(['en'], gpu=False)
        app.state.reader = reader
        print("• easyocr.Reader loaded (gpu=False).")
    except Exception as e:
        app.state.reader = None
        print("⚠️ easyocr.Reader failed to load:", e)
        traceback.print_exc()

    csv_path = "new_data.csv"
    if os.path.exists(csv_path):
        try:
            drug_df = pd.read_csv(csv_path)
            app.state.drug_df = drug_df
            print(f"• Loaded drug database: {csv_path} ({len(drug_df)} rows).")
        except Exception as e:
            app.state.drug_df = pd.DataFrame()
            print("⚠️ Failed to read CSV:", e)
            traceback.print_exc()
    else:
        app.state.drug_df = pd.DataFrame()
        print(f"⚠️ CSV not found at '{csv_path}'. Continuing with empty DB. Place your file there or update the path.")

    print("📌 Once started, open API docs at http://127.0.0.1:8000/docs\n")

# -------------------------------
# Home Route
# -------------------------------
@app.get("/")
def home():
    return {"message": "Go to /docs for API documentation"}

# -------------------------------
# OCR Endpoint
# -------------------------------
@app.post("/ocr/")
async def process_image(file: UploadFile = File(...)):
    # ensure reader is available
    reader = getattr(app.state, "reader", None)
    drug_df = getattr(app.state, "drug_df", pd.DataFrame())

    if reader is None:
        # Fail early with clear message
        raise HTTPException(status_code=500, detail="OCR engine not available on server. Check server logs.")

    try:
        contents = await file.read()
        np_arr = np.frombuffer(contents, np.uint8)
        img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)

        if img is None:
            raise ValueError("Uploaded file could not be decoded as an image.")

        # Run OCR
        results = reader.readtext(img)

        # Extract + clean text
        extracted_texts = [clean_text(res[1]) for res in results if res[1].strip()]
        final_text = " ".join(extracted_texts).strip()

        if not final_text:
            return {
                "filename": file.filename,
                "matched_drug": "No text extracted"
            }

        # Match drug from database
        matched_drug = match_drug(final_text, drug_df)

        if not matched_drug:
            return {
                "filename": file.filename,
                "matched_drug": "No match found"
            }

        return {
            "matched_drug": {
                "product_name": matched_drug.get("product_name", ""),
                "salt_composition": matched_drug.get("salt_composition", ""),
                "description": matched_drug.get("medicine_desc", ""),
                "side_effects": matched_drug.get("side_effects", ""),
                "match_score": matched_drug.get("_score", None)
            }
        }

    except Exception as e:
        # include traceback in server logs, but return safe error to client
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Server error: {str(e)}")

# -------------------------------
# Run Server (works whether file named text_extract.py or ocr_api.py)
# -------------------------------
if __name__ == "__main__":
    # Use module path dynamically so `python text_extract.py` works without renaming
    uvicorn.run(f"{__name__}:app", host="127.0.0.1", port=8000, reload=True)
