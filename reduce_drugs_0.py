# reduce_drugs.py
"""
Builds shortlist.csv from DrugBank MongoDB.

We:
- connect to drugbank_db.drugs
- extract candidate names from:
    - name
    - synonyms[]
    - products[].name
- deduplicate
- optionally expand to a target size
- save as shortlist.csv (column: 'drug')
"""

import pandas as pd
from db_scripts.setup_mongodb import drug_collection


def extract_candidate_names_from_doc(doc):
    """
    From a DrugBank doc, collect names that could appear on strip/packaging:
    - doc['name']
    - each synonym
    - products[].name
    """
    names = set()

    if doc.get("name"):
        names.add(str(doc["name"]).strip())

    for syn in doc.get("synonyms", []):
        if isinstance(syn, dict):
            n = syn.get("synonym") or syn.get("name") or syn.get("term")
        else:
            n = str(syn)
        if n:
            names.add(n.strip())

    for prod in doc.get("products", []):
        if isinstance(prod, dict):
            n = prod.get("name") or prod.get("product_name")
        else:
            n = str(prod)
        if n:
            names.add(n.strip())

    return names


def main():
    print("🔗 Fetching drugs from MongoDB drugbank_db.drugs...")
    cursor = drug_collection.find(
        {},
        {
            "name": 1,
            "synonyms": 1,
            "products": 1,
        },
    )

    all_names = set()

    for doc in cursor:
        names = extract_candidate_names_from_doc(doc)
        all_names.update(names)

    print(f"✅ Found {len(all_names)} unique candidate names from DrugBank")

    # OPTIONAL: expand to a target size for more images
    target = 3000
    unique_list = list(all_names)
    multiplied = []
    while len(multiplied) < target:
        multiplied.extend(unique_list)
    final_list = multiplied[:target]

    df = pd.DataFrame(final_list, columns=["drug"])
    df.to_csv("shortlist.csv", index=False)

    print(f"✅ Shortlist saved as shortlist.csv with {len(final_list)} rows")


if __name__ == "__main__":
    main()
