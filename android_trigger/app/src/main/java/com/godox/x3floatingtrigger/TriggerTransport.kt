package com.godox.x3floatingtrigger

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
 * 全局引闪器连接总线，供 MainActivity 与 FloatingTriggerService 共享。
 */
object TriggerHub {
    @Volatile
    var activeTransport: TriggerTransport? = null

    @Volatile
    var lastStatus: String = "未连接"

    @Volatile
    var connected: Boolean = false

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

    fun fire(repeat: Int = 1): Boolean = activeTransport?.fire(repeat) ?: false

    fun setGroupPower(groupIndex: Int, powerDecimal: Int): Boolean =
        activeTransport?.setGroupPower(groupIndex, powerDecimal) ?: false

    fun setModelingLamp(on: Boolean): Boolean =
        activeTransport?.setModelingLamp(on) ?: false
}
