package com.godox.x3floatingtrigger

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
import java.util.concurrent.atomic.AtomicInteger

/**
 * Godox X3 (Type-C USB HID) 驱动。
 * 配合 keypatch/x3_usb_trigger.py 固件补丁，直接通过 EP1 OUT (64B Interrupt) 亚毫秒级触发引闪。
 */
class X3UsbTransport(private val context: Context) : TriggerTransport {

    companion object {
        const val ACTION_USB_PERMISSION = "com.godox.x3floatingtrigger.USB_PERMISSION"
    }

    override val mode: DeviceMode = DeviceMode.X3_USB

    private val usbManager = context.getSystemService(Context.USB_SERVICE) as UsbManager
    private var connection: UsbDeviceConnection? = null
    private var usbInterface: UsbInterface? = null
    private var epOut: UsbEndpoint? = null
    private var statusCallback: ((String, Boolean) -> Unit)? = null
    private val seq = AtomicInteger(0)
    private var receiverRegistered = false

    override var isConnected: Boolean = false
        private set

    override var statusText: String = "X3 USB 未连接"
        private set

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
                        updateStatus("X3 USB 权限被拒绝", false)
                    }
                }
                UsbManager.ACTION_USB_DEVICE_DETACHED -> {
                    updateStatus("X3 USB 已断开", false)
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
            updateStatus("未检测到 X3 (请用 Type-C OTG 线连接)", false)
            return
        }

        if (usbManager.hasPermission(device)) {
            openDevice(device)
        } else {
            updateStatus("请求 X3 USB 访问权限...", false)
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
        closeInternal()
        if (receiverRegistered) {
            runCatching { context.unregisterReceiver(usbReceiver) }
            receiverRegistered = false
        }
        updateStatus("X3 USB 已断开", false)
    }

    override fun fire(repeat: Int): Boolean =
        sendPacket(TriggerProtocol.buildX3Fire(repeat, seq.incrementAndGet()))

    override fun setGroupPower(groupIndex: Int, powerDecimal: Int): Boolean =
        sendPacket(TriggerProtocol.buildX3GroupPower(groupIndex, powerDecimal, seq.incrementAndGet()))

    override fun setModelingLamp(on: Boolean): Boolean =
        sendPacket(TriggerProtocol.buildX3ModelingLamp(on, seq.incrementAndGet()))

    override fun setChannelId(channel: Int, id: Int): Boolean =
        sendPacket(TriggerProtocol.buildX3ChannelId(channel, id, seq.incrementAndGet()))

    private fun findX3Device(): UsbDevice? {
        return usbManager.deviceList.values.firstOrNull {
            it.vendorId == TriggerProtocol.X3_USB_VID && it.productId == TriggerProtocol.X3_USB_PID
        }
    }

    private fun openDevice(device: UsbDevice) {
        closeInternal()
        for (i in 0 until device.interfaceCount) {
            val intf = device.getInterface(i)
            var foundOut: UsbEndpoint? = null
            for (e in 0 until intf.endpointCount) {
                val ep = intf.getEndpoint(e)
                if (ep.direction == UsbConstants.USB_DIR_OUT) {
                    foundOut = ep
                    break
                }
            }
            if (foundOut != null) {
                val conn = usbManager.openDevice(device)
                if (conn == null) {
                    updateStatus("无法打开 X3 USB 设备", false)
                    return
                }
                if (!conn.claimInterface(intf, true)) {
                    conn.close()
                    updateStatus("无法占用 X3 HID 接口", false)
                    return
                }
                connection = conn
                usbInterface = intf
                epOut = foundOut
                updateStatus("已连接 X3 (Type-C USB HID)", true)
                return
            }
        }
        updateStatus("未找到 X3 EP1 OUT 端点", false)
    }

    private fun sendPacket(packet: ByteArray): Boolean {
        val conn = connection ?: return false
        val ep = epOut ?: return false
        val written = conn.bulkTransfer(ep, packet, packet.size, 80)
        return written == packet.size
    }

    private fun closeInternal() {
        val conn = connection
        val intf = usbInterface
        if (conn != null && intf != null) {
            runCatching { conn.releaseInterface(intf) }
        }
        runCatching { conn?.close() }
        connection = null
        usbInterface = null
        epOut = null
        isConnected = false
    }

    private fun registerReceiverIfNeeded() {
        if (receiverRegistered) return
        val filter = IntentFilter().apply {
            addAction(ACTION_USB_PERMISSION)
            addAction(UsbManager.ACTION_USB_DEVICE_ATTACHED)
            addAction(UsbManager.ACTION_USB_DEVICE_DETACHED)
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            // 系统 UsbManager 跨进程回调必须使用 RECEIVER_EXPORTED
            context.registerReceiver(usbReceiver, filter, Context.RECEIVER_EXPORTED)
        } else {
            context.registerReceiver(usbReceiver, filter)
        }
        receiverRegistered = true
    }

    fun inspectUsbBus(): String {
        val list = usbManager.deviceList.values
        if (list.isEmpty()) return "USB OTG 总线无设备（请检查数据线是否支持 OTG、X3 是否已开机）"
        return list.joinToString("\n") { d ->
            val match = if (d.vendorId == TriggerProtocol.X3_USB_VID && d.productId == TriggerProtocol.X3_USB_PID) " [★X3匹配]" else ""
            val perm = if (usbManager.hasPermission(d)) "已授权" else "未授权"
            "VID=0x%04X PID=0x%04X (%s, ifc=%d, %s)%s".format(
                d.vendorId, d.productId, d.productName ?: d.deviceName, d.interfaceCount, perm, match
            )
        }
    }

    private fun updateStatus(msg: String, ok: Boolean) {
        statusText = msg
        isConnected = ok
        statusCallback?.invoke(msg, ok)
    }
}
