/* G2 页面脚本：只通过公开 JSON 接口读写，不直接拼 SQL、不依赖任何前端框架。 */
(function () {
  "use strict";

  var STATUS_TEXT = {
    PENDING_L1: "待一级审批",
    PENDING_L2: "待二级审批",
    APPROVED: "已通过",
    REJECTED: "已驳回",
    REVOKED: "已撤销",
    CANCELLED: "已取消"
  };
  var TIME_UNAVAILABLE = "时间不可用";
  var beijingFormat = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23"
  });

  function feedback(element, message, kind) {
    if (!element) return;
    element.textContent = message;
    element.dataset.kind = kind || "";
  }

  function request(method, path, body) {
    var options = { method: method, headers: { Accept: "application/json" }, credentials: "same-origin" };
    if (body !== undefined) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    return fetch(path, options).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (payload) {
        if (!response.ok) {
          var error = new Error(payload.message || "请求失败（" + response.status + "）");
          error.status = response.status;
          error.code = payload.error || "";
          throw error;
        }
        return payload;
      });
    });
  }

  function beijingMoment(value) {
    // 接口统一返回带时区的 ISO 时间；只按 Asia/Shanghai 展示，不手工加减八小时。
    if (typeof value !== "string" || !/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value)) return null;
    var moment = new Date(value);
    if (Number.isNaN(moment.getTime())) return null;
    var parts = {};
    beijingFormat.formatToParts(moment).forEach(function (part) { parts[part.type] = part.value; });
    if (!parts.year || !parts.month || !parts.day || parts.hour === undefined || parts.minute === undefined) {
      return null;
    }
    return {
      date: parts.year + "-" + parts.month + "-" + parts.day,
      time: parts.hour + ":" + parts.minute
    };
  }

  function formatTimeRange(startAt, endAt) {
    var start = beijingMoment(startAt);
    var end = beijingMoment(endAt);
    if (!start || !end) return TIME_UNAVAILABLE;
    if (start.date === end.date) {
      return start.date + " " + start.time + "–" + end.time + "（北京时间）";
    }
    return start.date + " " + start.time + " 至 " + end.date + " " + end.time + "（北京时间）";
  }

  function describe(item) {
    return item.room.name + " · " + formatTimeRange(item.start_at, item.end_at) +
      " · " + (STATUS_TEXT[item.status] || item.status);
  }

  function badge(status) {
    var span = document.createElement("span");
    span.className = "badge";
    span.dataset.status = status;
    span.textContent = STATUS_TEXT[status] || status;
    return span;
  }

  function cell(row, text) {
    var td = document.createElement("td");
    td.textContent = text;
    row.appendChild(td);
    return td;
  }

  function localTime(item) {
    // 库里是 UTC，页面统一显示北京时间，不随浏览器时区变化。
    return formatTimeRange(item.start_at, item.end_at);
  }

  /* ---------- 登录页 ---------- */

  function destinationAfterLogin(identity) {
    var shell = window.SiteShell;
    if (shell && typeof shell.destinationAfterLogin === "function") {
      return shell.destinationAfterLogin(identity);
    }
    // 共享登录规则尚未加载时回到首页，不接受浏览器历史或外部地址推断目标。
    return "/";
  }

  function initLogin() {
    var form = document.getElementById("login-form");
    var note = document.getElementById("login-feedback");
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var data = new FormData(form);
      feedback(note, "正在登录…", "warn");
      request("POST", "/m2/auth/login", {
        username: data.get("username"),
        password: data.get("password")
      }).then(function (identity) {
        var target = destinationAfterLogin(identity);
        feedback(note, "登录成功，正在跳转…", "ok");
        window.location.assign(target);
      }).catch(function (error) {
        feedback(note, error.message, "bad");
      });
    });
  }

  /* ---------- 申请页 ---------- */

  function initApply(shell) {
    var form = document.getElementById("apply-form");
    var note = document.getElementById("apply-feedback");
    var select = document.getElementById("room-select");
    var loginRequired = document.getElementById("apply-login-required");
    var permissionRequired = document.getElementById("apply-permission-required");
    var table = document.querySelector("#mine-table tbody");
    var duration = form.elements.hours;
    var submit = form.querySelector('button[type="submit"]');
    var roomsReady = false;
    var policyReady = false;
    var accessDenied = false;
    var submitting = false;

    function showLoadError(error, prefix) {
      if (error.status === 401) {
        accessDenied = true;
        loginRequired.hidden = false;
        permissionRequired.hidden = true;
        table.innerHTML = "";
        syncSubmit();
        feedback(note, "", "");
      } else if (error.status === 403) {
        accessDenied = true;
        permissionRequired.hidden = false;
        loginRequired.hidden = true;
        table.innerHTML = "";
        syncSubmit();
        feedback(note, "", "");
        if (shell && typeof shell.refreshIdentity === "function") {
          shell.refreshIdentity("当前页面数据加载被拒绝：" + error.message + "。");
        }
      } else {
        feedback(note, prefix + error.message, "bad");
      }
    }

    function syncSubmit() {
      submit.disabled = submitting || accessDenied || !roomsReady || !policyReady;
    }

    request("GET", "/m2/rooms").then(function (payload) {
      payload.items.forEach(function (room) {
        var option = document.createElement("option");
        option.value = String(room.id);
        option.textContent = room.name + "（容量 " + room.capacity + " 人）";
        select.appendChild(option);
      });
      roomsReady = true;
      syncSubmit();
    }).catch(function (error) {
      showLoadError(error, "教室列表加载失败：");
    });

    request("GET", "/m2/booking-policy").then(function (policy) {
      var maximum = policy.max_booking_hours;
      if (!Number.isInteger(maximum) || maximum < 1 || maximum > 4) {
        throw new Error("预约时长策略响应无效");
      }
      var preferred = Number(duration.value) || 2;
      duration.replaceChildren();
      for (var hours = 1; hours <= maximum; hours += 1) {
        var option = document.createElement("option");
        option.value = String(hours);
        option.textContent = String(hours);
        duration.appendChild(option);
      }
      duration.value = String(Math.min(preferred, maximum));
      policyReady = true;
      syncSubmit();
    }).catch(function (error) {
      showLoadError(error, "预约时长策略加载失败：");
    });

    function loadMine() {
      request("GET", "/m2/applications").then(function (payload) {
        table.innerHTML = "";
        if (!payload.items.length) {
          var empty = document.createElement("tr");
          var td = document.createElement("td");
          td.colSpan = 6;
          td.className = "hint";
          td.textContent = "还没有申请记录。";
          empty.appendChild(td);
          table.appendChild(empty);
          return;
        }
        payload.items.forEach(function (item) {
          var row = document.createElement("tr");
          cell(row, item.room.name);
          cell(row, localTime(item));
          cell(row, item.purpose);
          var statusCell = cell(row, "");
          statusCell.appendChild(badge(item.status));
          cell(row, item.decision_note || "—");
          var actionCell = cell(row, "—");
          if (item.status === "PENDING_L1" || item.status === "PENDING_L2") {
            var cancelButton = document.createElement("button");
            cancelButton.type = "button";
            cancelButton.className = "danger";
            cancelButton.textContent = "撤销申请";
            cancelButton.addEventListener("click", function () {
              if (!window.confirm("确定撤销这条待审批申请吗？")) return;
              cancelButton.disabled = true;
              feedback(note, "正在撤销申请…", "warn");
              request("POST", "/m2/applications/" + item.id + "/cancel").then(function () {
                feedback(note, "申请已撤销。", "ok");
                loadMine();
              }).catch(function (error) {
                cancelButton.disabled = false;
                feedback(note, error.message, "bad");
                if (error.status === 403 && shell && typeof shell.refreshIdentity === "function") {
                  shell.refreshIdentity("刚才的撤销申请被拒绝：" + error.message + "。");
                }
              });
            });
            actionCell.textContent = "";
            actionCell.appendChild(cancelButton);
          }
          table.appendChild(row);
        });
      }).catch(function (error) {
        showLoadError(error, "我的申请加载失败：");
      });
    }

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      if (submitting) return;
      if (accessDenied) return;
      if (!roomsReady || !policyReady) {
        feedback(note, "教室或预约时长策略尚未加载，当前不能提交。", "bad");
        return;
      }
      var data = new FormData(form);
      var date = data.get("date");
      var hour = String(data.get("hour")).padStart(2, "0");
      var hours = Number(data.get("hours"));
      // 页面按 +08:00 提交，后端统一换算成 UTC 存储。
      var start = new Date(date + "T" + hour + ":00:00+08:00");
      var end = new Date(start.getTime() + hours * 3600 * 1000);
      function iso(moment) {
        return moment.toISOString().replace(/\.\d{3}Z$/, "Z");
      }
      submitting = true;
      syncSubmit();
      feedback(note, "正在提交…", "warn");
      request("POST", "/m2/applications", {
        room_id: Number(data.get("room")),
        start_at: iso(start),
        end_at: iso(end),
        purpose: String(data.get("purpose") || "").trim(),
        attendee_count: Number(data.get("attendees"))
      }).then(function (item) {
        feedback(note, "已提交，等待审批（" + describe(item) + "）", "ok");
        form.reset();
        submitting = false;
        syncSubmit();
        loadMine();
      }).catch(function (error) {
        submitting = false;
        if (error.status === 401) {
          accessDenied = true;
          loginRequired.hidden = false;
          permissionRequired.hidden = true;
          table.innerHTML = "";
          syncSubmit();
          feedback(note, "登录状态已失效，请重新登录后再提交。", "bad");
        } else if (error.status === 403) {
          accessDenied = true;
          permissionRequired.hidden = false;
          loginRequired.hidden = true;
          table.innerHTML = "";
          syncSubmit();
          var rejected = "提交被拒绝：" + error.message + "。当前账号已没有教室申请权限，提交已禁用。请联系管理员恢复权限后刷新页面。";
          feedback(note, rejected, "bad");
          if (shell && typeof shell.refreshIdentity === "function") shell.refreshIdentity(rejected);
        } else {
          syncSubmit();
          feedback(note, error.message, "bad");
        }
      });
    });

    loadMine();
  }

  /* ---------- 审批页 ---------- */

  function initApprove(shell) {
    var note = document.getElementById("approve-feedback");
    var table = document.querySelector("#pending-table tbody");

    function decide(item, approved) {
      var body = {};
      if (!approved) {
        var reason = window.prompt("请输入驳回理由（申请人可见）");
        if (!reason) {
          feedback(note, "已取消：驳回必须填写理由。", "warn");
          return;
        }
        body.note = reason;
      }
      var action = approved ? "approve" : "reject";
      feedback(note, "正在提交审批…", "warn");
      request("POST", "/m2/applications/" + item.id + "/" + action, body).then(function (updated) {
        var result = updated.status === "PENDING_L2" ? "一级审批通过，申请进入二级审批。" :
          updated.status === "APPROVED" ? "二级审批通过，申请已完成。" : "申请已驳回。";
        feedback(note, result + " " + describe(updated), "ok");
        load();
      }).catch(function (error) {
        if (error.status === 403) {
          feedback(note, "审批被拒绝：" + error.message + "。当前账号已没有审批权限，请联系管理员恢复后刷新页面。", "bad");
          if (shell && typeof shell.refreshIdentity === "function") {
            shell.refreshIdentity("刚才的审批被拒绝：" + error.message + "。");
          }
        } else {
          feedback(note, error.message, "bad");
        }
      });
    }

    function load() {
      request("GET", "/m2/applications/pending").then(function (payload) {
        table.innerHTML = "";
        if (!payload.items.length) {
          var empty = document.createElement("tr");
          var td = document.createElement("td");
          td.colSpan = 6;
          td.className = "hint";
          td.textContent = "没有待审批的申请。";
          empty.appendChild(td);
          table.appendChild(empty);
          return;
        }
        payload.items.forEach(function (item) {
          var row = document.createElement("tr");
          cell(row, item.applicant.display_name);
          cell(row, item.room.name);
          cell(row, localTime(item));
          cell(row, item.purpose + "（" + item.attendee_count + " 人）");
          var stage = cell(row, "");
          stage.appendChild(badge(item.status));
          if (item.status === "PENDING_L2" && item.decided_by_name) {
            var firstApprover = document.createElement("div");
            firstApprover.className = "hint";
            firstApprover.textContent = "一级审批人：" + item.decided_by_name;
            stage.appendChild(firstApprover);
          }
          var actions = document.createElement("td");
          var pass = document.createElement("button");
          pass.textContent = item.status === "PENDING_L1" ? "一级通过" : "二级通过";
          pass.addEventListener("click", function () { decide(item, true); });
          var reject = document.createElement("button");
          reject.textContent = item.status === "PENDING_L1" ? "一级驳回" : "二级驳回";
          reject.className = "danger";
          reject.style.marginLeft = ".4rem";
          reject.addEventListener("click", function () { decide(item, false); });
          actions.appendChild(pass);
          actions.appendChild(reject);
          row.appendChild(actions);
          table.appendChild(row);
        });
      }).catch(function (error) {
        if (error.status === 403) {
          table.innerHTML = "";
          feedback(note, "当前账号没有审批权限（缺少 room:approve）。", "bad");
          if (shell && typeof shell.refreshIdentity === "function") {
            shell.refreshIdentity("待审列表读取被拒绝：" + error.message + "。");
          }
        } else {
          feedback(note, "待审列表加载失败：" + error.message, "bad");
        }
      });
    }

    document.getElementById("refresh").addEventListener("click", load);
    load();
  }

  /* ---------- 按页面分发 ---------- */

  var exported = {
    formatTimeRange: formatTimeRange,
    describe: describe
  };
  if (typeof window !== "undefined") window.M2Page = exported;
  if (typeof module !== "undefined" && module.exports) module.exports = exported;
  if (typeof document !== "undefined") {
    document.addEventListener("DOMContentLoaded", function () {
      var page = document.body.dataset.page;
      if (page === "login") initLogin();
      if (page !== "apply" && page !== "approve") return;
      var shell = window.SiteShell;
      if (!shell || typeof shell.whenAuthorized !== "function") return;
      shell.whenAuthorized().then(function (identity) {
        if (!identity) return;
        if (page === "apply") initApply(shell);
        if (page === "approve") initApprove(shell);
      });
    });
  }
})();
