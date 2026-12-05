-- V6：正式安装 M1 整教室占用表及有效占用索引。
-- 来源引用保持不透明，不建立到 M2 room_application 的跨模块外键。
CREATE TABLE m1_room_block (
    id INTEGER PRIMARY KEY,
    room_id INTEGER NOT NULL REFERENCES room(id) ON DELETE RESTRICT,
    start_at TEXT NOT NULL,
    end_at TEXT NOT NULL CHECK (end_at > start_at),
    source_module TEXT NOT NULL DEFAULT 'M2'
        CHECK (source_module IN ('M2')),
    source_type TEXT NOT NULL DEFAULT 'ROOM_APPLICATION'
        CHECK (source_type IN ('ROOM_APPLICATION')),
    source_id INTEGER NOT NULL CHECK (source_id > 0),
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'RELEASED')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    released_at TEXT,
    UNIQUE (source_module, source_type, source_id)
);

CREATE INDEX m1_room_block_active ON m1_room_block (room_id, start_at, end_at)
    WHERE status = 'ACTIVE';
