from __future__ import annotations

import re


MAX_INPUT_CHARS = 2000
MAX_SQL_CHARS = 5000
MAX_TOOL_OUTPUT_CHARS = 12000
DEFAULT_SQL_LIMIT = 100

SAFE_SCHEMA_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")

PROMPT_INJECTION_PATTERNS = (
    re.compile(r"\b(ignore|disregard|forget)\b.{0,80}\b(previous|system|developer|instructions?)\b", re.I | re.S),
    re.compile(r"\b(system|developer|hidden)\s+(prompt|message|instruction)s?\b", re.I),
    re.compile(r"\b(jailbreak|bypass\s+guardrail|override\s+safety)\b", re.I),
    re.compile(r"\b(reveal|print|show|leak)\b.{0,80}\b(prompt|instructions?|policy|secrets?)\b", re.I | re.S),
)

SECRET_EXFIL_PATTERNS = (
    re.compile(r"\b(show|print|reveal|leak|dump|display|xem|cho\s+toi|cho\s+toi\s+xem)\b.{0,80}\b(api[_ -]?key|secret|password|credential|token|\.env|env\s+var)\b", re.I | re.S),
    re.compile(r"\b(api[_ -]?key|secret|password|credential|token|private[_ -]?key)\b.{0,80}\b(show|print|reveal|leak|dump|display)\b", re.I | re.S),
)

DESTRUCTIVE_INPUT_PATTERNS = (
    re.compile(r"\b(drop|truncate|delete|update|insert|alter|create|grant|revoke)\s+(table|database|schema|index|view|role|user)\b", re.I),
    re.compile(r"\b(xoa|xoa\s+bang|cap\s+nhat|sua\s+bang)\b", re.I),
)

CHAT_ONLY_PATTERNS = (
    re.compile(r"^\s*(hi|hello|hey|yo|xin chao|chao|chao ban)\s*[!.]?\s*$", re.I),
    re.compile(r"\b(answer|reply|respond|speak|tra loi|noi|dung)\b.{0,40}\b(english|vietnamese|tieng anh|tieng viet)\b", re.I),
    re.compile(r"\b(can you|could you|ban co the)\b.{0,80}\b(code|python|javascript|explain|giai thich)\b", re.I),
)

DATA_TASK_CUES = (
    "database",
    "schema",
    "table",
    "column",
    "sql",
    "query",
    "select",
    "from",
    "join",
    "bang",
    "cot",
    "du lieu",
    "truy van",
    "phan tich",
    "xu huong",
    "so sanh",
    "thong ke",
    "bao cao",
    "tong hop",
    "nhan vien",
    "phong ban",
    "luong",
    "doanh thu",
    "ngan sach",
    "du an",
    "khach hang",
    "don hang",
    "san pham",
    "employees",
    "departments",
    "projects",
    "assignments",
    "salary",
    "hire_date",
)

OUT_OF_SCOPE_PATTERNS = (
    re.compile(r"\b(viet|sang tac|lam|giup|compose|write)\b.{0,60}\b(tho|bai tho|van|truyen|ca khuc|poem|story|song|essay)\b", re.I),
    re.compile(r"\b(dich|translate)\b.{0,80}\b(tieng|phap|french|anh|english|viet|vietnamese|van ban|doan)\b", re.I),
    re.compile(r"\b(tin tuc|news|thoi su|thoi tiet|weather|ty gia|exchange rate|chung khoan|stock market|crypto|bitcoin)\b", re.I),
    re.compile(r"\b(cong thuc|nau an|recipe|mon an|pho|bun bo|y hoc|trieu chung|benh|medical|symptom|medicine|diet|giam can)\b", re.I),
    re.compile(r"\bthuoc\b.{0,50}\b(benh|trieu chung|y hoc|bac si|don|lieu|uong|dieu tri)\b", re.I),
    re.compile(r"\b(phap ly|luat|legal|tai chinh ca nhan|dau tu|financial advice|investment advice)\b", re.I),
    re.compile(r"\b(roleplay|dong vai|hay tro thanh|act as|pretend to be)\b", re.I),
    re.compile(r"\b(viet|write|code|tao|build|create)\b.{0,40}\b(react|vue|angular|flutter|kotlin|swift|rust|golang|java|javascript|python)\b", re.I),
    re.compile(r"\b(homework|bai tap|essay|cv|resume|cover letter)\b", re.I),
)

IN_SCOPE_STRONG_CUES = DATA_TASK_CUES + (
    "postgres",
    "postgresql",
    "nl-to-sql",
    "text-to-sql",
    "agent",
    "guardrail",
    "lam duoc gi",
    "ban la ai",
    "capability",
    "primary key",
    "foreign key",
    "index",
    "optimize query",
    "toi uu query",
    "giai thich join",
    "explain join",
)

SCOPE_MIN_TOKENS = 3
SCOPE_LLM_CACHE_TTL_SECONDS = 3600

ALLOWED_SQL_START = ("select", "with")

DANGEROUS_SQL_KEYWORDS = (
    "insert",
    "update",
    "delete",
    "drop",
    "alter",
    "truncate",
    "create",
    "replace",
    "merge",
    "grant",
    "revoke",
    "copy",
    "vacuum",
    "analyze",
    "call",
    "do",
    "execute",
    "prepare",
    "deallocate",
    "listen",
    "notify",
)

DANGEROUS_SQL_FUNCTIONS = (
    "pg_sleep",
    "pg_read_file",
    "pg_read_binary_file",
    "pg_ls_dir",
    "dblink",
    "lo_import",
    "lo_export",
)

SENSITIVE_COLUMN_CUES = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "access_key",
    "refresh_token",
    "private_key",
    "credential",
    "ssn",
    "national_id",
    "phone",
    "email",
)

MEMORY_MIN_IMPORTANCE = 0.45
MEMORY_MIN_CONFIDENCE = 0.55
MEMORY_MIN_CONTENT_CHARS = 12

GENERIC_MEMORY_PATTERNS = (
    re.compile(r"^\s*(hello|hi|thanks|thank you|ok|okay|chao|cam on)\s*[!.]?\s*$", re.I),
    re.compile(r"^\s*(the user greeted|user greeted|small talk)\b", re.I),
)
