package com.godox.x3floatingtrigger

import android.annotation.SuppressLint
import android.content.ContentUris
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Bundle
import android.provider.MediaStore
import android.text.InputType
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.HorizontalScrollView
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import java.util.concurrent.Executors

/**
 * 手机特化原生幻梦 AI 修图台（赛博朋克风格 · 零 Emoji · 全 Vector SVG · 仅保留 GRS 与 New API）：
 * - 沉浸式大画布：按住画面看原图 (BEFORE)，松手看成片 (AFTER)
 * - 横向修图画廊历史条：随时点选任意历史成片对比或保存
 * - 完整内置 yushe.json 专业预设分类 + 1K/2K/4K 分辨率 + 实时百分比进度条
 */
class AiRetouchActivity : AppCompatActivity() {

    private val worker = Executors.newSingleThreadExecutor()
    private var presets: List<AiRetouchClient.Preset> = emptyList()
    private var selectedProvider: AiRetouchClient.Provider = AiRetouchClient.Provider.GRS
    private var selectedRes: String = "1K"
    private var selectedPresetName: String = ""

    private var sourceBitmap: Bitmap? = null
    private var currentResult: Bitmap? = null
    private val historyResults = mutableListOf<Bitmap>()
    private var busy = false

    private lateinit var ivCanvas: ImageView
    private lateinit var tvCanvasBadge: TextView
    private lateinit var galleryStrip: LinearLayout
    private lateinit var catStrip: LinearLayout
    private lateinit var presetStrip: LinearLayout
    private lateinit var etPrompt: EditText
    private lateinit var progressBar: ProgressBar
    private lateinit var tvProgress: TextView
    private lateinit var btnGenerate: LinearLayout
    private lateinit var btnGenerateLabel: TextView
    private lateinit var resChips: Map<String, LinearLayout>

    // 折叠 API 配置抽屉（仅 GRS & New API）
    private lateinit var apiDrawer: LinearLayout
    private lateinit var tabGrs: LinearLayout
    private lateinit var tabNewApi: LinearLayout
    private lateinit var grsQuickRow: LinearLayout
    private lateinit var etBaseUrl: EditText
    private lateinit var etModel: EditText
    private lateinit var etApiKey: EditText
    private lateinit var tvApiState: TextView

    private val pickImageLauncher = registerForActivityResult(ActivityResultContracts.GetContent()) { uri: Uri? ->
        if (uri != null) loadBitmapFromUri(uri)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        window.statusBarColor = Color.parseColor(CyberUi.BG)
        window.navigationBarColor = Color.parseColor(CyberUi.BG)
        selectedProvider = Prefs.getAiProvider(this)
        presets = AiRetouchClient.loadPresets(this)
        buildUi()
        loadLatestShot()
    }

    override fun onDestroy() {
        worker.shutdownNow()
        super.onDestroy()
    }

    @SuppressLint("ClickableViewAccessibility")
    private fun buildUi() {
        val scroll = ScrollView(this).apply {
            setBackgroundColor(Color.parseColor(CyberUi.BG))
            isFillViewport = true
        }
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(CyberUi.dp(14), CyberUi.dp(12), CyberUi.dp(14), CyberUi.dp(20))
        }

        // ==================== 顶栏工具条 ====================
        val top = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 0, 0, CyberUi.dp(10))
        }
        top.addView(CyberUi.iconBtn(this, R.drawable.ic_cyber_back, CyberUi.TEXT) { finish() })
        top.addView(TextView(this).apply {
            text = "DREAM AI"
            textSize = 16f
            letterSpacing = 0.16f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.CYAN))
            setPadding(CyberUi.dp(10), 0, 0, 0)
        }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))

        fun addTopIcon(res: Int, tint: String, onClick: () -> Unit) {
            val b = CyberUi.iconBtn(this, res, tint, CyberUi.SURFACE, CyberUi.BORDER, 36, 18, onClick)
            (b.layoutParams as LinearLayout.LayoutParams).marginStart = CyberUi.dp(6)
            top.addView(b)
        }
        addTopIcon(R.drawable.ic_cyber_camera, CyberUi.CYAN) { loadLatestShot() }
        addTopIcon(R.drawable.ic_cyber_image, CyberUi.TEXT) { pickImageLauncher.launch("image/*") }
        addTopIcon(R.drawable.ic_cyber_save, CyberUi.GREEN) { saveCurrentResult() }
        addTopIcon(R.drawable.ic_cyber_settings, CyberUi.MAGENTA) {
            apiDrawer.visibility = if (apiDrawer.visibility == View.VISIBLE) View.GONE else View.VISIBLE
        }
        root.addView(top)

        // ==================== API 抽屉（仅 GRS / New API） ====================
        apiDrawer = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.SURFACE, CyberUi.MAGENTA, 12)
            setPadding(CyberUi.dp(12), CyberUi.dp(10), CyberUi.dp(12), CyberUi.dp(12))
            visibility = if (Prefs.getAiApiKey(this@AiRetouchActivity).isBlank()) View.VISIBLE else View.GONE
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = CyberUi.dp(10)
            }
        }
        val pSeg = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.BG, CyberUi.BORDER, 9)
            setPadding(CyberUi.dp(3), CyberUi.dp(3), CyberUi.dp(3), CyberUi.dp(3))
        }
        tabGrs = CyberUi.chip(this, "GRS", null, CyberUi.BG, CyberUi.BG, CyberUi.SUBTEXT, true) {
            selectProvider(AiRetouchClient.Provider.GRS, true)
        }.apply { gravity = Gravity.CENTER }
        tabNewApi = CyberUi.chip(this, "NEWAPI", null, CyberUi.BG, CyberUi.BG, CyberUi.SUBTEXT, true) {
            selectProvider(AiRetouchClient.Provider.NEWAPI, true)
        }.apply { gravity = Gravity.CENTER }
        pSeg.addView(tabGrs, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        pSeg.addView(tabNewApi, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        apiDrawer.addView(pSeg)

        // GRS 线路与模型快选条
        val grsScroll = HorizontalScrollView(this).apply {
            isHorizontalScrollBarEnabled = false
            setPadding(0, CyberUi.dp(8), 0, 0)
        }
        grsQuickRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        grsQuickRow.addView(makeSmallChip("国内直连") { etBaseUrl.setText("https://grsai.dakka.com.cn") })
        grsQuickRow.addView(makeSmallChip("海外站") { etBaseUrl.setText("https://grsaiapi.com") })
        AiRetouchClient.GRS_MODELS.forEach { m ->
            grsQuickRow.addView(makeSmallChip(m) { etModel.setText(m) })
        }
        grsScroll.addView(grsQuickRow)
        apiDrawer.addView(grsScroll)

        etBaseUrl = makeInput("BASE URL", Prefs.getAiBaseUrl(this))
        etModel = makeInput("MODEL", Prefs.getAiModel(this))
        etApiKey = makeInput("API KEY", Prefs.getAiApiKey(this)).apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
        }
        apiDrawer.addView(etBaseUrl)
        apiDrawer.addView(etModel)
        apiDrawer.addView(etApiKey)

        tvApiState = TextView(this).apply {
            text = ""
            textSize = 11f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.CYAN))
            setPadding(0, CyberUi.dp(6), 0, CyberUi.dp(6))
        }
        apiDrawer.addView(tvApiState)

        val apiBtns = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        apiBtns.addView(
            CyberUi.neonButton(this, "保存", R.drawable.ic_cyber_check, CyberUi.CYAN, CyberUi.BLUE, CyberUi.BG) {
                saveApiConfig()
                apiDrawer.visibility = View.GONE
            },
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = CyberUi.dp(8) }
        )
        apiBtns.addView(
            CyberUi.chip(this, "PING", R.drawable.ic_cyber_radar, CyberUi.SURFACE_ALT, CyberUi.BORDER, CyberUi.CYAN, true) {
                saveApiConfig()
                tvApiState.text = "PING..."
                worker.execute {
                    val (ok, msg) = AiRetouchClient.testConnection(selectedProvider, etBaseUrl.text.toString(), etApiKey.text.toString())
                    runOnUiThread {
                        tvApiState.text = msg
                        tvApiState.setTextColor(Color.parseColor(if (ok) CyberUi.GREEN else CyberUi.RED))
                    }
                }
            }.apply { gravity = Gravity.CENTER },
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        )
        apiDrawer.addView(apiBtns)
        root.addView(apiDrawer)

        // ==================== 沉浸式修图画布（按住看原图 / 松手看成片） ====================
        val canvasWrap = FrameLayout(this).apply {
            background = CyberUi.box(this@AiRetouchActivity, "#04060B", CyberUi.BORDER, 14)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, CyberUi.dp(270)).apply {
                bottomMargin = CyberUi.dp(8)
            }
        }
        ivCanvas = ImageView(this).apply {
            scaleType = ImageView.ScaleType.FIT_CENTER
            layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
            setOnTouchListener { _, ev ->
                if (currentResult == null) return@setOnTouchListener false
                when (ev.action) {
                    MotionEvent.ACTION_DOWN -> {
                        ivCanvas.setImageBitmap(sourceBitmap)
                        tvCanvasBadge.text = "BEFORE"
                        tvCanvasBadge.setTextColor(Color.parseColor(CyberUi.AMBER))
                        true
                    }
                    MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                        ivCanvas.setImageBitmap(currentResult)
                        tvCanvasBadge.text = "AFTER"
                        tvCanvasBadge.setTextColor(Color.parseColor(CyberUi.CYAN))
                        true
                    }
                    else -> false
                }
            }
        }
        tvCanvasBadge = TextView(this).apply {
            text = "SOURCE"
            textSize = 10.5f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.SUBTEXT))
            background = CyberUi.box(this@AiRetouchActivity, "#CC06080F", CyberUi.BORDER, 6)
            setPadding(CyberUi.dp(8), CyberUi.dp(3), CyberUi.dp(8), CyberUi.dp(3))
            layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                gravity = Gravity.TOP or Gravity.END
                topMargin = CyberUi.dp(8)
                marginEnd = CyberUi.dp(8)
            }
        }
        canvasWrap.addView(ivCanvas)
        canvasWrap.addView(tvCanvasBadge)
        root.addView(canvasWrap)

        // 横向历史成片画廊条
        val galScroll = HorizontalScrollView(this).apply {
            isHorizontalScrollBarEnabled = false
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = CyberUi.dp(8)
            }
        }
        galleryStrip = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        galScroll.addView(galleryStrip)
        root.addView(galScroll)

        // ==================== 预设与参数区 ====================
        val ctrlBox = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.SURFACE, CyberUi.BORDER, 14)
            setPadding(CyberUi.dp(12), CyberUi.dp(10), CyberUi.dp(12), CyberUi.dp(12))
        }

        // 分类行
        val catScroll = HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false }
        catStrip = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        catScroll.addView(catStrip)
        ctrlBox.addView(catScroll)

        // 预设行
        val pScroll = HorizontalScrollView(this).apply {
            isHorizontalScrollBarEnabled = false
            setPadding(0, CyberUi.dp(8), 0, CyberUi.dp(8))
        }
        presetStrip = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        pScroll.addView(presetStrip)
        ctrlBox.addView(pScroll)

        etPrompt = EditText(this).apply {
            hint = "PROMPT"
            setHintTextColor(Color.parseColor(CyberUi.MUTED))
            setTextColor(Color.parseColor(CyberUi.TEXT))
            textSize = 12.5f
            minLines = 2
            maxLines = 4
            gravity = Gravity.TOP or Gravity.START
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.BG, CyberUi.BORDER, 10)
            setPadding(CyberUi.dp(10), CyberUi.dp(8), CyberUi.dp(10), CyberUi.dp(8))
        }
        ctrlBox.addView(etPrompt)

        // 分辨率 + 进度状态行
        val metaRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, CyberUi.dp(8), 0, CyberUi.dp(8))
        }
        val rMap = LinkedHashMap<String, LinearLayout>()
        AiRetouchClient.RESOLUTIONS.forEach { res ->
            val c = CyberUi.chip(this, res, null, CyberUi.BG, CyberUi.BORDER, CyberUi.SUBTEXT, true) {
                selectResolution(res)
            }
            rMap[res] = c
            metaRow.addView(c, LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                marginEnd = CyberUi.dp(6)
            })
        }
        resChips = rMap
        tvProgress = TextView(this).apply {
            text = "READY"
            textSize = 11f
            typeface = Typeface.MONOSPACE
            gravity = Gravity.END
            setTextColor(Color.parseColor(CyberUi.CYAN))
        }
        metaRow.addView(tvProgress, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        ctrlBox.addView(metaRow)

        progressBar = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply {
            max = 100
            progress = 0
            visibility = View.GONE
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, CyberUi.dp(4)).apply {
                bottomMargin = CyberUi.dp(8)
            }
        }
        ctrlBox.addView(progressBar)

        // 主生成按钮
        btnGenerate = CyberUi.neonButton(this, "AI 生成", R.drawable.ic_cyber_spark, CyberUi.MAGENTA, CyberUi.VIOLET, CyberUi.TEXT) {
            runRetouch()
        }
        btnGenerateLabel = btnGenerate.getChildAt(1) as TextView
        ctrlBox.addView(btnGenerate)
        root.addView(ctrlBox)

        scroll.addView(root)
        setContentView(scroll)

        selectProvider(selectedProvider, resetDefaults = false)
        selectResolution("1K")
        buildPresetBar()
    }

    private fun buildPresetBar() {
        val cats = listOf("全部") + presets.map { it.category }.distinct()
        catStrip.removeAllViews()
        cats.forEach { cat ->
            val c = makeSmallChip(cat) { showPresets(cat) }
            catStrip.addView(c)
        }
        showPresets("全部")
        presets.firstOrNull()?.let {
            selectedPresetName = it.name
            etPrompt.setText(it.prompt)
        }
    }

    private fun showPresets(cat: String) {
        presetStrip.removeAllViews()
        val list = if (cat == "全部") presets else presets.filter { it.category == cat }
        list.forEach { p ->
            val active = p.name == selectedPresetName
            val chip = CyberUi.chip(
                this,
                p.name,
                null,
                if (active) "#0A2A3D" else CyberUi.BG,
                if (active) CyberUi.CYAN else CyberUi.BORDER,
                if (active) CyberUi.CYAN else CyberUi.TEXT
            ) {
                selectedPresetName = p.name
                etPrompt.setText(p.prompt)
                showPresets(cat)
            }
            presetStrip.addView(chip, LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                marginEnd = CyberUi.dp(6)
            })
        }
    }

    private fun selectProvider(p: AiRetouchClient.Provider, resetDefaults: Boolean) {
        selectedProvider = p
        val isGrs = p == AiRetouchClient.Provider.GRS
        tabGrs.background = CyberUi.box(this, if (isGrs) "#0A2A3D" else CyberUi.BG, if (isGrs) CyberUi.CYAN else CyberUi.BG, 7)
        tabNewApi.background = CyberUi.box(this, if (!isGrs) "#0A2A3D" else CyberUi.BG, if (!isGrs) CyberUi.CYAN else CyberUi.BG, 7)
        grsQuickRow.visibility = if (isGrs) View.VISIBLE else View.GONE
        if (resetDefaults) {
            etBaseUrl.setText(p.defaultUrl)
            etModel.setText(p.defaultModel)
        }
    }

    private fun selectResolution(res: String) {
        selectedRes = res
        resChips.forEach { (k, view) ->
            val active = k == res
            view.background = CyberUi.box(this, if (active) "#0A2A3D" else CyberUi.BG, if (active) CyberUi.CYAN else CyberUi.BORDER, 8)
            val tv = view.getChildAt(0) as TextView
            tv.setTextColor(Color.parseColor(if (active) CyberUi.CYAN else CyberUi.SUBTEXT))
        }
    }

    private fun saveApiConfig() {
        Prefs.setAiProvider(this, selectedProvider)
        Prefs.setAiBaseUrl(this, etBaseUrl.text.toString())
        Prefs.setAiModel(this, etModel.text.toString())
        Prefs.setAiApiKey(this, etApiKey.text.toString())
    }

    private fun loadLatestShot() {
        val latest = PhotoSyncMonitor(applicationContext).queryLatestPhoto() ?: return
        val uri = ContentUris.withAppendedId(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, latest.id)
        loadBitmapFromUri(uri)
    }

    private fun loadBitmapFromUri(uri: Uri) {
        runCatching {
            val opts = BitmapFactory.Options().apply { inSampleSize = 2 }
            val bmp = contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, opts) }
            if (bmp != null) {
                sourceBitmap = bmp
                currentResult = null
                ivCanvas.setImageBitmap(bmp)
                tvCanvasBadge.text = "SOURCE ${bmp.width}x${bmp.height}"
                tvCanvasBadge.setTextColor(Color.parseColor(CyberUi.SUBTEXT))
            }
        }
    }

    private fun refreshGalleryStrip() {
        galleryStrip.removeAllViews()
        historyResults.forEachIndexed { idx, bmp ->
            val iv = ImageView(this).apply {
                setImageBitmap(bmp)
                scaleType = ImageView.ScaleType.CENTER_CROP
                background = CyberUi.box(
                    this@AiRetouchActivity,
                    CyberUi.BG,
                    if (bmp === currentResult) CyberUi.CYAN else CyberUi.BORDER,
                    8,
                    if (bmp === currentResult) 2 else 1
                )
                setPadding(CyberUi.dp(2), CyberUi.dp(2), CyberUi.dp(2), CyberUi.dp(2))
                val s = CyberUi.dp(52)
                layoutParams = LinearLayout.LayoutParams(s, s).apply { marginEnd = CyberUi.dp(6) }
                setOnClickListener {
                    currentResult = bmp
                    ivCanvas.setImageBitmap(bmp)
                    tvCanvasBadge.text = "AFTER #${idx + 1}"
                    tvCanvasBadge.setTextColor(Color.parseColor(CyberUi.CYAN))
                    refreshGalleryStrip()
                }
            }
            galleryStrip.addView(iv)
        }
    }

    private fun runRetouch() {
        if (busy) return
        val src = sourceBitmap ?: run {
            Toast.makeText(this, "请先选图", Toast.LENGTH_SHORT).show()
            return
        }
        saveApiConfig()
        val key = etApiKey.text.toString().trim()
        if (key.isEmpty()) {
            apiDrawer.visibility = View.VISIBLE
            tvApiState.text = "MISSING API KEY"
            return
        }
        val prompt = etPrompt.text.toString().trim()
        if (prompt.isEmpty()) return

        busy = true
        btnGenerateLabel.text = "生成中..."
        progressBar.visibility = View.VISIBLE
        progressBar.progress = 8
        tvProgress.text = "08%"

        worker.execute {
            val res = AiRetouchClient.retouchImage(
                provider = selectedProvider,
                baseUrl = etBaseUrl.text.toString(),
                apiKey = key,
                model = etModel.text.toString(),
                imageSize = selectedRes,
                sourceBitmap = src,
                prompt = prompt
            ) { pct, stage ->
                runOnUiThread {
                    progressBar.progress = pct
                    tvProgress.text = "$stage $pct%"
                }
            }
            runOnUiThread {
                busy = false
                btnGenerateLabel.text = "AI 生成"
                progressBar.visibility = View.GONE
                if (res.ok && res.bitmap != null) {
                    currentResult = res.bitmap
                    historyResults.add(0, res.bitmap)
                    ivCanvas.setImageBitmap(res.bitmap)
                    tvCanvasBadge.text = "AFTER · 长按对比"
                    tvCanvasBadge.setTextColor(Color.parseColor(CyberUi.CYAN))
                    tvProgress.text = res.message
                    tvProgress.setTextColor(Color.parseColor(CyberUi.GREEN))
                    refreshGalleryStrip()
                } else {
                    tvProgress.text = res.message
                    tvProgress.setTextColor(Color.parseColor(CyberUi.RED))
                }
            }
        }
    }

    private fun saveCurrentResult() {
        val bmp = currentResult ?: sourceBitmap ?: return
        val ok = AiRetouchClient.saveBitmapToGallery(this, bmp)
        Toast.makeText(this, if (ok) "已保存至 Pictures/GodoxAI" else "保存失败", Toast.LENGTH_SHORT).show()
    }

    private fun makeSmallChip(label: String, onClick: () -> Unit): LinearLayout =
        CyberUi.chip(this, label, null, CyberUi.SURFACE_ALT, CyberUi.BORDER, CyberUi.SUBTEXT, true, onClick).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                marginEnd = CyberUi.dp(6)
            }
        }

    private fun makeInput(hintText: String, value: String): EditText =
        EditText(this).apply {
            hint = hintText
            setText(value)
            setHintTextColor(Color.parseColor(CyberUi.MUTED))
            setTextColor(Color.WHITE)
            typeface = Typeface.MONOSPACE
            textSize = 12.5f
            isSingleLine = true
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.BG, CyberUi.BORDER, 8)
            setPadding(CyberUi.dp(10), CyberUi.dp(8), CyberUi.dp(10), CyberUi.dp(8))
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = CyberUi.dp(6)
            }
        }
}
