import os


BASE_DIR = os.path.dirname(os.path.abspath(__file__))

AUTH_DB_PATH = os.getenv("AUTH_DB_PATH", os.path.join(BASE_DIR, "users.db"))
TENANCY_DB_PATH = os.getenv("TENANCY_DB_PATH", os.path.join(BASE_DIR, "tenancy_data.db"))
PROPERTY_DB_PATH = os.getenv("PROPERTY_DB_PATH", os.path.join(BASE_DIR, "property_listings.db"))
FAISS_INDEX_DIR = os.getenv("FAISS_INDEX_DIR", os.path.join(BASE_DIR, "faiss_indexes"))
UPLOAD_ROOT = os.getenv("UPLOAD_ROOT", os.path.join(BASE_DIR, "uploads"))

DEFAULT_SEARCH_RADIUS_KM = float(os.getenv("DEFAULT_SEARCH_RADIUS_KM", "5.0"))
DEFAULT_TOP_N_LISTINGS = int(os.getenv("DEFAULT_TOP_N_LISTINGS", "5"))

EMBEDDING_MODELS = [
    "text-embedding-3-small",
    "text-embedding-3-large",
]

CHAT_MODELS = [
    "gpt-4o-mini",
    "gpt-4o",
    "gpt-4-turbo",
]

SINGAPORE_LOCATIONS = {
    "orchard": (1.3048, 103.8318),
    "orchard road": (1.3048, 103.8318),
    "marina bay": (1.2781, 103.8540),
    "chinatown": (1.2830, 103.8440),
    "bugis": (1.2997, 103.8556),
    "sentosa": (1.2572, 103.8230),
    "clarke quay": (1.2899, 103.8467),
    "raffles place": (1.2837, 103.8512),
    "newton": (1.3125, 103.8382),
    "tampines": (1.3496, 103.9456),
    "bedok": (1.3240, 103.9301),
    "punggol": (1.4051, 103.9021),
    "jurong east": (1.3330, 103.7425),
    "woodlands": (1.4370, 103.7860),
    "bishan": (1.3507, 103.8487),
    "toa payoh": (1.3343, 103.8480),
    "nus": (1.2966, 103.7764),
    "ntu": (1.3483, 103.6831),
    "smu": (1.2969, 103.8517),
    "sutd": (1.3404, 103.9632),
    "central": (1.3000, 103.8500),
    "central region": (1.3000, 103.8500),
    "north": (1.4200, 103.8200),
    "east": (1.3500, 103.9400),
    "west": (1.3500, 103.7500),
    "north-east": (1.3800, 103.8900),
    "little india": (1.3067, 103.8518),
    "city hall": (1.2930, 103.8520),
}
