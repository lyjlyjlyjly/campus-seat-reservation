-- V14：让 M1 无期限维修占用支持座位级位置并约束座位归属。
CREATE TABLE m1_maintenance_hold_v14 (
    order_id INTEGER PRIMARY KEY CHECK (order_id > 0),
    room_id INTEGER NOT NULL REFERENCES room(id) ON DELETE RESTRICT,
    seat_id INTEGER REFERENCES seat(id) ON DELETE RESTRICT,
    held_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    released_at TEXT
);

INSERT INTO m1_maintenance_hold_v14 (order_id, room_id, seat_id, held_at, released_at)
SELECT order_id, room_id, NULL, held_at, released_at
FROM m1_maintenance_hold;

DROP TABLE m1_maintenance_hold;
ALTER TABLE m1_maintenance_hold_v14 RENAME TO m1_maintenance_hold;

CREATE INDEX m1_maintenance_hold_open ON m1_maintenance_hold (room_id)
    WHERE released_at IS NULL AND seat_id IS NULL;
CREATE INDEX m1_maintenance_hold_open_seat ON m1_maintenance_hold (seat_id)
    WHERE released_at IS NULL AND seat_id IS NOT NULL;

CREATE TRIGGER m1_maintenance_hold_seat_matches_room_insert
BEFORE INSERT ON m1_maintenance_hold
WHEN NEW.seat_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM seat WHERE id = NEW.seat_id AND room_id = NEW.room_id
)
BEGIN
    SELECT RAISE(ABORT, 'm1_maintenance_hold seat must belong to its room');
END;

CREATE TRIGGER m1_maintenance_hold_seat_matches_room_update
BEFORE UPDATE OF room_id, seat_id ON m1_maintenance_hold
WHEN NEW.seat_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM seat WHERE id = NEW.seat_id AND room_id = NEW.room_id
)
BEGIN
    SELECT RAISE(ABORT, 'm1_maintenance_hold seat must belong to its room');
END;
