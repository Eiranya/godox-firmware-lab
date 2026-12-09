package io.github.shengmojiaogexing.openflashtrigger

import android.annotation.SuppressLint
import android.app.AlertDialog
import android.content.ContentUris
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Bundle
import android.provider.MediaStore
import android.text.Editable
import android.text.InputType
import android.text.TextWatcher
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import java.io.File
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/**
 * 幻梦 AI 修图工作台 v2.1.0（100% Android 原生 Kotlin · 零 H5 / 零 WebView · 合并自作者自有项目模块）
 * - 左侧固定导航栏（生成 / 画廊 / 记录 / 设置 / 引闪 / 返回）
 * - 主工作区完全沿用幻梦 AI 卡片顺序与交互：
 *   画布舞台（长按原图对比）-> 渲染 + 张数(1~4) -> 提示词 + 分组/预设(完整 yushe.json + 自定义保存/删除)
 *   -> 可折叠图像输入(2x2 四槽参考图) -> 平台与模型 2x2 网格(仅 GRS 云端 / New API)
 */
class AiRetouchActivity : AppCompatActivity() {

    private enum class Tab { IMG2IMG, GALLERY, LOGS, SETTINGS }

    private val worker = Executors.newSingleThreadExecutor()
    private val busy = AtomicBoolean(false)

    private var activeTab = Tab.IMG2IMG
    private var provider = AiRetouchClient.Provider.GRS
    private var selectedModel = "nano-banana-2"
    private var selectedRes = "auto"
    private var selectedRatio = "auto"
    private var batchCount = 1
    private var newApiModels = listOf("nano-banana-2", "gpt-image-1")

    private var presets: List<AiRetouchClient.Preset> = emptyList()
    private var selectedCategory = ""
    private var selectedPresetName = ""

    private var sourceBitmap: Bitmap? = null
    private var resultBitmap: Bitmap? = null
    private val refBitmaps = mutableListOf<Bitmap>()
    private var refExpanded = false

    // 侧边栏 Tab 视图
    private val sidebarTabs = mutableMapOf<Tab, LinearLayout>()
    private val tabContainers = mutableMapOf<Tab, View>()

    // 生成页核心控件
    private lateinit var ivStage: ImageView
    private lateinit var tvStageEmpty: TextView
    private lateinit var tvCompareBadge: TextView
    private lateinit var tvStageInfo: TextView
    private lateinit var progressBar: ProgressBar
    private lateinit var tvRenderLabel: TextView
    private lateinit var btnRender: LinearLayout
    private lateinit var tvCountChip: TextView
    private lateinit var tvCatSelect: TextView
    private lateinit var tvPresetSelect: TextView
    private lateinit var etPrompt: EditText
    private lateinit var tvCharCount: TextView
    private lateinit var etPresetName: EditText
    private lateinit var tvRefToggle: TextView
    private lateinit var refBody: LinearLayout
    private lateinit var refSlotViews: List<FrameLayout>
    private lateinit var tvRefCount: TextView
    private lateinit var tvProviderBadge: TextView
    private lateinit var tvGridProvider: TextView
    private lateinit var tvGridModel: TextView
    private lateinit var tvGridRes: TextView
    private lateinit var tvGridRatio: TextView

    // 画廊页控件
    private lateinit var tvGallerySummary: TextView
    private lateinit var galleryGrid: LinearLayout

    // 记录页控件
    private lateinit var etLogSearch: EditText
    private lateinit var logContainer: LinearLayout

    // 设置页控件
    private lateinit var etGrsUrl: EditText
    private lateinit var etGrsKey: EditText
    private lateinit var tvGrsStatus: TextView
    private lateinit var etNewApiUrl: EditText
    private lateinit var etNewApiKey: EditText
    private lateinit var tvNewApiStatus: TextView

    private val pickPrimaryLauncher =
        registerForActivityResult(ActivityResultContracts.GetContent()) { uri: Uri? ->
            if (uri != null) loadPrimaryFromUri(uri)
        }

    private val pickRefLauncher =
        registerForActivityResult(ActivityResultContracts.GetContent()) { uri: Uri? ->
            if (uri != null) loadRefFromUri(uri)
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        window.statusBarColor = Color.parseColor(CyberUi.BG)
        window.navigationBarColor = Color.parseColor(CyberUi.BG)

        provider = Prefs.getAiProvider(this)
        selectedModel = Prefs.getAiModel(this, provider)
        presets = AiRetouchClient.loadPresets(this)

        buildRootUi()
        switchTab(Tab.IMG2IMG)
        refreshPlatformGrid()
        autoLoadLatestPhoto()
    }

    override fun onDestroy() {
        worker.shutdownNow()
        super.onDestroy()
    }

    private fun buildRootUi() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            setBackgroundColor(Color.parseColor(CyberUi.BG))
        }

        // ==================== 左侧固定侧边栏（56dp，与幻梦 .app-sidebar 一致） ====================
        val sidebar = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setBackgroundColor(Color.parseColor(CyberUi.SURFACE))
            setPadding(CyberUi.dp(5), CyberUi.dp(10), CyberUi.dp(5), CyberUi.dp(10))
        }

        val logo = TextView(this).apply {
            text = "DM"
            textSize = 14f
            typeface = Typeface.MONOSPACE
            gravity = Gravity.CENTER
            setTextColor(Color.parseColor(CyberUi.BG))
            background = CyberUi.gradientBox(this@AiRetouchActivity, CyberUi.CYAN, CyberUi.BLUE, 10)
            layoutParams = LinearLayout.LayoutParams(CyberUi.dp(38), CyberUi.dp(38)).apply {
                bottomMargin = CyberUi.dp(12)
            }
        }
        sidebar.addView(logo)

        val navCol = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
        }
        navCol.addView(makeSidebarTab(Tab.IMG2IMG, R.drawable.ic_cyber_spark, "生成"))
        navCol.addView(makeSidebarTab(Tab.GALLERY, R.drawable.ic_cyber_image, "画廊"))
        navCol.addView(makeSidebarTab(Tab.LOGS, R.drawable.ic_cyber_radar, "记录"))
        navCol.addView(makeSidebarTab(Tab.SETTINGS, R.drawable.ic_cyber_settings, "设置"))
        sidebar.addView(navCol, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))

        sidebar.addView(View(this).apply {
            setBackgroundColor(Color.parseColor(CyberUi.BORDER))
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, CyberUi.dp(1)).apply {
                bottomMargin = CyberUi.dp(8)
            }
        })
        sidebar.addView(makeSidebarAction(R.drawable.ic_cyber_bolt, "引闪", CyberUi.CYAN) {
            startActivity(Intent(this, TriggerManageActivity::class.java))
        })
        sidebar.addView(makeSidebarAction(R.drawable.ic_cyber_back, "返回", CyberUi.SUBTEXT) {
            finish()
        })

        root.addView(sidebar, LinearLayout.LayoutParams(CyberUi.dp(56), ViewGroup.LayoutParams.MATCH_PARENT))
        root.addView(View(this).apply {
            setBackgroundColor(Color.parseColor(CyberUi.BORDER))
            layoutParams = LinearLayout.LayoutParams(CyberUi.dp(1), ViewGroup.LayoutParams.MATCH_PARENT)
        })

        // ==================== 右侧主工作区 ====================
        val mainFrame = FrameLayout(this).apply {
            setBackgroundColor(Color.parseColor(CyberUi.BG))
        }
        val vImg = buildImg2ImgTab()
        val vGal = buildGalleryTab()
        val vLog = buildLogsTab()
        val vSet = buildSettingsTab()
        tabContainers[Tab.IMG2IMG] = vImg
        tabContainers[Tab.GALLERY] = vGal
        tabContainers[Tab.LOGS] = vLog
        tabContainers[Tab.SETTINGS] = vSet
        mainFrame.addView(vImg)
        mainFrame.addView(vGal)
        mainFrame.addView(vLog)
        mainFrame.addView(vSet)

        root.addView(mainFrame, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1f))
        setContentView(root)
    }

    private fun makeSidebarTab(tab: Tab, iconRes: Int, label: String): LinearLayout {
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, CyberUi.dp(48)).apply {
                bottomMargin = CyberUi.dp(4)
            }
            addView(CyberUi.icon(this@AiRetouchActivity, iconRes, 17, CyberUi.SUBTEXT))
            addView(TextView(this@AiRetouchActivity).apply {
                text = label
                textSize = 9.5f
                typeface = Typeface.DEFAULT_BOLD
                setTextColor(Color.parseColor(CyberUi.SUBTEXT))
                setPadding(0, CyberUi.dp(3), 0, 0)
            })
            setOnClickListener { switchTab(tab) }
        }
        sidebarTabs[tab] = box
        return box
    }

    private fun makeSidebarAction(iconRes: Int, label: String, tintHex: String, onClick: () -> Unit): LinearLayout =
        LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, CyberUi.dp(44)).apply {
                topMargin = CyberUi.dp(2)
            }
            addView(CyberUi.icon(this@AiRetouchActivity, iconRes, 16, tintHex))
            addView(TextView(this@AiRetouchActivity).apply {
                text = label
                textSize = 9.5f
                setTextColor(Color.parseColor(tintHex))
                setPadding(0, CyberUi.dp(2), 0, 0)
            })
            setOnClickListener { onClick() }
        }

    private fun switchTab(tab: Tab) {
        activeTab = tab
        tabContainers.forEach { (k, v) -> v.visibility = if (k == tab) View.VISIBLE else View.GONE }
        sidebarTabs.forEach { (k, box) ->
            val on = k == tab
            box.background = if (on) CyberUi.box(this, "#0C2135", CyberUi.CYAN, 9) else null
            val fg = if (on) CyberUi.CYAN else CyberUi.SUBTEXT
            (box.getChildAt(0) as? ImageView)?.setColorFilter(Color.parseColor(fg))
            (box.getChildAt(1) as? TextView)?.setTextColor(Color.parseColor(fg))
        }
        if (tab == Tab.GALLERY) refreshGallery()
        if (tab == Tab.LOGS) refreshLogs()
    }

    // =========================================================================
    // TAB 1: 生成（幻梦 #img2img 卡片顺序与交互）
    // =========================================================================
    @SuppressLint("ClickableViewAccessibility")
    private fun buildImg2ImgTab(): View {
        val scroll = ScrollView(this).apply { isFillViewport = true }
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(CyberUi.dp(10), CyberUi.dp(10), CyberUi.dp(10), CyberUi.dp(22))
        }

        // 1. 画布舞台卡 (.tt-stage-card)
        val stageCard = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.SURFACE, CyberUi.BORDER, 12)
            setPadding(CyberUi.dp(8), CyberUi.dp(8), CyberUi.dp(8), CyberUi.dp(8))
        }
        val stageFrame = FrameLayout(this).apply {
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.BG, CyberUi.BORDER, 10)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, CyberUi.dp(210))
        }
        ivStage = ImageView(this).apply {
            scaleType = ImageView.ScaleType.FIT_CENTER
            layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        }
        tvStageEmpty = TextView(this).apply {
            text = "点击选择主图"
            textSize = 12f
            typeface = Typeface.MONOSPACE
            gravity = Gravity.CENTER
            setTextColor(Color.parseColor(CyberUi.MUTED))
            layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        }
        tvCompareBadge = TextView(this).apply {
            text = "AFTER"
            textSize = 10f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.BG))
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.CYAN, CyberUi.CYAN, 6)
            setPadding(CyberUi.dp(7), CyberUi.dp(2), CyberUi.dp(7), CyberUi.dp(2))
            visibility = View.GONE
            layoutParams = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.TOP or Gravity.END
            ).apply {
                topMargin = CyberUi.dp(8)
                marginEnd = CyberUi.dp(8)
            }
        }
        stageFrame.addView(ivStage)
        stageFrame.addView(tvStageEmpty)
        stageFrame.addView(tvCompareBadge)

        // 短按无图选图；有成图时按住对比原图/成图
        stageFrame.setOnTouchListener { _, ev ->
            val res = resultBitmap
            val src = sourceBitmap
            if (res != null && src != null) {
                when (ev.action) {
                    MotionEvent.ACTION_DOWN -> {
                        ivStage.setImageBitmap(src)
                        tvCompareBadge.text = "BEFORE"
                        tvCompareBadge.background = CyberUi.box(this, CyberUi.AMBER, CyberUi.AMBER, 6)
                        true
                    }
                    MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                        ivStage.setImageBitmap(res)
                        tvCompareBadge.text = "AFTER"
                        tvCompareBadge.background = CyberUi.box(this, CyberUi.CYAN, CyberUi.CYAN, 6)
                        true
                    }
                    else -> false
                }
            } else {
                if (ev.action == MotionEvent.ACTION_UP) {
                    pickPrimaryLauncher.launch("image/*")
                }
                true
            }
        }
        stageCard.addView(stageFrame)

        val stageFooter = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(CyberUi.dp(2), CyberUi.dp(7), CyberUi.dp(2), 0)
        }
        tvStageInfo = TextView(this).apply {
            text = "NO IMAGE"
            textSize = 10.5f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.SUBTEXT))
            isSingleLine = true
        }
        stageFooter.addView(tvStageInfo, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        stageFooter.addView(
            CyberUi.chip(this, "选图", R.drawable.ic_cyber_image, CyberUi.SURFACE_ALT, CyberUi.BORDER, CyberUi.TEXT) {
                pickPrimaryLauncher.launch("image/*")
            }.apply {
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    marginEnd = CyberUi.dp(6)
                }
            }
        )
        stageFooter.addView(
            CyberUi.chip(this, "保存", R.drawable.ic_cyber_save, "#072617", CyberUi.GREEN, CyberUi.GREEN) {
                saveCurrentResult()
            }
        )
        stageCard.addView(stageFooter)

        progressBar = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply {
            max = 100
            progress = 0
            visibility = View.GONE
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, CyberUi.dp(4)).apply {
                topMargin = CyberUi.dp(6)
            }
        }
        stageCard.addView(progressBar)
        col.addView(stageCard)

        // 2. 渲染主按钮 + 张数行 (.tt-render-row)
        val renderRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = CyberUi.dp(10)
            }
        }
        tvRenderLabel = TextView(this).apply {
            text = "渲染"
            textSize = 14f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor(CyberUi.BG))
        }
        btnRender = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            background = CyberUi.gradientBox(this@AiRetouchActivity, CyberUi.CYAN, CyberUi.BLUE, 10)
            setPadding(CyberUi.dp(12), CyberUi.dp(11), CyberUi.dp(12), CyberUi.dp(11))
            addView(CyberUi.icon(this@AiRetouchActivity, R.drawable.ic_cyber_spark, 16, CyberUi.BG).apply {
                (layoutParams as LinearLayout.LayoutParams).marginEnd = CyberUi.dp(6)
            })
            addView(tvRenderLabel)
            setOnClickListener { runRenderBatch() }
        }
        tvCountChip = TextView(this).apply {
            text = "${batchCount}张"
            textSize = 13f
            typeface = Typeface.MONOSPACE
            gravity = Gravity.CENTER
            setTextColor(Color.parseColor(CyberUi.CYAN))
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.SURFACE, CyberUi.CYAN, 10)
            setPadding(CyberUi.dp(12), CyberUi.dp(11), CyberUi.dp(12), CyberUi.dp(11))
            setOnClickListener {
                batchCount = (batchCount % 4) + 1
                text = "${batchCount}张"
            }
        }
        renderRow.addView(btnRender, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
            marginEnd = CyberUi.dp(8)
        })
        renderRow.addView(tvCountChip, LinearLayout.LayoutParams(CyberUi.dp(62), ViewGroup.LayoutParams.WRAP_CONTENT))
        col.addView(renderRow)

        // 3. 提示词与预设卡 (.tt-prompt-card)
        val promptCard = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.SURFACE, CyberUi.BORDER, 12)
            setPadding(CyberUi.dp(10), CyberUi.dp(10), CyberUi.dp(10), CyberUi.dp(10))
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = CyberUi.dp(10)
            }
        }
        val promptHead = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        promptHead.addView(TextView(this).apply {
            text = "提示词"
            textSize = 12.5f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor(CyberUi.TEXT))
        })
        promptHead.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))
        tvCatSelect = makeSelectPill("-分组-") { showCategoryPicker() }
        tvPresetSelect = makeSelectPill("-预设-") { showPresetPicker() }
        promptHead.addView(tvCatSelect, LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            marginEnd = CyberUi.dp(6)
        })
        promptHead.addView(tvPresetSelect)
        promptCard.addView(promptHead)

        etPrompt = EditText(this).apply {
            hint = "输入修图提示词，或从上方选择预设..."
            textSize = 12.5f
            setTextColor(Color.parseColor(CyberUi.TEXT))
            setHintTextColor(Color.parseColor(CyberUi.MUTED))
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.BG, CyberUi.BORDER, 9)
            setPadding(CyberUi.dp(10), CyberUi.dp(8), CyberUi.dp(10), CyberUi.dp(8))
            minLines = 3
            maxLines = 6
            gravity = Gravity.TOP or Gravity.START
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = CyberUi.dp(8)
            }
            addTextChangedListener(object : TextWatcher {
                override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
                override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {
                    tvCharCount.text = "${s?.length ?: 0} / 5000"
                }
                override fun afterTextChanged(s: Editable?) {}
            })
        }
        promptCard.addView(etPrompt)

        val editorFooter = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, CyberUi.dp(6), 0, 0)
        }
        editorFooter.addView(
            CyberUi.iconBtn(this, R.drawable.ic_cyber_camera, CyberUi.CYAN, CyberUi.SURFACE_ALT, CyberUi.BORDER, 30, 15) {
                autoLoadLatestPhoto(forceToast = true)
            }.apply {
                (layoutParams as LinearLayout.LayoutParams).marginEnd = CyberUi.dp(6)
            }
        )
        editorFooter.addView(
            CyberUi.iconBtn(this, R.drawable.ic_cyber_close, CyberUi.SUBTEXT, CyberUi.SURFACE_ALT, CyberUi.BORDER, 30, 14) {
                etPrompt.setText("")
            }
        )
        editorFooter.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))
        tvCharCount = TextView(this).apply {
            text = "0 / 5000"
            textSize = 10f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.MUTED))
        }
        editorFooter.addView(tvCharCount)
        promptCard.addView(editorFooter)

        // 自定义预设保存/删除行
        val presetSaveRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, CyberUi.dp(8), 0, 0)
        }
        etPresetName = EditText(this).apply {
            hint = "预设名称"
            textSize = 11.5f
            isSingleLine = true
            setTextColor(Color.parseColor(CyberUi.TEXT))
            setHintTextColor(Color.parseColor(CyberUi.MUTED))
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.BG, CyberUi.BORDER, 8)
            setPadding(CyberUi.dp(8), CyberUi.dp(6), CyberUi.dp(8), CyberUi.dp(6))
        }
        presetSaveRow.addView(etPresetName, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
            marginEnd = CyberUi.dp(6)
        })
        presetSaveRow.addView(
            CyberUi.chip(this, "保存", null, CyberUi.SURFACE_ALT, CyberUi.CYAN, CyberUi.CYAN) {
                val n = etPresetName.text.toString().trim()
                val p = etPrompt.text.toString().trim()
                if (n.isEmpty() || p.isEmpty()) {
                    Toast.makeText(this, "请填写预设名和提示词", Toast.LENGTH_SHORT).show()
                } else {
                    AiRetouchClient.saveCustomPreset(this, n, p)
                    presets = AiRetouchClient.loadPresets(this)
                    selectedCategory = "自定义"
                    selectedPresetName = n
                    tvCatSelect.text = "自定义"
                    tvPresetSelect.text = n
                    Toast.makeText(this, "已保存预设", Toast.LENGTH_SHORT).show()
                }
            }.apply {
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    marginEnd = CyberUi.dp(5)
                }
            }
        )
        presetSaveRow.addView(
            CyberUi.chip(this, "删除", null, CyberUi.SURFACE_ALT, CyberUi.BORDER, CyberUi.RED) {
                val target = etPresetName.text.toString().trim().ifEmpty { selectedPresetName }
                if (target.isNotEmpty() && AiRetouchClient.deleteCustomPreset(this, target)) {
                    presets = AiRetouchClient.loadPresets(this)
                    selectedPresetName = ""
                    tvPresetSelect.text = "-预设-"
                    Toast.makeText(this, "已删除", Toast.LENGTH_SHORT).show()
                }
            }
        )
        promptCard.addView(presetSaveRow)
        col.addView(promptCard)

        // 4. 图像输入 / 参考图折叠卡 (.tt-image-input-card，2x2 四槽)
        val refCard = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.SURFACE, CyberUi.BORDER, 12)
            setPadding(CyberUi.dp(10), CyberUi.dp(10), CyberUi.dp(10), CyberUi.dp(10))
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = CyberUi.dp(10)
            }
        }
        val refHead = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setOnClickListener {
                refExpanded = !refExpanded
                refBody.visibility = if (refExpanded) View.VISIBLE else View.GONE
                refreshRefSlots()
            }
        }
        refHead.addView(TextView(this).apply {
            text = "图像输入"
            textSize = 12.5f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor(CyberUi.TEXT))
        })
        refHead.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))
        tvRefCount = TextView(this).apply {
            text = "0/4"
            textSize = 11f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.CYAN))
            setPadding(0, 0, CyberUi.dp(8), 0)
        }
        tvRefToggle = TextView(this).apply {
            text = "参考图 · 收起"
            textSize = 11f
            setTextColor(Color.parseColor(CyberUi.SUBTEXT))
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.SURFACE_ALT, CyberUi.BORDER, 7)
            setPadding(CyberUi.dp(8), CyberUi.dp(4), CyberUi.dp(8), CyberUi.dp(4))
        }
        refHead.addView(tvRefCount)
        refHead.addView(tvRefToggle)
        refCard.addView(refHead)

        refBody = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            visibility = View.GONE
            setPadding(0, CyberUi.dp(8), 0, 0)
        }
        val slots = mutableListOf<FrameLayout>()
        for (rowIdx in 0..1) {
            val r = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    if (rowIdx == 1) topMargin = CyberUi.dp(6)
                }
            }
            for (colIdx in 0..1) {
                val slotIdx = rowIdx * 2 + colIdx
                val slot = FrameLayout(this).apply {
                    background = CyberUi.box(this@AiRetouchActivity, CyberUi.BG, CyberUi.BORDER, 8)
                    layoutParams = LinearLayout.LayoutParams(0, CyberUi.dp(84), 1f).apply {
                        if (colIdx == 0) marginEnd = CyberUi.dp(6)
                    }
                    setOnClickListener {
                        if (slotIdx < refBitmaps.size) {
                            refBitmaps.removeAt(slotIdx)
                            refreshRefSlots()
                        } else if (refBitmaps.size < 4) {
                            pickRefLauncher.launch("image/*")
                        }
                    }
                }
                slots.add(slot)
                r.addView(slot)
            }
            refBody.addView(r)
        }
        refSlotViews = slots
        refCard.addView(refBody)
        col.addView(refCard)
        refreshRefSlots()

        // 5. 平台与模型 2x2 网格卡 (.tt-platform-card，仅 GRS / New API)
        val platCard = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.SURFACE, CyberUi.BORDER, 12)
            setPadding(CyberUi.dp(10), CyberUi.dp(10), CyberUi.dp(10), CyberUi.dp(10))
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = CyberUi.dp(10)
            }
        }
        val platHead = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 0, 0, CyberUi.dp(8))
        }
        platHead.addView(TextView(this).apply {
            text = "平台与模型"
            textSize = 12.5f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor(CyberUi.TEXT))
        })
        platHead.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))
        tvProviderBadge = TextView(this).apply {
            textSize = 10.5f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.CYAN))
            setOnClickListener { switchTab(Tab.SETTINGS) }
        }
        platHead.addView(tvProviderBadge)
        platCard.addView(platHead)

        val row1 = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val (cProv, vProv) = makeGridCell("平台 / 渠道") { showProviderPicker() }
        val (cMod, vMod) = makeGridCell("模型") { showModelPicker() }
        tvGridProvider = vProv
        tvGridModel = vMod
        row1.addView(cProv, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = CyberUi.dp(6) })
        row1.addView(cMod, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        platCard.addView(row1)

        val row2 = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            setPadding(0, CyberUi.dp(6), 0, 0)
        }
        val (cRes, vRes) = makeGridCell("画质") { showResPicker() }
        val (cRat, vRat) = makeGridCell("比例") { showRatioPicker() }
        tvGridRes = vRes
        tvGridRatio = vRat
        row2.addView(cRes, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = CyberUi.dp(6) })
        row2.addView(cRat, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        platCard.addView(row2)
        col.addView(platCard)

        scroll.addView(col)
        return scroll
    }

    private fun makeSelectPill(initial: String, onClick: () -> Unit): TextView =
        TextView(this).apply {
            text = initial
            textSize = 11f
            setTextColor(Color.parseColor(CyberUi.CYAN))
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.SURFACE_ALT, CyberUi.BORDER, 7)
            setPadding(CyberUi.dp(8), CyberUi.dp(4), CyberUi.dp(8), CyberUi.dp(4))
            maxWidth = CyberUi.dp(105)
            isSingleLine = true
            setOnClickListener { onClick() }
        }

    private fun makeGridCell(label: String, onClick: () -> Unit): Pair<LinearLayout, TextView> {
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.BG, CyberUi.BORDER, 9)
            setPadding(CyberUi.dp(9), CyberUi.dp(7), CyberUi.dp(9), CyberUi.dp(7))
            setOnClickListener { onClick() }
        }
        box.addView(TextView(this).apply {
            text = label
            textSize = 10f
            setTextColor(Color.parseColor(CyberUi.MUTED))
        })
        val valueTv = TextView(this).apply {
            textSize = 12f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.TEXT))
            isSingleLine = true
            setPadding(0, CyberUi.dp(3), 0, 0)
        }
        box.addView(valueTv)
        return Pair(box, valueTv)
    }

    // =========================================================================
    // TAB 2: 画廊（#gallery）
    // =========================================================================
    private fun buildGalleryTab(): View {
        val scroll = ScrollView(this).apply { isFillViewport = true }
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(CyberUi.dp(10), CyberUi.dp(10), CyberUi.dp(10), CyberUi.dp(20))
        }
        val bar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.SURFACE, CyberUi.BORDER, 10)
            setPadding(CyberUi.dp(10), CyberUi.dp(8), CyberUi.dp(10), CyberUi.dp(8))
        }
        tvGallerySummary = TextView(this).apply {
            text = "GALLERY 0"
            textSize = 12f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.CYAN))
        }
        bar.addView(tvGallerySummary, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        bar.addView(
            CyberUi.chip(this, "清空", null, CyberUi.SURFACE_ALT, CyberUi.BORDER, CyberUi.RED) {
                AiRetouchClient.clearLocalGallery(this)
                refreshGallery()
            }
        )
        col.addView(bar)

        galleryGrid = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(0, CyberUi.dp(10), 0, 0)
        }
        col.addView(galleryGrid)
        scroll.addView(col)
        return scroll
    }

    private fun refreshGallery() {
        galleryGrid.removeAllViews()
        val files = AiRetouchClient.listLocalGallery(this)
        tvGallerySummary.text = "GALLERY · ${files.size}"
        if (files.isEmpty()) {
            galleryGrid.addView(TextView(this).apply {
                text = "NO OUTPUTS"
                textSize = 12f
                typeface = Typeface.MONOSPACE
                gravity = Gravity.CENTER
                setTextColor(Color.parseColor(CyberUi.MUTED))
                setPadding(0, CyberUi.dp(40), 0, 0)
            })
            return
        }
        var row: LinearLayout? = null
        files.forEachIndexed { idx, file ->
            if (idx % 2 == 0) {
                row = LinearLayout(this).apply {
                    orientation = LinearLayout.HORIZONTAL
                    layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        bottomMargin = CyberUi.dp(8)
                    }
                }
                galleryGrid.addView(row)
            }
            val card = buildGalleryItemCard(file)
            row?.addView(card, LinearLayout.LayoutParams(0, CyberUi.dp(170), 1f).apply {
                if (idx % 2 == 0) marginEnd = CyberUi.dp(8)
            })
        }
        if (files.size % 2 == 1) {
            row?.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))
        }
    }

    private fun buildGalleryItemCard(file: File): FrameLayout {
        val card = FrameLayout(this).apply {
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.SURFACE, CyberUi.BORDER, 10)
            setPadding(CyberUi.dp(3), CyberUi.dp(3), CyberUi.dp(3), CyberUi.dp(3))
        }
        val iv = ImageView(this).apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        }
        val opts = BitmapFactory.Options().apply { inSampleSize = 2 }
        runCatching { BitmapFactory.decodeFile(file.absolutePath, opts) }.getOrNull()?.let { iv.setImageBitmap(it) }
        card.addView(iv)
        card.setOnClickListener {
            val full = BitmapFactory.decodeFile(file.absolutePath) ?: return@setOnClickListener
            resultBitmap = full
            ivStage.setImageBitmap(full)
            tvStageEmpty.visibility = View.GONE
            tvCompareBadge.visibility = if (sourceBitmap != null) View.VISIBLE else View.GONE
            tvStageInfo.text = "${full.width}x${full.height} · GALLERY"
            switchTab(Tab.IMG2IMG)
        }
        return card
    }

    // =========================================================================
    // TAB 3: 记录（#logs）
    // =========================================================================
    private fun buildLogsTab(): View {
        val scroll = ScrollView(this).apply { isFillViewport = true }
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(CyberUi.dp(10), CyberUi.dp(10), CyberUi.dp(10), CyberUi.dp(20))
        }
        val bar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        etLogSearch = EditText(this).apply {
            hint = "搜索模型 / 提示词..."
            textSize = 12f
            isSingleLine = true
            setTextColor(Color.parseColor(CyberUi.TEXT))
            setHintTextColor(Color.parseColor(CyberUi.MUTED))
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.SURFACE, CyberUi.BORDER, 9)
            setPadding(CyberUi.dp(10), CyberUi.dp(7), CyberUi.dp(10), CyberUi.dp(7))
            addTextChangedListener(object : TextWatcher {
                override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
                override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) { refreshLogs() }
                override fun afterTextChanged(s: Editable?) {}
            })
        }
        bar.addView(etLogSearch, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = CyberUi.dp(6) })
        bar.addView(CyberUi.chip(this, "清空", null, CyberUi.SURFACE_ALT, CyberUi.BORDER, CyberUi.RED) {
            AiRetouchClient.clearLogs(this)
            refreshLogs()
        })
        col.addView(bar)

        logContainer = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(0, CyberUi.dp(10), 0, 0)
        }
        col.addView(logContainer)
        scroll.addView(col)
        return scroll
    }

    private fun refreshLogs() {
        logContainer.removeAllViews()
        val q = etLogSearch.text.toString().trim().lowercase()
        val logs = AiRetouchClient.loadLogs(this).filter {
            q.isEmpty() || it.prompt.lowercase().contains(q) || it.model.lowercase().contains(q) || it.status.lowercase().contains(q)
        }
        if (logs.isEmpty()) {
            logContainer.addView(TextView(this).apply {
                text = "NO RECORDS"
                textSize = 12f
                typeface = Typeface.MONOSPACE
                gravity = Gravity.CENTER
                setTextColor(Color.parseColor(CyberUi.MUTED))
                setPadding(0, CyberUi.dp(40), 0, 0)
            })
            return
        }
        logs.forEach { item ->
            val card = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                background = CyberUi.box(this@AiRetouchActivity, CyberUi.SURFACE, CyberUi.BORDER, 10)
                setPadding(CyberUi.dp(10), CyberUi.dp(8), CyberUi.dp(10), CyberUi.dp(8))
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    bottomMargin = CyberUi.dp(8)
                }
                setOnClickListener {
                    etPrompt.setText(item.prompt)
                    switchTab(Tab.IMG2IMG)
                }
            }
            val top = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
            top.addView(TextView(this).apply {
                text = "${item.time} · ${item.provider}/${item.model}"
                textSize = 10.5f
                typeface = Typeface.MONOSPACE
                setTextColor(Color.parseColor(CyberUi.CYAN))
            }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
            top.addView(TextView(this).apply {
                text = if (item.ok) "OK" else "ERR"
                textSize = 10f
                typeface = Typeface.MONOSPACE
                setTextColor(Color.parseColor(if (item.ok) CyberUi.GREEN else CyberUi.RED))
            })
            card.addView(top)
            card.addView(TextView(this).apply {
                text = item.prompt.take(120)
                textSize = 11.5f
                setTextColor(Color.parseColor(CyberUi.TEXT))
                setPadding(0, CyberUi.dp(4), 0, 0)
            })
            card.addView(TextView(this).apply {
                text = item.status
                textSize = 10f
                typeface = Typeface.MONOSPACE
                setTextColor(Color.parseColor(CyberUi.SUBTEXT))
                setPadding(0, CyberUi.dp(3), 0, 0)
            })
            logContainer.addView(card)
        }
    }

    // =========================================================================
    // TAB 4: 设置（#settings — 仅 GRS 云端 + New API）
    // =========================================================================
    private fun buildSettingsTab(): View {
        val scroll = ScrollView(this).apply { isFillViewport = true }
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(CyberUi.dp(10), CyberUi.dp(10), CyberUi.dp(10), CyberUi.dp(24))
        }

        // GRS 卡片
        val grsCard = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.SURFACE, CyberUi.CYAN, 12)
            setPadding(CyberUi.dp(12), CyberUi.dp(12), CyberUi.dp(12), CyberUi.dp(12))
        }
        val grsHead = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        grsHead.addView(TextView(this).apply {
            text = "GRS 云端"
            textSize = 14f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor(CyberUi.CYAN))
        }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        grsHead.addView(CyberUi.chip(this, "国内", null, CyberUi.SURFACE_ALT, CyberUi.BORDER, CyberUi.TEXT) {
            etGrsUrl.setText("https://grsai.dakka.com.cn")
        }.apply { layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginEnd = CyberUi.dp(6) } })
        grsHead.addView(CyberUi.chip(this, "海外", null, CyberUi.SURFACE_ALT, CyberUi.BORDER, CyberUi.TEXT) {
            etGrsUrl.setText("https://grsaiapi.com")
        })
        grsCard.addView(grsHead)

        etGrsUrl = makeSettingsInput("Base URL", Prefs.getAiBaseUrl(this, AiRetouchClient.Provider.GRS), false)
        etGrsKey = makeSettingsInput("GRS API Key", Prefs.getAiApiKey(this, AiRetouchClient.Provider.GRS), true)
        grsCard.addView(etGrsUrl)
        grsCard.addView(etGrsKey)

        val grsAct = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, CyberUi.dp(8), 0, 0)
        }
        tvGrsStatus = TextView(this).apply {
            text = "READY"
            textSize = 10.5f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.SUBTEXT))
        }
        grsAct.addView(tvGrsStatus, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        grsAct.addView(CyberUi.chip(this, "查积分", null, "#0C2135", CyberUi.CYAN, CyberUi.CYAN) {
            saveSettings()
            tvGrsStatus.text = "CHECKING..."
            worker.execute {
                val (ok, msg) = AiRetouchClient.testConnection(
                    AiRetouchClient.Provider.GRS,
                    etGrsUrl.text.toString(),
                    etGrsKey.text.toString()
                )
                runOnUiThread {
                    tvGrsStatus.text = msg
                    tvGrsStatus.setTextColor(Color.parseColor(if (ok) CyberUi.GREEN else CyberUi.RED))
                }
            }
        })
        grsCard.addView(grsAct)
        col.addView(grsCard)

        // New API 卡片
        val newCard = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.SURFACE, CyberUi.MAGENTA, 12)
            setPadding(CyberUi.dp(12), CyberUi.dp(12), CyberUi.dp(12), CyberUi.dp(12))
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = CyberUi.dp(12)
            }
        }
        newCard.addView(TextView(this).apply {
            text = "New API"
            textSize = 14f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor(CyberUi.MAGENTA))
        })
        etNewApiUrl = makeSettingsInput("Base URL", Prefs.getAiBaseUrl(this, AiRetouchClient.Provider.NEWAPI), false)
        etNewApiKey = makeSettingsInput("New API Key", Prefs.getAiApiKey(this, AiRetouchClient.Provider.NEWAPI), true)
        newCard.addView(etNewApiUrl)
        newCard.addView(etNewApiKey)

        val newAct = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, CyberUi.dp(8), 0, 0)
        }
        tvNewApiStatus = TextView(this).apply {
            text = "READY"
            textSize = 10.5f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.SUBTEXT))
        }
        newAct.addView(tvNewApiStatus, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        newAct.addView(CyberUi.chip(this, "拉取模型", null, "#240C1E", CyberUi.MAGENTA, CyberUi.MAGENTA) {
            saveSettings()
            tvNewApiStatus.text = "FETCHING..."
            worker.execute {
                val list = AiRetouchClient.fetchNewApiModels(etNewApiUrl.text.toString(), etNewApiKey.text.toString())
                runOnUiThread {
                    if (list.isNotEmpty()) {
                        newApiModels = list
                        tvNewApiStatus.text = "MODELS: ${list.size}"
                        tvNewApiStatus.setTextColor(Color.parseColor(CyberUi.GREEN))
                    } else {
                        tvNewApiStatus.text = "FETCH FAILED"
                        tvNewApiStatus.setTextColor(Color.parseColor(CyberUi.RED))
                    }
                }
            }
        })
        newCard.addView(newAct)
        col.addView(newCard)

        col.addView(
            CyberUi.neonButton(this, "保存全部设置", R.drawable.ic_cyber_check, CyberUi.CYAN, CyberUi.BLUE, CyberUi.BG) {
                saveSettings()
                refreshPlatformGrid()
                Toast.makeText(this, "已保存", Toast.LENGTH_SHORT).show()
            }.apply {
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = CyberUi.dp(14)
                }
            }
        )

        scroll.addView(col)
        return scroll
    }

    private fun makeSettingsInput(hintText: String, initial: String, secret: Boolean): EditText =
        EditText(this).apply {
            hint = hintText
            setText(initial)
            textSize = 12f
            isSingleLine = true
            typeface = Typeface.MONOSPACE
            inputType = if (secret) {
                InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            } else {
                InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            }
            setTextColor(Color.parseColor(CyberUi.TEXT))
            setHintTextColor(Color.parseColor(CyberUi.MUTED))
            background = CyberUi.box(this@AiRetouchActivity, CyberUi.BG, CyberUi.BORDER, 8)
            setPadding(CyberUi.dp(10), CyberUi.dp(8), CyberUi.dp(10), CyberUi.dp(8))
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = CyberUi.dp(8)
            }
        }

    private fun saveSettings() {
        Prefs.setAiProvider(this, provider)
        Prefs.setAiModel(this, provider, selectedModel)
        Prefs.setAiBaseUrl(this, AiRetouchClient.Provider.GRS, etGrsUrl.text.toString().trim())
        Prefs.setAiApiKey(this, AiRetouchClient.Provider.GRS, etGrsKey.text.toString().trim())
        Prefs.setAiBaseUrl(this, AiRetouchClient.Provider.NEWAPI, etNewApiUrl.text.toString().trim())
        Prefs.setAiApiKey(this, AiRetouchClient.Provider.NEWAPI, etNewApiKey.text.toString().trim())
    }

    // =========================================================================
    // 选择器与业务交互
    // =========================================================================
    private fun showCategoryPicker() {
        val cats = listOf("全部") + presets.map { it.category }.distinct()
        AlertDialog.Builder(this)
            .setTitle("预设分组")
            .setItems(cats.toTypedArray()) { _, idx ->
                selectedCategory = if (idx == 0) "" else cats[idx]
                tvCatSelect.text = cats[idx]
                tvPresetSelect.text = "-预设-"
            }
            .show()
    }

    private fun showPresetPicker() {
        val filtered = if (selectedCategory.isEmpty()) presets else presets.filter { it.category == selectedCategory }
        if (filtered.isEmpty()) return
        val names = filtered.map { it.name }.toTypedArray()
        AlertDialog.Builder(this)
            .setTitle("选择预设")
            .setItems(names) { _, idx ->
                val p = filtered[idx]
                selectedPresetName = p.name
                tvPresetSelect.text = p.name
                etPrompt.setText(p.prompt)
                if (p.custom) etPresetName.setText(p.name)
            }
            .show()
    }

    private fun showProviderPicker() {
        val items = arrayOf("GRS 云端", "New API")
        AlertDialog.Builder(this)
            .setTitle("平台 / 渠道")
            .setItems(items) { _, idx ->
                provider = if (idx == 0) AiRetouchClient.Provider.GRS else AiRetouchClient.Provider.NEWAPI
                Prefs.setAiProvider(this, provider)
                selectedModel = Prefs.getAiModel(this, provider)
                refreshPlatformGrid()
            }
            .show()
    }

    private fun showModelPicker() {
        val models = if (provider == AiRetouchClient.Provider.GRS) AiRetouchClient.GRS_MODELS else newApiModels
        AlertDialog.Builder(this)
            .setTitle("选择模型")
            .setItems(models.toTypedArray()) { _, idx ->
                selectedModel = models[idx]
                Prefs.setAiModel(this, provider, selectedModel)
                refreshPlatformGrid()
            }
            .show()
    }

    private fun showResPicker() {
        val items = AiRetouchClient.RESOLUTIONS
        AlertDialog.Builder(this)
            .setTitle("画质")
            .setItems(items.toTypedArray()) { _, idx ->
                selectedRes = items[idx]
                refreshPlatformGrid()
            }
            .show()
    }

    private fun showRatioPicker() {
        val items = AiRetouchClient.ASPECT_RATIOS
        AlertDialog.Builder(this)
            .setTitle("比例")
            .setItems(items.toTypedArray()) { _, idx ->
                selectedRatio = items[idx]
                refreshPlatformGrid()
            }
            .show()
    }

    private fun refreshPlatformGrid() {
        tvProviderBadge.text = provider.title
        tvGridProvider.text = provider.title
        tvGridModel.text = selectedModel
        tvGridRes.text = if (selectedRes == "auto") "自适应" else selectedRes
        tvGridRatio.text = if (selectedRatio == "auto") "自适应" else selectedRatio
    }

    private fun refreshRefSlots() {
        tvRefCount.text = "${refBitmaps.size}/4"
        tvRefToggle.text = if (refExpanded) "参考图 · 展开" else "参考图 · 收起"
        refSlotViews.forEachIndexed { idx, slot ->
            slot.removeAllViews()
            if (idx < refBitmaps.size) {
                slot.addView(ImageView(this).apply {
                    scaleType = ImageView.ScaleType.CENTER_CROP
                    setImageBitmap(refBitmaps[idx])
                    layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
                })
                slot.addView(TextView(this).apply {
                    text = "×"
                    textSize = 12f
                    gravity = Gravity.CENTER
                    setTextColor(Color.WHITE)
                    background = CyberUi.box(this@AiRetouchActivity, "#AA06080F", CyberUi.RED, 10)
                    layoutParams = FrameLayout.LayoutParams(CyberUi.dp(20), CyberUi.dp(20), Gravity.TOP or Gravity.END).apply {
                        topMargin = CyberUi.dp(4)
                        marginEnd = CyberUi.dp(4)
                    }
                })
            } else {
                slot.addView(TextView(this).apply {
                    text = "+"
                    textSize = 20f
                    gravity = Gravity.CENTER
                    setTextColor(Color.parseColor(CyberUi.MUTED))
                    layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
                })
            }
        }
    }

    private fun autoLoadLatestPhoto(forceToast: Boolean = false) {
        worker.execute {
            val latest = PhotoSyncMonitor(applicationContext).queryLatestPhoto()
            val bmp = latest?.let { item ->
                val uri = ContentUris.withAppendedId(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, item.id)
                runCatching {
                    contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it) }
                }.getOrNull()
            }
            runOnUiThread {
                if (bmp != null) {
                    setPrimaryBitmap(bmp, "LATEST ${bmp.width}x${bmp.height}")
                } else if (forceToast) {
                    Toast.makeText(this, "未读取到最新照片", Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    private fun loadPrimaryFromUri(uri: Uri) {
        worker.execute {
            val bmp = runCatching { contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it) } }.getOrNull()
            runOnUiThread {
                if (bmp != null) setPrimaryBitmap(bmp, "${bmp.width}x${bmp.height}")
            }
        }
    }

    private fun loadRefFromUri(uri: Uri) {
        worker.execute {
            val bmp = runCatching { contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it) } }.getOrNull()
            runOnUiThread {
                if (bmp != null && refBitmaps.size < 4) {
                    refBitmaps.add(bmp)
                    refreshRefSlots()
                }
            }
        }
    }

    private fun setPrimaryBitmap(bmp: Bitmap, info: String) {
        sourceBitmap = bmp
        resultBitmap = null
        ivStage.setImageBitmap(bmp)
        tvStageEmpty.visibility = View.GONE
        tvCompareBadge.visibility = View.GONE
        tvStageInfo.text = info
    }

    private fun runRenderBatch() {
        if (busy.get()) return
        val src = sourceBitmap
        if (src == null) {
            Toast.makeText(this, "请先选择主图", Toast.LENGTH_SHORT).show()
            return
        }
        val prompt = etPrompt.text.toString().trim()
        if (prompt.isEmpty()) {
            Toast.makeText(this, "请输入提示词或选预设", Toast.LENGTH_SHORT).show()
            return
        }
        val apiKey = Prefs.getAiApiKey(this, provider)
        if (apiKey.isBlank()) {
            Toast.makeText(this, "请先在设置页填写 API Key", Toast.LENGTH_SHORT).show()
            switchTab(Tab.SETTINGS)
            return
        }
        val baseUrl = Prefs.getAiBaseUrl(this, provider)
        val count = batchCount
        val refsCopy = refBitmaps.toList()

        busy.set(true)
        progressBar.visibility = View.VISIBLE
        progressBar.progress = 5
        tvRenderLabel.text = "渲染中..."

        worker.execute {
            try {
                for (i in 1..count) {
                    val res = AiRetouchClient.retouchImage(
                        provider = provider,
                        baseUrl = baseUrl,
                        apiKey = apiKey,
                        model = selectedModel,
                        imageSize = selectedRes,
                        aspectRatio = selectedRatio,
                        sourceBitmap = src,
                        extraRefBitmaps = refsCopy,
                        prompt = prompt
                    ) { pct, stage ->
                        runOnUiThread {
                            progressBar.progress = pct
                            tvRenderLabel.text = if (count > 1) "[$i/$count] $stage $pct%" else "$stage $pct%"
                        }
                    }
                    AiRetouchClient.appendLog(this, provider.title, selectedModel, res.ok, res.message, prompt)
                    if (res.ok && res.bitmap != null) {
                        AiRetouchClient.saveToLocalGallery(this, res.bitmap)
                        runOnUiThread {
                            resultBitmap = res.bitmap
                            ivStage.setImageBitmap(res.bitmap)
                            tvStageEmpty.visibility = View.GONE
                            tvCompareBadge.visibility = View.VISIBLE
                            tvCompareBadge.text = "AFTER"
                            tvCompareBadge.background = CyberUi.box(this, CyberUi.CYAN, CyberUi.CYAN, 6)
                            tvStageInfo.text = "DONE ${res.bitmap.width}x${res.bitmap.height} · 长按对比"
                        }
                    } else {
                        runOnUiThread {
                            tvStageInfo.text = res.message
                            Toast.makeText(this, res.message, Toast.LENGTH_LONG).show()
                        }
                        break
                    }
                }
            } finally {
                busy.set(false)
                runOnUiThread {
                    progressBar.visibility = View.GONE
                    tvRenderLabel.text = "渲染"
                }
            }
        }
    }

    private fun saveCurrentResult() {
        val bmp = resultBitmap ?: sourceBitmap
        if (bmp == null) {
            Toast.makeText(this, "暂无图片可保存", Toast.LENGTH_SHORT).show()
            return
        }
        worker.execute {
            val ok = AiRetouchClient.saveBitmapToGallery(this, bmp)
            runOnUiThread {
                Toast.makeText(this, if (ok) "已保存到 Pictures/OpenFlashAI" else "保存失败", Toast.LENGTH_SHORT).show()
            }
        }
    }
}
