/**
 * 幻梦AI · ComfyUI 面板
 *
 * 负责界面：连接、选工作流、动态参数表单、跑、看结果、丢进 Photoshop。
 * 所有网络请求走 HuanmengComfyClient，所有参数推导走 HuanmengComfyForm，
 * 这一层只做「怎么显示」和「什么时候调」。
 *
 * UI 约定沿用插件既有风格：
 *   - 按钮一律是 <div role="button" tabindex="0">，不用 <button>（UXP 会画成原生灰底）
 *   - 不用 CSS Grid，不用 flex 的 gap
 *   - 文案对小白友好，破坏性操作要确认
 */
(function () {
    'use strict';

    const WORKFLOW_KEY = 'huanmeng_comfy_workflows_v1';
    // 列表一页显示几条。
    //
    // ⚠️ UXP 里 `overflow-y: auto` **不生效** —— 内容只会被裁掉，滚不动
    // （实测：用户报「滚动没生效」）。所以列表不能靠「限高 + 滚动」收长度，
    // 只能限**条数**，多出来的给一个「显示更多」。6 条大约占满一屏内的高度。
    const LIST_PAGE_SIZE = 6;
    // 「列表全部展开」开关的存档位置。
    // 默认**全部展开**：多数人列表就几份，分页反而像功能坏了；
    // 遇到列表特别长、把卡片顶乱的情况，再切成只显示部分（6 条 + 显示更多）。
    const LIST_EXPAND_KEY = 'huanmeng_comfy_list_expand_v1';
    // 「出图后自动放回原位」这个开关的存档位置。
    // 存起来而不是只记在内存：这是个使用习惯，每次开插件都要重设一遍很烦。
    const AUTO_PLACE_KEY = 'huanmeng_comfy_auto_place_v1';
    // 「放回前自动校色」开关 + 校色方法。同样存起来。
    // ⚠️ 默认**开**（和自动放回相反）：用户是明确要这个功能的，
    // 而且不校色时 AI 回图的偏色肉眼就能看出来，属于默认就该处理的事。
    const COLOR_MATCH_KEY = 'huanmeng_comfy_color_match_v1';
    const COLOR_MATCH_METHOD_KEY = 'huanmeng_comfy_color_match_method_v1';
    // 轮询间隔。ComfyUI 出图动辄几十秒到几分钟，1.5 秒一次足够灵敏也不吵。
    const POLL_INTERVAL = 1500;
    // 单次生成的兜底上限。超了就停下问用户，别让进度条转到天荒地老。
    const GENERATION_TIMEOUT = 15 * 60 * 1000;

    const state = {
        currentWorkflowId: null,
        currentWorkflow: null,
        paramModel: null,
        results: [],
        running: false,
        cancelRequested: false,

        // 「取选区」时记下的位置和文档 —— 出图要能放回原位，就得知道原位在哪。
        // 记在内存里：插件重启后失效，那时提示用户重新取一次即可。
        captureBounds: null,
        captureDocId: null,

        // 提交时对上面那份做的**快照**。
        // 用快照而不是直接读 captureBounds：用户完全可能先出图、再换个选区取一次，
        // 那时按「最后一次取的位置」放回就会放到一个跟这张图无关的地方。
        resultTarget: null,

        // 两份列表的分页游标 + 「从 ComfyUI 读取」那份的原始数据。
        //
        // 为什么要分页：UXP 里 `overflow-y: auto` 不生效（内容只被裁掉、滚不动），
        // 所以列表收长度只能靠**限条数**，见 LIST_PAGE_SIZE 和 renderXxxList。
        browsePage: 0,
        browseItems: [],
        wfPage: 0
    };

    let dom = null;

    // ============================================================ 工具

    function $(id) {
        return document.getElementById(id);
    }

    function escapeHtml(text) {
        return String(text == null ? '' : text)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function formatBytes(count) {
        const n = Number(count) || 0;
        if (n < 1024) return n + ' B';
        if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KB';
        return (n / 1024 / 1024).toFixed(2) + ' MB';
    }

    /**
     * 按文件头判断真实格式。
     * 不能只看 ComfyUI 给的文件名：部分自定义节点存出来的扩展名和真实内容对不上，
     * 交给 Photoshop 打开会直接报「无法打开文件」。
     */
    function detectImageExt(bytes) {
        if (!bytes || bytes.length < 12) return 'png';
        if (bytes[0] === 0x89 && bytes[1] === 0x50 && bytes[2] === 0x4e && bytes[3] === 0x47) return 'png';
        if (bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) return 'jpg';
        if (bytes[0] === 0x47 && bytes[1] === 0x49 && bytes[2] === 0x46 && bytes[3] === 0x38) return 'gif';
        if (bytes[0] === 0x52 && bytes[1] === 0x49 && bytes[2] === 0x46 && bytes[3] === 0x46) return 'webp';
        if (bytes[0] === 0x42 && bytes[1] === 0x4d) return 'bmp';
        return 'png';
    }

    function detectImageMime(bytes) {
        const ext = detectImageExt(bytes);
        if (ext === 'jpg') return 'image/jpeg';
        if (ext === 'gif') return 'image/gif';
        if (ext === 'webp') return 'image/webp';
        if (ext === 'bmp') return 'image/bmp';
        return 'image/png';
    }

    function bytesToDataUrl(bytes) {
        const array = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
        let binary = '';
        const chunk = 0x8000;
        for (let index = 0; index < array.length; index += chunk) {
            binary += String.fromCharCode.apply(null, array.subarray(index, index + chunk));
        }
        return 'data:' + detectImageMime(array) + ';base64,' + btoa(binary);
    }

    // ==================================================== 状态提示

    /** 给用户看的轻提示。不依赖主面板，避免耦合。 */
    function toast(message, kind) {
        const node = $('toast');
        if (!node) return;
        node.textContent = String(message || '');
        node.className = 'toast ' + (kind || '');
        node.classList.add('show');
        clearTimeout(toast._timer);
        toast._timer = setTimeout(function () {
            node.classList.remove('show');
        }, 3200);
    }

    function setConnectionStatus(text, kind) {
        if (!dom.connStatus) return;
        dom.connStatus.textContent = text;
        dom.connStatus.className = 'info-text comfy-status' + (kind ? ' comfy-status-' + kind : '');
    }

    /**
     * 统一的错误展示。
     * 错误文案都是多行的（第一句说人话，后面是怎么办），
     * 所以这里用 pre-wrap 保留换行，别把最有用的排查步骤压成一行。
     */
    function showError(message) {
        if (!dom.progress) return;
        dom.progress.className = 'comfy-error';
        dom.progress.textContent = String(message || '出错了');
    }

    function showProgressText(text) {
        if (!dom.progress) return;
        dom.progress.className = 'info-text comfy-progress-text';
        dom.progress.textContent = String(text || '');
    }

    // ================================================ 工作流存取

    function readWorkflows() {
        try {
            const parsed = JSON.parse(localStorage.getItem(WORKFLOW_KEY) || '[]');
            return Array.isArray(parsed) ? parsed : [];
        } catch (error) {
            console.warn('[comfy] 读取工作流列表失败:', error);
            return [];
        }
    }

    /**
     * 「出图后自动放回原位」开着没有。
     *
     * 读不出来就当作**关** —— 自动往用户文档里写东西这种事，
     * 拿不准的时候一律不做，宁可让用户多点一下按钮。
     */
    function readAutoPlaceFlag() {
        try {
            return localStorage.getItem(AUTO_PLACE_KEY) === '1';
        } catch (error) {
            return false;
        }
    }

    /**
     * 列表要不要全部展开。
     * 读不出来按**展开**处理 —— 列表就几份的时候，分页看起来才像坏了。
     */
    function readListExpandAllFlag() {
        try {
            return localStorage.getItem(LIST_EXPAND_KEY) !== '0';
        } catch (error) {
            return true;
        }
    }

    function writeListExpandAllFlag(enabled) {
        try {
            localStorage.setItem(LIST_EXPAND_KEY, enabled ? '1' : '0');
        } catch (error) {
            console.warn('[comfy] 记住「列表全部展开」开关失败:', error);
        }
    }

    /** 两份列表共用的页大小：全部展开 = 不限条数；否则一页 LIST_PAGE_SIZE 条。 */
    function currentListLimit() {
        return readListExpandAllFlag() ? Number.MAX_SAFE_INTEGER : LIST_PAGE_SIZE;
    }

    function writeAutoPlaceFlag(enabled) {
        try {
            localStorage.setItem(AUTO_PLACE_KEY, enabled ? '1' : '0');
        } catch (error) {
            // 存不上只是下次要重设一遍，不影响这次的行为，不必打扰用户
            console.warn('[comfy] 记住「自动放回」开关失败:', error);
        }
    }

    /**
     * 「放回前自动校色」开着没有。
     *
     * 和自动放回**相反**，读不出来时按**开**处理：这是用户明确要的功能，
     * 而没校色的 AI 回图贴上去偏色是肉眼可见的。
     * （自动放回之所以读不出按关，是因为它决定「要不要往文档里写东西」，
     *   性质不同 —— 拿不准就别动文档。）
     */
    function readColorMatchFlag() {
        try {
            return localStorage.getItem(COLOR_MATCH_KEY) !== '0';
        } catch (error) {
            return true;
        }
    }

    function writeColorMatchFlag(enabled) {
        try {
            localStorage.setItem(COLOR_MATCH_KEY, enabled ? '1' : '0');
        } catch (error) {
            console.warn('[comfy] 记住「自动校色」开关失败:', error);
        }
    }

    function readColorMatchMethod() {
        try {
            return localStorage.getItem(COLOR_MATCH_METHOD_KEY) === 'reinhard' ? 'reinhard' : 'wavelet';
        } catch (error) {
            return 'wavelet';
        }
    }

    function writeColorMatchMethod(method) {
        try {
            localStorage.setItem(COLOR_MATCH_METHOD_KEY, method === 'reinhard' ? 'reinhard' : 'wavelet');
        } catch (error) {
            console.warn('[comfy] 记住「校色方法」失败:', error);
        }
    }

    /** 校色方法的中文名（给用户看的文案里用） */
    function colorMatchMethodLabel(method) {
        return method === 'reinhard' ? 'Lab' : '小波低频';
    }

    /**
     * 校色方法下拉只在「自动校色」开着时可用。
     *
     * 用 disabled 属性而不是隐藏：UXP 的原生控件禁用后仍然看得见，
     * 用户能明白「这里有东西，只是现在不用」，比凭空消失好理解。
     */
    function syncColorMatchMethodAvailability() {
        if (!dom || !dom.colorMatchMethod) return;
        const enabled = dom.colorMatch ? dom.colorMatch.checked === true : readColorMatchFlag();
        dom.colorMatchMethod.disabled = !enabled;
        // 主面板只定义了 .custom-select.disabled，没有通用的 .btn.disabled，
        // 所以这里必须带 comfy- 前缀自己补一条 —— 否则禁用状态看不出来。
        dom.colorMatchMethod.classList.toggle('comfy-control-disabled', !enabled);
    }

    /**
     * 写工作流列表。
     * localStorage 通常只有 5~10MB，工作流虽然不大，但存多了迟早会满。
     * 满了要明确告诉用户去删几个，不能静默失败 —— 否则用户以为存上了，
     * 下次打开发现没了，会认为是插件的 bug。
     */
    function writeWorkflows(list) {
        try {
            localStorage.setItem(WORKFLOW_KEY, JSON.stringify(list));
            return { ok: true };
        } catch (error) {
            const isQuota = error && (error.name === 'QuotaExceededError'
                || String(error.message || '').toLowerCase().indexOf('quota') >= 0);
            return {
                ok: false,
                message: isQuota
                    ? '存不下了：本地存储空间已满。请在下面的列表里删掉几个不再用的工作流，再试一次。'
                    : '保存工作流失败：' + (error && error.message ? error.message : '未知原因')
            };
        }
    }

    function findWorkflow(id) {
        return readWorkflows().find(function (item) { return item.id === id; }) || null;
    }

    // ==================================================== 渲染

    function renderWorkflowList() {
        if (!dom.workflowList) return;
        const list = readWorkflows();

        if (list.length === 0) {
            dom.workflowList.innerHTML = '<div class="info-text empty-state">还没有工作流。点上面的按钮导入一份 ComfyUI 导出的 API 格式 JSON。</div>';
            return;
        }

        const client = window.HuanmengComfyClient;
        const page = (client && typeof client.slicePage === 'function')
            ? client.slicePage(list, currentListLimit(), state.wfPage)
            : { items: list, total: list.length, shown: list.length, hasMore: false, page: 0 };
        state.wfPage = page.page;

        dom.workflowList.innerHTML = page.items.map(function (item) {
            const active = item.id === state.currentWorkflowId;
            const nodeCount = item.nodeCount || 0;
            const armed = item.id === armedDeleteId;
            return ''
                + '<div class="comfy-wf-item' + (active ? ' active' : '') + '" data-wf-id="' + escapeHtml(item.id) + '">'
                +   '<div class="comfy-wf-main" role="button" tabindex="0" data-wf-pick="' + escapeHtml(item.id) + '">'
                +     '<div class="comfy-wf-name">' + escapeHtml(item.name) + '</div>'
                +     '<div class="comfy-wf-meta">' + nodeCount + ' 个节点 · ' + escapeHtml(item.addedAtText || '') + '</div>'
                +   '</div>'
                +   '<div class="comfy-wf-del' + (armed ? ' is-armed' : '') + '" role="button" tabindex="0" '
                +     'title="删除这份工作流记录" data-wf-del="' + escapeHtml(item.id) + '">'
                +     (armed ? '确认？' : '×')
                +   '</div>'
                + '</div>';
        }).join('')
            + (page.hasMore
                ? '<div class="comfy-list-more" role="button" tabindex="0" data-wf-more="1">还有 '
                    + (page.total - page.shown) + ' 份，显示更多</div>'
                : '');
    }

    /**
     * 把参数模型画成表单。
     *
     * 每个控件都带 data-key="节点号::参数名"，值统一收进 state.paramValues，
     * 跑之前才由 comfy-form 写回工作流 —— 这样用户改了参数又不跑，
     * 原始工作流不会被污染。
     */
    function renderParams() {
        if (!dom.params) return;
        const model = state.paramModel;

        if (!model) {
            dom.params.innerHTML = '<div class="info-text empty-state">先选一份工作流。</div>';
            // 必须一起清掉：删掉当前工作流后如果不清，上一份的「跳过项」
            // 会留在界面上，用户会以为它属于新选的工作流。
            renderSkipped([]);
            return;
        }

        // 作者用 # 标了参数 → 只显示那几个（已按 # 号排好序）。
        // form 引擎保证了「没有标记的工作流不会走到这里」，不会出现空界面。
        if (model.markedOnly) {
            dom.params.innerHTML = renderMarkedSection(model);
            renderSkipped(model.skipped);
            enhanceSelects();
            loadImagePreviews();
            return;
        }

        if (model.nodes.length === 0) {
            dom.params.innerHTML = '<div class="info-text empty-state">这份工作流里没有可以在插件里改的参数。</div>';
            renderSkipped(model.skipped);
            return;
        }

        const html = model.nodes.map(function (node) {
            const rows = node.params.map(function (param) {
                return renderParamRow(param);
            }).join('');
            return ''
                + '<div class="comfy-node-group">'
                +   '<div class="comfy-node-head">'
                +     '<span class="comfy-node-title">' + escapeHtml(node.title) + '</span>'
                +     '<span class="comfy-node-id">#' + escapeHtml(node.id) + ' · ' + escapeHtml(node.classType) + '</span>'
                +   '</div>'
                +   rows
                + '</div>';
        }).join('');

        dom.params.innerHTML = html;
        renderSkipped(model.skipped);
        enhanceSelects();
        loadImagePreviews();
    }

    /**
     * 按参数类型画出输入控件。返回空串表示这个类型画不了
     * —— 宁可不画，也别画个坏控件让用户点了没反应。
     *
     * 抽出来是因为「标记参数」那一组要换版式（标签在上、控件在下），
     * 但控件本身必须和普通参数完全一致，否则同一个参数在两处行为会不一样。
     */
    /**
     * 给控件生成一个稳定、唯一的 id。
     *
     * 主面板的自绘下拉组件（`.custom-select`）**要求 select 必须有 id** ——
     * `initFakeSelect` 第一行就是 `if (... || !selectEl.id) return;`，
     * 没 id 直接返回，原生 select 就一直露在外面。
     * 参数 key 形如 `13::aspect_ratio`，冒号不能进 id，统一换成下划线。
     */
    function controlId(param) {
        return 'comfySelect_' + String(param.key).replace(/[^A-Za-z0-9]/g, '_');
    }

    function buildControl(param) {
        const key = escapeHtml(param.key);

        if (param.kind === 'combo') {
            const choices = Array.isArray(param.choices) ? param.choices : [];
            const current = String(param.value == null ? '' : param.value);
            let options = choices.map(function (choice) {
                const selected = String(choice) === current ? ' selected' : '';
                return '<option value="' + escapeHtml(choice) + '"' + selected + '>' + escapeHtml(choice) + '</option>';
            }).join('');
            // 工作流里的值不在选项里 —— 通常是模型文件被删了。
            // 这种情况必须把它留在下拉框里并标出来，否则用户一改参数，
            // 这个值就被悄悄换掉，出一张完全不相干的图。
            if (current && choices.indexOf(current) < 0) {
                options = '<option value="' + escapeHtml(current) + '" selected>' + escapeHtml(current) + '（当前工作流的值，但本机没有）</option>' + options;
            }
            return '<select id="' + controlId(param) + '" class="comfy-control" data-key="' + key + '" data-kind="combo">' + options + '</select>';
        }

        if (param.kind === 'bool') {
            const checked = param.value === true ? ' checked' : '';
            return '<label class="comfy-checkbox-wrap"><input type="checkbox" class="comfy-control" data-key="' + key + '" data-kind="bool"' + checked + '><span>启用</span></label>';
        }

        if (param.kind === 'int' || param.kind === 'float') {
            const step = param.kind === 'int' ? (param.step || 1) : (param.step || 0.01);
            let attrs = ' step="' + step + '"';
            // min/max 原样透传成字符串：INT 种子的上限是 18446744073709551615，
            // 超过 JS 安全整数范围，转成 Number 会悄悄丢精度。
            if (param.min != null) attrs += ' min="' + param.min + '"';
            if (param.max != null) attrs += ' max="' + param.max + '"';
            const value = param.value == null ? '' : param.value;
            return '<input type="number" class="comfy-control" data-key="' + key + '" data-kind="' + param.kind + '" value="' + escapeHtml(value) + '"' + attrs + '>';
        }

        if (param.kind === 'string') {
            const value = escapeHtml(param.value == null ? '' : param.value);
            return param.multiline
                ? '<textarea class="comfy-control comfy-textarea" data-key="' + key + '" data-kind="string" rows="3">' + value + '</textarea>'
                : '<input type="text" class="comfy-control" data-key="' + key + '" data-kind="string" value="' + value + '">';
        }

        return '';
    }

    /**
     * 把这一批原生 <select> 换成主面板那套自绘下拉。
     *
     * 为什么不靠全局的 MutationObserver 自动捡：
     * 它要等一帧才跑，而且 `initFakeSelect` 一旦抛异常，它的兜底逻辑会把
     * **原生 select 直接露出来** —— 用户看到的就是「很古老的原生下拉框」，
     * 而且完全没有报错线索。显式调一次 + 自检，出问题能在控制台立刻看见。
     */
    function enhanceSelects(root) {
        const api = window.HuanmengFakeSelect;
        if (!api || typeof api.initAll !== 'function') return;
        const scope = root || dom.params;
        api.initAll(scope);

        // 自检：换成自绘控件的标志是 select 被加上 native-select-hidden。
        // 没加上就说明初始化中途抛了，把它指出来（不然只能靠肉眼发现下拉样式不对）
        if (typeof api.isEnhanced !== 'function' || !scope || !scope.querySelectorAll) return;
        const selects = scope.querySelectorAll('select.comfy-control');
        const failed = [];
        for (let index = 0; index < selects.length; index += 1) {
            const element = selects[index];
            if (element.id && !api.isEnhanced(element.id)) failed.push(element.id);
        }
        if (failed.length > 0) {
            console.warn('[comfy] 有 ' + failed.length + ' 个下拉没能换成自绘控件，已回退成原生样式：'
                + failed.join(', ') + '（看主面板 initFakeSelect 的报错）');
        }
    }

    /**
     * 给图片参数加载预览缩略图。
     *
     * 起因是用户问「图片输入的位置为什么没有选区预览」——
     * 光一个文件名下拉，看不出当前那张图长什么样，也就判断不出它是不是自己想要的。
     * 这里把当前值指的那张图从 ComfyUI 取回来显示出来。
     *
     * 取不到本身也是有用的信息：说明那张图在 ComfyUI 里已经不存在了
     * （多半是别的插件留下的临时图被清掉了）—— 而这正是「工作流跑不动」最常见的原因。
     */
    async function loadImagePreviews(scope) {
        const client = window.HuanmengComfyClient;
        const root = scope || dom.params;
        if (!root || !root.querySelectorAll || !client) return;

        const slots = root.querySelectorAll('[data-img-preview]');
        for (let index = 0; index < slots.length; index += 1) {
            const slot = slots[index];
            const paramKey = slot.getAttribute('data-img-preview');
            const control = root.querySelector('[data-key="' + String(paramKey).replace(/"/g, '\\"') + '"]');
            const value = control ? String(control.value || '') : '';

            if (!value) {
                slot.innerHTML = '<div class="comfy-img-preview-empty">还没选图</div>';
                continue;
            }

            // 值可能是「子目录/文件名」—— ComfyUI 的 input 目录允许有子目录
            // （实测 SD-PPP 就爱往 sdppp/ 下面塞）
            const slash = value.lastIndexOf('/');
            const subfolder = slash >= 0 ? value.slice(0, slash) : '';
            const filename = slash >= 0 ? value.slice(slash + 1) : value;

            try {
                const bytes = await client.viewImage({
                    filename: filename, subfolder: subfolder, type: 'input'
                });
                slot.innerHTML = '<img class="comfy-img-preview-img" src="' + bytesToDataUrl(bytes) + '" alt="">';
            } catch (error) {
                slot.innerHTML = '<div class="comfy-img-preview-empty">预览取不到 —— 这张图在 ComfyUI 里可能已经被删了</div>';
            }
        }
    }

    /**
     * 这个参数是不是「选一张图」的那种。
     * 判据：是下拉框，且要么节点属于 LoadImage 系，要么选项里全是图片文件名。
     * 决定要不要给它配一个「取 PS 选区」的按钮。
     */
    function isImageParam(param, node) {
        if (!param || param.kind !== 'combo') return false;
        const classType = String((node && node.classType) || '');
        if (classType.indexOf('LoadImage') >= 0) return true;
        const choices = Array.isArray(param.choices) ? param.choices : [];
        if (choices.length === 0) return false;
        return choices.every(function (choice) {
            return /\.(png|jpe?g|webp|bmp|tiff?)$/i.test(String(choice));
        });
    }

    function renderParamRow(param) {
        const key = escapeHtml(param.key);
        const tip = param.tooltip ? ' title="' + escapeHtml(param.tooltip) + '"' : '';
        const control = buildControl(param);
        if (!control) return ''; // 不认识就不画

        const seedButton = param.isSeed
            ? '<div role="button" tabindex="0" class="comfy-seed-btn" data-seed="' + key + '" title="随机种子">🎲</div>'
            : '';

        return ''
            + '<div class="comfy-param-row">'
            +   '<div class="comfy-param-label"' + tip + '>' + escapeHtml(param.name) + '</div>'
            +   '<div class="comfy-param-control">' + control + seedButton + '</div>'
            + '</div>';
    }

    /** 补零成两位。不用 padStart —— 不确认 UXP 的引擎版本一定支持，自己写一个最稳。 */
    function pad2(value) {
        const n = Number(value) || 0;
        return (n < 10 ? '0' : '') + n;
    }


    /**
     * 「标记参数」—— 工作流作者用 # 标出来的那些。
     *
     * 作者标了 # 就等于告诉你「这几个才是要调的」，所以这种情况下
     * 其余几十个参数全部不显示（见 renderParams）。这样客户不会误改到
     * 采样器、模型加载这些一改就出废图的东西。
     */
    /**
     * 找出工作流里所有「要你提供一张图」的参数。
     *
     * 为什么除了标记参数还要单独把它们捞出来：
     * `#` 标记是作者给「**可调参数**」用的，而输入图不是可调参数，是**必须提供的素材** ——
     * 作者没标它，不等于用户不需要给它选图。
     *
     * 实测就撞上过：一份工作流标了 5 个参数（提示词/宽高比/步数/画质），
     * 而真正卡住跑不动的是**没被标记的** `#470 LoadImage` ——
     * 它引用了一张已被删掉的图。因为只显示标记项，那个参数在界面上压根不出现，
     * 用户既看不到问题、也无从修。所以这一类必须无条件显示。
     */
    function collectImageParams(model) {
        const out = [];
        if (!model || !Array.isArray(model.nodes)) return out;
        model.nodes.forEach(function (node) {
            (node.params || []).forEach(function (param) {
                if (!isImageParam(param, node)) return;
                if (param.marker) return; // 标了 # 的已经在上面那组里显示，不重复
                out.push({ param: param, node: node });
            });
        });
        return out;
    }

    function renderMarkedSection(model) {
        const head = ''
            + '<div class="comfy-marked-head">'
            +   '<span class="comfy-marked-title">标记参数</span>'
            +   '<span class="comfy-marked-hint">作者用 # 标出了 ' + model.marked.length + ' 个要调的</span>'
            + '</div>';
        const rows = model.marked.map(renderMarkedRow).join('');
        let html = head + '<div class="comfy-marked-body">' + rows + '</div>';

        // 输入图无条件显示（理由见 collectImageParams 的注释）
        const images = collectImageParams(model);
        if (images.length > 0) {
            html += ''
                + '<div class="comfy-marked-head comfy-inputs-head">'
                +   '<span class="comfy-marked-title">输入图</span>'
                +   '<span class="comfy-marked-hint">工作流要用的图片素材，不是可调参数</span>'
                + '</div>'
                + '<div class="comfy-marked-body">'
                +   images.map(renderImageRow).join('')
                + '</div>';
        }
        return html;
    }

    function renderImageRow(entry) {
        const param = entry.param;
        const key = escapeHtml(param.key);
        const control = buildControl(param);
        const label = (entry.node && entry.node.title) || (entry.node && entry.node.classType) || param.name;

        // 当前值不在可选项里 = 那个文件在 ComfyUI 里已经不存在了。
        // 这是最需要用户注意的状态（多半就是他跑不动的原因），所以显式标红。
        const choices = Array.isArray(param.choices) ? param.choices : [];
        const current = String(param.value == null ? '' : param.value);
        const broken = !!current && choices.indexOf(current) < 0;

        return ''
            + '<div class="comfy-marked-row' + (broken ? ' comfy-image-broken' : '') + '">'
            +   '<div class="comfy-marked-label">'
            +     '<span class="comfy-marked-num">图</span>'
            +     '<span class="comfy-marked-name">' + escapeHtml(label) + '</span>'
            +   '</div>'
            +   (broken
                    ? '<div class="comfy-image-broken-hint">这张图在 ComfyUI 里已经不存在了（'
                        + escapeHtml(current) + '），跑之前得重新选一张</div>'
                    : '')
            +   '<div class="comfy-marked-control">' + control
            +     '<div class="comfy-marked-actions">' + imageActionButtons(key) + '</div>'
            +     '<div class="comfy-img-preview" data-img-preview="' + key
            +       '"><div class="comfy-img-preview-empty">正在加载预览…</div></div>'
            +   '</div>'
            + '</div>';
    }

    /**
     * 图片参数的两个动作按钮。
     * 「标记参数」和「输入图」两处共用 —— 同一个东西在两处的按钮必须完全一样，
     * 否则会出现「这处能选文件、那处不能」这种说不出理由的差异。
     */
    function imageActionButtons(key) {
        return ''
            + '<div role="button" tabindex="0" class="comfy-mini-btn" data-capture-for="' + key
            +   '" title="读取 Photoshop 当前选区并传到 ComfyUI">取选区</div>'
            + '<div role="button" tabindex="0" class="comfy-mini-btn" data-file-for="' + key
            +   '" title="从磁盘上挑一张图片传上去">选文件</div>';
    }

    function renderMarkedRow(entry) {
        const param = entry.param;
        const key = escapeHtml(param.key);
        const numText = '#' + pad2(entry.num);
        const label = entry.label || param.name;
        const control = buildControl(param);

        if (!control) {
            // 标了但画不出来（比如 V3 动态类型）。要说清楚，别让它凭空消失 ——
            // 作者标了 5 个而界面只出 4 个，用户只会以为插件漏了。
            return ''
                + '<div class="comfy-marked-row">'
                +   '<div class="comfy-marked-label"><span class="comfy-marked-num">' + numText + '</span>'
                +     '<span class="comfy-marked-name">' + escapeHtml(label) + '</span></div>'
                +   '<div class="info-text">这个参数的控件画不出来（类型不支持），请在 ComfyUI 里改。</div>'
                + '</div>';
        }

        const actions = [];
        // 文本参数 → 从插件那 68 条预设里选
        if (param.kind === 'string') {
            actions.push('<div role="button" tabindex="0" class="comfy-mini-btn" data-preset-for="' + key
                + '" title="从插件的预设库里选一条">预设</div>');
        }
        // 选图参数 → 取选区 + 选文件（和「输入图」那一组用同一份按钮）+ 预览
        const isImage = isImageParam(param, entry.node);
        if (isImage) {
            actions.push(imageActionButtons(key));
        }
        if (param.isSeed) {
            actions.push('<div role="button" tabindex="0" class="comfy-mini-btn" data-seed="' + key
                + '" title="换一个随机种子">随机</div>');
        }

        return ''
            + '<div class="comfy-marked-row">'
            +   '<div class="comfy-marked-label">'
            +     '<span class="comfy-marked-num">' + numText + '</span>'
            +     '<span class="comfy-marked-name">' + escapeHtml(label) + '</span>'
            +   '</div>'
            +   '<div class="comfy-marked-control">' + control
            +     (actions.length ? '<div class="comfy-marked-actions">' + actions.join('') + '</div>' : '')
            +     (isImage
                    ? '<div class="comfy-img-preview" data-img-preview="' + key
                        + '"><div class="comfy-img-preview-empty">正在加载预览…</div></div>'
                    : '')
            +   '</div>'
            +   '<div class="comfy-preset-slot" data-preset-slot="' + key + '"></div>'
            + '</div>';
    }

    // ---------------------------------------------- 预设选取（文本参数）

    // 预设库和主面板共用一份（assets/presets/yushe.json，68 条）。
    // 走 ring-bridge 的加载器而不是自己再读一遍文件 —— 两份缓存迟早会不一致。
    let presetCache = null;

    async function loadPresetList() {
        if (presetCache) return presetCache;
        const bridge = window.HuanmengRingBridge;
        if (bridge && typeof bridge.loadPresets === 'function') {
            try {
                presetCache = (await bridge.loadPresets()) || [];
            } catch (error) {
                presetCache = [];
            }
        } else {
            presetCache = [];
        }
        return presetCache;
    }

    function renderPresetItems(items) {
        return (items || []).map(function (item) {
            return ''
                + '<div role="button" tabindex="0" class="comfy-preset-item" data-preset-use="' + escapeHtml(item.name) + '">'
                +   '<span class="comfy-preset-name">' + escapeHtml(item.name) + '</span>'
                +   '<span class="comfy-preset-text">' + escapeHtml(String(item.prompt || '').slice(0, 36)) + '</span>'
                + '</div>';
        }).join('');
    }

    function closePresetPicker(paramKey) {
        const slot = dom.params.querySelector('[data-preset-slot="' + paramKey.replace(/"/g, '\\"') + '"]');
        if (!slot) return;
        slot.style.display = 'none';
        slot.innerHTML = '';
    }

    async function openPresetPicker(paramKey) {
        const slot = dom.params.querySelector('[data-preset-slot="' + paramKey.replace(/"/g, '\\"') + '"]');
        if (!slot) return;

        // 已经开着，再点一次就收起
        if (slot.style.display !== 'none' && slot.innerHTML) {
            closePresetPicker(paramKey);
            return;
        }

        const presets = await loadPresetList();
        if (presets.length === 0) {
            slot.style.display = '';
            slot.innerHTML = '<div class="info-text">读不到预设库（assets/presets/yushe.json）。</div>';
            return;
        }

        const categories = [];
        const buckets = {};
        presets.forEach(function (item) {
            const category = item.category || '未分类';
            if (!buckets[category]) {
                buckets[category] = [];
                categories.push(category);
            }
            buckets[category].push(item);
        });

        const options = categories.map(function (category) {
            return '<option value="' + escapeHtml(category) + '">'
                + escapeHtml(category) + '（' + buckets[category].length + '）</option>';
        }).join('');

        slot.style.display = '';
        slot.innerHTML = ''
            + '<div class="comfy-preset-picker">'
            +   '<div class="comfy-preset-head">从预设库选一条填入</div>'
            // id 里带上参数 key，免得同时开两个选择器时 id 撞车
            +   '<select id="comfySelect_presetCat_' + escapeHtml(paramKey.replace(/[^A-Za-z0-9]/g, '_'))
            +     '" class="comfy-control" data-preset-cat="1">' + options + '</select>'
            +   '<div class="comfy-preset-items">' + renderPresetItems(buckets[categories[0]]) + '</div>'
            +   '<div class="btn-row" style="margin-top: 6px;">'
            +     '<div role="button" tabindex="0" class="btn btn-secondary comfy-btn" data-preset-close="1">收起</div>'
            +   '</div>'
            + '</div>';
        // 这个 select 是刚生成的，也要换成自绘下拉
        enhanceSelects(slot);
    }

    function applyPresetText(paramKey, presetName) {
        const item = (presetCache || []).find(function (preset) { return preset.name === presetName; });
        if (!item) return;
        const control = dom.params.querySelector('[data-key="' + paramKey.replace(/"/g, '\\"') + '"]');
        if (!control) return;
        control.value = String(item.prompt || '');
        control.dispatchEvent(new Event('input', { bubbles: true }));
        control.dispatchEvent(new Event('change', { bubbles: true }));
        closePresetPicker(paramKey);
        toast('已填入：' + item.name);
    }

    // ------------------------------------------ 取 Photoshop 选区（图片参数）

    function base64ToBytes(text) {
        const binary = atob(String(text));
        const out = new Uint8Array(binary.length);
        for (let index = 0; index < binary.length; index += 1) {
            out[index] = binary.charCodeAt(index);
        }
        return out;
    }

    /**
     * 把上传后的文件名填进那个参数。
     * 传选区、选文件两条路都走这里 —— 显示和取值的行为必须一致。
     */
    function applyUploadedImage(paramKey, filename, note) {
        const control = dom.params.querySelector('[data-key="' + paramKey.replace(/"/g, '\\"') + '"]');
        if (!control) return;

        // 刚传上去的文件不在原来的下拉选项里，得自己塞进去，
        // 否则设了 value 也没用（浏览器会忽略不存在的选项）
        let option = null;
        for (let index = 0; index < control.options.length; index += 1) {
            if (control.options[index].value === filename) {
                option = control.options[index];
                break;
            }
        }
        if (!option) {
            option = document.createElement('option');
            option.value = filename;
            option.text = filename + '（' + (note || '刚传的') + '）';
            // 不能用 select 自带的 add 方法：UXP 的 DOM 实现没有 HTMLSelectElement.add()
            // （真机报 control.add is not a function —— 上传都成功了，就栽在这一句上）。
            // appendChild 是标准 DOM，任何元素都有。
            control.appendChild(option);
        }
        control.value = filename;
        control.dispatchEvent(new Event('change', { bubbles: true }));

        // 自绘下拉的选项列表有签名缓存，刚塞进去的那个新选项要主动刷一下，
        // 否则面板上显示的还会是旧列表（change 事件通常会顺带刷新，这里不赌它）
        const fakeSelect = window.HuanmengFakeSelect;
        if (fakeSelect && control.id && typeof fakeSelect.refreshById === 'function') {
            fakeSelect.refreshById(control.id);
        }

        // 预览要跟着换 —— 不然传完图，缩略图还是旧的那张
        loadImagePreviews();
    }

    /**
     * 从磁盘上挑一张图传给 ComfyUI。
     * 和「取选区」是两条互补的路：选区适合"就是要用画布上这块"，
     * 选文件适合手里已经有素材、或者不在 Photoshop 里的时候。
     */
    async function pickImageFileForParam(paramKey) {
        const client = window.HuanmengComfyClient;
        let uxp = null;
        try {
            uxp = require('uxp');
        } catch (error) {
            showError('读不到本地文件（UXP 文件接口不可用）。');
            return;
        }

        let file = null;
        try {
            file = await uxp.storage.localFileSystem.getFileForOpening({
                types: ['png', 'jpg', 'jpeg', 'webp', 'bmp']
            });
        } catch (error) {
            file = null;
        }
        if (!file) return; // 用户取消，不是错误

        try {
            showProgressText('正在把图片传给 ComfyUI…');
            // 二进制读：不指定 format 的话读回来是字符串，图片就被毁了
            const bytes = await file.read({ format: uxp.storage.formats.binary });
            const uploaded = await client.uploadImage(new Uint8Array(bytes), file.name);
            applyUploadedImage(paramKey, uploaded.name, '刚从文件传的');
            showProgressText('图片已传给 ComfyUI：' + uploaded.name);
            toast('图片已上传');
        } catch (error) {
            showError('上传图片失败：\n' + (error && error.message ? error.message : String(error)));
        }
    }

    // ---------------------------------------------- 上传诊断（落盘可读）

    // 「选区传不回 ComfyUI」反复出现过，光靠用户口述报错说不清楚。
    // 这里把每一步的结果记下来，失败时写进 %TEMP%\huanmeng-comfy-diag.log，
    // 拿文件一看就知道断在哪一步 —— 不用再来回试。
    let uploadDiagStages = [];

    function diagReset() {
        uploadDiagStages = [];
    }

    function diagStage(name, ok, detail) {
        uploadDiagStages.push({
            name: String(name || ''),
            ok: ok === true,
            detail: String(detail == null ? '' : detail).slice(0, 300)
        });
    }

    async function diagWrite() {
        const lines = [
            '幻梦AI · ComfyUI 选区上传诊断',
            '时间：' + new Date().toString(),
            ''
        ];
        uploadDiagStages.forEach(function (stage) {
            lines.push((stage.ok ? '[OK]   ' : '[FAIL] ') + stage.name
                + (stage.detail ? ' :: ' + stage.detail : ''));
        });
        try {
            return await writeDiagnosticFile(lines.join('\n'));
        } catch (error) {
            return '';
        }
    }

    /**
     * 读 Photoshop 当前选区 → 传给 ComfyUI → 把返回的文件名填进这个参数。
     *
     * 取像素那几步沿用主面板 img2img 的写法（getPixels + encodeImageData），
     * 不另起一套 —— 那套已经处理过 16 位文档要强制 8 位这些兼容问题。
     */
    async function captureSelectionForParam(paramKey) {
        diagReset();
        const client = window.HuanmengComfyClient;

        let ps = null;
        try {
            ps = require('photoshop');
        } catch (error) {
            diagStage('require(photoshop)', false, error && error.message);
            await diagWrite();
            showError('这个功能要在 Photoshop 里用。');
            return;
        }
        diagStage('require(photoshop)', true);

        const doc = ps.app.activeDocument;
        if (!doc) {
            diagStage('取活动文档', false, '没有打开的文档');
            await diagWrite();
            showError('请先在 Photoshop 里打开一张图。');
            return;
        }
        diagStage('取活动文档', true, doc.name);

        let bounds = null;
        try { bounds = doc.selection.bounds; } catch (error) { bounds = null; }
        if (!bounds) {
            diagStage('读取选区边界', false, '没有选区');
            await diagWrite();
            showError('还没画选区。请先在画布上用选框工具框一个区域，再点「取选区」。');
            return;
        }
        diagStage('读取选区边界', true,
            bounds.left + ',' + bounds.top + ' → ' + bounds.right + ',' + bounds.bottom);

        // 记下位置和文档：出图之后要「放回原位」就得靠这两样。
        // 放在取像素**之前**记 —— 后面任何一步失败都不影响「原位在哪」这个事实，
        // 用户下次出图仍然能放回去。
        state.captureBounds = {
            left: bounds.left, top: bounds.top, right: bounds.right, bottom: bounds.bottom,
            width: bounds.right - bounds.left, height: bounds.bottom - bounds.top
        };
        state.captureDocId = doc.id;

        let encoded = '';
        try {
            encoded = await ps.core.executeAsModal(async function () {
                const result = await ps.imaging.getPixels({
                    sourceBounds: { left: bounds.left, top: bounds.top, right: bounds.right, bottom: bounds.bottom },
                    // ⚠️ 16 位文档（实测 Canon CR3 RAW）必须压成 8 位：JPEG 只吃 8 位，
                    // 不压的话 encodeImageData 直接失败，而且**报错信息是空的** ——
                    // 用户看到的只有「读取选区失败」五个字，查无可查。
                    // componentSize: 8 对本来就是 8 位的文档无害，所以不判位深、一律带上。
                    // colorSpace/colorProfile 固定成 sRGB：RAW 常带非 sRGB 配置文件，
                    // 不统一的话传上去的图和 ComfyUI 预期的不一致。
                    componentSize: 8,
                    colorSpace: 'RGB',
                    colorProfile: 'sRGB IEC61966-2.1',
                    applyAlpha: true
                });
                try {
                    return await ps.imaging.encodeImageData({
                        imageData: result.imageData,
                        base64: true,
                        quality: 92
                    });
                } finally {
                    if (result.imageData && typeof result.imageData.dispose === 'function') {
                        result.imageData.dispose();
                    }
                }
            }, { commandName: '读取选区送到 ComfyUI' });
        } catch (error) {
            // Photoshop 的异常经常 message 是空的（RAW 那次就是）—— 不能只报五个字，
            // 把 name / 类型 / toString 都凑进来，总有一格有内容。
            const detail = error && (error.message || error.name || String(error)) || '（错误信息为空）';
            diagStage('getPixels + encodeImageData', false, detail);
            await diagWrite();
            showError('读取选区失败：\n' + detail
                + (/16|bit|位|raw|Raw|RAW/i.test(detail) ? '' : '\n\n如果这张是相机 RAW 或 16 位图，请先转成 8 位再取选区。'));
            return;
        }
        diagStage('getPixels + encodeImageData', true, 'base64 长度 ' + encoded.length);

        const pure = String(encoded || '').replace(/^data:image\/\w+;base64,/, '');
        if (!pure) {
            diagStage('base64 解码', false, '编码结果是空的');
            await diagWrite();
            showError('选区是空的，没取到任何像素。');
            return;
        }

        let bytes = null;
        try {
            bytes = base64ToBytes(pure);
        } catch (error) {
            diagStage('base64 解码', false, error && error.message);
            await diagWrite();
            showError('选区数据解码失败：\n' + (error && error.message ? error.message : String(error)));
            return;
        }
        diagStage('base64 解码', true,
            bytes.length + ' 字节，头部 ' + Array.prototype.map.call(bytes.subarray(0, 4), function (b) {
                return ('0' + b.toString(16)).slice(-2);
            }).join(' '));

        try {
            showProgressText('正在把选区传给 ComfyUI…');
            const uploaded = await client.uploadImage(bytes, 'huanmeng-ps-' + Date.now() + '.png');
            diagStage('上传', true, '返回 ' + JSON.stringify(uploaded));

            applyUploadedImage(paramKey, uploaded.name, '刚从选区传的');
            showProgressText('选区已传给 ComfyUI：' + uploaded.name);
            toast('选区已送过去');
        } catch (error) {
            diagStage('上传', false,
                (error && error.message ? error.message : String(error))
                + ' ｜ kind=' + (error && error.kind)
                + ' ｜ transport=' + client.getTransport()
                + ' ｜ 圆环可用=' + client.isRingUsable());
            const path = await diagWrite();
            showError('把选区传给 ComfyUI 失败：\n' + (error && error.message ? error.message : String(error))
                + (path ? '\n\n诊断已写入：\n' + path : ''));
        }
    }

    /**
     * 显示被跳过的参数。
     * 这一段存在的意义：用户看到参数少了，会以为是插件坏了。
     * 明确告诉他为什么少，比让他自己去猜强得多。
     */
    function renderSkipped(skipped) {
        if (!dom.skipped) return;
        const list = Array.isArray(skipped) ? skipped : [];
        if (list.length === 0) {
            dom.skipped.innerHTML = '';
            dom.skipped.style.display = 'none';
            return;
        }

        const rows = list.slice(0, 40).map(function (item) {
            return '<div class="comfy-skip-row">'
                + '<span class="comfy-skip-where">' + escapeHtml(item.classType) + ' · ' + escapeHtml(item.name) + '</span>'
                + '<span class="comfy-skip-why">' + escapeHtml(item.reason) + '</span>'
                + '</div>';
        }).join('');

        const more = list.length > 40
            ? '<div class="comfy-skip-row"><span class="comfy-skip-why">…还有 ' + (list.length - 40) + ' 项，不再列出</span></div>'
            : '';

        dom.skipped.style.display = '';
        dom.skipped.innerHTML = ''
            + '<div role="button" tabindex="0" class="comfy-details-toggle" data-toggle="skipped">'
            +   '有 ' + list.length + ' 个参数不能在插件里改（点开看原因）'
            + '</div>'
            + '<div class="comfy-details-body" id="comfySkippedBody" style="display:none;">' + rows + more + '</div>';
    }

    function renderResults() {
        if (!dom.results) return;
        if (state.results.length === 0) {
            dom.results.innerHTML = '<div class="info-text empty-state">还没有结果。</div>';
            return;
        }

        // 把「会放到哪」明确写出来。
        // 不写的话用户点完只能看到画布上多了个图层，位置对不对全靠自己找 ——
        // 而位置恰恰是这个功能最容易搞错、也最需要一眼确认的东西。
        const target = state.resultTarget;
        const autoOn = readAutoPlaceFlag();
        const where = target
            ? Math.round(target.bounds.left) + ',' + Math.round(target.bounds.top) + ' → '
                + Math.round(target.bounds.right) + ',' + Math.round(target.bounds.bottom)
            : '';
        let hint;
        if (target && autoOn) {
            hint = '<div class="info-text comfy-place-hint">已开启自动放回：出图后会立刻把**第一张**放到 '
                + where + '（等比缩放到这个范围里，不拉伸）。其余几张点按钮放。</div>';
        } else if (target) {
            hint = '<div class="info-text comfy-place-hint">「放回原位」会放到这份工作流提交时记下的位置：'
                + where + '（等比缩放到这个范围里，不拉伸）</div>';
        } else if (autoOn) {
            hint = '<div class="info-text comfy-place-hint">自动放回是开着的，但这次生成没有记下位置 ——'
                + ' 参数旁边点过「取选区」才会有。现在只能「在 Photoshop 中打开」。</div>';
        } else {
            hint = '<div class="info-text comfy-place-hint">这次生成没有记下位置 —— 参数旁边点过「取选区」才会有。'
                + '现在只能「在 Photoshop 中打开」。</div>';
        }
        // 校色的当前状态单独一句：这两个开关一起决定「点下去会发生什么」，
        // 用户不该靠记忆去猜自己上次设了什么。
        hint += readColorMatchFlag()
            ? '<div class="info-text comfy-place-hint">放回时会先做「' + colorMatchMethodLabel(readColorMatchMethod())
                + '」融合校色再贴上去（和工具箱里的「融合校色」同一套算法）。</div>'
            : '<div class="info-text comfy-place-hint">自动校色是关着的，放回去的是原始出图。</div>';

        dom.results.innerHTML = hint + state.results.map(function (item, index) {
            return ''
                + '<div class="comfy-result-item">'
                +   '<img class="comfy-result-img" src="' + item.dataUrl + '" alt="结果 ' + (index + 1) + '">'
                +   '<div class="comfy-result-meta">' + escapeHtml(item.filename) + ' · ' + formatBytes(item.bytes.length) + '</div>'
                +   '<div class="comfy-result-actions">'
                +     (target
                        ? '<div role="button" tabindex="0" class="btn btn-secondary comfy-result-btn" data-place="' + index + '">放回原位</div>'
                        : '')
                +     '<div role="button" tabindex="0" class="btn btn-secondary comfy-result-btn" data-open="' + index + '">在 Photoshop 中打开</div>'
                +   '</div>'
                + '</div>';
        }).join('');
    }

    /**
     * 放回原位 / 校色的诊断单独一个文件。
     * 和上传诊断分开写：共用一个文件的话，后写的会把前面那次的信息覆盖掉，
     * 而这两件事经常连着出问题，正好需要两份都在。
     */
    async function writePlacementDiagnostic(text) {
        return writeDiagnosticFile(
            Array.isArray(text) ? text.join('\n') : String(text || ''),
            'huanmeng-comfy-place.log'
        );
    }

    // ================================================= 连接测试

    /**
     * 连接卡片上的详情区。
     *
     * 必须显示在连接卡片里，不能复用下面「运行」卡片的 showError ——
     * 用户点的是「测试连接」，眼睛就在这个卡片上；详情甩到下面两屏之外，
     * 他只会看到「连接失败」四个字，等于什么都没说。这个错犯过一次。
     */
    function showConnDetail(text, kind) {
        if (!dom.connDetail) return;
        const value = String(text || '');
        dom.connDetail.textContent = value;
        dom.connDetail.className = 'comfy-conn-detail' + (kind ? ' comfy-conn-detail-' + kind : '');
        dom.connDetail.style.display = value ? '' : 'none';
    }

    /**
     * 把诊断结果落成文件。
     * 写系统临时目录，固定文件名、每次覆盖 —— 用户报障时直接把这个文件发过来就行，
     * 不用他一个字一个字念报错。
     *
     * 文件名刻意不叫 gen-*.png / agent-*.png / huanmeng-shot-*.png，
     * 免得被圆环的临时文件清理顺手删掉。
     */
    async function writeDiagnosticFile(text, fileName) {
        try {
            const uxp = require('uxp');
            const folder = await uxp.storage.localFileSystem.getTemporaryFolder();
            const file = await folder.createFile(
                String(fileName || 'huanmeng-comfy-diag.log'), { overwrite: true }
            );
            await file.write(text);
            return file.nativePath || '';
        } catch (error) {
            console.warn('[comfy] 诊断文件写入失败:', error);
            return '';
        }
    }

    async function testConnection() {
        const client = window.HuanmengComfyClient;
        if (!client) {
            setConnectionStatus('失败：客户端脚本没加载', 'bad');
            showConnDetail('comfy-client.js 没有加载成功。\n请确认插件目录下有 src/features/comfy/comfy-client.js，然后重新加载插件。', 'bad');
            return false;
        }

        const input = dom.baseUrl ? dom.baseUrl.value : '';
        client.setBaseUrl(input);
        const base = client.getBaseUrl();
        if (dom.baseUrl) dom.baseUrl.value = base;

        setConnectionStatus('正在连接…', 'pending');
        showConnDetail('', '');
        dom.testBtn.classList.add('disabled');

        try {
            const report = await client.diagnose();

            if (report.verdict === 'ok' || report.verdict === 'ok-ring') {
                const system = report.system || {};
                const version = system.comfyui_version || '未知版本';
                const viaRing = report.transport === 'ring';
                setConnectionStatus('已连接 · ComfyUI ' + version + ' · ' + (viaRing ? '经圆环代发' : '直连'), 'good');
                // 走代理时把原因说一句。用户看到状态栏写着「经圆环代发」会想知道为什么，
                // 不说的话他会以为是坏了。这是提示不是错误，所以不用红色样式。
                showConnDetail(viaRing ? report.advice : '', '');
                toast('ComfyUI 连接成功');
                return true;
            }

            setConnectionStatus(
                report.verdict === 'cors' ? '失败：跨域（CORS）被拦，圆环也不在' : '失败：连不上端口',
                'bad'
            );

            // 每一步都列出来，一眼看出卡在哪
            const lines = [];
            lines.push(report.title);
            lines.push('');
            report.steps.forEach(function (step) {
                lines.push((step.ok ? '✓ ' : '✗ ') + step.name);
                if (step.note) lines.push('    ' + step.note);
            });
            lines.push('');
            lines.push(report.advice);
            let detail = lines.join('\n');

            const path = await writeDiagnosticFile(
                '幻梦AI · ComfyUI 连接诊断\n'
                + '判定：' + report.verdict + '（' + report.title + '）\n'
                + '地址：' + report.base + '\n'
                + '时间：' + new Date().toString() + '\n\n'
                + report.steps.map(function (s) {
                    return (s.ok ? '[OK]   ' : '[FAIL] ') + s.name + ' :: ' + (s.note || '');
                }).join('\n')
                + '\n\n---- 给用户看的完整文案 ----\n' + detail + '\n'
            );
            if (path) detail += '\n\n诊断文件已写入：\n' + path;

            showConnDetail(detail, 'bad');
            return false;
        } catch (error) {
            setConnectionStatus('失败：诊断过程出错', 'bad');
            showConnDetail('诊断过程本身出错了：\n' + (error && error.message ? error.message : String(error)), 'bad');
            return false;
        } finally {
            dom.testBtn.classList.remove('disabled');
        }
    }

    // ================================================ 导入工作流

    function countNodes(api) {
        if (!api || typeof api !== 'object') return 0;
        return Object.keys(api).filter(function (key) {
            const node = api[key];
            return node && typeof node === 'object' && typeof node.class_type === 'string';
        }).length;
    }

    /**
     * 把一份解析好的工作流收进本地列表，并立即选中它。
     */
    async function acceptWorkflow(parsed, name, markers) {
        const form = window.HuanmengComfyForm;
        const convert = window.HuanmengComfyConvert;
        const check = form.validateWorkflowShape(parsed);
        if (!check.ok) {
            showError(check.reason);
            return false;
        }

        // 标记参数随工作流一起存。没传就自己从 _meta.title 里抽 ——
        // 手动导入的 API 文件走这条路（没有界面格式可转，但作者写的 # 还在标题里）。
        let markerTable = markers || null;
        if (!markerTable && convert && typeof convert.markersFromApi === 'function') {
            markerTable = convert.markersFromApi(parsed);
        }

        const now = new Date();
        const entry = {
            id: 'wf_' + now.getTime() + '_' + Math.random().toString(36).slice(2, 8),
            name: String(name || '未命名工作流').replace(/\.json$/i, '').slice(0, 60),
            api: parsed,
            markers: markerTable || {},
            markerCount: markerTable ? Object.keys(markerTable).length : 0,
            nodeCount: countNodes(parsed),
            addedAt: now.getTime(),
            addedAtText: now.getFullYear() + '-' + String(now.getMonth() + 1).padStart(2, '0') + '-' + String(now.getDate()).padStart(2, '0')
        };

        const list = readWorkflows();
        list.unshift(entry);
        // 新导入的排在第一条，所以翻到第一页才能看见它
        state.wfPage = 0;
        const written = writeWorkflows(list);
        if (!written.ok) {
            showError(written.message);
            return false;
        }

        state.currentWorkflowId = entry.id;
        renderWorkflowList();
        await loadWorkflowIntoForm(entry.id);
        toast('已导入：' + entry.name);
        return true;
    }

    // ============================================ 直接读 ComfyUI 的工作流
    //
    // 这是最省事的一条路：不用去 ComfyUI 里「导出 API 格式」、不用来回传文件，
    // 列表里点一下就载入。代价是 ComfyUI 存的是**界面格式**，
    // 得先在本地转成 API 格式 —— 转换在 comfy-convert.js 里做。

    function formatDate(ms) {
        const value = Number(ms);
        if (!value) return '';
        const d = new Date(value);
        return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate())
            + ' ' + pad2(d.getHours()) + ':' + pad2(d.getMinutes());
    }

    function renderComfyWorkflowList(list) {
        if (!dom.browseList) return;
        const all = Array.isArray(list) ? list : [];
        // 留一份原始表：点「显示更多」时是拿它重画，不是拿当前页
        state.browseItems = all;

        if (all.length === 0) {
            dom.browseList.style.display = '';
            dom.browseList.innerHTML = '<div class="info-text empty-state">ComfyUI 里还没有保存的工作流。'
                + '<br>在 ComfyUI 里存一份之后，这里就能直接选。</div>';
            return;
        }

        const client = window.HuanmengComfyClient;
        const page = (client && typeof client.slicePage === 'function')
            ? client.slicePage(all, currentListLimit(), state.browsePage)
            : { items: all, total: all.length, shown: all.length, hasMore: false, page: 0 };
        state.browsePage = page.page;

        dom.browseList.style.display = '';
        dom.browseList.innerHTML = page.items.map(function (item) {
            return ''
                + '<div class="comfy-browse-item" role="button" tabindex="0" data-comfy-wf="' + escapeHtml(item.name) + '">'
                +   '<div class="comfy-browse-name">' + escapeHtml(item.name.replace(/\.json$/i, '')) + '</div>'
                +   '<div class="comfy-browse-meta">' + formatBytes(item.size) + ' · ' + escapeHtml(formatDate(item.modified)) + '</div>'
                + '</div>';
        }).join('')
            + (page.hasMore
                ? '<div class="comfy-list-more" role="button" tabindex="0" data-comfy-wf-more="1">还有 '
                    + (page.total - page.shown) + ' 份，显示更多</div>'
                : '');
    }

    async function browseComfyWorkflows() {
        const client = window.HuanmengComfyClient;
        if (!dom.browseList) return;

        // 列表已经展开着，再点一次就收起来
        if (dom.browseList.style.display !== 'none' && dom.browseList.innerHTML) {
            dom.browseList.style.display = 'none';
            dom.browseList.innerHTML = '';
            // 收起时把翻页游标也归零 —— 不然下次展开会停在「显示更多」之后的那一页，
            // 用户会以为前面的工作流丢了
            state.browsePage = 0;
            return;
        }

        dom.browseBtn.classList.add('disabled');
        showProgressText('正在读取 ComfyUI 里保存的工作流…');
        try {
            const connected = await testConnection();
            if (!connected) {
                showProgressText('');
                return;
            }
            const list = await client.listUserWorkflows();
            // 每次重新读都从第一页开始，否则上次翻到第 3 页会「继承」过来
            state.browsePage = 0;
            renderComfyWorkflowList(list);
            showProgressText('从 ComfyUI 读到 ' + list.length + ' 份工作流，点一个载入。');
        } catch (error) {
            showError('读取 ComfyUI 的工作流列表失败：\n' + (error && error.message ? error.message : String(error)));
        } finally {
            dom.browseBtn.classList.remove('disabled');
        }
    }

    /**
     * 读一份 ComfyUI 里存的工作流，转成 API 格式，载入面板。
     */
    async function importFromComfy(name) {
        const client = window.HuanmengComfyClient;
        const convert = window.HuanmengComfyConvert;
        if (!convert) {
            showError('转换模块没加载（comfy-convert.js）。插件可能装不完整。');
            return;
        }

        showProgressText('正在读取并转换「' + name + '」…');
        let text = '';
        try {
            text = await client.readUserWorkflow(name);
        } catch (error) {
            showError('读这份工作流失败：\n' + (error && error.message ? error.message : String(error)));
            return;
        }

        let ui = null;
        try {
            ui = JSON.parse(text);
        } catch (error) {
            showError('这份工作流的 JSON 解析失败，文件可能坏了。');
            return;
        }

        // 已经是 API 格式就直接用（有些用户会把导出的 API 文件也存进去）
        let api = null;
        let problems = [];
        let markers = null;
        if (convert.isApiFormat(ui)) {
            api = ui;
            // 作者写的 # 标记在 _meta.title 里，一样要抽出来
            markers = convert.markersFromApi(ui);
        } else {
            let objectInfo = null;
            try {
                objectInfo = await client.objectInfo();
            } catch (error) {
                showError('转换需要先读 ComfyUI 的节点定义，但读不到：\n'
                    + (error && error.message ? error.message : String(error)));
                return;
            }
            const result = convert.toApi(ui, objectInfo);
            problems = result.problems;
            if (!result.ok) {
                showError('这份工作流转成可执行格式失败了：\n\n'
                    + convert.summarizeProblems(result.problems)
                    + '\n\n另一条路：在 ComfyUI 里用「工作流 → 导出（API 格式）」，再点上面的「导入 JSON 文件」。');
                return;
            }
            api = result.api;
            markers = result.markers;
        }

        const ok = await acceptWorkflow(api, name.replace(/\.json$/i, ''), markers);
        if (!ok) return;

        // 转换过程的告警要留在界面上 —— 里面最常见的就是「缺模型」，
        // 那正是跑之前最该知道的事。acceptWorkflow 会把状态文字刷掉，所以放它后面。
        const warn = convert.summarizeProblems(problems);
        if (warn) {
            dom.progress.className = 'comfy-warn';
            dom.progress.textContent = '已载入，但转换时有几点要注意：\n' + warn;
        }
    }

    async function importFromFile() {
        const client = window.HuanmengComfyClient;
        let uxp = null;
        try {
            uxp = require('uxp');
        } catch (error) {
            showError('读不到本地文件（UXP 文件接口不可用）。可以改用「粘贴 JSON」。');
            return;
        }

        let file = null;
        try {
            file = await uxp.storage.localFileSystem.getFileForOpening({ types: ['json'] });
        } catch (error) {
            file = null;
        }
        if (!file) return; // 用户取消，不是错误，别弹提示

        let text = '';
        try {
            text = await file.read();
        } catch (error) {
            showError('读不了这个文件：' + (error && error.message ? error.message : '未知原因'));
            return;
        }

        let parsed = null;
        try {
            parsed = JSON.parse(text);
        } catch (error) {
            showError('这个文件不是有效的 JSON，无法解析。\n请确认导出时选的是「API 格式」，并且文件没有在编辑器里被改坏。');
            return;
        }

        // 连接探活顺手做掉，用户省一步
        if (client) await testConnection();
        await acceptWorkflow(parsed, file.name || '未命名工作流');
    }

    async function importFromPaste() {
        if (!dom.pasteArea) return;
        const text = String(dom.pasteArea.value || '').trim();
        if (!text) {
            showError('粘贴框是空的。请先把 ComfyUI 导出的 API 格式 JSON 粘进去。');
            return;
        }
        let parsed = null;
        try {
            parsed = JSON.parse(text);
        } catch (error) {
            showError('这段内容不是有效的 JSON。\n常见原因：粘贴时漏了开头或结尾，或者拿到的是 ComfyUI 的界面格式。');
            return;
        }
        const ok = await acceptWorkflow(parsed, '粘贴的工作流');
        if (ok) {
            dom.pasteArea.value = '';
            dom.pasteBox.style.display = 'none';
        }
    }

    /**
     * 选中一份工作流，拉节点定义，生成参数表单。
     */
    async function loadWorkflowIntoForm(id) {
        const client = window.HuanmengComfyClient;
        const form = window.HuanmengComfyForm;
        const entry = findWorkflow(id);
        if (!entry) return;

        state.currentWorkflowId = id;
        state.currentWorkflow = entry.api;
        state.results = [];
        renderResults();
        renderWorkflowList();
        try {
            localStorage.setItem('huanmeng_comfy_last_wf_v1', id);
        } catch (error) {
            // 记不住上次选的也没关系，下次默认选第一个
        }
        showProgressText('正在读取 ComfyUI 的节点定义…');

        let objectInfo = null;
        try {
            objectInfo = await client.objectInfo();
        } catch (error) {
            state.paramModel = null;
            dom.params.innerHTML = '<div class="info-text empty-state">读不到节点定义，参数界面暂时生成不了。</div>';
            showError((error && error.message ? error.message : String(error))
                + '\n\n参数界面需要先从 ComfyUI 读取节点定义。连上之后重新选一次这份工作流即可。');
            return;
        }

        state.paramModel = form.buildParamModel(objectInfo, entry.api, {
            markers: entry.markers || {},
            // 作者用 # 标了参数，就只显示那几个 —— 那是他告诉你「这几个才是要调的」。
            // 没有标记的工作流不会因此变成空界面（form 里判了 marked 非空才生效）。
            markedOnly: true
        });
        renderParams();

        const stats = state.paramModel.stats;
        showProgressText('已就绪：' + entry.name + ' · 可调参数 ' + stats.paramCount + ' 个（涉及 ' + stats.nodeCount + ' 个节点）');
    }

    // 删除的两步确认状态。
    // 不用 window.confirm：UXP 没有实现 alert/confirm/prompt，调了会直接抛。
    // 也不用弹窗遮罩：这个 UXP 环境里浮层反复出问题（见主面板清空画廊的注释），
    // 内联两步确认没有层叠风险。
    let armedDeleteId = null;
    let armedDeleteTimer = null;

    function disarmDelete() {
        if (armedDeleteTimer) {
            clearTimeout(armedDeleteTimer);
            armedDeleteTimer = null;
        }
        if (armedDeleteId) {
            armedDeleteId = null;
            renderWorkflowList();
        }
    }

    async function deleteWorkflow(id) {
        const entry = findWorkflow(id);
        if (!entry) return;

        const list = readWorkflows().filter(function (item) { return item.id !== id; });
        writeWorkflows(list);

        if (state.currentWorkflowId === id) {
            state.currentWorkflowId = null;
            state.currentWorkflow = null;
            state.paramModel = null;
            renderParams();
            renderResults();
            showProgressText('');
        }
        renderWorkflowList();
        toast('已删除');
    }

    // ================================================== 出图

    /**
     * 收一次表单，把界面上的值合并成最终工作流。
     */
    function collectWorkflow() {
        const form = window.HuanmengComfyForm;
        if (!state.currentWorkflow) {
            throw new Error('还没有选中工作流。');
        }
        const model = state.paramModel;
        if (!model) return state.currentWorkflow;

        const values = {};
        model.nodes.forEach(function (node) {
            node.params.forEach(function (param) {
                const control = dom.params.querySelector('[data-key="' + param.key.replace(/"/g, '\\"') + '"]');
                if (!control) return;
                const raw = param.kind === 'bool' ? control.checked : control.value;
                values[param.key] = form.coerceValue(param.kind, raw);
            });
        });
        return form.applyParamValues(state.currentWorkflow, values);
    }

    async function run() {
        const client = window.HuanmengComfyClient;
        if (state.running) return;
        if (!state.currentWorkflow) {
            showError('先选一份工作流，再点生成。');
            return;
        }

        // 每次跑之前确认连接。连不上就没必要把工作流发出去等超时了，
        // 也顺便让「忘了开 ComfyUI」这个最常见的失败当场暴露。
        const connected = await testConnection();
        if (!connected) {
            // 诊断详情在上面那张「连接」卡片里，这里只负责把用户指过去
            showError('连不上 ComfyUI，没有提交任务。\n具体原因和解决办法在**上面的「ComfyUI 连接」卡片**里，往上看一眼。');
            return;
        }

        let workflow = null;
        try {
            workflow = collectWorkflow();
        } catch (error) {
            showError(error && error.message ? error.message : String(error));
            return;
        }

        // 在提交这一刻把「原位」定下来（快照，之后用户再取别的选区也不影响这张图的归属）
        state.resultTarget = (client && typeof client.snapshotPlaceTarget === 'function')
            ? client.snapshotPlaceTarget(state.captureBounds, state.captureDocId)
            : null;

        state.running = true;
        state.cancelRequested = false;
        state.results = [];
        renderResults();
        dom.runBtn.classList.add('disabled');
        dom.cancelBtn.classList.remove('disabled');
        showProgressText('正在提交…');

        let promptId = null;
        let startedAt = Date.now();
        try {
            const submitted = await client.queuePrompt(workflow);
            promptId = submitted.promptId;
            showProgressText('已提交，任务号 ' + promptId.slice(0, 8) + '… 等待出图');
        } catch (error) {
            state.running = false;
            dom.runBtn.classList.remove('disabled');
            dom.cancelBtn.classList.add('disabled');
            showError(error && error.message ? error.message : String(error));
            return;
        }

        await pollUntilDone(promptId, startedAt);
    }

    /**
     * 轮询直到出结果。
     *
     * history 没出结果不等于失败 —— 可能还在排队、还在跑。
     * 所以这里用 /queue 区分「排队中」和「执行中」，给用户一句有信息量的话，
     * 而不是一个不动的「处理中」。
     */
    async function pollUntilDone(promptId, startedAt) {
        const client = window.HuanmengComfyClient;

        while (state.running) {
            if (state.cancelRequested) {
                await client.interrupt();
                state.running = false;
                dom.runBtn.classList.remove('disabled');
                dom.cancelBtn.classList.add('disabled');
                showProgressText('已中断。');
                return;
            }

            if ((Date.now() - startedAt) > GENERATION_TIMEOUT) {
                state.running = false;
                dom.runBtn.classList.remove('disabled');
                dom.cancelBtn.classList.add('disabled');
                showError('等太久了（超过 ' + Math.round(GENERATION_TIMEOUT / 60000) + ' 分钟），已经停止等待。\n'
                    + '任务可能还在 ComfyUI 里跑着。去 ComfyUI 窗口看看是不是卡在加载模型上。');
                return;
            }

            let entry = null;
            try {
                entry = await client.history(promptId);
            } catch (error) {
                // 查询失败不立刻放弃：ComfyUI 偶尔忙到不回请求是正常的。
                // 但连续失败太多就说明连接真断了，那时才报错退出。
                pollUntilDone._failures = (pollUntilDone._failures || 0) + 1;
                if (pollUntilDone._failures >= 10) {
                    state.running = false;
                    dom.runBtn.classList.remove('disabled');
                    dom.cancelBtn.classList.add('disabled');
                    showError('连着好几次数不到任务状态，可能和 ComfyUI 断开了。\n'
                        + (error && error.message ? error.message : ''));
                    return;
                }
            }
            pollUntilDone._failures = 0;

            if (entry) {
                const outcome = client.readHistoryOutcome(entry);
                if (outcome.done) {
                    if (!outcome.ok) {
                        state.running = false;
                        dom.runBtn.classList.remove('disabled');
                        dom.cancelBtn.classList.add('disabled');
                        showError(outcome.message || 'ComfyUI 报告执行失败，但没有给出原因。');
                        return;
                    }
                    await finishWithEntry(entry, startedAt);
                    return;
                }
                // 有记录但没跑完 —— 继续等
                showProgressText('执行中…已等待 ' + Math.round((Date.now() - startedAt) / 1000) + ' 秒');
            } else {
                const queue = await client.queueState();
                if (queue.running > 0) {
                    showProgressText('执行中…已等待 ' + Math.round((Date.now() - startedAt) / 1000) + ' 秒');
                } else {
                    showProgressText('排队中，前面还有 ' + queue.pending + ' 个任务…');
                }
            }

            await new Promise(function (resolve) { setTimeout(resolve, POLL_INTERVAL); });
        }
    }

    async function finishWithEntry(entry, startedAt) {
        const client = window.HuanmengComfyClient;
        state.running = false;
        dom.runBtn.classList.remove('disabled');
        dom.cancelBtn.classList.add('disabled');

        const descriptors = client.collectOutputImages(entry);
        if (descriptors.length === 0) {
            showError('任务跑完了，但没有任何图片输出。\n'
                + '多半是工作流里没有接 SaveImage / PreviewImage 这类输出节点。请在 ComfyUI 里确认。');
            return;
        }

        showProgressText('正在取回 ' + descriptors.length + ' 张图…');
        const results = [];
        for (let index = 0; index < descriptors.length; index++) {
            const descriptor = descriptors[index];
            try {
                const bytes = await client.viewImage(descriptor);
                results.push({
                    filename: descriptor.filename,
                    subfolder: descriptor.subfolder,
                    type: descriptor.type,
                    bytes: bytes,
                    dataUrl: bytesToDataUrl(bytes)
                });
            } catch (error) {
                console.warn('[comfy] 取图失败:', descriptor, error);
            }
        }

        state.results = results;
        renderResults();

        const seconds = Math.round((Date.now() - startedAt) / 1000);
        if (results.length === 0) {
            showError('图是跑出来了，但一张都没取回来（下载失败）。\n'
                + '文件在 ComfyUI 的 output 目录里躺着，可以直接去那里拿。');
        } else {
            showProgressText('完成 · ' + results.length + ' 张图 · 用时 ' + seconds + ' 秒');
            toast('出图完成');
        }

        // 用户开了「出图后自动放回」→ 直接把第一张放回去。
        // ⚠️ 复用 placeResultInPhotoshop 同一条路，不另写一遍 ——
        // 手动和自动的行为必须完全一致，否则「有时候能放对有时候放错」最难查。
        const autoIndex = client.autoPlaceIndex({
            enabled: readAutoPlaceFlag(),
            hasTarget: !!state.resultTarget,
            resultCount: results.length
        });
        if (autoIndex >= 0) {
            await placeResultInPhotoshop(autoIndex);
        }
    }

    function cancel() {
        if (!state.running) return;
        state.cancelRequested = true;
        showProgressText('正在中断…');
    }

    // ============================================ 丢进 Photoshop

    /**
     * 在 Photoshop 里打开一张结果图。
     *
     * 做法和插件现有流程一致：写临时文件 → app.open。
     * 没走 createImageDataFromBuffer 是因为那条路要的是解好的 RGBA，
     * 而我们手里是 PNG/JPEG 字节，UXP 里没有可靠的解码器可调。
     * 交给 Photoshop 自己解，最省事也最不容易出错。
     */
    async function openInPhotoshop(index) {
        const item = state.results[index];
        if (!item) return;

        let uxp = null;
        let ps = null;
        try {
            uxp = require('uxp');
            ps = require('photoshop');
        } catch (error) {
            showError('这个功能要在 Photoshop 里用。网页版打不开 Photoshop 文档。');
            return;
        }

        try {
            const fs = uxp.storage.localFileSystem;
            const tempFolder = await fs.getTemporaryFolder();
            const ext = detectImageExt(item.bytes);
            const safeName = String(item.filename || 'comfy').replace(/\.[^.]+$/, '').replace(/[\\/:*?"<>|]+/g, '_').slice(0, 40);
            const file = await tempFolder.createFile('huanmeng-comfy-' + safeName + '-' + Date.now() + '.' + ext, { overwrite: true });
            await file.write(item.bytes);

            await ps.core.executeAsModal(async function () {
                return ps.app.open(file);
            }, { commandName: '打开 ComfyUI 生成图' });

            toast('已在 Photoshop 中打开');
        } catch (error) {
            showError('在 Photoshop 里打开失败：\n' + (error && error.message ? error.message : '未知原因'));
        }
    }

    /**
     * 把结果图放回它来的地方。
     *
     * 「原位」= 这份工作流**提交那一刻**记下的选区（state.resultTarget）。
     * 提交时快照而不是现读：用户完全可能出完图又去取别的选区，
     * 那时按「最后一次取的位置」放回，会放到一个跟这张图毫无关系的地方。
     *
     * 尺寸不一致时**等比缩放**到那个范围里居中，不拉伸 ——
     * 出图尺寸和原选区不同是常态（实测这份工作流里就挂着个 ×4 放大节点），
     * 直接拉成选区大小会把图压变形，那是用户一眼看得见、却说不清哪来的错。
     *
     * 真正写进文档的那一步复用主面板的精确回图通道（window.HuanmengPhotoshopPlace）：
     * 写临时文件 → placeEvent 置入 → 读回实际边界 → 缩放 → 移到位 → 栅格化。
     * 那条路连「原文档已关闭就别贴」这种保护都做好了，不该在这里另写一套。
     */
    async function placeResultInPhotoshop(index) {
        const item = state.results[index];
        if (!item) return;

        const target = state.resultTarget;
        if (!target) {
            showError('这次生成没有记下位置，放不回去。\n\n'
                + '想放回原位的话：在参数旁边点一次「取选区」，让它知道原位在哪，然后再点生成。');
            return;
        }

        let place = null;
        try {
            require('photoshop');
            place = window.HuanmengPhotoshopPlace;
        } catch (error) {
            place = null;
        }
        if (!place || typeof place.placeImageAtBounds !== 'function') {
            showError('这个功能要在 Photoshop 里用（回图通道没加载上）。');
            return;
        }

        const client = window.HuanmengComfyClient;
        if (!client) {
            showError('ComfyUI 客户端脚本没加载，放不了。');
            return;
        }
        // 尺寸从字节里读 —— UXP 里没法可靠解码图片（实测几 MB 的 data URL
        // 拿到的 naturalWidth 是 0），而表头是明文的，几十字节就能读出来。
        const size = client && typeof client.readImageSize === 'function'
            ? client.readImageSize(item.bytes)
            : null;
        if (!size) {
            showError('读不出这张图的尺寸，没法按比例放回去。\n'
                + '可以先用「在 Photoshop 中打开」，再自己拖过去。');
            return;
        }

        const rect = client.fitRectInside(size.width, size.height, target.bounds);
        if (!rect) {
            showError('算不出要放的范围，请重新取一次选区再试。');
            return;
        }

        const shortName = String(item.filename || '出图').replace(/\.[^.]+$/, '').slice(0, 40);

        // 要不要校色、用什么参数，在**面板这边**定完再交给回写通道 ——
        // 那边的职责只是执行（读原画面 → 置入 → 读图层 → 校色 → 回写），不掺业务判断。
        // 判断逻辑是纯函数，能离线测；上限那两个数字也在那里。
        const method = readColorMatchMethod();
        const plan = (typeof client.colorMatchPlan === 'function')
            ? client.colorMatchPlan({ enabled: readColorMatchFlag(), method: method, bounds: rect })
            : { apply: false, reason: 'client-too-old' };

        // 校色的**真实结果**由回写通道回调填进来。
        // 不能拿「计划里写了要校色」当结果 —— 校色失败是静默降级，
        // 图层和成功时长得一样（图层名还是我们自己起的，拿它当证据等于自己证明自己）。
        let colorOutcome = null;
        const placementOptions = plan.apply
            ? {
                colorMatch: Object.assign({}, plan.options, {
                    onResult: function (info) { colorOutcome = info || null; }
                })
            }
            : null;
        const layerName = '幻梦 ComfyUI' + (plan.apply ? ' · 校色' : '') + ' · ' + shortName;

        try {
            showProgressText(plan.apply ? '正在校色并放回原位…' : '正在放回原位…');
            const layer = await place.placeImageAtBounds(
                item.dataUrl, rect, layerName, target.documentId, placementOptions
            );
            const note = describeColorMatchOutcome(plan, colorOutcome, method);
            showProgressText('已放回原位'
                + (layer && layer.name ? '（图层：' + layer.name + '）' : '')
                + ' · ' + size.width + '×' + size.height + ' → ' + rect.width + '×' + rect.height
                + note.text);
            toast(note.warn ? '已放回，但校色没做成' : (plan.apply ? '已校色并放回原位' : '已放回原位'));
            if (note.warn) {
                // 静默降级必须说出来，否则用户以为校过了，而图上没变化
                showError('图已经放回原位了，**但校色没做成**：\n' + note.text.replace(/^ · /, '')
                    + '\n\n放上去的是原始出图。');
                await writePlacementDiagnostic([
                    '幻梦AI · ComfyUI 放回原位诊断',
                    '时间：' + new Date().toString(),
                    '',
                    '选区：' + Math.round(rect.left) + ',' + Math.round(rect.top) + ' → '
                        + Math.round(rect.right) + ',' + Math.round(rect.bottom)
                        + '（' + rect.width + '×' + rect.height + '，' + plan.pixels + ' 像素）',
                    '出图：' + size.width + '×' + size.height,
                    '校色计划：' + (plan.apply ? '要校色（' + colorMatchMethodLabel(method) + '）' : '不校色，原因=' + plan.reason),
                    '校色实际结果：' + JSON.stringify(colorOutcome),
                    '回图通道：' + (typeof place.placeImageAtBounds === 'function' ? '已加载' : '缺失')
                ]);
            }
        } catch (error) {
            const message = error && error.message ? error.message : String(error);
            showError('放回原位失败：\n' + message
                + (/关闭/.test(message) ? '' : '\n\n如果原文档已经不在了，重新取一次选区再生成。'));
        }
    }

    /**
     * 把「校色到底做成了没有」翻译成一句给用户看的话。
     *
     * 分四种情况，缺一种就会出现「界面说校了、图上其实没校」这种最坏的结果：
     *   ① 计划里就不校色（开关关着 / 选区无效 / 客户端太旧）→ 说清原因
     *   ② 计划校色、但**没收到回调** → 回图通道是旧版，根本没执行到校色那一步
     *   ③ 回调说做成了 → 正常
     *   ④ 回调说没做成 → 说清是读原画面失败还是校色本身报错
     */
    function describeColorMatchOutcome(plan, outcome, method) {
        if (!plan.apply) {
            if (plan.reason === 'client-too-old') {
                return { text: ' · 未校色（客户端脚本是旧版，请重新同步插件）', warn: true };
            }
            if (plan.reason === 'no-bounds') {
                return { text: ' · 未校色（选区无效）', warn: true };
            }
            return { text: '', warn: false };  // 开关关着，界面上另有说明
        }
        if (!outcome) {
            return { text: ' · 校色没执行（回图通道是旧版：它不认识校色参数）', warn: true };
        }
        if (outcome.applied === true) {
            return { text: ' · ' + colorMatchMethodLabel(method) + '校色完成', warn: false };
        }
        if (outcome.reason === 'no-reference') {
            return { text: ' · 校色没执行（读原画面失败）', warn: true };
        }
        return {
            text: ' · 校色失败（' + (outcome.message || '未知原因') + '），放上去的是原始出图',
            warn: true
        };
    }

    // ==================================================== 事件

    function onClick(event) {
        const target = event.target;
        if (!target || !target.closest) return;

        // ---- 标记参数上的两个动作

        const presetBtn = target.closest('[data-preset-for]');
        if (presetBtn) {
            openPresetPicker(presetBtn.getAttribute('data-preset-for'));
            return;
        }

        const captureBtn = target.closest('[data-capture-for]');
        if (captureBtn) {
            captureSelectionForParam(captureBtn.getAttribute('data-capture-for'));
            return;
        }

        const fileBtn = target.closest('[data-file-for]');
        if (fileBtn) {
            pickImageFileForParam(fileBtn.getAttribute('data-file-for'));
            return;
        }

        const presetClose = target.closest('[data-preset-close]');
        if (presetClose) {
            const slot = presetClose.closest('[data-preset-slot]');
            if (slot) closePresetPicker(slot.getAttribute('data-preset-slot'));
            return;
        }

        // 点某条预设 → 填进它所在的那一行的参数里。
        // 目标参数 key 从最近的 [data-preset-slot] 祖先上取，不用把 key 重复写进每个条目。
        const presetUse = target.closest('[data-preset-use]');
        if (presetUse) {
            const slot = presetUse.closest('[data-preset-slot]');
            if (slot) {
                applyPresetText(slot.getAttribute('data-preset-slot'), presetUse.getAttribute('data-preset-use'));
            }
            return;
        }

        const seedBtn = target.closest('[data-seed]');
        if (seedBtn) {
            const input = dom.params.querySelector('[data-key="' + seedBtn.getAttribute('data-seed').replace(/"/g, '\\"') + '"]');
            if (input) input.value = window.HuanmengComfyForm.randomSeed();
            return;
        }

        const pick = target.closest('[data-wf-pick]');
        if (pick) {
            loadWorkflowIntoForm(pick.getAttribute('data-wf-pick'));
            return;
        }

        const del = target.closest('[data-wf-del]');
        if (del) {
            const id = del.getAttribute('data-wf-del');
            if (armedDeleteId !== id) {
                // 第一次点：只是亮一下，不删
                if (armedDeleteTimer) clearTimeout(armedDeleteTimer);
                armedDeleteId = id;
                renderWorkflowList();
                armedDeleteTimer = setTimeout(function () {
                    armedDeleteId = null;
                    armedDeleteTimer = null;
                    renderWorkflowList();
                }, 4000);
                return;
            }
            // 第二次点：真删
            disarmDelete();
            deleteWorkflow(id);
            return;
        }

        // 「显示更多」两份列表各一个。UXP 里 overflow 不生效，翻页按钮就是唯一的
        // 「看剩下的」入口 —— 挂了根节点，所以两份都被 onClick 收得到。
        const moreImported = target.closest('[data-wf-more]');
        if (moreImported) {
            state.wfPage += 1;
            renderWorkflowList();
            return;
        }

        const moreBrowse = target.closest('[data-comfy-wf-more]');
        if (moreBrowse) {
            state.browsePage += 1;
            renderComfyWorkflowList(state.browseItems);
            return;
        }

        const placeBtn = target.closest('[data-place]');
        if (placeBtn) {
            placeResultInPhotoshop(parseInt(placeBtn.getAttribute('data-place'), 10));
            return;
        }

        const openBtn = target.closest('[data-open]');
        if (openBtn) {
            openInPhotoshop(parseInt(openBtn.getAttribute('data-open'), 10));
            return;
        }

        const toggle = target.closest('[data-toggle="skipped"]');
        if (toggle) {
            const body = $('comfySkippedBody');
            if (body) body.style.display = body.style.display === 'none' ? '' : 'none';
            return;
        }
    }

    function init() {
        dom = {
            // 整个 ComfyUI 面板的根（index.html 里的 <div id="comfy" class="tab-content">）。
            // 所有动态生成的按钮都委托到它身上 —— 理由见下面挂 onClick 那段。
            root: $('comfy'),
            baseUrl: $('comfyBaseUrl'),
            testBtn: $('comfyTestBtn'),
            connStatus: $('comfyConnStatus'),
            connDetail: $('comfyConnDetail'),
            importBtn: $('comfyImportBtn'),
            browseBtn: $('comfyBrowseBtn'),
            browseList: $('comfyBrowseList'),
            pasteToggleBtn: $('comfyPasteToggleBtn'),
            pasteBox: $('comfyPasteBox'),
            pasteArea: $('comfyPasteArea'),
            pasteConfirmBtn: $('comfyPasteConfirmBtn'),
            workflowList: $('comfyWorkflowList'),
            params: $('comfyParams'),
            skipped: $('comfySkipped'),
            runBtn: $('comfyRunBtn'),
            cancelBtn: $('comfyCancelBtn'),
            progress: $('comfyProgress'),
            autoPlace: $('comfyAutoPlaceToggle'),
            colorMatch: $('comfyColorMatchToggle'),
            colorMatchMethod: $('comfyColorMatchMethod'),
            expandAll: $('comfyExpandAllToggle'),
            results: $('comfyResults')
        };

        // 面板不在（脚本单独加载或结构被改）就直接退出，不要让整块报错
        if (!dom.runBtn) {
            console.warn('[comfy] 找不到面板节点，ComfyUI 面板未初始化');
            return;
        }

        const client = window.HuanmengComfyClient;
        if (dom.baseUrl && client) dom.baseUrl.value = client.getBaseUrl();
        else if (dom.baseUrl) dom.baseUrl.value = 'http://127.0.0.1:8188';

        if (dom.testBtn) dom.testBtn.addEventListener('click', testConnection);
        if (dom.importBtn) dom.importBtn.addEventListener('click', importFromFile);
        if (dom.browseBtn) dom.browseBtn.addEventListener('click', browseComfyWorkflows);
        // 列表是动态生成的，用事件委托；它不在参数区里，所以单独挂
        if (dom.browseList) {
            dom.browseList.addEventListener('click', function (event) {
                const target = event.target;
                if (!target || !target.closest) return;
                const item = target.closest('[data-comfy-wf]');
                if (item) importFromComfy(item.getAttribute('data-comfy-wf'));
            });
        }
        if (dom.pasteConfirmBtn) dom.pasteConfirmBtn.addEventListener('click', importFromPaste);
        if (dom.pasteToggleBtn && dom.pasteBox) {
            dom.pasteToggleBtn.addEventListener('click', function () {
                dom.pasteBox.style.display = dom.pasteBox.style.display === 'none' ? '' : 'none';
            });
        }
        if (dom.runBtn) dom.runBtn.addEventListener('click', run);
        if (dom.cancelBtn) dom.cancelBtn.addEventListener('click', cancel);

        // 「出图后自动放回原位」开关：状态存在 localStorage，重开插件还在
        if (dom.autoPlace) {
            dom.autoPlace.checked = readAutoPlaceFlag();
            dom.autoPlace.addEventListener('change', function () {
                writeAutoPlaceFlag(dom.autoPlace.checked === true);
                // 提示文字跟着开关变，否则用户不知道这个开关当前意味着什么
                renderResults();
            });
        }

        // 「放回前自动校色」开关 + 方法
        if (dom.colorMatch) {
            dom.colorMatch.checked = readColorMatchFlag();
            dom.colorMatch.addEventListener('change', function () {
                writeColorMatchFlag(dom.colorMatch.checked === true);
                syncColorMatchMethodAvailability();
                renderResults();
            });
        }
        if (dom.colorMatchMethod) {
            dom.colorMatchMethod.value = readColorMatchMethod();
            dom.colorMatchMethod.addEventListener('change', function () {
                writeColorMatchMethod(dom.colorMatchMethod.value);
                renderResults();
            });
        }
        // 「列表全部展开」开关：默认全展开，切成「只显示部分」时两份列表都变成
        // 一页 6 条 + 显示更多。状态存 localStorage，重开插件还在。
        if (dom.expandAll) {
            dom.expandAll.checked = readListExpandAllFlag();
            dom.expandAll.addEventListener('change', function () {
                writeListExpandAllFlag(dom.expandAll.checked === true);
                // 两个列表都按新设置重画
                renderWorkflowList();
                if (state.browseItems.length > 0 && dom.browseList.innerHTML) {
                    renderComfyWorkflowList(state.browseItems);
                }
            });
        }

        // 这两个开关独立生效，但方法选择只在「自动校色」开着时才有意义，
        // 灰掉能省掉用户「改了没反应」的困惑。
        syncColorMatchMethodAvailability();

        // 面板里**所有**下拉都要换成自绘控件（.custom-select），包括直接写在
        // index.html 里的那个校色方法下拉。
        //
        // 静态下拉最容易漏：动态生成的那些每次渲染都会调 enhanceSelects()，
        // 而这个只在页面加载时存在一次 —— 没人管它，它就一直是系统原生样式
        // （用户看到的「很古老的原生下拉框」）。
        // 挂在**根节点**上而不是某个容器上，理由和事件委托一样：逐个容器挂必然漏。
        enhanceSelects(dom.root);

        // ---- 动态按钮统一委托到**面板根节点**上
        //
        // 表单、列表、结果都是运行时重建的，逐个绑定会在重画后失效，所以用事件委托。
        // 关键是「挂在哪一层」—— 这里**必须挂在根上，不能逐个容器挂**：
        //
        //   这些容器是**兄弟节点**，不是父子关系（参数 #comfyParams、跳过项 #comfySkipped、
        //   结果 #comfyResults 各是一个 div）。逐个挂的话，漏掉一个就是一片按钮
        //   点下去既不报错也不生效，而且外面完全看不出来：
        //     · 漏挂工作流列表 → 「选中」「删除」两个按钮失效（犯过一次）
        //     · 漏挂结果区     → 「在 Photoshop 中打开」「放回原位」全都点不动（又犯一次）
        //     · 漏挂跳过项容器 → 「有 N 个参数不能在插件里改（点开看原因）」点不开
        //   挂在根上就不存在「新加的容器忘了挂」这回事。
        //
        // ⚠️ 只挂这一处。多挂一层会一次点击处理两遍（事件冒泡到根还会再走一遍），
        // 表现是「取选区」传两张图、删除点一次删两次这种诡异现象。
        //
        // 控件值不在这里收 —— collectWorkflow() 跑之前统一从 DOM 读一遍，
        // 用户改了参数又不点生成，原始工作流就不会被污染。
        if (dom.root) dom.root.addEventListener('click', onClick);
        // 预设选择器里换分类 → 重画条目列表
        if (dom.params) {
            dom.params.addEventListener('change', function (event) {
                const target = event.target;
                if (!target || !target.getAttribute || !target.getAttribute('data-preset-cat')) return;
                const slot = target.closest('[data-preset-slot]');
                if (!slot) return;
                const list = slot.querySelector('.comfy-preset-items');
                if (!list) return;
                const category = String(target.value || '');
                const items = (presetCache || []).filter(function (item) {
                    return (item.category || '未分类') === category;
                });
                list.innerHTML = renderPresetItems(items);
            });
        }

        renderWorkflowList();
        renderParams();
        renderResults();
        showProgressText('');

        // 上次选过的工作流，顺手恢复
        const list = readWorkflows();
        if (list.length > 0) {
            const last = localStorage.getItem('huanmeng_comfy_last_wf_v1');
            const target = list.find(function (item) { return item.id === last; }) || list[0];
            if (target) {
                state.currentWorkflowId = target.id;
                renderWorkflowList();
                // 不在这里拉 object_info：进面板就发一个 1.8MB 的请求太重，
                // 等用户真的要用（点选中或点生成）时再拉。
            }
        }
    }

    window.HuanmengComfyPanel = {
        init: init,
        testConnection: testConnection,
        loadWorkflowIntoForm: loadWorkflowIntoForm,
        _state: state
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
