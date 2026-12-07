"use strict";
(() => {
  const destinations = {
    dispatch: { href: "/m3/dispatch", label: "管理派单" },
    assigned: { href: "/m3/assigned", label: "我受理的工单" },
    escalations: { href: "/m3/escalations", label: "超时升级记录" },
    report: { href: "/m3/report", label: "新建报修" },
  };
  const fallback = { href: "/m3/my-orders", label: "我的工单" };

  function recognizedDestination(search, referrer = "", origin = "") {
    const source = new URLSearchParams(search).get("from");
    if (Object.prototype.hasOwnProperty.call(destinations, source)) return destinations[source];
    if (!referrer || !origin) return null;
    try {
      const previous = new URL(referrer);
      if (previous.origin !== origin) return null;
      return Object.values(destinations).find(destination => destination.href === previous.pathname) || null;
    } catch (_) {
      return null;
    }
  }

  function returnDestination(search, referrer = "", origin = "") {
    return recognizedDestination(search, referrer, origin) || fallback;
  }

  function mountDetailNavigation(doc, search, referrer = "", origin = "") {
    const link = doc.getElementById("order-back-link");
    if (!link) return;
    const destination = recognizedDestination(search, referrer, origin);
    if (!destination) return; // 服务端渲染的返回入口仍然有效。
    link.href = destination.href;
    link.textContent = `← 返回${destination.label}`;
  }

  if (typeof module !== "undefined" && module.exports) module.exports = { returnDestination, mountDetailNavigation };
  else mountDetailNavigation(document, window.location.search, document.referrer, window.location.origin);
})();
