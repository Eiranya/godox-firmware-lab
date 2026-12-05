package com.godox.x3floatingtrigger

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.content.res.Configuration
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
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.core.app.NotificationCompat
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.abs

/**
 * 悬浮窗引闪服务 v1.3.0：
 * 1. 双窗口设计：
 *    - 独立超大号圆形「⚡ 拍」悬浮快门键（76dp，可自由拖拽，横竖屏独立记忆位置，长按试闪）
 *    - 紧凑参数控制面板（支持横屏/竖屏自动适配坐标与位置、可一键折叠为小圆点）
 * 2. 横竖屏双套快门标定坐标：旋转手机自动切换竖屏/横屏标定好的原厂相机快门位置！
 * 3. v3 宽包络 3 连探针无缝粗扫 (0..720ms) + 10ms 单闪精扫锁中心 + 可选双闪抗抖动包络。
 */
class FloatingTriggerService : Service() {

    companion object {
        private const val CH_ID = "godox_floating_trigger"
        private const val NOTIF_ID = 10086
    }

    private lateinit var wm: WindowManager
    private lateinit var photoMonitor: PhotoSyncMonitor

    // 窗口 1：控制面板
    private var panelView: View? = null
    private lateinit var panelParams: WindowManager.LayoutParams

    // 窗口 2：独立大号圆形快门按钮
    private var bigShutterView: View? = null
    private lateinit var bigShutterParams: WindowManager.LayoutParams
    private lateinit var bigShutterInner: TextView

    // 窗口 3：快门位置标定红圈
    private var crosshairView: View? = null

    private val scheduler = Executors.newSingleThreadScheduledExecutor()
    private val worker = Executors.newSingleThreadExecutor()
    private val sweeping = AtomicBoolean(false)

    @Volatile
    private var cachedBaseline: SyncAnalyzer.ZoneMetrics? = null

    private var delayMs: Int = 120
    private var groupAPwr: Int = 50
    private var modelingOn: Boolean = false
    private var autoMonitorOn: Boolean = true
    private var doubleFlashOn: Boolean = false
    private var expandedSettings: Boolean = false
    private var minimized: Boolean = false

    private lateinit var fullCard: LinearLayout
    private lateinit var miniOrb: TextView
    private lateinit var tvStatus: TextView
    private lateinit var tvOrientBadge: TextView
    private lateinit var tvDelay: TextView
    private lateinit var tvAutoChip: TextView
    private lateinit var tvDoubleChip: TextView
    private lateinit var tvDiag: TextView
    private lateinit var tvPower: TextView
    private lateinit var btnSweep: TextView
    private lateinit var btnCalib: TextView
    private lateinit var extraPanel: LinearLayout

    private val statusListener: (String, Boolean) -> Unit = { msg, ok ->
        panelView?.post {
            val shortMsg = when {
                ok && msg.contains("X3 Pro", ignoreCase = true) -> "X3Pro BLE"
                ok && msg.contains("X3", ignoreCase = true) -> "X3 USB"
                else -> msg.take(14)
            }
            tvStatus.text = if (ok) "● $shortMsg" else "○ $shortMsg"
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
        doubleFlashOn = Prefs.isDoubleFlashEnabled(this)

        runCatching {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                startForeground(NOTIF_ID, buildNotification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
            } else {
                startForeground(NOTIF_ID, buildNotification())
            }
        }
        createControlPanel()
        createBigShutterButton()
        TriggerHub.addListener(statusListener)
        // 启动时立即自动检测引闪器，并每 2.5 秒巡检热插拔断线自动重连
        TriggerHub.autoDetectAndConnect(this, force = true)
        scheduler.scheduleAtFixedRate({
            if (!TriggerHub.connected) {
                TriggerHub.autoDetectAndConnect(this@FloatingTriggerService)
            }
        }, 2500L, 2500L, TimeUnit.MILLISECONDS)
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        // 横屏 <-> 竖屏旋转时，自动切换快门坐标、重置大按钮到对应方向记忆位置并防止面板越界
        val land = newConfig.orientation == Configuration.ORIENTATION_LANDSCAPE || Prefs.isLandscape(this)
        panelView?.post {
            refreshOrientationBadge(land)
            val dm = resources.displayMetrics
            panelParams.x = panelParams.x.coerceIn(dp(6), (dm.widthPixels - dp(220)).coerceAtLeast(dp(6)))
            panelParams.y = panelParams.y.coerceIn(dp(20), (dm.heightPixels - dp(120)).coerceAtLeast(dp(20)))
            panelView?.let { runCatching { wm.updateViewLayout(it, panelParams) } }

            val (bx, by) = Prefs.getBigBtnPos(this, land)
            bigShutterParams.x = bx.coerceIn(dp(6), (dm.widthPixels - dp(84)).coerceAtLeast(dp(6)))
            bigShutterParams.y = by.coerceIn(dp(20), (dm.heightPixels - dp(84)).coerceAtLeast(dp(20)))
            bigShutterView?.let { runCatching { wm.updateViewLayout(it, bigShutterParams) } }

            setDiag(if (land) "已切换【横屏】快门坐标" else "已切换【竖屏】快门坐标", "#7DD3FC")
        }
    }

    override fun onDestroy() {
        sweeping.set(false)
        TriggerHub.removeListener(statusListener)
        removeCrosshair()
        panelView?.let { runCatching { wm.removeView(it) } }
        bigShutterView?.let { runCatching { wm.removeView(it) } }
        panelView = null
        bigShutterView = null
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
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentTitle("神牛 X3/X3Pro 悬浮引闪运行中")
            .setContentText("支持横竖屏独立快门标定 · 独立大号圆形快门按钮")
            .setOngoing(true)
            .build()
    }

    private fun overlayWindowType(): Int =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        } else {
            @Suppress("DEPRECATION")
            WindowManager.LayoutParams.TYPE_PHONE
        }

    private fun dp(v: Int): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v.toFloat(), resources.displayMetrics).toInt()

    private fun makeBg(colorHex: String, radiusDp: Int = 14, strokeHex: String? = null, strokeDp: Int = 1): GradientDrawable =
        GradientDrawable().apply {
            setColor(Color.parseColor(colorHex))
            if (strokeHex != null) setStroke(dp(strokeDp), Color.parseColor(strokeHex))
            cornerRadius = dp(radiusDp).toFloat()
        }

    /**
     * 窗口 2：独立超大号圆形快门按钮（76dp x 76dp）
     * 短按 = 同步拍照 + 引闪；长按 = TEST 试闪；按住拖动可任意摆放。
     */
    private fun createBigShutterButton() {
        val land = Prefs.isLandscape(this)
        val (bx, by) = Prefs.getBigBtnPos(this, land)
        bigShutterParams = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            overlayWindowType(),
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = bx
            y = by
        }

        val outerRing = FrameLayout(this).apply {
            background = makeBg("#770B1220", 44, "#CC00D4FF", 2)
            setPadding(dp(6), dp(6), dp(6), dp(6))
        }
        bigShutterInner = TextView(this).apply {
            text = "⚡\n拍"
            textSize = 17f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setTextColor(Color.parseColor("#050A14"))
            background = makeBg("#F200D4FF", 36, "#BAE6FD", 2)
            width = dp(66)
            height = dp(66)
        }
        outerRing.addView(bigShutterInner)

        var initX = 0
        var initY = 0
        var touchX = 0f
        var touchY = 0f
        var downTime = 0L
        var moved = false

        outerRing.setOnTouchListener { _, ev ->
            when (ev.action) {
                MotionEvent.ACTION_DOWN -> {
                    initX = bigShutterParams.x
                    initY = bigShutterParams.y
                    touchX = ev.rawX
                    touchY = ev.rawY
                    downTime = System.currentTimeMillis()
                    moved = false
                    bigShutterInner.scaleX = 0.92f
                    bigShutterInner.scaleY = 0.92f
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = (ev.rawX - touchX).toInt()
                    val dy = (ev.rawY - touchY).toInt()
                    if (abs(dx) > 10 || abs(dy) > 10) moved = true
                    if (moved) {
                        bigShutterParams.x = initX + dx
                        bigShutterParams.y = initY + dy
                        wm.updateViewLayout(outerRing, bigShutterParams)
                    }
                    true
                }
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    bigShutterInner.scaleX = 1.0f
                    bigShutterInner.scaleY = 1.0f
                    if (moved) {
                        Prefs.setBigBtnPos(this, bigShutterParams.x, bigShutterParams.y, Prefs.isLandscape(this))
                    } else if (ev.action == MotionEvent.ACTION_UP) {
                        val heldMs = System.currentTimeMillis() - downTime
                        if (heldMs >= 550) {
                            val ok = TriggerHub.fire(1)
                            setDiag(if (ok) "⚡ 长按试闪 (TEST) 成功" else "❌ 引闪器未连接", if (ok) "#4ADE80" else "#F87171")
                        } else {
                            triggerSyncedShot()
                        }
                    }
                    true
                }
                else -> false
            }
        }

        bigShutterView = outerRing
        wm.addView(outerRing, bigShutterParams)
    }

    /**
     * 窗口 1：紧凑控制面板（支持折叠、横竖屏标识、自动测延迟、双闪保险）
     */
    private fun createControlPanel() {
        panelParams = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            overlayWindowType(),
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = dp(10)
            y = dp(70)
        }

        val wrapper = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }

        // 面板最小化圆点（不影响大号独立快门按钮！）
        miniOrb = TextView(this).apply {
            text = "⚙"
            textSize = 18f
            gravity = Gravity.CENTER
            setTextColor(Color.parseColor("#00D4FF"))
            background = makeBg("#E60B1220", 20, "#00D4FF", 1)
            width = dp(40)
            height = dp(40)
            visibility = View.GONE
            setOnClickListener { setMinimized(false) }
        }
        enableDrag(miniOrb, panelParams, wrapper, allowClick = true)
        wrapper.addView(miniOrb)

        fullCard = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = makeBg("#E60B1220", 14, "#5500D4FF", 1)
            setPadding(dp(9), dp(7), dp(9), dp(8))
        }

        // 顶栏
        val header = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        tvStatus = TextView(this).apply {
            text = "○ ${TriggerHub.lastStatus}"
            textSize = 10.5f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#FBBF24"))
            maxWidth = dp(112)
            isSingleLine = true
        }
        tvOrientBadge = TextView(this).apply {
            textSize = 9.5f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#BAE6FD"))
            background = makeBg("#0F2942", 5, "#38BDF8")
            setPadding(dp(5), dp(2), dp(5), dp(2))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { marginEnd = dp(4) }
        }
        header.addView(tvStatus, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))
        header.addView(tvOrientBadge)
        header.addView(makeMiniBtn("—") { setMinimized(true) })
        header.addView(makeMiniBtn("⚙") {
            expandedSettings = !expandedSettings
            extraPanel.visibility = if (expandedSettings) View.VISIBLE else View.GONE
        })
        header.addView(makeMiniBtn("✕") { stopSelf() })
        enableDrag(header, panelParams, wrapper)
        fullCard.addView(header)

        // 工具行：✨宽域测延迟 + TEST + 双闪开关 + 自动纠偏
        val toolRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, dp(6), 0, dp(5))
        }
        btnSweep = TextView(this).apply {
            text = "✨自动测延迟"
            textSize = 11.5f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setTextColor(Color.parseColor("#0B0D12"))
            background = makeBg("#38BDF8", 8)
            setPadding(dp(9), dp(6), dp(9), dp(6))
            setOnClickListener { toggleAutoSweep() }
        }
        val btnTest = makeMiniBtn("TEST") {
            val ok = TriggerHub.fire(1)
            setDiag(if (ok) "⚡ TEST 发送成功" else "❌ TEST 失败：请先连 X3/X3Pro", if (ok) "#4ADE80" else "#F87171")
        }
        tvDoubleChip = TextView(this).apply {
            textSize = 10.5f
            typeface = Typeface.DEFAULT_BOLD
            setPadding(dp(6), dp(5), dp(6), dp(5))
            setOnClickListener {
                doubleFlashOn = !doubleFlashOn
                Prefs.setDoubleFlashEnabled(this@FloatingTriggerService, doubleFlashOn)
                refreshChips()
                setDiag(if (doubleFlashOn) "⚡⚡ 双闪抗抖动已开 (Δt & +16ms)" else "单闪模式", "#FBBF24")
            }
        }
        tvAutoChip = TextView(this).apply {
            textSize = 10.5f
            typeface = Typeface.DEFAULT_BOLD
            setPadding(dp(6), dp(5), dp(6), dp(5))
            setOnClickListener {
                autoMonitorOn = !autoMonitorOn
                Prefs.setAutoMonitorEnabled(this@FloatingTriggerService, autoMonitorOn)
                refreshChips()
            }
        }
        toolRow.addView(btnSweep, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { marginEnd = dp(4) })
        toolRow.addView(btnTest)
        toolRow.addView(tvDoubleChip, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { marginEnd = dp(3) })
        toolRow.addView(tvAutoChip)
        fullCard.addView(toolRow)

        // 延迟微调行：-50 -10 Δt +10 +50
        val delayRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        tvDelay = TextView(this).apply {
            text = "Δt ${delayMs}ms"
            textSize = 12f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#F8FAFC"))
            setPadding(dp(5), 0, dp(5), 0)
        }
        delayRow.addView(makeMiniBtn("-50") { adjustDelay(-50) })
        delayRow.addView(makeMiniBtn("-10") { adjustDelay(-10) })
        delayRow.addView(tvDelay)
        delayRow.addView(makeMiniBtn("+10") { adjustDelay(10) })
        delayRow.addView(makeMiniBtn("+50") { adjustDelay(50) })
        fullCard.addView(delayRow)

        // 实时诊断状态条
        tvDiag = TextView(this).apply {
            text = "大圆键拍照(长按试闪) · 点⚙标定当前方向快门"
            textSize = 10.5f
            setTextColor(Color.parseColor("#93C5FD"))
            setPadding(dp(2), dp(5), dp(2), 0)
            maxWidth = dp(255)
            isSingleLine = true
        }
        fullCard.addView(tvDiag)

        // 折叠设置区
        extraPanel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            visibility = View.GONE
            setPadding(0, dp(7), 0, 0)
        }
        btnCalib = TextView(this).apply {
            textSize = 12f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setTextColor(Color.WHITE)
            background = makeBg("#1E3A8A", 9, "#3B82F6")
            setPadding(dp(10), dp(7), dp(10), dp(7))
            setOnClickListener { showCrosshairCalibrator() }
        }
        extraPanel.addView(btnCalib)

        val btnAi = TextView(this).apply {
            text = "🎨 幻梦 AI 修图（直修刚拍照片）"
            textSize = 12f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setTextColor(Color.parseColor("#FBBF24"))
            background = makeBg("#261D0D", 9, "#F59E0B")
            setPadding(dp(10), dp(7), dp(10), dp(7))
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(6)
            }
            setOnClickListener {
                val i = Intent(this@FloatingTriggerService, AiRetouchActivity::class.java).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                startActivity(i)
            }
        }
        extraPanel.addView(btnAi)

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
            text = "测延迟建议：闪光灯设 1/32~1/64 · 专业模式快门 1/15s · MF 对焦"
            textSize = 10f
            setTextColor(Color.parseColor("#94A3B8"))
            setPadding(0, dp(5), 0, 0)
        })
        fullCard.addView(extraPanel)

        wrapper.addView(fullCard)
        panelView = wrapper
        wm.addView(wrapper, panelParams)

        refreshChips()
        refreshOrientationBadge(Prefs.isLandscape(this))
    }

    private fun refreshOrientationBadge(landscape: Boolean) {
        tvOrientBadge.text = if (landscape) "横屏" else "竖屏"
        btnCalib.text = if (landscape) "🎯 标定【横屏】原厂快门位置" else "🎯 标定【竖屏】原厂快门位置"
    }

    private fun setMinimized(min: Boolean) {
        minimized = min
        fullCard.visibility = if (min) View.GONE else View.VISIBLE
        miniOrb.visibility = if (min) View.VISIBLE else View.GONE
    }

    private fun refreshChips() {
        tvAutoChip.text = if (autoMonitorOn) "自动:开" else "自动:关"
        tvAutoChip.setTextColor(Color.parseColor(if (autoMonitorOn) "#4ADE80" else "#94A3B8"))
        tvAutoChip.background = makeBg(if (autoMonitorOn) "#14532D" else "#1E293B", 6, if (autoMonitorOn) "#22C55E" else "#334155")

        tvDoubleChip.text = if (doubleFlashOn) "双闪:开" else "单闪"
        tvDoubleChip.setTextColor(Color.parseColor(if (doubleFlashOn) "#FDE047" else "#94A3B8"))
        tvDoubleChip.background = makeBg(if (doubleFlashOn) "#422006" else "#1E293B", 6, if (doubleFlashOn) "#F59E0B" else "#334155")
    }

    private fun makeMiniBtn(label: String, onClick: () -> Unit): TextView =
        TextView(this).apply {
            text = label
            textSize = 11f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#E2E8F0"))
            gravity = Gravity.CENTER
            background = makeBg("#1F2735", 6, "#334155")
            setPadding(dp(7), dp(5), dp(7), dp(5))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { marginEnd = dp(3) }
            setOnClickListener { onClick() }
        }

    private fun adjustDelay(delta: Int) = setDelayAbsolute(delayMs + delta)

    private fun setDelayAbsolute(newMs: Int) {
        delayMs = newMs.coerceIn(0, 1000)
        Prefs.setDelayMs(this, delayMs)
        panelView?.post { tvDelay.text = "Δt ${delayMs}ms" }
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
        panelView?.post {
            tvDiag.text = msg
            tvDiag.setTextColor(Color.parseColor(colorHex))
        }
    }

    /**
     * 单次协同拍摄（自动按当前横/竖屏取快门坐标；支持单闪或双闪抗抖动包络）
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
        val land = Prefs.isLandscape(this)
        val (sx, sy) = Prefs.getShutterPos(this, land)
        val prevPhotoId = if (autoMonitorOn) (photoMonitor.queryLatestPhoto()?.id ?: -1L) else -1L
        val curDelay = delayMs.toLong()
        setDiag("${if (land) "横" else "竖"}(${sx.toInt()},${sy.toInt()}) Δt=${curDelay}ms...", "#FBBF24")

        val dispatched = acc.tapShutter(
            sx,
            sy,
            onCancelled = { setDiag("⚠️ 快门手势被取消，请重新标定", "#F87171") }
        )
        if (!dispatched) {
            setDiag("❌ 无障碍手势派发失败", "#F87171")
            return
        }

        scheduler.schedule({
            val ok = TriggerHub.fire(1)
            if (ok && doubleFlashOn) {
                scheduler.schedule({ TriggerHub.fire(1) }, 16L, TimeUnit.MILLISECONDS)
            }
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
                        setDelayAbsolute(delayMs + analysis.suggestedDeltaMs)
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
     * v3 宽包络无缝粗扫 (0..720ms) + 10ms 单闪精扫锁中心：
     * - 阶段 0：不引闪拍 1 张环境光基准照
     * - 阶段 1：12 档 60ms 步进，每档在 [T, T+20ms, T+40ms] 发 3 连轻探针（无缝覆盖 0..720ms 零死角！）
     * - 阶段 2：命中后切回单闪，在 [hitT-10 .. hitT+50] 以 10ms 步进精测，能量加权质心锁定曝光窗口正中！
     */
    private fun toggleAutoSweep() {
        if (sweeping.get()) {
            sweeping.set(false)
            setDiag("已停止自动测延迟", "#94A3B8")
            panelView?.post { btnSweep.text = "✨自动测延迟" }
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
        panelView?.post { btnSweep.text = "■停止" }
        val land = Prefs.isLandscape(this)
        val (sx, sy) = Prefs.getShutterPos(this, land)

        fun shootWithPulseOffsets(fireTimesMs: List<Int>): SyncAnalyzer.ZoneMetrics? {
            val prevId = photoMonitor.queryLatestPhoto()?.id ?: -1L
            val latch = CountDownLatch(1)
            var dispatched = false
            panelView?.post {
                dispatched = acc.tapShutter(sx, sy)
                if (dispatched && fireTimesMs.isNotEmpty()) {
                    val lastIdx = fireTimesMs.lastIndex
                    fireTimesMs.forEachIndexed { idx, tMs ->
                        scheduler.schedule({
                            TriggerHub.fire(1)
                            if (idx == lastIdx) latch.countDown()
                        }, tMs.toLong().coerceAtLeast(0L), TimeUnit.MILLISECONDS)
                    }
                } else {
                    latch.countDown()
                }
            }
            latch.await(2000, TimeUnit.MILLISECONDS)
            if (!dispatched) return null
            return photoMonitor.waitForNewPhotoZones(prevId, timeoutMs = 2800L)
        }

        worker.execute {
            try {
                // 阶段 0：无闪光基准照
                setDiag("✨ [0/2] 采集环境光基准(不闪)...", "#7DD3FC")
                val baseZones = shootWithPulseOffsets(emptyList())
                if (baseZones == null) {
                    setDiag("❌ 未读到相机照片！请标定快门并授相册权限", "#F87171")
                    return@execute
                }
                cachedBaseline = baseZones
                Thread.sleep(380)

                // 阶段 1：宽包络 3 连探针无缝粗扫 0..720ms
                var hitStartMs: Int? = null
                var bestCoarseDelta = -999.0
                val starts = SyncAnalyzer.WIDE_PROBE_STARTS_MS
                for ((idx, startMs) in starts.withIndex()) {
                    if (!sweeping.get()) break
                    setDiag("✨ [1/2] 宽扫 ${idx + 1}/${starts.size} (${startMs}~${startMs + 40}ms)...", "#7DD3FC")
                    val pulses = SyncAnalyzer.WIDE_PROBE_OFFSETS_MS.map { startMs + it }
                    val zones = shootWithPulseOffsets(pulses)
                    if (zones != null) {
                        val a = SyncAnalyzer.analyzeWithBaseline(zones, baseZones)
                        if (a.deltaLuma > bestCoarseDelta) bestCoarseDelta = a.deltaLuma
                        if (a.verdict != SyncAnalyzer.SyncVerdict.NO_FLASH) {
                            hitStartMs = startMs
                            setDiag("★ 宽扫命中 ${startMs}~${startMs + 40}ms (Δ+${a.deltaLuma.toInt()}) 进精扫!", "#4ADE80")
                            Thread.sleep(450)
                            break
                        }
                    }
                    Thread.sleep(450)
                }

                if (hitStartMs == null) {
                    val msg = "❌ 0~720ms 未检到闪光(最大Δ${bestCoarseDelta.toInt()}) 请降ISO/快门1/15s"
                    Prefs.setLastCalibSummary(this, msg)
                    setDiag(msg, "#F87171")
                    return@execute
                }

                // 阶段 2：在命中区间内 15ms 步进单闪精扫，越过前帘起扫期锁定全画幅均匀区！
                val fineSamples = mutableListOf<SyncAnalyzer.SweepSample>()
                val fineList = SyncAnalyzer.buildFineSweep(hitStartMs)
                for ((idx, tMs) in fineList.withIndex()) {
                    if (!sweeping.get()) break
                    setDiag("✨ [2/2] 精扫 ${idx + 1}/${fineList.size} (${tMs}ms)...", "#38BDF8")
                    val zones = shootWithPulseOffsets(listOf(tMs))
                    if (zones != null) {
                        val a = SyncAnalyzer.analyzeWithBaseline(zones, baseZones)
                        fineSamples.add(SyncAnalyzer.SweepSample(tMs, a))
                        if (a.verdict == SyncAnalyzer.SyncVerdict.PERFECT && fineSamples.count { it.analysis.verdict == SyncAnalyzer.SyncVerdict.PERFECT } >= 2) {
                            break
                        }
                    }
                    Thread.sleep(420)
                }

                // 若精扫末尾仍是前帘偏早半边亮 (TOO_EARLY)，自动向右延伸找真正的全亮区！
                val hasPerfectAlready = fineSamples.any { it.analysis.verdict == SyncAnalyzer.SyncVerdict.PERFECT }
                val lastSample = fineSamples.maxByOrNull { it.delayMs }
                if (sweeping.get() && !hasPerfectAlready && lastSample != null && lastSample.analysis.verdict == SyncAnalyzer.SyncVerdict.TOO_EARLY) {
                    val extList = SyncAnalyzer.buildExtendRightSweep(lastSample.delayMs)
                    for ((idx, tMs) in extList.withIndex()) {
                        if (!sweeping.get()) break
                        setDiag("✨ [延伸] 避开前帘 ${idx + 1}/${extList.size} (${tMs}ms)...", "#38BDF8")
                        val zones = shootWithPulseOffsets(listOf(tMs))
                        if (zones != null) {
                            val a = SyncAnalyzer.analyzeWithBaseline(zones, baseZones)
                            fineSamples.add(SyncAnalyzer.SweepSample(tMs, a))
                            if (a.verdict == SyncAnalyzer.SyncVerdict.PERFECT) break
                        }
                        Thread.sleep(420)
                    }
                }

                val best = SyncAnalyzer.pickBestFromSweep(fineSamples)
                if (best != null && best.hitFlash) {
                    setDelayAbsolute(best.bestDelayMs)
                    val a = best.bestSample.analysis
                    val tag = if (best.hasPerfectFrame) "🟢全亮锁定" else "🟡已推离前帘"
                    val msg = "$tag Δt=${best.bestDelayMs}ms (Δ+${a.deltaLuma.toInt()} 匀${(a.uniformity * 100).toInt()}%)"
                    Prefs.setLastCalibSummary(this, "$msg · 推荐1/8s单闪")
                    setDiag(msg, if (best.hasPerfectFrame) "#4ADE80" else "#FBBF24")
                } else {
                    val fallback = hitStartMs + 45
                    setDelayAbsolute(fallback)
                    val msg = "⚡ 建议 Δt=${fallback}ms (快门调至1/8s并切回单闪)"
                    Prefs.setLastCalibSummary(this, msg)
                    setDiag(msg, "#FBBF24")
                }
            } finally {
                sweeping.set(false)
                panelView?.post { btnSweep.text = "✨自动测延迟" }
            }
        }
    }

    private fun showCrosshairCalibrator() {
        if (crosshairView != null) {
            removeCrosshair()
            return
        }
        val land = Prefs.isLandscape(this)
        val (sx, sy) = Prefs.getShutterPos(this, land)
        val cp = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            overlayWindowType(),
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
            text = if (land) "锁定横屏快门" else "锁定竖屏快门"
            textSize = 11f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.WHITE)
            background = makeBg("#DC2626", 8)
            setPadding(dp(9), dp(4), dp(9), dp(4))
            setOnClickListener {
                val curLand = Prefs.isLandscape(this@FloatingTriggerService)
                val loc = IntArray(2)
                target.getLocationOnScreen(loc)
                val cx = loc[0] + target.width / 2f
                val cy = loc[1] + target.height / 2f
                Prefs.setShutterPos(this@FloatingTriggerService, cx, cy, curLand)
                removeCrosshair()
                setDiag("🎯 已锁定${if (curLand) "横屏" else "竖屏"}快门 (${cx.toInt()},${cy.toInt()})", "#4ADE80")
            }
        }
        box.addView(target)
        box.addView(btnLock)
        enableDrag(target, cp, box)
        crosshairView = box
        wm.addView(box, cp)
        Toast.makeText(this, "拖动红圈对准${if (land) "横屏" else "竖屏"}原厂快门，点锁定", Toast.LENGTH_LONG).show()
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
                    if (abs(dx) > 6 || abs(dy) > 6) moved = true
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
