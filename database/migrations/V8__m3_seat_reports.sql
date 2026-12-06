-- V8：M3 工单可选关联一个 D 座位；既有工单保持房间级报修。
ALTER TABLE repair_order
    ADD COLUMN seat_id INTEGER REFERENCES seat(id) ON DELETE RESTRICT;

CREATE INDEX repair_order_seat_id
    ON repair_order (seat_id)
    WHERE seat_id IS NOT NULL;
