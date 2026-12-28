// 真实执行角色权限页脚本，验证共享身份确认与保存成功提示不会被“已加载”覆盖。
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const script = fs.readFileSync(path.join(__dirname, "../../../web/assets/d/auth/roles.js"), "utf8");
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
    this.hidden = false;
    this.disabled = false;
    this.checked = false;
    this.value = "";
    this.type = "";
    this.textContent = "";
  }
  append(...nodes) { this.children.push(...nodes); }
  appendChild(node) { this.children.push(node); }
  replaceChildren(...nodes) { this.children = [...nodes]; }
  addEventListener(name, handler) { (this.listeners[name] ||= []).push(handler); }
  querySelectorAll(selector) {
    if (selector !== 'input[type="checkbox"]') return [];
    const found = [];
    const walk = node => {
      for (const child of node.children || []) {
        if (child && typeof child === "object") {
          if (child.tag === "input" && child.type === "checkbox") found.push(child);
          walk(child);
        }
      }
    };
    walk(this);
    return found;
  }
}

function allText(node) {
  if (typeof node === "string") return node;
  if (!node || typeof node !== "object") return "";
  let text = node.textContent || "";
  for (const child of node.children || []) text += allText(child);
  return text;
}

const response = (status, body) => ({
  status, ok: status >= 200 && status < 300, json: async () => body,
});

const initialPayload = {
  items: [
    { code: "teacher", name: "教师", permission_codes: ["room:apply"] },
    { code: "admin", name: "管理员", permission_codes: ["room:apply", "repair:report"] },
  ],
  permissions: [
    { code: "room:apply", description: "提交整教室借用申请" },
    { code: "repair:report", description: "提交房间报修" },
  ],
};
const savedPayload = {
  items: [
    { code: "teacher", name: "教师", permission_codes: ["repair:report"] },
    { code: "admin", name: "管理员", permission_codes: ["room:apply", "repair:report"] },
  ],
  permissions: initialPayload.permissions,
};

test("LOCAL-079 角色权限页确认身份后才读取数据；保存成功提示不会被下一次已加载覆盖", async () => {
  const elements = new Map();
  const get = id => {
    if (!elements.has(id)) elements.set(id, new Element(id));
    return elements.get(id);
  };
  const select = get("role-select");
  const list = get("permission-list");
  const save = get("save-role-permissions");
  const feedback = get("role-permissions-feedback");
  const document = {
    getElementById: get,
    createElement: tag => new Element(tag),
    createTextNode: text => text,
  };
  let releaseGate;
  let payload = initialPayload;
  const calls = [];
  const gate = {
    whenAuthorized: () => new Promise(resolve => { releaseGate = resolve; }),
  };
  const window = { SiteShell: gate };
  const fetch = async (url, options = {}) => {
    calls.push({ url, options });
    if (url === "/m2/auth/roles" && (options.method || "GET") === "GET") return response(200, payload);
    if (url === "/m2/auth/roles/teacher/permissions" && options.method === "PUT") {
      assert.deepEqual(JSON.parse(options.body), { permission_codes: ["repair:report"] });
      payload = savedPayload;
      return response(200, savedPayload.items[0]);
    }
    throw new Error(`unexpected ${options.method || "GET"} ${url}`);
  };

  vm.runInNewContext(script, { document, window, fetch });
  await flush();
  await flush();
  assert.equal(calls.length, 0);
  assert.equal((select.listeners.change || []).length, 0); // 未确认身份时不绑定，也不请求。
  assert.equal((save.listeners.click || []).length, 0);

  releaseGate({ username: "admin01", permissions: ["room:apply", "repair:report"] });
  await waitFor(() => feedback.textContent === "角色权限已加载。", "role data loaded");
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "/m2/auth/roles");
  assert.equal(select.value, "teacher");
  const checkboxes = list.querySelectorAll('input[type="checkbox"]');
  const roomApply = checkboxes.find(box => box.value === "room:apply");
  const repairReport = checkboxes.find(box => box.value === "repair:report");
  assert.equal(roomApply.checked, true);
  assert.equal(repairReport.checked, false);
  assert.equal(save.disabled, false);
  assert.equal(feedback.textContent, "角色权限已加载。");

  roomApply.checked = false;
  repairReport.checked = true;
  for (const handler of save.listeners.click || []) handler({});
  await waitFor(() => feedback.textContent === "权限已保存，后续请求立即按新映射校验。"
    && calls.filter(call => call.url === "/m2/auth/roles").length === 2, "roles reloaded");
  await flush();
  assert.equal(calls[1].url, "/m2/auth/roles/teacher/permissions");
  assert.equal(calls[1].options.method, "PUT");
  assert.equal(feedback.textContent, "权限已保存，后续请求立即按新映射校验。");
  assert.equal(feedback.dataset.kind, "ok");
  assert.equal(save.disabled, false);
  assert.equal(select.value, "teacher");
  const refreshed = list.querySelectorAll('input[type="checkbox"]');
  assert.equal(refreshed.find(box => box.value === "repair:report").checked, true);
  assert.equal(refreshed.find(box => box.value === "room:apply").checked, false);
  assert.doesNotMatch(feedback.textContent, /已加载/);
});
