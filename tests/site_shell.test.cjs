// 共享登录外壳：真实执行 site-shell.js，DOM/fetch 为最小替身。
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const rules = require("../web/assets/site-shell.js");
const shellSource = fs.readFileSync(path.join(__dirname, "../web/assets/site-shell.js"), "utf8");
const shellCss = fs.readFileSync(path.join(__dirname, "../web/assets/site-shell.css"), "utf8");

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

class FakeElement {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.attributes = {};
    this.listeners = {};
    this.dataset = {};
    this.textContent = "";
    this.className = "";
    this.hidden = false;
    this.disabled = false;
    this.type = "";
    this.href = "";
  }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
    if (name === "class") this.className = String(value);
    if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
      this.dataset[key] = String(value);
    }
  }
  getAttribute(name) {
    return Object.prototype.hasOwnProperty.call(this.attributes, name) ? this.attributes[name] : null;
  }
  hasAttribute(name) { return Object.prototype.hasOwnProperty.call(this.attributes, name); }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = [...nodes]; }
  addEventListener(name, handler) { (this.listeners[name] ||= []).push(handler); }
}

class FakeDocument {
  constructor() {
    this.documentElement = new FakeElement("html");
    this.body = new FakeElement("body");
    this.documentElement.append(this.body);
    this.visibilityState = "visible";
    this.referrer = "";
    this.listeners = {};
  }
  createElement(tag) { return new FakeElement(tag); }
  addEventListener(name, handler) { (this.listeners[name] ||= []).push(handler); }
  *walk(node = this.documentElement) {
    yield node;
    for (const child of node.children || []) {
      if (child && typeof child === "object") yield* this.walk(child);
    }
  }
  matches(node, selector) {
    if (selector === "main") return node.tag === "main";
    const attr = selector.match(/^\[([^\]]+)\]$/);
    if (attr) return node.hasAttribute(attr[1]);
    if (selector.startsWith("#")) return node.getAttribute("id") === selector.slice(1);
    return false;
  }
  querySelector(selector) {
    for (const node of this.walk()) if (this.matches(node, selector)) return node;
    return null;
  }
  querySelectorAll(selector) {
    return [...this.walk()].filter(node => this.matches(node, selector));
  }
  getElementById(id) {
    for (const node of this.walk()) if (node.getAttribute("id") === id) return node;
    return null;
  }
}

function allText(node) {
  if (typeof node === "string") return node;
  if (!node || typeof node !== "object") return "";
  let text = node.textContent || "";
  for (const child of node.children || []) text += allText(child);
  return text;
}

function descendants(node) {
  const output = [];
  for (const child of node.children || []) {
    if (child && typeof child === "object") {
      output.push(child, ...descendants(child));
    }
  }
  return output;
}

function findButton(root, text) {
  return descendants(root).find(node => node.tag === "button" && allText(node) === text);
}

function findLink(root, text) {
  return descendants(root).find(node => node.tag === "a" && allText(node) === text);
}

function links(root) {
  return descendants(root).filter(node => node.tag === "a");
}

const json = (status, body) => ({
  status,
  ok: status >= 200 && status < 300,
  json: async () => body,
});
const ok = body => json(200, body);
const anonymous = () => json(401, { error: "unauthenticated", message: "请先登录" });

function createEnvironment(options = {}) {
  const pathname = options.pathname || "/m2/apply";
  const search = options.search || "";
  const doc = new FakeDocument();
  doc.referrer = options.referrer || "";
  doc.documentElement.dataset.siteAuth = pathname === "/m2/login" ? "public" : "pending";
  const main = new FakeElement("main");
  doc.body.append(main);
  const mount = new FakeElement("div");
  mount.setAttribute("data-site-shell", "");
  main.append(mount);
  const privateNode = new FakeElement("section");
  privateNode.textContent = "个人业务数据";
  main.append(privateNode);
  let gate = null;
  if (pathname !== "/m2/login") {
    gate = new FakeElement("div");
    gate.setAttribute("data-auth-gate", "");
    gate.textContent = "正在确认登录状态…";
    doc.body.append(gate);
  }
  const calls = [];
  const replaced = [];
  const assigned = [];
  let reloaded = 0;
  const windowListeners = {};
  const win = {
    location: {
      pathname,
      search,
      origin: "http://test.local",
      replace(target) { replaced.push(target); },
      assign(target) { assigned.push(target); },
      reload() { reloaded += 1; },
    },
    addEventListener(name, handler) { (windowListeners[name] ||= []).push(handler); },
  };
  const me = { handler: options.me || (() => ok(options.identity)) };
  const logoutHandler = { handler: options.logout || (() => ok({ status: "logged_out" })) };
  const fetcher = async (url, requestOptions = {}) => {
    calls.push({ url, options: requestOptions });
    if (url === "/m2/auth/me") return me.handler(calls.length);
    if (url === "/m2/auth/logout") return logoutHandler.handler(calls.length);
    throw new Error(`unexpected request ${url}`);
  };
  doc.documentElement.parentNode = null;
  const shell = rules.createSiteShell(doc, win, fetcher);
  const dispatch = (name, event = {}) => {
    for (const handler of windowListeners[name] || []) handler({ type: name, ...event });
  };
  const dispatchDocument = (name, event = {}) => {
    for (const handler of doc.listeners[name] || []) handler({ type: name, ...event });
  };
  return {
    doc, main, mount, gate, win, shell, calls, replaced, assigned,
    get reloaded() { return reloaded; },
    me, logout: logoutHandler, dispatch, dispatchDocument,
  };
}

const teacher = {
  username: "teacher01", display_name: "王老师", roles: ["teacher"],
  permissions: ["room:apply", "repair:report", "repair:read_own"],
};
const student = {
  username: "student01", display_name: "李同学", roles: ["student"],
  permissions: ["repair:report", "repair:read_own"],
};
const repairer = {
  username: "maint01", display_name: "维修师傅", roles: ["repairer"],
  permissions: ["repair:report", "repair:read_own", "repair:read_assigned", "repair:start"],
};
const admin = {
  username: "admin01", display_name: "管理员", roles: ["admin"],
  permissions: ["room:approve", "room:apply", "m1:operate", "m1:manage_opening_hours",
    "repair:report", "repair:read_own", "repair:assign"],
};

test("LOCAL-079 页面权限矩阵使用实际权限码，不写死账号类型", () => {
  assert.equal(rules.canAccess(rules.pageRuleFor("/m2/apply"), teacher), true);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m2/apply"), student), false);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m2/apply"), { username: "x", roles: ["teacher"], permissions: [] }), false);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m2/approve"), teacher), false);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m2/approve"), admin), true);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m1/operations"), admin), true);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m1/operations"), teacher), false);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m1/repair"), teacher), true);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m3/assigned"), repairer), true);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m3/assigned"), admin), false);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m3/assigned"), teacher), false);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m3/dispatch"), admin), true);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m3/escalations"), admin), true);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m3/escalations"), repairer), false);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m3/my-orders"), student), true);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m3/report"), student), true);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m3/dispatch"), repairer), false);
  for (const pathname of ["/m2/auth/roles/page", "/m2/audit", "/d/spaces/admin"]) {
    assert.equal(rules.canAccess(rules.pageRuleFor(pathname), admin), true, pathname);
    assert.equal(rules.canAccess(rules.pageRuleFor(pathname), teacher), false, pathname);
  }
  assert.equal(rules.canAccess(rules.pageRuleFor("/m3/orders/41"), student), true);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m3/orders/41"), repairer), true);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m3/orders/41"), admin), true);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m3/orders/41"), { username: "x", roles: [], permissions: [] }), false);
  assert.equal(rules.canAccess(rules.pageRuleFor("/m3/orders/not-a-number"), admin), false);
  assert.equal(rules.pageRuleFor("/m2/login"), null);
});

test("LOCAL-079 共用导航按 API 权限展示，管理员入口不按写死账号展示", () => {
  const labels = identity => rules.NAV_LINKS.filter(item => rules.allowedLink(item, identity))
    .map(item => item.label);
  assert.deepEqual(labels(teacher), ["首页", "预约座位", "教室申请", "设施报修", "我的工单"]);
  assert.ok(labels(admin).includes("空间管理"));
  assert.ok(labels(admin).includes("角色权限"));
  assert.ok(labels(admin).includes("操作审计"));
  assert.ok(labels(admin).includes("管理派单"));
  assert.equal(labels(student).includes("教室申请"), false);
  assert.equal(labels(student).includes("审批台"), false);
  assert.equal(labels(student).includes("我受理的工单"), false);
  assert.equal(labels(repairer).includes("我受理的工单"), true);
  assert.equal(labels(repairer).includes("管理派单"), false);
  assert.ok(shellSource.includes('"/m2/audit"'));
  assert.ok(shellSource.includes('role: "admin"'));
});

test("LOCAL-079 身份确认前只显示正在确认登录状态，成功后只请求一次 /me 并展示授权入口", async () => {
  const env = createEnvironment({ pathname: "/m2/apply", identity: teacher });
  const restricted = env.doc.createElement("li");
  restricted.setAttribute("data-requires-permission", "room:apply");
  restricted.hidden = true;
  const denied = env.doc.createElement("li");
  denied.setAttribute("data-requires-permission", "room:approve");
  denied.hidden = true;
  env.main.append(restricted, denied);

  assert.equal(env.shell.state(), "pending");
  assert.equal(env.doc.documentElement.dataset.siteAuth, "pending");
  assert.equal(env.gate.hidden, false);
  assert.match(allText(env.gate), /正在确认登录状态/);
  assert.equal(env.mount.children.length, 0);
  await waitFor(() => env.shell.state() === "authenticated", "authenticated");

  assert.deepEqual(await env.shell.whenAuthorized(), teacher);
  assert.equal(env.doc.documentElement.dataset.siteAuth, "ready");
  assert.equal(env.gate.hidden, true);
  assert.equal(env.calls.length, 1);
  assert.equal(env.calls[0].url, "/m2/auth/me");
  assert.deepEqual(env.calls[0].options, { credentials: "same-origin", cache: "no-store" });
  assert.equal(env.replaced.length, 0);
  assert.equal(restricted.hidden, false);
  assert.equal(denied.hidden, true);
  assert.match(allText(env.mount), /王老师/);
  const labels = links(env.mount).map(allText);
  assert.ok(labels.includes("首页"));
  assert.ok(labels.includes("教室申请"));
  assert.ok(labels.includes("设施报修"));
  assert.equal(labels.includes("审批台"), false);
  assert.equal(labels.includes("角色权限"), false);
  assert.equal(labels.includes("空间管理"), false);
  assert.ok(links(env.mount).find(node => allText(node) === "切换账号").href
    .startsWith("/m2/login?next="));
  assert.ok(findButton(env.mount, "退出"));
  assert.ok(shellCss.includes('html[data-site-auth="pending"] body > :not([data-auth-gate])'));
  assert.ok(env.main.children.includes(restricted));
});

test("LOCAL-079 未登录访问业务页转到登录页并保留站内目标", async () => {
  const env = createEnvironment({ pathname: "/m2/apply", search: "", me: () => anonymous() });
  await waitFor(() => env.replaced.length === 1, "login redirect");
  assert.equal(env.replaced[0], "/m2/login?next=%2Fm2%2Fapply");
  assert.equal(env.doc.documentElement.dataset.siteAuth, "pending");
  assert.match(allText(env.gate), /未登录.*登录/);
  assert.equal(await env.shell.whenAuthorized(), null);
  assert.equal(env.calls.length, 1);
});

test("LOCAL-079 未登录保留工单来源和房间参数，并拒绝不可确认的目标", async () => {
  const withQuery = createEnvironment({ pathname: "/m1/repair", search: "?room_id=10", me: () => anonymous() });
  await waitFor(() => withQuery.replaced.length === 1, "repair redirect");
  assert.equal(withQuery.replaced[0], "/m2/login?next=%2Fm1%2Frepair%3Froom_id%3D10");

  const detail = createEnvironment({ pathname: "/m3/orders/41", search: "?from=dispatch", me: () => anonymous() });
  await waitFor(() => detail.replaced.length === 1, "detail redirect");
  assert.equal(detail.replaced[0], "/m2/login?next=%2Fm3%2Forders%2F41%3Ffrom%3Ddispatch");

  for (const raw of [
    "https://evil.example/m2/apply", "//evil.example/m2/apply", "/\\evil.example/m2/apply",
    "/m2/login", "/m2/auth/me", "/m3/work-orders", "/unknown",
    "/m2/apply?unexpected=1", "/m1/repair?room_id=abc", "/m3/orders/41?from=evil",
    "/m3/orders/0", "/m2/apply#fragment",
  ]) {
    assert.equal(rules.safeNext(raw, admin, "http://test.local"), null, raw);
  }
  assert.equal(rules.safeNext("/m3/orders/41?from=dispatch", admin, "http://test.local"),
    "/m3/orders/41?from=dispatch");
  assert.equal(rules.safeNext("/m1/repair?room_id=10", admin, "http://test.local"),
    "/m1/repair?room_id=10");
  assert.equal(rules.safeNext("/", admin, "http://test.local"), "/");
  assert.equal(rules.safeNext("/m2/approve", teacher, "http://test.local"), null);
});

test("LOCAL-079 已登录无权时显示友好提示与返回首页/切换账号，不循环回登录", async () => {
  const env = createEnvironment({ pathname: "/m2/approve", identity: student });
  await waitFor(() => env.shell.state() === "forbidden", "forbidden");
  assert.equal(env.doc.documentElement.dataset.siteAuth, "forbidden");
  assert.equal(env.gate.hidden, false);
  const text = allText(env.gate);
  assert.match(text, /没有访问此页面的权限/);
  assert.match(text, /room:approve/);
  assert.equal(findLink(env.gate, "返回首页").href, "/");
  assert.equal(findLink(env.gate, "切换账号").href, "/m2/login?next=%2Fm2%2Fapprove");
  assert.equal(env.replaced.length, 0);
  assert.equal(await env.shell.whenAuthorized(), null);
  assert.equal(env.calls.length, 1);
});

test("LOCAL-079 身份查询网络错误或 5xx 显示重试而不是冒充登出，重试成功后可进入", async () => {
  for (const failure of ["network", "500"]) {
    let attempts = 0;
    const env = createEnvironment({
      pathname: "/m2/apply",
      me: () => {
        attempts += 1;
        if (attempts === 1) {
          return failure === "network" ? Promise.reject(new Error("offline")) : json(503, {});
        }
        return ok(teacher);
      },
    });
    await waitFor(() => env.shell.state() === "error", "auth error");
    assert.equal(env.doc.documentElement.dataset.siteAuth, "error");
    assert.equal(env.gate.hidden, false);
    assert.match(allText(env.gate), /无法确认登录状态/);
    assert.doesNotMatch(allText(env.gate), /未登录/);
    assert.equal(env.replaced.length, 0);
    let resolved = false;
    env.shell.whenAuthorized().then(() => { resolved = true; });
    await flush();
    assert.equal(resolved, false);
    const retry = findButton(env.gate, "重新确认登录状态");
    assert.ok(retry);
    for (const handler of retry.listeners.click || []) handler({ type: "click" });
    await waitFor(() => env.shell.state() === "authenticated", "retry success");
    assert.equal(attempts, 2);
    assert.deepEqual(await env.shell.whenAuthorized(), teacher);
    assert.equal(env.doc.documentElement.dataset.siteAuth, "ready");
    assert.equal(env.gate.hidden, true);
  }
});

test("LOCAL-079 登录页可直达；已登录可切换账号且不展示业务入口", async () => {
  const anonymousEnv = createEnvironment({ pathname: "/m2/login", me: () => anonymous() });
  await waitFor(() => anonymousEnv.shell.state() === "anonymous", "login anonymous");
  assert.equal(anonymousEnv.replaced.length, 0);
  assert.equal(anonymousEnv.doc.documentElement.dataset.siteAuth, "public");
  assert.match(allText(anonymousEnv.mount), /未登录/);
  assert.equal(anonymousEnv.gate, null);
  assert.equal(await anonymousEnv.shell.whenAuthorized(), null);
  assert.equal(links(anonymousEnv.mount).some(node => /m2\/apply|m3\/|m1\//.test(node.href)), false);

  const loggedIn = createEnvironment({ pathname: "/m2/login", identity: teacher });
  await waitFor(() => loggedIn.shell.state() === "authenticated", "login authenticated");
  assert.equal(loggedIn.replaced.length, 0);
  assert.equal(loggedIn.doc.documentElement.dataset.siteAuth, "public");
  const text = allText(loggedIn.mount);
  assert.match(text, /当前已登录：王老师/);
  assert.match(text, /切换账号/);
  assert.ok(findLink(loggedIn.mount, "返回首页"));
  assert.ok(findButton(loggedIn.mount, "退出当前账号"));
  assert.equal(links(loggedIn.mount).some(node => node.href === "/m2/apply" || node.href === "/m3/report"), false);
});

test("LOCAL-079 退出成功后清空页面个人数据并回登录页；退出失败保留页面可重试", async () => {
  const env = createEnvironment({ pathname: "/m1/booking", identity: student });
  await waitFor(() => env.shell.state() === "authenticated", "authenticated");
  let logoutResponse = json(500, { message: "暂时失败" });
  env.logout.handler = () => logoutResponse;
  for (const handler of findButton(env.mount, "退出").listeners.click || []) handler({ type: "click" });
  await waitFor(() => allText(env.mount).includes("退出失败，请重试"), "logout failure");
  assert.equal(env.replaced.length, 0);
  assert.equal(env.doc.documentElement.dataset.siteAuth, "ready");
  assert.ok(findButton(env.mount, "退出"));

  logoutResponse = ok({ status: "logged_out" });
  for (const handler of findButton(env.mount, "退出").listeners.click || []) handler({ type: "click" });
  await waitFor(() => env.replaced.length === 1, "logout redirect");
  assert.equal(env.replaced[0], "/m2/login");
  assert.equal(env.calls.filter(call => call.url === "/m2/auth/logout").length, 2);
  assert.equal(env.calls.at(-1).options.method, "POST");
  assert.equal(env.calls.at(-1).options.credentials, "same-origin");
  assert.equal(env.doc.documentElement.dataset.siteAuth, "pending");
  assert.equal(env.mount.children.length, 0);
  assert.equal(env.main.children.includes(findButton(env.main, "取消预约")), false);
  assert.equal(env.main.children.length, 1);
  assert.match(allText(env.gate), /已退出登录/);
  assert.equal(allText(env.main).includes("个人业务数据"), false);
});

test("LOCAL-079 后退恢复或回到前台时重新确认身份；会话失效回登录页", async () => {
  const page = createEnvironment({ pathname: "/m2/apply", identity: teacher });
  await waitFor(() => page.shell.state() === "authenticated", "authenticated");
  page.me.handler = () => anonymous();
  page.dispatch("pageshow", { persisted: true });
  await waitFor(() => page.replaced.length === 1, "expired redirect");
  assert.equal(page.replaced[0], "/m2/login?next=%2Fm2%2Fapply");
  assert.equal(page.doc.documentElement.dataset.siteAuth, "pending");
  assert.equal(allText(page.main).includes("个人业务数据"), false);
  assert.equal(page.main.children.length, 1);

  const visible = createEnvironment({ pathname: "/m2/apply", identity: teacher });
  await waitFor(() => visible.shell.state() === "authenticated", "visible authenticated");
  visible.me.handler = () => anonymous();
  visible.doc.visibilityState = "visible";
  visible.dispatchDocument("visibilitychange");
  await waitFor(() => visible.replaced.length === 1, "visibility expired redirect");
  assert.equal(visible.replaced[0], "/m2/login?next=%2Fm2%2Fapply");
});

test("LOCAL-079 切换账号后不继续展示上一账号内容，重新加载页面", async () => {
  const env = createEnvironment({ pathname: "/m3/assigned", identity: repairer });
  await waitFor(() => env.shell.state() === "authenticated", "authenticated");
  assert.match(allText(env.mount), /维修师傅/);
  env.me.handler = () => ok(student);
  env.dispatch("pageshow", { persisted: true });
  await waitFor(() => env.reloaded === 1, "reload after identity change");
  assert.equal(env.doc.documentElement.dataset.siteAuth, "pending");
  assert.equal(allText(env.main).includes("个人业务数据"), false);
  assert.equal(env.replaced.length, 0);
});

test("LOCAL-079 动态权限：refreshIdentity 发现当前页失权时隐藏旧内容，恢复后重新加载", async () => {
  const env = createEnvironment({ pathname: "/m2/apply", identity: teacher });
  await waitFor(() => env.shell.state() === "authenticated", "authenticated");
  assert.equal(env.shell.can("room:apply"), true);
  assert.ok(links(env.mount).some(node => node.href === "/m2/apply"));
  const submit = env.doc.createElement("button");
  submit.textContent = "提交申请";
  env.main.append(submit);
  const revoked = { ...teacher, permissions: teacher.permissions.filter(code => code !== "room:apply") };
  env.me.handler = () => ok(revoked);
  const refreshed = await env.shell.refreshIdentity("提交被拒绝：没有教室申请权限。");
  assert.deepEqual(refreshed, revoked);
  assert.equal(env.shell.can("room:apply"), false);
  assert.equal(env.shell.state(), "forbidden");
  assert.equal(env.doc.documentElement.dataset.siteAuth, "forbidden");
  assert.equal(env.gate.hidden, false);
  assert.match(allText(env.gate), /权限已变化/);
  assert.match(allText(env.gate), /room:apply/);
  assert.match(allText(env.gate), /提交被拒绝：没有教室申请权限/);
  assert.equal(findLink(env.gate, "返回首页").href, "/");
  assert.equal(findLink(env.gate, "切换账号").href, "/m2/login?next=%2Fm2%2Fapply");
  assert.equal(env.main.children.includes(submit), false);
  assert.equal(allText(env.main).includes("个人业务数据"), false);
  assert.equal(env.mount.children.length, 0);
  assert.equal(env.replaced.length, 0);
  assert.equal(env.reloaded, 0);

  const restored = createEnvironment({ pathname: "/m2/apply", identity: revoked });
  await waitFor(() => restored.shell.state() === "forbidden", "revoked direct access");
  assert.match(allText(restored.gate), /没有访问此页面的权限/);
  assert.match(allText(restored.gate), /room:apply/);

  env.dispatchDocument("visibilitychange");
  await flush();
  assert.equal(env.shell.state(), "forbidden");
  assert.equal(env.reloaded, 0);
  env.me.handler = () => ok(teacher);
  const again = await env.shell.refreshIdentity();
  assert.deepEqual(again, teacher);
  assert.equal(env.shell.can("room:apply"), true);
  assert.equal(env.reloaded, 1);
  assert.equal(env.doc.documentElement.dataset.siteAuth, "pending");
});

test("LOCAL-079 回到前台复核发现同一账号失去当前页权限时清除内容和按钮", async () => {
  const env = createEnvironment({ pathname: "/m2/apply", identity: teacher });
  await waitFor(() => env.shell.state() === "authenticated", "authenticated");
  const submit = env.doc.createElement("button");
  submit.textContent = "提交申请";
  env.main.append(submit);
  const revoked = { ...teacher, permissions: teacher.permissions.filter(code => code !== "room:apply") };
  env.me.handler = () => ok(revoked);
  env.dispatchDocument("visibilitychange");
  await waitFor(() => env.shell.state() === "forbidden", "permission revalidation");
  assert.equal(env.doc.documentElement.dataset.siteAuth, "forbidden");
  assert.match(allText(env.gate), /权限已变化/);
  assert.equal(env.main.children.includes(submit), false);
  assert.equal(allText(env.main).includes("个人业务数据"), false);
  assert.equal(env.mount.children.length, 0);
  assert.equal(env.replaced.length, 0);
  assert.equal(env.reloaded, 0);

  env.me.handler = () => ok(teacher);
  env.dispatchDocument("visibilitychange");
  await waitFor(() => env.reloaded === 1, "reload after permission restored");
  assert.equal(env.shell.state(), "forbidden");
  assert.equal(env.doc.documentElement.dataset.siteAuth, "pending");
});

test("LOCAL-079 复核后仍保留当前页权限时保留页面与拒绝提示，不误隐藏整页", async () => {
  const env = createEnvironment({ pathname: "/m2/apply", identity: teacher });
  await waitFor(() => env.shell.state() === "authenticated", "authenticated");
  const limited = { ...teacher, permissions: ["room:apply"] };
  env.me.handler = () => ok(limited);
  const refreshed = await env.shell.refreshIdentity();
  assert.deepEqual(refreshed, limited);
  assert.equal(env.shell.state(), "authenticated");
  assert.equal(env.doc.documentElement.dataset.siteAuth, "ready");
  assert.equal(env.gate.hidden, true);
  assert.ok(env.main.children.some(node => node.textContent === "个人业务数据"));
  assert.equal(allText(env.main).includes("个人业务数据"), true);
  assert.ok(links(env.mount).some(node => node.href === "/m2/apply"));
  assert.equal(env.reloaded, 0);
  assert.equal(env.replaced.length, 0);
});
