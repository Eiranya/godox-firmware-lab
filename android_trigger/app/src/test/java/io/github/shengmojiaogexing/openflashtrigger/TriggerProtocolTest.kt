package io.github.shengmojiaogexing.openflashtrigger

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Test
import java.nio.charset.StandardCharsets

class TriggerProtocolTest {

    @Test
    fun testX3FirePacketMatchesFirmwarePatch() {
        val pkt = TriggerProtocol.buildX3Fire(repeat = 1, seq = 7)
        assertEquals(64, pkt.size)
        // [5A A5 01 01 00 00 00 07]
        assertArrayEquals(
            byteArrayOf(0x5A, 0xA5.toByte(), 0x01, 0x01, 0x00, 0x00, 0x00, 0x07),
            pkt.copyOfRange(0, 8)
        )
    }

    @Test
    fun testX3GroupPowerPacket() {
        // Group A (0 -> 0x0A), 1/32 (decimal 50 -> code 50 = 0x32)
        val pkt = TriggerProtocol.buildX3GroupPower(groupIndex = 0, powerDecimal = 50, seq = 3)
        val expectedXor = (0x02 xor 0x0A xor 0xBC xor 0x32).toByte()
        assertArrayEquals(
            byteArrayOf(0x5A, 0xA5.toByte(), 0x02, 0x0A, 0xBC.toByte(), 0x32, expectedXor, 0x03),
            pkt.copyOfRange(0, 8)
        )
    }

    @Test
    fun testX3ProAuthAndTestFire() {
        val auth = TriggerProtocol.buildX3ProAuth("000000", unixMs = 1700001234000L, randVal = 12)
        // secSuffix = 1234, nonce = 1_000_000 - 121234 = 878766
        assertEquals("878766,Psub,000000", String(auth, StandardCharsets.US_ASCII))

        val fire = TriggerProtocol.buildX3ProTestFire(123456789L)
        assertEquals("123456789,Test", String(fire, StandardCharsets.US_ASCII))
    }

    @Test
    fun testX3ProCrc8MatchesMaximDow() {
        // X3 Pro reset command: F0 E1 01 05 -> CRC = E6
        val resetBody = byteArrayOf(0xF0.toByte(), 0xE1.toByte(), 0x01, 0x05)
        assertEquals(0xE6, TriggerProtocol.godoxCrc8(resetBody))

        // Group A1 frame length = 11B with valid CRC8
        val a1 = TriggerProtocol.buildX3ProGroupA1(groupIndex = 0, mode = 1, powerDecimal = 50)
        assertEquals(11, a1.size)
        assertEquals(TriggerProtocol.godoxCrc8(a1, 10), a1[10].toInt() and 0xFF)

        // Global A0 frame length = 14B with valid CRC8
        val a0 = TriggerProtocol.buildX3ProGlobalA0(modelingLight = true)
        assertEquals(14, a0.size)
        assertEquals(TriggerProtocol.godoxCrc8(a0, 13), a0[13].toInt() and 0xFF)
    }
}
