// 移动端适配层：仅保留 GRS 与 New API 渠道、精简 PS 专属入口、桥接 Android 原生相册保存
(function () {
  'use strict';

  var ALLOWED_PROVIDERS = { grs: true, newapi: true };
  var HIDE_GROUPS = [
    'volcengine', 'vertex-ai', 'google', 'grok2api',
    'xai', 'sub2api', 'firefly', 'runninghub', 'ring'
  ];
  var HIDE_TABS = ['runninghub', 'comfy', 'toolbox'];

  function applyMobileTrim() {
    try {
      // 默认使用幻梦深海蓝暗色主题
      if (!localStorage.getItem('dream_theme_inited_v15')) {
        document.body.classList.add('theme-dark');
        localStorage.setItem('dream_theme_inited_v15', '1');
      }

      // 1. 隐藏非 GRS / New API 的设置分组
      HIDE_GROUPS.forEach(function (g) {
        var el = document.querySelector('.settings-group[data-group="' + g + '"]');
        if (el) el.style.display = 'none';
      });

      // 2. 隐藏 PS 专属 / 非必需侧边 Tab
      HIDE_TABS.forEach(function (t) {
        var tab = document.querySelector('.tab[data-tab="' + t + '"]');
        if (tab) tab.style.display = 'none';
      });

      // 3. 过滤平台/渠道下拉框，仅保留 GRS 和 New API
      var selects = document.querySelectorAll('select');
      for (var i = 0; i < selects.length; i++) {
        var sel = selects[i];
        var opts = Array.prototype.slice.call(sel.options || []);
        var hasGrs = opts.some(function (o) { return o.value === 'grs'; });
        var hasOther = opts.some(function (o) {
          return o.value === 'volcengine' || o.value === 'grok2api' || o.value === 'firefly';
        });
        if (hasGrs && hasOther) {
          opts.forEach(function (o) {
            if (!ALLOWED_PROVIDERS[o.value]) o.remove();
          });
          if (!ALLOWED_PROVIDERS[sel.value]) {
            sel.value = 'grs';
            sel.dispatchEvent(new Event('change', { bubbles: true }));
          }
        }
        // 模型下拉框：过滤掉非 grs/ 和非 newapi/ 的第三方前缀模型
        var hasPrefixed = opts.some(function (o) {
          return /^(grok2api|sub2api|firefly|volcengine|xai|google)\//.test(o.value);
        });
        if (hasPrefixed) {
          opts.forEach(function (o) {
            if (/^(grok2api|sub2api|firefly|volcengine|xai|google)\//.test(o.value)) {
              o.remove();
            }
          });
        }
      }
    } catch (e) {
      console.warn('mobile-adapter trim error:', e);
    }
  }

  // 拦截 <a download> 将 data:/blob: 图片直接存到 Android 系统相册 Pictures/GodoxAI
  document.addEventListener('click', function (ev) {
    var a = ev.target && ev.target.closest ? ev.target.closest('a[download]') : null;
    if (!a || !window.GodoxBridge) return;
    var href = a.getAttribute('href') || '';
    if (href.indexOf('data:image/') === 0) {
      ev.preventDefault();
      window.GodoxBridge.saveDataUrl(href);
    } else if (href.indexOf('blob:') === 0) {
      ev.preventDefault();
      fetch(href).then(function (r) { return r.blob(); }).then(function (blob) {
        var reader = new FileReader();
        reader.onloadend = function () {
          if (typeof reader.result === 'string') {
            window.GodoxBridge.saveDataUrl(reader.result);
          }
        };
        reader.readAsDataURL(blob);
      }).catch(function () {});
    }
  }, true);

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () {
      applyMobileTrim();
      setTimeout(applyMobileTrim, 500);
      setTimeout(applyMobileTrim, 1500);
    });
  } else {
    applyMobileTrim();
    setTimeout(applyMobileTrim, 500);
  }
})();

