/* Shared navigation for the homepage and G2 pages. API permissions remain authoritative. */
(function () {
  "use strict";

  var mount = document.querySelector("[data-site-shell]");
  if (!mount) return;

  var links = [
    { href: "/", label: "首页" },
    { href: "/m1/booking", label: "预约座位" },
    { href: "/m2/apply", label: "教室申请", permission: "room:apply" },
    { href: "/m2/approve", label: "审批台", permission: "room:approve" },
    { href: "/m3/report", label: "设施报修", permission: "repair:report" },
    { href: "/m1/operations", label: "自习室运营", permission: "m1:operate" },
    { href: "/d/spaces/admin", label: "空间管理", role: "admin" },
    { href: "/m2/auth/roles/page", label: "角色权限", role: "admin" },
    { href: "/m2/audit", label: "操作审计", role: "admin" }
  ];

  function element(tag, className, content) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (content) node.textContent = content;
    return node;
  }

  var shell = element("div", "site-shell");
  var brand = element("a", "site-shell__brand", "校园资源服务");
  brand.href = "/";
  var nav = element("nav", "site-shell__nav");
  nav.setAttribute("aria-label", "主导航");
  var account = element("div", "site-shell__account");
  var status = element("span", "site-shell__status", "正在确认账号…");
  status.setAttribute("role", "status");
  account.appendChild(status);
  shell.append(brand, nav, account);
  mount.appendChild(shell);

  function allowed(item, identity) {
    if (item.role) return Boolean(identity && identity.roles && identity.roles.indexOf(item.role) >= 0);
    if (item.permission) return Boolean(identity && identity.permissions && identity.permissions.indexOf(item.permission) >= 0);
    return true;
  }

  function showHomeEntries(identity) {
    document.querySelectorAll("[data-requires-permission]").forEach(function (node) {
      node.hidden = !identity || !identity.permissions ||
        identity.permissions.indexOf(node.dataset.requiresPermission) < 0;
    });
    document.querySelectorAll("[data-requires-role]").forEach(function (node) {
      node.hidden = !identity || !identity.roles ||
        identity.roles.indexOf(node.dataset.requiresRole) < 0;
    });
    document.querySelectorAll("[data-requires-any]").forEach(function (node) {
      var expected = node.dataset.requiresAny.split(/\s+/);
      node.hidden = !identity || !identity.permissions ||
        !expected.some(function (permission) { return identity.permissions.indexOf(permission) >= 0; });
    });
    var homeLogin = document.getElementById("home-login-link");
    if (homeLogin) {
      homeLogin.hidden = Boolean(identity);
      homeLogin.parentElement.hidden = Boolean(identity);
    }
  }

  function render(identity, failed) {
    nav.replaceChildren();
    account.replaceChildren(status);
    links.forEach(function (item) {
      if (!allowed(item, identity)) return;
      var anchor = element("a", "", item.label);
      anchor.href = item.href;
      if (location.pathname === item.href) anchor.setAttribute("aria-current", "page");
      nav.appendChild(anchor);
    });
    showHomeEntries(identity);
    if (!identity) {
      status.textContent = failed ? "暂无法确认账号" : "未登录";
      var login = element("a", "", "登录");
      login.href = "/m2/login";
      account.appendChild(login);
      return;
    }

    status.textContent = identity.display_name || identity.username;
    var switchAccount = element("a", "", "切换账号");
    switchAccount.href = "/m2/login";
    var logout = element("button", "", "退出");
    logout.type = "button";
    logout.addEventListener("click", function () {
      logout.disabled = true;
      status.textContent = "正在退出…";
      fetch("/m2/auth/logout", { method: "POST", credentials: "same-origin" })
        .then(function (response) {
          if (!response.ok) throw new Error("退出失败");
          location.assign("/");
        })
        .catch(function () {
          status.textContent = "退出失败，请重试";
          logout.disabled = false;
        });
    });
    account.append(switchAccount, logout);
  }

  render(null, false);
  fetch("/m2/auth/me", { credentials: "same-origin", cache: "no-store" })
    .then(function (response) {
      if (response.status === 401) return null;
      if (!response.ok) throw new Error("账号查询失败");
      return response.json();
    })
    .then(function (identity) { render(identity, false); })
    .catch(function () { render(null, true); });
})();
