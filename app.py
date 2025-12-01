# app.py

import os
import re
import traceback
from datetime import datetime

from flask import Flask, request, jsonify
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash
from bson.objectid import ObjectId

# --- OCR / image / matching deps ---
import cv2
import easyocr
import numpy as np
import pandas as pd
from rapidfuzz import process, fuzz

# --- Import chat logic from the separate file ---
from chat_logic import user_collection, handle_chat_query, get_user_details_text

# -------------------------------
# Flask App Initialization
# -------------------------------
app = Flask(__name__)
# Allow CORS from the React frontend (assuming http://localhost:5173)
CORS(app, resources={r"/*": {"origins": "http://localhost:5173"}})

# -------------------------------
# OCR globals (lazy-loaded)
# -------------------------------
ocr_reader = None
drug_df = pd.DataFrame()


def clean_text(text: str) -> str:
    """Utility: clean OCR text."""
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]", "", text)  # keep only alphanumeric and space
    text = re.sub(r"\s+", " ", text).strip()  # collapse multiple spaces
    return text


def match_drug(ocr_text: str, df: pd.DataFrame, top_n: int = 1):
    """Utility: fuzzy-match OCR text to product_name in the drug dataframe."""
    if df is None or df.empty:
        return None

    choices = df["product_name"].astype(str).tolist()

    # rapidfuzz returns (choice, score, index)
    results = process.extract(
        ocr_text,
        choices,
        scorer=fuzz.token_sort_ratio,
        limit=top_n,
    )

    if not results:
        return None

    best_match, score, index = results[0]
    matched_row = df.iloc[index].to_dict()
    matched_row["_score"] = score
    return matched_row


def init_ocr_if_needed():
    """Load easyocr.Reader and CSV only once (lazy initialization)."""
    global ocr_reader, drug_df

    if ocr_reader is None:
        try:
            print("\n🚀 Initializing easyocr.Reader (gpu=False)...")
            ocr_reader = easyocr.Reader(["en"], gpu=False)
            print("• easyocr.Reader loaded.")
        except Exception as e:
            ocr_reader = None
            print("⚠️ easyocr.Reader failed to load:", e)
            traceback.print_exc()

    if (drug_df is None) or drug_df.empty:
        try:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            csv_path = os.path.join(base_dir, "new_data.csv")
            if os.path.exists(csv_path):
                print(f"• Loading drug database from {csv_path} ...")
                _df = pd.read_csv(csv_path)
                drug_df = _df
                print(f"  Loaded {len(drug_df)} rows.")
            else:
                print(f"⚠️ CSV not found at '{csv_path}'. Continuing with empty DB.")
                drug_df = pd.DataFrame()
        except Exception as e:
            print("⚠️ Failed to read CSV:", e)
            traceback.print_exc()
            drug_df = pd.DataFrame()




# -------------------------------
# User Management API Endpoints
# -------------------------------

@app.route("/signup", methods=["POST"])
def signup():
    data = request.get_json()
    email = data.get("email")
    password = data.get("password")

    if not email or not password:
        return jsonify({"detail": "Email and password required"}), 400

    if user_collection.find_one({"email": email}):
        return jsonify({"detail": "Email already registered"}), 409

    hashed_password = generate_password_hash(password)
    user_data = {
        "email": email,
        "password": hashed_password,
        "created_at": datetime.now(),
    }
    result = user_collection.insert_one(user_data)

    return jsonify({"message": "Signup successful", "user_id": str(result.inserted_id)}), 201


@app.route("/signin", methods=["POST"])
def signin():
    data = request.get_json()
    email = data.get("email")
    password = data.get("password")

    if not email or not password:
        return jsonify({"detail": "Email and password required"}), 400

    user = user_collection.find_one({"email": email})

    if user and check_password_hash(user["password"], password):
        return jsonify({"message": "Signin successful", "user_id": str(user["_id"])}), 200
    else:
        return jsonify({"detail": "Invalid credentials"}), 401


@app.route("/api/personal-info", methods=["GET", "POST"])
def manage_personal_info():
    # Use 'X-User-ID' header for security (as updated in React)
    user_id_str = request.headers.get("X-User-ID")

    if not user_id_str:
        return jsonify({"detail": "User ID header is missing"}), 400

    try:
        user_id = ObjectId(user_id_str)
    except Exception:
        return jsonify({"detail": "Invalid User ID format"}), 400

    if request.method == "GET":
        user_data = user_collection.find_one({"_id": user_id}, {"password": 0})
        if user_data:
            user_data["_id"] = str(user_data["_id"])

            # Format dates for JSON/React
            if "surgeries" in user_data:
                user_data["surgeries"] = [
                    {
                        **s,
                        "date": s["date"].isoformat()
                        if isinstance(s.get("date"), datetime)
                        else s.get("date"),
                    }
                    for s in user_data["surgeries"]
                ]
            return jsonify(user_data), 200
        return jsonify({"detail": "User not found"}), 404

    elif request.method == "POST":
        data = request.get_json()

        # Convert date strings to datetime objects for MongoDB storage
        if "surgeries" in data:
            for s in data.get("surgeries", []):
                if s.get("date"):
                    try:
                        s["date"] = datetime.strptime(s["date"], "%Y-%m-%d")
                    except ValueError:
                        return (
                            jsonify(
                                {
                                    "detail": "Invalid date format for surgery. Use YYYY-MM-DD"
                                }
                            ),
                            400,
                        )

        data.pop("email", None)
        data.pop("password", None)

        result = user_collection.update_one({"_id": user_id}, {"$set": data})

        if result.matched_count == 0:
            return jsonify({"detail": "User not found"}), 404

        return jsonify({"message": "Personal information updated successfully"}), 200


# -------------------------------
# Chat API Endpoint
# -------------------------------

@app.route("/chat", methods=["GET"])
def chat_query():
    question = request.args.get("question")
    # Retrieve user ID from the custom header
    user_id_str = request.headers.get("X-User-ID")

    if not question:
        return jsonify({"reply": "Please provide a question."}), 400

    response_text, status_code = handle_chat_query(question, user_id_str)

    return jsonify({"reply": response_text}), status_code


# -------------------------------
# OCR Endpoint (Flask version)
# -------------------------------

@app.route("/ocr/", methods=["POST"])
def ocr_endpoint():
    """
    Receives multipart/form-data with 'file', runs OCR, and returns:
    {
      "matched_drug": "No text extracted" | "No match found" | {
          "product_name": ...,
          "salt_composition": ...,
          "description": ...,
          "side_effects": ...,
          "match_score": ...
      }
    }
    """
    global ocr_reader, drug_df

    # make sure OCR resources are loaded
    init_ocr_if_needed()

    if ocr_reader is None:
        return (
            jsonify(
                {
                    "detail": "OCR engine not available on server. Check server logs."
                }
            ),
            500,
        )

    file = request.files.get("file")
    if not file:
        return jsonify({"detail": "No file uploaded. Use form field 'file'."}), 400

    try:
        contents = file.read()
        np_arr = np.frombuffer(contents, np.uint8)
        img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)

        if img is None:
            return (
                jsonify(
                    {
                        "filename": file.filename,
                        "matched_drug": "Uploaded file could not be decoded as an image.",
                    }
                ),
                400,
            )

        # Run OCR
        results = ocr_reader.readtext(img)

        # Extract + clean text
        extracted_texts = [clean_text(res[1]) for res in results if res[1].strip()]
        final_text = " ".join(extracted_texts).strip()

        if not final_text:
            return jsonify(
                {"filename": file.filename, "matched_drug": "No text extracted"}
            )

        # Match drug from database
        matched_drug = match_drug(final_text, drug_df)

        if not matched_drug:
            return jsonify(
                {"filename": file.filename, "matched_drug": "No match found"}
            )

        return jsonify(
            {
                "matched_drug": {
                    "product_name": matched_drug.get("product_name", ""),
                    "salt_composition": matched_drug.get("salt_composition", ""),
                    "description": matched_drug.get("medicine_desc", ""),
                    "side_effects": matched_drug.get("side_effects", ""),
                    "match_score": matched_drug.get("_score", None),
                }
            }
        )

    except Exception as e:
        traceback.print_exc()
        return jsonify({"detail": f"Server error: {str(e)}"}), 500


# -------------------------------
# Main entry
# -------------------------------
if __name__ == "__main__":
    # single Flask app providing both chat and OCR
    app.run(host="127.0.0.1", port=8000, debug=True)
