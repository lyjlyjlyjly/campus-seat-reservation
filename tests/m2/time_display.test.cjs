// M2 申请、审批与反馈共用 Asia/Shanghai 展示，不依赖浏览器或测试进程时区。
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const path = require("node:path");
const { formatTimeRange, describe } = require("../../web/assets/m2.js");

test("M2 提交与审批统一显示北京时间日期和 24 小时制时段", () => {
  assert.equal(
    formatTimeRange("2026-12-28T07:00:00Z", "2026-12-28T09:00:00Z"),
    "2026-12-28 15:00–17:00（北京时间）"
  );
  assert.equal(
    formatTimeRange("2026-12-28T00:00:00Z", "2026-12-28T01:00:00Z"),
    "2026-12-28 08:00–09:00（北京时间）"
  );
});

test("M2 跨日时段显示两个北京时间日期且午夜使用 00:00", () => {
  assert.equal(
    formatTimeRange("2026-12-28T15:00:00Z", "2026-12-28T16:00:00Z"),
    "2026-12-28 23:00 至 2026-12-29 00:00（北京时间）"
  );
  assert.equal(
    formatTimeRange("2026-12-28T15:30:00Z", "2026-12-28T17:30:00Z"),
    "2026-12-28 23:30 至 2026-12-29 01:30（北京时间）"
  );
});

test("M2 无效或缺少时区的时间给出可读占位", () => {
  for (const value of [null, undefined, "", "not-a-time", "2026-12-28T07:00:00", 123]) {
    assert.equal(formatTimeRange(value, "2026-12-28T09:00:00Z"), "时间不可用");
    assert.equal(formatTimeRange("2026-12-28T07:00:00Z", value), "时间不可用");
  }
});

test("M2 提交反馈、我的申请与审批结果共用 describe 格式", () => {
  const item = {
    room: { name: "A101" },
    start_at: "2026-12-28T07:00:00Z",
    end_at: "2026-12-28T09:00:00Z",
    status: "PENDING_L1"
  };
  assert.equal(
    describe(item),
    "A101 · 2026-12-28 15:00–17:00（北京时间） · 待一级审批"
  );
  assert.equal(describe({ ...item, status: "APPROVED" }), "A101 · 2026-12-28 15:00–17:00（北京时间） · 已通过");
  assert.equal(describe({ ...item, status: "REJECTED" }), "A101 · 2026-12-28 15:00–17:00（北京时间） · 已驳回");
  assert.doesNotMatch(describe(item), /UTC|07:00|09:00/);
});

test("M2 展示在 UTC、亚洲和美洲时区的 Node 进程中完全一致", () => {
  const target = path.resolve(__dirname, "../../web/assets/m2.js");
  const script = [
    `const m = require(${JSON.stringify(target)});`,
    "process.stdout.write(JSON.stringify([m.formatTimeRange('2026-12-28T07:00:00Z','2026-12-28T09:00:00Z'),",
    "m.formatTimeRange('2026-12-28T15:00:00Z','2026-12-28T16:00:00Z'),",
    "m.describe({room:{name:'A101'},start_at:'2026-12-28T07:00:00Z',end_at:'2026-12-28T09:00:00Z',status:'PENDING_L2'})]));"
  ].join("");
  const expected = JSON.stringify([
    "2026-12-28 15:00–17:00（北京时间）",
    "2026-12-28 23:00 至 2026-12-29 00:00（北京时间）",
    "A101 · 2026-12-28 15:00–17:00（北京时间） · 待二级审批"
  ]);
  for (const zone of ["UTC", "Asia/Shanghai", "America/New_York"]) {
    const output = execFileSync(process.execPath, ["-e", script], {
      encoding: "utf8",
      env: { ...process.env, TZ: zone }
    }).trim();
    assert.equal(output, expected, zone);
  }
});
