package com.godox.x3floatingtrigger

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.IBinder
import android.util.TypedValue
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.core.app.NotificationCompat
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/**
 * 悬浮窗引闪服务：
 * 叠加在手机原厂相机“专业模式 (Pro Mode)”上方，不抢占相机焦点，
 * 支持：一键闪光快门（无障碍点原厂快门 + 精确 Δt 延时引闪）、快门位置红点标定、Δt 毫秒级微调、快捷控光。
 */
class FloatingTriggerService : Service() {

    companion object {
        private const val CH_ID = "godox_floating_trigger"
        private const val NOTIF_ID = 10086
    }

    private lateinit var wm: WindowManager
    private var rootView: View? = null
    private var crosshairView: View? = null
    private lateinit var panelParams: WindowManager.LayoutParams

    private val scheduler = Executors.newSingleThreadScheduledExecutor()
    private var delayMs: Int = 65
    private var groupAPwr: Int = 50
    private var modelingOn: Boolean = false
    private var expanded: Boolean = false

    private lateinit var tvStatus: TextView
    private lateinit var tvDelay: TextView
    private lateinit var tvDiag: TextView
    private lateinit var tvPower: TextView
    private lateinit var extraPanel: LinearLayout

    private val statusListener: (String, Boolean) -> Unit = { msg, ok ->
        rootView?.post {
            tvStatus.text = if (ok) "● $msg" else "○ $msg"
            tvStatus.setTextColor(if (ok) Color.parseColor("#4ADE80") else Color.parseColor("#FBBF24"))
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        wm = getSystemService(WINDOW_SERVICE) as WindowManager
        delayMs = Prefs.getDelayMs(this)
        groupAPwr = Prefs.getGroupAPower(this)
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
        TriggerHub.removeListener(statusListener)
        removeCrosshair()
        rootView?.let { runCatching { wm.removeView(it) } }
        rootView = null
        scheduler.shutdownNow()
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
            .setContentText("请在原厂相机专业模式设为 1/15s~1/30s、MF 对焦")
            .setOngoing(true)
            .build()
    }

    private fun dp(v: Int): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v.toFloat(), resources.displayMetrics).toInt()

    private fun makeBg(colorHex: String, radiusDp: Int = 14): GradientDrawable =
        GradientDrawable().apply {
            setColor(Color.parseColor(colorHex))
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
            y = dp(120)
        }

        val container = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = makeBg("#D9141820", 16)
            setPadding(dp(10), dp(8), dp(10), dp(10))
        }

        // 顶部拖拽栏 + 状态
        val header = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        tvStatus = TextView(this).apply {
            text = "○ ${TriggerHub.lastStatus}"
            textSize = 11f
            setTextColor(Color.parseColor("#FBBF24"))
            maxWidth = dp(155)
            isSingleLine = true
        }
        val btnToggle = makeMiniBtn("⚙") {
            expanded = !expanded
            extraPanel.visibility = if (expanded) View.VISIBLE else View.GONE
        }
        val btnClose = makeMiniBtn("✕") { stopSelf() }
        header.addView(tvStatus, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))
        header.addView(btnToggle)
        header.addView(btnClose)
        enableDrag(header, panelParams, container)
        container.addView(header)

        // 主操作行：⚡ 闪光快门 + TEST
        val mainRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, dp(6), 0, dp(4))
        }
        val btnShutter = Button(this).apply {
            text = "⚡ 闪光快门"
            textSize = 14f
            setTextColor(Color.BLACK)
            background = makeBg("#F59E0B", 12)
            setPadding(dp(14), dp(8), dp(14), dp(8))
            setOnClickListener { triggerSyncedShot() }
        }
        val btnTest = Button(this).apply {
            text = "TEST"
            textSize = 12f
            setTextColor(Color.WHITE)
            background = makeBg("#334155", 10)
            setPadding(dp(10), dp(8), dp(10), dp(8))
            setOnClickListener {
                val ok = TriggerHub.fire(1)
                setDiag(if (ok) "⚡ TEST 发送成功" else "❌ TEST 失败：请先连 X3/X3Pro")
            }
        }
        val lpShutter = LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
            marginEnd = dp(6)
        }
        mainRow.addView(btnShutter, lpShutter)
        mainRow.addView(btnTest)
        container.addView(mainRow)

        // 延迟微调行：-50 -10 Δt +10 +50
        val delayRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        tvDelay = TextView(this).apply {
            text = "Δt ${delayMs}ms"
            textSize = 11f
            setTextColor(Color.WHITE)
            setPadding(dp(4), 0, dp(4), 0)
        }
        delayRow.addView(makeMiniBtn("-50") { adjustDelay(-50) })
        delayRow.addView(makeMiniBtn("-10") { adjustDelay(-10) })
        delayRow.addView(tvDelay)
        delayRow.addView(makeMiniBtn("+10") { adjustDelay(10) })
        delayRow.addView(makeMiniBtn("+50") { adjustDelay(50) })
        container.addView(delayRow)

        // 实时诊断状态行
        tvDiag = TextView(this).apply {
            text = "就绪 · 点 ⚙ 标定原厂快门位置"
            textSize = 10f
            setTextColor(Color.parseColor("#93C5FD"))
            setPadding(0, dp(3), 0, 0)
            maxWidth = dp(215)
            isSingleLine = true
        }
        container.addView(tvDiag)

        // 折叠扩展区：标定快门坐标 + A 组功率 + 造型灯 + 同步提示
        extraPanel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            visibility = View.GONE
            setPadding(0, dp(6), 0, 0)
        }

        val btnCalib = Button(this).apply {
            text = "🎯 标定原厂相机快门位置"
            textSize = 11f
            setTextColor(Color.WHITE)
            background = makeBg("#1E3A8A", 8)
            setOnClickListener { showCrosshairCalibrator() }
        }
        extraPanel.addView(btnCalib)

        val pwrRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, dp(4), 0, 0)
        }
        tvPower = TextView(this).apply {
            text = "A组:${formatPower(groupAPwr)}"
            textSize = 11f
            setTextColor(Color.parseColor("#E2E8F0"))
            setPadding(dp(4), 0, dp(4), 0)
        }
        pwrRow.addView(makeMiniBtn("A-") { adjustGroupAPower(-10) })
        pwrRow.addView(tvPower)
        pwrRow.addView(makeMiniBtn("A+") { adjustGroupAPower(10) })
        pwrRow.addView(makeMiniBtn("造型灯") {
            modelingOn = !modelingOn
            TriggerHub.setModelingLamp(modelingOn)
            Toast.makeText(this@FloatingTriggerService, if (modelingOn) "造型灯 ON" else "造型灯 OFF", Toast.LENGTH_SHORT).show()
        })
        extraPanel.addView(pwrRow)

        val tip = TextView(this).apply {
            text = "专业模式建议: 快门1/15~1/30s · MF对焦 · ISO50~100"
            textSize = 9.5f
            setTextColor(Color.parseColor("#94A3B8"))
            setPadding(0, dp(4), 0, 0)
        }
        extraPanel.addView(tip)
        container.addView(extraPanel)

        rootView = container
        wm.addView(container, panelParams)
    }

    private fun makeMiniBtn(label: String, onClick: () -> Unit): TextView =
        TextView(this).apply {
            text = label
            textSize = 11f
            setTextColor(Color.WHITE)
            gravity = Gravity.CENTER
            background = makeBg("#27303F", 6)
            setPadding(dp(7), dp(4), dp(7), dp(4))
            val lp = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { marginEnd = dp(3) }
            layoutParams = lp
            setOnClickListener { onClick() }
        }

    private fun adjustDelay(delta: Int) {
        delayMs = (delayMs + delta).coerceIn(0, 1000)
        Prefs.setDelayMs(this, delayMs)
        tvDelay.text = "Δt ${delayMs}ms"
    }

    private fun setDiag(msg: String) {
        rootView?.post { tvDiag.text = msg }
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

    /**
     * 核心同步流程：
     * 1. 无障碍服务以 45ms 点击标定的原厂相机快门位置 (x, y)
     * 2. 在手指抬起 (onCompleted) 瞬间开始高精度计时 Δt 毫秒后触发 X3 (USB) 或 X3 Pro (BLE) 引闪
     */
    private fun triggerSyncedShot() {
        val acc = ShutterAccessibilityService.instance
        if (acc == null) {
            setDiag("❌ 无障碍未开启！请到设置打开快门联动")
            Toast.makeText(this, "请先开启“神牛悬浮引闪快门联动”无障碍服务", Toast.LENGTH_LONG).show()
            return
        }
        val (sx, sy) = Prefs.getShutterPos(this)
        val waitMs = delayMs.toLong()
        setDiag("点击(${sx.toInt()},${sy.toInt()}) → 等${waitMs}ms...")
        val dispatched = acc.tapShutter(
            sx,
            sy,
            onCompleted = {
                scheduler.schedule({
                    val ok = TriggerHub.fire(1)
                    setDiag(
                        if (ok) "✅ 快门+引闪完成 (Δt=${waitMs}ms)"
                        else "⚠️ 快门已点，但引闪器未连接"
                    )
                }, waitMs, TimeUnit.MILLISECONDS)
            },
            onCancelled = {
                setDiag("⚠️ 快门点击被系统取消，请重新标定")
            }
        )
        if (!dispatched) {
            setDiag("❌ 无障碍手势派发失败，请重启无障碍")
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
            background = makeBg("#66EF4444", 26)
            width = dp(52)
            height = dp(52)
        }
        val btnLock = TextView(this).apply {
            text = "锁定快门"
            textSize = 11f
            setTextColor(Color.WHITE)
            background = makeBg("#DC2626", 8)
            setPadding(dp(8), dp(4), dp(8), dp(4))
            setOnClickListener {
                val loc = IntArray(2)
                target.getLocationOnScreen(loc)
                val cx = loc[0] + target.width / 2f
                val cy = loc[1] + target.height / 2f
                Prefs.setShutterPos(this@FloatingTriggerService, cx, cy)
                removeCrosshair()
                Toast.makeText(
                    this@FloatingTriggerService,
                    "已锁定快门坐标 (${cx.toInt()}, ${cy.toInt()})",
                    Toast.LENGTH_SHORT
                ).show()
            }
        }
        box.addView(target)
        box.addView(btnLock)
        enableDrag(target, cp, box)
        crosshairView = box
        wm.addView(box, cp)
        Toast.makeText(this, "拖动红圈对准原厂相机快门按钮，然后点“锁定快门”", Toast.LENGTH_LONG).show()
    }

    private fun removeCrosshair() {
        crosshairView?.let { runCatching { wm.removeView(it) } }
        crosshairView = null
    }

    private fun enableDrag(handle: View, params: WindowManager.LayoutParams, movedView: View) {
        var initX = 0
        var initY = 0
        var touchX = 0f
        var touchY = 0f
        handle.setOnTouchListener { _, ev ->
            when (ev.action) {
                MotionEvent.ACTION_DOWN -> {
                    initX = params.x
                    initY = params.y
                    touchX = ev.rawX
                    touchY = ev.rawY
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    params.x = initX + (ev.rawX - touchX).toInt()
                    params.y = initY + (ev.rawY - touchY).toInt()
                    wm.updateViewLayout(movedView, params)
                    true
                }
                else -> false
            }
        }
    }
}
