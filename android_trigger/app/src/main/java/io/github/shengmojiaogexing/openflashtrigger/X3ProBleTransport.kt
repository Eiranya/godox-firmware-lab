package io.github.shengmojiaogexing.openflashtrigger

import android.annotation.SuppressLint
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattDescriptor
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.bluetooth.le.ScanCallback
import android.bluetooth.le.ScanResult
import android.bluetooth.le.ScanSettings
import android.content.Context
import android.os.Build
import android.os.Handler
import android.os.Looper
import kotlin.random.Random

/**
 * Godox X3 Pro 原生 BLE GATT 双向驱动。
 * - 下行：0xFFF1 认证与硬件 PA1 EXTI1 极速引闪；0xFEC7 下发 0xF0 A0/A1 参数帧；
 * - 上行：订阅 0xFFF4 与 0xFEC8 Notify，实时解码 X3 Pro 机身推送的 0xF0 0xBB / 0xB8 / 0xA1 帧
 *   并联动手机直连的三品牌蓝牙常亮灯。
 */
@SuppressLint("MissingPermission")
class X3ProBleTransport(
    private val context: Context,
    private val radioCode: String = "000000"
) : TriggerTransport {

    override val mode: DeviceMode = DeviceMode.X3PRO_BLE

    private val btManager = context.getSystemService(Context.BLUETOOTH_SERVICE) as BluetoothManager
    private val adapter: BluetoothAdapter? get() = btManager.adapter
    private val mainHandler = Handler(Looper.getMainLooper())

    private var gatt: BluetoothGatt? = null
    private var authWriteChar: BluetoothGattCharacteristic? = null
    private var ctrlWriteChar: BluetoothGattCharacteristic? = null
    private var ctrlNotifyChar: BluetoothGattCharacteristic? = null
    private var statusCallback: ((String, Boolean) -> Unit)? = null
    private var scanning = false

    override var isConnected: Boolean = false
        private set

    override var isMirrorActive: Boolean = false
        private set

    override var statusText: String = "BLE 引闪器未连接"
        private set

    private val scanCallback = object : ScanCallback() {
        override fun onScanResult(callbackType: Int, result: ScanResult) {
            val name = result.device?.name ?: result.scanRecord?.deviceName ?: return
            if (name.startsWith("GDBH-", ignoreCase = true) ||
                name.contains("X3Pro", ignoreCase = true) ||
                name.contains("X2T", ignoreCase = true) ||
                name.contains("XProII", ignoreCase = true) ||
                name.contains("XPro2", ignoreCase = true)
            ) {
                stopScan()
                updateStatus("发现 $name，正在连接...", false)
                gatt = result.device.connectGatt(context, false, gattCallback, android.bluetooth.BluetoothDevice.TRANSPORT_LE)
            }
        }

        override fun onScanFailed(errorCode: Int) {
            scanning = false
            updateStatus("BLE 扫描失败 ($errorCode)", false)
        }
    }

    private val gattCallback = object : BluetoothGattCallback() {
        override fun onConnectionStateChange(g: BluetoothGatt, status: Int, newState: Int) {
            if (newState == BluetoothProfile.STATE_CONNECTED) {
                updateStatus("已连上 X3 Pro，发现服务...", false)
                g.discoverServices()
            } else if (newState == BluetoothProfile.STATE_DISCONNECTED) {
                isConnected = false
                isMirrorActive = false
                authWriteChar = null
                ctrlWriteChar = null
                ctrlNotifyChar = null
                updateStatus("X3 Pro BLE 已断开", false)
            }
        }

        override fun onServicesDiscovered(g: BluetoothGatt, status: Int) {
            if (status != BluetoothGatt.GATT_SUCCESS) {
                updateStatus("GATT 服务发现失败 ($status)", false)
                return
            }
            val authSvc = g.getService(TriggerProtocol.UUID_AUTH_SERVICE)
            val ctrlSvc = g.getService(TriggerProtocol.UUID_CTRL_SERVICE)
            authWriteChar = authSvc?.getCharacteristic(TriggerProtocol.UUID_AUTH_WRITE)
            ctrlWriteChar = ctrlSvc?.getCharacteristic(TriggerProtocol.UUID_CTRL_WRITE)
            ctrlNotifyChar = ctrlSvc?.getCharacteristic(TriggerProtocol.UUID_CTRL_NOTIFY)

            val authNotify = authSvc?.getCharacteristic(TriggerProtocol.UUID_AUTH_NOTIFY)
            if (authNotify != null) {
                g.setCharacteristicNotification(authNotify, true)
                authNotify.getDescriptor(TriggerProtocol.UUID_CCCD)?.let { cccd ->
                    writeDescriptorCompat(g, cccd, BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE)
                }
            }
            // 错开 120ms 订阅 0xFEC8 控制通知（避免部分安卓栈连续写 CCCD 失败）
            val cNotify = ctrlNotifyChar
            if (cNotify != null) {
                mainHandler.postDelayed({
                    g.setCharacteristicNotification(cNotify, true)
                    cNotify.getDescriptor(TriggerProtocol.UUID_CCCD)?.let { cccd ->
                        writeDescriptorCompat(g, cccd, BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE)
                    }
                    isMirrorActive = true
                }, 120L)
            }

            if (authWriteChar != null) {
                mainHandler.postDelayed({
                    val auth = TriggerProtocol.buildX3ProAuth(
                        radioCode = radioCode.padStart(6, '0').take(6),
                        unixMs = System.currentTimeMillis(),
                        randVal = Random.nextInt(1, 99)
                    )
                    writeChar(authWriteChar, auth)
                    mainHandler.postDelayed({
                        writeChar(authWriteChar, TriggerProtocol.buildX3ProSync(TriggerProtocol.msSince2017()))
                        updateStatus("已连接 X3 Pro (${g.device?.name ?: "BLE"})", true)
                    }, 180L)
                }, 240L)
            } else {
                updateStatus("未找到 X3 Pro 0xFFF1 特征", false)
            }
        }

        @Deprecated("Deprecated in API 33")
        override fun onCharacteristicChanged(g: BluetoothGatt, characteristic: BluetoothGattCharacteristic) {
            @Suppress("DEPRECATION")
            val data = characteristic.value ?: return
            handleNotifyBytes(characteristic, data)
        }

        override fun onCharacteristicChanged(
            g: BluetoothGatt,
            characteristic: BluetoothGattCharacteristic,
            value: ByteArray
        ) {
            handleNotifyBytes(characteristic, value)
        }
    }

    private fun handleNotifyBytes(ch: BluetoothGattCharacteristic, value: ByteArray) {
        if (ch.uuid == TriggerProtocol.UUID_CTRL_NOTIFY) {
            val ev = BleLightProtocols.decodeX3ProNotifyFrame(value)
            if (ev != null) {
                isMirrorActive = true
                TriggerHub.dispatchRemoteMirrorEvent(ev)
            }
        }
    }

    override fun connect(onStatus: (String, Boolean) -> Unit) {
        statusCallback = onStatus
        val adp = adapter
        if (adp == null || !adp.isEnabled) {
            updateStatus("请先开启手机蓝牙", false)
            return
        }
        val scanner = adp.bluetoothLeScanner
        if (scanner == null) {
            updateStatus("当前设备不支持 BLE 扫描", false)
            return
        }
        stopScan()
        scanning = true
        updateStatus("正在扫描 BLE 引闪器 (X3Pro/X2T/XProII)...", false)
        val settings = ScanSettings.Builder()
            .setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY)
            .build()
        scanner.startScan(null, settings, scanCallback)
        mainHandler.postDelayed({
            if (scanning && !isConnected) {
                stopScan()
                updateStatus("扫描超时：请确认 X3 Pro 已开蓝牙", false)
            }
        }, 12000L)
    }

    override fun disconnect() {
        stopScan()
        runCatching { gatt?.disconnect() }
        runCatching { gatt?.close() }
        gatt = null
        authWriteChar = null
        ctrlWriteChar = null
        ctrlNotifyChar = null
        isMirrorActive = false
        updateStatus("X3 Pro BLE 已断开", false)
    }

    override fun fire(repeat: Int): Boolean {
        val ch = authWriteChar ?: return false
        return writeChar(ch, TriggerProtocol.buildX3ProTestFire(TriggerProtocol.msSince2017()))
    }

    override fun setGroupPower(groupIndex: Int, powerDecimal: Int): Boolean {
        val ch = ctrlWriteChar ?: return false
        return writeChar(ch, TriggerProtocol.buildX3ProGroupA1(groupIndex, mode = 1, powerDecimal = powerDecimal))
    }

    override fun setGroupPowerRaw(groupIndex: Int, powerRaw: Int): Boolean {
        val ch = ctrlWriteChar ?: return false
        val isOff = (powerRaw and 0xFF) == 0xFF
        val dec = BleLightProtocols.GodoxPowerCodec.powerRawToDecimal(powerRaw).coerceAtLeast(0)
        return writeChar(ch, TriggerProtocol.buildX3ProGroupA1(groupIndex, mode = if (isOff) 0 else 1, powerDecimal = dec))
    }

    override fun setModelingLamp(on: Boolean): Boolean {
        val ch = ctrlWriteChar ?: return false
        return writeChar(ch, TriggerProtocol.buildX3ProGlobalA0(modelingLight = on))
    }

    override fun setChannelId(channel: Int, id: Int): Boolean = false

    private fun stopScan() {
        if (scanning) {
            runCatching { adapter?.bluetoothLeScanner?.stopScan(scanCallback) }
            scanning = false
        }
    }

    private fun writeChar(ch: BluetoothGattCharacteristic?, payload: ByteArray): Boolean {
        val g = gatt ?: return false
        val c = ch ?: return false
        val writeType = if ((c.properties and BluetoothGattCharacteristic.PROPERTY_WRITE_NO_RESPONSE) != 0) {
            BluetoothGattCharacteristic.WRITE_TYPE_NO_RESPONSE
        } else {
            BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT
        }
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            g.writeCharacteristic(c, payload, writeType) == android.bluetooth.BluetoothStatusCodes.SUCCESS
        } else {
            @Suppress("DEPRECATION")
            c.writeType = writeType
            @Suppress("DEPRECATION")
            c.value = payload
            @Suppress("DEPRECATION")
            g.writeCharacteristic(c)
        }
    }

    private fun writeDescriptorCompat(g: BluetoothGatt, d: BluetoothGattDescriptor, value: ByteArray) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            g.writeDescriptor(d, value)
        } else {
            @Suppress("DEPRECATION")
            d.value = value
            @Suppress("DEPRECATION")
            g.writeDescriptor(d)
        }
    }

    private fun updateStatus(msg: String, ok: Boolean) {
        statusText = msg
        isConnected = ok
        statusCallback?.invoke(msg, ok)
    }
}
