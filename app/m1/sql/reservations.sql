-- M1 SQL 草案，依赖共享 V1 的 app_user。座位外键目标及正式迁移编号待确认。
CREATE TABLE reservation (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES app_user(id) ON DELETE RESTRICT,
    seat_id INTEGER NOT NULL CHECK (seat_id > 0),
    start_at TEXT NOT NULL,
    end_at TEXT NOT NULL CHECK (end_at > start_at),
    status TEXT NOT NULL DEFAULT 'BOOKED'
        CHECK (status IN ('BOOKED', 'CANCELLED', 'CHECKED_IN', 'NO_SHOW'))
);

CREATE INDEX reservation_seat_time ON reservation (seat_id, start_at, end_at);
CREATE INDEX reservation_owner ON reservation (user_id, start_at);

CREATE TABLE reservation_status_history (
    id INTEGER PRIMARY KEY,
    reservation_id INTEGER NOT NULL REFERENCES reservation(id),
    status TEXT NOT NULL CHECK (status IN ('BOOKED', 'CANCELLED', 'CHECKED_IN', 'NO_SHOW')),
    changed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE m1_room_opening_hours (
    room_id INTEGER NOT NULL REFERENCES room(id) ON DELETE RESTRICT,
    weekday INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    open_hour INTEGER NOT NULL CHECK (open_hour BETWEEN 0 AND 23),
    close_hour INTEGER NOT NULL CHECK (close_hour BETWEEN open_hour AND 24),
    PRIMARY KEY (room_id, weekday)
);

CREATE TABLE m1_maintenance_hold (
    order_id INTEGER PRIMARY KEY CHECK (order_id > 0),
    room_id INTEGER NOT NULL REFERENCES room(id) ON DELETE RESTRICT,
    held_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    released_at TEXT
);

CREATE INDEX m1_maintenance_hold_open ON m1_maintenance_hold (room_id)
    WHERE released_at IS NULL;

CREATE TABLE m1_room_block (
    id INTEGER PRIMARY KEY,
    room_id INTEGER NOT NULL REFERENCES room(id) ON DELETE RESTRICT,
    start_at TEXT NOT NULL,
    end_at TEXT NOT NULL CHECK (end_at > start_at),
    source_module TEXT NOT NULL DEFAULT 'M2' CHECK (source_module IN ('M2')),
    source_type TEXT NOT NULL DEFAULT 'ROOM_APPLICATION' CHECK (source_type IN ('ROOM_APPLICATION')),
    source_id INTEGER NOT NULL CHECK (source_id > 0),
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'RELEASED')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    released_at TEXT,
    UNIQUE (source_module, source_type, source_id)
);

CREATE INDEX m1_room_block_active ON m1_room_block (room_id, start_at, end_at)
    WHERE status = 'ACTIVE';
