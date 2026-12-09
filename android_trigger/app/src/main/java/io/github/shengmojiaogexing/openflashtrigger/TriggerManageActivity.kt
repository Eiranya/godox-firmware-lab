package io.github.shengmojiaogexing.openflashtrigger

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.MediaStore
import android.provider.Settings
import android.text.InputType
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
 * 独立引闪器管理台（赛博朋克风格 · 零 Emoji · 全 Vector SVG · 零冗长文字）
 */
class TriggerManageActivity : AppCompatActivity() {

    private var selectedMode: DeviceMode = DeviceMode.X3_USB

    private lateinit var tvStatusTag: TextView
    private lateinit var tvDiagLine: TextView
    private lateinit var tabUsb: LinearLayout
    private lateinit var tabBle: LinearLayout
    private lateinit var bleRow: LinearLayout
    private lateinit var etBleCode: EditText

    private lateinit var permOverlayCard: LinearLayout
    private lateinit var permAccCard: LinearLayout
    private lateinit var permMediaCard: LinearLayout
    private lateinit var tvDelayVal: TextView
    private lateinit var chipAuto: LinearLayout
    private lateinit var chipDouble: LinearLayout

    private val statusListener: (String, Boolean) -> Unit = { msg, ok ->
        runOnUiThread {
            tvStatusTag.text = when {
                ok && TriggerHub.mirrorActive -> "2WAY ON"
                ok -> "ONLINE"
                else -> "OFFLINE"
            }
            tvStatusTag.setTextColor(Color.parseColor(if (ok) CyberUi.GREEN else CyberUi.SUBTEXT))
            val mirrorTail = if (TriggerHub.mirrorActive) " · ${LightSynergyEngine.lastMirrorLog}" else ""
            tvDiagLine.text = msg + mirrorTail
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        window.statusBarColor = Color.parseColor(CyberUi.BG)
        window.navigationBarColor = Color.parseColor(CyberUi.BG)
        selectedMode = Prefs.getMode(this)
        buildUi()
        TriggerHub.addListener(statusListener)
        TriggerHub.autoDetectAndConnect(this)
    }

    override fun onResume() {
        super.onResume()
        TriggerHub.autoDetectAndConnect(this)
        refreshState()
    }

    override fun onDestroy() {
        TriggerHub.removeListener(statusListener)
        super.onDestroy()
    }

    private fun buildUi() {
        val scroll = ScrollView(this).apply {
            setBackgroundColor(Color.parseColor(CyberUi.BG))
            isFillViewport = true
        }
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(CyberUi.dp(16), CyberUi.dp(16), CyberUi.dp(16), CyberUi.dp(24))
        }

        // 顶栏
        val top = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 0, 0, CyberUi.dp(16))
        }
        top.addView(CyberUi.iconBtn(this, R.drawable.ic_cyber_back, CyberUi.TEXT) { finish() })
        top.addView(TextView(this).apply {
            text = "TRIGGER"
            textSize = 18f
            letterSpacing = 0.14f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.TEXT))
            setPadding(CyberUi.dp(12), 0, 0, 0)
        }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        tvStatusTag = TextView(this).apply {
            text = "OFFLINE"
            textSize = 11.5f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.SUBTEXT))
            background = CyberUi.box(this@TriggerManageActivity, CyberUi.SURFACE, CyberUi.BORDER, 8)
            setPadding(CyberUi.dp(10), CyberUi.dp(5), CyberUi.dp(10), CyberUi.dp(5))
        }
        top.addView(tvStatusTag)
        root.addView(top)

        // ==================== 模块 1：硬件通道 ====================
        val connBox = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = CyberUi.box(this@TriggerManageActivity, CyberUi.SURFACE, CyberUi.BORDER, 14)
            setPadding(CyberUi.dp(14), CyberUi.dp(14), CyberUi.dp(14), CyberUi.dp(14))
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = CyberUi.dp(12)
            }
        }
        val seg = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            background = CyberUi.box(this@TriggerManageActivity, CyberUi.BG, CyberUi.BORDER, 10)
            setPadding(CyberUi.dp(4), CyberUi.dp(4), CyberUi.dp(4), CyberUi.dp(4))
        }
        tabUsb = CyberUi.chip(this, "TYPE-C USB", R.drawable.ic_cyber_usb, CyberUi.BG, CyberUi.BG, CyberUi.SUBTEXT, true) {
            selectMode(DeviceMode.X3_USB)
        }.apply { gravity = Gravity.CENTER }
        tabBle = CyberUi.chip(this, "BLE 无线", R.drawable.ic_cyber_ble, CyberUi.BG, CyberUi.BG, CyberUi.SUBTEXT, true) {
            selectMode(DeviceMode.X3PRO_BLE)
        }.apply { gravity = Gravity.CENTER }
        seg.addView(tabUsb, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        seg.addView(tabBle, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        connBox.addView(seg)

        bleRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, CyberUi.dp(10), 0, 0)
        }
        bleRow.addView(TextView(this).apply {
            text = "PIN"
            textSize = 12f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.SUBTEXT))
            setPadding(0, 0, CyberUi.dp(10), 0)
        })
        etBleCode = EditText(this).apply {
            inputType = InputType.TYPE_CLASS_NUMBER
            setText(Prefs.getBleCode(this@TriggerManageActivity))
            setTextColor(Color.WHITE)
            typeface = Typeface.MONOSPACE
            textSize = 14f
            background = CyberUi.box(this@TriggerManageActivity, CyberUi.BG, CyberUi.BORDER, 8)
            setPadding(CyberUi.dp(12), CyberUi.dp(8), CyberUi.dp(12), CyberUi.dp(8))
        }
        bleRow.addView(etBleCode, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        connBox.addView(bleRow)

        tvDiagLine = TextView(this).apply {
            text = TriggerHub.lastStatus
            textSize = 11.5f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.SUBTEXT))
            setPadding(0, CyberUi.dp(10), 0, CyberUi.dp(10))
        }
        connBox.addView(tvDiagLine)

        val actRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val bConn = CyberUi.neonButton(this, "连接", R.drawable.ic_cyber_bolt) {
            if (selectedMode == DeviceMode.X3_USB) {
                TriggerHub.switchTo(X3UsbTransport(applicationContext))
            } else {
                if (!ensureBlePermissions()) return@neonButton
                val code = etBleCode.text.toString().trim().padStart(6, '0').take(6)
                Prefs.setBleCode(this, code)
                TriggerHub.switchTo(X3ProBleTransport(applicationContext, code))
            }
        }
        val bTest = CyberUi.chip(this, "TEST", R.drawable.ic_cyber_bolt, CyberUi.SURFACE_ALT, CyberUi.BORDER, CyberUi.TEXT, true) {
            val ok = TriggerHub.fire(1)
            tvDiagLine.text = if (ok) "FIRE TX OK" else "NOT CONNECTED"
        }.apply { gravity = Gravity.CENTER }
        val bScan = CyberUi.chip(this, "USB", R.drawable.ic_cyber_usb, CyberUi.SURFACE_ALT, CyberUi.BORDER, CyberUi.CYAN, true) {
            tvDiagLine.text = X3UsbTransport(applicationContext).inspectUsbBus()
        }.apply { gravity = Gravity.CENTER }
        actRow.addView(bConn, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.3f).apply { marginEnd = CyberUi.dp(8) })
        actRow.addView(bTest, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.85f).apply { marginEnd = CyberUi.dp(8) })
        actRow.addView(bScan, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.85f))
        connBox.addView(actRow)
        root.addView(connBox)

        // ==================== 模块 2：三项权限矩阵 ====================
        val permGrid = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = CyberUi.dp(12)
            }
        }
        permOverlayCard = makePermTile("悬浮窗") {
            if (!Settings.canDrawOverlays(this)) {
                startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
            }
        }
        permAccCard = makePermTile("无障碍") {
            startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
        }
        permMediaCard = makePermTile("相册") {
            requestMediaPermission()
        }
        permGrid.addView(permOverlayCard, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = CyberUi.dp(8) })
        permGrid.addView(permAccCard, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = CyberUi.dp(8) })
        permGrid.addView(permMediaCard, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        root.addView(permGrid)

        // ==================== 模块 3：同步延迟台 ====================
        val syncBox = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = CyberUi.box(this@TriggerManageActivity, CyberUi.SURFACE, CyberUi.BORDER, 14)
            setPadding(CyberUi.dp(14), CyberUi.dp(14), CyberUi.dp(14), CyberUi.dp(14))
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = CyberUi.dp(14)
            }
        }
        val syncHead = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 0, 0, CyberUi.dp(10))
        }
        tvDelayVal = TextView(this).apply {
            text = "120 ms"
            textSize = 24f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.CYAN))
        }
        chipAuto = CyberUi.chip(this, "AUTO", R.drawable.ic_cyber_radar, CyberUi.SURFACE_ALT, CyberUi.BORDER, CyberUi.SUBTEXT, true) {
            Prefs.setAutoMonitorEnabled(this, !Prefs.isAutoMonitorEnabled(this))
            refreshState()
        }
        chipDouble = CyberUi.chip(this, "2X", R.drawable.ic_cyber_bolt, CyberUi.SURFACE_ALT, CyberUi.BORDER, CyberUi.SUBTEXT, true) {
            Prefs.setDoubleFlashEnabled(this, !Prefs.isDoubleFlashEnabled(this))
            refreshState()
        }
        syncHead.addView(tvDelayVal, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        syncHead.addView(chipAuto, LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginEnd = CyberUi.dp(6) })
        syncHead.addView(chipDouble)
        syncBox.addView(syncHead)

        val stepRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        listOf(-50, -10, 10, 50).forEachIndexed { idx, delta ->
            val lbl = if (delta > 0) "+$delta" else "$delta"
            val c = CyberUi.chip(this, lbl, null, CyberUi.BG, CyberUi.BORDER, CyberUi.TEXT, true) {
                Prefs.setDelayMs(this, Prefs.getDelayMs(this) + delta)
                refreshState()
            }.apply { gravity = Gravity.CENTER }
            stepRow.addView(c, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
                if (idx < 3) marginEnd = CyberUi.dp(6)
            })
        }
        syncBox.addView(stepRow)
        root.addView(syncBox)

        // 底部直达行：启动悬浮窗 + 灯光协同中控台
        val footRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val btnFloat = CyberUi.neonButton(this, "启动悬浮窗", R.drawable.ic_cyber_camera, CyberUi.ACCENT, CyberUi.BLUE, CyberUi.BG) {
            if (!Settings.canDrawOverlays(this)) {
                Toast.makeText(this, "请先开启悬浮窗", Toast.LENGTH_SHORT).show()
                return@neonButton
            }
            ContextCompat.startForegroundService(this, Intent(this, FloatingTriggerService::class.java))
            runCatching { startActivity(Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA)) }
        }
        val btnLight = CyberUi.chip(this, "灯光协同", R.drawable.ic_aurora_layers, CyberUi.SURFACE, CyberUi.ACCENT, CyberUi.CYAN, false) {
            startActivity(Intent(this, LightStudioActivity::class.java))
        }.apply { gravity = Gravity.CENTER }
        footRow.addView(btnFloat, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.3f).apply { marginEnd = CyberUi.dp(8) })
        footRow.addView(btnLight, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 0.9f))
        root.addView(footRow)

        scroll.addView(root)
        setContentView(scroll)
        selectMode(selectedMode)
    }

    private fun makePermTile(title: String, onClick: () -> Unit): LinearLayout =
        LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            background = CyberUi.box(this@TriggerManageActivity, CyberUi.SURFACE, CyberUi.BORDER, 12)
            setPadding(CyberUi.dp(8), CyberUi.dp(12), CyberUi.dp(8), CyberUi.dp(12))
            addView(CyberUi.icon(this@TriggerManageActivity, R.drawable.ic_cyber_check, 18, CyberUi.MUTED))
            addView(TextView(this@TriggerManageActivity).apply {
                text = title
                textSize = 12f
                typeface = Typeface.DEFAULT_BOLD
                setTextColor(Color.parseColor(CyberUi.SUBTEXT))
                setPadding(0, CyberUi.dp(6), 0, 0)
            })
            setOnClickListener { onClick() }
        }

    private fun stylePermTile(tile: LinearLayout, granted: Boolean) {
        tile.background = CyberUi.box(
            this,
            if (granted) "#08241C" else CyberUi.SURFACE,
            if (granted) CyberUi.GREEN else CyberUi.BORDER,
            12
        )
        val iv = tile.getChildAt(0) as android.widget.ImageView
        iv.setColorFilter(Color.parseColor(if (granted) CyberUi.GREEN else CyberUi.MUTED))
        val tv = tile.getChildAt(1) as TextView
        tv.setTextColor(Color.parseColor(if (granted) CyberUi.GREEN else CyberUi.SUBTEXT))
    }

    private fun selectMode(mode: DeviceMode) {
        selectedMode = mode
        Prefs.setMode(this, mode)
        val usb = mode == DeviceMode.X3_USB
        tabUsb.background = CyberUi.box(this, if (usb) "#0A2A3D" else CyberUi.BG, if (usb) CyberUi.CYAN else CyberUi.BG, 8)
        tabBle.background = CyberUi.box(this, if (!usb) "#0A2A3D" else CyberUi.BG, if (!usb) CyberUi.CYAN else CyberUi.BG, 8)
        bleRow.visibility = if (usb) View.GONE else View.VISIBLE
    }

    private fun refreshState() {
        val ov = Settings.canDrawOverlays(this)
        val ac = ShutterAccessibilityService.isRunning()
        val perm = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            Manifest.permission.READ_MEDIA_IMAGES
        } else Manifest.permission.READ_EXTERNAL_STORAGE
        val md = ContextCompat.checkSelfPermission(this, perm) == PackageManager.PERMISSION_GRANTED
        stylePermTile(permOverlayCard, ov)
        stylePermTile(permAccCard, ac)
        stylePermTile(permMediaCard, md)

        tvDelayVal.text = "${Prefs.getDelayMs(this)} ms"
        val autoOn = Prefs.isAutoMonitorEnabled(this)
        val dblOn = Prefs.isDoubleFlashEnabled(this)
        chipAuto.background = CyberUi.box(this, if (autoOn) "#08241C" else CyberUi.SURFACE_ALT, if (autoOn) CyberUi.GREEN else CyberUi.BORDER, 9)
        chipDouble.background = CyberUi.box(this, if (dblOn) "#2A0E2C" else CyberUi.SURFACE_ALT, if (dblOn) CyberUi.MAGENTA else CyberUi.BORDER, 9)
    }

    private fun requestMediaPermission() {
        val perm = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            Manifest.permission.READ_MEDIA_IMAGES
        } else Manifest.permission.READ_EXTERNAL_STORAGE
        ActivityCompat.requestPermissions(this, arrayOf(perm), 2002)
    }

    private fun ensureBlePermissions(): Boolean {
        val perms = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            arrayOf(Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT)
        } else arrayOf(Manifest.permission.ACCESS_FINE_LOCATION)
        val missing = perms.filter { ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED }
        if (missing.isNotEmpty()) {
            ActivityCompat.requestPermissions(this, missing.toTypedArray(), 2001)
            return false
        }
        return true
    }
}
