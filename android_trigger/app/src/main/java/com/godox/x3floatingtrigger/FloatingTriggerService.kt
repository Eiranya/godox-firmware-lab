package com.godox.x3floatingtrigger

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.IBinder
import android.util.TypedValue
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.core.app.NotificationCompat
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/**
 * 悬浮窗引闪服务 v1.1.0：
 * - 支持一键折叠为极简悬浮球（⚡）不挡取景，点击即展开
 * - 内置「✨ 自动测延迟」一键阶梯扫描（20ms..285ms），读取刚拍照片三区亮度自动锁定最优 Δt
 * - 内置「自动纠偏」实时监测：每次拍完自动检测卷帘偏移（顶部亮+ms / 底部亮-ms）并自动微调 Δt
 */
class FloatingTriggerService : Service() {

    companion object {
        private const val CH_ID = "godox_floating_trigger"
        private const val NOTIF_ID = 10086
    }

    private lateinit var wm: WindowManager
    private lateinit var photoMonitor: PhotoSyncMonitor
    private var rootView: View? = null
    private var crosshairView: View? = null
    private lateinit var panelParams: WindowManager.LayoutParams

    private val scheduler = Executors.newSingleThreadScheduledExecutor()
    private val worker = Executors.newSingleThreadExecutor()
    private val sweeping = AtomicBoolean(false)
    @Volatile
    private var cachedBaseline: SyncAnalyzer.ZoneMetrics? = null

    private var delayMs: Int = 65
    private var groupAPwr: Int = 50
    private var modelingOn: Boolean = false
    private var autoMonitorOn: Boolean = true
    private var expandedSettings: Boolean = false
    private var minimized: Boolean = false

    private lateinit var fullCard: LinearLayout
    private lateinit var miniOrb: TextView
    private lateinit var tvStatus: TextView
    private lateinit var tvDelay: TextView
    private lateinit var tvAutoChip: TextView
    private lateinit var tvDiag: TextView
    private lateinit var tvPower: TextView
    private lateinit var btnSweep: TextView
    private lateinit var extraPanel: LinearLayout

    private val statusListener: (String, Boolean) -> Unit = { msg, ok ->
        rootView?.post {
            tvStatus.text = if (ok) "● $msg" else "○ $msg"
            tvStatus.setTextColor(Color.parseColor(if (ok) "#4ADE80" else "#FBBF24"))
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        wm = getSystemService(WINDOW_SERVICE) as WindowManager
        photoMonitor = PhotoSyncMonitor(applicationContext)
        delayMs = Prefs.getDelayMs(this)
        groupAPwr = Prefs.getGroupAPower(this)
        autoMonitorOn = Prefs.isAutoMonitorEnabled(this)

        runCatching {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                startForeground(NOTIF_ID, buildNotification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
            } else {
                startForeground(NOTIF_ID, buildNotification())
            }
        }
        createFloatingPanel()
        TriggerHub.addListener(statusListener)
    }

    override fun onDestroy() {
        sweeping.set(false)
        TriggerHub.removeListener(statusListener)
        removeCrosshair()
        rootView?.let { runCatching { wm.removeView(it) } }
        rootView = null
        scheduler.shutdownNow()
        worker.shutdownNow()
        super.onDestroy()
    }

    private fun buildNotification(): Notification {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val ch = NotificationChannel(CH_ID, "神牛悬浮引闪器", NotificationManager.IMPORTANCE_LOW)
            (getSystemService(NOTIFICATION_SERVICE) as NotificationManager).createNotificationChannel(ch)
        }
        return NotificationCompat.Builder(this, CH_ID)
            .setSmallIcon(android.R.drawable.ic_menu_camera)
            .setContentTitle("神牛 X3/X3Pro 悬浮引闪运行中")
            .setContentText("专业模式建议 1/15s~1/30s · 支持自动监测与校准闪光延迟")
            .setOngoing(true)
            .build()
    }

    private fun dp(v: Int): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v.toFloat(), resources.displayMetrics).toInt()

    private fun makeBg(colorHex: String, radiusDp: Int = 14, strokeHex: String? = null): GradientDrawable =
        GradientDrawable().apply {
            setColor(Color.parseColor(colorHex))
            if (strokeHex != null) setStroke(dp(1), Color.parseColor(strokeHex))
            cornerRadius = dp(radiusDp).toFloat()
        }

    private fun createFloatingPanel() {
        val overlayType = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        } else {
            @Suppress("DEPRECATION")
            WindowManager.LayoutParams.TYPE_PHONE
        }

        panelParams = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            overlayType,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = dp(12)
            y = dp(110)
        }

        val wrapper = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }

        // 1) 极简悬浮球（最小化态）
        miniOrb = TextView(this).apply {
            text = "⚡"
            textSize = 20f
            gravity = Gravity.CENTER
            setTextColor(Color.parseColor("#0B0D12"))
            background = makeBg("#E6F59E0B", 24, "#FDE68A")
            width = dp(48)
            height = dp(48)
            visibility = View.GONE
            setOnClickListener { setMinimized(false) }
        }
        enableDrag(miniOrb, panelParams, wrapper, allowClick = true)
        wrapper.addView(miniOrb)

        // 2) 完整悬浮卡片
        fullCard = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = makeBg("#E610141D", 16, "#33F59E0B")
            setPadding(dp(10), dp(8), dp(10), dp(10))
        }

        // 顶栏：拖拽区 + 状态 + 最小化 + 设置 + 关闭
        val header = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        tvStatus = TextView(this).apply {
            text = "○ ${TriggerHub.lastStatus}"
            textSize = 11f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#FBBF24"))
            maxWidth = dp(148)
            isSingleLine = true
        }
        header.addView(tvStatus, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))
        header.addView(makeMiniBtn("—") { setMinimized(true) })
        header.addView(makeMiniBtn("⚙") {
            expandedSettings = !expandedSettings
            extraPanel.visibility = if (expandedSettings) View.VISIBLE else View.GONE
        })
        header.addView(makeMiniBtn("✕") { stopSelf() })
        enableDrag(header, panelParams, wrapper)
        fullCard.addView(header)

        // 主操作栏：⚡ 闪光快门 + TEST + ✨ 测延迟
        val mainRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, dp(7), 0, dp(6))
        }
        val btnShutter = TextView(this).apply {
            text = "⚡ 闪光快门"
            textSize = 13.5f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setTextColor(Color.parseColor("#0B0D12"))
            background = makeBg("#F59E0B", 11)
            setPadding(dp(13), dp(9), dp(13), dp(9))
            setOnClickListener { triggerSyncedShot() }
        }
        val btnTest = TextView(this).apply {
            text = "TEST"
            textSize = 11.5f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setTextColor(Color.WHITE)
            background = makeBg("#1E293B", 10, "#334155")
            setPadding(dp(9), dp(9), dp(9), dp(9))
            setOnClickListener {
                val ok = TriggerHub.fire(1)
                setDiag(if (ok) "⚡ TEST 发送成功" else "❌ TEST 失败：请先连 X3/X3Pro", if (ok) "#4ADE80" else "#F87171")
            }
        }
        btnSweep = TextView(this).apply {
            text = "✨测延迟"
            textSize = 11.5f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setTextColor(Color.parseColor("#BAE6FD"))
            background = makeBg("#0F2942", 10, "#38BDF8")
            setPadding(dp(9), dp(9), dp(9), dp(9))
            setOnClickListener { toggleAutoSweep() }
        }
        mainRow.addView(btnShutter, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { marginEnd = dp(5) })
        mainRow.addView(btnTest, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { marginEnd = dp(5) })
        mainRow.addView(btnSweep)
        fullCard.addView(mainRow)

        // 延迟微调 + 自动纠偏芯片
        val delayRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        tvDelay = TextView(this).apply {
            text = "Δt ${delayMs}ms"
            textSize = 11.5f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#F8FAFC"))
            setPadding(dp(4), 0, dp(4), 0)
        }
        tvAutoChip = TextView(this).apply {
            textSize = 10.5f
            typeface = Typeface.DEFAULT_BOLD
            setPadding(dp(7), dp(4), dp(7), dp(4))
            setOnClickListener {
                autoMonitorOn = !autoMonitorOn
                Prefs.setAutoMonitorEnabled(this@FloatingTriggerService, autoMonitorOn)
                refreshAutoChip()
                setDiag(if (autoMonitorOn) "🟢 已开启拍后自动监测纠偏" else "已关闭自动纠偏", "#93C5FD")
            }
        }
        refreshAutoChip()
        delayRow.addView(makeMiniBtn("-50") { adjustDelay(-50) })
        delayRow.addView(makeMiniBtn("-10") { adjustDelay(-10) })
        delayRow.addView(tvDelay)
        delayRow.addView(makeMiniBtn("+10") { adjustDelay(10) })
        delayRow.addView(makeMiniBtn("+50") { adjustDelay(50) })
        delayRow.addView(tvAutoChip)
        fullCard.addView(delayRow)

        // 实时诊断/测光反馈条
        tvDiag = TextView(this).apply {
            text = "就绪 · 点 ⚙ 标定快门 · 点 ✨测延迟 自动校准"
            textSize = 10.5f
            setTextColor(Color.parseColor("#93C5FD"))
            setPadding(dp(2), dp(5), dp(2), 0)
            maxWidth = dp(245)
            isSingleLine = true
        }
        fullCard.addView(tvDiag)

        // 折叠设置区
        extraPanel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            visibility = View.GONE
            setPadding(0, dp(7), 0, 0)
        }
        val btnCalib = TextView(this).apply {
            text = "🎯 标定原厂相机快门位置"
            textSize = 12f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setTextColor(Color.WHITE)
            background = makeBg("#1E3A8A", 9, "#3B82F6")
            setPadding(dp(10), dp(7), dp(10), dp(7))
            setOnClickListener { showCrosshairCalibrator() }
        }
        extraPanel.addView(btnCalib)

        val pwrRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, dp(6), 0, 0)
        }
        tvPower = TextView(this).apply {
            text = "A组:${formatPower(groupAPwr)}"
            textSize = 11.5f
            setTextColor(Color.parseColor("#E2E8F0"))
            setPadding(dp(5), 0, dp(5), 0)
        }
        pwrRow.addView(makeMiniBtn("A-") { adjustGroupAPower(-10) })
        pwrRow.addView(tvPower)
        pwrRow.addView(makeMiniBtn("A+") { adjustGroupAPower(10) })
        pwrRow.addView(makeMiniBtn("造型灯") {
            modelingOn = !modelingOn
            TriggerHub.setModelingLamp(modelingOn)
            setDiag(if (modelingOn) "💡 造型灯 ON" else "造型灯 OFF", "#FBBF24")
        })
        extraPanel.addView(pwrRow)

        extraPanel.addView(TextView(this).apply {
            text = "专业模式建议：快门 1/15~1/30s · MF 对焦 · ISO 50~100"
            textSize = 10f
            setTextColor(Color.parseColor("#94A3B8"))
            setPadding(0, dp(5), 0, 0)
        })
        fullCard.addView(extraPanel)

        wrapper.addView(fullCard)
        rootView = wrapper
        wm.addView(wrapper, panelParams)
    }

    private fun setMinimized(min: Boolean) {
        minimized = min
        fullCard.visibility = if (min) View.GONE else View.VISIBLE
        miniOrb.visibility = if (min) View.VISIBLE else View.GONE
    }

    private fun refreshAutoChip() {
        tvAutoChip.text = if (autoMonitorOn) "自动:开" else "自动:关"
        tvAutoChip.setTextColor(Color.parseColor(if (autoMonitorOn) "#4ADE80" else "#94A3B8"))
        tvAutoChip.background = makeBg(if (autoMonitorOn) "#14532D" else "#1E293B", 6, if (autoMonitorOn) "#22C55E" else "#334155")
    }

    private fun makeMiniBtn(label: String, onClick: () -> Unit): TextView =
        TextView(this).apply {
            text = label
            textSize = 11f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#E2E8F0"))
            gravity = Gravity.CENTER
            background = makeBg("#1F2735", 6, "#334155")
            setPadding(dp(7), dp(4), dp(7), dp(4))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { marginEnd = dp(3) }
            setOnClickListener { onClick() }
        }

    private fun adjustDelay(delta: Int) {
        setDelayAbsolute(delayMs + delta)
    }

    private fun setDelayAbsolute(newMs: Int) {
        delayMs = newMs.coerceIn(0, 1000)
        Prefs.setDelayMs(this, delayMs)
        rootView?.post { tvDelay.text = "Δt ${delayMs}ms" }
    }

    private fun adjustGroupAPower(delta: Int) {
        groupAPwr = (groupAPwr + delta).coerceIn(0, 100)
        Prefs.setGroupAPower(this, groupAPwr)
        tvPower.text = "A组:${formatPower(groupAPwr)}"
        TriggerHub.setGroupPower(0, groupAPwr)
    }

    private fun formatPower(dec: Int): String {
        val stops = (100 - dec) / 10
        val denom = 1 shl stops.coerceIn(0, 10)
        return "1/$denom"
    }

    private fun setDiag(msg: String, colorHex: String = "#93C5FD") {
        rootView?.post {
            tvDiag.text = msg
            tvDiag.setTextColor(Color.parseColor(colorHex))
        }
    }

    /**
     * 单次协同拍摄（以按下瞬间 t=0 起算，真正覆盖 0..1000ms）+ 拍后自动差分测光纠偏
     */
    private fun triggerSyncedShot() {
        if (sweeping.get()) {
            setDiag("正在自动扫描延迟中，请稍候...", "#FBBF24")
            return
        }
        val acc = ShutterAccessibilityService.instance
        if (acc == null) {
            setDiag("❌ 无障碍未开启！请先在系统设置打开", "#F87171")
            return
        }
        val prevPhotoId = if (autoMonitorOn) (photoMonitor.queryLatestPhoto()?.id ?: -1L) else -1L
        val (sx, sy) = Prefs.getShutterPos(this)
        val curDelay = delayMs.toLong()
        setDiag("点击(${sx.toInt()},${sy.toInt()}) → Δt=${curDelay}ms...", "#FBBF24")

        val dispatched = acc.tapShutter(
            sx,
            sy,
            onCancelled = {
                setDiag("⚠️ 快门手势被取消，请重新标定", "#F87171")
            }
        )
        if (!dispatched) {
            setDiag("❌ 无障碍手势派发失败", "#F87171")
            return
        }
        // 以按下瞬间 t=0 起算，覆盖零延迟抓拍与慢速响应全区间
        scheduler.schedule({
            val ok = TriggerHub.fire(1)
            if (!ok) {
                setDiag("⚠️ 快门已点，但引闪器未连接", "#FBBF24")
                return@schedule
            }
            if (!autoMonitorOn) {
                setDiag("✅ 拍摄+引闪完成 (Δt=${curDelay}ms)", "#4ADE80")
                return@schedule
            }
            setDiag("🔍 差分测光监测中...", "#93C5FD")
            worker.execute {
                val analysis = photoMonitor.waitForNewPhotoAndAnalyze(
                    previousId = prevPhotoId,
                    baseline = cachedBaseline,
                    timeoutMs = 2600L
                )
                if (analysis == null) {
                    setDiag("✅ 引闪完成 (未读到新照，请授相册权限)", "#94A3B8")
                } else {
                    if (analysis.suggestedDeltaMs != 0) {
                        val nextDelay = (delayMs + analysis.suggestedDeltaMs).coerceIn(0, 1000)
                        setDelayAbsolute(nextDelay)
                    }
                    val color = when (analysis.verdict) {
                        SyncAnalyzer.SyncVerdict.PERFECT -> "#4ADE80"
                        SyncAnalyzer.SyncVerdict.NO_FLASH -> "#F87171"
                        else -> "#FBBF24"
                    }
                    setDiag(analysis.summary, color)
                }
            }
        }, curDelay, TimeUnit.MILLISECONDS)
    }

    /**
     * 两阶段差分自动校准（Auto-Sweep v2）：
     * - 阶段 0：不引闪拍 1 张纯环境光基准照（彻底消除室内亮环境误判！）
     * - 阶段 1：12 档宽域粗扫 (0..440ms，以按下 t=0 起算)
     * - 阶段 2：粗扫峰值附近 ±15ms 精扫 + 能量加权质心锁定曝光窗口正中心！
     */
    private fun toggleAutoSweep() {
        if (sweeping.get()) {
            sweeping.set(false)
            setDiag("已停止自动测延迟", "#94A3B8")
            rootView?.post { btnSweep.text = "✨测延迟" }
            return
        }
        val acc = ShutterAccessibilityService.instance
        if (acc == null) {
            setDiag("❌ 请先开启无障碍快门服务再测延迟", "#F87171")
            return
        }
        if (!TriggerHub.connected) {
            setDiag("❌ 请先连接 X3 或 X3 Pro 引闪器", "#F87171")
            return
        }
        sweeping.set(true)
        rootView?.post { btnSweep.text = "■停止" }
        val (sx, sy) = Prefs.getShutterPos(this)

        fun shootAndMeasure(candMs: Int?, baseline: SyncAnalyzer.ZoneMetrics?): SyncAnalyzer.ZoneMetrics? {
            val prevId = photoMonitor.queryLatestPhoto()?.id ?: -1L
            val latch = CountDownLatch(1)
            var dispatched = false
            rootView?.post {
                dispatched = acc.tapShutter(sx, sy)
                if (dispatched && candMs != null) {
                    scheduler.schedule({
                        TriggerHub.fire(1)
                        latch.countDown()
                    }, candMs.toLong(), TimeUnit.MILLISECONDS)
                } else {
                    latch.countDown()
                }
            }
            latch.await(1500, TimeUnit.MILLISECONDS)
            if (!dispatched) return null
            return photoMonitor.waitForNewPhotoZones(prevId, timeoutMs = 2800L)
        }

        worker.execute {
            try {
                // 阶段 0：拍 1 张无闪光环境基准照
                setDiag("✨ [0/2] 采集环境光基准照(不闪)...", "#7DD3FC")
                val baseZones = shootAndMeasure(candMs = null, baseline = null)
                if (baseZones == null) {
                    setDiag("❌ 未读到相机照片！请确认快门已标定且已授相册权限", "#F87171")
                    return@execute
                }
                cachedBaseline = baseZones
                Thread.sleep(400)

                // 阶段 1：宽域 12 档粗扫 (0..440ms)
                val samples = mutableListOf<SyncAnalyzer.SweepSample>()
                val coarse = SyncAnalyzer.COARSE_SWEEP_DELAYS_MS
                var consecutiveHits = 0
                for ((idx, candMs) in coarse.withIndex()) {
                    if (!sweeping.get()) break
                    setDiag("✨ [1/2] 粗扫 ${idx + 1}/${coarse.size} (Δt=${candMs}ms)...", "#7DD3FC")
                    val zones = shootAndMeasure(candMs, baseZones)
                    if (zones != null) {
                        val analysis = SyncAnalyzer.analyzeWithBaseline(zones, baseZones)
                        samples.add(SyncAnalyzer.SweepSample(candMs, analysis))
                        if (analysis.verdict == SyncAnalyzer.SyncVerdict.PERFECT) {
                            consecutiveHits++
                            // 连续测到 2 档完美命中即可提前进入精扫，省快门
                            if (consecutiveHits >= 2) break
                        } else if (consecutiveHits > 0 && analysis.verdict == SyncAnalyzer.SyncVerdict.NO_FLASH) {
                            // 已经离开曝光窗口，无需继续往后扫
                            break
                        }
                    }
                    Thread.sleep(450)
                }

                // 阶段 2：若粗扫命中闪光，在峰值附近做 ±15ms 精扫
                val coarseBest = SyncAnalyzer.pickBestFromSweep(samples)
                if (sweeping.get() && coarseBest != null && coarseBest.hitFlash) {
                    val tested = samples.map { it.delayMs }.toSet()
                    val fineList = SyncAnalyzer.buildFineSweepDelays(coarseBest.bestDelayMs).filter { it !in tested }
                    for ((i, fineMs) in fineList.withIndex()) {
                        if (!sweeping.get()) break
                        setDiag("✨ [2/2] 精扫 ${i + 1}/${fineList.size} (Δt=${fineMs}ms)...", "#38BDF8")
                        val zones = shootAndMeasure(fineMs, baseZones)
                        if (zones != null) {
                            samples.add(SyncAnalyzer.SweepSample(fineMs, SyncAnalyzer.analyzeWithBaseline(zones, baseZones)))
                        }
                        Thread.sleep(450)
                    }
                }

                val finalBest = SyncAnalyzer.pickBestFromSweep(samples)
                if (finalBest != null && finalBest.hitFlash) {
                    setDelayAbsolute(finalBest.bestDelayMs)
                    val a = finalBest.bestSample.analysis
                    val msg = "✨ 锁定 Δt=${finalBest.bestDelayMs}ms (Δ亮+${a.deltaLuma.toInt()} 匀${(a.uniformity * 100).toInt()}%)"
                    Prefs.setLastCalibSummary(this, "$msg · 基准${baseZones.avg.toInt()} · 测${samples.size}档")
                    setDiag(msg, "#4ADE80")
                } else {
                    val msg = "❌ 全程未检测到闪光增量！请把快门调慢至1/15s并确认灯闪"
                    Prefs.setLastCalibSummary(this, msg)
                    setDiag(msg, "#F87171")
                }
            } finally {
                sweeping.set(false)
                rootView?.post { btnSweep.text = "✨测延迟" }
            }
        }
    }

    private fun showCrosshairCalibrator() {
        if (crosshairView != null) {
            removeCrosshair()
            return
        }
        val overlayType = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        } else {
            @Suppress("DEPRECATION")
            WindowManager.LayoutParams.TYPE_PHONE
        }
        val (sx, sy) = Prefs.getShutterPos(this)
        val cp = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            overlayType,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = (sx - dp(26)).toInt()
            y = (sy - dp(26)).toInt()
        }

        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
        }
        val target = TextView(this).apply {
            text = "⊕"
            textSize = 30f
            setTextColor(Color.parseColor("#EF4444"))
            gravity = Gravity.CENTER
            background = makeBg("#66EF4444", 26, "#FCA5A5")
            width = dp(52)
            height = dp(52)
        }
        val btnLock = TextView(this).apply {
            text = "锁定快门"
            textSize = 11f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.WHITE)
            background = makeBg("#DC2626", 8)
            setPadding(dp(9), dp(4), dp(9), dp(4))
            setOnClickListener {
                val loc = IntArray(2)
                target.getLocationOnScreen(loc)
                val cx = loc[0] + target.width / 2f
                val cy = loc[1] + target.height / 2f
                Prefs.setShutterPos(this@FloatingTriggerService, cx, cy)
                removeCrosshair()
                setDiag("🎯 已锁定快门 (${cx.toInt()}, ${cy.toInt()})", "#4ADE80")
            }
        }
        box.addView(target)
        box.addView(btnLock)
        enableDrag(target, cp, box)
        crosshairView = box
        wm.addView(box, cp)
        Toast.makeText(this, "拖动红圈对准原厂相机快门按钮，点“锁定快门”", Toast.LENGTH_LONG).show()
    }

    private fun removeCrosshair() {
        crosshairView?.let { runCatching { wm.removeView(it) } }
        crosshairView = null
    }

    private fun enableDrag(
        handle: View,
        params: WindowManager.LayoutParams,
        movedView: View,
        allowClick: Boolean = false
    ) {
        var initX = 0
        var initY = 0
        var touchX = 0f
        var touchY = 0f
        var moved = false
        handle.setOnTouchListener { v, ev ->
            when (ev.action) {
                MotionEvent.ACTION_DOWN -> {
                    initX = params.x
                    initY = params.y
                    touchX = ev.rawX
                    touchY = ev.rawY
                    moved = false
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = (ev.rawX - touchX).toInt()
                    val dy = (ev.rawY - touchY).toInt()
                    if (kotlin.math.abs(dx) > 6 || kotlin.math.abs(dy) > 6) moved = true
                    params.x = initX + dx
                    params.y = initY + dy
                    wm.updateViewLayout(movedView, params)
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (allowClick && !moved) v.performClick()
                    true
                }
                else -> false
            }
        }
    }
}
