package io.github.shengmojiaogexing.openflashtrigger

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.ByteBuffer
import java.nio.ByteOrder

/**
 * 三品牌 BLE 常亮灯原生 Kotlin 协议库全量黄金向量单元测试。
 * 逐字节对拍 ble_bridge/tests/test_e2e.py（神牛 7/7 加密 Mesh PDU、智云 8/8 实机抓包、斯丹德全 9 组 + hue=256）。
 */
class BleLightProtocolsTest {

    @Test
    fun testChecksums() {
        val sample = "123456789".toByteArray(Charsets.US_ASCII)
        assertEquals(0xA1, BleLightProtocols.crc8Maxim(sample))
        assertEquals(0xE6, BleLightProtocols.crc8Maxim(BleLightProtocols.hexToBytes("F0E10105")))
        assertEquals(0x31C3, BleLightProtocols.crc16Xmodem(sample))
        assertEquals(0x4B37, BleLightProtocols.crc16Modbus(sample))
        assertEquals(0xF6, BleLightProtocols.xor8(BleLightProtocols.hexToBytes("03E0150000")))
    }

    @Test
    fun testGodoxMeshCommandsAnd7of7Captures() {
        val g = BleLightProtocols.GodoxMesh
        assertEquals("fe00ffffffffff7f", BleLightProtocols.bytesToHex(g.cmdPower(true)))
        assertEquals("fe01ffffffffff48", BleLightProtocols.bytesToHex(g.cmdPower(false)))
        assertEquals("f0001b3200000007", BleLightProtocols.bytesToHex(g.cmdCct(0.0, 2700)))
        assertEquals("f032383200000032", BleLightProtocols.bytesToHex(g.cmdCct(50.0, 5600)))
        assertEquals("f04b381e00ec0066", BleLightProtocols.bytesToHex(g.cmdCct(75.0, 5600, gm = -20, supportsGm = true)))
        assertEquals("f0643832000000ae", BleLightProtocols.bytesToHex(g.cmdCct(100.0, 5600)))
        assertEquals("f164f000640000fb", BleLightProtocols.bytesToHex(g.cmdHsi(100.0, 240, 100)))
        assertEquals("f264ff00000000e8", BleLightProtocols.bytesToHex(g.cmdRgbw(100.0, 255, 0, 0)))
        assertEquals("f3500400ffffff54", BleLightProtocols.bytesToHex(g.cmdFxV2(80, 4, 0)))
        assertEquals("fc08030401010273", BleLightProtocols.bytesToHex(g.cmdSmoothness(2)))

        val fxArmed = g.cmdFxV3Flash(100.0, speed = 100, trigger = g.FX_TRIGGER_MANUAL_ARMED, mode = 1, option = 0, optionValue = 56)
        val fxFire = g.cmdFxV3Flash(100.0, speed = 100, trigger = g.FX_TRIGGER_MANUAL_FIRE_ONCE, mode = 1, option = 0, optionValue = 56)
        assertEquals("f70d6400006401010038ff325f", BleLightProtocols.bytesToHex(fxArmed))
        assertEquals("f70d6400006402010038ff3206", BleLightProtocols.bytesToHex(fxFire))

        // NIST AES-128 & CMAC & SIG Mesh k2/k3/k4
        val nistKey = BleLightProtocols.hexToBytes("2b7e151628aed2a6abf7158809cf4f3c")
        assertEquals(
            "3925841d02dc09fbdc118597196a0b32",
            BleLightProtocols.bytesToHex(g.aes128EcbEncrypt(nistKey, BleLightProtocols.hexToBytes("3243f6a8885a308d313198a2e0370734")))
        )
        assertEquals("bb1d6929e95937287fa37d129b756746", BleLightProtocols.bytesToHex(g.aesCmac(nistKey, ByteArray(0))))
        assertEquals(8, g.meshK2(BleLightProtocols.hexToBytes("98b2e7ef8211c6deca2401adbe52e715")).nid)
        assertEquals("76d34c230a1a7b01", BleLightProtocols.bytesToHex(g.meshK3(BleLightProtocols.hexToBytes("98b2e7ef8211c6deca2401adbe52e715"))))
        assertEquals(49, g.meshK4(BleLightProtocols.hexToBytes("fa0a2c615756eca3f896ce061ed4d890")))

        // Reference + ADV Bearer
        val refNet = BleLightProtocols.hexToBytes("125b33087af5d8f300114c2d4891378b")
        val refApp = BleLightProtocols.hexToBytes("414bf26e7af1eb6a0f642628470ebf8d")
        val refAcc = g.wrapAccessPayload(g.cmdPower(true))
        val refPdus = g.meshPackProxyPdus(refAcc, refNet, refApp, 0, 1, 0x0001, 0x0002, ttl = 4)
        assertEquals("0059fae7a733edeba1147d3681a347d41b2abd108c9908ecaef4725c886b", BleLightProtocols.bytesToHex(refPdus[0]))
        val advPdus = g.meshPackAdvBearerPdus(refAcc, refNet, refApp, 0, 1, 0x0001, 0x0002, ttl = 4)
        assertEquals("1e2a59fae7a733edeba1147d3681a347d41b2abd108c9908ecaef4725c886b", BleLightProtocols.bytesToHex(advPdus[0]))

        // 6 条 UL60Bi 真实加密 Proxy PDU 抓包逐字节复现
        val capNet = BleLightProtocols.hexToBytes("bc6bf99f840f9ca379562468a110d2a9")
        val capApp = BleLightProtocols.hexToBytes("9f360e3d7d27a7e9aa56ab7342f1e3e4")
        val captures = listOf(
            Triple(281, "f01102f03237320000005d", "004cc042109f0daa08624df8f6a62b653f5f86892663cfb98c3f4e702f56"),
            Triple(282, "f01102f0322b3200000000", "004cb3256cda1b767d413600acde806bb60955f61eca03e1680627becc25"),
            Triple(283, "f01102f032203200000070", "004cad7a74be22fbdbf0c1884b7854557cd9394437408da50052c4cbd782"),
            Triple(284, "f01102f0322b3200000000", "004c9585e7129b001dbe8d562f32531ddcbcbf174b0cea7dee14705c0101"),
            Triple(285, "f01102f0324132000000ac", "004c582a07ae90433ab45ea9dd069d9a2df6a6ec35a3b4e3307a0c5e6dea"),
            Triple(286, "f01102f001413200000018", "004c5b2faec6f75608b5b98fdd005af5fb54160c34dba6668239430b8aaf")
        )
        for ((seq, accHex, pduHex) in captures) {
            val packed = g.meshPackProxyPdus(BleLightProtocols.hexToBytes(accHex), capNet, capApp, 0, seq, 0x0001, 0x0002, ttl = 10)
            assertEquals(pduHex, BleLightProtocols.bytesToHex(packed[0]))
            val dec = g.meshReassembleAndDecryptProxyPdus(packed, capNet, capApp, 0)
            assertEquals(accHex, BleLightProtocols.bytesToHex(dec.accessPayload))
        }

        // V3 F7 2 分片重组解密
        val f7Acc = g.wrapAccessPayload(fxFire)
        val segs = g.meshPackProxyPdus(f7Acc, capNet, capApp, 0, 300, 0x00F0, 0xC001, ttl = 10)
        assertEquals(2, segs.size)
        val reass = g.meshReassembleAndDecryptProxyPdus(segs, capNet, capApp, 0)
        assertArrayEquals(f7Acc, reass.accessPayload)
        assertEquals(0x00F0, reass.src)
        assertEquals(0xC001, reass.dst)
        assertEquals(300, reass.seq)
    }

    @Test
    fun testZhiyunZybl8of8RealG60Captures() {
        val z = BleLightProtocols.ZhiyunZybl
        assertEquals("243c0600000101000320d4ad", BleLightProtocols.bytesToHex(z.cmdGlobalQuery(z.CMD_DEVICE_INFO, seq = 1)))
        assertEquals("243c0600000102000520ae9c", BleLightProtocols.bytesToHex(z.cmdGlobalQuery(z.CMD_DEVICE_ID, seq = 2)))
        assertEquals("243c0d000001030001100000000000000018ad", BleLightProtocols.bytesToHex(z.cmdBrightness(null, seq = 3, z.PROFILE_PL103_G60)))
        assertEquals("243c0b000001040002100000000000cd89", BleLightProtocols.bytesToHex(z.cmdCct(null, seq = 4, z.PROFILE_PL103_G60)))
        assertEquals("243c0d0000010100011000000100004842194b", BleLightProtocols.bytesToHex(z.cmdBrightness(50f, seq = 1, z.PROFILE_PL103_G60)))
        assertEquals("243c0d0000010100011003800100004842bb47", BleLightProtocols.bytesToHex(z.cmdBrightness(50f, seq = 1, z.PROFILE_X100)))
        assertEquals("243c0d000001010001100100330000484215bb", BleLightProtocols.bytesToHex(z.cmdBrightness(50f, seq = 1, z.PROFILE_MESH_SDK)))
        assertEquals("243c0b000001010002100000018c0a8e36", BleLightProtocols.bytesToHex(z.cmdCct(2700, seq = 1, z.PROFILE_PL103_G60)))
        assertEquals("243c0b00000101000210000001e015179b", BleLightProtocols.bytesToHex(z.cmdCct(5600, seq = 1, z.PROFILE_PL103_G60)))
        assertEquals("243c0a0000010a000810008001010d6b", BleLightProtocols.bytesToHex(z.cmdSleepPower(1, seq = 10, z.PROFILE_M20C)))
        assertEquals("243c0d0000010a000410008001000070439cae", BleLightProtocols.bytesToHex(z.cmdHue(240f, seq = 10, z.PROFILE_M20C)))
        assertEquals("243c130000010b000a10000001000070430000c842500052cc", BleLightProtocols.bytesToHex(z.cmdHsi(240f, 100f, 80, seq = 11, z.PROFILE_PL103_G60)))
        assertEquals("243c070000010d00010a0021bc", BleLightProtocols.bytesToHex(z.cmdNativeFxMode(0, seq = 13)))

        val rx4 = z.decodeFrame(BleLightProtocols.hexToBytes("243c0b000100040002100000008813a28e"))
        val kelvin = ByteBuffer.wrap(rx4.payload, 3, 2).order(ByteOrder.LITTLE_ENDIAN).short.toInt() and 0xFFFF
        assertEquals(5000, kelvin)
    }

    @Test
    fun testSidandeSisAndNorPhotoGoldenVectors() {
        val s = BleLightProtocols.SidandeSis
        assertEquals("55aa0321000101aa6c", BleLightProtocols.bytesToHex(s.cmdQuery(s.CMD_QUERY_DEVICE_INFO)))
        assertEquals("55aa03010005015015e000ab5d", BleLightProtocols.bytesToHex(s.cmdCct(80, 5600, 0)))
        assertEquals("55aa03010005015015e0322a88", BleLightProtocols.bytesToHex(s.cmdCct(80, 5600, 50)))
        assertEquals(13, s.unpackFrame(s.cmdCct(100, 9900, 0, isLcp = true)).payload.size)
        // hue=256 官方 Bug 修复核验
        assertEquals("55aa03010005024b010064e196", BleLightProtocols.bytesToHex(s.cmdHsi(75, 256, 100)))
        assertEquals("55aa030100050364010100d4f9", BleLightProtocols.bytesToHex(s.cmdFx(100, 1, 1)))
        assertEquals("55aa0301000d036408040001010a00000000008342", BleLightProtocols.bytesToHex(s.cmdCustomRainbow(100, speed = 1, direction = 1, strobeFreq = 10)))
        assertEquals("55aa0301000d036409040002000200000306002583", BleLightProtocols.bytesToHex(s.cmdCustomFlow(100, listOf(0, 2), flowMode = 3, strobeFreq = 6)))

        // Nor_Photo 旧协议 6B
        assertEquals("055000000055", BleLightProtocols.bytesToHex(s.norPackFrame(s.NOR_CMD_BRIGHTNESS, 80L)))
        val cctPair = s.norSetCct(5600).map { BleLightProtocols.bytesToHex(it) }
        assertEquals(listOf("020100000003", "03e0150000f6"), cctPair)
        assertEquals("032c0100002e", BleLightProtocols.bytesToHex(s.norSetHue(300)[1]))
    }

    @Test
    fun testPowerCodecAndMirrorDecoders() {
        val c = BleLightProtocols.GodoxPowerCodec
        assertEquals("1/1", c.formatPowerRaw(0x00))
        assertEquals(100, c.powerRawToDim(0x00))
        assertEquals("1/2+0.7", c.formatPowerRaw(0x03))
        assertEquals(90, c.powerRawToDim(0x03))
        assertEquals("1/4", c.formatPowerRaw(0x14))
        assertEquals(50, c.powerRawToDim(0x14))
        assertEquals("1/1024", c.formatPowerRaw(0x64))
        assertEquals(3, c.powerRawToDim(0x64))
        assertEquals("1.1/1", c.formatPowerRaw(0xFE))
        assertEquals(100, c.powerRawToDim(0xFE))
        assertEquals("OFF", c.formatPowerRaw(0xFF))
        assertEquals(0, c.powerRawToDim(0xFF))

        // X3 USB HID IN 镜像解码
        val inProp = TriggerProtocol.buildX3UsbPacket(TriggerProtocol.X3_EVT_PROP, 0x0A, TriggerProtocol.RF_KEY_POWER, 0x1E, 7)
        val evProp = BleLightProtocols.decodeX3UsbInEvent(inProp) as? BleLightProtocols.TriggerMirrorEvent.GroupProp
        assertNotNull(evProp)
        assertEquals(0, evProp!!.groupIndex)
        assertEquals(0xBC, evProp.key)
        assertEquals(0x1E, evProp.value)

        val inFire = TriggerProtocol.buildX3UsbPacket(TriggerProtocol.X3_EVT_SHORT, 0x0A, 0, 0, 8)
        assertTrue(BleLightProtocols.decodeX3UsbInEvent(inFire) is BleLightProtocols.TriggerMirrorEvent.ShutterFire)

        val inPong = TriggerProtocol.buildX3UsbPacket(TriggerProtocol.X3_EVT_PONG, 2, 1, 0, 9)
        val pong = BleLightProtocols.decodeX3UsbInEvent(inPong) as? BleLightProtocols.TriggerMirrorEvent.HandshakePong
        assertEquals(2, pong?.protoVer)
        assertEquals(true, pong?.mirrorEnabled)

        // X3 Pro 0xF0 0xBB 镜像解码
        val bbBody = byteArrayOf(0xF0.toByte(), 0xBB.toByte(), 0x04, 0x0B, 0xBC.toByte(), 0x14, 0x00, 0x00)
        bbBody[7] = BleLightProtocols.crc8Maxim(bbBody, 0, 7).toByte()
        val evBb = BleLightProtocols.decodeX3ProNotifyFrame(bbBody) as? BleLightProtocols.TriggerMirrorEvent.GroupProp
        assertNotNull(evBb)
        assertEquals(1, evBb!!.groupIndex)
        assertEquals(0x14, evBb.value)
    }

    @Test
    fun testAmaranMeshPano60cGoldenVectors() {
        val a = BleLightProtocols.AmaranMesh
        assertTrue(a.isAmaranName("amaran Pano 60c"))
        assertTrue(a.isAmaranName("Pano 120c"))
        assertTrue(!a.isAmaranName("Godox UL60Bi"))

        assertEquals("0e00000000000000000e", BleLightProtocols.bytesToHex(a.cmdStatusRequest()))
        assertEquals("8d00000000000000018c", BleLightProtocols.bytesToHex(a.cmdPower(true)))
        assertEquals("8c00000000000000008c", BleLightProtocols.bytesToHex(a.cmdPower(false)))
        assertEquals("0c000000000000007d8f", BleLightProtocols.bytesToHex(a.cmdBrightness(50.0)))
        assertEquals("8900000000000000fa8f", BleLightProtocols.bytesToHex(a.cmdBrightness(100.0)))
        assertEquals("ae0000000040610e7d82", BleLightProtocols.bytesToHex(a.cmdCct(50.0, 2300, gm = 0)))
        assertEquals("ee00000000800123c882", BleLightProtocols.bytesToHex(a.cmdCct(80.0, 5600, gm = 2)))
        assertEquals("7a00000000a4800cc882", BleLightProtocols.bytesToHex(a.cmdCct(80.0, 12000, gm = -5)))
        assertEquals("9800000000c0179ea281", BleLightProtocols.bytesToHex(a.cmdHsi(65.0, 240, 95)))

        val proxy = a.packProxyPdu(a.cmdCct(80.0, 5600, gm = 2), a.DEMO_NET_KEY, a.DEMO_APP_KEY, 0x2A, 1)
        assertEquals("006874fc254495413a23337a5a5cace3ee0afc2b6fa2c303ece050510255", BleLightProtocols.bytesToHex(proxy))

        val hs = a.buildProxyHandshakePdus(a.DEMO_NET_KEY, 0x2A, 10)
        assertEquals(2, hs.size)
        assertEquals("02686518e0a88d4baf27e8a5aefa0938", BleLightProtocols.bytesToHex(hs[0]))
        assertEquals("0268147f695bdbcddef369e052d1ac2867", BleLightProtocols.bytesToHex(hs[1]))

        val beacon = ByteArray(23)
        beacon[0] = 0x01
        beacon[1] = 0x01
        beacon[14] = 0x2A
        assertEquals(0x2A, a.parseIvIndexFromProxy(beacon))
        assertNull(a.parseIvIndexFromProxy(ByteArray(23)))
    }
}
