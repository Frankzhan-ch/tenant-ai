import calendar
import os
import re
import unicodedata
from datetime import datetime, timedelta

from config import BASE_DIR, UPLOAD_ROOT


def normalize_plain(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text or "")
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized.strip()


def chunk_text(text: str, max_chunk_size=800, overlap=100):
    words = text.split()
    if len(words) <= max_chunk_size:
        return [text]

    chunks = []
    current_chunk = []
    current_length = 0

    for word in words:
        word_len = len(word) + 1
        if current_length + word_len > max_chunk_size and current_chunk:
            chunks.append(" ".join(current_chunk))
            overlap_words = current_chunk[-overlap:] if len(current_chunk) > overlap else current_chunk
            current_chunk = overlap_words + [word]
            current_length = sum(len(w) + 1 for w in current_chunk)
        else:
            current_chunk.append(word)
            current_length += word_len

    if current_chunk:
        chunks.append(" ".join(current_chunk))

    return chunks


def extract_rent_info(user_message: str) -> dict:
    extracted = {}
    rent_patterns = [
        (r"\$(\d+(?:,\d{3})*(?:\.\d{2})?)", True),
        (r"(\d+(?:,\d{3})*(?:\.\d{2})?)\s*(?:dollars?)\b", False),
        (r"(?:rent(?:\s+is)?)\s*[:=]?\s*(\d+(?:,\d{3})*(?:\.\d{2})?)", False),
        (r"(?:pay(?:ing)?)\s+(\d+(?:,\d{3})*(?:\.\d{2})?)", False),
    ]

    for pattern, _ in rent_patterns:
        rent_match = re.search(pattern, user_message, re.IGNORECASE)
        if rent_match:
            amount_str = rent_match.group(1).replace(",", "")
            try:
                amount = float(amount_str)
                if 100 <= amount <= 100000:
                    extracted["rent_amount"] = amount
                    break
            except ValueError:
                continue

    due_date_patterns = [
        r"(?:on\s+(?:the\s+)?|due\s+on\s+(?:the\s+)?|day\s+)(\d{1,2})(?:st|nd|rd|th)?",
        r"due\s+(?:date|day)[\s:]+(\d{1,2})",
    ]
    for pattern in due_date_patterns:
        due_match = re.search(pattern, user_message, re.IGNORECASE)
        if due_match:
            try:
                day = int(due_match.group(1))
                if 1 <= day <= 31:
                    extracted["due_date"] = day
                    break
            except ValueError:
                pass

    return extracted


def add_months(year: int, month: int, months_to_add: int) -> tuple[int, int]:
    total_months = (year * 12 + (month - 1)) + months_to_add
    return total_months // 12, total_months % 12 + 1


def get_month_max_day(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def safe_datetime(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, min(day, get_month_max_day(year, month)))


def calculate_next_due_date(now: datetime, due_day: int) -> datetime:
    current_due = safe_datetime(now.year, now.month, due_day)
    if current_due >= now:
        return current_due
    next_year, next_month = add_months(now.year, now.month, 1)
    return safe_datetime(next_year, next_month, due_day)


def sanitize_filename(filename: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", filename or "upload")
    return cleaned.strip("._") or "upload"


def save_maintenance_photo(uploaded_file, username: str) -> str:
    safe_user = sanitize_filename(username)
    safe_name = sanitize_filename(uploaded_file.name)
    user_dir = os.path.join(UPLOAD_ROOT, "maintenance", safe_user)
    os.makedirs(user_dir, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d%H%M%S%f")
    filename = f"{timestamp}_{safe_name}"
    abs_path = os.path.join(user_dir, filename)

    with open(abs_path, "wb") as f:
        f.write(uploaded_file.getbuffer())

    return os.path.relpath(abs_path, BASE_DIR)


def parse_budget(query: str):
    patterns = [
        r"(?:under|below|less than|max(?:imum)?|budget(?: of)?)(?:\s+\$?)?\s*(\d+(?:,\d{3})*(?:\.\d+)?)",
        r"\$(\d+(?:,\d{3})*(?:\.\d+)?)",
    ]
    for pattern in patterns:
        match = re.search(pattern, query, re.IGNORECASE)
        if match:
            return float(match.group(1).replace(",", ""))
    return None


def parse_room_type(query: str):
    query_lower = query.lower()
    room_type_map = {
        "private room": "Private room",
        "entire place": "Entire home/apt",
        "entire home": "Entire home/apt",
        "entire apartment": "Entire home/apt",
        "shared room": "Shared room",
    }
    for phrase, canonical in room_type_map.items():
        if phrase in query_lower:
            return canonical
    return None
