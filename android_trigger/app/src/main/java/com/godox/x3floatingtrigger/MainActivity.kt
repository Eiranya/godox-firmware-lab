package com.godox.x3floatingtrigger

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.MediaStore
import android.provider.Settings
import android.text.InputType
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.RadioButton
import android.widget.RadioGroup
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat

/**
 * 主配置界面：
 * 1. 切换 X3 (Type-C USB HID) / X3 Pro (BLE 蓝牙) 连接模式
 * 2. 一键检查悬浮窗权限、无障碍快门权限、蓝牙权限
 * 3. 启动悬浮窗并跳转到系统原厂相机（专业模式）
 */
class MainActivity : AppCompatActivity() {

    private lateinit var tvConnStatus: TextView
    private lateinit var tvPermStatus: TextView
    private lateinit var etBleCode: EditText
    private lateinit var rbX3Usb: RadioButton
    private lateinit var rbX3ProBle: RadioButton

    private val statusListener: (String, Boolean) -> Unit = { msg, ok ->
        runOnUiThread {
            tvConnStatus.text = if (ok) "✅ $msg" else "⚠️ $msg"
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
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
        refreshPermissionStatus()
    }

    override fun onDestroy() {
        TriggerHub.removeListener(statusListener)
        super.onDestroy()
    }

    private fun handleUsbIntent(intent: Intent?) {
        if (intent?.action == android.hardware.usb.UsbManager.ACTION_USB_DEVICE_ATTACHED) {
            rbX3Usb.isChecked = true
            Prefs.setMode(this, DeviceMode.X3_USB)
            TriggerHub.switchTo(X3UsbTransport(applicationContext))
        }
    }

    private fun buildUi() {
        val scroll = ScrollView(this)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(48, 36, 48, 48)
        }

        val title = TextView(this).apply {
            text = "神牛 X3 / X3 Pro 悬浮引闪器"
            textSize = 20f
            setPadding(0, 0, 0, 16)
        }
        root.addView(title)

        tvConnStatus = TextView(this).apply {
            text = "⚠️ ${TriggerHub.lastStatus}"
            textSize = 15f
            setPadding(0, 0, 0, 12)
        }
        root.addView(tvConnStatus)

        tvPermStatus = TextView(this).apply {
            textSize = 13f
            setPadding(0, 0, 0, 18)
        }
        root.addView(tvPermStatus)

        // 模式选择
        val rg = RadioGroup(this).apply { orientation = RadioGroup.VERTICAL }
        rbX3Usb = RadioButton(this).apply {
            text = "Godox X3 — Type-C USB OTG 有线直连（需刷入 x3_usb_trigger 补丁）"
        }
        rbX3ProBle = RadioButton(this).apply {
            text = "Godox X3 Pro — BLE 蓝牙无线直连（原厂固件直接支持）"
        }
        rg.addView(rbX3Usb)
        rg.addView(rbX3ProBle)
        if (Prefs.getMode(this) == DeviceMode.X3_USB) rbX3Usb.isChecked = true else rbX3ProBle.isChecked = true
        root.addView(rg)

        val lblBle = TextView(this).apply {
            text = "X3 Pro 6位蓝牙密码（出厂默认 000000）："
            setPadding(0, 16, 0, 4)
        }
        root.addView(lblBle)

        etBleCode = EditText(this).apply {
            inputType = InputType.TYPE_CLASS_NUMBER
            setText(Prefs.getBleCode(this@MainActivity))
        }
        root.addView(etBleCode)

        val btnConnect = Button(this).apply {
            text = "1. 连接引闪器"
            setOnClickListener {
                if (rbX3Usb.isChecked) {
                    Prefs.setMode(this@MainActivity, DeviceMode.X3_USB)
                    TriggerHub.switchTo(X3UsbTransport(applicationContext))
                } else {
                    if (!ensureBlePermissions()) return@setOnClickListener
                    val code = etBleCode.text.toString().trim().padStart(6, '0').take(6)
                    Prefs.setBleCode(this@MainActivity, code)
                    Prefs.setMode(this@MainActivity, DeviceMode.X3PRO_BLE)
                    TriggerHub.switchTo(X3ProBleTransport(applicationContext, code))
                }
            }
        }
        root.addView(btnConnect)

        val btnTestFire = Button(this).apply {
            text = "2. 测试引闪 (TEST)"
            setOnClickListener {
                val ok = TriggerHub.fire(1)
                Toast.makeText(
                    this@MainActivity,
                    if (ok) "已发送引闪指令！" else "发送失败：请先连接引闪器",
                    Toast.LENGTH_SHORT
                ).show()
            }
        }
        root.addView(btnTestFire)

        val btnInspectUsb = Button(this).apply {
            text = "🔍 诊断 Type-C USB 设备"
            setOnClickListener {
                val info = X3UsbTransport(applicationContext).inspectUsbBus()
                tvConnStatus.text = "USB 总线检测:\n$info"
            }
        }
        root.addView(btnInspectUsb)

        val btnOverlayPerm = Button(this).apply {
            text = "3. 授予悬浮窗权限"
            setOnClickListener {
                if (!Settings.canDrawOverlays(this@MainActivity)) {
                    startActivity(
                        Intent(
                            Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                            Uri.parse("package:$packageName")
                        )
                    )
                } else {
                    Toast.makeText(this@MainActivity, "悬浮窗权限已就绪", Toast.LENGTH_SHORT).show()
                }
            }
        }
        root.addView(btnOverlayPerm)

        val btnAccPerm = Button(this).apply {
            text = "4. 开启无障碍快门联动服务"
            setOnClickListener {
                startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
            }
        }
        root.addView(btnAccPerm)

        val btnStartFloat = Button(this).apply {
            text = "5. 启动悬浮窗并打开原厂相机"
            setOnClickListener {
                if (!Settings.canDrawOverlays(this@MainActivity)) {
                    Toast.makeText(this@MainActivity, "请先授予悬浮窗权限", Toast.LENGTH_SHORT).show()
                    return@setOnClickListener
                }
                val svc = Intent(this@MainActivity, FloatingTriggerService::class.java)
                ContextCompat.startForegroundService(this@MainActivity, svc)
                // 尝试拉起系统原厂相机（用户切到专业模式即可）
                runCatching {
                    startActivity(Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA))
                }
            }
        }
        root.addView(btnStartFloat)

        val guide = TextView(this).apply {
            text = "\n使用指南（原厂相机专业模式）：\n" +
                "• 将系统相机切换到「专业模式 / Pro」\n" +
                "• 快门速度设为 1/15s ~ 1/30s（避开电子卷帘黑边）\n" +
                "• 对焦切为 MF（手动对焦）或锁定对焦，防止延迟抖动\n" +
                "• ISO 设 50~100，白平衡锁 5500K\n" +
                "• 点悬浮窗 ⚙ -> 🎯 标定快门位置，然后微调 Δt 直到全屏吃满闪光"
            textSize = 12.5f
        }
        root.addView(guide)

        scroll.addView(root, ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        setContentView(scroll)
    }

    private fun refreshPermissionStatus() {
        val hasOverlay = Settings.canDrawOverlays(this)
        val hasAcc = ShutterAccessibilityService.isRunning()
        tvPermStatus.text = "悬浮窗权限: ${if (hasOverlay) "✅ 已开启" else "❌ 未开启"}   |   " +
            "无障碍快门: ${if (hasAcc) "✅ 已开启" else "❌ 未开启"}"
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
