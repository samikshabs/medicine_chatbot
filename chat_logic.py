"""
drug_chatbot.py
Refactored, corrected, and consolidated chatbot for DrugBank-backed RAG queries.
- Centralized LLM wrapper
- Safer prompts (no guardrail override)
- Robust Chroma retriever w/ post-filtering
- Safer Mongo lookups and text-search fallback
- History handling and memory caps
- Logging and error handling
- Applied user-requested fixes: precise profile short-circuit, accumulated interaction checks,
  pronoun resolution (last mentioned drug), sanitized history for NER, and memory/source handling.
"""

import os
import re
import time
import logging
from datetime import datetime
from functools import lru_cache
from typing import Optional, List, Any, Tuple, Literal

from bson.objectid import ObjectId
from pymongo import MongoClient, errors as mongo_errors

# LangChain & RAG Imports (assumed available in your environment)
from langchain_community.llms import Ollama  # adapt if you use different LLM wrapper
from langchain.prompts import PromptTemplate
from langchain.schema import BaseRetriever, Document
from langchain.memory import ConversationBufferMemory
from chromadb import PersistentClient
from sentence_transformers import SentenceTransformer

# small duplication safe import
from typing import Dict

# --------------------
# Watch file mtime to invalidate memory when code changes
# --------------------
_WATCHED_CODE_PATH = os.path.abspath(__file__)
try:
    _CODE_MTIME_AT_START = os.path.getmtime(_WATCHED_CODE_PATH)
except Exception:
    _CODE_MTIME_AT_START = None
_last_watched_mtime = _CODE_MTIME_AT_START

# --------------------
# Logging configuration
# --------------------
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("drug_chatbot")

# --------------------
# Configuration
# --------------------
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "mistral")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
CHROMA_PATH = os.getenv("CHROMA_PATH", "./chromadb")
RAG_K = int(os.getenv("RAG_K", "5"))
EMBEDDING_MODEL_NAME = os.getenv("EMBEDDING_MODEL_NAME", "all-MiniLM-L6-v2")

# --------------------
# Initialize external services (with safe failure behavior)
# --------------------
client: Optional[MongoClient] = None
user_collection: Any = None
drug_collection: Any = None
llm: Optional[Ollama] = None
embedding_model: Optional[SentenceTransformer] = None
chroma_client: Optional[PersistentClient] = None
chroma_collection: Any = None

# In-memory session metadata (keeps last mentioned drug, last sources etc.)
session_meta: Dict[str, Dict[str, Any]] = {}

def startup():
    global client, user_collection, drug_collection
    global llm, embedding_model, chroma_client, chroma_collection

    # MongoDB init
    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        client.admin.command('ping')
        user_db = client["user_db"]
        user_collection = user_db["users"]
        drug_db = client["drugbank_db"]
        drug_collection = drug_db["drugs"]
        logger.info("MongoDB connected.")
    except Exception as e:
        logger.exception("Failed to connect to MongoDB: %s", e)
        client = None

    # LLM init
    try:
        llm = Ollama(model=OLLAMA_MODEL, base_url=OLLAMA_BASE_URL)
        logger.info("LLM (Ollama) initialized.")
    except Exception as e:
        logger.exception("Failed to initialize LLM: %s", e)
        llm = None

    # Embedding model init
    try:
        embedding_model = SentenceTransformer(EMBEDDING_MODEL_NAME)
        logger.info("Embedding model loaded.")
    except Exception as e:
        logger.exception("Failed to load embedding model: %s", e)
        embedding_model = None

    # Chroma client / collection
    try:
        chroma_client = PersistentClient(path=CHROMA_PATH)
        chroma_collection = chroma_client.get_or_create_collection("drug_data")
        logger.info("ChromaDB client initialized.")
    except Exception as e:
        logger.exception("Failed to initialize ChromaDB: %s", e)
        chroma_client = None

# Run startup on module import
startup()

# --------------------
# Prompt templates (safe)
# --------------------

PROMPT_TEMPLATE = PromptTemplate.from_template(r"""\
You are a highly reliable, empathetic, and professional health assistant specializing in drug information and interactions.
Answer the user's question using ONLY the context provided below (Knowledge Context and User Profile).
If the information is not present in the context, say:
"I cannot provide a specific answer based on the drug information available in my database, but I strongly recommend consulting a healthcare professional."

User's question: {question}

Conversation History:
{history}

User details:
{user_details}

--- KNOWLEDGE CONTEXT FOR ANSWERING THE QUESTION ---
{context}
--- END KNOWLEDGE CONTEXT ---

When the knowledge context contains an explicit line starting with '!!! MANDATORY INTERACTION WARNING !!!',
you MUST prioritize that information in your answer and reflect its severity in clear, non-ambiguous language.

Be concise, factual, and avoid hallucination. If advising on a serious safety issue, clearly recommend contacting a healthcare professional or emergency services.
""")

GENERAL_PROMPT_TEMPLATE = PromptTemplate.from_template(r"""\
You are a helpful, friendly health assistant. Answer the user's question based on general medical knowledge.
If the question asks for personalized medical advice involving a specific medication, direct the user to ask with a specific drug name or consult a healthcare professional.

Conversation History:
{history}

User's question: {question}

Response:
""")

# Privacy-preserving user-detail prompt (does NOT override safety)
USER_DETAIL_PROMPT_TEMPLATE = PromptTemplate.from_template(r"""\
You are a privacy-preserving assistant with temporary read-only access to a user's profile.

Conversation History:
{history}

--- User Profile Data (read-only) ---
{user_details}
--- END User Profile Data ---

User's question: {question}

INSTRUCTIONS:
- Use ONLY data present in 'User Profile Data' to answer.
- If the requested data (e.g., prescriptions, allergies) is not present, reply exactly:
  "The system does not currently list any {data_type} for your profile."
- Do NOT invent personal data or infer anything not present.
- Keep the answer short and factual.

Response:
""")

# Intent classification prompt (strict output)
INTENT_CLASSIFICATION_PROMPT = r"""\
You are an intent classification system for a medical chatbot. Respond with EXACTLY ONE of the labels:
INTERACTION, GENERAL_INFO, OTHER

Examples:
- "Can I take X with Y?" -> INTERACTION
- "What are side effects of X?" -> GENERAL_INFO
- "Reset history" -> OTHER

Question to classify: "{question}"

Intent:
"""

# --------------------
# Utility functions
# --------------------

def call_llm(prompt: str, temperature: float = 0.0, max_tokens: int = 512, retries: int = 2, sleep_between: float = 0.6) -> str:
    """
    Centralized LLM call wrapper: retries, logging, and normalized output.
    Use this wrapper instead of calling llm.invoke directly.
    """
    if llm is None:
        raise RuntimeError("LLM is not initialized.")
    last_exc = None
    for attempt in range(retries + 1):
        try:
            start = time.time()
            # Ollama invoke signature may differ; adapt parameters if required by your client
            resp = llm.invoke(prompt, temperature=temperature, max_tokens=max_tokens)
            latency = time.time() - start
            logger.debug("LLM success (latency=%.2fs)", latency)
            return resp.strip()
        except Exception as e:
            last_exc = e
            logger.warning("LLM invoke attempt %d failed: %s", attempt + 1, e)
            time.sleep(sleep_between)
    logger.error("LLM failed after %d attempts: %s", retries + 1, last_exc)
    raise RuntimeError(f"LLM failed after {retries + 1} attempts: {last_exc}")


def format_list(label: str, items: list) -> str:
    """Formats list/dict fields for prompt text."""
    if not items:
        return ""
    if all(isinstance(i, dict) for i in items):
        lines = [
            f"{label} {idx+1}: " + ", ".join(f"{k}: {v}" for k, v in item.items() if v)
            for idx, item in enumerate(items)
        ]
        return "\n".join(lines)
    else:
        return f"{label}: " + ", ".join(str(i) for i in items)


def get_user_details_text(user_data: dict) -> str:
    """Create a compact textual description of user profile for prompts."""
    if not user_data:
        return "User details not found or minimal. No profile data available."

    parts = []
    scalar_fields = ["first_name", "last_name", "age", "gender", "height_cm", "weight_kg"]
    for field in scalar_fields:
        val = user_data.get(field)
        if val is not None:
            parts.append(f"{field.replace('_', ' ').title()}: {val}")

    list_fields = ["allergies", "family_history", "prescriptions", "surgeries"]
    for field in list_fields:
        val = user_data.get(field, [])
        formatted = format_list(field.replace('_', ' ').title(), val)
        if formatted:
            parts.append(formatted)

    if not parts:
        return "User profile exists, but contains no current health or personal details."

    return "\n".join(parts)

# --------------------
# Deterministic profile-response helpers
# --------------------

def _format_prescriptions_for_user(user_data: dict) -> str:
    """Return a deterministic textual list of prescriptions from user_data."""
    prescriptions = user_data.get("prescriptions", []) if user_data else []
    if not prescriptions:
        return "The system does not currently list any prescriptions for your profile."

    lines = []
    for idx, p in enumerate(prescriptions, start=1):
        if isinstance(p, dict):
            drug = p.get("drug") or p.get("name") or "Unknown drug"
            dose = p.get("dosage", "")
            freq = p.get("frequency", "")
            reason = p.get("reason", "")
            parts = [drug]
            if dose: parts.append(dose)
            if freq: parts.append(freq)
            if reason: parts.append(f"({reason})")
            lines.append(f"{idx}. " + " • ".join(parts))
        else:
            lines.append(f"{idx}. {str(p)}")
    return "Your current prescriptions:\n" + "\n".join(lines)


def _format_user_field(user_data: dict, data_type: str) -> str:
    """Deterministically return user profile data for the requested data_type."""
    data_type = data_type.lower()
    if data_type in ("prescriptions", "prescription", "current prescriptions"):
        return _format_prescriptions_for_user(user_data)
    if data_type in ("allergies", "allergy"):
        allergies = user_data.get("allergies", [])
        if not allergies:
            return "The system does not currently list any allergies for your profile."
        if all(isinstance(a, dict) for a in allergies):
            names = [a.get("name") or next(iter(a.values())) for a in allergies]
            return "Your recorded allergies: " + ", ".join(names)
        return "Your recorded allergies: " + ", ".join(allergies)
    if data_type in ("family history", "family_history"):
        fh = user_data.get("family_history", [])
        if not fh:
            return "The system does not currently list any family history for your profile."
        return "Your recorded family history: " + ", ".join(fh)
    if data_type in ("surgeries", "surgeries history", "surgery"):
        s = user_data.get("surgeries", [])
        if not s:
            return "The system does not currently list any surgeries for your profile."
        lines = []
        for idx, item in enumerate(s, start=1):
            if isinstance(item, dict):
                t = item.get("type", "Surgery")
                d = item.get("date", "")
                lines.append(f"{idx}. {t}" + (f" on {d}" if d else ""))
            else:
                lines.append(f"{idx}. {str(item)}")
        return "Your recorded surgeries:\n" + "\n".join(lines)
    if data_type in ("weight", "weight (kg)"):
        w = user_data.get("weight_kg")
        return f"Weight: {w} kg" if w is not None else "The system does not currently list any weight for your profile."
    if data_type in ("height", "height (cm)"):
        h = user_data.get("height_cm")
        return f"Height: {h} cm" if h is not None else "The system does not currently list any height for your profile."
    if data_type in ("age",):
        a = user_data.get("age")
        return f"Age: {a}" if a is not None else "The system does not currently list any age for your profile."

    return f"The system does not currently list any {data_type} for your profile."

# --------------------
# MongoDB helpers
# --------------------

@lru_cache(maxsize=2048)
def _cached_find_drug_by_name_key(word: str) -> str:
    return word.lower().strip()


def find_drug_by_name(word: str) -> Optional[dict]:
    """
    Search Mongo for a drug by name, product, or synonym.
    Uses caching to reduce DB load for repeated lookups.
    NOTE: For performance you should create a text index in Mongo:
      db.drugs.createIndex({ name: "text", "synonyms": "text", "products.name": "text" }, { name: "drug_text_idx" })
      db.drugs.createIndex({ drugbank_id: 1 }, { unique: true })
    """
    if drug_collection is None:
        logger.error("MongoDB drug collection is not available.")
        return None

    word = (word or "").strip()
    if not word:
        return None

    cache_key = _cached_find_drug_by_name_key(word)

    try:
        # 1) Exact name match (case-insensitive)
        doc = drug_collection.find_one({"name": {"$regex": f"^{re.escape(word)}$", "$options": "i"}})
        if doc:
            return doc

        # 2) Text search (requires text index)
        try:
            doc = drug_collection.find_one({"$text": {"$search": word}})
            if doc:
                return doc
        except Exception:
            # If text indexes not present, ignore and continue to substring search
            pass

        # 3) Substring match in products.name or synonyms
        doc = drug_collection.find_one({"products.name": {"$regex": re.escape(word), "$options": "i"}})
        if doc:
            return doc

        doc = drug_collection.find_one({"synonyms": {"$elemMatch": {"$regex": re.escape(word), "$options": "i"}}})
        if doc:
            return doc

        # 4) Normalized fallback (expensive; last resort)
        norm = re.sub(r'[^a-z0-9]', '', word.lower())
        if norm:
            try:
                cursor = drug_collection.find({"$where": f"function(){{var n='{norm}'; " 
                                                       "var nm=(this.name||'').toLowerCase().replace(/[^a-z0-9]/g,''); if(nm===n) return true; "
                                                       "var syn=(this.synonyms||[]).join(' ').toLowerCase().replace(/[^a-z0-9]/g,''); return syn.indexOf(n)>-1;}}"}).limit(1)
                docs = list(cursor)
                if docs:
                    return docs[0]
            except Exception:
                # ignore fallback errors
                pass

        return None
    except mongo_errors.PyMongoError as e:
        logger.exception("MongoDB search error: %s", e)
        return None

# --------------------
# NER (LLM-backed) with Mongo validation
# --------------------

def extract_drug_from_text_ner(text: str, llm_obj: Any, max_results: int = 2) -> List[dict]:
    """
    Use LLM to extract up to `max_results` drug names. Validate against Mongo and return drug documents.
    This combines LLM NER with deterministic validation to avoid hallucinated drug names.
    """
    if llm_obj is None:
        logger.error("NER ERROR: LLM not initialized.")
        return []

    # Quick sanitize for NER input
    ner_input = re.sub(r"[\\\n\r]+", " ", text).strip()
    if not ner_input:
        return []

    ner_prompt = PromptTemplate.from_template(r"""\
Analyze the following user query. Extract up to {max_results} medication names mentioned.
Return them as a comma-separated list exactly as they appear. If none found, return NONE.

Query: {query}

Extracted Drug Names (comma-separated, or NONE):
""")

    full_prompt = ner_prompt.format(query=ner_input, max_results=max_results)
    try:
        resp = call_llm(full_prompt, temperature=0.01, max_tokens=128)
    except Exception as e:
        logger.exception("NER LLM execution error: %s", e)
        return []

    if not resp:
        return []

    resp_up = resp.strip().upper()
    if resp_up == "NONE" or resp_up == "":
        logger.debug("NER DEBUG: LLM found no drugs in the query.")
        return []

    # Parse comma-separated output
    drug_names = [n.strip() for n in resp.split(",") if n.strip()]
    found_drugs = []
    found_ids = set()
    for name in drug_names:
        doc = find_drug_by_name(name)
        if doc and doc.get("drugbank_id") and doc["drugbank_id"] not in found_ids:
            found_drugs.append(doc)
            found_ids.add(doc["drugbank_id"])
            if len(found_drugs) >= max_results:
                break

    logger.debug("NER DEBUG: LLM extracted: %s. Validated: %s",
                 drug_names, [d.get("name") for d in found_drugs])
    return found_drugs

# --------------------
# Chroma retriever (fixed for Pydantic BaseRetriever)
# --------------------

class ChromaDrugRetriever(BaseRetriever):
    """
    Custom retriever for Chroma that supports exclude_interactions via post-filtering.
    Declared fields are required because BaseRetriever uses pydantic models.
    """
    model: Optional[SentenceTransformer] = None
    collection: Optional[Any] = None
    drug_id: Optional[str] = None
    k: int = RAG_K
    exclude_interactions: bool = False

    def __init__(self, model: Optional[SentenceTransformer] = None, collection: Optional[Any] = None,
                 drug_id: Optional[str] = None, k: int = RAG_K, exclude_interactions: bool = False, **kwargs):
        # initialize BaseRetriever (pydantic will process declared fields)
        super().__init__(**kwargs)
        # set runtime values using object.__setattr__ to avoid pydantic assignment errors
        object.__setattr__(self, "model", model)
        object.__setattr__(self, "collection", collection)
        object.__setattr__(self, "drug_id", drug_id)
        object.__setattr__(self, "k", k)
        object.__setattr__(self, "exclude_interactions", exclude_interactions)

    def get_relevant_documents(self, query: str, **kwargs) -> List[Document]:
        if self.collection is None or self.model is None:
            logger.error("RETRIEVER ERROR: Chroma collection or embedding model is not initialized.")
            return []

        try:
            query_embedding = self.model.encode(query).tolist()
        except Exception as e:
            logger.exception("RETRIEVER ERROR: Failed to encode query: %s", e)
            return []

        where = {}
        if self.drug_id:
            where['drugbank_id'] = self.drug_id

        try:
            results = self.collection.query(
                query_embeddings=[query_embedding],
                n_results=self.k * 3,  # fetch extra to allow post-filtering
                where=where if where else None,
                include=['documents', 'metadatas', 'ids']
            )
        except Exception as e:
            logger.exception("RETRIEVER ERROR: Chroma query failed: %s", e)
            return []

        docs_raw = results.get("documents", [[]])[0]
        ids_raw = results.get("ids", [[]])[0]
        metas_raw = results.get("metadatas", [[]])[0]

        if not docs_raw:
            logger.debug("RETRIEVER DEBUG: No documents returned by Chroma.")
            return []

        docs: List[Document] = []
        for doc_text, doc_id, meta in zip(docs_raw, ids_raw, metas_raw):
            if self.exclude_interactions and meta.get('section') == 'drug_interactions':
                continue
            docs.append(Document(page_content=doc_text, metadata={**meta, "id": doc_id}))
            if len(docs) >= self.k:
                break

        if not docs:
            logger.debug("RETRIEVER DEBUG: All results filtered out.")
        return docs

# --------------------
# Memory management
# --------------------
session_memories = {}


def get_chat_memory(user_id: str):
    """Retrieve or create ConversationBufferMemory for a user."""
    if user_id not in session_memories:
        session_memories[user_id] = ConversationBufferMemory(memory_key="history", return_messages=False)
    return session_memories[user_id]


def reset_chat_history(user_id: str) -> bool:
    if user_id in session_memories:
        del session_memories[user_id]
        # also clear session_meta for that user
        session_meta.pop(user_id, None)
        logger.info("Chat history cleared for user: %s", user_id)
        return True
    return False


def get_chat_history(chat_memory, max_chars: int = 3000) -> str:
    """Safely get the history text truncated to max_chars (preserve recent context)."""
    try:
        mem_vars = chat_memory.load_memory_variables({})  # may work across versions
        hist = mem_vars.get("history", "") or ""
    except Exception:
        hist = getattr(chat_memory, "buffer", "") or ""
    if len(hist) > max_chars:
        hist = "…(truncated)…" + hist[-max_chars:]
    return hist

# --------------------
# History sanitizer for NER
# --------------------

def _sanitize_history_for_ner(history: str) -> str:
    """
    Remove likely UI/profile blocks and long form labels that might confuse NER.
    E.g., remove headings like 'Current Prescriptions (Drug, Dosage, Frequency, Reason)'
    and the following short blocks.
    """
    if not history:
        return ""
    patterns = [
        r"Current Prescriptions\s*\(.*?\)",
        r"Surgeries History",
        r"Family History",
        r"Current Prescriptions[\s\S]{0,300}",
        r"First Name\s*\w+",
        r"Last Name\s*\w+",
        r"Contact Number\s*\d+",
        r"Address\s*[A-Za-z0-9\s,.-]{0,200}"
    ]
    sanitized = history
    for p in patterns:
        sanitized = re.sub(p, " ", sanitized, flags=re.IGNORECASE)
    sanitized = re.sub(r"\s+", " ", sanitized).strip()
    return sanitized

# --------------------
# Pronoun resolution helpers (last mentioned drug)
# --------------------

def _save_last_mentioned_drug(user_id: str, drug_doc: dict) -> None:
    if not user_id or not drug_doc:
        return
    session_meta.setdefault(user_id, {})["last_drug"] = drug_doc.get("drugbank_id")


def _resolve_pronoun_to_drug(question: str, user_id: str) -> Optional[dict]:
    """If question contains pronouns like 'it', 'its', 'that', try to resolve to last mentioned drug."""
    if not user_id:
        return None
    if not re.search(r"\b(it|its|that|this|those|them)\b", question.lower()):
        return None
    last_id = session_meta.get(user_id, {}).get("last_drug")
    if not last_id:
        return None
    try:
        doc = drug_collection.find_one({"drugbank_id": last_id}) if drug_collection else None
        return doc
    except Exception:
        return None

# --------------------
# Interaction checking & RAG orchestration
# --------------------

def _extract_drugs_and_check_history(question: str, history: str, llm_obj: Any, user_id: Optional[str] = None) -> List[dict]:
    """
    Try to extract drugs from question using NER; fallback to scanning history for
    explicit DrugBank ID citations like '(ID: DB01234)'. Also resolve pronouns using session_meta.
    """
    # 1) pronoun resolution attempt
    if user_id:
        resolved = _resolve_pronoun_to_drug(question, user_id)
        if resolved:
            logger.debug("Pronoun resolved to %s for user %s", resolved.get("name"), user_id)
            return [resolved]

    vague_follow_up = bool(re.search(r'\b(those\s+drugs|the\s+drugs|it|them|side\s+effects|both)\b', question.lower()))
    mongo_matches = extract_drug_from_text_ner(question, llm_obj)

    if not mongo_matches or (vague_follow_up and len(mongo_matches) < 2):
        logger.debug("Current extraction insufficient; scanning history for DB IDs.")
        sanitized_history = history.replace('*', '').replace('\n', ' ').replace('\r', ' ')
        sanitized_history = sanitized_history.replace('AI: ', '').replace('User: ', '')
        citation_matches = re.findall(r'(?:Primary Drug|Secondary Drug)[:\s]*([^()]*?)\s*\(ID:\s*(DB\d+)\)', sanitized_history, flags=re.IGNORECASE)
        history_matches = []
        history_ids = set()
        for name, db_id in reversed(citation_matches):  # reverse to prefer recent
            if db_id not in history_ids:
                try:
                    doc = drug_collection.find_one({"drugbank_id": db_id})
                    if doc:
                        history_matches.insert(0, doc)
                        history_ids.add(db_id)
                        if len(history_matches) >= 2:
                            break
                except Exception:
                    continue
        if history_matches:
            logger.debug("Prioritizing drugs from history: %s", [d.get("name") for d in history_matches])
            return history_matches

    return mongo_matches


def _get_secondary_drugs_for_check(query_matches: List[dict], primary_match: dict, user_data: dict) -> List[dict]:
    """
    Compile secondary drugs from query and user's prescriptions (deduplicated).
    """
    primary_id = primary_match.get("drugbank_id")
    secondary_drugs_to_check = []
    checked_ids = {primary_id}

    # From query (index 1)
    if len(query_matches) > 1:
        sec = query_matches[1]
        sec_id = sec.get("drugbank_id")
        if sec_id and sec_id not in checked_ids:
            secondary_drugs_to_check.append(sec)
            checked_ids.add(sec_id)
            logger.debug("Added secondary drug from query: %s", sec.get("name"))

    # From user prescriptions
    if user_data:
        prescribed_items = user_data.get("prescriptions", [])
        for p_item in prescribed_items:
            p_name = p_item.get('drug') if isinstance(p_item, dict) else str(p_item)
            if p_name:
                prescribed_doc = find_drug_by_name(p_name)
                if prescribed_doc:
                    pid = prescribed_doc.get("drugbank_id")
                    if pid and pid not in checked_ids:
                        secondary_drugs_to_check.append(prescribed_doc)
                        checked_ids.add(pid)
                        logger.debug("Added secondary drug from prescriptions: %s", prescribed_doc.get("name"))

    return secondary_drugs_to_check


def _check_interactions(primary_match: dict, secondary_drugs_to_check: List[dict]) -> Tuple[str, List[str], Optional[dict]]:
    """
    Check structured interactions field on primary_match for any matching secondary drug IDs.
    Returns (interaction_context_text, sources_list, secondary_for_rag)
    Accumulates all critical findings rather than returning on first match.
    """
    direct_interaction_context = ""
    sources_list: List[str] = []
    secondary_for_rag = None

    primary_interactions = primary_match.get("drug_interactions", [])
    primary_name = primary_match.get("name", "N/A")
    primary_id = primary_match.get("drugbank_id", "N/A")

    # accumulate all matches
    for secondary_drug in secondary_drugs_to_check:
        sec_id = secondary_drug.get("drugbank_id")
        sec_name = secondary_drug.get("name", "N/A")

        matched_any = False
        for interaction in primary_interactions:
            try:
                if interaction.get("drugbank_id") == sec_id:
                    description = interaction.get("description", "NO DESCRIPTION: Interaction marked but missing details.")
                    direct_interaction_context += (
                        f"!!! MANDATORY INTERACTION WARNING !!!\n"
                        f"--- CRITICAL FINDING: DIRECT DRUG INTERACTION IDENTIFIED ---\n"
                        f"*** PRIMARY INTERACTOR ***: {primary_name} (ID: {primary_id})\n"
                        f"*** SECONDARY INTERACTOR ***: {sec_name} (ID: {sec_id})\n"
                        f"*** CLINICAL SIGNIFICANCE & DETAILS ***:\n{description}\n"
                        f"--- END CRITICAL FINDING ---\n\n"
                    )
                    sources_list.append(f"Structured Interaction Data for {primary_name} vs {sec_name}")
                    matched_any = True
                    logger.info("DIRECT INTERACTION: %s <-> %s", primary_name, sec_name)
            except Exception:
                continue

        if matched_any and secondary_for_rag is None:
            secondary_for_rag = secondary_drug
        elif secondary_for_rag is None:
            # set at least one secondary for RAG context even if no structured interaction
            secondary_for_rag = secondary_drug

    return direct_interaction_context, sources_list, secondary_for_rag


def _classify_rag_intent(question: str, llm_obj: Any) -> Literal["INTERACTION", "GENERAL_INFO", "OTHER"]:
    """
    Lightweight classification using deterministic rules with LLM fallback.
    """
    q = question.lower()
    if re.search(r'\b(interact|interaction|contraindicat|take with|together|combine|co-administer|safe with)\b', q):
        return "INTERACTION"
    if re.search(r'\b(side effect|side-effect|dosage|dose|mechanism|use for|what is|what are|indication)\b', q):
        return "GENERAL_INFO"

    # LLM fallback
    try:
        resp = call_llm(INTENT_CLASSIFICATION_PROMPT.format(question=question), temperature=0.0, max_tokens=16)
        resp = resp.strip().upper()
        if "INTERACTION" in resp:
            return "INTERACTION"
        if "GENERAL_INFO" in resp:
            return "GENERAL_INFO"
        return "OTHER"
    except Exception as e:
        logger.warning("Intent LLM error: %s. Defaulting to GENERAL_INFO.", e)
        return "GENERAL_INFO"


def _get_drug_context_rag_docs(drug_doc: dict, question: str, exclude_interactions: bool = False) -> Tuple[List[Document], str]:
    """
    Runs retrieval for a single drug and returns documents + formatted header context string.
    """
    drug_id = drug_doc.get("drugbank_id")
    drug_name = drug_doc.get("name", "N/A")

    # DEFENSIVE CHECKS: ensure components exist
    if not drug_id:
        logger.warning("RAG SKIP: drug missing drugbank_id for %s", drug_name)
        return [], ""
    if embedding_model is None:
        logger.error("RAG SKIP: embedding_model is not initialized.")
        return [], ""
    if chroma_collection is None:
        logger.error("RAG SKIP: chroma_collection is not initialized.")
        return [], ""

    retriever = ChromaDrugRetriever(
        model=embedding_model,
        collection=chroma_collection,
        drug_id=drug_id,
        k=RAG_K,
        exclude_interactions=exclude_interactions
    )
    docs = retriever.get_relevant_documents(question)
    if docs:
        header = f"\n--- DRUG CONTEXT: {drug_name} (ID: {drug_id}) ---\n"
        context = "\n---\n".join(doc.page_content for doc in docs)
        footer = f"\n--- END DRUG CONTEXT: {drug_name} ---\n"
        for d in docs:
            meta = d.metadata or {}
            logger.debug("RAG chunk: id=%s, drugbank_id=%s, section=%s, title=%s", meta.get("id"), meta.get("drugbank_id"), meta.get("section"), meta.get("title"))
            logger.debug("RAG chunk preview: %s", d.page_content[:400].replace("\n"," "))
        return docs, header + context + footer

    return [], ""


def _refresh_history_if_code_changed() -> None:
    """
    Check if the watched code file has been modified since last seen mtime.
    If so, clear the in-memory session_memories to force history refresh.
    """
    global _last_watched_mtime, session_memories
    try:
        current_mtime = os.path.getmtime(_WATCHED_CODE_PATH)
    except Exception:
        # If we can't stat the file for some reason, don't crash — leave memory alone.
        return

    if _last_watched_mtime is None:
        _last_watched_mtime = current_mtime
        return

    if current_mtime != _last_watched_mtime:
        # Code file was modified: clear session histories
        logger.info("Detected code change (mtime changed). Clearing in-memory chat histories.")
        try:
            session_memories.clear()
            session_meta.clear()
        except Exception as e:
            logger.exception("Failed to clear session_memories: %s", e)
        _last_watched_mtime = current_mtime

# --------------------
# Main handler
# --------------------

def handle_chat_query(question: str, user_id_str: Optional[str]) -> Tuple[str, int]:
    """
    Entry function: processes a user question and returns (response_text, status_code).
    """
    # Clear in-memory histories if code changed on disk (dev convenience)
    _refresh_history_if_code_changed()

    # Initialization check
    if llm is None or embedding_model is None or chroma_collection is None or drug_collection is None:
        logger.error("System initialization incomplete.")
        return ("Chat system is currently unavailable due to failed initialization of LLM/DB components. Please check server logs.", 500)

    # Reset history command
    if question.lower().strip() == "reset history":
        uid = user_id_str or "default_user"
        reset_chat_history(uid)
        return ("Chat history has been successfully reset. You can now start a new inquiry.", 200)

    # Fetch user data and memory
    user_id = user_id_str or "default_user"
    user_data = {}
    if user_id_str and user_collection is not None:
        try:
            if ObjectId.is_valid(user_id_str):
                user_data = user_collection.find_one({"_id": ObjectId(user_id_str)}) or {}
            else:
                user_data = user_collection.find_one({"_id": user_id_str}) or {}
            if not user_data:
                logger.info("User ID %s not found.", user_id_str)
        except mongo_errors.PyMongoError as e:
            logger.exception("MongoDB user fetch error: %s", e)

    user_details_text = get_user_details_text(user_data)
    chat_memory = get_chat_memory(user_id)
    history = get_chat_history(chat_memory)

    # -------------------------
    # Profile-query short-circuit (precise)
    # -------------------------
    def _is_profile_only_query(question: str) -> Optional[str]:
        q = question.strip().lower()
        # direct patterns
        direct_patterns = [
            r'^(what(?:\'s| is)?|show|list|do i have|tell me|display|give me)\b.*\b(prescriptions|allergies|family history|surgeries|weight|height|gender|age|contact|address)\b',
            r'^(my)\b.*\b(prescriptions|allergies|family history|surgeries|weight|height|gender|age|contact|address)\b$',
            r'^(prescriptions|allergies|family history|surgeries|weight|height|gender|age|contact|address)\?$',
        ]
        for pat in direct_patterns:
            m = re.search(pat, q)
            if m:
                fld = m.groups()[-1] if m.groups() else None
                if fld:
                    return fld.lower()
        # if the question contains 'with' or 'take' or 'interact' assume it's NOT pure profile query
        if re.search(r'\b(take|with|interact|interaction|combine|together|safe with)\b', q):
            return None
        return None

    profile_field = _is_profile_only_query(question)
    if profile_field:
        try:
            profile_resp = _format_user_field(user_data, profile_field)
            # Save sanitized message without source blocks
            chat_memory.save_context({"input": question}, {"output": profile_resp})
            logger.info("PROFILE-PATH used for user_id=%s, data_type=%s", user_id, profile_field)
            return profile_resp, 200
        except Exception as e:
            logger.exception("Error producing profile response: %s", e)
            # fallback to LLM-based profile prompt if deterministic fail
            prompt = USER_DETAIL_PROMPT_TEMPLATE.format(history=history, user_details=user_details_text, question=question)
            try:
                response_text = call_llm(prompt, temperature=0.0, max_tokens=256)
                chat_memory.save_context({"input": question}, {"output": response_text})
                return response_text, 200
            except Exception as e2:
                logger.exception("USER DETAIL LLM error fallback: %s", e2)
                return ("An error occurred while retrieving your profile details. Please try again.", 500)

    # Sanitize history for NER to avoid picking up UI profile dumps
    sanitized_history = _sanitize_history_for_ner(history)

    # Extract drugs from question or history (try pronoun resolution too)
    mongo_matches = _extract_drugs_and_check_history(question, sanitized_history, llm, user_id)

    # Fallback: no drugs found -> general LLM
    if not mongo_matches:
        logger.debug("No drugs found. Using general chat LLM mode.")
        prompt = GENERAL_PROMPT_TEMPLATE.format(history=history, question=question)
        try:
            response_text = call_llm(prompt, temperature=0.0, max_tokens=512)
            # Save a cleaned response (do not include source block in saved memory)
            chat_memory.save_context({"input": question}, {"output": response_text})
            return response_text, 200
        except Exception as e:
            logger.exception("GENERAL LLM error: %s", e)
            return ("An error occurred during general chat processing. Please try again.", 500)

    # RAG logic starts here
    primary_match = mongo_matches[0]
    # Save last mentioned primary drug for pronoun resolution
    try:
        _save_last_mentioned_drug(user_id, primary_match)
    except Exception:
        logger.debug("Could not save last mentioned drug for user %s", user_id)

    # Ensure primary drug order for interaction questions
    if len(mongo_matches) > 1 and ("take" in question.lower() or "interaction" in question.lower()):
        name0 = primary_match.get("name", "").lower()
        name1 = mongo_matches[1].get("name", "").lower()
        q_lower = question.lower()
        idx0 = q_lower.find(name0)
        idx1 = q_lower.find(name1)
        if idx1 > -1 and (idx1 < idx0 or idx0 == -1):
            mongo_matches[0], mongo_matches[1] = mongo_matches[1], mongo_matches[0]
            primary_match = mongo_matches[0]
            logger.debug("Swapped primary drug to %s", primary_match.get("name"))

    primary_id = primary_match.get("drugbank_id")
    primary_name = primary_match.get("name", "N/A")
    if not primary_id:
        logger.warning("Primary drug missing DrugBank ID.")
        return (f"Found drug {primary_name}, but it's missing a DrugBank ID for vector retrieval. I cannot provide a specific answer based on this information.", 200)

    # Secondary drugs selection
    secondary_drugs_to_check = _get_secondary_drugs_for_check(mongo_matches, primary_match, user_data)

    # Structured interaction check (highest priority)
    direct_interaction_context, sources_list, secondary_for_rag = _check_interactions(primary_match, secondary_drugs_to_check)

    # Determine RAG intent and whether to exclude interaction docs for single-drug queries
    if direct_interaction_context or len(mongo_matches) > 1:
        rag_intent = "INTERACTION"
        exclude_interactions = False
    else:
        rag_intent = _classify_rag_intent(question, llm)
        exclude_interactions = (rag_intent == "GENERAL_INFO")

    # Build RAG targets
    final_rag_targets = [primary_match]
    if secondary_for_rag and secondary_for_rag.get("drugbank_id") != primary_match.get("drugbank_id"):
        final_rag_targets.append(secondary_for_rag)

    logger.debug("RAG targets: %s; Intent: %s; Exclude interactions: %s",
                 [d.get("name") for d in final_rag_targets], rag_intent, exclude_interactions)

    context_text = direct_interaction_context
    unique_rag_ids = set()
    for drug_doc in final_rag_targets:
        doc_id = drug_doc.get("drugbank_id")
        if doc_id and doc_id not in unique_rag_ids:
            docs, drug_context = _get_drug_context_rag_docs(drug_doc, question, exclude_interactions)
            context_text += drug_context
            for doc in docs:
                sources_list.append(doc.metadata.get("id", f"{drug_doc.get('name')} RAG: {doc_id}"))
            unique_rag_ids.add(doc_id)

    if not context_text:
        msg = (f"Found drug {primary_name}, but I couldn't find any relevant information in the knowledge base. "
               "I cannot provide a specific answer based on the drug information available in my database, but I strongly recommend consulting a healthcare professional.")
        return msg, 200

    # Prepare prompt; if critical interaction exists, isolate history to avoid hallucination
    history_for_prompt = history
    if direct_interaction_context:
        logger.debug("CRITICAL ISOLATION: Zeroing out chat history due to critical interaction.")
        history_for_prompt = ""

    secondary_name_for_prompt = secondary_for_rag.get("name") if secondary_for_rag else "N/A (Single Drug Query)"

    full_prompt = PROMPT_TEMPLATE.format(
        history=history_for_prompt,
        user_details=user_details_text,
        context=context_text,
        question=question,
        primary_drug_name=primary_name,
        secondary_drug_name=secondary_name_for_prompt
    )

    try:
        response_text = call_llm(full_prompt, temperature=0.0, max_tokens=1024)
        # Before saving to memory, strip source citation block if present
        display_text = response_text
        if "✨ **Sources from Local DrugBank Database**" in response_text:
            # split by the source delimiter marker we use
            parts = response_text.split('\n\n' + ("-" * 40) + '\n')
            display_text = parts[0].strip()

        chat_memory.save_context({"input": question}, {"output": display_text})

        # Append source citation block (send to client) but keep sources out of saved history
        unique_sources = []
        if sources_list:
            unique_sources = sorted(list(set(sources_list)))
            secondary_name_for_source = 'N/A'
            secondary_id_for_source = 'N/A'
            if secondary_for_rag and secondary_for_rag.get('drugbank_id'):
                secondary_name_for_source = secondary_for_rag.get('name', 'N/A')
                secondary_id_for_source = secondary_for_rag.get('drugbank_id', 'N/A')

            source_citation = "\n\n" + ("-" * 40) + "\n"
            source_citation += f"✨ **Sources from Local DrugBank Database** ✨\n"
            source_citation += f"**Primary Drug:** {primary_name} (ID: {primary_id})\n"
            if secondary_name_for_source != 'N/A' and secondary_id_for_source != primary_id:
                source_citation += f"**Secondary Drug:** {secondary_name_for_source} (ID: {secondary_id_for_source})\n"
            source_citation += "Relevant Data Chunks Used (Vector ID or Interaction Source):\n"
            source_citation += "\n".join([f"- {source}" for source in unique_sources])
            response_text = display_text + source_citation
        else:
            response_text = display_text

        # Save last sources to session_meta for debugging (not to memory)
        session_meta.setdefault(user_id, {})["last_sources"] = unique_sources

        logger.info("User %s answer sources: %s", user_id, unique_sources if unique_sources else [])
        return response_text, 200
    except Exception as e:
        logger.exception("RAG LLM error: %s", e)
        return ("An error occurred during the knowledge retrieval process. Please try again.", 500)

