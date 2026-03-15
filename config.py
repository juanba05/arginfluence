"""
config.py — Configuración central de ArgInfluence.
Todos los valores ajustables del proyecto viven acá.
Nunca hardcodear estos valores en otros módulos.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# ── Rutas base ──────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
ACTORS_DIR = BASE_DIR / "actors"

SEED_ACTORS_PATH = ACTORS_DIR / "seed_actors.json"
IDEOLOGY_LABELS_PATH = ACTORS_DIR / "ideology_labels.json"
SQLITE_PATH = DATA_DIR / "cache.sqlite"

# ── Supabase ─────────────────────────────────────────────────────────────────
SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "")

# ── APIs externas ─────────────────────────────────────────────────────────────
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "")
TWSCRAPE_ACCOUNTS = os.getenv("TWSCRAPE_ACCOUNTS", "")

# ── Scraping ─────────────────────────────────────────────────────────────────
SCRAPING_BATCH_SIZE = 500        # items máximos por batch
SCRAPING_MAX_RETRIES = 3         # reintentos ante fallo de red
SCRAPING_RETRY_DELAY_S = 5       # segundos entre reintentos
SCRAPING_REQUEST_TIMEOUT_S = 30  # timeout por request HTTP

# YouTube
YOUTUBE_MAX_RESULTS = 50         # resultados por búsqueda

# RSS
RSS_MAX_ITEMS = 100              # items máximos por feed

# Twitter / twscrape
TWITTER_MAX_TWEETS = 200         # tweets máximos por actor por sesión

# ── NLP — HuggingFace Inference API (modelos en la nube, no locales) ──────────
HUGGINGFACE_API_KEY = os.getenv("HUGGINGFACE_API_KEY", "")

HF_API_URL_EMBEDDINGS = "https://api-inference.huggingface.co/pipeline/feature-extraction/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
HF_API_URL_SENTIMENT  = "https://api-inference.huggingface.co/models/lxyuan/distilbert-base-multilingual-cased-sentiments-student"
HF_API_URL_TOPICS     = "https://api-inference.huggingface.co/models/facebook/bart-large-mnli"

HF_BATCH_SIZE    = 20   # máximo de textos por request al free tier
HF_RETRY_DELAY   = 10   # segundos de espera ante error 503 (modelo cargando)
HF_RATELIMIT_DELAY = 60 # segundos de espera ante error 429 (rate limit)

TOPIC_CANDIDATES = [
    "economía y finanzas", "seguridad y policía", "política exterior",
    "derechos humanos", "medio ambiente", "educación", "salud",
    "corrupción", "libertad de expresión", "elecciones", "pobreza",
    "dólar e inflación", "ajuste fiscal", "kirchnerismo", "libertad avanza"
]

# ── Memoria RAM ───────────────────────────────────────────────────────────────
RAM_MAX_PROCESSING_GB = 2.0      # límite durante procesamiento activo
RAM_MAX_IDLE_GB = 0.3            # límite en reposo

# ── Grafo / NetworkX ─────────────────────────────────────────────────────────
GRAPH_PAGERANK_ALPHA = 0.85      # factor de amortiguación PageRank
GRAPH_MIN_EDGE_WEIGHT = 0.1      # peso mínimo para incluir arista en visualización

# ── Logging ───────────────────────────────────────────────────────────────────
LOG_LEVEL = "INFO"
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s — %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
