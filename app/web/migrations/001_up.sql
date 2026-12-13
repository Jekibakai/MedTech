-- Only supplementary workflow state. The demo MIS itself is never copied.
CREATE TABLE workflow (
    clinic TEXT, branch TEXT, module TEXT, payload TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1, author TEXT, updated TEXT,
    PRIMARY KEY(clinic, branch, module)
);
CREATE TABLE operation (
    actor TEXT, role TEXT, clinic TEXT, branch TEXT, key TEXT, action TEXT,
    fingerprint TEXT NOT NULL, status INTEGER, result BLOB, created TEXT,
    PRIMARY KEY(actor, role, clinic, branch, key)
);
CREATE TABLE event (
    id TEXT PRIMARY KEY, clinic TEXT, branch TEXT, recipient TEXT, kind TEXT,
    object TEXT, version INTEGER, path TEXT, created TEXT, seen INTEGER DEFAULT 0,
    UNIQUE(clinic, branch, recipient, kind, object, version)
);
CREATE INDEX inbox ON event(clinic, branch, recipient, seen, created);
CREATE TABLE audit (
    id INTEGER PRIMARY KEY, actor TEXT, role TEXT, clinic TEXT, branch TEXT,
    action TEXT, created TEXT, status INTEGER
);
PRAGMA user_version=1;
