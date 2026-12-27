// 运行真实预约页脚本；DOM/fetch 替身仅验证交互请求，不替代浏览器或真实登录验收。
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { runInNewContext } = require("node:vm");

const script = readFileSync(path.join(__dirname, "../../web/assets/m1/booking.js"), "utf8");
const response = (status, data) => ({
  status,
  ok: status >= 200 && status < 300,
  json: async () => data,
});
const flush = () => new Promise(resolve => setImmediate(resolve));

class Element {
  constructor(tag = "") {
    this.tag = tag;
    this.children = [];
    this.listeners = {};
    this.dataset = {};
    this._value = "";
    this.hidden = false;
    this.disabled = false;
    this.checked = false;
    this.textContent = "";
    this._classes = new Set();
    const self = this;
    this.classList = {
      add(...names) { names.forEach(name => self._classes.add(name)); },
      remove(...names) { names.forEach(name => self._classes.delete(name)); },
      contains(name) { return self._classes.has(name); },
    };
  }

  get value() { return this._value; }
  set value(next) { this._value = String(next); }
  get className() { return Array.from(this._classes).join(" "); }
  set className(next) { this._classes = new Set(String(next).split(/\s+/).filter(Boolean)); }
  addEventListener(name, handler) { (this.listeners[name] ||= []).push(handler); }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children = [...items]; }
  add(option) {
    this.children.push(option);
    if (this.value === "" && this.children.length === 1) this.value = option.value;
  }
  get selectedOptions() {
    return this.children.filter(option => option && typeof option === "object"
      && String(option.value) === String(this.value));
  }
  querySelector() { return null; }
  querySelectorAll(selector) {
    if (!selector.startsWith(".")) return [];
    const names = selector.slice(1).split(".");
    return descendants(this).filter(node => node !== this
      && names.every(name => node.classList && node.classList.contains(name)));
  }
  setAttribute(name, value) { this[name] = value; }
  dispatchEvent(event) { for (const handler of [...(this.listeners[event.type] || [])]) handler(event); }
  reportValidity() { return true; }
  focus() {}
  scrollIntoView() {}
}

class Option {
  constructor(text, value) {
    this.text = text;
    this.textContent = text;
    this.value = String(value);
    this.dataset = {};
  }
}

class Event {
  constructor(type) { this.type = type; }
}

function descendants(node) {
  if (!node || typeof node !== "object" || !Array.isArray(node.children)) return [];
  return node.children.flatMap(child => typeof child === "object" && child
    ? [child, ...descendants(child)] : []);
}

function allText(node) {
  if (typeof node === "string") return node;
  if (!node || typeof node !== "object") return "";
  let text = typeof node.textContent === "string" ? node.textContent : "";
  for (const child of node.children || []) text += allText(child);
  return text;
}

function findButton(root, label) {
  return descendants(root).find(node => node.tag === "button" && node.textContent === label);
}

async function fireEvent(element, type, properties = {}) {
  const event = { type, target: element, preventDefault() {}, stopPropagation() {}, ...properties };
  for (const handler of [...(element.listeners[type] || [])]) await handler(event);
}

async function waitFor(predicate, label = "condition", attempts = 600) {
  for (let index = 0; index < attempts; index += 1) {
    let value = false;
    try { value = predicate(); } catch { value = false; }
    if (value) return value;
    await flush();
  }
  throw new Error(`等待超时：${label}`);
}

function launch(fetcher, options = {}) {
  const elements = new Map();
  const byId = id => {
    if (!elements.has(id)) elements.set(id, new Element(id));
    return elements.get(id);
  };
  const search = byId("search");
  search.submitButton = new Element("button");
  search.querySelector = () => search.submitButton;
  byId("confirmation").hidden = true;
  byId("check-in").hidden = true;
  byId("room-stage").hidden = true;
  const intervals = [];
  const gate = options.gate || {
    whenAuthorized: () => Promise.resolve({ username: "student01", permissions: [] }),
  };
  runInNewContext(script, {
    document: { getElementById: byId, createElement: tag => new Element(tag) },
    fetch: fetcher,
    Option,
    Event,
    Intl,
    Date: options.Date || Date,
    URLSearchParams,
    window: { confirm: options.confirm || (() => true), SiteShell: gate },
    setTimeout,
    clearTimeout,
    setInterval: (callback, delay) => {
      intervals.push({ callback, delay });
      return intervals.length;
    },
    clearInterval: () => {},
    ...(options.globals || {}),
  });
  return { byId, elements, intervals };
}

function defaultSeats() {
  return Array.from({ length: 12 }, (_, index) => {
    const number = index + 1;
    return {
      id: 100 + number,
      room_id: 4,
      label: String(number).padStart(2, "0"),
      location: number <= 4 ? "靠窗" : "中间",
      has_power: number <= 4,
    };
  });
}

function createBackend(options = {}) {
  const reservations = (options.reservations || []).map(record => ({ ...record }));
  const state = {
    seats: [],
    reservations,
    nextId: options.nextId || 1 + reservations.reduce((highest, record) => Math.max(highest, record.id), 0),
    rooms: options.rooms || [{ id: 4, name: "A101", capacity: 40 }],
    reminders: options.reminders || [],
    calls: [],
    intercept: null,
  };
  state.seats = (options.seats || defaultSeats()).map(seat => ({
    ...seat, room_id: seat.room_id ?? state.rooms[0].id,
  }));
  state.directoryItems = options.directoryItems || state.seats.map(seat => {
    const room = state.rooms.find(entry => entry.id === seat.room_id) || state.rooms[0];
    return {
      id: seat.id,
      room_id: seat.room_id,
      room_name: room.name,
      label: seat.label,
      location: seat.location,
      has_power: seat.has_power,
      is_active: 1,
    };
  });
  const clone = value => JSON.parse(JSON.stringify(value));
  state.history = new Map(reservations.map(record => [record.id, [{
    status: record.status,
    changed_at: "2026-12-27T00:00:00Z",
    source_module: "M1",
    source_id: record.id,
  }]]));
  const addHistory = (record, status) => {
    state.history.get(record.id).push({
      status,
      changed_at: "2026-12-27T00:01:00Z",
      source_module: "M1",
      source_id: record.id,
    });
  };
  const occupied = (seatId, start, end) => state.reservations.some(record =>
    record.seat_id === seatId && ["BOOKED", "CHECKED_IN"].includes(record.status)
    && Date.parse(record.start_at) < end && Date.parse(record.end_at) > start);

  async function fetcher(url, requestOptions = {}) {
    state.calls.push({ url, options: requestOptions });
    if (state.intercept) {
      const custom = await state.intercept(url, requestOptions);
      if (custom) return custom;
    }
    const parsed = new URL(url, "http://test.local");
    const pathname = parsed.pathname;
    const method = (requestOptions.method || "GET").toUpperCase();
    if (pathname === "/m1/rooms" && method === "GET") return response(200, clone(state.rooms));
    if (pathname === "/m1/reservation-reminders" && method === "GET") {
      return response(200, clone(state.reminders));
    }
    if (pathname === "/d/spaces/seats" && method === "GET") {
      return response(200, { items: clone(state.directoryItems) });
    }
    if (pathname === "/m1/reservations" && method === "GET") return response(200, clone(state.reservations));
    if (pathname === "/m1/reservations" && method === "POST") {
      const body = JSON.parse(requestOptions.body);
      const record = {
        id: state.nextId++,
        user_id: 1,
        seat_id: body.seat_id,
        start_at: body.start_at,
        end_at: body.end_at,
        status: "BOOKED",
      };
      state.reservations.push(record);
      state.history.set(record.id, [{
        status: "BOOKED",
        changed_at: "2026-12-27T00:00:00Z",
        source_module: "M1",
        source_id: record.id,
      }]);
      return response(201, clone(record));
    }
    let match = pathname.match(/^\/m1\/reservations\/(\d+)$/);
    if (match && method === "GET") {
      const record = state.reservations.find(item => item.id === Number(match[1]));
      return record ? response(200, clone(record)) : response(404, { message: "预约不存在" });
    }
    match = pathname.match(/^\/m1\/reservations\/(\d+)\/history$/);
    if (match && method === "GET") {
      const record = state.reservations.find(item => item.id === Number(match[1]));
      return record ? response(200, clone(state.history.get(record.id) || []))
        : response(404, { message: "预约不存在" });
    }
    match = pathname.match(/^\/m1\/reservations\/(\d+)\/cancel$/);
    if (match && method === "POST") {
      const record = state.reservations.find(item => item.id === Number(match[1]));
      if (!record) return response(404, { message: "预约不存在" });
      record.status = "CANCELLED";
      addHistory(record, "CANCELLED");
      return response(200, clone(record));
    }
    match = pathname.match(/^\/m1\/reservations\/(\d+)\/rebook$/);
    if (match && method === "POST") {
      const source = state.reservations.find(item => item.id === Number(match[1]));
      const body = JSON.parse(requestOptions.body);
      const record = {
        id: state.nextId++,
        user_id: 1,
        seat_id: source.seat_id,
        start_at: body.start_at,
        end_at: body.end_at,
        status: "BOOKED",
      };
      state.reservations.push(record);
      state.history.set(record.id, [{
        status: "BOOKED",
        changed_at: "2026-12-27T00:00:00Z",
        source_module: "M1",
        source_id: record.id,
      }]);
      return response(201, clone(record));
    }
    match = pathname.match(/^\/m1\/reservations\/(\d+)\/check-in$/);
    if (match && method === "POST") {
      const record = state.reservations.find(item => item.id === Number(match[1]));
      if (!record) return response(404, { message: "预约不存在" });
      record.status = "CHECKED_IN";
      addHistory(record, "CHECKED_IN");
      return response(200, clone(record));
    }
    match = pathname.match(/^\/m1\/rooms\/(\d+)\/seats$/);
    if (match && method === "GET") {
      const start = Date.parse(parsed.searchParams.get("start_at"));
      const end = Date.parse(parsed.searchParams.get("end_at"));
      const powerOnly = parsed.searchParams.get("power_only") === "true";
      const seats = state.seats
        .filter(seat => seat.room_id === Number(match[1]))
        .filter(seat => !powerOnly || seat.has_power)
        .map(seat => ({
          ...seat,
          status: occupied(seat.id, start, end) ? "RESERVED" : "AVAILABLE",
        }));
      return response(200, seats);
    }
    throw new Error(`unexpected request ${method} ${url}`);
  }

  return { state, fetcher };
}

async function waitUntilReady(page) {
  await waitFor(() => page.byId("room").value !== ""
    && page.byId("search").submitButton.disabled === false
    && page.byId("history-status").textContent.length > 0, "initial page load");
}

test("M1-R08 再约沿用原预约和原座位，并自动刷新历史", async () => {
  const source = {
    id: 71, seat_id: 17, status: "CHECKED_IN",
    start_at: "2020-01-01T01:00:00Z", end_at: "2020-01-01T02:00:00Z",
  };
  const created = {
    id: 72, seat_id: 17, status: "BOOKED",
    start_at: "2035-01-02T02:00:00Z", end_at: "2035-01-02T03:00:00Z",
  };
  const calls = [];
  let rebookPosted = false;
  const fetcher = async (url, options = {}) => {
    calls.push({ url, options });
    if (url === "/m1/rooms") return response(200, [{ id: 4, name: "四号教室", capacity: 30 }]);
    if (url === "/m1/reservation-reminders") return response(200, []);
    if (url === "/m1/reservations" && options.method !== "POST") {
      return response(200, rebookPosted ? [created, source] : [source]);
    }
    if (url === "/d/spaces/seats") {
      return response(200, { items: [{ id: 17, room_id: 4, room_name: "四号教室", label: "03", is_active: 1 }] });
    }
    if (url === "/m1/reservations/71/rebook") {
      rebookPosted = true;
      return response(201, created);
    }
    throw new Error(`unexpected request ${url}`);
  };
  const page = launch(fetcher);
  await waitFor(() => page.byId("history-status").textContent === "共 1 条预约。", "history loaded");
  const item = page.byId("history").children[0];
  assert.match(allText(item), /四号教室 · 03 号座位/);
  await fireEvent(findButton(item, "再约此座位"), "click");
  assert.equal(page.byId("confirmation").hidden, false);
  assert.match(page.byId("summary").textContent, /再次预约该座位：四号教室 · 03 号座位，北京时间/);
  assert.doesNotMatch(page.byId("summary").textContent, /再约预约 1|座位 17/);

  await fireEvent(page.byId("confirmation"), "submit", { submitter: new Element("button") });
  const rebookCall = calls.find(call => call.url === "/m1/reservations/71/rebook");
  assert.ok(rebookCall);
  assert.equal(rebookCall.options.method, "POST");
  assert.deepEqual(Object.keys(JSON.parse(rebookCall.options.body)).sort(), ["end_at", "start_at"]);
  assert.match(page.byId("booking-status").textContent, /再约成功，新预约编号 72/);
  assert.match(page.byId("history-status").textContent, /共 2 条预约/);
  assert.equal(calls.filter(call => call.url === "/d/spaces/seats").length, 1);
});

test("M1-R05 按时刷新提醒并对每个阶段只显示一次浏览器通知", async () => {
  const reminders = [{ reservation_id: 91, seat_id: 8, kind: "UPCOMING" }];
  const notifications = [];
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
    constructor(title, options) { notifications.push({ title, options }); }
  }
  const fetcher = async url => {
    calls.push(url);
    if (url === "/m1/rooms") return response(200, []);
    if (url === "/m1/reservation-reminders") return response(200, reminders);
    if (url === "/m1/reservations") return response(200, []);
    throw new Error(`unexpected request ${url}`);
  };
  const page = launch(fetcher, {
    globals: {
      Notification: NotificationApi,
      localStorage: {
        getItem: key => stored.get(key) ?? null,
        setItem: (key, value) => stored.set(key, value),
      },
    },
  });
  await waitFor(() => page.byId("reminders").children.length === 1 && page.intervals.length === 1,
    "initial reminders");
  assert.equal(page.intervals.length, 1);
  assert.equal(page.intervals[0].delay, 60_000);
  assert.equal(notifications.length, 0);
  assert.equal(NotificationApi.prompts, 0);

  await fireEvent(page.byId("enable-desktop-reminders"), "click");
  assert.equal(NotificationApi.prompts, 1);
  assert.equal(notifications.length, 1);
  assert.match(notifications[0].options.body, /预约 91/);

  page.intervals[0].callback();
  await waitFor(() => calls.filter(url => url === "/m1/reservation-reminders").length === 3,
    "first scheduled reminders");
  await flush(); await flush(); await flush();
  page.intervals[0].callback();
  await waitFor(() => calls.filter(url => url === "/m1/reservation-reminders").length === 4,
    "second scheduled reminders");
  await flush(); await flush(); await flush();
  assert.equal(notifications.length, 1);

  reminders[0] = { reservation_id: 91, seat_id: 8, kind: "CHECK_IN_DUE" };
  page.intervals[0].callback();
  await waitFor(() => calls.filter(url => url === "/m1/reservation-reminders").length === 5,
    "third scheduled reminders");
  await flush(); await flush(); await flush();
  assert.equal(notifications.length, 2);
});

test("M1-R05 浏览器不支持桌面通知时仍显示站内提醒", async () => {
  const fetcher = async url => {
    if (url === "/m1/rooms") return response(200, []);
    if (url === "/m1/reservations") return response(200, []);
    if (url === "/m1/reservation-reminders") {
      return response(200, [{ reservation_id: 92, seat_id: 9, kind: "CHECK_IN_DUE" }]);
    }
    throw new Error(`unexpected request ${url}`);
  };
  const page = launch(fetcher);
  await waitFor(() => page.byId("reminders").children.length === 1, "initial reminders");
  await fireEvent(page.byId("enable-desktop-reminders"), "click");
  assert.match(page.byId("reminders-permission-status").textContent, /不支持桌面提醒/);
  assert.equal(page.byId("reminders").children.length, 1);
});

test("M1 查询、勾选插座后预约让可约数从 4 到 3，取消回到 4 并可再约", async () => {
  const backend = createBackend();
  const page = launch(backend.fetcher);
  await waitUntilReady(page);
  assert.equal(backend.state.calls.filter(call => call.url === "/d/spaces/seats").length, 0);
  assert.equal(page.byId("capacity").textContent, "可容纳 40 人");

  page.byId("booking-date").value = "2035-01-02";
  page.byId("start-hour").value = "15";
  page.byId("duration-hours").value = "2";
  await fireEvent(page.byId("search"), "submit", { submitter: page.byId("search").submitButton });
  await waitFor(() => page.byId("search-status").textContent === "共 12 个座位，12 个可预约。", "unfiltered result");
  assert.equal(page.byId("seats").children.length, 12);

  page.byId("power-only").checked = true;
  await fireEvent(page.byId("search"), "input", { target: page.byId("power-only") });
  assert.equal(page.byId("seats").children.length, 0);
  assert.match(page.byId("search-status").textContent, /搜索条件已更新/);
  await fireEvent(page.byId("search"), "submit", { submitter: page.byId("search").submitButton });
  await waitFor(() => page.byId("search-status").textContent === "符合筛选条件 4 个，可预约 4 个。",
    "power filtered result");
  assert.equal(page.byId("seats").children.length, 4);

  const card03 = descendants(page.byId("seats")).find(node => node.tag === "button"
    && allText(node).includes("03 ⚡"));
  assert.ok(card03);
  await fireEvent(card03, "click");
  assert.equal(page.byId("confirmation").hidden, false);
  assert.equal(
    page.byId("summary").textContent,
    "预约：A101 · 03 号座位，北京时间 2035-01-02 15:00 至 17:00"
  );
  await fireEvent(page.byId("confirmation"), "submit", { submitter: new Element("button") });

  const createCall = backend.state.calls.find(call => call.url === "/m1/reservations"
    && call.options.method === "POST");
  assert.ok(createCall);
  assert.deepEqual(JSON.parse(createCall.options.body), {
    seat_id: 103,
    start_at: "2035-01-02T15:00:00+08:00",
    end_at: "2035-01-02T17:00:00+08:00",
  });
  assert.match(page.byId("booking-status").textContent, /^预约成功，编号 1。可在「我的预约」查询。$/);
  assert.equal(page.byId("search-status").textContent, "符合筛选条件 4 个，可预约 3 个。");
  assert.equal(page.byId("seats").children.length, 4);
  assert.match(page.byId("history-status").textContent, /共 1 条预约/);
  assert.match(allText(page.byId("history")), /预约 1 · A101 · 03 号座位/);
  assert.equal(page.byId("confirmation").hidden, true);
  assert.equal(backend.state.calls.filter(call => call.url === "/d/spaces/seats").length, 1);
  const bookedCard = descendants(page.byId("seats")).find(node => node.tag === "button"
    && allText(node).includes("03 ⚡"));
  assert.equal(bookedCard.disabled, true);
  assert.match(allText(bookedCard), /已预约/);

  const cancel = findButton(page.byId("history"), "取消预约");
  assert.ok(cancel);
  await fireEvent(cancel, "click");
  assert.equal(backend.state.reservations[0].status, "CANCELLED");
  assert.match(page.byId("history-status").textContent, /取消成功，预约编号 1。/);
  assert.equal(page.byId("search-status").textContent, "符合筛选条件 4 个，可预约 4 个。");
  assert.equal(page.byId("seats").children.length, 4);
  assert.equal(descendants(page.byId("seats")).find(node => node.tag === "button"
    && allText(node).includes("03 ⚡")).disabled, false);
  const rebook = findButton(page.byId("history"), "再约此座位");
  assert.ok(rebook);

  await fireEvent(rebook, "click");
  assert.match(page.byId("summary").textContent,
    /再次预约该座位：A101 · 03 号座位，北京时间 2035-01-02 15:00 至 17:00/);
  const beforeRebook = backend.state.calls.length;
  await fireEvent(page.byId("confirmation"), "submit", { submitter: new Element("button") });
  const rebookCall = backend.state.calls.slice(beforeRebook)
    .find(call => call.url === "/m1/reservations/1/rebook");
  assert.ok(rebookCall);
  assert.deepEqual(Object.keys(JSON.parse(rebookCall.options.body)).sort(), ["end_at", "start_at"]);
  assert.equal(backend.state.reservations.at(-1).seat_id, 103);
  assert.match(page.byId("booking-status").textContent, /再约成功，新预约编号 2/);
  assert.match(page.byId("history-status").textContent, /共 2 条预约/);
  assert.equal(page.byId("search-status").textContent, "符合筛选条件 4 个，可预约 3 个。");
  assert.equal(backend.state.calls.filter(call => call.url === "/d/spaces/seats").length, 1);
});

test("修改筛选后迟到的座位响应不回填旧网格和旧余量", async () => {
  const backend = createBackend();
  let releaseOld;
  let oldRequested = false;
  backend.state.intercept = async (url) => {
    if (url.startsWith("/m1/rooms/4/seats?") && !oldRequested) {
      oldRequested = true;
      return new Promise(resolve => { releaseOld = () => resolve(undefined); });
    }
    return null;
  };
  const page = launch(backend.fetcher);
  await waitUntilReady(page);
  page.byId("booking-date").value = "2035-01-02";
  page.byId("start-hour").value = "15";
  page.byId("duration-hours").value = "2";
  await fireEvent(page.byId("search"), "submit", { submitter: page.byId("search").submitButton });
  await waitFor(() => oldRequested, "old seat query started");
  assert.equal(page.byId("search").submitButton.disabled, true);

  page.byId("booking-date").value = "2035-01-03";
  await fireEvent(page.byId("search"), "input", { target: page.byId("booking-date") });
  assert.equal(page.byId("seats").children.length, 0);
  assert.equal(page.byId("search-status").textContent, "搜索条件已更新，请重新查询。");
  releaseOld();
  await waitFor(() => page.byId("search").submitButton.disabled === false, "old query settled");
  assert.equal(page.byId("seats").children.length, 0);
  assert.equal(page.byId("search-status").textContent, "搜索条件已更新，请重新查询。");

  const before = backend.state.calls.filter(call => call.url.startsWith("/m1/rooms/4/seats?")).length;
  const first = fireEvent(page.byId("search"), "submit", { submitter: page.byId("search").submitButton });
  const second = fireEvent(page.byId("search"), "submit", { submitter: page.byId("search").submitButton });
  await Promise.all([first, second]);
  await waitFor(() => page.byId("search-status").textContent === "共 12 个座位，12 个可预约。", "new result");
  const seatCalls = backend.state.calls.filter(call => call.url.startsWith("/m1/rooms/4/seats?"));
  assert.equal(seatCalls.length - before, 1);
  assert.equal(new URL(seatCalls.at(-1).url, "http://test.local").searchParams.get("start_at"),
    "2035-01-03T15:00:00+08:00");
  assert.equal(page.byId("seats").children.length, 12);
});

test("写入成功后先显示编号，历史和座位余量刷新失败分别提示并可用手动方式重试", async () => {
  const backend = createBackend();
  const page = launch(backend.fetcher);
  await waitUntilReady(page);
  await fireEvent(page.byId("search"), "submit", { submitter: page.byId("search").submitButton });
  await waitFor(() => page.byId("search-status").textContent === "共 12 个座位，12 个可预约。", "search result");
  const card03 = descendants(page.byId("seats")).find(node => node.tag === "button"
    && allText(node).includes("03 ⚡"));
  await fireEvent(card03, "click");

  let created = false;
  let releaseHistory;
  let historyGate = null;
  let failAfterCreate = true;
  backend.state.intercept = async (url, options = {}) => {
    if (url === "/m1/reservations" && options.method === "POST") {
      created = true;
      return null;
    }
    if (!created || !failAfterCreate) return null;
    if (url === "/m1/reservations") {
      if (!historyGate) {
        historyGate = new Promise(resolve => {
          releaseHistory = () => resolve(response(500, { message: "历史服务故障" }));
        });
      }
      return historyGate;
    }
    if (url.startsWith("/m1/rooms/4/seats?")) return response(503, { message: "座位服务故障" });
    return null;
  };
  const confirming = fireEvent(page.byId("confirmation"), "submit", { submitter: new Element("button") });
  await waitFor(() => page.byId("booking-status").textContent.includes("预约成功，编号 1"), "write success first");
  assert.match(page.byId("booking-status").textContent, /^预约成功，编号 1。可在「我的预约」查询。$/);
  await waitFor(() => typeof releaseHistory === "function", "history refresh pending");
  releaseHistory();
  await confirming;

  assert.match(page.byId("booking-status").textContent, /^预约成功，编号 1。可在「我的预约」查询。$/);
  assert.match(page.byId("history-status").textContent, /历史列表刷新失败：历史服务故障/);
  assert.match(page.byId("history-status").textContent, /查询与刷新/);
  assert.match(page.byId("search-status").textContent, /座位余量刷新失败：座位服务故障/);
  assert.match(page.byId("search-status").textContent, /查询座位/);
  assert.equal(page.byId("seats").children.length, 0);
  const posts = () => backend.state.calls.filter(call => call.url === "/m1/reservations"
    && call.options.method === "POST").length;
  assert.equal(posts(), 1);

  failAfterCreate = false;
  const oldFirst = page.byId("history").children[0];
  await fireEvent(page.byId("refresh"), "click");
  await waitFor(() => page.byId("history").children[0] && page.byId("history").children[0] !== oldFirst,
    "manual history refresh");
  assert.equal(page.byId("history-status").textContent, "共 1 条预约。");
  assert.match(allText(page.byId("history")), /A101 · 03 号座位/);

  await fireEvent(page.byId("search"), "submit", { submitter: page.byId("search").submitButton });
  await waitFor(() => page.byId("search-status").textContent === "共 12 个座位，11 个可预约。",
    "manual seat retry");
  assert.equal(posts(), 1);
  assert.equal(backend.state.reservations.length, 1);
  assert.equal(backend.state.calls.filter(call => call.url === "/d/spaces/seats").length, 1);
});

test("提交、搜索和取消的重复点击都不会重复发请求，刷新期间不会重复提交", async () => {
  const backend = createBackend();
  const page = launch(backend.fetcher);
  await waitUntilReady(page);
  await fireEvent(page.byId("search"), "submit", { submitter: page.byId("search").submitButton });
  await waitFor(() => page.byId("search-status").textContent === "共 12 个座位，12 个可预约。", "search result");
  const card03 = descendants(page.byId("seats")).find(node => node.tag === "button"
    && allText(node).includes("03 ⚡"));
  await fireEvent(card03, "click");

  let releasePost;
  let releaseHistory;
  let postGate = null;
  let historyGate = null;
  let created = false;
  backend.state.intercept = async (url, options = {}) => {
    if (url === "/m1/reservations" && options.method === "POST") {
      if (!postGate) {
        postGate = new Promise(resolve => {
          releasePost = () => { created = true; resolve(undefined); };
        });
      }
      return postGate;
    }
    if (url === "/m1/reservations" && options.method !== "POST" && created && !historyGate) {
      historyGate = new Promise(resolve => { releaseHistory = () => resolve(undefined); });
      return historyGate;
    }
    return null;
  };
  const postCalls = () => backend.state.calls.filter(call => call.url === "/m1/reservations"
    && call.options.method === "POST").length;
  const first = fireEvent(page.byId("confirmation"), "submit", { submitter: new Element("button") });
  const second = fireEvent(page.byId("confirmation"), "submit", { submitter: new Element("button") });
  await waitFor(() => typeof releasePost === "function", "post pending");
  assert.equal(postCalls(), 1);
  releasePost();
  await waitFor(() => page.byId("booking-status").textContent.includes("预约成功，编号 1"), "success shown");
  const third = fireEvent(page.byId("confirmation"), "submit", { submitter: new Element("button") });
  await waitFor(() => typeof releaseHistory === "function", "history refresh pending");
  assert.equal(postCalls(), 1);
  releaseHistory();
  await Promise.all([first, second, third]);
  await waitFor(() => page.byId("history-status").textContent === "共 1 条预约。", "write refresh complete");
  assert.equal(postCalls(), 1);
  assert.equal(backend.state.reservations.length, 1);

  const seatsBefore = backend.state.calls.filter(call => call.url.startsWith("/m1/rooms/4/seats?")).length;
  const searchOne = fireEvent(page.byId("search"), "submit", { submitter: page.byId("search").submitButton });
  const searchTwo = fireEvent(page.byId("search"), "submit", { submitter: page.byId("search").submitButton });
  await Promise.all([searchOne, searchTwo]);
  await waitFor(() => page.byId("search-status").textContent === "共 12 个座位，11 个可预约。", "search result");
  assert.equal(backend.state.calls.filter(call => call.url.startsWith("/m1/rooms/4/seats?")).length - seatsBefore, 1);

  const cancel = findButton(page.byId("history"), "取消预约");
  const cancelCalls = () => backend.state.calls.filter(call => /\/cancel$/.test(call.url)).length;
  const cancelOne = fireEvent(cancel, "click");
  const cancelTwo = fireEvent(cancel, "click");
  await Promise.all([cancelOne, cancelTwo]);
  assert.equal(cancelCalls(), 1);
  assert.match(page.byId("history-status").textContent, /取消成功，预约编号 1/);
});

test("签到成功同步历史、详情和提醒；定时刷新在窗口开始后更新签到按钮且不打断已打开表单", async () => {
  const clock = { now: Date.parse("2030-05-10T01:00:00Z") };
  class ClockDate extends Date {
    static now() { return clock.now; }
  }
  const start = clock.now + 5 * 60 * 1000;
  const record = {
    id: 77,
    seat_id: 103,
    status: "BOOKED",
    start_at: new Date(start).toISOString(),
    end_at: new Date(start + 60 * 60 * 1000).toISOString(),
  };
  const backend = createBackend({ reservations: [record] });
  const page = launch(backend.fetcher, { Date: ClockDate });
  await waitUntilReady(page);
  assert.equal(findButton(page.byId("history"), "签到"), undefined);
  assert.match(allText(page.byId("history")), /A101 · 03 号座位/);

  clock.now += 6 * 60 * 1000;
  const oldFirst = page.byId("history").children[0];
  page.intervals[0].callback();
  await waitFor(() => page.byId("history").children[0]
    && page.byId("history").children[0] !== oldFirst, "scheduled history refresh");
  const checkInButton = findButton(page.byId("history"), "签到");
  assert.ok(checkInButton);
  await fireEvent(checkInButton, "click");
  assert.equal(page.byId("check-in").hidden, false);
  assert.equal(page.byId("check-in-title").textContent, "预约 77 · A101 · 03 号座位");
  page.byId("check-in-room").value = "4";
  page.byId("check-in-code").value = "12345678";

  const beforeTick = page.byId("history").children[0];
  clock.now += 30 * 1000;
  page.intervals[0].callback();
  await waitFor(() => page.byId("history").children[0]
    && page.byId("history").children[0] !== beforeTick, "tick during open form");
  assert.equal(page.byId("check-in").hidden, false);
  assert.equal(page.byId("check-in-code").value, "12345678");

  await fireEvent(page.byId("check-in"), "submit", { submitter: new Element("button") });
  assert.equal(backend.state.reservations[0].status, "CHECKED_IN");
  assert.equal(page.byId("check-in").hidden, true);
  assert.match(page.byId("check-in-status").textContent, /签到成功，预约编号 77/);
  assert.match(page.byId("detail").textContent, /A101 · 03 号座位/);
  assert.match(page.byId("detail").textContent, /已签到/);
  assert.match(allText(page.byId("history")), /已签到/);
  assert.equal(findButton(page.byId("history"), "签到"), undefined);
  assert.ok(backend.state.calls.some(call => call.url === "/m1/reservation-reminders"));
});

test("历史与再约按本人记录读取一次目录显示 B201 · 03，保留前导零并以原预约 ID 再约", async () => {
  const ended = { start_at: "2020-01-01T01:00:00Z", end_at: "2020-01-01T02:00:00Z", status: "CHECKED_IN" };
  const backend = createBackend({
    reservations: [{ id: 1, seat_id: 3, ...ended }, { id: 2, seat_id: 27, ...ended }],
    directoryItems: [
      { id: 3, room_id: 4, room_name: "A101", label: "03", is_active: 1 },
      { id: 27, room_id: 5, room_name: "B201", label: "03", is_active: 0 },
      { id: 999, room_id: 6, room_name: "C301", label: "99", is_active: 1 },
    ],
  });
  const page = launch(backend.fetcher);
  await waitFor(() => page.byId("history-status").textContent === "共 2 条预约。", "history loaded");
  const historyText = allText(page.byId("history"));
  assert.match(historyText, /A101 · 03 号座位/);
  assert.match(historyText, /B201 · 03 号座位/);
  assert.doesNotMatch(historyText, /C301|99 号座位/);
  assert.equal(backend.state.calls.filter(call => call.url === "/d/spaces/seats").length, 1);

  const b201 = page.byId("history").children.find(item => allText(item).includes("B201 · 03 号座位"));
  assert.ok(b201);
  await fireEvent(findButton(b201, "查看详情"), "click");
  assert.match(page.byId("detail").textContent, /B201 · 03 号座位/);
  assert.match(page.byId("detail").textContent, /已签到/);

  await fireEvent(findButton(b201, "再约此座位"), "click");
  assert.equal(page.byId("confirmation").hidden, false);
  assert.match(page.byId("summary").textContent,
    /再次预约该座位：B201 · 03 号座位，北京时间/);
  page.byId("booking-date").value = "2035-02-02";
  await fireEvent(page.byId("search"), "input", { target: page.byId("booking-date") });
  assert.equal(page.byId("confirmation").hidden, false);
  assert.match(page.byId("summary").textContent, /再次预约该座位：B201 · 03 号座位，北京时间 2035-02-02/);

  const before = backend.state.calls.length;
  await fireEvent(page.byId("confirmation"), "submit", { submitter: new Element("button") });
  const rebookCall = backend.state.calls.slice(before)
    .find(call => call.url === "/m1/reservations/2/rebook");
  assert.ok(rebookCall);
  assert.deepEqual(Object.keys(JSON.parse(rebookCall.options.body)).sort(), ["end_at", "start_at"]);
  assert.equal(backend.state.reservations.at(-1).seat_id, 27);
  assert.match(page.byId("booking-status").textContent, /再约成功，新预约编号/);
  assert.equal(backend.state.calls.filter(call => call.url === "/d/spaces/seats").length, 1);
});

test("座位目录不可用时保留历史并用座位编号占位，再约仍使用原预约", async () => {
  const backend = createBackend({
    reservations: [{
      id: 9, seat_id: 27, status: "CHECKED_IN",
      start_at: "2020-01-01T01:00:00Z", end_at: "2020-01-01T02:00:00Z",
    }],
  });
  backend.state.intercept = async url => url === "/d/spaces/seats"
    ? response(503, { message: "目录服务不可用" }) : null;
  const page = launch(backend.fetcher);
  await waitFor(() => page.byId("history-status").textContent === "共 1 条预约。", "history loaded");
  assert.match(allText(page.byId("history")), /座位编号 27（位置暂不可用）/);
  assert.equal(backend.state.calls.filter(call => call.url === "/d/spaces/seats").length, 1);

  const oldFirst = page.byId("history").children[0];
  await fireEvent(page.byId("refresh"), "click");
  await waitFor(() => page.byId("history").children[0]
    && page.byId("history").children[0] !== oldFirst, "manual history refresh");
  assert.equal(backend.state.calls.filter(call => call.url === "/d/spaces/seats").length, 1);

  await waitUntilReady(page);
  page.byId("booking-date").value = "2035-01-02";
  page.byId("start-hour").value = "15";
  page.byId("duration-hours").value = "2";
  await fireEvent(page.byId("search"), "submit", { submitter: page.byId("search").submitButton });
  await waitFor(() => page.byId("search-status").textContent === "共 12 个座位，12 个可预约。",
    "A101 result before unresolved rebook");
  assert.equal(page.byId("seats").children.length, 12);

  await fireEvent(findButton(page.byId("history"), "再约此座位"), "click");
  assert.equal(page.byId("room").value, "");
  assert.equal(page.byId("capacity").textContent, "");
  assert.equal(page.byId("seats").children.length, 0);
  assert.match(page.byId("search-status").textContent, /无法确认原预约所在教室，将按原预约记录继续/);
  assert.match(page.byId("summary").textContent,
    /再次预约该座位：座位编号 27（位置暂不可用），北京时间/);
  await fireEvent(page.byId("confirmation"), "submit", { submitter: new Element("button") });
  const rebookCall = backend.state.calls.find(call => call.url === "/m1/reservations/9/rebook");
  assert.ok(rebookCall);
  assert.deepEqual(Object.keys(JSON.parse(rebookCall.options.body)).sort(), ["end_at", "start_at"]);
  assert.equal(backend.state.reservations.at(-1).seat_id, 27);
});

test("UNAVAILABLE 座位继续显示暂不可约，数量来自接口而不是固定文案", async () => {
  const backend = createBackend();
  backend.state.intercept = async url => url.startsWith("/m1/rooms/4/seats?") ? response(200, [
    { id: 501, label: "01", location: "靠窗", has_power: true, status: "UNAVAILABLE" },
    { id: 502, label: "02", location: "靠窗", has_power: true, status: "AVAILABLE" },
  ]) : null;
  const page = launch(backend.fetcher);
  await waitUntilReady(page);
  await fireEvent(page.byId("search"), "submit", { submitter: page.byId("search").submitButton });
  await waitFor(() => page.byId("search-status").textContent === "共 2 个座位，1 个可预约。", "custom result");
  assert.equal(page.byId("search-status").textContent, "共 2 个座位，1 个可预约。");
  assert.match(allText(page.byId("seats")), /暂不可约/);
  assert.doesNotMatch(page.byId("search-status").textContent, /借用/);
});

test("取消成功后详情与状态历史同步为已取消，并清除旧预约成功提示", async () => {
  const backend = createBackend({
    reservations: [{
      id: 5, seat_id: 103, status: "BOOKED",
      start_at: "2035-01-02T07:00:00Z", end_at: "2035-01-02T09:00:00Z",
    }],
  });
  const page = launch(backend.fetcher);
  await waitUntilReady(page);
  const item = page.byId("history").children[0];
  await fireEvent(findButton(item, "查看详情"), "click");
  assert.match(page.byId("detail").textContent, /预约 5 .*已预约/);
  assert.equal(page.byId("status-history").children.length, 1);
  assert.match(allText(page.byId("status-history")), /已预约/);
  page.byId("booking-status").textContent = "预约成功，编号 5。可在「我的预约」查询。";

  await fireEvent(findButton(page.byId("history"), "取消预约"), "click");
  assert.equal(backend.state.reservations[0].status, "CANCELLED");
  assert.equal(backend.state.calls.filter(call => /\/cancel$/.test(call.url)).length, 1);
  assert.match(page.byId("detail").textContent, /预约 5 .*已取消/);
  assert.doesNotMatch(page.byId("detail").textContent, /已预约/);
  const events = allText(page.byId("status-history"));
  assert.match(events, /已预约/);
  assert.match(events, /已取消/);
  assert.equal(page.byId("status-history").children.length, 2);
  assert.equal(page.byId("booking-status").textContent, "");
  assert.match(page.byId("history-status").textContent, /取消成功，预约编号 5。/);
  assert.match(allText(page.byId("history")), /已取消/);
});

test("取消时迟到的旧详情响应不覆盖已取消状态，再约成功后详情继续刷新", async () => {
  const record = {
    id: 5, seat_id: 103, status: "BOOKED",
    start_at: "2035-01-02T07:00:00Z", end_at: "2035-01-02T09:00:00Z",
  };
  const backend = createBackend({ reservations: [record] });
  const oldEvents = [{
    status: "BOOKED", changed_at: "2026-12-27T00:00:00Z",
    source_module: "M1", source_id: 5,
  }];
  let releaseDetail, releaseHistory;
  let heldDetail = false;
  let heldHistory = false;
  backend.state.intercept = async url => {
    if (!heldDetail && url === "/m1/reservations/5") {
      heldDetail = true;
      return new Promise(resolve => {
        releaseDetail = () => resolve(response(200, { ...record }));
      });
    }
    if (!heldHistory && url === "/m1/reservations/5/history") {
      heldHistory = true;
      return new Promise(resolve => {
        releaseHistory = () => resolve(response(200, oldEvents));
      });
    }
    return null;
  };
  const page = launch(backend.fetcher);
  await waitUntilReady(page);
  const viewing = fireEvent(findButton(page.byId("history").children[0], "查看详情"), "click");
  await waitFor(() => heldDetail && heldHistory, "old detail pending");
  await fireEvent(findButton(page.byId("history"), "取消预约"), "click");
  assert.equal(backend.state.reservations[0].status, "CANCELLED");
  assert.match(page.byId("detail").textContent, /已取消/);
  assert.match(allText(page.byId("status-history")), /已取消/);
  assert.equal(backend.state.calls.filter(call => call.url === "/m1/reservations/5").length, 2);

  releaseDetail();
  releaseHistory();
  await viewing;
  await flush(); await flush();
  assert.match(page.byId("detail").textContent, /已取消/);
  assert.doesNotMatch(page.byId("detail").textContent, /已预约/);
  assert.equal(page.byId("status-history").children.length, 2);
  assert.equal(backend.state.calls.filter(call => /\/cancel$/.test(call.url)).length, 1);

  await fireEvent(findButton(page.byId("history"), "再约此座位"), "click");
  assert.match(page.byId("summary").textContent, /再次预约该座位：A101 · 03 号座位/);
  const beforeRebook = backend.state.calls.length;
  await fireEvent(page.byId("confirmation"), "submit", { submitter: new Element("button") });
  assert.match(page.byId("booking-status").textContent, /再约成功，新预约编号 6/);
  assert.match(page.byId("detail").textContent, /已取消/);
  assert.doesNotMatch(page.byId("detail").textContent, /已预约/);
  assert.ok(backend.state.calls.slice(beforeRebook)
    .some(call => call.url === "/m1/reservations/5"));
  assert.equal(backend.state.reservations.at(-1).seat_id, 103);
});

test("取消后的详情刷新失败只提示重查，不重复取消，查询与刷新可恢复", async () => {
  const backend = createBackend({
    reservations: [{
      id: 5, seat_id: 103, status: "BOOKED",
      start_at: "2035-01-02T07:00:00Z", end_at: "2035-01-02T09:00:00Z",
    }],
  });
  const page = launch(backend.fetcher);
  await waitUntilReady(page);
  await fireEvent(findButton(page.byId("history").children[0], "查看详情"), "click");
  assert.match(page.byId("detail").textContent, /已预约/);
  let failDetail = false;
  backend.state.intercept = async url => (
    failDetail && (url === "/m1/reservations/5" || url === "/m1/reservations/5/history")
      ? response(500, { message: "详情服务故障" }) : null
  );
  failDetail = true;
  await fireEvent(findButton(page.byId("history"), "取消预约"), "click");
  assert.equal(backend.state.reservations[0].status, "CANCELLED");
  assert.equal(backend.state.calls.filter(call => /\/cancel$/.test(call.url)).length, 1);
  assert.match(page.byId("detail").textContent, /详情刷新失败：详情服务故障/);
  assert.match(page.byId("detail").textContent, /查询与刷新/);
  assert.match(page.byId("history-status").textContent, /取消成功，预约编号 5。/);
  assert.match(allText(page.byId("history")), /已取消/);

  failDetail = false;
  await fireEvent(page.byId("refresh"), "click");
  await waitFor(() => /已取消/.test(page.byId("detail").textContent), "detail retry");
  assert.doesNotMatch(page.byId("detail").textContent, /已预约/);
  assert.match(allText(page.byId("status-history")), /已取消/);
  assert.equal(backend.state.calls.filter(call => /\/cancel$/.test(call.url)).length, 1);
});

test("连续查看两条预约时，慢的旧详情响应不覆盖最后查看的记录", async () => {
  const base = { start_at: "2035-01-02T07:00:00Z", end_at: "2035-01-02T09:00:00Z" };
  const backend = createBackend({
    reservations: [
      { id: 11, seat_id: 103, status: "BOOKED", ...base },
      { id: 12, seat_id: 104, status: "CANCELLED", ...base },
    ],
  });
  let releaseFirst;
  let held = false;
  backend.state.intercept = async url => {
    if (!held && url === "/m1/reservations/11") {
      held = true;
      return new Promise(resolve => { releaseFirst = () => resolve(undefined); });
    }
    return null;
  };
  const page = launch(backend.fetcher);
  await waitUntilReady(page);
  const items = page.byId("history").children;
  assert.equal(items.length, 2);
  const viewingFirst = fireEvent(findButton(items[0], "查看详情"), "click");
  await waitFor(() => held, "first detail pending");
  await fireEvent(findButton(items[1], "查看详情"), "click");
  assert.match(page.byId("detail").textContent, /预约 12/);
  assert.match(page.byId("detail").textContent, /已取消/);
  assert.equal(page.byId("status-history").children.length, 1);
  releaseFirst();
  await viewingFirst;
  await flush(); await flush();
  assert.match(page.byId("detail").textContent, /预约 12/);
  assert.doesNotMatch(page.byId("detail").textContent, /预约 11/);
  assert.match(page.byId("detail").textContent, /已取消/);
  assert.equal(page.byId("status-history").children.length, 1);
});

test("跨教室再约会同步原教室、容量、报修入口和摘要，并清掉旧教室网格与筛选", async () => {
  const b201Seats = Array.from({ length: 12 }, (_, index) => ({
    id: 201 + index,
    room_id: 5,
    label: String(index + 1).padStart(2, "0"),
    location: "B201 靠窗",
    has_power: index < 4,
  }));
  const backend = createBackend({
    rooms: [{ id: 4, name: "A101", capacity: 40 }, { id: 5, name: "B201", capacity: 36 }],
    seats: [...defaultSeats(), ...b201Seats],
    reservations: [{
      id: 31, seat_id: 203, status: "CANCELLED",
      start_at: "2035-01-02T07:00:00Z", end_at: "2035-01-02T09:00:00Z",
    }],
  });
  const page = launch(backend.fetcher);
  await waitUntilReady(page);
  assert.equal(page.byId("room").value, "4");
  page.byId("booking-date").value = "2035-01-02";
  page.byId("start-hour").value = "15";
  page.byId("duration-hours").value = "2";
  page.byId("power-only").checked = true;
  await fireEvent(page.byId("search"), "input", { target: page.byId("power-only") });
  await fireEvent(page.byId("search"), "submit", { submitter: page.byId("search").submitButton });
  await waitFor(() => page.byId("search-status").textContent === "符合筛选条件 4 个，可预约 4 个。",
    "A101 filtered results");
  assert.equal(page.byId("seats").children.length, 4);
  assert.equal(page.byId("capacity").textContent, "可容纳 40 人");
  const a101Calls = () => backend.state.calls.filter(call => call.url.startsWith("/m1/rooms/4/seats?")).length;
  const a101Before = a101Calls();

  await fireEvent(findButton(page.byId("history").children[0], "再约此座位"), "click");
  assert.equal(page.byId("room").value, "5");
  assert.equal(page.byId("capacity").textContent, "可容纳 36 人");
  assert.match(page.byId("repair-link").href, /room_id=5/);
  assert.equal(page.byId("power-only").checked, false);
  assert.equal(page.byId("seats").children.length, 0);
  assert.equal(page.byId("room-stage").hidden, true);
  assert.match(page.byId("search-status").textContent, /已切换到原预约教室 B201/);
  assert.equal(page.byId("confirmation").hidden, false);
  assert.equal(page.byId("summary").textContent,
    "再次预约该座位：B201 · 03 号座位，北京时间 2035-01-02 15:00 至 17:00");
  assert.equal(page.byId("time-preview").textContent,
    "已选时段：北京时间 2035-01-02 15:00 至 17:00");
  assert.equal(a101Calls(), a101Before);

  page.byId("booking-date").value = "2035-01-03";
  await fireEvent(page.byId("search"), "input", { target: page.byId("booking-date") });
  assert.equal(page.byId("room").value, "5");
  assert.equal(page.byId("confirmation").hidden, false);
  assert.match(page.byId("summary").textContent,
    /再次预约该座位：B201 · 03 号座位，北京时间 2035-01-03 15:00 至 17:00/);

  const beforeSubmit = backend.state.calls.length;
  await fireEvent(page.byId("confirmation"), "submit", { submitter: new Element("button") });
  const rebookCall = backend.state.calls.slice(beforeSubmit)
    .find(call => call.url === "/m1/reservations/31/rebook");
  assert.ok(rebookCall);
  assert.deepEqual(JSON.parse(rebookCall.options.body), {
    start_at: "2035-01-03T15:00:00+08:00",
    end_at: "2035-01-03T17:00:00+08:00",
  });
  assert.equal(backend.state.reservations.at(-1).seat_id, 203);
  assert.match(page.byId("booking-status").textContent, /再约成功，新预约编号 32/);
  assert.equal(page.byId("room").value, "5");
  assert.equal(page.byId("seats").children.length, 0);
  assert.equal(a101Calls(), a101Before);

  await fireEvent(page.byId("search"), "submit", { submitter: page.byId("search").submitButton });
  await waitFor(() => page.byId("search-status").textContent === "共 12 个座位，11 个可预约。",
    "B201 results after rebook");
  const seatCalls = backend.state.calls.filter(call => call.url.startsWith("/m1/rooms/5/seats?"));
  assert.ok(seatCalls.length >= 1);
  assert.equal(page.byId("seats").children.length, 12);
});

test("跨教室再约时迟到的旧教室查询不会回填，摘要和最终预约仍指向原记录", async () => {
  const b201Seats = Array.from({ length: 12 }, (_, index) => ({
    id: 201 + index,
    room_id: 5,
    label: String(index + 1).padStart(2, "0"),
    location: "B201 靠窗",
    has_power: index < 4,
  }));
  const backend = createBackend({
    rooms: [{ id: 4, name: "A101", capacity: 40 }, { id: 5, name: "B201", capacity: 36 }],
    seats: [...defaultSeats(), ...b201Seats],
    reservations: [{
      id: 31, seat_id: 203, status: "CANCELLED",
      start_at: "2035-01-02T07:00:00Z", end_at: "2035-01-02T09:00:00Z",
    }],
  });
  let releaseOld;
  let held = false;
  backend.state.intercept = async url => {
    if (!held && url.startsWith("/m1/rooms/4/seats?")) {
      held = true;
      return new Promise(resolve => { releaseOld = () => resolve(undefined); });
    }
    return null;
  };
  const page = launch(backend.fetcher);
  await waitUntilReady(page);
  page.byId("booking-date").value = "2035-01-02";
  page.byId("start-hour").value = "15";
  page.byId("duration-hours").value = "2";
  await fireEvent(page.byId("search"), "submit", { submitter: page.byId("search").submitButton });
  await waitFor(() => held, "A101 query pending");
  await fireEvent(findButton(page.byId("history").children[0], "再约此座位"), "click");
  assert.equal(page.byId("room").value, "5");
  assert.equal(page.byId("seats").children.length, 0);
  assert.match(page.byId("search-status").textContent, /已切换到原预约教室 B201/);
  assert.match(page.byId("summary").textContent, /再次预约该座位：B201 · 03 号座位/);
  assert.equal(backend.state.calls.filter(call => call.url.startsWith("/m1/rooms/5/seats?")).length, 0);

  releaseOld();
  await waitFor(() => page.byId("search").submitButton.disabled === false, "old query settled");
  assert.equal(page.byId("seats").children.length, 0);
  assert.match(page.byId("search-status").textContent, /已切换到原预约教室 B201/);
  assert.equal(page.byId("confirmation").hidden, false);

  await fireEvent(page.byId("confirmation"), "submit", { submitter: new Element("button") });
  const rebookCall = backend.state.calls.find(call => call.url === "/m1/reservations/31/rebook");
  assert.ok(rebookCall);
  assert.equal(backend.state.reservations.at(-1).seat_id, 203);
  assert.match(page.byId("booking-status").textContent, /再约成功，新预约编号 32/);
});

test("授权未确认前不读取数据也不绑定页面操作", async () => {
  let resolveGate;
  let calls = 0;
  const gate = {
    whenAuthorized: () => new Promise(resolve => { resolveGate = resolve; }),
  };
  const page = launch(async () => { calls += 1; throw new Error("should not fetch"); }, { gate });
  await flush();
  await flush();
  assert.equal(calls, 0);
  assert.equal(page.byId("search").submitButton.disabled, false);
  assert.equal(page.byId("history").children.length, 0);
  assert.equal(page.intervals.length, 0);
  resolveGate(null);
  await flush();
  await flush();
  assert.equal(calls, 0);
  assert.equal(page.byId("history").children.length, 0);
});
