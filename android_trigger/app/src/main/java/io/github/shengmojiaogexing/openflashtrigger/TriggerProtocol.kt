package io.github.shengmojiaogexing.openflashtrigger

import java.nio.charset.StandardCharsets
import java.util.UUID

/**
 * 神牛 X3 (Type-C USB HID) 与 X3 Pro (BLE GATT) 统一协议编码器。
 * 字节级对齐仓库中的 keypatch/x3_usb_trigger.py 与 ble_bridge/protocols/godox_mesh.py。
 */
object TriggerProtocol {

    // =========================================================================
    // 1. Godox X3 Type-C USB HID 协议 (AT32F435 OTGFS1 + x3_usb_trigger 补丁)
    // =========================================================================
    const val X3_USB_VID = 0x0483
    const val X3_USB_PID = 0x572B
    const val X3_USB_REPORT_SIZE = 64

    const val X3_MAGIC_0 = 0x5A
    const val X3_MAGIC_1 = 0xA5

    const val X3_CMD_FIRE = 0x01
    const val X3_CMD_PROP = 0x02
    const val X3_CMD_SHORT = 0x03
    const val X3_CMD_CH_ID = 0x04
    const val X3_CMD_MIRROR_CTRL = 0x05

    // X3 Type-C USB HID IN 上行事件类型 (5A A5 EVT A1 A2 A3 XOR SEQ)
    const val X3_EVT_PROP = 0x81
    const val X3_EVT_SHORT = 0x82
    const val X3_EVT_PONG = 0x85

    // Godox 2.4GHz 0xA9 属性键值
    const val RF_KEY_MODE = 0xB1      // 0=TTL, 1=M, 2=Multi
    const val RF_KEY_FEC = 0xB2       // TTL 曝光补偿
    const val RF_KEY_POWER = 0xBC     // M 档功率 (0x00=1/1, 0x32=1/32, 0x64=1/1024, 0xFF=OFF)
    const val RF_KEY_LED_CCT = 0xC3   // 常亮灯色温/扩展
    const val RF_KEY_MODEL_DIM = 0xD1 // 分组造型灯亮度 (10..100)
    const val RF_KEY_MODEL_SW = 0xD3  // 分组造型灯开关 (1=ON, 0=OFF)
    const val RF_KEY_MODEL_CCT = 0xD8 // 造型灯/常亮灯色温 (100K 单位)

    // Godox 2.4GHz 0xD5 短命令
    const val RF_SHORT_FIRE = 0x09
    const val RF_SHORT_MODEL_OFF = 0x88
    const val RF_SHORT_MODEL_ON = 0x89

    fun buildX3UsbPacket(
        cmd: Int,
        arg1: Int = 0,
        arg2: Int = 0,
        arg3: Int = 0,
        seq: Int = 0
    ): ByteArray {
        val c = cmd and 0xFF
        val a1 = arg1 and 0xFF
        val a2 = arg2 and 0xFF
        val a3 = arg3 and 0xFF
        val xor = (c xor a1 xor a2 xor a3) and 0xFF
        val out = ByteArray(X3_USB_REPORT_SIZE)
        out[0] = X3_MAGIC_0.toByte()
        out[1] = X3_MAGIC_1.toByte()
        out[2] = c.toByte()
        out[3] = a1.toByte()
        out[4] = a2.toByte()
        out[5] = a3.toByte()
        out[6] = xor.toByte()
        out[7] = (seq and 0xFF).toByte()
        return out
    }

    fun buildX3Fire(repeat: Int = 1, seq: Int = 0): ByteArray =
        buildX3UsbPacket(X3_CMD_FIRE, repeat.coerceIn(1, 2), 0, 0, seq)

    /** group: 0..5 -> A..F (0x0A..0x0F); powerDecimal: 0..100 (100=1/1, 50=1/32, 0=1/1024) */
    fun buildX3GroupPower(groupIndex: Int, powerDecimal: Int, seq: Int = 0): ByteArray {
        val rfGrp = if (groupIndex in 0..5) (0x0A + groupIndex) else (groupIndex - 6).coerceIn(0, 9)
        val pwrCode = (100 - powerDecimal.coerceIn(0, 100)) and 0xFF
        return buildX3UsbPacket(X3_CMD_PROP, rfGrp, RF_KEY_POWER, pwrCode, seq)
    }

    fun buildX3ModelingLamp(on: Boolean, seq: Int = 0): ByteArray =
        buildX3UsbPacket(X3_CMD_SHORT, if (on) RF_SHORT_MODEL_ON else RF_SHORT_MODEL_OFF, 0, 0, seq)

    fun buildX3ChannelId(channel1To32: Int, id0To99: Int, seq: Int = 0): ByteArray =
        buildX3UsbPacket(
            X3_CMD_CH_ID,
            (channel1To32.coerceIn(1, 32) - 1),
            id0To99.coerceIn(0, 99),
            0,
            seq
        )

    /** 开启/关闭 X3 机身事件 USB HID IN 上行镜像推送（v2.0 双向补丁），固件立即回复 0x85 PONG */
    fun buildX3MirrorCtrl(enable: Boolean, seq: Int = 0): ByteArray =
        buildX3UsbPacket(X3_CMD_MIRROR_CTRL, if (enable) 1 else 0, 0, 0, seq)

    // =========================================================================
    // 2. Godox X3 Pro BLE GATT 协议 (0xFFF0 认证/引闪 + 0xFEC0 0xF0 控参)
    // =========================================================================
    val UUID_AUTH_SERVICE: UUID = UUID.fromString("0000fff0-0000-1000-8000-00805f9b34fb")
    val UUID_AUTH_WRITE: UUID = UUID.fromString("0000fff1-0000-1000-8000-00805f9b34fb")
    val UUID_AUTH_NOTIFY: UUID = UUID.fromString("0000fff4-0000-1000-8000-00805f9b34fb")

    val UUID_CTRL_SERVICE: UUID = UUID.fromString("0000fec0-0000-1000-8000-00805f9b34fb")
    val UUID_CTRL_WRITE: UUID = UUID.fromString("0000fec7-0000-1000-8000-00805f9b34fb")
    val UUID_CTRL_NOTIFY: UUID = UUID.fromString("0000fec8-0000-1000-8000-00805f9b34fb")
    val UUID_CCCD: UUID = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb")

    // 2017-01-01 00:00:00 UTC epoch ms (Godox Flash App Sync/Test 时间戳基准)
    private const val EPOCH_2017_MS = 1483228800000L

    /** CRC-8/MAXIM-DOW (poly 0x31, reflected 0x8C, init 0x00) */
    fun godoxCrc8(data: ByteArray, length: Int = data.size): Int {
        var crc = 0
        for (i in 0 until length) {
            crc = crc xor (data[i].toInt() and 0xFF)
            repeat(8) {
                crc = if ((crc and 0x01) != 0) {
                    (crc ushr 1) xor 0x8C
                } else {
                    crc ushr 1
                }
            }
        }
        return crc and 0xFF
    }

    fun msSince2017(nowMs: Long = System.currentTimeMillis()): Long =
        (nowMs - EPOCH_2017_MS).coerceAtLeast(1L)

    /** 6 位蓝牙密码挑战认证帧 (写入 0xFFF1) */
    fun buildX3ProAuth(radioCode: String, unixMs: Long, randVal: Int): ByteArray {
        require(radioCode.length == 6 && radioCode.all { it.isDigit() }) {
            "radioCode must be 6 digits"
        }
        val r = randVal.coerceIn(1, 98)
        val secSuffix = ((unixMs / 1000L) % 10000L).toInt()
        val nonce = 1_000_000 - (r * 10000 + secSuffix)
        return "$nonce,Psub,$radioCode".toByteArray(StandardCharsets.US_ASCII)
    }

    fun buildX3ProSync(msSince2017Val: Long): ByteArray =
        "$msSince2017Val,Sync".toByteArray(StandardCharsets.US_ASCII)

    /** 触发 X3 Pro BLE 模组拉高 PA1 EXTI1 硬件中断极速双发引闪 (写入 0xFFF1) */
    fun buildX3ProTestFire(msSince2017Val: Long): ByteArray =
        "$msSince2017Val,Test".toByteArray(StandardCharsets.US_ASCII)

    /** 分组控制帧 A1 (写入 0xFEC7, 11B 含 CRC-8) */
    fun buildX3ProGroupA1(
        groupIndex: Int,
        mode: Int,
        powerDecimal: Int,
        modelingIntensity: Int = 0,
        beep: Boolean = false,
        modelingMode: Int = 0,
        compensation: Int = 0
    ): ByteArray {
        val rawGrp = if (groupIndex in 0..5) (10 + groupIndex) else (groupIndex - 6).coerceIn(0, 9)
        val pwrByte = if (mode == 0) 0x32 else (100 - powerDecimal.coerceIn(0, 100))
        val frame = ByteArray(11)
        frame[0] = 0xF0.toByte()
        frame[1] = 0xA1.toByte()
        frame[2] = 0x07.toByte()
        frame[3] = (rawGrp and 0x0F).toByte()
        frame[4] = (mode and 0x03).toByte()
        frame[5] = (pwrByte and 0xFF).toByte()
        frame[6] = (modelingIntensity and 0xFF).toByte()
        frame[7] = (if (beep) 1 else 0).toByte()
        frame[8] = (modelingMode and 0xFF).toByte()
        frame[9] = (compensation and 0xFF).toByte()
        frame[10] = godoxCrc8(frame, 10).toByte()
        return frame
    }

    /** 全局控制帧 A0 (写入 0xFEC7, 14B 含 CRC-8) */
    fun buildX3ProGlobalA0(
        beep: Boolean = false,
        modelingLight: Boolean = false,
        relativeAdj: Int = 0,
        multiEnabled: Boolean = false,
        multiCount: Int = 10,
        multiHz: Int = 10,
        multiPowerDecimal: Int = 50,
        standby: Boolean = false,
        adjCounter: Int = 0
    ): ByteArray {
        val frame = ByteArray(14)
        frame[0] = 0xF0.toByte()
        frame[1] = 0xA0.toByte()
        frame[2] = 0x0A.toByte()
        frame[3] = 0xFF.toByte()
        frame[4] = (if (beep) 1 else 0).toByte()
        frame[5] = (if (modelingLight) 1 else 0).toByte()
        frame[6] = (relativeAdj and 0xFF).toByte()
        frame[7] = (if (multiEnabled) 1 else 0).toByte()
        frame[8] = (multiCount and 0xFF).toByte()
        frame[9] = (multiHz and 0xFF).toByte()
        frame[10] = ((100 - multiPowerDecimal.coerceIn(0, 100)) and 0xFF).toByte()
        frame[11] = (if (standby) 1 else 0).toByte()
        frame[12] = (adjCounter and 0xFF).toByte()
        frame[13] = godoxCrc8(frame, 13).toByte()
        return frame
    }
}
