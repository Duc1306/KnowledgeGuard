"""Bảng của tác vụ nền, sổ chi phí LLM và bộ đọc thư mục. `Store` tạo chúng cùng các bảng khác của kho."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL UNIQUE, kind TEXT NOT NULL, doc_id TEXT, as_of TEXT NOT NULL, judge TEXT NOT NULL,
    status TEXT NOT NULL, stop_code TEXT, stop_reason TEXT,
    event_key TEXT UNIQUE,
    requested_by TEXT NOT NULL, account TEXT, role TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0, next_try_at TEXT,
    budget_from INTEGER NOT NULL,
    versions_key TEXT, inputs TEXT NOT NULL DEFAULT '[]',
    planned INTEGER, judged INTEGER NOT NULL DEFAULT 0, failed INTEGER NOT NULL DEFAULT 0,
    active_ms INTEGER NOT NULL DEFAULT 0, reported_usd REAL NOT NULL DEFAULT 0,
    result TEXT, trace_id TEXT, replaced_by TEXT, config TEXT,
    created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT
);
CREATE TABLE IF NOT EXISTS job_steps (
    job_id TEXT NOT NULL, key TEXT NOT NULL, pair TEXT NOT NULL, outcome TEXT NOT NULL,
    PRIMARY KEY (job_id, key)
);
CREATE TABLE IF NOT EXISTS llm_spend (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT NOT NULL, job_id TEXT, reserved_usd REAL NOT NULL, actual_usd REAL, called_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS llm_spend_by_day ON llm_spend (day);
CREATE INDEX IF NOT EXISTS llm_spend_by_job ON llm_spend (job_id);
CREATE TABLE IF NOT EXISTS outbound_stops (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stopped INTEGER NOT NULL, changed_by TEXT NOT NULL, note TEXT NOT NULL, changed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS source_status (
    source_id TEXT PRIMARY KEY, synced_at TEXT, checked_at TEXT, lost_since TEXT, problem TEXT,
    rejected TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS source_files (
    file_key TEXT PRIMARY KEY, source_id TEXT NOT NULL, external_id TEXT NOT NULL, path TEXT NOT NULL,
    revision TEXT NOT NULL, modified_at TEXT NOT NULL, checksum TEXT, imported_checksum TEXT, synced_at TEXT,
    changes INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL, problem TEXT, doc_id TEXT, version TEXT
);
CREATE TABLE IF NOT EXISTS source_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_key TEXT NOT NULL UNIQUE, file_key TEXT NOT NULL, kind TEXT NOT NULL, revision TEXT NOT NULL,
    detail TEXT, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, next_try_at TEXT,
    outcome TEXT, seen_at TEXT NOT NULL, handled_at TEXT
);
CREATE TABLE IF NOT EXISTS source_versions (
    file_key TEXT NOT NULL, doc_id TEXT NOT NULL, version TEXT NOT NULL,
    PRIMARY KEY (file_key, doc_id, version)
);
CREATE TABLE IF NOT EXISTS withdrawals (
    doc_id TEXT NOT NULL, version TEXT NOT NULL, PRIMARY KEY (doc_id, version)
);
CREATE TABLE IF NOT EXISTS withdrawal_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT NOT NULL, version TEXT NOT NULL, withdrawn INTEGER NOT NULL, reason TEXT NOT NULL,
    changed_at TEXT NOT NULL
);
"""

# Nạp lại kho demo xóa các bảng này. Sổ chi phí và lịch sử công tắc dừng được giữ, vì tiền đã trả thật.
DEMO_TABLES = (
    *("job_steps", "jobs", "withdrawals", "withdrawal_changes"),
    *("source_status", "source_files", "source_events", "source_versions"),
)
