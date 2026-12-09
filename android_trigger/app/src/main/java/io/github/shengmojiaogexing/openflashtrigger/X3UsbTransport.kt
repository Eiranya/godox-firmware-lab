package io.github.shengmojiaogexing.openflashtrigger

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.usb.UsbConstants
import android.hardware.usb.UsbDevice
import android.hardware.usb.UsbDeviceConnection
import android.hardware.usb.UsbEndpoint
import android.hardware.usb.UsbInterface
import android.hardware.usb.UsbManager
import android.os.Build
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger

/**
 * X3 / X2T / XProII (Type-C USB HID 双向全双工) 统一驱动（VID 0x0483 / PID 0x572B）。
 * - 下行 (EP1 OUT 0x01)：亚毫秒级触发引闪、调 A–F/0–9 组功率/色温、开关造型灯、切 CH/ID；
 * - 上行 (EP1 IN  0x81)：与 v2.0 双向固件握手 (CMD 0x05 -> 0x85 PONG) 后，支持 X3 物理机身屏幕/拨轮调参
 *   与相机热靴快门事件上行联动，同时完整兼容 X2T（10 款）与 XProII（6 款）片上 USB HID 固件。
 */
class X3UsbTransport(private val context: Context) : TriggerTransport {

    companion object {
        const val ACTION_USB_PERMISSION = "io.github.shengmojiaogexing.openflashtrigger.USB_PERMISSION"
    }

    override val mode: DeviceMode = DeviceMode.X3_USB

    private val usbManager = context.getSystemService(Context.USB_SERVICE) as UsbManager
    private var connection: UsbDeviceConnection? = null
    private var usbInterface: UsbInterface? = null
    private var epOut: UsbEndpoint? = null
    private var epIn: UsbEndpoint? = null
    private var statusCallback: ((String, Boolean) -> Unit)? = null
    private val seq = AtomicInteger(0)
    private var receiverRegistered = false
    private val readerRunning = AtomicBoolean(false)
    private var readerThread: Thread? = null

    override var isConnected: Boolean = false
        private set

    override var isMirrorActive: Boolean = false
        private set

    override var statusText: String = "Type-C USB 未连接"
        private set

    private var connectedLabel: String = "X3/X2T/XProII"

    private val usbReceiver = object : BroadcastReceiver() {
        override fun onReceive(ctx: Context, intent: Intent) {
            when (intent.action) {
                ACTION_USB_PERMISSION -> {
                    val device = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                        intent.getParcelableExtra(UsbManager.EXTRA_DEVICE, UsbDevice::class.java)
                    } else {
                        @Suppress("DEPRECATION")
                        intent.getParcelableExtra(UsbManager.EXTRA_DEVICE)
                    }
                    val granted = intent.getBooleanExtra(UsbManager.EXTRA_PERMISSION_GRANTED, false)
                    if (granted && device != null) {
                        openDevice(device)
                    } else {
                        updateStatus("USB 权限被拒绝", false)
                    }
                }
                UsbManager.ACTION_USB_DEVICE_DETACHED -> {
                    updateStatus("Type-C USB 已断开", false)
                    closeInternal()
                }
            }
        }
    }

    override fun connect(onStatus: (String, Boolean) -> Unit) {
        statusCallback = onStatus
        registerReceiverIfNeeded()

        val device = findX3Device()
        if (device == null) {
            updateStatus("未检测到 X3 / X2T / XProII (Type-C OTG)", false)
            return
        }

        if (usbManager.hasPermission(device)) {
            openDevice(device)
        } else {
            updateStatus("请求 Type-C USB 权限...", false)
            val permIntent = Intent(ACTION_USB_PERMISSION).apply {
                setPackage(context.packageName)
            }
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) PendingIntent.FLAG_MUTABLE else 0
            val pi = PendingIntent.getBroadcast(context, 0, permIntent, flags)
            usbManager.requestPermission(device, pi)
        }
    }

    override fun disconnect() {
        if (isConnected && isMirrorActive) {
            runCatching { sendPacket(TriggerProtocol.buildX3MirrorCtrl(false, seq.incrementAndGet())) }
        }
        closeInternal()
        if (receiverRegistered) {
            runCatching { context.unregisterReceiver(usbReceiver) }
            receiverRegistered = false
        }
        updateStatus("Type-C USB 已断开", false)
    }

    override fun fire(repeat: Int): Boolean =
        sendPacket(TriggerProtocol.buildX3Fire(repeat, seq.incrementAndGet()))

    override fun setGroupPower(groupIndex: Int, powerDecimal: Int): Boolean =
        sendPacket(TriggerProtocol.buildX3GroupPower(groupIndex, powerDecimal, seq.incrementAndGet()))

    override fun setGroupPowerRaw(groupIndex: Int, powerRaw: Int): Boolean {
        val rfGrp = BleLightProtocols.indexToRfGroup(groupIndex)
        return sendPacket(
            TriggerProtocol.buildX3UsbPacket(
                TriggerProtocol.X3_CMD_PROP,
                rfGrp,
                TriggerProtocol.RF_KEY_POWER,
                powerRaw and 0xFF,
                seq.incrementAndGet()
            )
        )
    }

    override fun setGroupCct(groupIndex: Int, kelvin: Int): Boolean {
        val rfGrp = BleLightProtocols.indexToRfGroup(groupIndex)
        val cct100k = (kelvin / 100).coerceIn(18, 100)
        return sendPacket(
            TriggerProtocol.buildX3UsbPacket(
                TriggerProtocol.X3_CMD_PROP,
                rfGrp,
                TriggerProtocol.RF_KEY_MODEL_CCT,
                cct100k,
                seq.incrementAndGet()
            )
        )
    }

    override fun setModelingLamp(on: Boolean): Boolean =
        sendPacket(TriggerProtocol.buildX3ModelingLamp(on, seq.incrementAndGet()))

    override fun setChannelId(channel: Int, id: Int): Boolean =
        sendPacket(TriggerProtocol.buildX3ChannelId(channel, id, seq.incrementAndGet()))

    private fun findX3Device(): UsbDevice? =
        usbManager.deviceList.values.firstOrNull {
            it.vendorId == TriggerProtocol.X3_USB_VID && it.productId == TriggerProtocol.X3_USB_PID
        }

    private fun openDevice(device: UsbDevice) {
        closeInternal()
        for (i in 0 until device.interfaceCount) {
            val intf = device.getInterface(i)
            var foundOut: UsbEndpoint? = null
            var foundIn: UsbEndpoint? = null
            for (e in 0 until intf.endpointCount) {
                val ep = intf.getEndpoint(e)
                if (ep.direction == UsbConstants.USB_DIR_OUT && foundOut == null) foundOut = ep
                if (ep.direction == UsbConstants.USB_DIR_IN && foundIn == null) foundIn = ep
            }
            if (foundOut != null) {
                val conn = usbManager.openDevice(device)
                if (conn == null) {
                    updateStatus("无法打开 USB HID 引闪器", false)
                    return
                }
                if (!conn.claimInterface(intf, true)) {
                    conn.close()
                    updateStatus("无法占用 USB HID 接口", false)
                    return
                }
                connection = conn
                usbInterface = intf
                epOut = foundOut
                epIn = foundIn
                isMirrorActive = false
                connectedLabel = device.productName?.takeIf { it.isNotBlank() } ?: "X3/X2T/XProII"
                updateStatus("已连接 $connectedLabel (Type-C USB HID)", true)
                if (foundIn != null) {
                    startInReaderLoop(conn, foundIn)
                    // 握手启用 v2.0 双向协议（X3 支持机身事件上行镜像，X2T/XProII 回复 0x85 PONG v2）
                    sendPacket(TriggerProtocol.buildX3MirrorCtrl(true, seq.incrementAndGet()))
                }
                return
            }
        }
        updateStatus("未找到 USB EP1 OUT 端点", false)
    }

    private fun startInReaderLoop(conn: UsbDeviceConnection, inEp: UsbEndpoint) {
        readerRunning.set(true)
        val t = Thread({
            val buf = ByteArray(TriggerProtocol.X3_USB_REPORT_SIZE)
            var lastPongCheck = System.currentTimeMillis()
            var retriedHandshake = false
            while (readerRunning.get() && isConnected) {
                val n = runCatching { conn.bulkTransfer(inEp, buf, buf.size, 180) }.getOrDefault(-1)
                if (n >= 8) {
                    val ev = BleLightProtocols.decodeX3UsbInEvent(buf)
                    if (ev != null) {
                        if (ev is BleLightProtocols.TriggerMirrorEvent.HandshakePong) {
                            isMirrorActive = ev.mirrorEnabled
                            if (ev.mirrorEnabled) {
                                updateStatus("已连接 $connectedLabel (USB HID v${ev.protoVer})", true)
                            }
                        } else {
                            isMirrorActive = true
                        }
                        TriggerHub.dispatchRemoteMirrorEvent(ev)
                    }
                } else if (!isMirrorActive && !retriedHandshake && System.currentTimeMillis() - lastPongCheck > 1200L) {
                    retriedHandshake = true
                    lastPongCheck = System.currentTimeMillis()
                    sendPacket(TriggerProtocol.buildX3MirrorCtrl(true, seq.incrementAndGet()))
                }
            }
        }, "X3UsbHidInReader")
        t.isDaemon = true
        readerThread = t
        t.start()
    }

    @Synchronized
    private fun sendPacket(packet: ByteArray): Boolean {
        val conn = connection ?: return false
        val ep = epOut ?: return false
        val written = runCatching { conn.bulkTransfer(ep, packet, packet.size, 80) }.getOrDefault(-1)
        return written == packet.size
    }

    private fun closeInternal() {
        readerRunning.set(false)
        isConnected = false
        isMirrorActive = false
        val rt = readerThread
        readerThread = null
        if (rt != null && rt !== Thread.currentThread()) {
            runCatching { rt.interrupt() }
            runCatching { rt.join(240L) }
        }
        val conn = connection
        val intf = usbInterface
        connection = null
        usbInterface = null
        epOut = null
        epIn = null
        if (conn != null && intf != null) {
            runCatching { conn.releaseInterface(intf) }
        }
        runCatching { conn?.close() }
    }

    private fun registerReceiverIfNeeded() {
        if (receiverRegistered) return
        val filter = IntentFilter().apply {
            addAction(ACTION_USB_PERMISSION)
            addAction(UsbManager.ACTION_USB_DEVICE_ATTACHED)
            addAction(UsbManager.ACTION_USB_DEVICE_DETACHED)
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            context.registerReceiver(usbReceiver, filter, Context.RECEIVER_EXPORTED)
        } else {
            context.registerReceiver(usbReceiver, filter)
        }
        receiverRegistered = true
    }

    fun inspectUsbBus(): String {
        val list = usbManager.deviceList.values
        if (list.isEmpty()) return "USB OTG 总线无设备"
        return list.joinToString("\n") { d ->
            val match = if (d.vendorId == TriggerProtocol.X3_USB_VID && d.productId == TriggerProtocol.X3_USB_PID) " [Trigger HID]" else ""
            val perm = if (usbManager.hasPermission(d)) "已授权" else "未授权"
            "VID=0x%04X PID=0x%04X (%s, %s)%s".format(
                d.vendorId, d.productId, d.productName ?: d.deviceName, perm, match
            )
        }
    }

    private fun updateStatus(msg: String, ok: Boolean) {
        statusText = msg
        isConnected = ok
        statusCallback?.invoke(msg, ok)
    }
}
