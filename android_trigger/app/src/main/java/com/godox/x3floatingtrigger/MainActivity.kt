package com.godox.x3floatingtrigger

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.os.Build
import android.os.Bundle
import android.provider.MediaStore
import android.provider.Settings
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat

/**
 * 赛博朋克极简主中枢（零 Emoji · 全 Vector SVG · 零冗余说明）：
 * - 顶栏：品牌 + 实时引闪器连接状态胶囊
 * - 主区：SHOOT 去拍摄 / RETOUCH 幻梦 AI 修图
 * - 底栏：TRIGGER 独立引闪管理 + 三项权限状态灯
 */
class MainActivity : AppCompatActivity() {

    private lateinit var connDot: View
    private lateinit var tvConnLabel: TextView
    private lateinit var tvDelayReadout: TextView
    private lateinit var dotOverlay: View
    private lateinit var dotAcc: View
    private lateinit var dotMedia: View

    private val statusListener: (String, Boolean) -> Unit = { msg, ok ->
        runOnUiThread {
            val label = when {
                ok && msg.contains("X3 Pro", ignoreCase = true) -> "X3PRO BLE"
                ok && msg.contains("X3", ignoreCase = true) -> "X3 USB"
                else -> "OFFLINE"
            }
            tvConnLabel.text = label
            tvConnLabel.setTextColor(Color.parseColor(if (ok) CyberUi.GREEN else CyberUi.SUBTEXT))
            connDot.background = CyberUi.box(this, if (ok) CyberUi.GREEN else CyberUi.MUTED, if (ok) CyberUi.GREEN else CyberUi.MUTED, 99, 0)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        window.statusBarColor = Color.parseColor(CyberUi.BG)
        window.navigationBarColor = Color.parseColor(CyberUi.BG)
        buildUi()
        TriggerHub.addListener(statusListener)
        handleUsbIntent(intent)
        TriggerHub.autoDetectAndConnect(this, force = true)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleUsbIntent(intent)
    }

    override fun onResume() {
        super.onResume()
        TriggerHub.autoDetectAndConnect(this)
        refreshStatus()
    }

    override fun onDestroy() {
        TriggerHub.removeListener(statusListener)
        super.onDestroy()
    }

    private fun handleUsbIntent(intent: Intent?) {
        if (intent?.action == android.hardware.usb.UsbManager.ACTION_USB_DEVICE_ATTACHED) {
            Prefs.setMode(this, DeviceMode.X3_USB)
            TriggerHub.switchTo(X3UsbTransport(applicationContext))
        }
    }

    private fun buildUi() {
        val scroll = ScrollView(this).apply {
            setBackgroundColor(Color.parseColor(CyberUi.BG))
            isFillViewport = true
        }
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(CyberUi.dp(18), CyberUi.dp(20), CyberUi.dp(18), CyberUi.dp(24))
        }

        // ==================== 顶栏：品牌 + 硬件状态胶囊 ====================
        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 0, 0, CyberUi.dp(22))
        }
        val brandCol = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        brandCol.addView(TextView(this).apply {
            text = "CYBER // STUDIO"
            textSize = 10.5f
            letterSpacing = 0.22f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.CYAN))
        })
        brandCol.addView(TextView(this).apply {
            text = "GODOX X3"
            textSize = 24f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor(CyberUi.TEXT))
        })

        val connPill = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = CyberUi.box(this@MainActivity, CyberUi.SURFACE, CyberUi.BORDER, 99)
            setPadding(CyberUi.dp(12), CyberUi.dp(7), CyberUi.dp(12), CyberUi.dp(7))
            setOnClickListener { startActivity(Intent(this@MainActivity, TriggerManageActivity::class.java)) }
        }
        connDot = CyberUi.statusDot(this, CyberUi.MUTED, 8).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = CyberUi.dp(7)
        }
        tvConnLabel = TextView(this).apply {
            text = "OFFLINE"
            textSize = 11.5f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.SUBTEXT))
        }
        connPill.addView(connDot)
        connPill.addView(tvConnLabel)

        topBar.addView(brandCol, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        topBar.addView(connPill)
        root.addView(topBar)

        // ==================== 主卡 1：SHOOT / 去拍摄 ====================
        val shootCard = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = CyberUi.gradientBox(this@MainActivity, "#0A2238", "#0D1322", 16, CyberUi.CYAN)
            setPadding(CyberUi.dp(20), CyberUi.dp(26), CyberUi.dp(20), CyberUi.dp(26))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = CyberUi.dp(14) }
            setOnClickListener { openCameraWithFloatingTrigger() }
        }
        val camIconWrap = LinearLayout(this).apply {
            gravity = Gravity.CENTER
            background = CyberUi.gradientBox(this@MainActivity, CyberUi.CYAN, CyberUi.BLUE, 14)
            val s = CyberUi.dp(56)
            layoutParams = LinearLayout.LayoutParams(s, s).apply { marginEnd = CyberUi.dp(18) }
            addView(CyberUi.icon(this@MainActivity, R.drawable.ic_cyber_camera, 28, CyberUi.BG))
        }
        val shootInfo = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        shootInfo.addView(TextView(this).apply {
            text = "SHOOT"
            textSize = 11f
            letterSpacing = 0.2f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.CYAN))
        })
        shootInfo.addView(TextView(this).apply {
            text = "去拍摄"
            textSize = 22f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor(CyberUi.TEXT))
        })
        tvDelayReadout = TextView(this).apply {
            text = "SYNC 120ms"
            textSize = 12f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.SUBTEXT))
            setPadding(0, CyberUi.dp(4), 0, 0)
        }
        shootInfo.addView(tvDelayReadout)
        shootCard.addView(camIconWrap)
        shootCard.addView(shootInfo, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        root.addView(shootCard)

        // ==================== 主卡 2：RETOUCH / 幻梦 AI 修图 ====================
        val aiCard = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = CyberUi.gradientBox(this@MainActivity, "#260B28", "#0D1322", 16, CyberUi.MAGENTA)
            setPadding(CyberUi.dp(20), CyberUi.dp(26), CyberUi.dp(20), CyberUi.dp(26))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = CyberUi.dp(14) }
            setOnClickListener { startActivity(Intent(this@MainActivity, AiRetouchActivity::class.java)) }
        }
        val aiIconWrap = LinearLayout(this).apply {
            gravity = Gravity.CENTER
            background = CyberUi.gradientBox(this@MainActivity, CyberUi.MAGENTA, CyberUi.VIOLET, 14)
            val s = CyberUi.dp(56)
            layoutParams = LinearLayout.LayoutParams(s, s).apply { marginEnd = CyberUi.dp(18) }
            addView(CyberUi.icon(this@MainActivity, R.drawable.ic_cyber_spark, 28, CyberUi.TEXT))
        }
        val aiInfo = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        aiInfo.addView(TextView(this).apply {
            text = "DREAM AI"
            textSize = 11f
            letterSpacing = 0.2f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.MAGENTA))
        })
        aiInfo.addView(TextView(this).apply {
            text = "去修图"
            textSize = 22f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor(CyberUi.TEXT))
        })
        aiInfo.addView(TextView(this).apply {
            text = "GRS · NEWAPI"
            textSize = 12f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.SUBTEXT))
            setPadding(0, CyberUi.dp(4), 0, 0)
        })
        aiCard.addView(aiIconWrap)
        aiCard.addView(aiInfo, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        root.addView(aiCard)

        // ==================== 底卡 3：TRIGGER / 独立引闪器管理 ====================
        val trigCard = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = CyberUi.box(this@MainActivity, CyberUi.SURFACE, CyberUi.BORDER, 14)
            setPadding(CyberUi.dp(16), CyberUi.dp(16), CyberUi.dp(16), CyberUi.dp(16))
            setOnClickListener { startActivity(Intent(this@MainActivity, TriggerManageActivity::class.java)) }
        }
        val trigIcon = CyberUi.icon(this, R.drawable.ic_cyber_bolt, 22, CyberUi.CYAN).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = CyberUi.dp(12)
        }
        val trigTitle = TextView(this).apply {
            text = "引闪器管理"
            textSize = 15f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor(CyberUi.TEXT))
        }
        val permDots = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        dotOverlay = CyberUi.statusDot(this, CyberUi.MUTED, 7).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = CyberUi.dp(5)
        }
        dotAcc = CyberUi.statusDot(this, CyberUi.MUTED, 7).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = CyberUi.dp(5)
        }
        dotMedia = CyberUi.statusDot(this, CyberUi.MUTED, 7)
        permDots.addView(dotOverlay)
        permDots.addView(dotAcc)
        permDots.addView(dotMedia)

        trigCard.addView(trigIcon)
        trigCard.addView(trigTitle, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        trigCard.addView(permDots)
        root.addView(trigCard)

        scroll.addView(root)
        setContentView(scroll)
    }

    private fun refreshStatus() {
        tvDelayReadout.text = "SYNC ${Prefs.getDelayMs(this)}ms"
        val ov = Settings.canDrawOverlays(this)
        val ac = ShutterAccessibilityService.isRunning()
        val perm = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            Manifest.permission.READ_MEDIA_IMAGES
        } else Manifest.permission.READ_EXTERNAL_STORAGE
        val md = ContextCompat.checkSelfPermission(this, perm) == PackageManager.PERMISSION_GRANTED

        fun setDot(v: View, ok: Boolean) {
            v.background = CyberUi.box(this, if (ok) CyberUi.GREEN else CyberUi.RED, if (ok) CyberUi.GREEN else CyberUi.RED, 99, 0)
        }
        setDot(dotOverlay, ov)
        setDot(dotAcc, ac)
        setDot(dotMedia, md)
    }

    private fun openCameraWithFloatingTrigger() {
        if (!Settings.canDrawOverlays(this)) {
            Toast.makeText(this, "需开启悬浮窗权限", Toast.LENGTH_SHORT).show()
            startActivity(Intent(this, TriggerManageActivity::class.java))
            return
        }
        TriggerHub.autoDetectAndConnect(this)
        ContextCompat.startForegroundService(this, Intent(this, FloatingTriggerService::class.java))
        runCatching { startActivity(Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA)) }
    }
}
