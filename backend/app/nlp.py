"""Transparent baseline NLP: keyword categories, lexicon sentiment/severity, TF-IDF similarity, KMeans clustering."""
import re
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score

CATEGORIES = {  # configurable keyword map
    "Packaging/Damage": ["damaged", "crushed", "broken", "dent", "torn", "leak", "packaging", "box"],
    "Delivery": ["delivery", "delayed", "late", "courier", "shipment", "arrived", "tracking"],
    "App/Software": ["app", "crash", "login", "freeze", "update", "bug", "error", "release"],
    "Billing": ["charged", "refund", "invoice", "billing", "payment", "overcharged"],
    "Service": ["rude", "agent", "support", "staff", "waiting", "service"],
}
NEG = {"terrible", "worst", "angry", "broken", "damaged", "crash", "late", "rude", "refund", "never", "useless", "bad", "crushed", "delayed", "overcharged", "freeze"}
POS = {"thanks", "great", "good", "happy", "resolved", "helpful"}
HIGH = {"unsafe", "fire", "injury", "leak", "fraud", "stolen", "data", "legal"}

def clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())).strip()

def classify(text: str):
    toks = set(clean(text).split())
    scores = {c: len(toks & set(k)) for c, k in CATEGORIES.items()}
    best, n = max(scores.items(), key=lambda x: x[1])
    if n == 0: return "Uncategorised", 0.0
    return best, round(n / (sum(scores.values())), 2)  # share of matched keywords; a heuristic, not a probability

def sentiment(text: str) -> str:
    t = set(clean(text).split()); s = len(t & POS) - len(t & NEG)
    return "negative" if s < 0 else "positive" if s > 0 else "neutral"

def severity(text: str) -> str:
    t = set(clean(text).split())
    if t & HIGH: return "high"
    return "medium" if len(t & NEG) >= 2 else "low"

def analyse(text: str) -> dict:
    cat, conf = classify(text)
    return {"clean_text": clean(text), "category": cat, "category_confidence": conf,
            "sentiment": sentiment(text), "severity": severity(text)}

def similar(target_id: int, ids: list[int], texts: list[str], k: int = 5):
    if len(ids) < 2 or target_id not in ids: return []
    X = TfidfVectorizer(stop_words="english").fit_transform(texts)
    sims = cosine_similarity(X[ids.index(target_id)], X).ravel()
    order = [i for i in np.argsort(-sims) if ids[i] != target_id][:k]
    return [{"id": ids[i], "score": round(float(sims[i]), 3)} for i in order if sims[i] > 0]

MIN_CLUSTER_DATA = 20
def cluster(texts: list[str]):
    """Returns (labels, method, silhouette). Falls back to one group when data is too small."""
    n = len(texts)
    if n < MIN_CLUSTER_DATA:
        return [0] * n, "single-group (insufficient data < %d)" % MIN_CLUSTER_DATA, None
    X = TfidfVectorizer(stop_words="english", min_df=2).fit_transform(texts)
    best = None
    for k in range(2, min(8, n // 5) + 1):
        lab = KMeans(n_clusters=k, n_init=5, random_state=42).fit_predict(X)
        if len(set(lab)) < 2: continue
        s = float(silhouette_score(X, lab))
        if best is None or s > best[1]: best = (lab, s, k)
    if best is None: return [0] * n, "single-group (no valid split)", None
    return list(map(int, best[0])), f"TF-IDF + KMeans (k={best[2]}, chosen by silhouette)", round(best[1], 3)

def label_cluster(texts: list[str]) -> str:
    v = TfidfVectorizer(stop_words="english"); X = v.fit_transform(texts)
    top = np.asarray(X.sum(axis=0)).ravel().argsort()[::-1][:3]
    return ", ".join(v.get_feature_names_out()[i] for i in top)
