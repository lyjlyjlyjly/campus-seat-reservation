-- V4：工单增加完工提交状态；不改写 V1/V2/V3。
-- SQLite 无法就地修改 CHECK 约束，按官方建议重建表并原样迁移已有行。
CREATE TABLE repair_order_new (
    id INTEGER PRIMARY KEY,
    reporter_id INTEGER NOT NULL REFERENCES app_user(id) ON DELETE RESTRICT,
    room_id INTEGER NOT NULL REFERENCES room(id) ON DELETE RESTRICT,
    fault_type TEXT NOT NULL
        CHECK (fault_type IN ('ELECTRICAL', 'WATER', 'FURNITURE', 'OTHER')),
    description TEXT NOT NULL CHECK (
        typeof(description) = 'text'
        AND length(description) BETWEEN 1 AND 1000
        AND instr(description, char(0)) = 0
        AND description = trim(description, char(
            9, 10, 11, 12, 13, 28, 29, 30, 31, 32, 133, 160, 5760,
            8192, 8193, 8194, 8195, 8196, 8197, 8198, 8199, 8200,
            8201, 8202, 8232, 8233, 8239, 8287, 12288
        ))
    ),
    status TEXT NOT NULL DEFAULT 'REPORTED'
        CHECK (status IN ('REPORTED', 'ASSIGNED', 'IN_REPAIR', 'PENDING_ACCEPTANCE', 'DONE')),
    assigned_to INTEGER REFERENCES app_user(id) ON DELETE RESTRICT,
    assigned_by INTEGER REFERENCES app_user(id) ON DELETE RESTRICT,
    assigned_at TEXT,
    started_at TEXT,
    completed_at TEXT,
    accepted_at TEXT,
    rating INTEGER CHECK (rating IS NULL OR (typeof(rating) = 'integer' AND rating BETWEEN 1 AND 5)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (
        (status = 'REPORTED'
         AND assigned_to IS NULL AND assigned_by IS NULL AND assigned_at IS NULL
         AND started_at IS NULL AND completed_at IS NULL AND accepted_at IS NULL
         AND rating IS NULL)
     OR (status = 'ASSIGNED'
         AND assigned_to IS NOT NULL AND assigned_by IS NOT NULL AND assigned_at IS NOT NULL
         AND started_at IS NULL AND completed_at IS NULL AND accepted_at IS NULL
         AND rating IS NULL)
     OR (status = 'IN_REPAIR'
         AND assigned_to IS NOT NULL AND assigned_by IS NOT NULL AND assigned_at IS NOT NULL
         AND started_at IS NOT NULL AND completed_at IS NULL AND accepted_at IS NULL
         AND rating IS NULL)
     OR (status = 'PENDING_ACCEPTANCE'
         AND assigned_to IS NOT NULL AND assigned_by IS NOT NULL AND assigned_at IS NOT NULL
         AND started_at IS NOT NULL AND completed_at IS NOT NULL
         AND accepted_at IS NULL AND rating IS NULL)
     OR (status = 'DONE'
         AND assigned_to IS NOT NULL AND assigned_by IS NOT NULL AND assigned_at IS NOT NULL
         AND started_at IS NOT NULL AND completed_at IS NOT NULL AND accepted_at IS NOT NULL
         AND (rating IS NULL OR (typeof(rating) = 'integer' AND rating BETWEEN 1 AND 5)))
    )
);

INSERT INTO repair_order_new (
    id, reporter_id, room_id, fault_type, description, status,
    assigned_to, assigned_by, assigned_at, started_at, created_at, updated_at
)
SELECT id, reporter_id, room_id, fault_type, description, status,
       assigned_to, assigned_by, assigned_at, started_at, created_at, updated_at
FROM repair_order;

DROP TABLE repair_order;
ALTER TABLE repair_order_new RENAME TO repair_order;

CREATE INDEX repair_order_reporter_created ON repair_order (reporter_id, created_at, id);
CREATE INDEX repair_order_assignee_status ON repair_order (assigned_to, status, id);
CREATE INDEX repair_order_status_created ON repair_order (status, created_at, id);
