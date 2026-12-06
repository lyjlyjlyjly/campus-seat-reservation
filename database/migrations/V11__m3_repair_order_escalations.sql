-- V11：为派单与维修超时保留可追溯、按工单阶段唯一的升级事件。
CREATE TABLE repair_order_escalation (
    id INTEGER PRIMARY KEY,
    repair_order_id INTEGER NOT NULL
        REFERENCES repair_order(id) ON DELETE RESTRICT,
    stage TEXT NOT NULL CHECK (
        stage IN ('ASSIGNMENT_TIMEOUT', 'REPAIR_TIMEOUT')
    ),
    threshold_hours INTEGER NOT NULL CHECK (
        typeof(threshold_hours) = 'integer' AND threshold_hours >= 1
    ),
    stage_started_at TEXT NOT NULL,
    deadline_at TEXT NOT NULL,
    escalated_at TEXT NOT NULL,
    UNIQUE (repair_order_id, stage)
);

CREATE INDEX repair_order_escalation_recorded
    ON repair_order_escalation (escalated_at, id);
