/* ============================================================================
 * 神牛密钥工坊 · Godox Key Studio — 前端应用（零依赖、无构建）
 * 对接 studio/server.py 的 HTTP API，见 studio/API.md。
 * ========================================================================== */
(function () {
  'use strict';

  /* ------------------------------------------------------------------ 工具 */
  var $ = function (id) { return document.getElementById(id); };

  function esc(value) {
    return String(value === undefined || value === null ? '' : value)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function fmtSize(bytes) {
    if (typeof bytes !== 'number' || !isFinite(bytes)) return '—';
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / 1024 / 1024).toFixed(2) + ' MB';
  }

  function shortSha(sha, head, tail) {
    if (!sha) return '—';
    var h = head === undefined ? 8 : head;
    var t = tail === undefined ? 8 : tail;
    if (sha.length <= h + t + 1) return sha;
    return sha.slice(0, h) + '…' + sha.slice(-t);
  }

  function shortTime(iso) {
    if (!iso) return '—';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    var p = function (n) { return (n < 10 ? '0' : '') + n; };
    return (d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
  }

  function shortDay(iso) {
    if (!iso) return '—';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    var p = function (n) { return (n < 10 ? '0' : '') + n; };
    return p(d.getMonth() + 1) + '-' + p(d.getDate());
  }

  function shortClock(iso) {
    if (!iso) return '—';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    var p = function (n) { return (n < 10 ? '0' : '') + n; };
    return p(d.getHours()) + ':' + p(d.getMinutes());
  }

  function fmtDateTime(iso) {
    if (!iso) return '—';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    var p = function (n) { return (n < 10 ? '0' : '') + n; };
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) +
      ' ' + p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
  }

  function ico(name, size, cls) {
    if (window.StudioIcons && typeof window.StudioIcons.svg === 'function') {
      return window.StudioIcons.svg(name, size || 16, cls);
    }
    return '';
  }

  function svg(nameOrPaths, cls, size) {
    if (ICON[nameOrPaths]) return ico(ICON[nameOrPaths], size || 16, cls);
    if (window.StudioIcons && typeof window.StudioIcons.paths === 'function' && window.StudioIcons.paths(nameOrPaths)) {
      return ico(nameOrPaths, size || 16, cls);
    }
    return '<svg class="' + (cls || '') + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
      'stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + nameOrPaths + '</svg>';
  }

  var ICON = {
    check: 'check',
    alert: 'alert',
    download: 'download',
    zip: 'zip',
    refresh: 'refresh',
    upload: 'upload',
    copy: 'copy',
    key: 'key',
    device: 'cpu',
    clock: 'clock',
    flash: 'flash',
    trigger: 'trigger',
    book: 'book',
    close: 'close',
    cloudDownload: 'cloudDownload'
  };

  /* --------------------------------------------------------------- 状态 */
  var state = {
    mock: /(?:^|[?&])mock=1(?:&|$)/.test(window.location.search),
    loading: false,
    devices: [],
    keyRules: null,
    selected: new Set(),
    deviceFilter: 'all',
    deviceQuery: '',
    deviceOptions: {},
    compactOptions: (function () {
      try { return window.localStorage.getItem('godox_compact_opts') !== '0'; }
      catch (e) { return true; }
    })(),
    key: { text: '', hex: '', decimal: null, sync1: '', sync0: '', valid: false, checking: false },
    keySeq: 0,
    health: null,
    generating: false,
    fetchingFirmware: false,
    fetchingDeviceIds: {},
    fwStatus: null,
    build: null,
    history: [],
    historyExpanded: false,
    mockBuilds: [],
    wizardStep: 1,
    activeView: 'studio',
    synergy: {
      loaded: false,
      loading: false,
      scanning: false,
      bound: false,
      apk: null,
      x3usb: null,
      ble: null,
      activeGroup: 'ALL',
      scanDevices: [],
      lastPulse: null,
      brandCounter: 0
    }
  };

  var els = {};

  /* -------------------------------------------------------------- API 层 */
  function apiFetch(path, init) {
    if (state.mock) return mockFetch(path, init);
    return fetch(path, init).then(function (res) {
      return res.text().then(function (text) {
        var data = null;
        try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
        if (!res.ok || (data && data.ok === false)) {
          var err = new Error((data && data.error) || ('请求失败（HTTP ' + res.status + '）'));
          err.status = res.status;
          err.data = data;
          throw err;
        }
        return data;
      });
    });
  }

  function apiGet(path) { return apiFetch(path, { method: 'GET' }); }

  function apiPost(path, body) {
    return apiFetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {})
    });
  }

  function apiDelete(path) { return apiFetch(path, { method: 'DELETE' }); }

  /* -------------------------------------------------------------- 键盘 */
  function isTypingTarget(el) {
    if (!el) return false;
    var tag = (el.tagName || '').toLowerCase();
    return tag === 'input' || tag === 'textarea' || tag === 'select' || el.isContentEditable;
  }

  /* ----------------------------------------------------------- 状态灯 */
  function setStatus(kind, text) {
    if (!els.statusChip) return;
    els.statusChip.className = 'status-chip ' + (
      kind === 'online' ? 'is-online' : kind === 'offline' ? 'is-offline' : 'is-loading');
    els.statusText.textContent = text;
  }

  /* ------------------------------------------------------------ Toast */
  function toast(kind, title, message, timeout) {
    var root = els.toastRoot;
    if (!root) return;
    var wrap = document.createElement('div');
    wrap.className = 'toast toast-' + (kind || 'info');
    wrap.setAttribute('data-testid', 'toast');
    var icon = kind === 'success' ? 'checkCircle' : kind === 'error' ? 'alert' : 'info';
    wrap.innerHTML =
      '<span class="toast-icon">' + ico(icon, 16) + '</span>' +
      '<div class="toast-body"><strong>' + esc(title) + '</strong>' +
      (message ? '<p>' + esc(message) + '</p>' : '') + '</div>' +
      '<button type="button" class="toast-close" aria-label="关闭提示">' + ico('close', 13) + '</button>';
    wrap.querySelector('.toast-close').addEventListener('click', function () { remove(); });
    root.appendChild(wrap);
    var timer = setTimeout(remove, timeout || 6500);
    function remove() {
      clearTimeout(timer);
      if (!wrap.parentNode) return;
      wrap.classList.add('hide');
      setTimeout(function () { if (wrap.parentNode) wrap.parentNode.removeChild(wrap); }, 220);
    }
  }

  /* ------------------------------------------------------------ Modal */
  function openModal(html) {
    var root = els.modalRoot;
    root.innerHTML = '<div class="modal-backdrop" data-close="1"></div>' +
      '<div class="modal-card" role="dialog" aria-modal="true"><button type="button" class="modal-close" aria-label="关闭">' + ico('close', 14) + '</button>' +
      html + '</div>';
    root.classList.add('open');
    root.classList.add('show');
    root.querySelector('.modal-close').addEventListener('click', closeModal);
    root.querySelector('.modal-backdrop').addEventListener('click', closeModal);
    var first = root.querySelector('input, button.modal-input, select');
    if (first) setTimeout(function () { first.focus(); }, 60);
  }

  function closeModal() {
    var root = els.modalRoot;
    root.classList.remove('open');
    root.classList.remove('show');
    root.innerHTML = '';
  }

  /* -------------------------------------------------------- 设备渲染 */
  function deviceKindLabel(kind) {
    return kind === 'trigger' ? '引闪器' : '闪光灯';
  }

  function firmwareBadge(dev) {
    var fw = dev.firmware || {};
    if (!fw.present) {
      if (fw.fetchable) {
        return '<span class="device-status status-fetchable" title="' + esc(fw.official_url || '支持从神牛官网自动拉取并校验 SHA-256') + '">' +
          ico('cloudDownload', 13, 'dot') + '官网可自动拉取</span>';
      }
      return '<span class="device-status status-missing">' + ico('alert', 13, 'dot') + '缺原厂固件</span>';
    }
    if (!fw.matches) {
      if (fw.fetchable) {
        return '<span class="device-status status-fetchable" title="本地校验未通过，可从神牛官网自动重新拉取">' +
          ico('cloudDownload', 13, 'dot') + '官网可自动拉取</span>';
      }
      return '<span class="device-status status-mismatch">' + ico('alert', 13, 'dot') + 'sha256 不匹配</span>';
    }
    return '<span class="device-status status-ok">' + ico('checkCircle', 13, 'dot') + '固件就绪</span>';
  }

  /* 设备分组：引闪器在前，闪光灯在后 */
  var DEVICE_GROUPS = [
    { key: 'trigger', label: '引闪器', icon: 'trigger', icoClass: 'ico-trigger', kindClass: 'kind-trigger' },
    { key: 'flash', label: '闪光灯', icon: 'flash', icoClass: 'ico-flash', kindClass: 'kind-flash' }
  ];

  /* 补丁固件机内版本号推断：2 位段码/微型屏为 V9.1，其余为 V9.1.2 */
  var TWO_DIGIT_VER_RE = /^(ad200$|ad200a$|ad200_v1$|ad300$|tt350|v350|x1t|x1r)/;
  var SPEEDLITE_ID_RE = /^(v1|v480|v860|v350|tt685|tt350|it30|it32|luxmaster)/;
  function patchedFwVersion(dev) {
    if (dev && dev.patched_fw_version) return String(dev.patched_fw_version);
    var id = String((dev && dev.id) || dev || '').toLowerCase();
    return TWO_DIGIT_VER_RE.test(id) ? 'V9.1' : 'V9.1.2';
  }
  function isSpeedliteDev(dev) {
    if (!dev || dev.kind === 'trigger' || dev.kind === 'receiver') return false;
    return SPEEDLITE_ID_RE.test(String(dev.id || '').toLowerCase());
  }

  /* 刷入后「密钥开关」对照：来自 keypatch/devices/*.py 的补丁语义 */
  var USAGE_SWITCH = {
    x3c: { on: '快捷面板 KEY 磁贴或长按拨轮 / M / C ≈1.5 秒 → 密钥模式（打开时密钥灯嘀响一声）', tip: '补丁版 V9.1.2 · 支持 16 分组 A-F/0-9、无线 ID 00–99 (KEY^ID) 与 1/1024..1.1/1；双发兼容普通灯' },
    x3s: { on: '快捷面板 KEY 磁贴或长按拨轮 / M / C ≈1.5 秒 → 密钥模式', tip: '补丁版 V9.1.2 · 支持 16 分组 A-F/0-9、无线 ID 00–99 (KEY^ID) 与 1/1024..1.1/1' },
    x3pro: { on: '菜单新增独立 KEY 项或长按拨轮 ≈1.5 秒 → 密钥模式', tip: '补丁版 V9.1.2 · 全 16 分组 A-F/0-9 · 无线 ID 00–99 · 1/1024..1.1/1' },
    x3pros: { on: '菜单新增独立 KEY 项 → ON（原厂无线 ID 00–99 独立可用）', tip: '补丁版 V9.1.2 · 双发兼容普通灯 · 16 分组 A-F/0-9 · 1/1024..1.1/1' },
    x2ts: { on: 'X2T-S (Z01 / CM4)：MENU → C.Fn 新增独立 KEY 项 → ON（原厂 BEEP 完整保留）', tip: '补丁版 V9.1.2 · 掉电保存 · 16 分组 A-F/0-9 · ID 00–99 · 1/1024..1.1/1' },
    x2ts_v1: { on: 'X2T-S (标准版 / 非 Z01 · CM0)：MENU → C.Fn 新增独立 KEY 项 → ON', tip: '补丁版 V9.1.2 · 掉电保存 · 16 分组 A-F/0-9 · ID 00–99 · 1/1024..1.1/1' },
    x2tc: { on: 'X2T-C (Z02)：MENU → C.Fn 新增独立 KEY 项 → ON（原厂 LIGHT 背光完整保留）', tip: '补丁版 V9.1.2 · 掉电保存 · 16 分组 A-F/0-9 · ID 00–99 · 1/1024..1.1/1' },
    ad100: { on: 'C.Fn 新增独立 KEY 项 → ON', tip: '补丁版 V9.1.2 · 改值即时生效，掉电保存 · 16 分组 A-F/0-9 · ID 00–99 · 1/1024..1.1/1' },
    ad200: { on: 'C.Fn 新增独立 KEY 项 → ON（原厂功能 100% 保留）', tip: '补丁版 V9.1 · 改值即时生效 · 16 分组 A-F/0-9 · ID 00–99 · 1/1024..1.1/1' },
    ad200proii_mask: { on: '菜单新增独立 KEY 项 → ON（原厂蒙版 MASK 完整保留）', tip: '补丁版 V9.1.2 · 16 分组 A-F/0-9 · ID 00–99 · 1/1024..1.1/1' },
    ad300: { on: 'C.Fn 新增独立 KEY 项 → ON（原厂功能 100% 保留）', tip: '补丁版 V9.1 · 改值即时生效 · 16 分组 A-F/0-9 · ID 00–99 · 1/1024..1.1/1' },
    v1c: { on: 'C.Fn 新增独立 KEY 项 → ON（原厂 LIGHT 完整保留）', tip: '补丁版 V9.1.2 · 无线标识 TX/RX · C.Fn 屏蔽光控 · 正常/RX 双模式 1/1024..1.1/1 · 16 分组' },
    v1s: { on: 'C.Fn 新增独立 KEY 项 → ON（原厂 LIGHT 完整保留）', tip: '补丁版 V9.1.2 · 无线标识 TX/RX · C.Fn 屏蔽光控 · 正常/RX 双模式 1/1024..1.1/1 · 16 分组' },
    v860iiic: { on: 'C.Fn 新增独立 KEY 项 → ON（原厂 LIGHT 完整保留）', tip: '补丁版 V9.1.2 · 无线标识 TX/RX · C.Fn 屏蔽光控 · 正常/RX 双模式 1/1024..1.1/1 · 16 分组' },
    v860iiis: { on: 'C.Fn 新增独立 KEY 项 → ON（原厂 LIGHT 完整保留）', tip: '补丁版 V9.1.2 · 无线标识 TX/RX · C.Fn 屏蔽光控 · 正常/RX 双模式 1/1024..1.1/1 · 16 分组' }
  };
  var USAGE_DEFAULT = { on: '在设备 C.Fn 菜单中将独立新增的 KEY 开关设为 ON（KEY 框内可独立切换抗重放 12B SPECK）', tip: '原厂菜单项 100% 保留；支持 16 分组 A-F/0-9、ID 00–99、1/1024..1.1/1 与 3 层 SPECK-64/128 抗重放' };

  function getDeviceUsage(devOrId) {
    var dev = (devOrId && typeof devOrId === 'object') ? devOrId : deviceById(devOrId);
    var id = String((dev && dev.id) || devOrId || '').toLowerCase();
    var u = dev && dev.usage;
    if (u && typeof u === 'object') {
      var onText = u.toggle || u.on || '';
      var tipParts = [];
      if (u.tip) tipParts.push(u.tip);
      else {
        if (u.indicator) tipParts.push('状态提示：' + u.indicator);
        if (u.persistence) tipParts.push('掉电保存：' + u.persistence);
        if (u.side_effect) tipParts.push(u.side_effect);
      }
      if (onText) return { on: onText, tip: tipParts.join(' · '), raw: u };
    } else if (typeof u === 'string' && u.trim()) {
      return { on: u.trim(), tip: '', raw: null };
    }
    var fb = USAGE_SWITCH[id] || USAGE_DEFAULT;
    return { on: fb.on, tip: fb.tip || '', raw: null };
  }

  function normalizeDeviceOptions(dev) {
    if (!dev || !dev.options) return [];
    if (Array.isArray(dev.options)) {
      return dev.options.filter(function (o) { return o && typeof o === 'object'; });
    }
    if (typeof dev.options === 'object') {
      return Object.keys(dev.options).map(function (k) {
        var v = dev.options[k];
        if (v && typeof v === 'object') return Object.assign({ id: k }, v);
        return { id: k, label: k, type: typeof v === 'boolean' ? 'bool' : 'text', default: v };
      });
    }
    return [];
  }

  function deviceSeriesMatch(dev, filter) {
    if (!filter || filter === 'all') return true;
    var fw = dev.firmware || {};
    if (filter === 'ready') return !!(fw.present && fw.matches);
    var hay = (String(dev.id || '') + ' ' + String(dev.model || '') + ' ' + String(dev.name || '')).toLowerCase();
    if (filter === 'x3') return /\bx3/.test(hay) || hay.indexOf('x3-') >= 0 || hay.indexOf('x3 ') >= 0;
    if (filter === 'x2t') return /\bx2t|\bx1t/.test(hay);
    if (filter === 'xpro') return /\bxpro|\bx-pro/.test(hay);
    if (filter === 'ad') return /\bad\d|\bqt|\bsk|\bdp|\bms\d/.test(hay);
    if (filter === 'v1') return /\bv1($|[^0-9])|\bv1[csnfop]|\bv100/.test(hay);
    if (filter === 'v860') return /v860|v850/.test(hay);
    if (filter === 'tt') return /\btt\d|\bv350|\bv480|\bit\d|\blux/.test(hay);
    return true;
  }

  function matchesDeviceFilter(dev) {
    if (!deviceSeriesMatch(dev, state.deviceFilter)) return false;
    var q = String(state.deviceQuery || '').trim().toLowerCase();
    if (!q) return true;
    var hay = [dev.id, dev.model, dev.name, dev.firmware_version, dev.notes, dev.kind === 'trigger' ? '引闪器 trigger' : '闪光灯 flash']
      .join(' ').toLowerCase();
    return q.split(/\s+/).every(function (tok) { return hay.indexOf(tok) >= 0; });
  }

  function deviceInGroup(dev, groupKey) {
    return groupKey === 'trigger' ? dev.kind === 'trigger' : dev.kind !== 'trigger';
  }

  function deviceCardHtml(dev) {
    var fw = dev.firmware || {};
    var selected = state.selected.has(dev.id);
    var isReady = !!(fw.present && fw.matches);
    var isFetchable = !isReady && !!fw.fetchable;
    var needUpload = !isReady && !isFetchable;
    var isFetchingOne = !!state.fetchingDeviceIds[dev.id] || (state.fetchingFirmware && isFetchable);
    var kindClass = dev.kind === 'trigger' ? 'kind-trigger' : 'kind-flash';
    var icoClass = dev.kind === 'trigger' ? 'ico-trigger' : 'ico-flash';
    var kindIcon = dev.kind === 'trigger' ? ICON.trigger : ICON.flash;
    var devOpts = normalizeDeviceOptions(dev);
    var pVer = patchedFwVersion(dev);
    var spLit = isSpeedliteDev(dev);
    return '' +
      '<article class="device-card' + (selected ? ' is-selected' : '') + (needUpload ? ' needs-firmware' : '') + (isFetchable ? ' is-fetchable' : '') + '"' +
      ' data-testid="device-card" data-device-id="' + esc(dev.id) + '"' +
      ' role="checkbox" aria-checked="' + (selected ? 'true' : 'false') + '" tabindex="0">' +
        '<label class="device-check" title="选择此设备">' +
          '<input type="checkbox" class="sr-only" data-testid="device-select" data-device-id="' + esc(dev.id) + '"' +
            (selected ? ' checked' : '') + ' aria-label="选择 ' + esc(dev.name) + '">' +
          '<span class="check" aria-hidden="true">' + svg(ICON.check) + '</span>' +
        '</label>' +
        '<div class="device-head">' +
          '<span class="device-kind-ico ' + icoClass + '" aria-hidden="true">' + svg(kindIcon) + '</span>' +
          '<div class="device-id">' +
            '<h3 class="device-model">' + esc(dev.model || dev.name) + '</h3>' +
            '<div class="device-sub">' +
              '<span class="kind-tag ' + kindClass + '">' + deviceKindLabel(dev.kind) + '</span>' +
              (dev.firmware_version ? '<span class="device-ver mono">' + esc(dev.firmware_version) + '</span>' : '') +
              '<span class="device-ver-patched mono" title="刷入补丁后的机内显示版本号">→ ' + esc(pVer) + '</span>' +
              (devOpts.length ? '<span class="device-opt-tag" title="该设备支持 ' + devOpts.length + ' 项可选固件增强">+' + devOpts.length + ' 增强</span>' : '') +
            '</div>' +
          '</div>' +
        '</div>' +
        '<div class="device-cap-tags mono">' +
          '<span class="device-cap-tag">16分组 A-F/0-9</span>' +
          '<span class="device-cap-tag">ID锁 00–99</span>' +
          '<span class="device-cap-tag">1/1024</span>' +
          '<span class="device-cap-tag is-od">1.1/1</span>' +
          '<span class="device-cap-tag is-ar" title="3 层 SPECK-64/128 抗重放 (12B 白化 · 640us · 频偏 · 独立开关)">抗重放 12B</span>' +
          (spLit ? '<span class="device-cap-tag">TX/RX·屏蔽光控</span>' : '') +
        '</div>' +
        (dev.danger_warning
          ? '<div class="device-danger-banner" role="alert"><strong>' + ico('alert', 13) + ' 警示：</strong>' + esc(dev.danger_warning) + '</div>'
          : '') +
        '<p class="device-notes" title="' + esc(dev.notes || dev.name) + '">' + esc(dev.notes || dev.name) + '</p>' +
        '<div class="device-foot">' +
          firmwareBadge(dev) +
          '<span class="device-size">' + esc(fmtSize(fw.size)) + '</span>' +
        '</div>' +
        '<div class="device-meta">' +
          '<span class="sha" title="原厂固件 sha256">sha ' + esc(shortSha(fw.sha256 || dev.original_sha256, 10, 8)) + '</span>' +
          (dev.base ? '<span class="device-base">' + esc(dev.base) + '</span>' : '') +
        '</div>' +
        (isFetchable
          ? '<div class="device-card-actions">' +
              '<button type="button" class="btn btn-soft btn-amber btn-xs device-fetch-one" data-device-id="' + esc(dev.id) + '"' +
                (isFetchingOne ? ' disabled' : '') + '>' +
                svg(ICON.cloudDownload) + '<span>' + (isFetchingOne ? '拉取中…' : '立即拉取') + '</span></button>' +
              '<button type="button" class="btn btn-ghost btn-xs device-upload" data-device-id="' + esc(dev.id) + '">' +
                svg(ICON.upload) + '<span>手动上传</span></button>' +
            '</div>'
          : (needUpload
            ? '<button type="button" class="btn btn-ghost btn-xs device-upload" data-device-id="' + esc(dev.id) + '">' +
              svg(ICON.upload) + '<span>上传原厂固件</span></button>'
            : '')) +
      '</article>';
  }

  function bindDeviceCards() {
    Array.prototype.forEach.call(els.devicesGrid.querySelectorAll('[data-testid="device-card"]'), function (card) {
      var id = card.getAttribute('data-device-id');
      card.addEventListener('click', function (ev) {
        if (ev.target.closest('button, label, input, a')) return;
        toggleDevice(id);
      });
      card.addEventListener('keydown', function (ev) {
        if (ev.key === ' ' || ev.key === 'Enter') {
          ev.preventDefault();
          toggleDevice(id);
        }
      });
      var box = card.querySelector('[data-testid="device-select"]');
      if (box) {
        box.addEventListener('change', function () {
          setDeviceSelected(id, box.checked);
          if (box.checked) pulseCard(card);
        });
      }
      var fetchBtn = card.querySelector('.device-fetch-one');
      if (fetchBtn) {
        fetchBtn.addEventListener('click', function (ev) {
          ev.stopPropagation();
          fetchSingleFirmware(id);
        });
      }
      var up = card.querySelector('.device-upload');
      if (up) {
        up.addEventListener('click', function (ev) {
          ev.stopPropagation();
          openUploadModal(deviceById(id));
        });
      }
      // 拖拽上传（缺固件的卡片）
      card.addEventListener('dragover', function (ev) {
        if (!card.classList.contains('needs-firmware') && !card.classList.contains('is-fetchable')) return;
        ev.preventDefault();
        card.classList.add('drop-target');
      });
      card.addEventListener('dragleave', function () { card.classList.remove('drop-target'); });
      card.addEventListener('drop', function (ev) {
        if (!card.classList.contains('needs-firmware') && !card.classList.contains('is-fetchable')) return;
        ev.preventDefault();
        card.classList.remove('drop-target');
        var file = ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0];
        if (file) uploadFirmware(deviceById(id), file);
      });
    });
  }

  function renderDevices() {
    var grid = els.devicesGrid;
    var empty = els.devicesEmpty;
    if (!state.devices.length) {
      grid.innerHTML = '';
      empty.classList.remove('hidden');
      empty.innerHTML =
        '<span class="empty-icon">' + svg(ICON.device) + '</span>' +
        '<strong>未识别到设备</strong><p>请确认 <code>keypatch/devices/</code> 中有设备模块，然后刷新。</p>';
      if (els.deviceFilterMeta) els.deviceFilterMeta.textContent = '';
      updateSelectionUI();
      return;
    }
    var visible = state.devices.filter(matchesDeviceFilter);
    if (els.deviceFilterMeta) {
      els.deviceFilterMeta.textContent = (visible.length === state.devices.length)
        ? ('共 ' + state.devices.length + ' 台')
        : ('匹配 ' + visible.length + ' / ' + state.devices.length + ' 台');
    }
    if (!visible.length) {
      grid.innerHTML = '';
      empty.classList.remove('hidden');
      empty.innerHTML =
        '<span class="empty-icon">' + svg(ICON.device) + '</span>' +
        '<strong>没有匹配的设备</strong>' +
        '<p>当前筛选条件未命中设备，可清空关键词或切回「全部」。</p>' +
        '<button type="button" class="btn btn-soft btn-sm" id="btn-reset-device-filter">重置筛选</button>';
      var rst = empty.querySelector('#btn-reset-device-filter');
      if (rst) rst.addEventListener('click', resetDeviceFilter);
      updateSelectionUI();
      return;
    }
    empty.classList.add('hidden');
    grid.innerHTML = DEVICE_GROUPS.map(function (group) {
      var list = visible.filter(function (dev) { return deviceInGroup(dev, group.key); });
      if (!list.length) return '';
      return '' +
        '<section class="device-group" data-group="' + group.key + '" aria-label="' + group.label + '">' +
          '<header class="device-group-head">' +
            '<span class="device-group-icon ' + group.icoClass + '" aria-hidden="true">' + svg(ICON[group.icon]) + '</span>' +
            '<h3>' + group.label + '</h3>' +
            '<span class="pill">' + list.length + ' 台</span>' +
            '<span class="device-group-pick" data-group-pick="' + group.key + '"></span>' +
          '</header>' +
          '<div class="device-group-grid">' + list.map(deviceCardHtml).join('') + '</div>' +
        '</section>';
    }).join('');
    bindDeviceCards();
    updateSelectionUI();
  }

  function resetDeviceFilter() {
    state.deviceFilter = 'all';
    state.deviceQuery = '';
    if (els.deviceSearch) els.deviceSearch.value = '';
    if (els.deviceSearchClear) els.deviceSearchClear.classList.add('hidden');
    if (els.deviceFilterChips) {
      Array.prototype.forEach.call(els.deviceFilterChips.querySelectorAll('[data-filter]'), function (b) {
        b.classList.toggle('is-active', b.getAttribute('data-filter') === 'all');
      });
    }
    renderDevices();
  }

  function deviceById(id) {
    for (var i = 0; i < state.devices.length; i++) {
      if (state.devices[i].id === id) return state.devices[i];
    }
    return null;
  }

  function toggleDevice(id) { setDeviceSelected(id, !state.selected.has(id)); }

  function setDeviceSelected(id, on) {
    if (on) state.selected.add(id); else state.selected.delete(id);
    var card = document.querySelector('[data-testid="device-card"][data-device-id="' + id + '"]');
    if (card) {
      card.classList.toggle('is-selected', on);
      card.setAttribute('aria-checked', on ? 'true' : 'false');
      var box = card.querySelector('[data-testid="device-select"]');
      if (box && box.checked !== on) box.checked = on;
    }
    updateSelectionUI();
  }

  function updateSelectionUI() {
    var n = state.selected.size;
    if (els.selectedBadge) els.selectedBadge.textContent = '已选 ' + n + ' 台';
    if (els.sumDevices) {
      els.sumDevices.textContent = n ? (Array.from(state.selected).map(function (id) {
        var d = deviceById(id); return d ? (d.model || d.name) : id;
      }).join(' / ')) : '—';
    }
    if (els.btnGenerate) {
      els.btnGenerate.disabled = !(n > 0 && state.key.valid) || state.generating;
    }
    if (els.generateHint) {
      var autoFetchCnt = 0;
      var manualMissingCnt = 0;
      state.selected.forEach(function (id) {
        var d = deviceById(id);
        var fw = (d && d.firmware) || {};
        if (!fw.matches) {
          if (fw.fetchable) autoFetchCnt += 1;
          else manualMissingCnt += 1;
        }
      });
      if (!n) els.generateHint.textContent = '先选设备';
      else if (!state.key.valid) els.generateHint.textContent = '输入 4 位 HEX 密钥';
      else if (autoFetchCnt > 0) els.generateHint.textContent = n + ' 台（自动拉取 ' + autoFetchCnt + ' 台原厂固件）';
      else if (manualMissingCnt > 0) els.generateHint.textContent = n + ' 台（' + manualMissingCnt + ' 台需上传原厂固件）';
      else els.generateHint.textContent = n + ' 台就绪';
    }
    if (els.keyTarget) {
      els.keyTarget.textContent = n ? (n + ' 台') : '0 台';
      els.keyTarget.classList.toggle('is-ready', n > 0);
    }
    updateGroupPicks();
    renderDeviceOptions();
    syncWizardGates();
    syncFlowToWizard();
  }

  /* ---------- 动态渲染已选设备的增强选项（DEVICE["options"]） ---------- */
  function optionIdOf(opt) {
    return String(opt.id || opt.key || opt.name || '');
  }

  function optionDefaultOf(opt) {
    if (opt.default !== undefined) return opt.default;
    if (opt.type === 'bool' || opt.type === 'boolean') return false;
    if (Array.isArray(opt.choices) && opt.choices.length) {
      var first = opt.choices[0];
      return (first && typeof first === 'object') ? first.value : first;
    }
    return false;
  }

  function getDeviceOptionValue(devId, opt) {
    var oid = optionIdOf(opt);
    var map = state.deviceOptions[devId];
    if (map && Object.prototype.hasOwnProperty.call(map, oid)) return map[oid];
    return optionDefaultOf(opt);
  }

  function setDeviceOptionValue(devId, optId, val) {
    if (!state.deviceOptions[devId]) state.deviceOptions[devId] = {};
    state.deviceOptions[devId][optId] = val;
    updateOptionSummary();
  }

  function collectNonDefaultOptions() {
    var out = {};
    var count = 0;
    Array.from(state.selected).forEach(function (devId) {
      var dev = deviceById(devId);
      var opts = normalizeDeviceOptions(dev);
      if (!opts.length) return;
      var changed = {};
      var hasDiff = false;
      opts.forEach(function (opt) {
        var oid = optionIdOf(opt);
        if (!oid) return;
        var defVal = optionDefaultOf(opt);
        var curVal = getDeviceOptionValue(devId, opt);
        if (curVal !== defVal) {
          changed[oid] = curVal;
          hasDiff = true;
          count += 1;
        }
      });
      if (hasDiff) out[devId] = changed;
    });
    return count > 0 ? out : null;
  }

  function riskBadgeHtml(risk) {
    var r = String(risk || '').toLowerCase();
    if (!r || r === 'none') return '';
    if (r === 'low' || r === 'safe') return '<span class="tag tag-green">低风险</span>';
    if (r === 'high' || r === 'danger') return '<span class="tag tag-bad">高风险</span>';
    if (r === 'experimental' || r === 'beta') return '<span class="tag tag-amber">实验性</span>';
    return '<span class="tag tag-amber">' + esc(risk) + '</span>';
  }

  function formatOptDefault(opt) {
    var d = optionDefaultOf(opt);
    if (typeof d === 'boolean') return d ? '开' : '关';
    return String(d);
  }

  function renderDeviceOptions() {
    var root = els.deviceOptionsRoot;
    if (!root) return;
    var groups = [];
    Array.from(state.selected).forEach(function (devId) {
      var dev = deviceById(devId);
      var opts = normalizeDeviceOptions(dev);
      if (dev && opts.length) groups.push({ dev: dev, opts: opts });
    });
    if (!groups.length) {
      root.classList.add('hidden');
      root.innerHTML = '';
      updateOptionSummary();
      return;
    }
    root.classList.remove('hidden');
    root.classList.toggle('is-compact', !!state.compactOptions);
    root.innerHTML =
      '<div class="dev-options-head">' +
        '<div class="dev-options-head-left">' +
          '<span class="dev-options-title">设备增强选项</span>' +
          '<span class="dev-options-hint">' + (state.compactOptions ? '简洁样式（悬停看说明）' : '详情模式 · 默认与原厂一致') + '</span>' +
        '</div>' +
        '<button type="button" class="dev-options-mode-btn" id="dev-opt-mode-toggle" aria-pressed="' + (state.compactOptions ? 'true' : 'false') + '">' +
          (state.compactOptions ? '显示详情' : '简洁样式') +
        '</button>' +
      '</div>' +
      groups.map(function (g) {
        var hasOd13 = false;
        var rows = g.opts.map(function (opt) {
          var oid = optionIdOf(opt);
          var label = opt.label || opt.title || opt.name || oid;
          var desc = opt.description || opt.desc || opt.help || '';
          var defVal = optionDefaultOf(opt);
          var curVal = getDeviceOptionValue(g.dev.id, opt);
          if (oid === 'overdrive_level' && String(curVal) === '1.3') hasOd13 = true;
          var isChoice = Array.isArray(opt.choices) && opt.choices.length > 0;
          var isBool = !isChoice && (opt.type === 'bool' || opt.type === 'boolean' || typeof defVal === 'boolean');
          var controlHtml = '';
          if (isBool) {
            controlHtml =
              '<input type="checkbox" class="dev-opt-input" data-opt-dev="' + esc(g.dev.id) + '" data-opt-id="' + esc(oid) + '"' +
                (curVal ? ' checked' : '') + '>' +
              '<span class="switch" aria-hidden="true"></span>';
          } else if (isChoice) {
            controlHtml =
              '<select class="dev-opt-select" data-opt-dev="' + esc(g.dev.id) + '" data-opt-id="' + esc(oid) + '">' +
                opt.choices.map(function (c) {
                  var cv = (c && typeof c === 'object') ? c.value : c;
                  var cl = (c && typeof c === 'object') ? (c.label || c.value) : c;
                  return '<option value="' + esc(cv) + '"' + (String(curVal) === String(cv) ? ' selected' : '') + '>' + esc(cl) + '</option>';
                }).join('') +
              '</select>';
          } else {
            controlHtml =
              '<input type="text" class="dev-opt-text mono" data-opt-dev="' + esc(g.dev.id) + '" data-opt-id="' + esc(oid) + '" value="' + esc(curVal) + '">';
          }
          var rowCls = 'switch-row dev-opt-row' + (isChoice ? ' dev-opt-row-choice' : '');
          return '' +
            '<label class="' + rowCls + '"' + (desc ? ' title="' + esc(desc) + '"' : '') + '>' +
              '<span class="switch-copy">' +
                '<span class="switch-title">' + esc(label) + ' ' + riskBadgeHtml(opt.risk) +
                  ' <span class="dev-opt-def">默认:' + esc(formatOptDefault(opt)) + '</span></span>' +
                (desc ? '<span class="switch-desc">' + esc(desc) + '</span>' : '') +
              '</span>' +
              controlHtml +
            '</label>';
        }).join('');
        var od13Warn = hasOd13
          ? '<div class="dev-opt-danger-note">' + ico('alert', 13) + ' 1.3/1 娱乐超频：拉长 IGBT 导通压榨余电，严禁高频连闪，烧机自负。</div>'
          : '';
        return '' +
          '<div class="dev-options-card">' +
            '<div class="dev-options-card-head">' +
              '<strong>' + esc(g.dev.model || g.dev.name) + '</strong>' +
              '<span class="mono">' + esc(g.dev.firmware_version || g.dev.id) + '</span>' +
            '</div>' +
            '<div class="switch-list">' + rows + '</div>' +
            od13Warn +
          '</div>';
      }).join('');

    var modeBtn = root.querySelector('#dev-opt-mode-toggle');
    if (modeBtn) {
      modeBtn.addEventListener('click', function () {
        state.compactOptions = !state.compactOptions;
        try { window.localStorage.setItem('godox_compact_opts', state.compactOptions ? '1' : '0'); } catch (e) {}
        renderDeviceOptions();
      });
    }

    Array.prototype.forEach.call(root.querySelectorAll('[data-opt-dev]'), function (inp) {
      inp.addEventListener('change', function () {
        var did = inp.getAttribute('data-opt-dev');
        var oid = inp.getAttribute('data-opt-id');
        var val = inp.type === 'checkbox' ? !!inp.checked : inp.value;
        setDeviceOptionValue(did, oid, val);
        if (oid === 'overdrive_level') renderDeviceOptions();
      });
    });
    updateOptionSummary();
  }

  /* 设备分组头的「已选 x / y」计数 */
  function updateGroupPicks() {
    var nodes = els.devicesGrid ? els.devicesGrid.querySelectorAll('[data-group-pick]') : [];
    Array.prototype.forEach.call(nodes, function (el) {
      var key = el.getAttribute('data-group-pick');
      var total = 0;
      var picked = 0;
      state.devices.forEach(function (dev) {
        if (!deviceInGroup(dev, key)) return;
        total += 1;
        if (state.selected.has(dev.id)) picked += 1;
      });
      el.textContent = '已选 ' + picked + ' / ' + total;
      el.classList.toggle('is-picked', picked > 0);
    });
  }

  /* 顶部流程条：01 选择设备 / 02 设置密钥 / 03 生成固件 */
  function setFlowStep(el, done, active) {
    if (!el) return;
    el.classList.toggle('is-done', !!done);
    el.classList.toggle('is-active', !!active && !done);
  }

  function updateFlow() {
    var n = state.selected.size;
    var keyOk = !!(state.key && state.key.valid);
    var ready = n > 0 && keyOk;
    var built = !!state.build;
    setFlowStep(els.stepDevices, n > 0, n === 0);
    setFlowStep(els.stepKey, keyOk, n > 0 && !keyOk);
    setFlowStep(els.stepBuild, built, ready && !built);
    if (els.stepDevicesNote) els.stepDevicesNote.textContent = n ? ('已选 ' + n + ' 台') : '待勾选';
    if (els.stepKeyNote) {
      els.stepKeyNote.textContent = keyOk
        ? ('0x' + String(state.key.hex || '').replace(/^0x/i, '').toUpperCase())
        : '4 位 HEX';
    }
    if (els.stepBuildNote) {
      els.stepBuildNote.textContent = built ? '可下载' : (ready ? '就绪' : '待生成');
    }
  }

  /* ------------------------------------------------------------ 密钥 */
  function normalizeKeyText(raw) {
    return String(raw || '').toUpperCase().replace(/[^0-9A-F]/g, '').slice(0, 4);
  }

  function colorKeyState(kind) {
    var field = els.keyField;
    if (!field) return;
    field.classList.remove('is-valid', 'is-invalid', 'is-checking', 'has-key');
    if (kind) field.classList.add(kind);
    if (state.key.text) field.classList.add('has-key');
  }

  function setKeyStatus(icon, text, kind) {
    if (els.keyStatusIcon) {
      els.keyStatusIcon.innerHTML = '<span class="status-dot"></span>';
    }
    if (els.keyStatusText) els.keyStatusText.textContent = text;
    colorKeyState(kind);
  }

  /* ---------------------------------------------------- 动效辅助 */
  var _reduceMotion = function () {
    return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  };

  /* 勾选设备：卡片弹一下 + 绿色对勾入场 */
  function pulseCard(card) {
    if (!card || _reduceMotion()) return;
    card.classList.remove('just-picked');
    /* 强制回流，保证连续勾选也能重播 */
    void card.offsetWidth;
    card.classList.add('just-picked');
    setTimeout(function () { card.classList.remove('just-picked'); }, 560);
  }

  /* 密钥字符逐位跳动（每次输入让最新一位"落定"） */
  var _keyPulseTimer = null;
  function pulseKeyField() {
    if (!els.keyField || _reduceMotion()) return;
    els.keyField.classList.remove('key-typing');
    /* 强制回流，保证连续输入也能重播动画 */
    void els.keyField.offsetWidth;
    els.keyField.classList.add('key-typing');
    /* 清掉上一次的定时器，避免它把这次刚加上的类名移除 */
    if (_keyPulseTimer) clearTimeout(_keyPulseTimer);
    _keyPulseTimer = setTimeout(function () {
      if (els.keyField) els.keyField.classList.remove('key-typing');
      _keyPulseTimer = null;
    }, 420);
  }

  /* 数字翻滚：SYNC1 / SYNC0 变化时滚一下 */
  var _rollTimers = new WeakMap();
  function rollNumber(el, value) {
    if (!el) return;
    var next = (value === null || value === undefined || value === '') ? '—' : String(value);
    if (el.textContent === next) return;
    el.textContent = next;
    if (_reduceMotion()) return;
    el.classList.remove('num-roll');
    void el.offsetWidth;
    el.classList.add('num-roll');
    var old = _rollTimers.get(el);
    if (old) clearTimeout(old);
    _rollTimers.set(el, setTimeout(function () {
      el.classList.remove('num-roll');
      _rollTimers.delete(el);
    }, 420));
  }

  function setKeyStats(hex, decimal, sync1, sync0) {
    rollNumber(els.statSync1, sync1);
    rollNumber(els.statSync0, sync0);
    rollNumber(els.statDecimal, (decimal === null || decimal === undefined) ? null : decimal);
    if (els.sumKey) els.sumKey.textContent = hex || '—';
  }

  function clearKey() {
    state.key = { text: '', hex: '', decimal: null, sync1: '', sync0: '', valid: false, checking: false };
    setKeyStats('', null, '', '');
    showSuggest('');
    updateSelectionUI();
  }

  function showSuggest(suggest) {
    var box = els.keySuggest;
    if (!box) return;
    if (!suggest) { box.classList.add('hidden'); box.innerHTML = ''; return; }
    box.classList.remove('hidden');
    box.innerHTML = '建议改用 <b class="mono">' + esc(suggest) + '</b> ' +
      '<button type="button" class="btn btn-soft btn-xs" id="suggest-apply">应用</button>';
    var btn = box.querySelector('#suggest-apply');
    if (btn) btn.addEventListener('click', function () {
      setKeyInputValue(suggest.replace(/^0x/i, ''));
      validateKey();
    });
  }

  function setKeyInputValue(text) {
    if (!els.keyInput) return;
    els.keyInput.value = text;
    state.key.text = text;
    colorKeyState(state.key.text ? '' : null);
  }

  var keyTimer = null;

  function onKeyInput() {
    var text = normalizeKeyText(els.keyInput.value);
    if (els.keyInput.value !== text) els.keyInput.value = text;
    state.key.text = text;
    pulseKeyField();
    showSuggest('');
    if (!text) { clearKey(); setKeyStatus(null, '4 位 HEX'); return; }
    if (text.length < 4) {
      state.key.valid = false;
      setKeyStats('', null, '', '');
      setKeyStatus(null, '还需 ' + (4 - text.length) + ' 位', 'is-checking');
      updateSelectionUI();
      return;
    }
    // 本地快速校验（规则来自 /api/devices.key_rules），再请求后端确认
    var local = localValidateKey(text);
    if (local.error) {
      state.key.valid = false;
      setKeyStats('', null, '', '');
      setKeyStatus('error', local.error, 'is-invalid');
      if (local.suggest) showSuggest(local.suggest);
      updateSelectionUI();
      return;
    }
    state.key.valid = false;
    setKeyStatus(null, '正在校验密钥…', 'is-checking');
    clearTimeout(keyTimer);
    keyTimer = setTimeout(function () { validateKey(); }, 220);
  }

  function localValidateKey(text) {
    if (!/^[0-9A-F]{4}$/.test(text)) return { error: '密钥必须是 4 位十六进制（0-9、A-F）' };
    var value = parseInt(text, 16);
    var rules = state.keyRules || {};
    var forbidden = (rules.forbidden || []).map(function (x) { return String(x).toUpperCase(); });
    if (forbidden.indexOf('0X' + text) >= 0) {
      return { error: '0x' + text + ' 是保留/危险同步字', suggest: suggestFor(text) };
    }
    var publicValues = (rules.public_sync_values || []).map(function (x) { return String(x).toUpperCase(); });
    if (publicValues.indexOf('0X' + text) >= 0) {
      return { error: '0x' + text + ' 与原厂 ID 同步字冲突，会破坏隔离性', suggest: suggestFor(text) };
    }
    return { value: value };
  }

  function suggestFor(text) {
    var value = parseInt(text, 16);
    if (!isFinite(value)) value = 0xD798;
    var rules = state.keyRules || {};
    var banned = {};
    (rules.forbidden || []).forEach(function (x) { banned[String(x).toUpperCase()] = 1; });
    (rules.public_sync_values || []).forEach(function (x) { banned[String(x).toUpperCase()] = 1; });
    for (var i = 1; i <= 8192; i++) {
      var cand = (value + i) & 0xFFFF;
      var hex = ('000' + cand.toString(16).toUpperCase()).slice(-4);
      if (!banned['0X' + hex]) return '0x' + hex;
    }
    return '0xD798';
  }

  function validateKey() {
    var text = state.key.text;
    if (text.length !== 4) return Promise.resolve();
    var seq = ++state.keySeq;
    state.key.checking = true;
    return apiPost('/api/key/validate', { text: text }).then(function (data) {
      if (seq !== state.keySeq) return;
      state.key.checking = false;
      state.key.valid = true;
      state.key.hex = data.key.hex;
      state.key.decimal = data.key.decimal;
      state.key.sync1 = data.key.sync1;
      state.key.sync0 = data.key.sync0;
      setKeyStats(data.key.hex, data.key.decimal, data.key.sync1, data.key.sync0);
      setKeyStatus('ok', '密钥有效', 'is-valid');
      showSuggest('');
      updateSelectionUI();
    }).catch(function (err) {
      if (seq !== state.keySeq) return;
      state.key.checking = false;
      state.key.valid = false;
      setKeyStats('', null, '', '');
      setKeyStatus('error', err.message || '密钥不合法', 'is-invalid');
      if (err.data && err.data.suggest) showSuggest(err.data.suggest);
      updateSelectionUI();
    });
  }

  function randomKey() {
    if (!els.btnRandom) return;
    els.btnRandom.disabled = true;
    apiPost('/api/key/random', {}).then(function (data) {
      setKeyInputValue(data.key.hex.replace(/^0x/i, ''));
      state.key.valid = true;
      state.key.hex = data.key.hex;
      state.key.decimal = data.key.decimal;
      state.key.sync1 = data.key.sync1;
      state.key.sync0 = data.key.sync0;
      setKeyStats(data.key.hex, data.key.decimal, data.key.sync1, data.key.sync0);
      setKeyStatus('ok', '已生成随机密钥 · 请自行保存', 'is-valid');
      updateSelectionUI();
      toast('success', '随机密钥已生成', data.key.hex + '（SYNC1=' + data.key.sync1 + '，SYNC0=' + data.key.sync0 + '）');
    }).catch(function (err) {
      toast('error', '生成随机密钥失败', err.message);
    }).then(function () { els.btnRandom.disabled = false; });
  }

  function openDeriveModal() {
    openModal(
      '<div class="modal-head"><h3>口令派生密钥</h3></div>' +
      '<div class="modal-body">' +
        '<label class="modal-label" for="derive-input">口令</label>' +
        '<input class="modal-input" id="derive-input" type="text" placeholder="输入自定义口令…" autocomplete="off">' +
        '<p class="modal-error hidden" id="derive-error"></p>' +
      '</div>' +
      '<div class="modal-actions"><button type="button" class="btn btn-ghost" data-close-modal>取消</button>' +
        '<button type="button" class="btn btn-primary" id="derive-submit">派生</button></div>'
    );
    var root = els.modalRoot;
    root.querySelector('[data-close-modal]').addEventListener('click', closeModal);
    var input = root.querySelector('#derive-input');
    var errorEl = root.querySelector('#derive-error');
    var submit = root.querySelector('#derive-submit');
    function run() {
      var pass = (input.value || '').trim();
      if (!pass) { errorEl.textContent = '请先输入一句话密码'; errorEl.classList.remove('hidden'); return; }
      submit.disabled = true;
      apiPost('/api/key/derive', { passphrase: pass }).then(function (data) {
        closeModal();
        setKeyInputValue(data.key.hex.replace(/^0x/i, ''));
        state.key.valid = true;
        state.key.hex = data.key.hex;
        state.key.decimal = data.key.decimal;
        state.key.sync1 = data.key.sync1;
        state.key.sync0 = data.key.sync0;
        setKeyStats(data.key.hex, data.key.decimal, data.key.sync1, data.key.sync0);
        setKeyStatus('ok', '由密码生成 · ' + data.key.hex, 'is-valid');
        updateSelectionUI();
      }).catch(function (err) {
        errorEl.textContent = err.message || '生成失败';
        errorEl.classList.remove('hidden');
      }).then(function () { submit.disabled = false; });
    }
    submit.addEventListener('click', run);
    input.addEventListener('keydown', function (ev) { if (ev.key === 'Enter') run(); });
  }

  /* ------------------------------------------------------ 密钥规则面板 */
  function renderKeyRules(rules) {
    if (!rules) return;
    if (els.rulesNote && rules.note) els.rulesNote.textContent = rules.note;
    if (els.forbiddenChips) {
      els.forbiddenChips.innerHTML = (rules.forbidden || []).map(function (v) {
        return '<span class="chip chip-danger mono">' + esc(v) + '</span>';
      }).join('');
    }
    if (els.publicChips) {
      els.publicChips.innerHTML = (rules.public_sync_values || []).map(function (v) {
        return '<span class="chip mono">' + esc(v) + '</span>';
      }).join('');
    }
  }

  /* ----------------------------------------------------------- 固件上传 */
  function openUploadModal(dev) {
    if (!dev) return;
    openModal(
      '<div class="modal-head"><h3>上传 ' + esc(dev.model || dev.name) + ' 原厂固件</h3>' +
        '<p>文件会被校验 sha256（只接受原厂版本），保存在 <code>' + esc((dev.firmware || {}).path || '') + '</code>。</p></div>' +
      '<div class="modal-body">' +
        '<div class="drop-hint" id="upload-drop"><span>' + svg(ICON.upload) + '</span>' +
          '<strong>点击选择或拖拽 .bin 文件到这里</strong></div>' +
        '<input type="file" id="upload-file" accept=".bin,application/octet-stream" class="sr-only">' +
        '<p class="modal-error hidden" id="upload-error"></p>' +
      '</div>' +
      '<div class="modal-actions"><button type="button" class="btn btn-ghost" data-close-modal>取消</button></div>'
    );
    var root = els.modalRoot;
    root.querySelector('[data-close-modal]').addEventListener('click', closeModal);
    var fileInput = root.querySelector('#upload-file');
    var drop = root.querySelector('#upload-drop');
    var errorEl = root.querySelector('#upload-error');
    drop.addEventListener('click', function () { fileInput.click(); });
    fileInput.addEventListener('change', function () {
      if (fileInput.files && fileInput.files[0]) uploadFirmware(dev, fileInput.files[0]);
    });
    drop.addEventListener('dragover', function (ev) { ev.preventDefault(); drop.classList.add('drop-target'); });
    drop.addEventListener('dragleave', function () { drop.classList.remove('drop-target'); });
    drop.addEventListener('drop', function (ev) {
      ev.preventDefault();
      var file = ev.dataTransfer.files && ev.dataTransfer.files[0];
      if (file) uploadFirmware(dev, file);
    });
    function showError(msg) { errorEl.textContent = msg; errorEl.classList.remove('hidden'); }
    // 供 uploadFirmware 使用
    dev.__showUploadError = showError;
  }

  function uploadFirmware(dev, file) {
    if (!dev) return;
    if (!/\.bin$/i.test(file.name)) {
      if (dev.__showUploadError) dev.__showUploadError('请选择 .bin 原厂固件文件');
      else toast('error', '文件类型不正确', '请选择 .bin 原厂固件');
      return;
    }
    var reader = new FileReader();
    reader.onload = function () {
      apiFetch('/api/firmware/upload?device=' + encodeURIComponent(dev.id), {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream', 'X-Filename': file.name },
        body: reader.result
      }).then(function () {
        closeModal();
        toast('success', '固件上传成功', (dev.model || dev.id) + ' 已就位，可以生成固件了。');
        loadDevices();
      }).catch(function (err) {
        var msg = err.message || '上传失败';
        if (err.data && err.data.expected) {
          msg += '\n期望 sha256：' + err.data.expected + '\n实际 sha256：' + err.data.actual;
        }
        if (dev.__showUploadError) dev.__showUploadError(msg);
        else toast('error', '固件上传失败', msg);
      });
    };
    reader.onerror = function () {
      toast('error', '读取文件失败', file.name);
    };
    reader.readAsArrayBuffer(file);
  }

  /* --------------------------------------------------------- 自动拉取官网固件 */
  function updateFwSyncStatus(overrideText, kind) {
    var statusEl = els.fwSyncStatus;
    var btn = els.btnAutoFetch;
    var lbl = els.btnAutoFetchLabel;
    var total = state.devices.length;
    var ready = 0;
    var fetchableMissing = 0;
    state.devices.forEach(function (d) {
      var fw = d.firmware || {};
      if (fw.present && fw.matches) ready += 1;
      else if (fw.fetchable) fetchableMissing += 1;
    });
    if (btn) btn.disabled = !!state.fetchingFirmware;
    if (lbl) {
      lbl.textContent = state.fetchingFirmware
        ? '正在拉取…'
        : (fetchableMissing > 0 ? ('拉取官方固件 (' + fetchableMissing + ')') : '拉取官方固件');
    }
    if (!statusEl) return;
    if (!total && !overrideText) {
      statusEl.classList.add('hidden');
      return;
    }
    statusEl.classList.remove('hidden', 'is-ok', 'is-warn', 'is-busy');
    if (overrideText) {
      statusEl.textContent = overrideText;
      statusEl.classList.add(kind === 'ok' ? 'is-ok' : (kind === 'busy' ? 'is-busy' : 'is-warn'));
      return;
    }
    if (ready === total && total > 0) {
      statusEl.textContent = '已就绪 ' + ready + '/' + total;
      statusEl.classList.add('is-ok');
    } else if (fetchableMissing > 0) {
      statusEl.textContent = '已就绪 ' + ready + '/' + total + ' · 可自动拉取 ' + fetchableMissing;
      statusEl.classList.add('is-warn');
    } else {
      statusEl.textContent = '已就绪 ' + ready + '/' + total;
      statusEl.classList.add('is-warn');
    }
  }

  function fetchSingleFirmware(deviceId) {
    if (!deviceId || state.fetchingDeviceIds[deviceId] || state.fetchingFirmware) return;
    state.fetchingDeviceIds[deviceId] = true;
    renderDevices();
    updateFwSyncStatus('正在从神牛官网拉取 ' + deviceId + '...', 'busy');
    apiPost('/api/firmware/fetch', { devices: [deviceId], force: false }).then(function (res) {
      delete state.fetchingDeviceIds[deviceId];
      var okCnt = Number(res.downloaded || 0) + Number(res.already_ready || 0);
      var failCnt = Number(res.failed || 0);
      return loadDevices().then(function () {
        if (failCnt > 0) {
          toast('warning', '固件拉取未完全成功', deviceId + ' 拉取失败，可尝试手动上传 .bin。');
        } else {
          toast('success', '官方固件已就绪', deviceId + (okCnt ? ' 已校验 SHA-256 并写入本地。' : ' 已完成同步。'));
        }
      });
    }).catch(function (err) {
      delete state.fetchingDeviceIds[deviceId];
      renderDevices();
      updateFwSyncStatus();
      toast('error', '拉取官方固件失败', err.message || '请稍后重试或手动上传 .bin');
    });
  }

  function autoFetchFirmware() {
    if (state.fetchingFirmware) return;
    var missingCount = 0;
    var fetchableMissing = 0;
    state.devices.forEach(function (d) {
      var fw = d.firmware || {};
      if (!fw.present || !fw.matches) {
        missingCount += 1;
        if (fw.fetchable) fetchableMissing += 1;
      }
    });
    if (missingCount === 0) {
      state.fetchingFirmware = true;
      updateFwSyncStatus('正在核对固件状态...', 'busy');
      apiGet('/api/firmware/status').then(function (st) {
        state.fetchingFirmware = false;
        state.fwStatus = st;
        var total = st.total != null ? st.total : state.devices.length;
        var ready = st.ready != null ? st.ready : total;
        updateFwSyncStatus('已就绪 ' + ready + '/' + total, ready === total ? 'ok' : 'warn');
        toast('success', '固件已全部就绪', '已就绪 ' + ready + '/' + total + ' 台设备原厂固件。');
      }).catch(function () {
        state.fetchingFirmware = false;
        updateFwSyncStatus();
        toast('info', '固件状态同步完成', '当前 ' + state.devices.length + ' 台设备原厂固件均已就绪。');
      });
      return;
    }

    state.fetchingFirmware = true;
    updateFwSyncStatus('正在从神牛官网拉取...', 'busy');
    renderDevices();
    apiPost('/api/firmware/fetch', { devices: 'missing', force: false }).then(function (res) {
      state.fetchingFirmware = false;
      var downloaded = Number(res.downloaded || 0);
      var ready = res.ready != null ? res.ready : state.devices.length;
      var total = res.total != null ? res.total : state.devices.length;
      var failed = Number(res.failed || 0);
      return loadDevices().then(function () {
        updateFwSyncStatus('已就绪 ' + ready + '/' + total, failed === 0 && ready === total ? 'ok' : 'warn');
        if (failed > 0) {
          toast('warning', '部分官方固件拉取失败', '本次下载 ' + downloaded + ' 台，失败 ' + failed + ' 台。');
        } else {
          toast('success', '官方固件拉取完成', '新增下载 ' + downloaded + ' 台，当前就绪 ' + ready + '/' + total + '。');
        }
      });
    }).catch(function (err) {
      state.fetchingFirmware = false;
      renderDevices();
      updateFwSyncStatus();
      var hint = fetchableMissing > 0 ? (err.message || '拉取失败') : '后端暂不支持自动拉取或暂无可拉取镜像';
      toast('error', '拉取官方固件失败', hint);
    });
  }

  /* ------------------------------------------------------------- 生成 */
  function setGenerating(on) {
    state.generating = on;
    if (els.generateSpinner) els.generateSpinner.classList.toggle('hidden', !on);
    if (els.btnGenerate) {
      els.btnGenerate.disabled = on || !(state.selected.size > 0 && state.key.valid);
      els.btnGenerate.classList.toggle('spinning', on);
    }
    if (els.generateLabel) els.generateLabel.textContent = on ? '正在生成…' : '生成并导出';
    syncWizardGates();
  }

  function renderProgress(hasAutoFetch) {
    if (!els.panelResult) return;
    els.panelResult.classList.remove('hidden');
    if (els.resultPill) els.resultPill.textContent = '生成中';
    if (els.resultActions) els.resultActions.innerHTML = '';
    if (els.resultRoot) {
      els.resultRoot.innerHTML =
        '<div class="progress-card">' +
          '<div class="progress-head">' +
            '<span class="spinner-lg spinning" aria-hidden="true"></span>' +
            '<div><h3>正在生成固件…</h3><p class="progress-note">' +
              (hasAutoFetch ? '含缺失原厂固件自动从神牛官网拉取、SHA-256 校验、补丁与打包，请稍候。' : '补丁、打包与离线验证在服务端完成，请稍候。') +
            '</p></div>' +
          '</div>' +
          '<ul class="progress-steps" id="progress-steps">' +
            '<li class="progress-step is-done" data-step="0"><span class="step-dot"></span>校验密钥</li>' +
            '<li class="progress-step" data-step="1"><span class="step-dot"></span>' + (hasAutoFetch ? '拉取并校验原厂固件' : '读取原厂固件') + '</li>' +
            '<li class="progress-step" data-step="2"><span class="step-dot"></span>原位打补丁</li>' +
            '<li class="progress-step" data-step="3"><span class="step-dot"></span>验证并导出</li>' +
          '</ul>' +
        '</div>';
      var steps = els.resultRoot.querySelectorAll('.progress-step');
      var i = 0;
      var timer = setInterval(function () {
        i += 1;
        if (i >= steps.length || !document.body.contains(steps[0])) { clearInterval(timer); return; }
        steps[i].classList.add('is-done');
      }, 900);
      state._progressTimer = timer;
    }
  }

  function generate() {
    if (state.generating) return;
    if (!state.selected.size) { toast('warning', '还没有选择设备', '请至少勾选一台设备。'); return; }
    if (!state.key.valid) { toast('warning', '密钥不合法', '请输入合法的 4 位十六进制密钥。'); return; }
    var hasAutoFetch = Array.from(state.selected).some(function (id) {
      var d = deviceById(id);
      var fw = (d && d.firmware) || {};
      return !fw.matches && !!fw.fetchable;
    });
    setGenerating(true);
    renderProgress(hasAutoFetch);
    gotoStep(3, { silent: true });
    var body = {
      key: state.key.hex,
      devices: Array.from(state.selected),
      verify: els.optVerify ? els.optVerify.checked : true,
      container: els.optContainer ? els.optContainer.checked : false,
      auto_fetch: true
    };
    var activeOpts = collectNonDefaultOptions();
    if (activeOpts) body.options = activeOpts;
    apiPost('/api/generate', body).then(function (data) {
      if (state._progressTimer) clearInterval(state._progressTimer);
      var fetchedList = (data && data.fetched) || (data && data.build && data.build.fetched) || [];
      state.build = data.build;
      if (fetchedList.length && state.build) state.build.fetched = fetchedList;
      renderBuild(data.build);
      loadHistory();
      if (fetchedList.length) loadDevices().catch(function () {});
      gotoStep(3);
      var msg = fetchedList.length
        ? ('自动拉取 ' + fetchedList.length + ' 台官网原厂固件并生成 ' + data.build.files.length + ' 个文件。')
        : (data.build.files.length + ' 个文件，向下查看下载与刷写步骤。');
      toast('success', '固件生成完成', msg);
    }).catch(function (err) {
      if (state._progressTimer) clearInterval(state._progressTimer);
      renderGenerateError(err);
      toast('error', '生成失败', err.message);
    }).then(function () {
      setGenerating(false);
    });
  }

  function renderGenerateError(err) {
    if (!els.panelResult) return;
    els.panelResult.classList.remove('hidden');
    if (els.resultPill) els.resultPill.textContent = '失败';
    if (els.resultActions) els.resultActions.innerHTML = '';
    if (els.resultRoot) {
      els.resultRoot.innerHTML =
        '<div class="result-error">' +
          '<span class="result-error-icon">' + svg(ICON.alert) + '</span>' +
          '<div><h3>生成失败</h3><p>' + esc(err.message || '未知错误') + '</p>' +
            '<div class="result-error-actions"><button type="button" class="btn btn-soft btn-sm" id="retry-generate">重试</button></div>' +
          '</div>' +
        '</div>';
      var retry = els.resultRoot.querySelector('#retry-generate');
      if (retry) retry.addEventListener('click', generate);
    }
  }

  function patchLogTable(log) {
    if (!log || !log.length) return '<p class="detail-count">无补丁点记录</p>';
    return '<div class="patch-table-wrap"><table class="patch-table"><thead><tr>' +
      '<th>地址</th><th>偏移</th><th>原字节</th><th>新字节</th><th>说明</th></tr></thead><tbody>' +
      log.map(function (p) {
        return '<tr><td>' + esc(p.addr || '') + '</td>' +
          '<td>' + (typeof p.offset === 'number' ? '0x' + p.offset.toString(16).toUpperCase() : '') + '</td>' +
          '<td>' + esc(p.before || '') + '</td><td>' + esc(p.after || '') + '</td>' +
          '<td>' + esc(p.desc || '') + '</td></tr>';
      }).join('') + '</tbody></table></div>';
  }

  function verifyList(results) {
    if (!results || !results.length) return '<p class="detail-count">未执行离线验证</p>';
    return '<ul class="verify-list">' + results.map(function (r) {
      return '<li class="verify-item"><span class="verify-badge ' + (r.ok ? 'pass' : 'fail') + '">' +
        (r.ok ? 'PASS' : 'FAIL') + '</span><span>' + esc(r.msg || '') + '</span></li>';
    }).join('') + '</ul>';
  }

  /* 刷入后使用教程：通用步骤 + 按本次生成设备生成的密钥开关对照表 */
  function usageDeviceCard(file) {
    var dev = deviceById(file.device);
    var name = (dev && (dev.model || dev.name)) || file.name || file.device;
    var isTrigger = !!(dev && dev.kind === 'trigger');
    var usage = getDeviceUsage(dev || file.device);
    return '' +
      '<div class="usage-device">' +
        '<div class="usage-device-head">' +
          '<span class="usage-device-name">' + esc(name) + '</span>' +
          '<span class="kind-tag ' + (isTrigger ? 'kind-trigger' : 'kind-flash') + '">' +
            (isTrigger ? '引闪器' : '闪光灯') + '</span>' +
        '</div>' +
        '<span class="usage-device-switch">' + esc(usage.on) + '</span>' +
        (usage.tip ? '<span class="usage-device-tip">' + esc(usage.tip) + '</span>' : '') +
      '</div>';
  }

  function renderUsageGuide(build) {
    var files = (build.files || []).slice();
    if (!files.length) return '';
    // 引闪器在前、闪光灯在后，与设备选择区顺序一致
    var rank = function (file) {
      var dev = deviceById(file.device);
      return dev && dev.kind === 'trigger' ? 0 : 1;
    };
    files.sort(function (a, b) { return rank(a) - rank(b); });
    return '' +
      '<section class="usage-guide" aria-labelledby="usage-title">' +
        '<header class="usage-head">' +
          '<span class="usage-icon" aria-hidden="true">' + ico('book', 16) + '</span>' +
          '<div class="usage-heading">' +
            '<h3 id="usage-title">实机开关对照</h3>' +
            '<div class="usage-flow-pills mono">' +
              '<span>01 G3 刷入 .bin</span>' +
              '<span>02 开启密钥开关</span>' +
              '<span>03 同 CH 实拍</span>' +
              '<span>04 原厂可回滚</span>' +
            '</div>' +
          '</div>' +
        '</header>' +
        '<div class="usage-switch">' +
          '<div class="usage-devices">' + files.map(usageDeviceCard).join('') + '</div>' +
        '</div>' +
      '</section>';
  }

  /* 教程步骤依次点亮：逐个加 is-in，形成「小动画」 */
  function playUsageAnimation() {
    var list = document.querySelector('.usage-steps');
    if (!list) return;
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      list.classList.remove('is-animating');
      Array.prototype.forEach.call(list.children, function (li) { li.classList.add('is-in'); });
      return;
    }
    var items = Array.prototype.slice.call(list.children);
    /* 先挂上动画态（此时才隐藏），再逐个点亮；即使中途出错也保证最终可见 */
    list.classList.add('is-animating');
    items.forEach(function (li) { li.classList.remove('is-in'); });
    items.forEach(function (li, i) {
      setTimeout(function () { li.classList.add('is-in'); }, 140 + i * 190);
    });
    /* 保险：无论如何，动画结束后全部可见并解除隐藏态 */
    setTimeout(function () {
      items.forEach(function (li) { li.classList.add('is-in'); });
      list.classList.remove('is-animating');
    }, 140 + items.length * 190 + 600);
  }

  /* 生成成功的一次性庆祝动画（缩放对勾 + 光环） */
  function playSuccessBurst() {
    var host = els.panelResult;
    if (!host) return;
    var old = host.querySelector('.success-burst');
    if (old) old.parentNode.removeChild(old);
    var el = document.createElement('div');
    el.className = 'success-burst';
    el.setAttribute('aria-hidden', 'true');
    el.innerHTML =
      '<span class="success-ring"></span>' +
      '<span class="success-check">' +
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" ' +
        'stroke-linecap="round" stroke-linejoin="round"><path d="m5 12.5 4.6 4.6L19 7.4"/></svg>' +
      '</span>';
    host.appendChild(el);
    setTimeout(function () {
      if (el.parentNode) el.parentNode.removeChild(el);
    }, 1600);
  }

  function renderBuild(build) {
    if (!els.panelResult) return;
    els.panelResult.classList.remove('hidden');
    var verifyAll = [];
    build.files.forEach(function (f) {
      (f.verify_results || []).forEach(function (r) { verifyAll.push(r.ok); });
    });
    var verifyOk = verifyAll.length > 0 && verifyAll.every(Boolean);
    if (els.resultPill) {
      els.resultPill.textContent = build.files.length + ' 个文件';
      els.resultPill.className = 'pill ' + (verifyOk ? 'pill-amber' : '');
    }
    if (els.resultActions) {
      els.resultActions.innerHTML = build.zip
        ? '<a class="btn btn-primary btn-zip-big" href="' + esc(build.zip) + '" download>' +
          svg(ICON.zip) + '<span>下载全部 ZIP</span></a>'
        : '';
    }
    var keyText = build.key && build.key.hex ? build.key.hex : '';
    var filesHtml = build.files.map(function (f) {
      var badge = f.verify_results && f.verify_results.length
        ? (f.verify_results.every(function (r) { return r.ok; })
          ? '<span class="verify-badge pass">PASS</span>'
          : '<span class="verify-badge fail">FAIL</span>')
        : '';
      return '' +
        '<div class="file-card" data-testid="result-file" data-device-id="' + esc(f.device) + '">' +
          '<div class="file-card-head" role="button" tabindex="0" aria-expanded="false" ' +
            'title="点击展开完整信息">' +
            '<div class="file-name-wrap">' +
              '<div class="file-kind">' + esc(f.name || f.device) + '</div>' +
              '<div class="file-name mono">' + esc(f.filename) + '</div>' +
            '</div>' +
            '<div class="file-head-meta">' +
              '<span class="file-size mono">' + esc(fmtSize(f.size)) + '</span>' +
              badge +
              '<span class="file-toggle-hint" aria-hidden="true">展开</span>' +
            '</div>' +
            '<div class="file-actions">' +
              '<a class="btn btn-soft btn-sm" data-testid="download-link" href="' + esc(f.download || '#') + '"' +
                ' download title="下载固件">' + svg(ICON.download) + '<span>下载固件</span></a>' +
            '</div>' +
          '</div>' +
          '<div class="file-body">' +
          '<div class="file-meta">' +
            '<span class="file-meta-item">大小 <b class="mono">' + esc(fmtSize(f.size)) + '</b></span>' +
            '<span class="file-meta-item">补丁点 <b class="mono">' + esc(f.patch_count || 0) + '</b></span>' +
            '<span class="file-meta-item">验证 ' + badge + '</span>' +
          '</div>' +
          '<div class="file-sha">' +
            '<span class="sha-label">sha256</span><code class="mono">' + esc(f.sha256 || '') + '</code>' +
            '<button type="button" class="copy-btn" data-copy="' + esc(f.sha256 || '') + '">' +
              svg(ICON.copy) + '<span>复制</span></button>' +
          '</div>' +
          '<details class="detail"><summary>补丁点明细（' + esc(f.patch_count || 0) + '）</summary>' +
            patchLogTable(f.patch_log) + '</details>' +
          '<details class="detail"><summary>离线验证（' +
            ((f.verify_results || []).filter(function (r) { return r.ok; }).length) + '/' +
            (f.verify_results || []).length + '）</summary>' + verifyList(f.verify_results) + '</details>' +
          (f.warnings && f.warnings.length
            ? '<ul class="warn-list">' + f.warnings.map(function (w) {
              return '<li>' + esc(w) + '</li>';
            }).join('') + '</ul>'
            : '') +
          (f.extra_files && f.extra_files.length
            ? '<div class="file-meta"><span class="file-meta-item">额外文件：' +
              f.extra_files.map(function (n) {
                return '<a class="file-chip mono" href="/api/builds/' + encodeURIComponent(build.id) + '/' +
                  encodeURIComponent(n) + '" download>' + esc(n) + '</a>';
              }).join(' ') + '</span></div>'
            : '') +
          '</div>' +
        '</div>';
    }).join('');

    els.resultRoot.innerHTML =
      '<div class="build-head">' +
        '<div class="build-head-main">' +
          '<div class="build-title-row"><h3>生成完成</h3><span class="pill mono">' + esc(build.id) + '</span>' +
            (build.fetched && build.fetched.length ? ('<span class="badge badge-green">' + ico('cloudDownload', 12) + '<span>自动拉取 ' + esc(build.fetched.length) + ' 台原厂固件</span></span>') : '') +
          '</div>' +
          '<p class="build-meta">密钥 <b class="mono">' + esc(keyText) + '</b> · ' +
            esc(build.files.length) + ' 个文件 · <span class="build-time">' + esc(fmtDateTime(build.created)) + '</span></p>' +
        '</div>' +
        '<div class="build-head-tools">' +
          '<button type="button" class="btn btn-soft btn-sm" id="btn-build-to-catalog">' + ico('shieldCheck', 14) + '<span>查看功能与影响</span></button>' +
        '</div>' +
      '</div>' +
      '<div class="file-list">' + filesHtml + '</div>' +
      renderUsageGuide(build);

    var btnCatalog = els.resultRoot.querySelector('#btn-build-to-catalog');
    if (btnCatalog) btnCatalog.addEventListener('click', function () {
      setView('catalog');
    });

    Array.prototype.forEach.call(els.resultRoot.querySelectorAll('.copy-btn'), function (btn) {
      btn.addEventListener('click', function () {
        copyText(btn.getAttribute('data-copy') || '', btn);
      });
    });
    /* 固件卡片缩略：点标题行展开/收起完整信息（下载按钮不触发） */
    Array.prototype.forEach.call(els.resultRoot.querySelectorAll('.file-card'), function (card) {
      var head = card.querySelector('.file-card-head');
      if (!head) return;
      function toggle() {
        var open = card.classList.toggle('is-open');
        head.setAttribute('aria-expanded', open ? 'true' : 'false');
        var hint = head.querySelector('.file-toggle-hint');
        if (hint) hint.textContent = open ? '收起' : '展开';
      }
      head.addEventListener('click', function (ev) {
        if (ev.target.closest && ev.target.closest('a[href]')) return;
        toggle();
      });
      head.addEventListener('keydown', function (ev) {
        if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); toggle(); }
      });
    });
    // 演示模式下拦截下载
    if (state.mock) {
      Array.prototype.forEach.call(els.resultRoot.querySelectorAll('a[download]'), function (a) {
        a.addEventListener('click', function (ev) {
          ev.preventDefault();
          toast('info', '演示模式', '启动后端服务后即可下载真实固件。');
        });
      });
    }
    updateFlow();
    playSuccessBurst();
    playUsageAnimation();
    els.panelResult.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  function copyText(text, btn) {
    function done() {
      var old = btn.innerHTML;
      btn.innerHTML = svg(ICON.check) + '<span>已复制</span>';
      setTimeout(function () { btn.innerHTML = old; }, 1500);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(function () { fallback(); });
    } else fallback();
    function fallback() {
      try {
        var ta = document.createElement('textarea');
        ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
        document.body.appendChild(ta); ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
        done();
      } catch (e) { toast('error', '复制失败', '请手动选择文本复制'); }
    }
  }

  /* ------------------------------------------------------------- 历史 */
  var HISTORY_PREVIEW = 6;

  function historyFileChip(build, file) {
    var href = build.id ? '/api/builds/' + encodeURIComponent(build.id) + '/' + encodeURIComponent(file.filename) : '#';
    return '<a class="file-chip" href="' + esc(href) + '" download data-mock-link="' + (state.mock ? '1' : '') + '">' +
      '<span>' + esc(file.device || '') + '</span><span class="mono">' + esc(file.filename || '') + '</span></a>';
  }

  function historyItemHtml(b) {
    var chips = (b.files || []).map(function (f) { return historyFileChip(b, f); }).join('');
    return '' +
      '<div class="history-item" data-testid="history-item">' +
        '<span class="history-dot" aria-hidden="true"></span>' +
        '<span class="history-time mono">' + esc(shortClock(b.created)) + '</span>' +
        '<div class="history-main">' +
          '<div class="history-top">' +
            '<span class="history-key mono">' + esc(b.key || '') + '</span>' +
            '<span class="history-id mono">' + esc(b.id || '') + '</span>' +
          '</div>' +
          '<div class="history-files">' + chips + '</div>' +
        '</div>' +
        '<div class="history-actions">' +
          (b.zip ? '<a class="btn btn-ghost btn-xs" href="' + esc(b.zip) + '" download>ZIP</a>' : '') +
        '</div>' +
      '</div>';
  }

  function renderHistory() {
    if (!els.historyRoot) return;
    var builds = state.history || [];
    if (els.historyCount) els.historyCount.textContent = builds.length + ' 条';
    if (!builds.length) {
      els.historyRoot.innerHTML =
        '<div class="empty"><span class="empty-icon">' + svg(ICON.clock) + '</span>' +
        '<strong>还没有生成记录</strong><p>生成一次固件后，历史会出现在这里。</p></div>';
      return;
    }

    var expanded = !!state.historyExpanded;
    var shown = expanded ? builds : builds.slice(0, HISTORY_PREVIEW);
    var fileTotal = builds.reduce(function (sum, b) { return sum + ((b.files || []).length); }, 0);
    var today = shortDay(new Date().toISOString());

    // 按日期分组，形成轻量时间线
    var days = [];
    var byDay = {};
    shown.forEach(function (b) {
      var key = shortDay(b.created);
      if (!byDay[key]) { byDay[key] = { key: key, items: [] }; days.push(byDay[key]); }
      byDay[key].items.push(b);
    });

    var html = '' +
      '<div class="history-overview">' +
        '<span>共 <b>' + builds.length + '</b> 次生成</span>' +
        '<span class="sep" aria-hidden="true"></span>' +
        '<span>涉及 <b>' + fileTotal + '</b> 个固件</span>' +
        '<span class="sep" aria-hidden="true"></span>' +
        '<span>最近一次 <b>' + esc(shortTime(builds[0].created)) + '</b></span>' +
      '</div>' +
      '<div class="history-list">' + days.map(function (day) {
        var label = day.key === today ? ('今天 · ' + day.key) : day.key;
        return '' +
          '<section class="history-day" aria-label="' + esc(label) + '">' +
            '<div class="history-day-head">' + esc(label) +
              '<span class="count">' + day.items.length + ' 条</span></div>' +
            '<div class="history-rows">' + day.items.map(historyItemHtml).join('') + '</div>' +
          '</section>';
      }).join('') + '</div>';

    if (builds.length > HISTORY_PREVIEW) {
      html += '<button type="button" class="history-more" id="history-more">' +
        (expanded ? '收起历史记录' : '显示全部 ' + builds.length + ' 条记录') + '</button>';
    }
    els.historyRoot.innerHTML = html;

    var more = els.historyRoot.querySelector('#history-more');
    if (more) more.addEventListener('click', function () {
      state.historyExpanded = !state.historyExpanded;
      renderHistory();
    });
    if (state.mock) {
      Array.prototype.forEach.call(els.historyRoot.querySelectorAll('a[download]'), function (a) {
        a.addEventListener('click', function (ev) {
          ev.preventDefault();
          toast('info', '演示模式', '启动后端服务后即可下载真实固件。');
        });
      });
    }
  }

  /* -------------------------------------------------------- 数据加载 */
  function loadDevices() {
    state.loading = true;
    if (els.devicesGrid) {
      els.devicesGrid.innerHTML =
        '<div class="device-group"><div class="device-group-grid">' +
        '<div class="skeleton-card"></div><div class="skeleton-card"></div><div class="skeleton-card"></div>' +
        '</div></div>';
    }
    return apiGet('/api/devices').then(function (data) {
      state.devices = data.devices || [];
      state.keyRules = data.key_rules || null;
      var ids = {};
      state.devices.forEach(function (d) { ids[d.id] = true; });
      state.selected.forEach(function (id) { if (!ids[id]) state.selected.delete(id); });
      renderKeyRules(state.keyRules);
      renderDevices();
      if (els.deviceCount) els.deviceCount.textContent = String(state.devices.length);
      updateFwSyncStatus();
      setStatus('online', '服务已连接');
      setStatusMeta();
      state.loading = false;
      return state.devices;
    }).catch(function (err) {
      state.loading = false;
      state.devices = [];
      if (els.devicesGrid) els.devicesGrid.innerHTML = '';
      if (els.devicesEmpty) {
        els.devicesEmpty.classList.remove('hidden');
        els.devicesEmpty.innerHTML =
          '<span class="empty-icon">' + svg(ICON.alert) + '</span><strong>无法连接服务</strong>' +
          '<p>' + esc(err.message || '请确认后端服务已启动') + '</p>' +
          '<button type="button" class="btn btn-soft btn-sm" id="retry-load">重新连接</button>';
        var retry = els.devicesEmpty.querySelector('#retry-load');
        if (retry) retry.addEventListener('click', function () { bootData(); });
      }
      if (els.deviceCount) els.deviceCount.textContent = '—';
      setStatus('offline', '服务未连接');
      renderHistoryEmptyOffline();
      throw err;
    });
  }

  function renderHistoryEmptyOffline() {
    if (!els.historyRoot) return;
    if (els.historyCount) els.historyCount.textContent = '—';
    els.historyRoot.innerHTML =
      '<div class="empty"><span class="empty-icon">' + svg(ICON.alert) + '</span>' +
      '<strong>历史暂不可用</strong><p>连接服务后自动加载。</p></div>';
  }

  function setStatusMeta() {
    if (!els.statusChip) return;
    if (state.mock) {
      setStatus('online', '演示模式 · 内置数据');
    }
  }

  function loadHistory() {
    return apiGet('/api/builds').then(function (data) {
      state.history = (data.builds || []).slice(0, 20);
      renderHistory();
    }).catch(function () {
      if (!state.mock) renderHistoryEmptyOffline();
    });
  }

  function bootData() {
    loadDevices().then(function () { loadHistory(); }).catch(function () { /* handled */ });
  }

  /* ------------------------------------------------------------ 事件 */
  /* ------------------------------------------------------- 分步向导 */
  /* 一次只显示当前步骤：
       1 选择设备 → 2 设置密钥与选项 → 3 导出与刷写
     步骤是「显示层」的切换，所有 data-testid 元素始终存在于 DOM，
     只是被 hidden 隐藏，便于自动化测试与无障碍读屏。 */
  var WIZ_TOTAL = 3;

  function wizStepEl(n) { return document.querySelector('[data-wiz-step="' + n + '"]'); }

  function gotoStep(n, opts) {
    opts = opts || {};
    n = Math.max(1, Math.min(WIZ_TOTAL, Number(n) || 1));
    state.wizardStep = n;
    for (var i = 1; i <= WIZ_TOTAL; i += 1) {
      var el = wizStepEl(i);
      if (!el) continue;
      var isCur = i === n;
      el.hidden = !isCur;
      el.classList.toggle('is-current', isCur);
    }
    syncWizardGates();
    syncFlowToWizard();
    if (!opts.silent) {
      var cur = wizStepEl(n);
      if (cur && cur.scrollIntoView) {
        try { cur.scrollIntoView({ behavior: 'smooth', block: 'start' }); } catch (e) { cur.scrollIntoView(); }
      }
    }
    if (n === 2 && els.keyInput && opts.focusKey) {
      try { els.keyInput.focus(); } catch (e) { /* noop */ }
    }
  }

  /* 每步的前进条件：不满足时禁用「下一步」 */
  function syncWizardGates() {
    var n = state.selected.size;
    var keyOk = !!(state.key && state.key.valid);
    var next1 = document.querySelector('[data-wiz-next="1"]');
    if (next1) {
      next1.disabled = n === 0;
      next1.innerHTML = n === 0
        ? '<span>请先勾选设备</span>'
        : ('<span>下一步：设置密钥（已选 ' + n + ' 台）</span>' + ico('arrowRight', 15));
    }
    var hint2 = $('wiz2-hint');
    if (hint2) {
      if (state.generating) hint2.textContent = '正在生成…';
      else if (!keyOk) hint2.textContent = '待输入合法 4 位十六进制密钥';
      else if (n === 0) hint2.textContent = '待勾选设备';
      else hint2.textContent = '就绪 · 点击「生成并导出」';
    }
  }

  /* 顶部流程条跟随当前步骤 */
  function syncFlowToWizard() {
    var s = state.wizardStep || 1;
    setFlowStep(els.stepDevices, s > 1, s === 1);
    setFlowStep(els.stepKey, s > 2, s === 2);
    setFlowStep(els.stepBuild, s === 3 && !!state.build, s === 3 && !state.build);
  }

  function bindWizard() {
    document.addEventListener('click', function (ev) {
      var t = ev.target;
      if (!t || !t.closest) return;
      var jump = t.closest('[data-wiz-jump]');
      if (jump) {
        ev.preventDefault();
        var targetStep = Number(jump.getAttribute('data-wiz-jump')) || 1;
        if (targetStep === 1) {
          gotoStep(1);
        } else if (targetStep === 2) {
          if (!state.selected.size) { toast('warning', '请先选择设备', ''); return; }
          gotoStep(2, { focusKey: true });
        } else if (targetStep === 3) {
          if (!state.build) { toast('info', '尚未生成固件', ''); return; }
          gotoStep(3);
        }
        return;
      }
      var next = t.closest('[data-wiz-next]');
      if (next) {
        ev.preventDefault();
        gotoStep(Number(next.getAttribute('data-wiz-next')) + 1, { focusKey: true });
        return;
      }
      var back = t.closest('[data-wiz-back]');
      if (back) {
        ev.preventDefault();
        gotoStep(Number(back.getAttribute('data-wiz-back')));
        return;
      }
      var restart = t.closest('[data-wiz-restart]');
      if (restart) {
        ev.preventDefault();
        state.build = null;
        gotoStep(1);
        toast('info', '已重新开始', '可以重新选择设备与密钥。');
      }
    });
  }

  function bindEvents() {
    if (els.btnRefresh) els.btnRefresh.addEventListener('click', function () {
      els.btnRefresh.classList.add('spinning');
      bootData();
      if (state.activeView === 'synergy') loadSynergy(true);
      setTimeout(function () { els.btnRefresh.classList.remove('spinning'); }, 800);
      toast('info', '已刷新', '');
    });
    if (els.btnSelectAll) els.btnSelectAll.addEventListener('click', function () {
      var list = state.devices.filter(matchesDeviceFilter);
      list.forEach(function (d) {
        if (d.firmware && d.firmware.matches) state.selected.add(d.id);
      });
      renderDevices();
      toast('info', '已全选', '仅勾选当前视图中固件已就位的设备。');
    });
    if (els.btnClearSelect) els.btnClearSelect.addEventListener('click', function () {
      state.selected.clear();
      renderDevices();
    });
    if (els.btnAutoFetch) els.btnAutoFetch.addEventListener('click', function () {
      autoFetchFirmware();
    });
    if (els.deviceSearch) {
      els.deviceSearch.addEventListener('input', function () {
        state.deviceQuery = els.deviceSearch.value || '';
        if (els.deviceSearchClear) els.deviceSearchClear.classList.toggle('hidden', !state.deviceQuery);
        renderDevices();
      });
    }
    if (els.deviceSearchClear) {
      els.deviceSearchClear.addEventListener('click', function () {
        state.deviceQuery = '';
        if (els.deviceSearch) els.deviceSearch.value = '';
        els.deviceSearchClear.classList.add('hidden');
        renderDevices();
      });
    }
    if (els.deviceFilterChips) {
      els.deviceFilterChips.addEventListener('click', function (ev) {
        var btn = ev.target && ev.target.closest ? ev.target.closest('[data-filter]') : null;
        if (!btn) return;
        state.deviceFilter = btn.getAttribute('data-filter') || 'all';
        Array.prototype.forEach.call(els.deviceFilterChips.querySelectorAll('[data-filter]'), function (b) {
          b.classList.toggle('is-active', b === btn);
        });
        renderDevices();
      });
    }
    if (els.modeNav) {
      els.modeNav.addEventListener('click', function (ev) {
        var tab = ev.target && ev.target.closest ? ev.target.closest('[data-view]') : null;
        if (!tab) return;
        setView(tab.getAttribute('data-view'));
      });
    }
    if (els.keyInput) {
      els.keyInput.addEventListener('input', onKeyInput);
      els.keyInput.addEventListener('keydown', function (ev) {
        if (ev.key === 'Enter') { ev.preventDefault(); generate(); }
      });
    }
    if (els.btnRandom) els.btnRandom.addEventListener('click', randomKey);
    if (els.btnDerive) els.btnDerive.addEventListener('click', openDeriveModal);
    if (els.btnGenerate) els.btnGenerate.addEventListener('click', generate);
    if (els.optVerify) els.optVerify.addEventListener('change', updateOptionSummary);
    if (els.optContainer) els.optContainer.addEventListener('change', updateOptionSummary);
    if (els.btnRefreshHistory) els.btnRefreshHistory.addEventListener('click', function () {
      loadHistory();
      toast('info', '历史已刷新', '');
    });
    var jumpHist = $('btn-jump-history');
    if (jumpHist) jumpHist.addEventListener('click', function () {
      var drawer = $('history-drawer');
      if (drawer) drawer.open = true;
    });
    document.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape') { closeModal(); return; }
      if (ev.key === 'Enter' && !isTypingTarget(document.activeElement) && !state.generating) {
        if (state.activeView === 'studio' && state.wizardStep === 2 && state.selected.size > 0 && state.key.valid) {
          ev.preventDefault();
          generate();
        }
      }
    });
    updateOptionSummary();
  }

  var catalogState = { query: '', filter: 'all', bound: false };

  function fallbackFeatureSummary(dev) {
    if (dev && dev.feature_summary && Array.isArray(dev.feature_summary.added_features)) {
      return dev.feature_summary;
    }
    var usage = getDeviceUsage(dev) || {};
    var side = (usage.side_effect || '').trim() || '无（采用独立新增菜单槽位，原厂全部功能 100% 保留）';
    return {
      added_features: [
        { name: '独立 KEY 私有同步字 (KEY^ID)', effect: '防现场陌生引闪器误触，保留 CH+ID 双维度隔离，随时切回原厂。' },
        { name: '三层抗重放 / 功率与分组增强 (V9.1.2)', effect: (dev && dev.notes) ? String(dev.notes) : '支持独立抗重放开关、16 分组与功率扩展。' }
      ],
      original_impact: side,
      zero_impact: side.indexOf('无') === 0 || (side.indexOf('100% 保留') !== -1 && side.indexOf('禁用') === -1),
      toggle: usage.toggle || '',
      persistence: usage.persistence || ''
    };
  }

  function bindCatalogControls() {
    if (catalogState.bound) return;
    catalogState.bound = true;
    var searchEl = $('catalog-search');
    var chipsEl = $('catalog-filter-chips');
    var backBtn = $('btn-catalog-to-studio');
    if (searchEl) {
      searchEl.addEventListener('input', function () {
        catalogState.query = (searchEl.value || '').trim().toLowerCase();
        renderCatalog();
      });
    }
    if (chipsEl) {
      chipsEl.addEventListener('click', function (ev) {
        var btn = ev.target.closest('[data-cfilter]');
        if (!btn) return;
        catalogState.filter = btn.getAttribute('data-cfilter') || 'all';
        Array.prototype.forEach.call(chipsEl.querySelectorAll('[data-cfilter]'), function (el) {
          el.classList.toggle('is-active', el === btn);
        });
        renderCatalog();
      });
    }
    if (backBtn) {
      backBtn.addEventListener('click', function () { setView('studio'); });
    }
  }

  function renderCatalog() {
    bindCatalogControls();
    var root = $('catalog-root');
    var statsEl = $('catalog-stats');
    var countEl = $('catalog-count');
    if (!root) return;

    var all = state.devices || [];
    var flashes = 0, triggers = 0, zeroCount = 0;
    all.forEach(function (d) {
      if (d.kind === 'flash') flashes += 1; else triggers += 1;
      if (fallbackFeatureSummary(d).zero_impact) zeroCount += 1;
    });
    if (statsEl) {
      statsEl.innerHTML =
        '<div class="cat-stat"><span>全系支持</span><b>' + all.length + ' 款</b></div>' +
        '<div class="cat-stat"><span>闪光灯</span><b>' + flashes + ' 款</b></div>' +
        '<div class="cat-stat"><span>引闪器 / 接收器</span><b>' + triggers + ' 款</b></div>' +
        '<div class="cat-stat is-ok"><span>原厂功能零占用</span><b>' + zeroCount + ' 款</b></div>';
    }

    var q = catalogState.query;
    var f = catalogState.filter;
    var list = all.filter(function (d) {
      var fs = fallbackFeatureSummary(d);
      if (f === 'flash' && d.kind !== 'flash') return false;
      if (f === 'trigger' && d.kind === 'flash') return false;
      if (f === 'zero' && !fs.zero_impact) return false;
      if (f === 'caveat' && fs.zero_impact) return false;
      if (!q) return true;
      var hay = [
        d.id, d.name, d.model, d.firmware_version, d.notes,
        fs.original_impact, fs.toggle,
        fs.added_features.map(function (x) { return x.name + ' ' + x.effect; }).join(' ')
      ].join(' ').toLowerCase();
      return hay.indexOf(q) !== -1;
    });

    if (countEl) countEl.textContent = list.length + ' / ' + all.length + ' 款';
    if (!list.length) {
      root.innerHTML = '<div class="empty">没有匹配当前筛选条件的设备。</div>';
      return;
    }

    root.innerHTML = list.map(function (d) {
      var fs = fallbackFeatureSummary(d);
      var kindLabel = d.kind === 'flash' ? '闪光灯' : '引闪器 / 接收器';
      var impactBadge = fs.zero_impact
        ? '<span class="badge badge-green">原厂功能零占用</span>'
        : '<span class="badge badge-amber">含硬件/功能说明</span>';
      var featHtml = fs.added_features.map(function (item) {
        return '<li><b>' + esc(item.name) + '</b><span>' + esc(item.effect) + '</span></li>';
      }).join('');
      return (
        '<article class="cat-card">' +
          '<header class="cat-card-head">' +
            '<div class="cat-card-title">' +
              '<h3>' + esc(d.name || d.id) + '</h3>' +
              '<span class="pill mono">' + esc(d.id) + '</span>' +
              '<span class="pill">' + esc(kindLabel) + '</span>' +
              (d.firmware_version ? '<span class="pill mono">' + esc(d.firmware_version) + ' -> V9.1.2</span>' : '') +
              impactBadge +
            '</div>' +
            '<button type="button" class="btn btn-soft btn-xs cat-pick-btn" data-pick-id="' + esc(d.id) + '">去定制此设备</button>' +
          '</header>' +
          (d.danger_warning
            ? '<div class="device-danger-banner cat-danger-banner" role="alert"><strong>' + ico('alert', 13) + ' 变砖警示：</strong>' + esc(d.danger_warning) + '</div>'
            : '') +
          '<div class="cat-card-grid">' +
            '<div class="cat-col">' +
              '<h4>新增功能与作用</h4>' +
              '<ul class="cat-feat-list">' + featHtml + '</ul>' +
            '</div>' +
            '<div class="cat-col cat-col-impact">' +
              '<h4>原始功能影响与机内开关</h4>' +
              '<p class="cat-impact-text ' + (fs.zero_impact ? 'is-safe' : 'is-warn') + '">' + esc(fs.original_impact) + '</p>' +
              (fs.toggle ? '<p class="cat-meta-line"><b>开关方式：</b>' + esc(fs.toggle) + '</p>' : '') +
              (fs.persistence ? '<p class="cat-meta-line"><b>掉电记忆：</b>' + esc(fs.persistence) + '</p>' : '') +
            '</div>' +
          '</div>' +
        '</article>'
      );
    }).join('');

    Array.prototype.forEach.call(root.querySelectorAll('.cat-pick-btn'), function (btn) {
      btn.addEventListener('click', function () {
        var id = btn.getAttribute('data-pick-id');
        if (id && deviceById(id)) {
          state.selected.add(id);
          renderDevices();
          updateSelectionUI();
        }
        setView('studio');
        gotoStep(1);
        toast('success', '已选入定制清单', '已将 ' + id + ' 加入固件定制列表，可继续勾选或进入下一步。');
      });
    });
  }

  function setView(viewName) {
    var next = (viewName === 'catalog' || viewName === 'synergy') ? viewName : 'studio';
    state.activeView = next;
    var views = {
      studio: $('view-studio'),
      synergy: $('view-synergy'),
      catalog: $('view-catalog')
    };
    Object.keys(views).forEach(function (k) {
      if (views[k]) views[k].hidden = (k !== next);
    });
    if (els.modeNav) {
      Array.prototype.forEach.call(els.modeNav.querySelectorAll('[data-view]'), function (tab) {
        var on = tab.getAttribute('data-view') === next;
        tab.classList.toggle('is-active', on);
        tab.setAttribute('aria-selected', on ? 'true' : 'false');
      });
    }
    if (next === 'catalog') {
      renderCatalog();
    } else if (next === 'synergy') {
      loadSynergy(false);
    }
    try { window.scrollTo({ top: 0, behavior: 'smooth' }); } catch (e) { window.scrollTo(0, 0); }
  }

  function applyProfileToWizard(profile) {
    if (!profile) return;
    setView('studio');
    if (Array.isArray(profile.devices) && profile.devices.length) {
      state.selected.clear();
      profile.devices.forEach(function (id) {
        if (deviceById(id)) state.selected.add(id);
      });
      renderDevices();
    }
    var hex = normalizeKeyText(String(profile.key || '').replace(/^0x/i, ''));
    if (hex.length === 4) {
      gotoStep(2);
      setKeyInputValue(hex);
      validateKey();
    } else {
      gotoStep(1);
    }
    toast('success', '已应用方案「' + (profile.name || '未命名') + '」', '密钥 0x' + hex + '，已同步到固件定制向导。');
  }

  function updateOptionSummary() {
    if (els.sumVerify) els.sumVerify.textContent = els.optVerify && els.optVerify.checked ? '开' : '关';
    if (els.sumContainer) {
      var nonDef = collectNonDefaultOptions();
      var extraCount = 0;
      if (nonDef) {
        Object.keys(nonDef).forEach(function (did) { extraCount += Object.keys(nonDef[did]).length; });
      }
      els.sumContainer.textContent = (els.optContainer && els.optContainer.checked ? '开' : '关') +
        (extraCount > 0 ? (' · 含 ' + extraCount + ' 项增强') : '');
    }
  }

  /* ------------------------------------------------------------ 演示数据 */
  var MOCK_MODELS = [
    {
      id: 'x3c', name: 'Godox X3-C', kind: 'trigger', model: 'X3-C', firmware_version: 'V1.38', patched_fw_version: 'V9.1.2',
      base: '0x08004800', notes: 'V9.1.2 · 快捷面板独立 KEY 磁贴 + 双发兼容 · 16 分组 A-F/0-9 · ID锁 00–99 (KEY^ID) · 1/1024..1.1/1',
      out_name: 'X3_C_v1.38_app_key{key:04X}.bin',
      original_sha256: '45fdd9522c432f4be60a470741d3e5c12a7ee629eb2b277aed5187639f85ef62',
      firmware: { present: true, size: 1021468, matches: true, path: 'devices/x3c/firmware/X3_C_v1.38_app.bin' }
    },
    {
      id: 'x3pros', name: 'Godox X3 Pro (S)', kind: 'trigger', model: 'X3 Pro S', firmware_version: 'V1.11', patched_fw_version: 'V9.1.2',
      base: '0x08020000', notes: 'V9.1.2 · 独立菜单 KEY 开关 + 双发兼容 · 16 分组 A-F/0-9 · ID锁 00–99 · 1/1024..1.1/1',
      out_name: 'X3pro_S_v1.11_app_key{key:04X}.bin',
      original_sha256: '4b3465cab7975749dd3d109aa1b6f60ee065402869aa88d7b007325def90e103',
      firmware: { present: true, size: 1931868, matches: true, path: 'devices/x3pros/firmware/X3pro_S_v1.11_app.bin' }
    },
    {
      id: 'x3s', name: 'Godox X3-S', kind: 'trigger', model: 'X3-S', firmware_version: 'V1.25', patched_fw_version: 'V9.1.2',
      base: '0x08004800', notes: 'V9.1.2 · 独立 KEY 磁贴 / 长按拨轮 + 双发兼容 · 16 分组 A-F/0-9 · ID锁 00–99 · 1/1024..1.1/1',
      out_name: 'X3_S_v1.25_app_key{key:04X}.bin',
      original_sha256: '3cd40ef3f91369d3147c538cf6745f9308d82e14ad94c9bad9c8f129e0753e4d',
      firmware: { present: true, size: 1012268, matches: true, path: 'devices/x3s/firmware/X3_S_v1.25_app.bin' }
    },
    {
      id: 'x2ts', name: 'Godox X2T-S (Z01 / CM4)', kind: 'trigger', model: 'X2T-S Z01', firmware_version: 'V1.4', patched_fw_version: 'V9.1.2',
      base: '0x08003000', notes: 'V9.1.2 · X2T-S Z01 (CM4) · C.Fn 新增独立 KEY 项（原厂 BEEP 100% 保留）· 16 分组 A-F/0-9 · ID锁 00–99 · 1/1024..1.1/1',
      out_name: 'X2T-S_V1.4_key{key:04X}.bin',
      original_sha256: '478476447ff8d55496180facf578662dcbf9a1af0cf21f79df048b7df0a76efc',
      firmware: { present: true, size: 58628, matches: true, path: 'devices/x2ts/firmware/X2T-S_V1.4.bin' }
    },
    {
      id: 'x2ts_v1', name: 'Godox X2T-S (标准版 / 非 Z01 · CM0)', kind: 'trigger', model: 'X2T-S', firmware_version: 'V1.4', patched_fw_version: 'V9.1.2',
      base: '0x08003000', notes: 'V9.1.2 · X2T-S 标准版 (非 Z01 · CM0) · C.Fn 独立 KEY 项 · 16 分组 A-F/0-9 · ID锁 00–99 · 1/1024..1.1/1',
      out_name: 'X2T-S_V1.4_noZ01_key{key:04X}.bin',
      original_sha256: '5ef99293fb2182bd2b686e49b767b96384935efbd7a5a0323eae293d85f35c98',
      firmware: { present: true, size: 62576, matches: true, path: 'devices/x2ts_v1/firmware/X2T-S_V1.4.bin' }
    },
    {
      id: 'x2tc', name: 'Godox X2T-C (Z02)', kind: 'trigger', model: 'X2T-C Z02', firmware_version: 'V1.01', patched_fw_version: 'V9.1.2',
      base: '0x08005000', notes: 'V9.1.2 · X2T-C Z02 · C.Fn 新增独立 KEY 项（原厂 LIGHT 背光 100% 保留）· 16 分组 A-F/0-9 · ID锁 00–99 · 1/1024..1.1/1',
      out_name: 'X2TC_Z02_V1.01_key{key:04X}.bin',
      original_sha256: 'd185e4101ad61422f2ac2bc9ee7ade1e6c245c6002361dfd50ed5f9e7b90210b',
      firmware: { present: true, size: 79748, matches: true, path: 'devices/x2tc/firmware/X2TC_Z02_V1.01.bin' }
    },
    {
      id: 'ad100', name: 'Godox AD100 Pro', kind: 'flash', model: 'AD100 Pro', firmware_version: 'V1.2', patched_fw_version: 'V9.1.2',
      base: '0x08003000', notes: 'V9.1.2 · C.Fn 独立 KEY 开关 · 16 分组 A-F/0-9 · ID锁 00–99 · 1/1024..1/1..1.1/1',
      out_name: 'AD100pro_V1.2_key{key:04X}.bin',
      original_sha256: '3a3d3b917615bb20339f6c355ebe66d8d94e8199509c1e820007542c1ebf4e7c',
      firmware: { present: true, size: 50248, matches: true, path: 'devices/ad100pro/firmware/AD100pro_V1.2.bin' }
    },
    {
      id: 'ad200', name: 'Godox AD200 Pro', kind: 'flash', model: 'AD200 Pro', firmware_version: 'V1.60', patched_fw_version: 'V9.1',
      base: '0x08003000', notes: 'V9.1 · C.Fn 独立 KEY 开关 · 16 分组 A-F/0-9 · ID锁 00–99 · 1/1024..1/1..1.1/1',
      out_name: 'AD200pro_V1.60_key{key:04X}.bin',
      original_sha256: 'fc0f77f1eb1c9f9d6f1f96d15daa5722ae33a57fceffe1da02739530dd798bd0',
      firmware: { present: true, size: 46380, matches: true, path: 'devices/ad200pro/firmware/AD200pro_V1.60.bin' }
    },
    {
      id: 'v1c', name: 'Godox V1C', kind: 'flash', model: 'V1C', firmware_version: 'V2.0', patched_fw_version: 'V9.1.2',
      base: '0x08003000', notes: 'V9.1.2 · C.Fn 新增独立 KEY 项 + 屏蔽光控（原厂 LIGHT 保留）· TX/RX 标识 · 正常/RX 双模式 1/1024..1.1/1 · 16 分组',
      out_name: 'V1C_V2.0_key{key:04X}.bin',
      original_sha256: '4435dda84903cb97cfaf34f7eeb15ecb6168771d60b57da1c346e6a9ca36edfb',
      firmware: { present: true, size: 88032, matches: true, path: 'devices/v1c/firmware/V1C_V2.0.bin' }
    },
    {
      id: 'v1s', name: 'Godox V1S', kind: 'flash', model: 'V1S', firmware_version: 'V1.8', patched_fw_version: 'V9.1.2',
      base: '0x08003000', notes: 'V9.1.2 · C.Fn 新增独立 KEY 项 + 屏蔽光控（原厂 LIGHT 保留）· TX/RX 标识 · 正常/RX 双模式 1/1024..1.1/1 · 16 分组',
      out_name: 'V1S_V1.8_key{key:04X}.bin',
      original_sha256: '87a0600046e1b7c2198a7ac8fac15959bb3a5d582edf44d8e0df38706dcb917a',
      firmware: { present: true, size: 78500, matches: true, path: 'devices/v1s/firmware/V1S_V1.8.bin' }
    },
    {
      id: 'v860iiis', name: 'Godox V860III-S', kind: 'flash', model: 'V860III-S', firmware_version: 'V1.1', patched_fw_version: 'V9.1.2',
      base: '0x08003000', notes: 'V9.1.2 · C.Fn 新增独立 KEY 项 + 屏蔽光控（原厂 LIGHT 保留）· TX/RX 标识 · 正常/RX 双模式 1/1024..1.1/1 · 16 分组',
      out_name: 'V860IIIS_V1.1_key{key:04X}.bin',
      original_sha256: 'bdc8f3547808d121f15a6c58b9363c5792c957c2dce2a16b203276ab078d0b20',
      firmware: { present: true, size: 79300, matches: true, path: 'devices/v860iiis/firmware/V860IIIS_V1.1.bin' }
    },
    {
      id: 'v860iiic', name: 'Godox V860III-C', kind: 'flash', model: 'V860III-C', firmware_version: 'V1.3', patched_fw_version: 'V9.1.2',
      base: '0x08003000', notes: 'V9.1.2 · C.Fn 新增独立 KEY 项 + 屏蔽光控（原厂 LIGHT 保留）· TX/RX 标识 · 正常/RX 双模式 1/1024..1.1/1 · 16 分组',
      out_name: 'V860IIIC_V1.3_key{key:04X}.bin',
      original_sha256: '8530a7e85ce1098d64d72d7ea4a28f3fdfb489e3d39da49be1ffa166f6ba270d',
      firmware: { present: true, size: 87612, matches: true, fetchable: true, path: 'devices/v860iiic/firmware/V860IIIC_V1.3.bin' }
    },
    {
      id: 'v100c', name: 'Godox V100 C', kind: 'flash', model: 'V100 C', firmware_version: 'V1.0', patched_fw_version: 'V9.1.2',
      base: '0x08020000', notes: 'V9.1.2 · AMOLED 触控热靴灯 · 16 分组 A-F/0-9 · ID锁 00–99 · TX/RX · 屏蔽光控 · 正常/RX 双模式 1/1024..1.1/1',
      out_name: 'V100C_V1.0_key{key:04X}.bin',
      original_sha256: 'a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0',
      firmware: {
        present: false, size: null, matches: false, fetchable: true,
        official_url: 'https://www.godox.com/firmware-flash/',
        path: 'devices/v100c/firmware/V100C_V1.0.bin'
      }
    },
    {
      id: 'ad300proii', name: 'Godox AD300Pro II', kind: 'flash', model: 'AD300Pro II', firmware_version: 'V1.05', patched_fw_version: 'V9.1.2',
      base: '0x08020000', notes: 'V9.1.2 · TFT 彩屏外拍灯 · 独立 KEY 项 · 16 分组 A-F/0-9 · ID锁 00–99 · 1/1024..1.1/1 · 蓝牙常亮同步',
      out_name: 'AD300ProII_App_V1_05_key{key:04X}.bin',
      original_sha256: 'b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef01',
      firmware: { present: true, size: 131072, matches: true, fetchable: true, path: 'devices/ad300proii/firmware/AD300ProII_App_V1_05.bin' }
    },
    {
      id: 'xpro2c', name: 'Godox XProII-C', kind: 'trigger', model: 'XProII-C', firmware_version: 'V1.52', patched_fw_version: 'V9.1.2',
      base: '0x08005000', notes: 'V9.1.2 · 独立 C.Fn KEY 项 · 16 分组 A-F/0-9 全控 · ID锁 00–99 · 1/1024..1.1/1 · 蓝牙同步',
      out_name: 'XProIIC_V1.52_key{key:04X}.bin',
      original_sha256: 'c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef012',
      firmware: { present: true, size: 98304, matches: true, fetchable: true, path: 'devices/xpro2c/firmware/XProIIC_V1.52.bin' }
    },
    {
      id: 'x1rc', name: 'Godox X1R-C (G3)', kind: 'receiver', model: 'X1R-C', firmware_version: 'V26', patched_fw_version: 'V9.1',
      base: '0x08003000', notes: 'V9.1 · 微型接收器 · 按住 CH 开机切换 KEY · 16 分组 A-F/0-9 · 新增无线 ID 锁 00–99 · 1/1024..1.1/1',
      out_name: 'X1R-C_V26_key{key:04X}.bin',
      original_sha256: 'caceafa3695ecb6ca02743c80350d5d852974fde5c0556ef4985a9f89bc95559',
      firmware: { present: true, size: 24024, matches: true, fetchable: true, path: 'devices/x1rc/firmware/X1R-C_V26.bin' }
    }
  ];

  function mockRules() {
    var forbidden = ['0x0000', '0xFFFF', '0xAAAA', '0x5555', '0x8000'];
    var seen = {};
    var publicValues = [];
    for (var i = 0; i < 100; i++) {
      var v = Math.floor(50024 / (i + 1));
      var hex = '0x' + ('000' + v.toString(16).toUpperCase()).slice(-4);
      if (!seen[hex]) { seen[hex] = 1; publicValues.push(hex); }
    }
    return {
      width: 4, forbidden: forbidden, public_sync_values: publicValues,
      note: '密钥必须是 16 位值（4 位十六进制），且不能等于原厂 ID 能产生的同步字或保留值。'
    };
  }

  function fakeSha(seed) {
    var h = 2166136261 >>> 0;
    var out = '';
    var s = String(seed);
    for (var i = 0; i < 64; i++) {
      h ^= s.charCodeAt(i % s.length);
      h = Math.imul(h, 16777619) >>> 0;
      out += ((h >>> 28) & 0xF).toString(16);
    }
    return out;
  }

  function mockKeyObj(hexText) {
    var v = parseInt(hexText.replace(/^0x/i, ''), 16);
    return {
      hex: '0x' + ('000' + v.toString(16).toUpperCase()).slice(-4),
      decimal: v,
      sync1: '0x' + ('0' + ((v >> 8) & 0xFF).toString(16).toUpperCase()).slice(-2),
      sync0: '0x' + ('0' + (v & 0xFF).toString(16).toUpperCase()).slice(-2)
    };
  }

  function mockValidate(text) {
    var t = String(text || '').toUpperCase().replace(/^0X/, '');
    if (!/^[0-9A-F]{4}$/.test(t)) return { ok: false, error: '密钥必须是 4 位十六进制（0-9、A-F）' };
    var keyObj = mockKeyObj(t);
    var rules = mockRules();
    if (rules.forbidden.indexOf('0x' + t) >= 0) {
      return { ok: false, error: '0x' + t + ' 是保留/危险同步字', suggest: suggestFor(t) };
    }
    if (rules.public_sync_values.indexOf('0x' + t) >= 0) {
      return { ok: false, error: '0x' + t + ' 与原厂 ID 同步字冲突', suggest: suggestFor(t) };
    }
    return { ok: true, key: keyObj };
  }

  function mockFwStatus() {
    var total = MOCK_MODELS.length;
    var ready = 0;
    var missing = 0;
    var fetchable = 0;
    var devices = MOCK_MODELS.map(function (m) {
      var fw = m.firmware || {};
      var ok = !!(fw.present && fw.matches);
      if (ok) ready += 1;
      else missing += 1;
      if (fw.fetchable) fetchable += 1;
      return { id: m.id, present: !!fw.present, matches: !!fw.matches, fetchable: !!fw.fetchable, official_url: fw.official_url || null };
    });
    return { ok: true, total: total, ready: ready, missing: missing, fetchable: fetchable, devices: devices };
  }

  function mockFwFetch(body) {
    var target = body && body.devices;
    var list = [];
    if (target === 'all') {
      list = MOCK_MODELS.slice();
    } else if (Array.isArray(target)) {
      list = MOCK_MODELS.filter(function (m) { return target.indexOf(m.id) >= 0; });
    } else {
      list = MOCK_MODELS.filter(function (m) { return !(m.firmware && m.firmware.present && m.firmware.matches); });
    }
    var downloaded = 0;
    var alreadyReady = 0;
    var failed = 0;
    var results = list.map(function (m) {
      var fw = m.firmware || {};
      if (fw.present && fw.matches && !body.force) {
        alreadyReady += 1;
        return { device: m.id, status: 'already_ready', ok: true };
      }
      if (fw.fetchable) {
        fw.present = true;
        fw.matches = true;
        fw.size = fw.size || 262144;
        fw.sha256 = m.original_sha256;
        downloaded += 1;
        return { device: m.id, status: 'downloaded', ok: true, size: fw.size };
      }
      failed += 1;
      return { device: m.id, status: 'failed', ok: false, error: '未配置官方下载源' };
    });
    var st = mockFwStatus();
    return {
      ok: true,
      requested: list.length,
      total: st.total,
      ready: st.ready,
      downloaded: downloaded,
      already_ready: alreadyReady,
      failed: failed,
      results: results
    };
  }

  function mockGenerate(body) {
    var keyObj = mockKeyObj(body.key || 'D798');
    var verify = body.verify !== false;
    var fetched = [];
    var files = (body.devices || []).map(function (id) {
      var d = null;
      MOCK_MODELS.forEach(function (m) { if (m.id === id) d = m; });
      if (!d) return null;
      if (!(d.firmware.present && d.firmware.matches) && body.auto_fetch && d.firmware.fetchable) {
        d.firmware.present = true;
        d.firmware.matches = true;
        d.firmware.size = d.firmware.size || 262144;
        d.firmware.sha256 = d.original_sha256;
        fetched.push(d.id);
      }
      var fsize = d.firmware.size || 262144;
      var filename = d.out_name.replace('{key:04X}', keyObj.hex.replace(/^0x/i, ''));
      return {
        device: d.id, name: d.name, filename: filename, size: fsize,
        sha256: fakeSha(d.id + keyObj.hex),
        original_sha256: d.original_sha256,
        patch_count: d.id === 'x3c' ? 15 : (d.id === 'x3pros' ? 4 : 6),
        patch_log: [
          { addr: d.base, offset: 0x100, before: '41 1c', after: '01 21', desc: '同步字设置：改为私有 KEY' },
          { addr: '0x' + (parseInt(d.base, 16) + 0x404).toString(16).toUpperCase(), offset: 0x404, before: '00 00', after: '96 02', desc: '补丁注入入口' },
          { addr: '0x' + (parseInt(d.base, 16) + 0x7A0).toString(16).toUpperCase(), offset: 0x7A0, before: '00 00 00 00', after: '70 47 00 00', desc: '菜单开关跳板' }
        ],
        verify_results: verify ? [
          { ok: true, msg: '固件长度 ' + fsize + ' 字节，原位补丁保持不变' },
          { ok: true, msg: '补丁点逐字节比对通过' },
          { ok: true, msg: 'Unicorn 调用级测试：SYNC1=' + keyObj.sync1 + ' SYNC0=' + keyObj.sync0 },
          { ok: true, msg: '整机回归：与原厂镜像运行路径一致' }
        ] : [],
        warnings: [],
        extra_files: body.container ? [d.id.toUpperCase().replace('X3C', 'X3C') + '_container.bin'] : [],
        download: '/api/builds/demo/' + filename
      };
    }).filter(Boolean);
    var build = {
      id: 'demo-' + keyObj.hex.replace(/^0x/i, ''),
      created: new Date().toISOString(),
      key: keyObj, verify: verify, container: !!body.container, files: files,
      fetched: fetched,
      zip: '/api/builds/demo/all.zip'
    };
    state.mockBuilds.unshift({
      id: build.id, created: build.created, key: keyObj.hex, verify: verify, container: !!body.container,
      files: files.map(function (f) {
        return { device: f.device, name: f.name, filename: f.filename, size: f.size, sha256: f.sha256, download: f.download };
      }),
      zip: build.zip
    });
    return { ok: true, build: build, fetched: fetched };
  }

  function mockFetch(path, init) {
    var body = {};
    try { body = init && init.body ? JSON.parse(init.body) : {}; } catch (e) { body = {}; }
    var p = path.split('?')[0];
    var delay = 350;
    return new Promise(function (resolve, reject) {
      setTimeout(function () {
        try {
          if (p === '/api/health') {
            resolve({ ok: true, version: 'mock', python: 'demo', devices: MOCK_MODELS.length });
          } else if (p === '/api/devices') {
            resolve({ ok: true, devices: MOCK_MODELS, key_rules: mockRules() });
          } else if (p === '/api/firmware/status') {
            resolve(mockFwStatus());
          } else if (p === '/api/firmware/fetch') {
            resolve(mockFwFetch(body));
          } else if (p === '/api/key/random') {
            var v = 0;
            do { v = Math.floor(Math.random() * 0xFFFE) + 1; } while (!mockValidate(('000' + v.toString(16)).slice(-4)).ok);
            resolve({ ok: true, key: mockKeyObj(v.toString(16)) });
          } else if (p === '/api/key/derive') {
            var pass = body.passphrase || '';
            if (!pass) {
              var e1 = new Error('口令不能为空');
              e1.data = { ok: false, error: '口令不能为空' };
              reject(e1); return;
            }
            var h = 0;
            for (var i = 0; i < pass.length; i++) h = (h * 31 + pass.charCodeAt(i)) & 0xFFFF;
            var tries = 0;
            while (!mockValidate(('000' + h.toString(16)).slice(-4)).ok && tries++ < 5000) h = (h + 1) & 0xFFFF;
            resolve({ ok: true, key: mockKeyObj(h.toString(16)) });
          } else if (p === '/api/key/validate') {
            var r = mockValidate(body.text);
            if (r.ok) resolve({ ok: true, key: r.key });
            else {
              var e2 = new Error(r.error || '密钥不合法');
              e2.data = { ok: false, error: r.error, suggest: r.suggest };
              reject(e2);
            }
          } else if (p === '/api/generate') {
            resolve(mockGenerate(body));
          } else if (p === '/api/builds') {
            resolve({ ok: true, builds: state.mockBuilds });
          } else if (p === '/api/firmware/upload') {
            var devId = (path.split('device=')[1] || '').split('&')[0];
            MOCK_MODELS.forEach(function (m) {
              if (m.id === devId) { m.firmware.present = true; m.firmware.matches = true; }
            });
            resolve({ ok: true, device: devId, matches: true, sha256: 'mock', size: 0 });
          } else if (p === '/api/android-trigger/info') {
            resolve({
              ok: true, available: true, version: '3.0.0', filename: 'GodoxX3FloatingTrigger-debug.apk',
              size: 5684120, sha256: fakeSha('apk-3.0.0'), download: '/api/android-trigger/apk',
              supports: [
                'X3 全系 (Type-C USB HID 亚毫秒悬浮引闪)',
                'X3 Pro 全系 (BLE 蓝牙直连引闪)',
                '神牛 BLE Mesh / 智云 ZYBL / 斯丹德 SIS & Nor_Photo',
                'Group A-F 绑定 + 闪光同步 + 16 步编程'
              ]
            });
          } else if (p === '/api/x3-usb/list') {
            var x3ms = ['x3c', 'x3s', 'x3n', 'x3f', 'x3o', 'x3l'];
            resolve({
              ok: true, proto_version: 1,
              items: x3ms.map(function (m) {
                return {
                  model: m, label: m.toUpperCase().replace('X3', 'X3-'),
                  filename: m.toUpperCase() + '_usb_trigger.bin',
                  available: true, size: 1021468, sha256: fakeSha('x3usb-' + m),
                  download: '/api/x3-usb/download/' + m
                };
              })
            });
          } else if (p === '/api/ble/status') {
            resolve({
              ok: true, bleak_available: false, pyserial_available: false,
              group_colors: { A: '#EF4444', B: '#22C55E', C: '#3B82F6', D: '#EAB308', E: '#A855F7', F: '#06B6D4', ALL: '#94A3B8' },
              lights: state.mockLights || []
            });
          } else if (p === '/api/ble/scan') {
            resolve({
              ok: true, mode: 'simulated', bleak_available: false,
              devices: [
                { name: 'Godox UL60Bi (Mesh)', address: 'FA:11:22:33:44:01', brand: 'godox_mesh', rssi: -46, recommended_group: 'A' },
                { name: 'Zhiyun MOLUS G60', address: 'FA:11:22:33:44:02', brand: 'zhiyun_zybl', rssi: -51, recommended_group: 'B' },
                { name: 'Sidande RGB-Pro (SIS)', address: 'FA:11:22:33:44:03', brand: 'sidande_sis', rssi: -56, recommended_group: 'C' }
              ]
            });
          } else if (p === '/api/ble/lights') {
            state.mockLights = state.mockLights || [];
            var brandNames = { godox_mesh: 'Godox UL60Bi (Mesh)', zhiyun_zybl: 'Zhiyun MOLUS G60', sidande_sis: 'Sidande RGB-Pro (SIS)', sidande_nor: 'Nor_Photo RGB' };
            var lid = (body.brand || 'godox_mesh') + '-' + (state.mockLights.length + 1);
            var item = {
              id: lid, name: body.name || brandNames[body.brand] || 'BLE Light',
              address: body.address || 'FA:11:22:33:44:0' + (state.mockLights.length + 1),
              brand: body.brand || 'godox_mesh', brand_label: body.brand || 'godox_mesh',
              group: body.group || 'A', on: body.on !== false, dim: body.flash_mode ? 0 : (body.dim || 80),
              saved_dim: body.saved_dim || body.dim || 80, cct: body.cct || 5600,
              flash_mode: !!body.flash_mode, pulse_ms: 180, connected: true,
              pulse_count: 0, last_frame_hex: '55 AA 03 01 00 04 50 15 E0 00'
            };
            state.mockLights.push(item);
            resolve({ ok: true, light: item, encoded_frames: [] });
          } else if (p.indexOf('/api/ble/lights/') === 0) {
            state.mockLights = state.mockLights || [];
            var segs = p.split('/');
            var tid = segs[4];
            if ((init && init.method === 'DELETE') || segs[5] === 'delete') {
              state.mockLights = state.mockLights.filter(function (x) { return x.id !== tid; });
              resolve({ ok: true, deleted: tid });
            } else {
              var found = null;
              state.mockLights.forEach(function (x) {
                if (x.id !== tid) return;
                if (body.group) x.group = body.group;
                if (typeof body.on === 'boolean') x.on = body.on;
                if (typeof body.flash_mode === 'boolean') x.flash_mode = body.flash_mode;
                if (typeof body.dim === 'number') { x.dim = body.dim; if (body.dim > 0) x.saved_dim = body.dim; }
                if (typeof body.saved_dim === 'number') x.saved_dim = body.saved_dim;
                if (typeof body.cct === 'number') x.cct = body.cct;
                found = x;
              });
              resolve({ ok: true, light: found, encoded_frames: [] });
            }
          } else if (p === '/api/ble/flash_pulse') {
            var grp = body.group || 'ALL';
            var pulses = [];
            (state.mockLights || []).forEach(function (x) {
              if (x.flash_mode && (grp === 'ALL' || x.group === grp)) {
                x.pulse_count = (x.pulse_count || 0) + 1;
                pulses.push({ light_id: x.id, name: x.name, group: x.group, peak_dim: x.saved_dim || 80 });
              }
            });
            resolve({
              ok: true, group: grp, triggered_count: pulses.length, pulses: pulses,
              lights: state.mockLights || [],
              x3pro_b8_frames: { rising_hex: 'F0 B8 19 01 0F 50 50 38 12 01 A4', falling_hex: 'F0 B8 19 00 0F 50 00 38 12 00 39' }
            });
          } else {
            resolve({ ok: true });
          }
        } catch (err) {
          reject(err);
        }
      }, delay);
    });
  }

  /* -------------------------------------------------- 工作区 2：协同中控 */
  var SYN_GROUPS = ['A', 'B', 'C', 'D', 'E', 'F'];
  var SYN_GROUP_COLORS = {
    A: '#EF4444', B: '#22C55E', C: '#3B82F6',
    D: '#EAB308', E: '#A855F7', F: '#06B6D4'
  };
  var SYN_BRAND_SHORT = {
    godox_mesh: 'Godox Mesh',
    godox_24g: 'Godox 2.4G',
    zhiyun_zybl: 'Zhiyun ZYBL',
    sidande_sis: 'Sidande SIS',
    sidande_nor: 'Sidande Nor'
  };
  var synSliderTimers = {};

  function bindSynergyEvents() {
    if (state.synergy.bound) return;
    state.synergy.bound = true;

    var btnX3 = $('btn-syn-custom-x3');
    if (btnX3) {
      btnX3.addEventListener('click', function () {
        setView('studio');
        gotoStep(1);
        state.deviceQuery = '';
        if (els.deviceSearch) els.deviceSearch.value = '';
        if (els.deviceSearchClear) els.deviceSearchClear.classList.add('hidden');
        var x3Btn = document.querySelector('#device-filter-chips [data-filter="x3"]');
        if (x3Btn) x3Btn.click();
      });
    }
    var btnX3Pro = $('btn-syn-custom-x3pro');
    if (btnX3Pro) {
      btnX3Pro.addEventListener('click', function () {
        setView('studio');
        gotoStep(1);
        var x3Btn = document.querySelector('#device-filter-chips [data-filter="x3"]');
        if (x3Btn) x3Btn.click();
        state.deviceQuery = 'Pro';
        if (els.deviceSearch) els.deviceSearch.value = 'Pro';
        if (els.deviceSearchClear) els.deviceSearchClear.classList.remove('hidden');
        renderDevices();
      });
    }
    var btnScan = $('btn-syn-scan');
    if (btnScan) btnScan.addEventListener('click', synergyScan);

    var btnPulse = $('btn-syn-pulse');
    if (btnPulse) btnPulse.addEventListener('click', synergyFlashPulse);

    var bleCard = $('synergy-ble-card');
    if (bleCard) {
      bleCard.addEventListener('click', function (ev) {
        var addBtn = ev.target && ev.target.closest ? ev.target.closest('[data-add-brand]') : null;
        if (addBtn) {
          synergyAddLight({ brand: addBtn.getAttribute('data-add-brand') });
          return;
        }
        var tile = ev.target && ev.target.closest ? ev.target.closest('[data-syn-grp-tile]') : null;
        if (tile) {
          var g = tile.getAttribute('data-syn-grp-tile');
          state.synergy.activeGroup = (state.synergy.activeGroup === g) ? 'ALL' : g;
          renderSynergyBle();
          return;
        }
        var scanPick = ev.target && ev.target.closest ? ev.target.closest('[data-syn-scan-idx]') : null;
        if (scanPick) {
          var idx = Number(scanPick.getAttribute('data-syn-scan-idx'));
          var dev = state.synergy.scanDevices[idx];
          if (dev) {
            synergyAddLight({
              brand: dev.brand,
              name: dev.name,
              address: dev.address,
              group: state.synergy.activeGroup !== 'ALL' ? state.synergy.activeGroup : (dev.recommended_group || 'A')
            });
          }
          return;
        }
        var grpBtn = ev.target && ev.target.closest ? ev.target.closest('[data-syn-group]') : null;
        if (grpBtn) {
          var card1 = grpBtn.closest('[data-light-id]');
          if (card1) synergyUpdateLight(card1.getAttribute('data-light-id'), { group: grpBtn.getAttribute('data-syn-group') }, true);
          return;
        }
        var actBtn = ev.target && ev.target.closest ? ev.target.closest('[data-syn-act]') : null;
        if (actBtn) {
          var card2 = actBtn.closest('[data-light-id]');
          if (!card2) return;
          var lid = card2.getAttribute('data-light-id');
          var act = actBtn.getAttribute('data-syn-act');
          var light = synergyFindLight(lid);
          if (!light) return;
          if (act === 'toggle-flash') {
            synergyUpdateLight(lid, { flash_mode: !light.flash_mode }, true);
          } else if (act === 'toggle-power') {
            synergyUpdateLight(lid, { on: !light.on }, true);
          } else if (act === 'delete') {
            synergyDeleteLight(lid);
          }
        }
      });

      bleCard.addEventListener('input', function (ev) {
        var inp = ev.target;
        if (!inp || !inp.getAttribute) return;
        var kind = inp.getAttribute('data-syn-slider');
        if (!kind) return;
        var card = inp.closest('[data-light-id]');
        if (!card) return;
        var lid = card.getAttribute('data-light-id');
        var val = Number(inp.value);
        var out = card.querySelector('[data-syn-out="' + kind + '"]');
        if (out) out.textContent = kind === 'cct' ? (val + 'K') : (val + '%');
        var light = synergyFindLight(lid);
        var payload = {};
        if (kind === 'cct') {
          payload.cct = val;
        } else if (light && light.flash_mode) {
          payload.saved_dim = Math.max(1, val);
        } else {
          payload.dim = val;
        }
        var tkey = lid + ':' + kind;
        if (synSliderTimers[tkey]) clearTimeout(synSliderTimers[tkey]);
        synSliderTimers[tkey] = setTimeout(function () {
          delete synSliderTimers[tkey];
          synergyUpdateLight(lid, payload, false);
        }, 90);
      });
    }
  }

  function synergyFindLight(id) {
    var lights = (state.synergy.ble && state.synergy.ble.lights) || [];
    for (var i = 0; i < lights.length; i++) {
      if (lights[i].id === id) return lights[i];
    }
    return null;
  }

  function loadSynergy(force) {
    bindSynergyEvents();
    if (state.synergy.loading) return Promise.resolve();
    if (state.synergy.loaded && !force) {
      renderSynergyApk();
      renderSynergyX3();
      renderSynergyBle();
      return Promise.resolve();
    }
    state.synergy.loading = true;
    return Promise.all([
      apiGet('/api/android-trigger/info').catch(function () { return { ok: false }; }),
      apiGet('/api/x3-usb/list').catch(function () { return { ok: false, items: [] }; }),
      apiGet('/api/ble/status').catch(function () { return { ok: false, lights: [] }; })
    ]).then(function (res) {
      state.synergy.apk = res[0] || {};
      state.synergy.x3usb = res[1] || { items: [] };
      state.synergy.ble = res[2] || { lights: [] };
      state.synergy.loaded = true;
      state.synergy.loading = false;
      renderSynergyApk();
      renderSynergyX3();
      renderSynergyBle();
    }).catch(function () {
      state.synergy.loading = false;
    });
  }

  function renderSynergyApk() {
    var apk = state.synergy.apk || {};
    var ver = apk.version || '3.0.0';
    var verEl = $('syn-apk-ver');
    var dlEl = $('syn-apk-dl');
    var sizeEl = $('syn-apk-size');
    var shaEl = $('syn-apk-sha');
    var capsEl = $('syn-apk-caps');
    if (verEl) verEl.textContent = 'v' + ver;
    if (dlEl) {
      dlEl.href = apk.download || '/api/android-trigger/apk';
      dlEl.setAttribute('download', 'GodoxX3FloatingTrigger-v' + ver + '.apk');
      dlEl.classList.toggle('hidden', apk.available === false);
      if (state.mock && !dlEl.dataset.mockBound) {
        dlEl.dataset.mockBound = '1';
        dlEl.addEventListener('click', function (ev) {
          ev.preventDefault();
          toast('info', '演示模式', '启动本地服务后可下载真实 APK');
        });
      }
    }
    if (sizeEl) sizeEl.textContent = apk.available ? fmtSize(apk.size) : '未编译';
    if (shaEl) shaEl.textContent = apk.available ? ('SHA256 ' + shortSha(apk.sha256, 10, 8)) : '—';
    if (capsEl) {
      var list = apk.supports || [];
      capsEl.innerHTML = list.map(function (c) {
        return '<span class="hub-badge">' + ico('checkCircle', 12) + '<span>' + esc(c) + '</span></span>';
      }).join('');
    }
  }

  function renderSynergyX3() {
    var x3u = state.synergy.x3usb || {};
    var verEl = $('syn-x3-ver');
    var gridEl = $('syn-x3-grid');
    if (verEl) verEl.textContent = 'v' + (x3u.proto_version || 1);
    if (!gridEl) return;
    var items = x3u.items || [];
    if (!items.length) {
      gridEl.innerHTML = '<div class="syn-empty">暂无 X3 固件列表</div>';
      return;
    }
    gridEl.innerHTML = items.map(function (it) {
      return '<a class="x3-dl-item" href="' + esc(it.download) + '" download="' + esc(it.filename) + '">' +
        '<strong>' + esc(it.label) + '</strong>' +
        '<span>' + esc(it.available ? shortSha(it.sha256, 6, 4) : '即时生成') + ico('download', 13) + '</span>' +
      '</a>';
    }).join('');
    if (state.mock) {
      Array.prototype.forEach.call(gridEl.querySelectorAll('a'), function (a) {
        a.addEventListener('click', function (ev) {
          ev.preventDefault();
          toast('info', '演示模式', '启动本地服务后可下载真实固件');
        });
      });
    }
  }

  function renderSynergyGroups() {
    var bar = $('syn-groups-bar');
    if (!bar) return;
    var lights = (state.synergy.ble && state.synergy.ble.lights) || [];
    var colors = (state.synergy.ble && state.synergy.ble.group_colors) || SYN_GROUP_COLORS;
    bar.innerHTML = SYN_GROUPS.map(function (g) {
      var inG = lights.filter(function (l) { return l.group === g; });
      var active = state.synergy.activeGroup === g;
      var meta = '空闲';
      if (inG.length) {
        var first = inG[0];
        var flashCnt = inG.filter(function (l) { return l.flash_mode; }).length;
        meta = flashCnt > 0
          ? ('闪光待命 · ' + (first.saved_dim || first.dim || 80) + '%')
          : ((first.on ? (first.dim + '%') : 'OFF') + ' · ' + first.cct + 'K');
      }
      return '<button type="button" class="syn-grp-tile' + (active ? ' is-active' : '') + '" data-syn-grp-tile="' + g + '">' +
        '<div class="g-top">' +
          '<span class="g-id"><i class="syn-grp-dot" style="background:' + esc(colors[g] || '#6fa8a5') + '"></i>' + g + '</span>' +
          '<span class="g-cnt">' + inG.length + ' 灯</span>' +
        '</div>' +
        '<div class="g-meta">' + esc(meta) + '</div>' +
      '</button>';
    }).join('');
  }

  function renderSynergyScan() {
    var box = $('syn-scan-bar');
    if (!box) return;
    var devs = state.synergy.scanDevices || [];
    if (!devs.length) {
      box.classList.add('hidden');
      box.innerHTML = '';
      return;
    }
    box.classList.remove('hidden');
    box.innerHTML = '<span class="syn-scan-label">发现 ' + devs.length + ' 台 · 点击接入</span>' +
      devs.map(function (d, i) {
        return '<button type="button" class="syn-scan-item" data-syn-scan-idx="' + i + '">' +
          ico('plus', 12) + '<span>' + esc(d.name) + '</span><small>' + esc(d.rssi) + 'dBm</small>' +
        '</button>';
      }).join('');
  }

  function renderSynergyPulseBanner() {
    var el = $('syn-pulse-banner');
    if (!el) return;
    var p = state.synergy.lastPulse;
    if (!p) {
      el.classList.add('hidden');
      el.innerHTML = '';
      return;
    }
    var b8 = p.x3pro_b8_frames || {};
    el.classList.remove('hidden');
    el.innerHTML =
      '<span><b>脉冲完成</b> · 组 ' + esc(p.group) + ' · 触发 ' + esc(p.triggered_count) + ' 盏灯</span>' +
      (b8.rising_hex ? '<span>B8 ↑ <b>' + esc(b8.rising_hex) + '</b></span>' : '');
  }

  function renderSynergyLights() {
    var grid = $('syn-lights-grid');
    if (!grid) return;
    var lights = (state.synergy.ble && state.synergy.ble.lights) || [];
    var grp = state.synergy.activeGroup || 'ALL';
    var shown = grp === 'ALL' ? lights : lights.filter(function (l) { return l.group === grp; });
    if (!shown.length) {
      grid.innerHTML =
        '<div class="syn-empty">' +
          '<strong>' + (grp === 'ALL' ? '尚未接入常亮灯' : ('组 ' + grp + ' 暂无绑定灯具')) + '</strong>' +
          '<span>点击上方「扫描」或品牌按钮添加灯具并绑定至 Group A–F</span>' +
        '</div>';
      return;
    }
    grid.innerHTML = shown.map(function (l) {
      var dimVal = l.flash_mode ? (l.saved_dim || 80) : (l.dim || 0);
      var dimLabel = l.flash_mode ? '峰值' : '亮度';
      var bShort = SYN_BRAND_SHORT[l.brand] || l.brand;
      var grpBtns = SYN_GROUPS.map(function (g) {
        return '<button type="button" class="syn-gbtn' + (l.group === g ? ' is-active' : '') + '" data-syn-group="' + g + '">' + g + '</button>';
      }).join('');
      return '' +
        '<article class="syn-light-card' + (!l.on ? ' is-off' : '') + '" data-light-id="' + esc(l.id) + '">' +
          '<div class="syn-light-head">' +
            '<div class="syn-light-ident">' +
              '<b>' + esc(l.name) + '</b>' +
              '<span class="syn-light-sub">' + esc(bShort) + ' · ' + esc(l.address) + '</span>' +
            '</div>' +
            '<div class="syn-light-ctrls">' +
              '<button type="button" class="syn-chip-btn' + (l.flash_mode ? ' is-on' : '') + '" data-syn-act="toggle-flash" title="闪光同步模式">' +
                ico('bolt', 11) + '<span>' + (l.flash_mode ? '闪光同步' : '常亮') + '</span>' +
              '</button>' +
              '<button type="button" class="syn-chip-btn' + (l.on ? ' is-power-on' : '') + '" data-syn-act="toggle-power">' +
                (l.on ? 'ON' : 'OFF') +
              '</button>' +
              '<button type="button" class="syn-chip-btn is-del" data-syn-act="delete" aria-label="移除">' +
                ico('trash', 12) +
              '</button>' +
            '</div>' +
          '</div>' +
          '<div class="syn-light-grps" role="group" aria-label="绑定分组">' + grpBtns + '</div>' +
          '<label class="syn-slider-row">' +
            '<span>' + dimLabel + '</span>' +
            '<input type="range" min="' + (l.flash_mode ? 1 : 0) + '" max="100" step="1" value="' + esc(dimVal) + '" data-syn-slider="dim">' +
            '<output data-syn-out="dim">' + esc(dimVal) + '%</output>' +
          '</label>' +
          '<label class="syn-slider-row">' +
            '<span>色温</span>' +
            '<input type="range" min="2500" max="10000" step="100" value="' + esc(l.cct || 5600) + '" data-syn-slider="cct">' +
            '<output data-syn-out="cct">' + esc(l.cct || 5600) + 'K</output>' +
          '</label>' +
          '<div class="syn-hex-line">' +
            '<span class="syn-hex-code" title="' + esc(l.last_frame_hex || '') + '">' + esc(l.last_frame_hex || '—') + '</span>' +
            '<span class="syn-pulse-cnt">×' + esc(l.pulse_count || 0) + '</span>' +
          '</div>' +
        '</article>';
    }).join('');
  }

  function renderSynergyBle() {
    var ble = state.synergy.ble || {};
    var lights = ble.lights || [];
    var modeEl = $('syn-ble-mode');
    if (modeEl) {
      modeEl.textContent = (ble.bleak_available ? 'BLE 实时' : '协议仿真') + ' · ' + lights.length + ' 灯';
    }
    var pulseBtn = $('btn-syn-pulse');
    if (pulseBtn) {
      var lbl = state.synergy.activeGroup === 'ALL' ? '联合爆闪' : ('联合爆闪 · 组 ' + state.synergy.activeGroup);
      pulseBtn.innerHTML = ico('bolt', 14) + '<span>' + esc(lbl) + '</span>';
    }
    renderSynergyGroups();
    renderSynergyScan();
    renderSynergyPulseBanner();
    renderSynergyLights();
  }

  function synergyScan() {
    if (state.synergy.scanning) return;
    state.synergy.scanning = true;
    var btn = $('btn-syn-scan');
    if (btn) btn.disabled = true;
    apiPost('/api/ble/scan', { timeout: 3.0, brand: 'all' }).then(function (res) {
      state.synergy.scanDevices = res.devices || [];
      renderSynergyScan();
      toast('success', '扫描完成', '发现 ' + state.synergy.scanDevices.length + ' 台设备');
    }).catch(function (err) {
      toast('error', '扫描失败', err.message || '');
    }).then(function () {
      state.synergy.scanning = false;
      if (btn) btn.disabled = false;
    });
  }

  function synergyAddLight(spec) {
    var grp = spec.group;
    if (!grp) {
      if (state.synergy.activeGroup && state.synergy.activeGroup !== 'ALL') {
        grp = state.synergy.activeGroup;
      } else {
        grp = SYN_GROUPS[state.synergy.brandCounter % SYN_GROUPS.length];
        state.synergy.brandCounter += 1;
      }
    }
    var payload = Object.assign({
      brand: 'godox_mesh',
      group: grp,
      on: true,
      dim: 80,
      saved_dim: 80,
      cct: 5600,
      flash_mode: true
    }, spec, { group: grp });
    apiPost('/api/ble/lights', payload).then(function (res) {
      if (!state.synergy.ble) state.synergy.ble = { lights: [] };
      var lights = state.synergy.ble.lights || [];
      var nl = res.light;
      if (nl) {
        var idx = -1;
        for (var i = 0; i < lights.length; i++) if (lights[i].id === nl.id) idx = i;
        if (idx >= 0) lights[idx] = nl; else lights.push(nl);
        state.synergy.ble.lights = lights;
      }
      renderSynergyBle();
    }).catch(function (err) {
      toast('error', '添加失败', err.message || '');
    });
  }

  function synergyUpdateLight(lightId, patch, fullRender) {
    apiPost('/api/ble/lights/' + encodeURIComponent(lightId) + '/config', patch).then(function (res) {
      var nl = res.light;
      if (nl && state.synergy.ble && Array.isArray(state.synergy.ble.lights)) {
        for (var i = 0; i < state.synergy.ble.lights.length; i++) {
          if (state.synergy.ble.lights[i].id === nl.id) {
            state.synergy.ble.lights[i] = nl;
            break;
          }
        }
      }
      if (fullRender) {
        renderSynergyBle();
      } else if (nl) {
        renderSynergyGroups();
        var card = document.querySelector('.syn-light-card[data-light-id="' + lightId + '"]');
        if (card) {
          var hexEl = card.querySelector('.syn-hex-code');
          if (hexEl) {
            hexEl.textContent = nl.last_frame_hex || '—';
            hexEl.title = nl.last_frame_hex || '';
          }
        }
      }
    }).catch(function (err) {
      toast('error', '调参失败', err.message || '');
    });
  }

  function synergyDeleteLight(lightId) {
    apiDelete('/api/ble/lights/' + encodeURIComponent(lightId)).then(function () {
      if (state.synergy.ble && Array.isArray(state.synergy.ble.lights)) {
        state.synergy.ble.lights = state.synergy.ble.lights.filter(function (l) { return l.id !== lightId; });
      }
      renderSynergyBle();
    }).catch(function (err) {
      toast('error', '移除失败', err.message || '');
    });
  }

  function synergyFlashPulse() {
    var grp = state.synergy.activeGroup || 'ALL';
    apiPost('/api/ble/flash_pulse', { group: grp, fire_cmd: 'shutter_fire' }).then(function (res) {
      state.synergy.lastPulse = res;
      if (Array.isArray(res.lights) && state.synergy.ble) {
        state.synergy.ble.lights = res.lights;
      }
      renderSynergyBle();
      var pulses = res.pulses || [];
      if (!pulses.length) {
        toast('info', '未命中闪光待命灯具', '请先添加灯具并开启「闪光同步」');
        return;
      }
      pulses.forEach(function (p) {
        var card = document.querySelector('.syn-light-card[data-light-id="' + p.light_id + '"]');
        if (card) {
          card.classList.add('is-flashing');
          setTimeout(function () { card.classList.remove('is-flashing'); }, 460);
        }
      });
    }).catch(function (err) {
      toast('error', '爆闪失败', err.message || '');
    });
  }

  /* --------------------------------------------------------------- 启动 */
  function boot() {
    els = {
      statusChip: $('status-chip'), statusText: $('status-text'),
      modeNav: $('mode-nav'),
      deviceCount: $('device-count'), deviceCountChip: $('device-count-chip'),
      devicesGrid: $('devices-grid'), devicesEmpty: $('devices-empty'),
      deviceSearch: $('device-search'), deviceSearchClear: $('device-search-clear'),
      deviceFilterChips: $('device-filter-chips'), deviceFilterMeta: $('device-filter-meta'),
      deviceOptionsRoot: $('device-options-root'),
      selectedBadge: $('selected-badge'), btnSelectAll: $('btn-select-all'),
      btnClearSelect: $('btn-clear-select'), btnRefresh: $('btn-refresh'),
      btnAutoFetch: $('btn-auto-fetch-fw'), btnAutoFetchLabel: $('btn-auto-fetch-label'), fwSyncStatus: $('fw-sync-status'),
      keyField: $('key-field'), keyInput: $('key-input'), keyTarget: $('key-target'),
      keyStatus: $('key-status'), keyStatusIcon: $('key-status-icon'), keyStatusText: $('key-status-text'),
      keySuggest: $('key-suggest'), statSync1: $('stat-sync1'), statSync0: $('stat-sync0'),
      statDecimal: $('stat-decimal'), btnRandom: $('btn-random'), btnDerive: $('btn-derive'),
      rulesNote: $('rules-note'), forbiddenChips: $('forbidden-chips'), publicChips: $('public-chips'),
      optVerify: $('opt-verify'), optContainer: $('opt-container'),
      sumDevices: $('sum-devices'), sumKey: $('sum-key'), sumVerify: $('sum-verify'), sumContainer: $('sum-container'),
      btnGenerate: $('btn-generate'), generateSpinner: $('generate-spinner'),
      generateLabel: $('generate-label'), generateHint: $('generate-hint'),
      panelResult: $('panel-result'), resultPill: $('result-pill'), resultActions: $('result-actions'),
      resultRoot: $('result-root'), historyRoot: $('history-root'), historyCount: $('history-count'),
      btnRefreshHistory: $('btn-refresh-history'), toastRoot: $('toast-root'), modalRoot: $('modal-root'),
      stepDevices: $('step-devices'), stepKey: $('step-key'), stepBuild: $('step-build'),
      stepDevicesNote: $('step-devices-note'), stepKeyNote: $('step-key-note'), stepBuildNote: $('step-build-note'),
      mockBadge: $('mock-badge'), mockBanner: $('mock-banner')
    };

    bindEvents();
    bindWizard();
    bindSynergyEvents();
    if (window.StudioIcons && typeof window.StudioIcons.hydrate === 'function') {
      window.StudioIcons.hydrate(document);
    }
    gotoStep(1, { silent: true });
    document.documentElement.classList.remove('booting');
    renderKeyRules(mockRules());

    if (state.mock) {
      if (els.mockBadge) els.mockBadge.classList.remove('hidden');
      if (els.mockBanner) els.mockBanner.classList.remove('hidden');
      setStatus('online', '演示模式');
    } else {
      setStatus('loading', '连接中');
    }

    bootData();
    updateSelectionUI();
  }

  window.StudioApp = {
    boot: boot,
    apiFetch: apiFetch,
    apiGet: apiGet,
    apiPost: apiPost,
    apiDelete: apiDelete,
    esc: esc,
    ico: ico,
    fmtSize: fmtSize,
    fmtDateTime: fmtDateTime,
    shortSha: shortSha,
    toast: toast,
    copyText: copyText,
    openModal: openModal,
    closeModal: closeModal,
    setView: setView,
    loadSynergy: loadSynergy,
    deviceById: deviceById,
    getDeviceUsage: getDeviceUsage,
    renderCatalog: renderCatalog,
    applyProfileToWizard: applyProfileToWizard,
    getState: function () { return state; },
    __debug: function () {
      return {
        selected: Array.from(state.selected),
        key: state.key,
        generating: state.generating,
        devices: state.devices.length,
        activeView: state.activeView,
        deviceOptions: collectNonDefaultOptions(),
        buttonDisabled: els.btnGenerate ? els.btnGenerate.disabled : null,
        buttonId: els.btnGenerate ? els.btnGenerate.id : null
      };
    }
  };
})();
