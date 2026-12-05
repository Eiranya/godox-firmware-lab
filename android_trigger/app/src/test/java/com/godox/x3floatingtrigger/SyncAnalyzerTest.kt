package com.godox.x3floatingtrigger

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SyncAnalyzerTest {

    private fun zones(top: Double, mid: Double, bot: Double, avg: Double = (top + mid + bot) / 3.0) =
        SyncAnalyzer.ZoneMetrics(top, mid, bot, avg, avg, avg, avg)

    @Test
    fun testBrightAmbientWithoutFlashIsRejectedUsingBaseline() {
        // 室内亮环境（基线 85），未吃上闪光拍出来还是 ~86 -> 必须判 NO_FLASH，绝不能误判 PERFECT！
        val base = zones(85.0, 85.0, 85.0)
        val shot = zones(86.0, 87.0, 85.0)
        val res = SyncAnalyzer.analyzeWithBaseline(shot, base)
        assertEquals(SyncAnalyzer.SyncVerdict.NO_FLASH, res.verdict)
    }

    @Test
    fun testPerfectUniformFlashAboveBaseline() {
        val base = zones(55.0, 55.0, 55.0)
        val shot = zones(165.0, 172.0, 160.0)
        val res = SyncAnalyzer.analyzeWithBaseline(shot, base)
        assertEquals(SyncAnalyzer.SyncVerdict.PERFECT, res.verdict)
        assertEquals(0, res.suggestedDeltaMs)
        assertTrue(res.deltaLuma > 100.0)
        assertTrue(res.uniformity > 0.85)
    }

    @Test
    fun testTooEarlyTopBrightBottomDarkWithBaseline() {
        val base = zones(40.0, 40.0, 40.0)
        val shot = zones(170.0, 95.0, 42.0)
        val res = SyncAnalyzer.analyzeWithBaseline(shot, base)
        assertEquals(SyncAnalyzer.SyncVerdict.TOO_EARLY, res.verdict)
        assertTrue(res.suggestedDeltaMs > 0)
    }

    @Test
    fun testTooLateBottomBrightTopDarkWithBaseline() {
        val base = zones(40.0, 40.0, 40.0)
        val shot = zones(42.0, 90.0, 168.0)
        val res = SyncAnalyzer.analyzeWithBaseline(shot, base)
        assertEquals(SyncAnalyzer.SyncVerdict.TOO_LATE, res.verdict)
        assertTrue(res.suggestedDeltaMs < 0)
    }

    @Test
    fun testSweepCentroidLocksWindowCenter() {
        val base = zones(40.0, 40.0, 40.0)
        val samples = listOf(
            SyncAnalyzer.SweepSample(60, SyncAnalyzer.analyzeWithBaseline(zones(41.0, 40.0, 39.0), base)),
            SyncAnalyzer.SweepSample(120, SyncAnalyzer.analyzeWithBaseline(zones(160.0, 165.0, 155.0), base)),
            SyncAnalyzer.SweepSample(150, SyncAnalyzer.analyzeWithBaseline(zones(162.0, 166.0, 158.0), base)),
            SyncAnalyzer.SweepSample(210, SyncAnalyzer.analyzeWithBaseline(zones(41.0, 40.0, 40.0), base))
        )
        val picked = SyncAnalyzer.pickBestFromSweep(samples)
        assertNotNull(picked)
        assertTrue(picked!!.hitFlash)
        // 120ms 和 150ms 两档均完美命中 -> 质心自动落在 ~135ms 窗口正中！
        assertTrue("Expected centroid near 135ms, got ${picked.bestDelayMs}", picked.bestDelayMs in 130..140)
    }

    @Test
    fun testSweepReportsNoFlashWhenAllDark() {
        val base = zones(60.0, 60.0, 60.0)
        val samples = listOf(
            SyncAnalyzer.SweepSample(0, SyncAnalyzer.analyzeWithBaseline(zones(61.0, 60.0, 59.0), base)),
            SyncAnalyzer.SweepSample(60, SyncAnalyzer.analyzeWithBaseline(zones(60.0, 61.0, 60.0), base))
        )
        val picked = SyncAnalyzer.pickBestFromSweep(samples)
        assertNotNull(picked)
        assertFalse(picked!!.hitFlash)
    }
}
