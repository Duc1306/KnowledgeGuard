"""Bảng của việc giao xử lý, thông báo và lịch làm việc. `Store` tạo chúng cùng các bảng khác của kho."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS alert_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_id TEXT NOT NULL, before TEXT, after TEXT NOT NULL, is_handled INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS alert_changes_waiting ON alert_changes (id) WHERE is_handled = 0;
CREATE INDEX IF NOT EXISTS alert_changes_by_alert ON alert_changes (alert_id);
CREATE TRIGGER IF NOT EXISTS alert_is_added AFTER INSERT ON alerts
BEGIN INSERT INTO alert_changes (alert_id, after) VALUES (NEW.alert_id, NEW.status); END;
CREATE TRIGGER IF NOT EXISTS alert_is_moved AFTER UPDATE OF status ON alerts WHEN OLD.status <> NEW.status
BEGIN INSERT INTO alert_changes (alert_id, before, after) VALUES (NEW.alert_id, OLD.status, NEW.status); END;
CREATE TABLE IF NOT EXISTS task_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_key TEXT UNIQUE, case_id TEXT NOT NULL REFERENCES cases (case_id), kind TEXT NOT NULL,
    alert_id TEXT, day TEXT, at TEXT, actor TEXT, recipient TEXT, recipient_name TEXT, reason TEXT
);
CREATE INDEX IF NOT EXISTS task_events_by_case ON task_events (case_id, id);
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dedupe_key TEXT NOT NULL UNIQUE, event_id INTEGER NOT NULL REFERENCES task_events (id),
    channel TEXT NOT NULL, username TEXT NOT NULL,
    status TEXT NOT NULL, problem TEXT, attempts INTEGER NOT NULL DEFAULT 0, next_try_at TEXT,
    created_at TEXT NOT NULL, sent_at TEXT, read_at TEXT
);
CREATE INDEX IF NOT EXISTS outbox_by_person ON outbox (username, channel, id);
CREATE TABLE IF NOT EXISTS work_calendar (day TEXT PRIMARY KEY, kind TEXT NOT NULL, note TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS work_calendar_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    days TEXT NOT NULL, kind TEXT, note TEXT NOT NULL, changed_by TEXT NOT NULL, changed_at TEXT NOT NULL
);
"""

# Nạp lại kho demo xóa các bảng này. Lịch làm việc được giữ, vì nó không thuộc tài liệu nào.
DEMO_TABLES = ("outbox", "task_events", "alert_changes")
