package com.godox.x3floatingtrigger

import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.provider.MediaStore
import android.provider.Settings
import android.util.TypedValue
import android.view.Gravity
import android.view.ViewGroup
import android.view.WindowManager
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat

/**
 * 幻梦 · 神牛 X3/X3Pro 极简主界面（参考幻梦 AI 青蓝暗色主题）：
 * - 全程屏幕常亮不休眠 (FLAG_KEEP_SCREEN_ON)
 * - 自动检测并连接 X3 Type-C / X3 Pro BLE 引闪器
 * - 三大清晰入口：「📷 去拍摄（进入原厂相机+悬浮引闪）」「🎨 去修图（幻梦AI插件）」「⚡ 引闪器管理」
 */
class MainActivity : AppCompatActivity() {

    private lateinit var tvConnPill: TextView
    private lateinit var tvSyncBadge: TextView

    private val statusListener: (String, Boolean) -> Unit = { msg, ok ->
        runOnUiThread {
            val label = when {
                ok && msg.contains("X3 Pro", ignoreCase = true) -> "● 已连接 X3 Pro (BLE)"
                ok && msg.contains("X3", ignoreCase = true) -> "● 已连接 X3 (Type-C)"
                else -> "○ $msg"
            }
            tvConnPill.text = label
            tvConnPill.setTextColor(Color.parseColor(if (ok) "#34D399" else "#38BDF8"))
            tvConnPill.background = pillBg(
                if (ok) "#0F2E24" else "#082F49",
                if (ok) "#34D399" else "#00D4FF"
            )
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        window.statusBarColor = Color.parseColor("#0B1220")
        window.navigationBarColor = Color.parseColor("#0B1220")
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
        tvSyncBadge.text = "当前同步延迟 Δt = ${Prefs.getDelayMs(this)} ms · 屏幕常亮防休眠"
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

    private fun dp(v: Int): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v.toFloat(), resources.displayMetrics).toInt()

    private fun pillBg(fill: String, stroke: String): GradientDrawable =
        GradientDrawable().apply {
            setColor(Color.parseColor(fill))
            setStroke(dp(1), Color.parseColor(stroke))
            cornerRadius = dp(99).toFloat()
        }

    private fun cardBg(fill: String = "#131F33", stroke: String = "#243349", radiusDp: Int = 16): GradientDrawable =
        GradientDrawable().apply {
            setColor(Color.parseColor(fill))
            setStroke(dp(1), Color.parseColor(stroke))
            cornerRadius = dp(radiusDp).toFloat()
        }

    private fun gradientCard(startHex: String, endHex: String, radiusDp: Int = 18): GradientDrawable =
        GradientDrawable(
            GradientDrawable.Orientation.TL_BR,
            intArrayOf(Color.parseColor(startHex), Color.parseColor(endHex))
        ).apply {
            cornerRadius = dp(radiusDp).toFloat()
        }

    private fun buildUi() {
        val scroll = ScrollView(this).apply {
            setBackgroundColor(Color.parseColor("#0B1220"))
            isFillViewport = true
        }
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(26), dp(20), dp(28))
        }

        // 顶部品牌
        val header = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(0, 0, 0, dp(22))
        }
        header.addView(TextView(this).apply {
            text = "DREAM AI · GODOX X3 STUDIO"
            textSize = 11f
            letterSpacing = 0.16f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#00D4FF"))
        })
        header.addView(TextView(this).apply {
            text = "幻梦引闪修图工作台"
            textSize = 24f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#F1F5F9"))
            setPadding(0, dp(4), 0, dp(10))
        })

        // 实时连接状态胶囊（点击直接进引闪器管理）
        tvConnPill = TextView(this).apply {
            text = "○ 正在自动检测引闪器..."
            textSize = 12.5f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#38BDF8"))
            background = pillBg("#082F49", "#00D4FF")
            setPadding(dp(14), dp(7), dp(14), dp(7))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            )
            setOnClickListener {
                startActivity(Intent(this@MainActivity, TriggerManageActivity::class.java))
            }
        }
        header.addView(tvConnPill)
        root.addView(header)

        // ==================== 主入口 1：去拍摄（原厂相机 + 悬浮引闪） ====================
        val shootCard = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = gradientCard("#00D4FF", "#0077FF", 18)
            setPadding(dp(20), dp(22), dp(20), dp(22))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(14) }
            setOnClickListener { openCameraWithFloatingTrigger() }
        }
        shootCard.addView(TextView(this).apply {
            text = "📷  去拍摄"
            textSize = 22f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#050A14"))
        })
        shootCard.addView(TextView(this).apply {
            text = "启动悬浮引闪器并进入原厂相机专业模式 · 支持横竖屏与自动测同步"
            textSize = 13f
            setTextColor(Color.parseColor("#0B1220"))
            setPadding(0, dp(6), 0, 0)
        })
        root.addView(shootCard)

        // ==================== 主入口 2：去修图（完整幻梦 AI 插件） ====================
        val retouchCard = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = cardBg("#131F33", "#00D4FF", 18)
            setPadding(dp(20), dp(22), dp(20), dp(22))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(14) }
            setOnClickListener {
                startActivity(Intent(this@MainActivity, AiRetouchActivity::class.java))
            }
        }
        retouchCard.addView(TextView(this).apply {
            text = "🎨  去修图 · 幻梦 AI"
            textSize = 21f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#F1F5F9"))
        })
        retouchCard.addView(TextView(this).apply {
            text = "完整幻梦 AI 插件界面 · 仅保留 GRS 与 New API 渠道 · 内置全套场照/人像预设"
            textSize = 12.5f
            setTextColor(Color.parseColor("#B8C5D6"))
            setPadding(0, dp(6), 0, 0)
        })
        root.addView(retouchCard)

        // ==================== 独立入口 3：引闪器管理 ====================
        val manageCard = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = cardBg("#111C2E", "#243349", 14)
            setPadding(dp(18), dp(16), dp(18), dp(16))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(18) }
            setOnClickListener {
                startActivity(Intent(this@MainActivity, TriggerManageActivity::class.java))
            }
        }
        val mCol = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        mCol.addView(TextView(this).apply {
            text = "⚡  引闪器管理与权限设置"
            textSize = 15.5f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor("#F1F5F9"))
        })
        mCol.addView(TextView(this).apply {
            text = "X3 Type-C / X3 Pro 蓝牙连接 · USB 诊断 · 无障碍与悬浮窗权限"
            textSize = 12f
            setTextColor(Color.parseColor("#94A3B8"))
            setPadding(0, dp(3), 0, 0)
        })
        manageCard.addView(mCol, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        manageCard.addView(TextView(this).apply {
            text = "›"
            textSize = 24f
            setTextColor(Color.parseColor("#00D4FF"))
        })
        root.addView(manageCard)

        // 底部简洁状态提示
        tvSyncBadge = TextView(this).apply {
            textSize = 12f
            gravity = Gravity.CENTER
            setTextColor(Color.parseColor("#5E7090"))
        }
        root.addView(tvSyncBadge)

        scroll.addView(root)
        setContentView(scroll)
    }

    private fun openCameraWithFloatingTrigger() {
        if (!Settings.canDrawOverlays(this)) {
            Toast.makeText(this, "请先在「引闪器管理」开启悬浮窗权限", Toast.LENGTH_SHORT).show()
            startActivity(Intent(this, TriggerManageActivity::class.java))
            return
        }
        TriggerHub.autoDetectAndConnect(this)
        ContextCompat.startForegroundService(this, Intent(this, FloatingTriggerService::class.java))
        runCatching { startActivity(Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA)) }
    }
}
