package com.godox.x3floatingtrigger

import android.content.Context
import android.hardware.usb.UsbManager
import java.util.concurrent.CopyOnWriteArrayList

enum class DeviceMode {
    X3_USB,
    X3PRO_BLE
}

interface TriggerTransport {
    val mode: DeviceMode
    val isConnected: Boolean
    val statusText: String

    fun connect(onStatus: (String, Boolean) -> Unit)
    fun disconnect()
    fun fire(repeat: Int = 1): Boolean
    fun setGroupPower(groupIndex: Int, powerDecimal: Int): Boolean
    fun setModelingLamp(on: Boolean): Boolean
    fun setChannelId(channel: Int, id: Int): Boolean
}

/**
 * 全局引闪器连接总线（支持自动检测 X3 Type-C USB 热插拔与 X3 Pro BLE 自动重连）。
 */
object TriggerHub {
    @Volatile
    var activeTransport: TriggerTransport? = null

    @Volatile
    var lastStatus: String = "未连接引闪器"

    @Volatile
    var connected: Boolean = false

    @Volatile
    private var lastAutoAttemptMs: Long = 0L

    private val listeners = CopyOnWriteArrayList<(String, Boolean) -> Unit>()

    fun addListener(l: (String, Boolean) -> Unit) {
        listeners.add(l)
        l(lastStatus, connected)
    }

    fun removeListener(l: (String, Boolean) -> Unit) {
        listeners.remove(l)
    }

    fun notifyStatus(text: String, isConn: Boolean) {
        lastStatus = text
        connected = isConn
        listeners.forEach { it(text, isConn) }
    }

    fun switchTo(transport: TriggerTransport) {
        activeTransport?.disconnect()
        activeTransport = transport
        transport.connect { msg, ok -> notifyStatus(msg, ok) }
    }

    /**
     * 自动检测并连接引闪器：
     * 1. 若检测到 USB 总线上已插着 X3 (0x0483:0x572B)，优先自动连接 X3 Type-C USB；
     * 2. 否则若用户上次选择的是 X3 Pro BLE，自动尝试蓝牙扫描连接（节流 4 秒避免重复触发）。
     */
    fun autoDetectAndConnect(context: Context, force: Boolean = false) {
        val appCtx = context.applicationContext
        if (connected && activeTransport?.isConnected == true) return

        val now = System.currentTimeMillis()
        if (!force && now - lastAutoAttemptMs < 3500L) return
        lastAutoAttemptMs = now

        val usbMgr = appCtx.getSystemService(Context.USB_SERVICE) as? UsbManager
        val hasX3Usb = usbMgr?.deviceList?.values?.any {
            it.vendorId == TriggerProtocol.X3_USB_VID && it.productId == TriggerProtocol.X3_USB_PID
        } == true

        if (hasX3Usb) {
            Prefs.setMode(appCtx, DeviceMode.X3_USB)
            val cur = activeTransport
            if (cur is X3UsbTransport) {
                cur.connect { msg, ok -> notifyStatus(msg, ok) }
            } else {
                switchTo(X3UsbTransport(appCtx))
            }
            return
        }

        if (Prefs.getMode(appCtx) == DeviceMode.X3PRO_BLE) {
            val cur = activeTransport
            if (cur !is X3ProBleTransport) {
                switchTo(X3ProBleTransport(appCtx, Prefs.getBleCode(appCtx)))
            }
        }
    }

    fun fire(repeat: Int = 1): Boolean = activeTransport?.fire(repeat) ?: false

    fun setGroupPower(groupIndex: Int, powerDecimal: Int): Boolean =
        activeTransport?.setGroupPower(groupIndex, powerDecimal) ?: false

    fun setModelingLamp(on: Boolean): Boolean =
        activeTransport?.setModelingLamp(on) ?: false
}
