package io.github.shengmojiaogexing.openflashtrigger

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SyncAnalyzerTest {

    private fun zones(top: Double, mid: Double, bot: Double, avg: Double = (top + mid + bot) / 3.0) =
        SyncAnalyzer.ZoneMetrics(top, mid, bot, avg, avg, avg, avg)

    private fun hZones(left: Double, center: Double, right: Double) =
        SyncAnalyzer.ZoneMetrics(
            top = (left + center + right) / 3.0,
            mid = (left + center + right) / 3.0,
            bot = (left + center + right) / 3.0,
            left = left, center = center, right = right,
            avg = (left + center + right) / 3.0
        )

    @Test
    fun testBrightAmbientWithoutFlashIsRejectedUsingBaseline() {
        val base = zones(85.0, 85.0, 85.0)
        val shot = zones(86.0, 87.0, 85.0)
        val res = SyncAnalyzer.analyzeWithBaseline(shot, base)
        assertEquals(SyncAnalyzer.SyncVerdict.NO_FLASH, res.verdict)
    }

    @Test
    fun testOppoRightBrightLeftDarkIsDetectedAsTooEarlyAndPushedRight() {
        // 复现 OPPO 1s + 149ms 实拍图：右半边爆亮 (220)、左半边暗 (45) -> 必须判 TOO_EARLY 并大幅 +ms！
        val base = hZones(45.0, 45.0, 45.0)
        val shot = hZones(46.0, 130.0, 225.0)
        val res = SyncAnalyzer.analyzeWithBaseline(shot, base)
        assertEquals(SyncAnalyzer.SyncVerdict.TOO_EARLY, res.verdict)
        assertTrue("Expected push >= 25ms, got ${res.suggestedDeltaMs}", res.suggestedDeltaMs >= 25)
    }

    @Test
    fun testPerfectUniformBeatsBrighterHalfFrame() {
        val base = hZones(40.0, 40.0, 40.0)
        val halfFrame = SyncAnalyzer.SweepSample(150, SyncAnalyzer.analyzeWithBaseline(hZones(42.0, 140.0, 250.0), base))
        val fullFrame1 = SyncAnalyzer.SweepSample(185, SyncAnalyzer.analyzeWithBaseline(hZones(160.0, 168.0, 165.0), base))
        val fullFrame2 = SyncAnalyzer.SweepSample(210, SyncAnalyzer.analyzeWithBaseline(hZones(158.0, 165.0, 162.0), base))
        val picked = SyncAnalyzer.pickBestFromSweep(listOf(halfFrame, fullFrame1, fullFrame2))
        assertNotNull(picked)
        assertTrue(picked!!.hasPerfectFrame)
        assertTrue("Must pick full-frame >= 185ms, got ${picked.bestDelayMs}", picked.bestDelayMs >= 185)
    }

    @Test
    fun testSafeDelayRecommendationFor1_8Shutter() {
        // 前帘 170ms 全开，1/8s (125ms) 快门 -> 推荐安全中心 ~212ms
        val rec = SyncAnalyzer.recommendSafeDelayForShutter(firstFullOpenMs = 170, shutterDenom = 8)
        assertTrue("Expected 195..225ms, got $rec", rec in 195..225)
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
