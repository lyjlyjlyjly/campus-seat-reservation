// 真实执行 m2.js 的申请页逻辑；DOM/fetch 是 UI 替身，后端契约由 pytest 覆盖。
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const script = fs.readFileSync(path.join(__dirname, "../../web/assets/m2.js"), "utf8");
const flush = () => new Promise(resolve => setImmediate(resolve));
async function waitFor(predicate, label = "condition", attempts = 300) {
  for (let index = 0; index < attempts; index += 1) {
    let value = false;
    try { value = predicate(); } catch { value = false; }
    if (value) return value;
    await flush();
  }
  throw new Error(`等待超时：${label}`);
}

class Element {
  constructor(tag = "") {
    this.tag = tag;
    this.children = [];
    this.listeners = {};
    this.dataset = {};
    this.style = {};
    this.hidden = false;
    this.disabled = false;
    this.checked = false;
    this.value = "";
    this.textContent = "";
    this.className = "";
    this._innerHTML = "";
  }
  set innerHTML(value) { if (!value) this.children = []; this._innerHTML = value; }
  get innerHTML() { return this._innerHTML; }
  append(...nodes) { this.children.push(...nodes); }
  appendChild(node) { this.children.push(node); }
  replaceChildren(...nodes) { this.children = [...nodes]; }
  addEventListener(name, handler) { (this.listeners[name] ||= []).push(handler); }
  setAttribute(name, value) { this[name] = value; }
  querySelector() { return null; }
}

function allText(node) {
  if (typeof node === "string") return node;
  if (!node || typeof node !== "object") return "";
  let text = node.textContent || "";
  for (const child of node.children || []) text += allText(child);
  return text;
}

function findButton(node, label) {
  if (!node || typeof node !== "object") return null;
  if (node.tag === "button" && node.textContent === label) return node;
  for (const child of node.children || []) {
    const found = findButton(child, label);
    if (found) return found;
  }
  return null;
}

const response = (status, body) => ({
  status, ok: status >= 200 && status < 300, json: async () => body,
});

function mountApply(options) {
  const elements = new Map();
  const get = id => {
    if (!elements.has(id)) elements.set(id, new Element(id));
    return elements.get(id);
  };
  const form = new Element("form");
  const duration = new Element("select");
  duration.value = "2";
  const submit = new Element("button");
  submit.type = "submit";
  submit.disabled = true;
  const table = new Element("tbody");
  const feedback = new Element("p");
  const roomSelect = new Element("select");
  const loginNotice = new Element("p");
  loginNotice.hidden = true;
  const permissionNotice = new Element("p");
  permissionNotice.hidden = true;
  form.elements = { hours: duration };
  form.values = {};
  form.reset = () => { form.resetCalls += 1; };
  form.resetCalls = 0;
  form.querySelector = selector => selector.includes('button[type="submit"]') ? submit : null;
  const document = {
    body: { dataset: { page: "apply" } },
    getElementById(id) {
      if (id === "apply-form") return form;
      if (id === "apply-feedback") return feedback;
      if (id === "room-select") return roomSelect;
      if (id === "apply-login-required") return loginNotice;
      if (id === "apply-permission-required") return permissionNotice;
      return get(id);
    },
    querySelector(selector) { return selector === "#mine-table tbody" ? table : null; },
    createElement(tag) { return new Element(tag); },
    addEventListener(name, handler) { if (name === "DOMContentLoaded") handler(); },
  };
  const calls = [];
  const gate = options.gate || {
    whenAuthorized: () => Promise.resolve(options.identity || null),
    refreshIdentity: () => { calls.push({ url: "refreshIdentity" }); return Promise.resolve(null); },
  };
  class FormData {
    constructor(formElement) { this.form = formElement; }
    get(name) { return this.form.values[name]; }
  }
  const window = {
    location: { origin: "http://test.local", search: "", assign() {} },
    confirm: () => true,
    SiteShell: gate,
  };
  const fetch = async (url, requestOptions = {}) => {
    calls.push({ url, options: requestOptions });
    return options.fetcher(url, requestOptions, calls);
  };
  vm.runInNewContext(script, { document, window, fetch, FormData, URL, Intl, Date });
  return { form, submit, table, feedback, roomSelect, loginNotice, permissionNotice, gate, calls };
}

const rooms = () => response(200, { items: [{ id: 1, name: "A101", capacity: 40 }] });
const policy = () => response(200, { max_booking_hours: 4 });
const mineItem = {
  id: 7, room: { name: "A101" }, start_at: "2030-01-02T07:00:00Z",
  end_at: "2030-01-02T09:00:00Z", purpose: "已存在申请", status: "PENDING_L1",
  decision_note: null, attendee_count: 20,
};

function fill(form) {
  Object.assign(form.values, {
    date: "2030-01-02", hour: "15", hours: "2", room: "1",
    purpose: "  ACM 集训讨论  ", attendees: "20",
  });
}

function submit(form) {
  for (const handler of form.listeners.submit || []) handler({ preventDefault() {} });
}

test("LOCAL-079 申请页在共享身份确认前不读取任何业务接口；无权限不重复请求", async () => {
  let resolveGate;
  const gate = { whenAuthorized: () => new Promise(resolve => { resolveGate = resolve; }) };
  const page = mountApply({ gate, fetcher: async url => { throw new Error(`unexpected ${url}`); } });
  await flush();
  await flush();
  assert.equal(page.calls.length, 0);
  resolveGate(null);
  await flush();
  await flush();
  assert.equal(page.calls.length, 0);
  assert.equal(page.submit.disabled, true); // 未确认身份时提交保持禁用，也没有加载任何业务数据。

  const teacher = { username: "teacher01", permissions: ["room:apply"] };
  const allowed = mountApply({
    identity: teacher,
    fetcher: async url => {
      if (url === "/m2/rooms") return rooms();
      if (url === "/m2/booking-policy") return policy();
      if (url === "/m2/applications") return response(200, { items: [], total: 0 });
      throw new Error(`unexpected ${url}`);
    },
  });
  await waitFor(() => allowed.submit.disabled === false, "apply page ready");
  assert.deepEqual(allowed.calls.map(call => call.url).sort(),
    ["/m2/applications", "/m2/booking-policy", "/m2/rooms"]);
});

test("LOCAL-079 撤权后原表单提交 403 显示中文提示、禁用提交、清空旧列表并刷新当前身份", async () => {
  let refreshCalls = 0;
  let refreshNotice = "";
  let postCalls = 0;
  const identity = { username: "teacher01", permissions: ["room:apply"] };
  const page = mountApply({
    identity,
    gate: {
      whenAuthorized: () => Promise.resolve(identity),
      refreshIdentity: notice => {
        refreshCalls += 1;
        refreshNotice = notice;
        return Promise.resolve({ ...identity, permissions: [] });
      },
    },
    fetcher: async (url, requestOptions) => {
      if (url === "/m2/rooms") return rooms();
      if (url === "/m2/booking-policy") return policy();
      if (url === "/m2/applications" && requestOptions.method !== "POST") {
        return response(200, { items: [mineItem], total: 1 });
      }
      if (url === "/m2/applications" && requestOptions.method === "POST") {
        postCalls += 1;
        assert.deepEqual(JSON.parse(requestOptions.body), {
          room_id: 1,
          start_at: "2030-01-02T07:00:00Z",
          end_at: "2030-01-02T09:00:00Z",
          purpose: "ACM 集训讨论",
          attendee_count: 20,
        });
        return response(403, { error: "forbidden", message: "缺少权限：room:apply" });
      }
      throw new Error(`unexpected ${requestOptions.method || "GET"} ${url}`);
    },
  });
  await waitFor(() => page.submit.disabled === false && page.table.children.length > 0, "page ready");
  assert.match(allText(page.table), /A101/);
  fill(page.form);
  submit(page.form);
  await waitFor(() => page.feedback.textContent.includes("提交被拒绝"), "permission rejected");

  assert.equal(postCalls, 1);
  assert.match(page.feedback.textContent, /没有教室申请权限|缺少权限：room:apply/);
  assert.equal(page.feedback.dataset.kind, "bad");
  assert.equal(page.submit.disabled, true);
  assert.equal(page.permissionNotice.hidden, false);
  assert.equal(page.loginNotice.hidden, true);
  assert.equal(page.table.children.length, 0);
  assert.equal(refreshCalls, 1);
  assert.match(refreshNotice, /提交被拒绝：缺少权限：room:apply/);
  submit(page.form);
  await flush();
  await flush();
  assert.equal(postCalls, 1);
});

test("LOCAL-079 申请成功反馈和我的申请列表统一显示北京时间", async () => {
  const created = { ...mineItem, id: 8, purpose: "北京时间展示" };
  let posted = false;
  const identity = { username: "teacher01", permissions: ["room:apply"] };
  const page = mountApply({
    identity,
    fetcher: async (url, requestOptions) => {
      if (url === "/m2/rooms") return rooms();
      if (url === "/m2/booking-policy") return policy();
      if (url === "/m2/applications" && requestOptions.method === "POST") {
        posted = true;
        return response(201, created);
      }
      if (url === "/m2/applications") return response(200, { items: posted ? [created] : [], total: posted ? 1 : 0 });
      throw new Error(`unexpected ${url}`);
    },
  });
  await waitFor(() => page.submit.disabled === false, "page ready");
  fill(page.form);
  submit(page.form);
  await waitFor(() => page.feedback.textContent.includes("已提交"), "submit success");
  assert.equal(page.feedback.textContent,
    "已提交，等待审批（A101 · 2030-01-02 15:00–17:00（北京时间） · 待一级审批）");
  await waitFor(() => allText(page.table).includes("2030-01-02 15:00–17:00（北京时间）"),
    "history time");
  assert.match(allText(page.table), /北京时间/);
  assert.doesNotMatch(allText(page.table), /UTC|\b07:00\b/);
  assert.equal(page.form.resetCalls, 1);
});

test("LOCAL-079 撤销申请被 403 拒绝时保留提示并刷新身份，不重复请求撤销", async () => {
  let refreshCalls = 0;
  let refreshNotice = "";
  let cancelCalls = 0;
  const identity = { username: "teacher01", permissions: ["room:apply"] };
  const page = mountApply({
    identity,
    gate: {
      whenAuthorized: () => Promise.resolve(identity),
      refreshIdentity: notice => { refreshCalls += 1; refreshNotice = notice; return Promise.resolve(identity); },
    },
    fetcher: async (url, requestOptions) => {
      if (url === "/m2/rooms") return rooms();
      if (url === "/m2/booking-policy") return policy();
      if (url === "/m2/applications" && requestOptions.method !== "POST") {
        return response(200, { items: [mineItem], total: 1 });
      }
      if (url === "/m2/applications/7/cancel" && requestOptions.method === "POST") {
        cancelCalls += 1;
        return response(403, { error: "forbidden", message: "当前账号没有撤销该申请的权限" });
      }
      throw new Error(`unexpected ${requestOptions.method || "GET"} ${url}`);
    },
  });
  await waitFor(() => page.submit.disabled === false && page.table.children.length > 0, "page ready");
  const cancel = findButton(page.table, "撤销申请");
  assert.ok(cancel);
  for (const handler of cancel.listeners.click || []) handler({});
  await waitFor(() => page.feedback.textContent.includes("当前账号没有撤销该申请的权限"), "cancel rejected");
  assert.equal(cancelCalls, 1);
  assert.equal(cancel.disabled, false);
  assert.equal(page.feedback.dataset.kind, "bad");
  assert.equal(refreshCalls, 1);
  assert.match(refreshNotice, /撤销申请被拒绝：当前账号没有撤销该申请的权限/);
  assert.match(allText(page.table), /A101/);
  await flush();
  await flush();
  assert.equal(cancelCalls, 1); // 被拒后不会自动重发写入请求。
});
