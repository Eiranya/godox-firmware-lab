// 移动端适配层：保留幻梦AI原版主界面与逻辑，仅精简渠道为 GRS / New API 并桥接 Android 相册保存
(function () {
  'use strict';

  var ALLOWED_PROVIDERS = { grs: true, newapi: true };
  var BLOCKED_PROVIDERS = {
    volcengine: true, 'vertex-ai': true, google: true, grok2api: true,
    xai: true, sub2api: true, firefly: true, runninghub: true, ring: true,
    jimeng: true, kling: true, comfy: true, comfyui: true, openai: true,
    anthropic: true, openrouter: true, deepseek: true, siliconflow: true,
    dashscope: true, modelscope: true, wavespeed: true, fal: true, replicate: true
  };
  var HIDE_GROUPS = [
    'volcengine', 'vertex-ai', 'google', 'grok2api',
    'xai', 'sub2api', 'firefly', 'runninghub', 'ring'
  ];
  var HIDE_TABS = ['runninghub', 'comfy', 'toolbox'];

  function applyMobileTrim() {
    try {
      if (!localStorage.getItem('dream_theme_inited_v20')) {
        document.body.classList.add('theme-dark');
        localStorage.setItem('dream_theme_inited_v20', '1');
      }

      // 1. 隐藏非 GRS / New API 的设置分组
      HIDE_GROUPS.forEach(function (g) {
        var el = document.querySelector('.settings-group[data-group="' + g + '"]');
        if (el) el.style.display = 'none';
      });

      // 2. 隐藏 PS 专属侧边 Tab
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

      // 4. 同步过滤自绘下拉 (.custom-select-option) 中的非 GRS / New API 选项
      var customOpts = document.querySelectorAll('.custom-select-option[data-value]');
      for (var j = 0; j < customOpts.length; j++) {
        var co = customOpts[j];
        var v = co.getAttribute('data-value') || '';
        if (BLOCKED_PROVIDERS[v] || /^(grok2api|sub2api|firefly|volcengine|xai|google)\//.test(v)) {
          co.style.display = 'none';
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
    setTimeout(applyMobileTrim, 1500);
  }
})();
