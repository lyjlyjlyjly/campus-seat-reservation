-- V13：允许 M1 占用记录追踪 M3 房间/座位维修，并约束座位归属。
CREATE TABLE m1_room_block_v13 (
    id INTEGER PRIMARY KEY,
    room_id INTEGER NOT NULL REFERENCES room(id) ON DELETE RESTRICT,
    seat_id INTEGER REFERENCES seat(id) ON DELETE RESTRICT,
    start_at TEXT NOT NULL,
    end_at TEXT NOT NULL CHECK (end_at > start_at),
    source_module TEXT NOT NULL CHECK (source_module IN ('M2', 'M3')),
    source_type TEXT NOT NULL CHECK (source_type IN ('ROOM_APPLICATION', 'REPAIR_ORDER')),
    source_id INTEGER NOT NULL CHECK (source_id > 0),
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'RELEASED')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    released_at TEXT,
    UNIQUE (source_module, source_type, source_id),
    CHECK (
        (source_module = 'M2' AND source_type = 'ROOM_APPLICATION' AND seat_id IS NULL)
        OR (source_module = 'M3' AND source_type = 'REPAIR_ORDER')
    )
);

INSERT INTO m1_room_block_v13 (
    id, room_id, seat_id, start_at, end_at, source_module, source_type,
    source_id, status, created_at, released_at
)
SELECT
    id, room_id, NULL, start_at, end_at, source_module, source_type,
    source_id, status, created_at, released_at
FROM m1_room_block;

DROP TABLE m1_room_block;
ALTER TABLE m1_room_block_v13 RENAME TO m1_room_block;

CREATE INDEX m1_room_block_active ON m1_room_block (room_id, start_at, end_at)
    WHERE status = 'ACTIVE';
CREATE INDEX m1_room_block_active_seat ON m1_room_block (seat_id, start_at, end_at)
    WHERE status = 'ACTIVE' AND seat_id IS NOT NULL;

CREATE TRIGGER m1_room_block_seat_matches_room_insert
BEFORE INSERT ON m1_room_block
WHEN NEW.seat_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM seat WHERE id = NEW.seat_id AND room_id = NEW.room_id
)
BEGIN
    SELECT RAISE(ABORT, 'm1_room_block seat must belong to its room');
END;

CREATE TRIGGER m1_room_block_seat_matches_room_update
BEFORE UPDATE OF room_id, seat_id ON m1_room_block
WHEN NEW.seat_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM seat WHERE id = NEW.seat_id AND room_id = NEW.room_id
)
BEGIN
    SELECT RAISE(ABORT, 'm1_room_block seat must belong to its room');
END;
