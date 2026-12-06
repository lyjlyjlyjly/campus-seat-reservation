-- V12：建立 D-R05 通用管理操作审计事件表。
CREATE TABLE operation_audit_event (
    id INTEGER PRIMARY KEY,
    occurred_at TEXT NOT NULL,
    actor_user_id INTEGER NOT NULL CHECK (actor_user_id > 0),
    action_code TEXT NOT NULL CHECK (
        action_code IN (
            'auth.role.permissions_replaced',
            'auth.user.department_assigned',
            'm2.application.approved',
            'm2.application.rejected',
            'm1.opening_hours.set',
            'm1.opening_hours.cleared',
            'm3.work_order.assigned',
            'm3.work_order.reassigned'
        )
    ),
    object_type TEXT NOT NULL CHECK (length(trim(object_type)) > 0),
    object_id INTEGER NOT NULL CHECK (object_id > 0)
);

CREATE INDEX operation_audit_event_object
    ON operation_audit_event (object_type, object_id, id DESC);

CREATE TRIGGER operation_audit_event_no_update
BEFORE UPDATE ON operation_audit_event
BEGIN
    SELECT RAISE(ABORT, 'operation audit events are immutable');
END;

CREATE TRIGGER operation_audit_event_no_delete
BEFORE DELETE ON operation_audit_event
BEGIN
    SELECT RAISE(ABORT, 'operation audit events are immutable');
END;
