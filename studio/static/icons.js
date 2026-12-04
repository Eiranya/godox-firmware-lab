/* ============================================================================
 * 神牛密钥工坊 · 统一工业硬件线性 SVG 图标库（studio/static/icons.js）
 * 规范：24×24 网格，stroke="currentColor"，stroke-width="1.75"，圆角端点。
 * ========================================================================== */
(function () {
  'use strict';

  var PATHS = {
    // 品牌 / 设备类型
    bolt: '<path d="M13 2.5 5 13.5h6l-1 8 8.5-11h-6l.5-8Z"/>',
    flash: '<path d="M13 2.5 4.8 13.4h6.1l-1 8.1 8.3-11.1h-6.1l.9-7.9Z"/>',
    trigger: '<path d="M4.5 5.5a10 10 0 0 0 0 13M19.5 5.5a10 10 0 0 1 0 13"/><path d="M8 8.5a6 6 0 0 0 0 7M16 8.5a6 6 0 0 1 0 7"/><circle cx="12" cy="12" r="1.7"/>',
    receiver: '<rect x="6" y="7" width="12" height="13" rx="2"/><path d="M9 7V3.5M15 7V5M9.5 11.5h5M12 15.5h.01"/>',
    rf: '<path d="M2.5 12h3.5l2-6.5 4 13 3-8.5 2 2H21.5"/>',

    // 导航 / 工作区
    studio: '<rect x="4" y="4" width="16" height="16" rx="2.5"/><path d="M8.5 10h7M8.5 14h4.5M15.5 14h.01"/>',
    sim: '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M6.5 10.5h2.5l1.5-3 2 6 1.5-3h3.5M8.5 20.5h7M12 17v3.5"/>',
    tools: '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.7-3.7a6 6 0 0 1-7.9 7.9l-6.9 6.9a2.1 2.1 0 0 1-3-3l6.9-6.9a6 6 0 0 1 7.9-7.9l-3.7 3.7Z"/>',

    // 密钥 / 安全 / 状态
    key: '<circle cx="8" cy="12" r="3.5"/><path d="M11.5 12H20M16.5 12v3.2M19.5 12v2.2"/>',
    lock: '<rect x="5" y="11" width="14" height="9.5" rx="2"/><path d="M8 11V7.5a4 4 0 0 1 8 0V11M12 15v1.8"/>',
    unlock: '<rect x="5" y="11" width="14" height="9.5" rx="2"/><path d="M8 11V7.5a4 4 0 0 1 7.5-1.8M12 15v1.8"/>',
    shield: '<path d="M12 3 4 6.8V12c0 4.8 3.4 8.2 8 9.5 4.6-1.3 8-4.7 8-9.5V6.8L12 3Z"/>',
    shieldCheck: '<path d="M12 3 4 6.8V12c0 4.8 3.4 8.2 8 9.5 4.6-1.3 8-4.7 8-9.5V6.8L12 3Z"/><path d="m8.8 12 2.2 2.2 4.2-4.4"/>',
    shieldAlert: '<path d="M12 3 4 6.8V12c0 4.8 3.4 8.2 8 9.5 4.6-1.3 8-4.7 8-9.5V6.8L12 3Z"/><path d="M9.5 9.5l5 5M14.5 9.5l-5 5"/>',

    // 硬件 / 灯光 / 拍摄
    bell: '<path d="M18 8.5A6 6 0 0 0 6 8.5c0 5.8-2.5 7.5-2.5 7.5h17S18 14.3 18 8.5Z"/><path d="M10.3 19.5a2 2 0 0 0 3.4 0"/>',
    bellOff: '<path d="M18 8.5A6 6 0 0 0 6 8.5c0 2.5-.5 4.2-1.1 5.3M10.3 19.5a2 2 0 0 0 3.4 0M3 3l18 18M4.5 16h12"/>',
    shutter: '<path d="M4 8.5a2 2 0 0 1 2-2h2.2l1.4-2h4.8l1.4 2H18a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-9Z"/><circle cx="12" cy="13" r="3.2"/>',
    hss: '<circle cx="12" cy="12" r="8.5"/><path d="M13 6.5 9 12.5h3.5l-.8 5L15.5 11.5H12l1-5Z"/>',
    bulb: '<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.8 10.6c.7.6 1.3 1.5 1.5 2.4h4.6c.2-.9.8-1.8 1.5-2.4A6 6 0 0 0 12 3Z"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M2.5 12h2M19.5 12h2M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
    brightness: '<circle cx="12" cy="12" r="8"/><path d="M12 4v16M12 8.2l5-2M12 12l6.8-.8M12 15.8l5 2"/>',
    power: '<path d="M12 3.5v8M16.8 6.2a7.5 7.5 0 1 1-9.6 0"/>',
    sliders: '<path d="M4 7h16M4 12h16M4 17h16"/><circle cx="9" cy="7" r="2"/><circle cx="15" cy="12" r="2"/><circle cx="8" cy="17" r="2"/>',

    // 工程操作 / 系统
    search: '<circle cx="11" cy="11" r="6.8"/><path d="m20 20-3.8-3.8"/>',
    filter: '<path d="M3.5 5h17l-6.8 7.8v5.5l-3.4 1.7v-7.2L3.5 5Z"/>',
    download: '<path d="M12 3.8v10.4"/><path d="m7.6 10.2 4.4 4.4 4.4-4.4"/><path d="M4.5 17.5v1.6A2 2 0 0 0 6.5 21h11a2 2 0 0 0 2-2v-1.6"/>',
    cloudDownload: '<path d="M7 18a4.6 4.4 0 0 1-.8-8.7A5.5 5.5 0 0 1 17 7.6 4.2 4.2 0 0 1 18.5 15.8"/><path d="M12 12v8.5"/><path d="m9 17.5 3 3 3-3"/>',
    bluetooth: '<path d="m7 7 10 10-5 4.5V2.5L17 7 7 17"/>',
    touch: '<circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="7.5" stroke-dasharray="2.5 2.5"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2"/>',
    pulse: '<path d="M3 12h3.5l2.2-6.5 3.6 13 2.7-8.2 1.8 1.7H21"/>',
    zip: '<path d="M4 6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v2.5H4V6Z"/><path d="M5.5 8.5h13V18a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2V8.5Z"/><path d="M10 12.5h4"/>',
    upload: '<path d="M12 20.5V10.1"/><path d="m7.6 14.1 4.4-4.4 4.4 4.4"/><path d="M4.5 6.5V4.9a2 2 0 0 1 2-2h11a2 2 0 0 1 2 2v1.6"/>',
    refresh: '<path d="M20 11.2A8 8 0 1 0 17.8 17"/><path d="M20 4.5v6.7h-6.7"/>',
    trash: '<path d="M4.5 6.5h15M9.5 6.5V4.5a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v2M6.5 6.5l.8 12.5a1.5 1.5 0 0 0 1.5 1.5h6.4a1.5 1.5 0 0 0 1.5-1.5l.8-12.5"/>',
    close: '<path d="M6.5 6.5 17.5 17.5M17.5 6.5l-11 11"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    minus: '<path d="M5 12h14"/>',
    cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9.5" y="9.5" width="5" height="5" rx=".5"/><path d="M9 2.5V6M15 2.5V6M9 18v3.5M15 18v3.5M2.5 9H6M2.5 15H6M18 9h3.5M18 15h3.5"/>',
    check: '<path d="m5 12.5 4.6 4.6L19 7.6"/>',
    checkCircle: '<circle cx="12" cy="12" r="9"/><path d="m8.2 12.2 2.6 2.6 5-5.2"/>',
    xCircle: '<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6M15 9l-6 6"/>',
    alert: '<path d="M12 3.8 2.8 19.5h18.4L12 3.8Z"/><path d="M12 9.8v4.2M12 17h.01"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M15 9V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h3"/>',
    printer: '<path d="M7 8V4h10v4M6 17H4.5A1.5 1.5 0 0 1 3 15.5v-5A1.5 1.5 0 0 1 4.5 9h15a1.5 1.5 0 0 1 1.5 1.5v5a1.5 1.5 0 0 1-1.5 1.5H18"/><rect x="7" y="14" width="10" height="6" rx="1"/>',
    shuffle: '<path d="M3.5 7h3.2c1.6 0 2.9.9 3.8 2.3l3 4.4c.9 1.4 2.2 2.3 3.8 2.3h3.2"/><path d="m17.5 13.5 3 2.5-3 2.5"/><path d="M3.5 17h3.2c1.6 0 2.9-.9 3.8-2.3l.9-1.3"/><path d="M14.2 9.1l.7-1.1c.9-1.4 2.2-2.3 3.8-2.3h.3"/><path d="m17.5 3.5 3 2.5-3 2.5"/>',
    diff: '<circle cx="6.5" cy="18" r="2.2"/><circle cx="17.5" cy="6" r="2.2"/><path d="M6.5 4v11.8M17.5 8.2V20M6.5 9.5c0 4 11 1 11 5"/>',
    card: '<rect x="5" y="4" width="14" height="16.5" rx="2"/><path d="M9 4V2.8a.8.8 0 0 1 .8-.8h4.4a.8.8 0 0 1 .8.8V4M8.5 10h7M8.5 14h7M8.5 17.5h4.5"/>',
    radio: '<rect x="5" y="9" width="14" height="11" rx="2"/><path d="M8 9V3.5M14 14.5h2.5M8.5 14.5h2.5"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5.2l3.2 2"/>',
    book: '<path d="M4.5 5.2A2.7 2.7 0 0 1 7.2 2.5H20v16.2H7.2a2.7 2.7 0 0 0-2.7 2.7V5.2Z"/><path d="M4.5 18.6a2.7 2.7 0 0 1 2.7-2.7H20"/>',
    chevronDown: '<path d="m6 9.5 6 6 6-6"/>',
    arrowLeft: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    arrowRight: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    lifebuoy: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3.5"/><path d="M5.6 5.6l3.9 3.9M14.5 14.5l3.9 3.9M18.4 5.6l-3.9 3.9M9.5 14.5l-3.9 3.9"/>',
    wifi: '<path d="M2.5 9a14.5 14.5 0 0 1 19 0M6 12.6a9.2 9.2 0 0 1 12 0M9.6 16.2a3.8 3.8 0 0 1 4.8 0M12 19.5h.01"/>',

    // Type-C 直连与蓝牙常亮灯布光
    usb: '<rect x="7" y="9" width="10" height="8" rx="3"/><path d="M9.5 9V5.5a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1V9M10 13h4M12 17v4.5"/>',
    camera: '<path d="M4 8.5a2 2 0 0 1 2-2h2.2l1.4-2h4.8l1.4 2H18a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-9Z"/><circle cx="12" cy="13" r="3.4"/><path d="M17.2 9.5h.01"/>',
    smartphone: '<rect x="6.5" y="2.5" width="11" height="19" rx="2.2"/><path d="M10.5 5.5h3M11.8 18.5h.4"/>',
    mapPin: '<path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 1 1 13 0c0 5.4-6.5 11-6.5 11Z"/><circle cx="12" cy="10" r="2.3"/>',
    layers: '<path d="m12 3 9 4.5-9 4.5-9-4.5L12 3Z"/><path d="m3 12 9 4.5 9-4.5"/><path d="m3 16.5 9 4.5 9-4.5"/>',
    switchCamera: '<path d="M11 19H5a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2h2l1.5-2h5l1.5 2h2a2 2 0 0 1 2 2v2"/><circle cx="12" cy="13" r="3"/><path d="M21 15.5a4.5 4.5 0 0 1-7.2 3.6M15.5 16.5l-1.8 2.6 2.9 1.1"/>',
    image: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="8.8" cy="9.5" r="1.5"/><path d="m20.5 15.5-4.8-4.5-6.2 6.2-2.3-2.2-3.7 3.5"/>',
    link: '<path d="M10 13.5a4.5 4.5 0 0 0 6.4 0l2.4-2.4a4.5 4.5 0 0 0-6.4-6.4L11 6.1"/><path d="M14 10.5a4.5 4.5 0 0 0-6.4 0l-2.4 2.4a4.5 4.5 0 0 0 6.4 6.4l1.4-1.4"/>',
    zoom: '<circle cx="11" cy="11" r="6.5"/><path d="M11 8v6M8 11h6M19.8 19.8l-3.7-3.7"/>',
    tcm: '<path d="M4 9h14l-3-3M20 15H6l3 3"/>',
    send: '<path d="M21 3 10 14M21 3l-6 18-4-7-7-4 17-7Z"/>'
  };

  function svg(name, size, cls) {
    var body = PATHS[name] || PATHS.bolt;
    var sz = Number(size) || 16;
    var className = 'studio-ico ico-' + String(name || 'bolt') + (cls ? (' ' + cls) : '');
    return '<svg class="' + className + '" width="' + sz + '" height="' + sz +
      '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" ' +
      'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + body + '</svg>';
  }

  function hydrate(root) {
    var scope = root || document;
    var nodes = scope.querySelectorAll('[data-ico]');
    for (var i = 0; i < nodes.length; i++) {
      var el = nodes[i];
      var name = el.getAttribute('data-ico');
      var sz = Number(el.getAttribute('data-size')) || 15;
      var cls = el.getAttribute('data-ico-cls') || '';
      el.innerHTML = svg(name, sz, cls);
    }
  }

  window.StudioIcons = {
    svg: svg,
    hydrate: hydrate,
    paths: function (name) { return PATHS[name] || ''; },
    names: function () { return Object.keys(PATHS); }
  };
})();
