/* Chạy đồng bộ trong <head>: chọn theme trước khi vẽ (không nháy màu) + bộ icon SVG + CV() đọc biến CSS */
(function () {
  var t = null; try { t = localStorage.getItem("qc_theme"); } catch (e) {}
  if (t !== "light" && t !== "dark") t = matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", t);
  window.CV = function (n) { return getComputedStyle(document.documentElement).getPropertyValue("--" + n).trim(); };
  var P = {
    inspect: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/>',
    live: '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M8 12h.01M12 12h4"/>',
    history: '<path d="M4 6h16M4 12h16M4 18h10"/>',
    review: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
    stats: '<path d="M5 20V10M12 20V4M19 20v-7"/>',
    alerts: '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17h.01"/>',
    maint: '<path d="M3 12h3l2-6 4 12 3-9 2 3h4"/>',
    trace: '<circle cx="6" cy="6" r="2"/><circle cx="18" cy="6" r="2"/><circle cx="12" cy="18" r="2"/><path d="M6 8v3a3 3 0 003 3h6a3 3 0 003-3V8M12 14v2"/>',
    plan: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 10h18M8 5v14M13 14h5"/>',
    agents: '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"/>',
    settings: '<circle cx="12" cy="12" r="3"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6L7 7M17 17l1.4 1.4M18.4 5.6L17 7M7 17l-1.4 1.4"/>',
    glossary: '<path d="M5 4h11a3 3 0 013 3v13H8a3 3 0 01-3-3z"/><path d="M5 17a3 3 0 013-3h11M10 8h5"/>',
    chat: '<path d="M4 5h16v11H9l-5 4z"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.4 1.4M17.6 17.6L19 19M19 5l-1.4 1.4M6.4 17.6L5 19"/>',
    moon: '<path d="M20 14.5A8 8 0 019.5 4 8 8 0 1020 14.5z"/>',
    scale: '<path d="M12 4v16M6 20h12M5 7h14M5 7l-2 6a3 3 0 004 0zM19 7l-2 6a3 3 0 004 0z"/>',
    hand: '<path d="M8 12V6a1.5 1.5 0 013 0v5M11 11V4.5a1.5 1.5 0 013 0V11M14 11V6a1.5 1.5 0 013 0v7a6 6 0 01-6 6H10a5 5 0 01-4-2l-2-3 2-1 2 2"/>',
    cursor: '<path d="M5 4l6 15 2-6 6-2z"/>',
    home: '<path d="M4 11l8-7 8 7v9H4z"/><path d="M10 20v-6h4v6"/>',
    audit: '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h3"/>',
    about: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5h.01"/>',
    chev: '<path d="M6 9l6 6 6-6"/>',
    check: '<path d="M5 12l5 5 9-10"/>',
    download: '<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>',
    right: '<path d="M9 6l6 6-6 6"/>',
    logout: '<path d="M10 4H5v16h5M15 8l4 4-4 4M19 12H9"/>'
  };
  window.icon = function (n, s) {
    s = s || 18;
    return '<svg class="ic" width="' + s + '" height="' + s + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + (P[n] || P.inspect) + '</svg>';
  };
})();
