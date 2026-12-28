/* Shared login gate, navigation and account state. API permissions remain authoritative. */
(function (root, factory) {
  "use strict";

  var api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof window !== "undefined" && typeof document !== "undefined") {
    window.SiteShell = api.createSiteShell(document, window, window.fetch.bind(window));
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var LOGIN_PATH = "/m2/login";

  var NAV_LINKS = [
    { href: "/", label: "首页" },
    { href: "/m1/booking", label: "预约座位" },
    { href: "/m2/apply", label: "教室申请", permission: "room:apply" },
    { href: "/m2/approve", label: "审批台", permission: "room:approve" },
    { href: "/m3/report", label: "设施报修", permission: "repair:report" },
    { href: "/m3/my-orders", label: "我的工单", permission: "repair:read_own" },
    { href: "/m3/dispatch", label: "管理派单", permission: "repair:assign" },
    { href: "/m3/assigned", label: "我受理的工单", permission: "repair:read_assigned" },
    { href: "/m3/escalations", label: "超时升级记录", permission: "repair:assign" },
    { href: "/m1/operations", label: "自习室运营", permission: "m1:operate" },
    { href: "/d/spaces/admin", label: "空间管理", role: "admin" },
    { href: "/m2/auth/roles/page", label: "角色权限", role: "admin" },
    { href: "/m2/audit", label: "操作审计", role: "admin" }
  ];

  var PAGE_RULES = [
    { path: "/", anyAuthenticated: true },
    { path: "/m1/booking", anyAuthenticated: true },
    { path: "/m1/operations", permissions: ["m1:operate"] },
    { path: "/m1/repair", permissions: ["repair:report"] },
    { path: "/m2/apply", permissions: ["room:apply"] },
    { path: "/m2/approve", permissions: ["room:approve"] },
    { path: "/m3/report", permissions: ["repair:report"] },
    { path: "/m3/my-orders", permissions: ["repair:read_own"] },
    { path: "/m3/dispatch", permissions: ["repair:assign"] },
    { path: "/m3/assigned", permissions: ["repair:read_assigned"] },
    { path: "/m3/escalations", permissions: ["repair:assign"] },
    { path: "/m2/auth/roles/page", roles: ["admin"] },
    { path: "/m2/audit", roles: ["admin"] },
    { path: "/d/spaces/admin", roles: ["admin"] }
  ];
  var DETAIL_PERMISSIONS = ["repair:read_own", "repair:read_assigned", "repair:assign"];
  var DETAIL_PARAMETERS = ["from"];
  var DETAIL_SOURCES = ["dispatch", "assigned", "escalations", "report"];

  function makeElement(doc, tag, className, content) {
    var node = doc.createElement(tag);
    if (className) node.className = className;
    if (content !== undefined) node.textContent = content;
    return node;
  }

  function hasPermission(identity, code) {
    return Boolean(identity && Array.isArray(identity.permissions) && identity.permissions.indexOf(code) >= 0);
  }

  function hasRole(identity, role) {
    return Boolean(identity && Array.isArray(identity.roles) && identity.roles.indexOf(role) >= 0);
  }

  function validIdentity(identity) {
    return Boolean(identity) && typeof identity === "object" &&
      typeof identity.username === "string" && identity.username.length > 0 &&
      Array.isArray(identity.roles) && identity.roles.every(function (role) { return typeof role === "string"; }) &&
      Array.isArray(identity.permissions) &&
      identity.permissions.every(function (permission) { return typeof permission === "string"; });
  }

  function pageRuleFor(pathname) {
    for (var index = 0; index < PAGE_RULES.length; index += 1) {
      if (PAGE_RULES[index].path === pathname) return PAGE_RULES[index];
    }
    if (/^\/m3\/orders\/[1-9]\d*$/.test(pathname)) {
      return { path: pathname, permissionsAny: DETAIL_PERMISSIONS.slice() };
    }
    return null;
  }

  function canAccess(rule, identity) {
    if (!rule) return false;
    if (!identity) return false;
    if (rule.roles && !rule.roles.every(function (role) { return hasRole(identity, role); })) return false;
    if (rule.permissions && !rule.permissions.every(function (code) { return hasPermission(identity, code); })) {
      return false;
    }
    if (rule.permissionsAny && !rule.permissionsAny.some(function (code) {
      return hasPermission(identity, code);
    })) return false;
    return true;
  }

  function allowedLink(item, identity) {
    if (item.role) return hasRole(identity, item.role);
    if (item.permission) return hasPermission(identity, item.permission);
    return true;
  }

  function sameIdentity(left, right) {
    if (!left || !right) return false;
    return left.username === right.username &&
      JSON.stringify(left.roles || []) === JSON.stringify(right.roles || []) &&
      JSON.stringify(left.permissions || []) === JSON.stringify(right.permissions || []);
  }

  function safeNext(raw, identity, origin) {
    if (typeof raw !== "string" || raw.length === 0 || raw.length > 2048) return null;
    if (raw.charAt(0) !== "/" || raw.charAt(1) === "/") return null;
    if (/[\\\u0000-\u001f\u007f]/.test(raw)) return null;
    var url;
    try {
      url = new URL(raw, origin);
    } catch (_) {
      return null;
    }
    if (url.origin !== origin || url.username || url.password || url.hash) return null;
    var path = url.pathname;
    if (path === LOGIN_PATH) return null;
    var rule = pageRuleFor(path);
    if (!rule || !canAccess(rule, identity)) return null;
    var allowed = [];
    if (path === "/m1/repair") allowed = ["room_id"];
    if (/^\/m3\/orders\/[1-9]\d*$/.test(path)) allowed = DETAIL_PARAMETERS;
    var keys = [];
    url.searchParams.forEach(function (_value, key) {
      if (keys.indexOf(key) < 0) keys.push(key);
    });
    for (var index = 0; index < keys.length; index += 1) {
      if (allowed.indexOf(keys[index]) < 0) return null;
      if (url.searchParams.getAll(keys[index]).length !== 1) return null;
    }
    var query = new URLSearchParams();
    for (var allowedIndex = 0; allowedIndex < allowed.length; allowedIndex += 1) {
      var name = allowed[allowedIndex];
      if (!url.searchParams.has(name)) continue;
      var value = url.searchParams.get(name);
      if (name === "room_id" && !/^[1-9]\d{0,18}$/.test(value)) return null;
      if (name === "from" && DETAIL_SOURCES.indexOf(value) < 0) return null;
      query.set(name, value);
    }
    var queryText = query.toString();
    return path + (queryText ? "?" + queryText : "");
  }

  function destinationAfterLogin(identity, search, referrer, origin) {
    var query = new URLSearchParams(search || "");
    if (query.has("next")) {
      var values = query.getAll("next");
      if (values.length !== 1) return "/";
      return safeNext(values[0], identity, origin) || "/";
    }
    if (referrer) {
      try {
        var previous = new URL(referrer);
        if (previous.origin === origin) {
          return safeNext(previous.pathname + previous.search, identity, origin) || "/";
        }
      } catch (_) {
        return "/";
      }
    }
    return "/";
  }

  function createSiteShell(doc, win, fetcher) {
    var docEl = doc.documentElement;
    var loc = win.location;
    var pathname = loc.pathname || "/";
    var isLoginPage = pathname === LOGIN_PATH;
    var rule = pageRuleFor(pathname);
    var mount = doc.querySelector("[data-site-shell]");
    var gate = doc.querySelector("[data-auth-gate]");
    var state = "pending";
    var identity = null;
    var cleared = false;
    var checkId = 0;
    var loggingOut = false;
    var logoutError = "";
    var authorizedSettled = false;
    var authorizedResolve;
    var authorized = new Promise(function (resolve) { authorizedResolve = resolve; });

    if (!gate && !isLoginPage) {
      gate = makeElement(doc, "div", "site-auth-gate", "正在确认登录状态…");
      gate.setAttribute("data-auth-gate", "");
      gate.setAttribute("role", "status");
      if (doc.body && doc.body.append) doc.body.append(gate);
    }

    function settleAuthorized(value) {
      if (authorizedSettled) return;
      authorizedSettled = true;
      authorizedResolve(value);
    }

    function setAuthState(value) {
      if (docEl && docEl.dataset) docEl.dataset.siteAuth = value;
    }

    function displayName(value) {
      return value && typeof value.display_name === "string" && value.display_name
        ? value.display_name : (value && value.username) || "";
    }

    function requirementText(currentRule) {
      if (!currentRule) return "";
      if (currentRule.permissions) return currentRule.permissions.join("、");
      if (currentRule.permissionsAny) return currentRule.permissionsAny.join("、");
      if (currentRule.roles) return "管理员角色 " + currentRule.roles.join("、");
      return "";
    }

    function loginUrlWithNext() {
      var target = loc.pathname + (loc.search || "");
      return LOGIN_PATH + "?next=" + encodeURIComponent(target);
    }

    function redirectToLogin() {
      var target = loginUrlWithNext();
      if (loc.replace) loc.replace(target);
      else loc.assign(target);
    }

    function showGate(children) {
      if (!gate) return;
      gate.hidden = false;
      gate.replaceChildren.apply(gate, children);
    }

    function showGateMessage(message) {
      showGate([makeElement(doc, "p", "site-auth-gate__message", message)]);
    }

    function showGateError() {
      var message = makeElement(doc, "p", "site-auth-gate__message", "无法确认登录状态，请检查网络后重试。");
      var retryButton = makeElement(doc, "button", "site-auth-gate__action", "重新确认登录状态");
      retryButton.type = "button";
      retryButton.addEventListener("click", retry);
      showGate([message, retryButton]);
    }

    function showForbiddenGate(changed, detail) {
      var required = requirementText(rule);
      var text = changed
        ? "当前账号的权限已变化，已不能访问此页面。"
        : "当前账号没有访问此页面的权限。";
      if (required) text += "需要 " + required + "。";
      if (detail) text += " " + detail;
      var message = makeElement(doc, "p", "site-auth-gate__message", text);
      var actions = makeElement(doc, "div", "site-auth-gate__actions");
      var home = makeElement(doc, "a", "", "返回首页");
      home.href = "/";
      var switchAccount = makeElement(doc, "a", "", "切换账号");
      switchAccount.href = loginUrlWithNext();
      actions.append(home, switchAccount);
      showGate([message, actions]);
    }

    function showEntries(currentIdentity) {
      doc.querySelectorAll("[data-requires-permission]").forEach(function (node) {
        node.hidden = !hasPermission(currentIdentity, node.dataset.requiresPermission);
      });
      doc.querySelectorAll("[data-requires-role]").forEach(function (node) {
        node.hidden = !hasRole(currentIdentity, node.dataset.requiresRole);
      });
      doc.querySelectorAll("[data-requires-any]").forEach(function (node) {
        var expected = (node.dataset.requiresAny || "").split(/\s+/).filter(Boolean);
        node.hidden = !expected.some(function (code) { return hasPermission(currentIdentity, code); });
      });
      var homeLogin = doc.getElementById("home-login-link");
      if (homeLogin) {
        homeLogin.hidden = Boolean(currentIdentity);
        if (homeLogin.parentElement) homeLogin.parentElement.hidden = Boolean(currentIdentity);
      }
    }

    function renderShell() {
      if (!mount) return;
      var shell = makeElement(doc, "div", "site-shell");
      var brand = makeElement(doc, "a", "site-shell__brand", "校园资源服务");
      brand.href = "/";
      var nav = makeElement(doc, "nav", "site-shell__nav");
      nav.setAttribute("aria-label", "主导航");
      var account = makeElement(doc, "div", "site-shell__account");
      if (!isLoginPage && identity) {
        NAV_LINKS.forEach(function (item) {
          if (!allowedLink(item, identity)) return;
          var anchor = makeElement(doc, "a", "", item.label);
          anchor.href = item.href;
          if (pathname === item.href) anchor.setAttribute("aria-current", "page");
          nav.append(anchor);
        });
      }
      var status = makeElement(doc, "span", "site-shell__status");
      status.setAttribute("role", "status");
      account.append(status);

      if (isLoginPage) {
        if (state === "pending") {
          status.textContent = "正在确认登录状态…";
        } else if (state === "error") {
          status.textContent = "暂无法确认当前登录状态";
          var retryButton = makeElement(doc, "button", "", "重试");
          retryButton.type = "button";
          retryButton.addEventListener("click", retry);
          account.append(retryButton);
        } else if (!identity) {
          status.textContent = "未登录";
        } else {
          status.textContent = "当前已登录：" + displayName(identity);
          account.append(makeElement(doc, "span", "site-shell__note", "可在下方登录其他账号切换账号。"));
          var loginHome = makeElement(doc, "a", "", "返回首页");
          loginHome.href = "/";
          account.append(loginHome, logoutButton("退出当前账号"));
        }
      } else if (!identity) {
        status.textContent = loggingOut ? "正在退出…" : "未登录";
      } else {
        status.textContent = loggingOut ? "正在退出…" : displayName(identity);
        if (logoutError) account.append(makeElement(doc, "span", "site-shell__error", logoutError));
        var switchAccount = makeElement(doc, "a", "", "切换账号");
        switchAccount.href = loginUrlWithNext();
        account.append(switchAccount, logoutButton("退出"));
      }
      shell.append(brand, nav, account);
      mount.replaceChildren(shell);
    }

    function logoutButton(text) {
      var button = makeElement(doc, "button", "", text);
      button.type = "button";
      button.disabled = loggingOut;
      button.addEventListener("click", logout);
      return button;
    }

    function requestIdentity() {
      var pending;
      try {
        pending = fetcher("/m2/auth/me", { credentials: "same-origin", cache: "no-store" });
      } catch (_) {
        return Promise.resolve({ status: "error" });
      }
      return Promise.resolve(pending).then(function (response) {
        if (!response) return { status: "error" };
        if (response.status === 401) return { status: "anonymous" };
        if (!response.ok) return { status: "error" };
        return Promise.resolve().then(function () { return response.json(); }).then(function (payload) {
          return validIdentity(payload) ? { status: "identity", identity: payload } : { status: "error" };
        }, function () { return { status: "error" }; });
      }, function () {
        return { status: "error" };
      });
    }

    function handleLoginResult(result) {
      if (result.status === "identity") {
        identity = result.identity;
        state = "authenticated";
        setAuthState("public");
        renderShell();
        settleAuthorized(identity);
      } else if (result.status === "anonymous") {
        identity = null;
        state = "anonymous";
        setAuthState("public");
        renderShell();
        settleAuthorized(null);
      } else {
        state = "error";
        setAuthState("public");
        renderShell();
      }
    }

    function hideGate() {
      if (!gate) return;
      gate.hidden = true;
      gate.replaceChildren();
    }

    function handlePageResult(result) {
      if (result.status === "identity") {
        identity = result.identity;
        if (!rule || canAccess(rule, identity)) {
          state = "authenticated";
          setAuthState("ready");
          hideGate();
          renderShell();
          showEntries(identity);
          settleAuthorized(identity);
        } else {
          state = "forbidden";
          setAuthState("forbidden");
          showForbiddenGate();
          settleAuthorized(null);
        }
      } else if (result.status === "anonymous") {
        identity = null;
        state = "anonymous";
        setAuthState("pending");
        showGateMessage("未登录，正在前往登录页…");
        settleAuthorized(null);
        redirectToLogin();
      } else {
        state = "error";
        setAuthState("error");
        showGateError();
      }
    }

    function loadIdentity() {
      var current = ++checkId;
      state = "pending";
      if (isLoginPage) {
        renderShell();
      } else {
        setAuthState("pending");
        showGateMessage("正在确认登录状态…");
      }
      requestIdentity().then(function (result) {
        if (current !== checkId) return;
        if (isLoginPage) handleLoginResult(result);
        else handlePageResult(result);
      });
    }

    function retry() {
      if (state === "pending") return;
      logoutError = "";
      loadIdentity();
    }

    function removePrivateDom() {
      if (mount) mount.replaceChildren();
      var main = doc.querySelector("main");
      if (main && !isLoginPage) {
        var keep = [];
        var children = main.children || [];
        for (var index = 0; index < children.length; index += 1) {
          var child = children[index];
          if (child && child.hasAttribute && child.hasAttribute("data-site-shell")) keep.push(child);
        }
        if (typeof main.replaceChildren === "function") main.replaceChildren.apply(main, keep);
      }
    }

    function clearPrivateDom(message) {
      cleared = true;
      setAuthState("pending");
      showGateMessage(message || "正在确认登录状态…");
      removePrivateDom();
    }

    function showPermissionChangedGate(detail) {
      cleared = true;
      removePrivateDom();
      state = "forbidden";
      setAuthState("forbidden");
      showForbiddenGate(true, detail);
    }

    function hardReload() {
      if (loc.reload) loc.reload();
      else loc.assign(loc.pathname + (loc.search || ""));
    }

    function revalidate(force) {
      if (isLoginPage) return;
      if (!force && state !== "authenticated" && state !== "forbidden") return;
      var current = ++checkId;
      requestIdentity().then(function (result) {
        if (current !== checkId) return;
        if (result.status === "anonymous") {
          identity = null;
          state = "anonymous";
          clearPrivateDom("登录状态已失效，正在前往登录页…");
          redirectToLogin();
          return;
        }
        if (result.status === "error") return;
        var next = result.identity;
        if (!identity || next.username !== identity.username) {
          clearPrivateDom("正在确认登录状态…");
          hardReload();
          return;
        }
        var changed = !sameIdentity(identity, next);
        identity = next;
        if (state === "authenticated") {
          if (rule && !canAccess(rule, identity)) {
            showPermissionChangedGate();
            return;
          }
          if (changed) {
            renderShell();
            showEntries(identity);
          }
        } else if (state === "forbidden") {
          if (!rule || canAccess(rule, identity)) {
            cleared = true;
            setAuthState("pending");
            hardReload();
          }
        }
      });
    }

    function refreshIdentity(detail) {
      var current = ++checkId;
      return requestIdentity().then(function (result) {
        if (current !== checkId) return identity;
        if (result.status === "identity") {
          var next = result.identity;
          if (identity && next.username !== identity.username) {
            identity = next;
            clearPrivateDom("正在确认登录状态…");
            hardReload();
            return identity;
          }
          identity = next;
          if (state === "authenticated") {
            if (rule && !canAccess(rule, identity)) {
              showPermissionChangedGate(detail);
              return identity;
            }
            renderShell();
            showEntries(identity);
          } else if (state === "forbidden") {
            if (!rule || canAccess(rule, identity)) {
              cleared = true;
              setAuthState("pending");
              hardReload();
            }
          }
          return identity;
        }
        if (result.status === "anonymous" && !isLoginPage) {
          identity = null;
          state = "anonymous";
          clearPrivateDom("登录状态已失效，正在前往登录页…");
          redirectToLogin();
        }
        return null;
      });
    }

    function logout() {
      if (loggingOut) return;
      loggingOut = true;
      logoutError = "";
      renderShell();
      var pending;
      try {
        pending = fetcher("/m2/auth/logout", { method: "POST", credentials: "same-origin" });
      } catch (_) {
        pending = Promise.reject(_);
      }
      Promise.resolve(pending).then(function (response) {
        if (!response || !response.ok) throw new Error("logout failed");
        loggingOut = false;
        identity = null;
        if (isLoginPage) {
          state = "anonymous";
          setAuthState("public");
          renderShell();
          return;
        }
        state = "anonymous";
        clearPrivateDom("已退出登录，正在前往登录页…");
        if (loc.replace) loc.replace(LOGIN_PATH);
        else loc.assign(LOGIN_PATH);
      }).catch(function () {
        loggingOut = false;
        logoutError = "退出失败，请重试";
        renderShell();
      });
    }

    loadIdentity();
    if (win.addEventListener) {
      win.addEventListener("pageshow", function (event) {
        if (event.persisted) revalidate(true);
      });
    }
    if (doc.addEventListener) {
      doc.addEventListener("visibilitychange", function () {
        if (doc.visibilityState === "visible") revalidate(false);
      });
    }

    return {
      whenAuthorized: function () { return authorized; },
      destinationAfterLogin: function (identityValue) {
        return destinationAfterLogin(identityValue, loc.search || "", doc.referrer || "",
          loc.origin || win.location.origin);
      },
      identity: function () { return identity; },
      can: function (code) { return hasPermission(identity, code); },
      hasRole: function (role) { return hasRole(identity, role); },
      state: function () { return state; },
      refreshIdentity: refreshIdentity,
      retry: retry,
      logout: logout
    };
  }

  return {
    NAV_LINKS: NAV_LINKS,
    PAGE_RULES: PAGE_RULES,
    hasPermission: hasPermission,
    hasRole: hasRole,
    canAccess: canAccess,
    allowedLink: allowedLink,
    pageRuleFor: pageRuleFor,
    safeNext: safeNext,
    destinationAfterLogin: destinationAfterLogin,
    createSiteShell: createSiteShell
  };
});
