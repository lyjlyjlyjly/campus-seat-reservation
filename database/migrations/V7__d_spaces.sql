-- V7：D-R03 楼宇、院系与座位主数据。保留 V1 room 主键及现有引用。
CREATE TABLE building (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE
        CHECK (length(code) BETWEEN 1 AND 32 AND code = trim(code)),
    name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 120 AND name = trim(name)),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

CREATE TABLE department (
    code TEXT PRIMARY KEY
        CHECK (length(code) BETWEEN 1 AND 32 AND code = trim(code)),
    name TEXT NOT NULL UNIQUE CHECK (length(name) BETWEEN 1 AND 120 AND name = trim(name)),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

ALTER TABLE room
    ADD COLUMN building_id INTEGER REFERENCES building(id) ON DELETE RESTRICT;

ALTER TABLE room
    ADD COLUMN room_type TEXT NOT NULL DEFAULT 'CLASSROOM'
        CHECK (length(room_type) BETWEEN 1 AND 40 AND room_type = trim(room_type));

ALTER TABLE room
    ADD COLUMN department_code TEXT REFERENCES department(code) ON DELETE RESTRICT;

CREATE INDEX room_building_active ON room (building_id, is_active);
CREATE INDEX room_department_active ON room (department_code, is_active);

CREATE TABLE seat (
    id INTEGER PRIMARY KEY,
    room_id INTEGER NOT NULL REFERENCES room(id) ON DELETE RESTRICT,
    label TEXT NOT NULL CHECK (length(label) BETWEEN 1 AND 40 AND label = trim(label)),
    location TEXT NOT NULL CHECK (length(location) BETWEEN 1 AND 120 AND location = trim(location)),
    has_power INTEGER NOT NULL DEFAULT 0 CHECK (has_power IN (0, 1)),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    UNIQUE (room_id, label)
);

CREATE INDEX seat_room_active_label ON seat (room_id, is_active, label, id);
