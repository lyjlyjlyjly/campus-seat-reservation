// 运行真实预约页脚本；DOM/fetch 替身仅验证交互请求，不替代浏览器或真实登录验收。
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { runInNewContext } = require("node:vm");

class Element {
  constructor(tag = "") {
    this.tag = tag;
    this.children = [];
    this.listeners = {};
    this.dataset = {};
    this.value = "";
    this.hidden = false;
    this.textContent = "";
    this.disabled = false;
  }

  addEventListener(name, handler) { this.listeners[name] = handler; }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children = items; }
  add(option) {
    this.children.push(option);
    if (this.value === "" && this.children.length === 1) this.value = option.value;
  }
  get selectedOptions() {
    return this.children.filter(option => String(option.value) === String(this.value));
  }
  querySelector() { return this.submitButton; }
  querySelectorAll() { return []; }
  setAttribute(name, value) { this[name] = value; }
  dispatchEvent(event) { this.listeners[event.type]?.(event); }
  reportValidity() { return true; }
  focus() {}
  scrollIntoView() {}
}

class Option {
  constructor(text, value) {
    this.text = text;
    this.value = value;
    this.dataset = {};
  }
}

class Event {
  constructor(type) { this.type = type; }
}

const response = (status, data) => ({
  status,
  ok: status >= 200 && status < 300,
  json: async () => data,
});
const node = (element) => Array.isArray(element?.children)
  ? [element, ...element.children.flatMap(node)]
  : [];
const flush = () => new Promise(resolve => setImmediate(resolve));

test("M1-R08再约沿用服务端历史 seat 且只提交新时段", async () => {
  const elements = new Map();
  const byId = id => {
    if (!elements.has(id)) elements.set(id, new Element(id));
    return elements.get(id);
  };
  const calls = [];
  let refreshed = false;
  const source = {
    id: 71, seat_id: 17, status: "CHECKED_IN",
    start_at: "2020-01-01T01:00:00Z", end_at: "2020-01-01T02:00:00Z",
  };
  const created = {
    id: 72, seat_id: 17, status: "BOOKED",
    start_at: "2035-01-02T02:00:00Z", end_at: "2035-01-02T03:00:00Z",
  };
  const fetcher = async (url, options = {}) => {
    calls.push({ url, options });
    if (url === "/m1/rooms") return response(200, [{ id: 4, name: "四号教室", capacity: 30 }]);
    if (url === "/m1/reservation-reminders") return response(200, []);
    if (url === "/m1/reservations" && options.method !== "POST") {
      refreshed = true;
      return response(200, [source, ...(calls.some(call => call.url === "/m1/reservations/71/rebook") ? [created] : [])]);
    }
    if (url === "/m1/reservations/71/rebook") return response(201, created);
    throw new Error(`unexpected request ${url}`);
  };
  byId("search").submitButton = new Element("button");

  const script = readFileSync("web/assets/m1/booking.js", "utf8");
  runInNewContext(script, {
    document: { getElementById: byId, createElement: tag => new Element(tag) },
    fetch: fetcher,
    Option,
    Event,
    Intl,
    Date,
    URLSearchParams,
    window: { confirm: () => true },
    setTimeout,
    clearTimeout,
    setInterval: () => 0,
    clearInterval: () => {},
  });
  await flush();

  const refresh = byId("refresh");
  refresh.listeners.click({ currentTarget: refresh });
  await flush();
  await flush();
  assert.equal(refreshed, true);

  const history = byId("history");
  const rebookButton = node(history).find(item => item.tag === "button" && item.textContent === "再约此座位");
  assert.ok(rebookButton);
  rebookButton.listeners.click();
  const confirmation = byId("confirmation");
  confirmation.listeners.submit({ preventDefault() {}, submitter: new Element("button") });
  for (let i = 0; i < 10 && !byId("booking-status").textContent.includes("再约成功"); i += 1) await flush();

  const rebookCall = calls.find(call => call.url === "/m1/reservations/71/rebook");
  assert.ok(rebookCall);
  assert.equal(rebookCall.options.method, "POST");
  assert.deepEqual(Object.keys(JSON.parse(rebookCall.options.body)).sort(), ["end_at", "start_at"]);
  assert.match(byId("booking-status").textContent, /再约成功，新预约编号 72/);
  assert.match(byId("history-status").textContent, /共 2 条预约/);
});

test("M1-R05按时刷新提醒并对每个阶段只显示一次浏览器通知", async () => {
  const elements = new Map();
  const byId = id => {
    if (!elements.has(id)) elements.set(id, new Element(id));
    return elements.get(id);
  };
  const reminders = [{ reservation_id: 91, seat_id: 8, kind: "UPCOMING" }];
  const notifications = [];
  const intervals = [];
  const stored = new Map();
  const calls = [];
  class NotificationApi {
    static permission = "default";
    static prompts = 0;
    static async requestPermission() {
      this.prompts += 1;
      this.permission = "granted";
      return this.permission;
    }
    constructor(title, options) {
      notifications.push({ title, options });
    }
  }
  const fetcher = async url => {
    calls.push(url);
    if (url === "/m1/rooms") return response(200, []);
    if (url === "/m1/reservation-reminders") return response(200, reminders);
    throw new Error(`unexpected request ${url}`);
  };
  byId("search").submitButton = new Element("button");

  runInNewContext(readFileSync("web/assets/m1/booking.js", "utf8"), {
    document: { getElementById: byId, createElement: tag => new Element(tag) },
    fetch: fetcher,
    Option,
    Event,
    Intl,
    Date,
    URLSearchParams,
    Notification: NotificationApi,
    localStorage: {
      getItem: key => stored.get(key) ?? null,
      setItem: (key, value) => stored.set(key, value),
    },
    window: { confirm: () => true },
    setTimeout,
    clearTimeout,
    setInterval: (callback, delay) => {
      intervals.push({ callback, delay });
      return intervals.length;
    },
    clearInterval: () => {},
  });
  for (let i = 0; i < 5; i += 1) await flush();

  assert.equal(intervals.length, 1);
  assert.equal(intervals[0].delay, 60_000);
  assert.equal(byId("reminders").children.length, 1);
  assert.equal(notifications.length, 0);
  assert.equal(NotificationApi.prompts, 0);

  await byId("enable-desktop-reminders").listeners.click();
  assert.equal(NotificationApi.prompts, 1);
  assert.equal(notifications.length, 1);
  assert.match(notifications[0].options.body, /预约 91/);

  intervals[0].callback();
  for (let i = 0; i < 3; i += 1) await flush();
  intervals[0].callback();
  for (let i = 0; i < 3; i += 1) await flush();
  assert.equal(notifications.length, 1);

  reminders[0] = { reservation_id: 91, seat_id: 8, kind: "CHECK_IN_DUE" };
  intervals[0].callback();
  for (let i = 0; i < 3; i += 1) await flush();
  assert.equal(notifications.length, 2);
  assert.equal(calls.filter(url => url === "/m1/reservation-reminders").length, 5);
});

test("M1-R05浏览器不支持桌面通知时仍显示站内提醒", async () => {
  const elements = new Map();
  const byId = id => {
    if (!elements.has(id)) elements.set(id, new Element(id));
    return elements.get(id);
  };
  const fetcher = async url => {
    if (url === "/m1/rooms") return response(200, []);
    if (url === "/m1/reservation-reminders") {
      return response(200, [{ reservation_id: 92, seat_id: 9, kind: "CHECK_IN_DUE" }]);
    }
    throw new Error(`unexpected request ${url}`);
  };
  byId("search").submitButton = new Element("button");
  runInNewContext(readFileSync("web/assets/m1/booking.js", "utf8"), {
    document: { getElementById: byId, createElement: tag => new Element(tag) },
    fetch: fetcher,
    Option,
    Event,
    Intl,
    Date,
    URLSearchParams,
    window: { confirm: () => true },
    setTimeout,
    clearTimeout,
    setInterval: () => 0,
    clearInterval: () => {},
  });
  for (let i = 0; i < 5; i += 1) await flush();

  assert.equal(byId("reminders").children.length, 1);
  await byId("enable-desktop-reminders").listeners.click();
  assert.match(byId("reminders-permission-status").textContent, /不支持桌面提醒/);
  assert.equal(byId("reminders").children.length, 1);
});
