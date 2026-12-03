-- M1 SQL 草案，待共享 V1 和外键目标确认后纳入正式版本迁移。
CREATE TABLE reservation (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    seat_id INTEGER NOT NULL,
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
