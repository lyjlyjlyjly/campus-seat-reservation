// 执行真实运营页脚本，验证目录请求只在运营权限确认后发出。
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { runInNewContext } = require("node:vm");

const script = readFileSync("web/assets/m1/operations.js", "utf8");
const response = (status, body) => ({
  status, ok: status >= 200 && status < 300, json: async () => body,
});
const flush = () => new Promise(resolve => setImmediate(resolve));

async function loadPage(identity, gateIdentity = identity) {
  const buttons = Array.from({ length: 6 }, () => ({ disabled: false }));
  const fieldset = { hidden: false };
  const room = { options: [], add(option) { this.options.push(option); } };
  const form = {
    elements: { room },
    addEventListener() {},
    querySelectorAll() { return buttons; },
    querySelector(selector) { return selector === "fieldset" ? fieldset : null; },
  };
  const status = { textContent: "", append() {} };
  const result = { hidden: true, replaceChildren() {} };
  const calls = [];
  const document = {
    getElementById(id) {
      return { "operations-form": form, "operations-status": status,
        "operations-result": result }[id];
    },
    createElement() { return { textContent: "", append() {} }; },
  };
  const fetch = async url => {
    calls.push(url);
    if (url === "/m2/auth/me") return response(200, gateIdentity);
    if (url === "/d/spaces/rooms?include_inactive=false") return response(200, {
      items: [
        { id: 1, name: "A101", is_active: 1 },
        { id: 2, name: "A102", is_active: 1 },
        { id: 3, name: "B201", is_active: 1 },
      ],
    });
    throw new Error(`unexpected request ${url}`);
  };
  const gate = { whenAuthorized: () => Promise.resolve(gateIdentity) };

  runInNewContext(script, {
    document, fetch, Intl, Date, setInterval() {},
    window: { SiteShell: gate },
    Option: class { constructor(text, value) { this.text = text; this.value = value; } },
  });
  await flush();
  await flush();
  return { calls, room, buttons, status, fieldset };
}

test("M1-R02 运营权限可选全部启用教室，共用身份确认不重复请求 /m2/auth/me", async () => {
  const page = await loadPage({ permissions: ["m1:operate", "m1:manage_opening_hours"] });
  assert.deepEqual(page.calls, ["/d/spaces/rooms?include_inactive=false"]);
  assert.deepEqual(page.room.options.map(option => option.text), ["A101", "A102", "B201"]);
  assert.ok(page.buttons.every(button => !button.disabled));
  assert.equal(page.fieldset.hidden, false);
});

test("M1-R02 无运营权限不读取管理教室目录", async () => {
  const page = await loadPage({ permissions: ["repair:report"] });
  assert.deepEqual(page.calls, []);
  assert.deepEqual(page.room.options, []);
  assert.ok(page.buttons.every(button => button.disabled));
  assert.match(page.status.textContent, /没有自习室运营权限/);
});

test("M1-R02 开放时段操作单独检查 m1:manage_opening_hours", async () => {
  const onlyOperate = await loadPage({ permissions: ["m1:operate"] });
  assert.deepEqual(onlyOperate.calls, ["/d/spaces/rooms?include_inactive=false"]);
  assert.equal(onlyOperate.fieldset.hidden, true);

  const both = await loadPage({ permissions: ["m1:operate", "m1:manage_opening_hours"] });
  assert.equal(both.fieldset.hidden, false);
});

test("身份确认失败或未授权时不读取任何运营数据", async () => {
  const page = await loadPage({ permissions: ["m1:operate"] }, null);
  assert.deepEqual(page.calls, []);
  assert.ok(page.buttons.every(button => button.disabled));
  assert.deepEqual(page.room.options, []);
});
