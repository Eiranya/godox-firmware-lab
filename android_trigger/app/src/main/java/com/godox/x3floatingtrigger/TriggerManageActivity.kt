package com.godox.x3floatingtrigger

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.MediaStore
import android.provider.Settings
import android.text.InputType
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat

/**
 * 独立引闪器管理页面（幻梦青蓝风格 · 全程常亮不休眠）：
 * 集中管理 X3 (Type-C USB) / X3 Pro (BLE 蓝牙) 自动连接、USB 诊断、权限检查清单与同步延迟设置。
 */
class TriggerManageActivity : AppCompatActivity() {

    private var selectedMode: DeviceMode = DeviceMode.X3_USB

    private lateinit var tvConnBadge: TextView
    private lateinit var tvConnDetail: TextView
    private lateinit var tabX3: TextView
    private lateinit var tabX3Pro: TextView
    private lateinit var bleCodeBox: LinearLayout
    private lateinit var etBleCode: EditText

    private lateinit var tvPermOverlay: TextView
    private lateinit var tvPermAcc: TextView
    private lateinit var tvPermMedia: TextView
    private lateinit var tvDelaySummary: TextView
    private lateinit var tvAutoToggle: TextView
    private lateinit var tvLastCalib: TextView

    private val statusListener: (String, Boolean) -> Unit = { msg, ok ->
        runOnUiThread {
            tvConnBadge.text = if (ok) "● 已连接" else "○ 未连接"
            tvConnBadge.setTextColor(Color.parseColor(if (ok) "#34D399" else "#38BDF8"))
            tvConnBadge.background = pillBg(
                if (ok) "#0F2E24" else "#082F49",
                if (ok) "#34D399" else "#00D4FF"
            )
            tvConnDetail.text = msg
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        window.statusBarColor = Color.parseColor("#0B1220")
        window.navigationBarColor = Color.parseColor("#0B1220")
        selectedMode = Prefs.getMode(this)
        buildUi()
        TriggerHub.addListener(statusListener)
        TriggerHub.autoDetectAndConnect(this)
    }

    override fun onResume() {
        super.onResume()
        TriggerHub.autoDetectAndConnect(this)
        refreshDashboard()
    }

    override fun onDestroy() {
        TriggerHub.removeListener(statusListener)
        super.onDestroy()
    }

    private fun dp(v: Int): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v.toFloat(), resources.displayMetrics).toInt()

    private fun cardBg(fill: String = "#131F33", stroke: String = "#243349", radiusDp: Int = 14): GradientDrawable =
        GradientDrawable().apply {
            setColor(Color.parseColor(fill))
            setStroke(dp(1), Color.parseColor(stroke))
            cornerRadius = dp(radiusDp).toFloat()
        }

    private fun pillBg(fill: String, stroke: String): GradientDrawable =
        GradientDrawable().apply {
            setColor(Color.parseColor(fill))
            setStroke(dp(1), Color.parseColor(stroke))
            cornerRadius = dp(99).toFloat()
        }

    private fun buildUi() {
        val scroll = ScrollView(this).apply {
            setBackgroundColor(Color.parseColor("#0B1220"))
            isFillViewport = true
        }
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(16), dp(16), dp(28))
        }

        // 顶栏
        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 0, 0, dp(14))
        }
        val btnBack = TextView(this).apply {
            text = "← 返回"
            textSize = 13f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#B8C5D6"))
            background = cardBg("#111C2E", "#243349", 8)
            setPadding(dp(10), dp(6), dp(10), dp(6))
            setOnClickListener { finish() }
        }
        val title = TextView(this).apply {
            text = "⚡ 引闪器管理"
            textSize = 18f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#F1F5F9"))
            setPadding(dp(10), 0, 0, 0)
        }
        tvConnBadge = TextView(this).apply {
            text = "○ 未连接"
            textSize = 12f
            typeface = Typeface.DEFAULT_BOLD
            setPadding(dp(12), dp(6), dp(12), dp(6))
            background = pillBg("#082F49", "#00D4FF")
            setTextColor(Color.parseColor("#38BDF8"))
        }
        topBar.addView(btnBack)
        topBar.addView(title, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        topBar.addView(tvConnBadge)
        root.addView(topBar)

        // 卡片 1：连接管理
        val connCard = makeCard("① 引闪器连接（支持自动检测热插拔）")
        val modeTabs = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            background = cardBg("#0F1A2B", "#243349", 10)
            setPadding(dp(4), dp(4), dp(4), dp(4))
        }
        tabX3 = TextView(this).apply {
            text = "⚡ X3 (Type-C)"
            textSize = 13f
            gravity = Gravity.CENTER
            setPadding(dp(8), dp(10), dp(8), dp(10))
            setOnClickListener { selectMode(DeviceMode.X3_USB) }
        }
        tabX3Pro = TextView(this).apply {
            text = "📶 X3 Pro (BLE)"
            textSize = 13f
            gravity = Gravity.CENTER
            setPadding(dp(8), dp(10), dp(8), dp(10))
            setOnClickListener { selectMode(DeviceMode.X3PRO_BLE) }
        }
        modeTabs.addView(tabX3, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        modeTabs.addView(tabX3Pro, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        connCard.addView(modeTabs)

        bleCodeBox = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, dp(10), 0, 0)
        }
        bleCodeBox.addView(TextView(this).apply {
            text = "6位蓝牙密码："
            textSize = 13f
            setTextColor(Color.parseColor("#B8C5D6"))
        })
        etBleCode = EditText(this).apply {
            inputType = InputType.TYPE_CLASS_NUMBER
            setText(Prefs.getBleCode(this@TriggerManageActivity))
            setTextColor(Color.WHITE)
            textSize = 14f
            background = cardBg("#0F1A2B", "#344663", 8)
            setPadding(dp(12), dp(8), dp(12), dp(8))
        }
        bleCodeBox.addView(etBleCode, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        connCard.addView(bleCodeBox)

        tvConnDetail = TextView(this).apply {
            text = TriggerHub.lastStatus
            textSize = 12f
            setTextColor(Color.parseColor("#94A3B8"))
            setPadding(dp(2), dp(10), dp(2), dp(10))
        }
        connCard.addView(tvConnDetail)

        val btnRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val btnConnect = makeActionBtn("手动连接", "#00D4FF", "#050A14") {
            if (selectedMode == DeviceMode.X3_USB) {
                TriggerHub.switchTo(X3UsbTransport(applicationContext))
            } else {
                if (!ensureBlePermissions()) return@makeActionBtn
                val code = etBleCode.text.toString().trim().padStart(6, '0').take(6)
                Prefs.setBleCode(this, code)
                TriggerHub.switchTo(X3ProBleTransport(applicationContext, code))
            }
        }
        val btnTest = makeActionBtn("⚡ 试闪", "#1C2A40", "#F1F5F9") {
            val ok = TriggerHub.fire(1)
            Toast.makeText(this, if (ok) "⚡ 引闪已触发" else "请先连接引闪器", Toast.LENGTH_SHORT).show()
        }
        val btnUsbDiag = makeActionBtn("🔍 USB诊断", "#1C2A40", "#38BDF8") {
            tvConnDetail.text = X3UsbTransport(applicationContext).inspectUsbBus()
        }
        btnRow.addView(btnConnect, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.2f).apply { marginEnd = dp(8) })
        btnRow.addView(btnTest, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.9f).apply { marginEnd = dp(8) })
        btnRow.addView(btnUsbDiag, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f))
        connCard.addView(btnRow)
        root.addView(connCard)

        // 卡片 2：权限检查
        val permCard = makeCard("② 系统权限检查")
        tvPermOverlay = makePermRow(permCard, "悬浮窗覆盖权限", "去授权") {
            if (!Settings.canDrawOverlays(this)) {
                startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
            } else Toast.makeText(this, "已开启", Toast.LENGTH_SHORT).show()
        }
        tvPermAcc = makePermRow(permCard, "无障碍快门联动", "去开启") {
            startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
        }
        tvPermMedia = makePermRow(permCard, "相册读写权限 (测光/保存)", "去授权") {
            requestMediaPermission()
        }
        permCard.addView(TextView(this).apply {
            text = "💡 OPPO / 一加手机：请在系统设置开启「OTG 连接」，并在应用信息右上角「允许受限设置」后再开无障碍。"
            textSize = 11.5f
            setTextColor(Color.parseColor("#94A3B8"))
            setPadding(0, dp(8), 0, 0)
        })
        root.addView(permCard)

        // 卡片 3：同步延迟状态
        val syncCard = makeCard("③ 闪光同步延迟与自动监测")
        val syncTop = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        tvDelaySummary = TextView(this).apply {
            textSize = 15f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#F1F5F9"))
        }
        tvAutoToggle = TextView(this).apply {
            textSize = 12f
            typeface = Typeface.DEFAULT_BOLD
            setPadding(dp(12), dp(6), dp(12), dp(6))
            setOnClickListener {
                Prefs.setAutoMonitorEnabled(this@TriggerManageActivity, !Prefs.isAutoMonitorEnabled(this@TriggerManageActivity))
                refreshDashboard()
            }
        }
        syncTop.addView(tvDelaySummary, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        syncTop.addView(tvAutoToggle)
        syncCard.addView(syncTop)

        tvLastCalib = TextView(this).apply {
            textSize = 12f
            setTextColor(Color.parseColor("#94A3B8"))
            setPadding(0, dp(8), 0, 0)
        }
        syncCard.addView(tvLastCalib)
        root.addView(syncCard)

        // 快捷启动悬浮窗
        val btnLaunch = makeActionBtn("📷 启动悬浮窗并进入原厂相机", "#00D4FF", "#050A14") {
            if (!Settings.canDrawOverlays(this)) {
                Toast.makeText(this, "请先授予悬浮窗权限", Toast.LENGTH_SHORT).show()
                return@makeActionBtn
            }
            ContextCompat.startForegroundService(this, Intent(this, FloatingTriggerService::class.java))
            runCatching { startActivity(Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA)) }
        }.apply {
            textSize = 15f
            setPadding(dp(14), dp(14), dp(14), dp(14))
        }
        root.addView(btnLaunch)

        scroll.addView(root)
        setContentView(scroll)
        selectMode(selectedMode)
    }

    private fun makeCard(title: String): LinearLayout {
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = cardBg()
            setPadding(dp(14), dp(12), dp(14), dp(14))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(12) }
        }
        card.addView(TextView(this).apply {
            text = title
            textSize = 13.5f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#F1F5F9"))
            setPadding(0, 0, 0, dp(10))
        })
        return card
    }

    private fun makePermRow(parent: LinearLayout, label: String, btnText: String, onClick: () -> Unit): TextView {
        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, dp(5), 0, dp(5))
        }
        val tv = TextView(this).apply {
            text = label
            textSize = 13f
            setTextColor(Color.parseColor("#B8C5D6"))
        }
        val btn = TextView(this).apply {
            text = btnText
            textSize = 12f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#00D4FF"))
            background = pillBg("#082F49", "#00D4FF")
            setPadding(dp(12), dp(5), dp(12), dp(5))
            setOnClickListener { onClick() }
        }
        row.addView(tv, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        row.addView(btn)
        parent.addView(row)
        return tv
    }

    private fun makeActionBtn(label: String, bgHex: String, fgHex: String, onClick: () -> Unit): TextView =
        TextView(this).apply {
            text = label
            textSize = 13.5f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setTextColor(Color.parseColor(fgHex))
            background = GradientDrawable().apply {
                setColor(Color.parseColor(bgHex))
                cornerRadius = dp(11).toFloat()
            }
            setPadding(dp(12), dp(11), dp(12), dp(11))
            setOnClickListener { onClick() }
        }

    private fun selectMode(mode: DeviceMode) {
        selectedMode = mode
        Prefs.setMode(this, mode)
        val isUsb = mode == DeviceMode.X3_USB
        tabX3.background = if (isUsb) cardBg("#0C3550", "#00D4FF", 8) else null
        tabX3.setTextColor(Color.parseColor(if (isUsb) "#00D4FF" else "#94A3B8"))
        tabX3.typeface = if (isUsb) Typeface.DEFAULT_BOLD else Typeface.DEFAULT

        tabX3Pro.background = if (!isUsb) cardBg("#0C3550", "#00D4FF", 8) else null
        tabX3Pro.setTextColor(Color.parseColor(if (!isUsb) "#00D4FF" else "#94A3B8"))
        tabX3Pro.typeface = if (!isUsb) Typeface.DEFAULT_BOLD else Typeface.DEFAULT

        bleCodeBox.visibility = if (isUsb) View.GONE else View.VISIBLE
    }

    private fun refreshDashboard() {
        val hasOverlay = Settings.canDrawOverlays(this)
        val hasAcc = ShutterAccessibilityService.isRunning()
        val hasMedia = hasMediaPermission()

        tvPermOverlay.text = (if (hasOverlay) "✅ " else "⭕ ") + "悬浮窗覆盖权限"
        tvPermOverlay.setTextColor(Color.parseColor(if (hasOverlay) "#34D399" else "#B8C5D6"))

        tvPermAcc.text = (if (hasAcc) "✅ " else "⭕ ") + "无障碍快门联动"
        tvPermAcc.setTextColor(Color.parseColor(if (hasAcc) "#34D399" else "#B8C5D6"))

        tvPermMedia.text = (if (hasMedia) "✅ " else "⭕ ") + "相册读写权限 (测光/保存)"
        tvPermMedia.setTextColor(Color.parseColor(if (hasMedia) "#34D399" else "#B8C5D6"))

        val d = Prefs.getDelayMs(this)
        val autoOn = Prefs.isAutoMonitorEnabled(this)
        tvDelaySummary.text = "当前同步延迟：Δt = ${d} ms"
        tvAutoToggle.text = if (autoOn) "自动纠偏: 开" else "自动纠偏: 关"
        tvAutoToggle.setTextColor(Color.parseColor(if (autoOn) "#34D399" else "#94A3B8"))
        tvAutoToggle.background = pillBg(
            if (autoOn) "#0F2E24" else "#1C2A40",
            if (autoOn) "#34D399" else "#344663"
        )
        tvLastCalib.text = Prefs.getLastCalibSummary(this)
    }

    private fun hasMediaPermission(): Boolean {
        val perm = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            Manifest.permission.READ_MEDIA_IMAGES
        } else {
            Manifest.permission.READ_EXTERNAL_STORAGE
        }
        return ContextCompat.checkSelfPermission(this, perm) == PackageManager.PERMISSION_GRANTED
    }

    private fun requestMediaPermission() {
        val perm = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            Manifest.permission.READ_MEDIA_IMAGES
        } else {
            Manifest.permission.READ_EXTERNAL_STORAGE
        }
        ActivityCompat.requestPermissions(this, arrayOf(perm), 2002)
    }

    private fun ensureBlePermissions(): Boolean {
        val perms = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            arrayOf(Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT)
        } else {
            arrayOf(Manifest.permission.ACCESS_FINE_LOCATION)
        }
        val missing = perms.filter {
            ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED
        }
        if (missing.isNotEmpty()) {
            ActivityCompat.requestPermissions(this, missing.toTypedArray(), 2001)
            return false
        }
        return true
    }
}
