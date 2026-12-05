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
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat

/**
 * 神牛 X3 / X3 Pro 悬浮引闪器 v1.1.0 暗黑琥珀金主控台：
 * - 清晰卡片式布局：设备连接 / 权限就绪检查 / 闪光延迟自动监测 / 一键启动悬浮窗
 * - 自动监测相册权限申请，配合悬浮窗「✨ 测延迟」和实时自动纠偏闭环使用
 */
class MainActivity : AppCompatActivity() {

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
            tvConnBadge.setTextColor(Color.parseColor(if (ok) "#4ADE80" else "#FBBF24"))
            tvConnBadge.background = pillBg(if (ok) "#14532D" else "#3B2809", if (ok) "#22C55E" else "#F59E0B")
            tvConnDetail.text = msg
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = Color.parseColor("#0B0D12")
        window.navigationBarColor = Color.parseColor("#0B0D12")
        selectedMode = Prefs.getMode(this)
        buildUi()
        TriggerHub.addListener(statusListener)
        handleUsbIntent(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleUsbIntent(intent)
    }

    override fun onResume() {
        super.onResume()
        refreshDashboard()
    }

    override fun onDestroy() {
        TriggerHub.removeListener(statusListener)
        super.onDestroy()
    }

    private fun handleUsbIntent(intent: Intent?) {
        if (intent?.action == android.hardware.usb.UsbManager.ACTION_USB_DEVICE_ATTACHED) {
            selectMode(DeviceMode.X3_USB)
            TriggerHub.switchTo(X3UsbTransport(applicationContext))
        }
    }

    private fun dp(v: Int): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v.toFloat(), resources.displayMetrics).toInt()

    private fun cardBg(fill: String = "#141821", stroke: String = "#232A38", radiusDp: Int = 16): GradientDrawable =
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
            setBackgroundColor(Color.parseColor("#0B0D12"))
            isFillViewport = true
        }
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(20), dp(16), dp(28))
        }

        // ==================== 顶部品牌与状态栏 ====================
        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(2), 0, dp(2), dp(14))
        }
        val titleCol = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        titleCol.addView(TextView(this).apply {
            text = "GODOX · X3 STUDIO"
            textSize = 11f
            letterSpacing = 0.14f
            setTextColor(Color.parseColor("#F59E0B"))
            typeface = Typeface.DEFAULT_BOLD
        })
        titleCol.addView(TextView(this).apply {
            text = "悬浮引闪器 & 自动同步"
            textSize = 21f
            setTextColor(Color.parseColor("#F8FAFC"))
            typeface = Typeface.DEFAULT_BOLD
        })
        tvConnBadge = TextView(this).apply {
            text = "○ 未连接"
            textSize = 12f
            typeface = Typeface.DEFAULT_BOLD
            setPadding(dp(12), dp(6), dp(12), dp(6))
            background = pillBg("#3B2809", "#F59E0B")
            setTextColor(Color.parseColor("#FBBF24"))
        }
        topBar.addView(titleCol, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        topBar.addView(tvConnBadge)
        root.addView(topBar)

        // ==================== 卡片 1：引闪器连接 ====================
        val connCard = makeCard("① 引闪器连接（兼容 X3 / X3 Pro）")
        val modeTabs = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            background = cardBg("#0D1017", "#232A38", 12)
            setPadding(dp(4), dp(4), dp(4), dp(4))
        }
        tabX3 = TextView(this).apply {
            text = "⚡ X3 (Type-C 有线)"
            textSize = 13f
            gravity = Gravity.CENTER
            setPadding(dp(8), dp(10), dp(8), dp(10))
            setOnClickListener { selectMode(DeviceMode.X3_USB) }
        }
        tabX3Pro = TextView(this).apply {
            text = "📶 X3 Pro (BLE 蓝牙)"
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
            setTextColor(Color.parseColor("#CBD5E1"))
        })
        etBleCode = EditText(this).apply {
            inputType = InputType.TYPE_CLASS_NUMBER
            setText(Prefs.getBleCode(this@MainActivity))
            setTextColor(Color.WHITE)
            textSize = 14f
            background = cardBg("#0D1017", "#334155", 8)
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
        val btnConnect = makeActionBtn("连接引闪器", "#F59E0B", "#0B0D12") {
            if (selectedMode == DeviceMode.X3_USB) {
                TriggerHub.switchTo(X3UsbTransport(applicationContext))
            } else {
                if (!ensureBlePermissions()) return@makeActionBtn
                val code = etBleCode.text.toString().trim().padStart(6, '0').take(6)
                Prefs.setBleCode(this, code)
                TriggerHub.switchTo(X3ProBleTransport(applicationContext, code))
            }
        }
        val btnTest = makeActionBtn("⚡ 试闪", "#1E293B", "#F8FAFC") {
            val ok = TriggerHub.fire(1)
            Toast.makeText(this, if (ok) "⚡ 引闪已触发" else "请先连接引闪器", Toast.LENGTH_SHORT).show()
        }
        val btnUsbDiag = makeActionBtn("🔍 USB诊断", "#1E293B", "#93C5FD") {
            tvConnDetail.text = X3UsbTransport(applicationContext).inspectUsbBus()
        }
        btnRow.addView(btnConnect, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.3f).apply { marginEnd = dp(8) })
        btnRow.addView(btnTest, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.85f).apply { marginEnd = dp(8) })
        btnRow.addView(btnUsbDiag, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.95f))
        connCard.addView(btnRow)
        root.addView(connCard)

        // ==================== 卡片 2：权限与系统就绪检查 ====================
        val permCard = makeCard("② 权限与系统就绪检查")
        tvPermOverlay = makePermRow(permCard, "悬浮窗覆盖权限", "去授权") {
            if (!Settings.canDrawOverlays(this)) {
                startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
            } else {
                Toast.makeText(this, "悬浮窗权限已就绪", Toast.LENGTH_SHORT).show()
            }
        }
        tvPermAcc = makePermRow(permCard, "无障碍快门联动", "去开启") {
            startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
        }
        tvPermMedia = makePermRow(permCard, "相册测光权限 (自动监测延迟)", "去授权") {
            requestMediaPermission()
        }
        permCard.addView(TextView(this).apply {
            text = "💡 OPPO / 一加手机提示：请先在「设置 → 系统设置 → OTG 连接」打开 OTG，并在应用信息右上角「允许受限设置」后再开无障碍。"
            textSize = 11.5f
            setTextColor(Color.parseColor("#94A3B8"))
            setPadding(0, dp(8), 0, 0)
        })
        root.addView(permCard)

        // ==================== 卡片 3：自动监测与同步延迟 ====================
        val syncCard = makeCard("③ 闪光延迟自动监测与校准")
        val syncTop = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        tvDelaySummary = TextView(this).apply {
            textSize = 15f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#F8FAFC"))
        }
        tvAutoToggle = TextView(this).apply {
            textSize = 12f
            typeface = Typeface.DEFAULT_BOLD
            setPadding(dp(12), dp(6), dp(12), dp(6))
            setOnClickListener {
                val next = !Prefs.isAutoMonitorEnabled(this@MainActivity)
                Prefs.setAutoMonitorEnabled(this@MainActivity, next)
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

        // ==================== 主行动按钮：启动悬浮窗并打开原厂相机 ====================
        val btnLaunch = makeActionBtn("🚀 启动悬浮窗并打开原厂相机", "#F59E0B", "#0B0D12") {
            if (!Settings.canDrawOverlays(this)) {
                Toast.makeText(this, "请先授予「悬浮窗覆盖权限」", Toast.LENGTH_SHORT).show()
                return@makeActionBtn
            }
            val svc = Intent(this, FloatingTriggerService::class.java)
            ContextCompat.startForegroundService(this, svc)
            runCatching { startActivity(Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA)) }
        }.apply {
            textSize = 16f
            setPadding(dp(16), dp(15), dp(16), dp(15))
        }
        root.addView(btnLaunch, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            topMargin = dp(4)
            bottomMargin = dp(12)
        })

        // 底部精简拍摄贴士
        root.addView(TextView(this).apply {
            text = "原厂相机专业模式推荐：快门 1/15s~1/30s · 手动对焦 MF · ISO 50~100 · 打开悬浮窗点「✨ 测延迟」即可自动找到并锁定最佳 Δt。"
            textSize = 11.5f
            gravity = Gravity.CENTER
            setTextColor(Color.parseColor("#64748B"))
        })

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
            setTextColor(Color.parseColor("#E2E8F0"))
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
            setTextColor(Color.parseColor("#CBD5E1"))
        }
        val btn = TextView(this).apply {
            text = btnText
            textSize = 12f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#F59E0B"))
            background = pillBg("#261D0D", "#78490A")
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
                cornerRadius = dp(12).toFloat()
            }
            setPadding(dp(12), dp(11), dp(12), dp(11))
            setOnClickListener { onClick() }
        }

    private fun selectMode(mode: DeviceMode) {
        selectedMode = mode
        Prefs.setMode(this, mode)
        val isUsb = mode == DeviceMode.X3_USB
        tabX3.background = if (isUsb) cardBg("#2B1F09", "#F59E0B", 9) else null
        tabX3.setTextColor(Color.parseColor(if (isUsb) "#FBBF24" else "#94A3B8"))
        tabX3.typeface = if (isUsb) Typeface.DEFAULT_BOLD else Typeface.DEFAULT

        tabX3Pro.background = if (!isUsb) cardBg("#10243E", "#38BDF8", 9) else null
        tabX3Pro.setTextColor(Color.parseColor(if (!isUsb) "#7DD3FC" else "#94A3B8"))
        tabX3Pro.typeface = if (!isUsb) Typeface.DEFAULT_BOLD else Typeface.DEFAULT

        bleCodeBox.visibility = if (isUsb) View.GONE else View.VISIBLE
    }

    private fun refreshDashboard() {
        val hasOverlay = Settings.canDrawOverlays(this)
        val hasAcc = ShutterAccessibilityService.isRunning()
        val hasMedia = hasMediaPermission()

        tvPermOverlay.text = (if (hasOverlay) "✅ " else "⭕ ") + "悬浮窗覆盖权限"
        tvPermOverlay.setTextColor(Color.parseColor(if (hasOverlay) "#4ADE80" else "#CBD5E1"))

        tvPermAcc.text = (if (hasAcc) "✅ " else "⭕ ") + "无障碍快门联动"
        tvPermAcc.setTextColor(Color.parseColor(if (hasAcc) "#4ADE80" else "#CBD5E1"))

        tvPermMedia.text = (if (hasMedia) "✅ " else "⭕ ") + "相册测光权限 (自动监测延迟)"
        tvPermMedia.setTextColor(Color.parseColor(if (hasMedia) "#4ADE80" else "#CBD5E1"))

        val d = Prefs.getDelayMs(this)
        val autoOn = Prefs.isAutoMonitorEnabled(this)
        tvDelaySummary.text = "当前同步延迟：Δt = ${d} ms"
        tvAutoToggle.text = if (autoOn) "自动纠偏: 开" else "自动纠偏: 关"
        tvAutoToggle.setTextColor(Color.parseColor(if (autoOn) "#4ADE80" else "#94A3B8"))
        tvAutoToggle.background = pillBg(
            if (autoOn) "#14532D" else "#1E293B",
            if (autoOn) "#22C55E" else "#475569"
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
