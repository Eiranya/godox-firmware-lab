package com.godox.x3floatingtrigger

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SyncAnalyzerTest {

    @Test
    fun testNoFlashDarkFrame() {
        val res = SyncAnalyzer.classifyZones(top = 12.0, mid = 14.0, bot = 11.0)
        assertEquals(SyncAnalyzer.SyncVerdict.NO_FLASH, res.verdict)
        assertEquals(0, res.suggestedDeltaMs)
    }

    @Test
    fun testPerfectUniformFlash() {
        val res = SyncAnalyzer.classifyZones(top = 160.0, mid = 168.0, bot = 152.0)
        assertEquals(SyncAnalyzer.SyncVerdict.PERFECT, res.verdict)
        assertEquals(0, res.suggestedDeltaMs)
        assertTrue(res.uniformity > 0.85)
    }

    @Test
    fun testTooEarlyTopBrightBottomDark() {
        val res = SyncAnalyzer.classifyZones(top = 180.0, mid = 95.0, bot = 22.0)
        assertEquals(SyncAnalyzer.SyncVerdict.TOO_EARLY, res.verdict)
        assertTrue(res.suggestedDeltaMs > 0)
    }

    @Test
    fun testTooLateBottomBrightTopDark() {
        val res = SyncAnalyzer.classifyZones(top = 20.0, mid = 88.0, bot = 175.0)
        assertEquals(SyncAnalyzer.SyncVerdict.TOO_LATE, res.verdict)
        assertTrue(res.suggestedDeltaMs < 0)
    }

    @Test
    fun testSweepPicksBestDelay() {
        val samples = listOf(
            SyncAnalyzer.SweepSample(20, SyncAnalyzer.classifyZones(15.0, 14.0, 13.0)),
            SyncAnalyzer.SweepSample(60, SyncAnalyzer.classifyZones(140.0, 60.0, 18.0)),
            SyncAnalyzer.SweepSample(110, SyncAnalyzer.classifyZones(165.0, 170.0, 160.0)),
            SyncAnalyzer.SweepSample(180, SyncAnalyzer.classifyZones(18.0, 50.0, 130.0))
        )
        val picked = SyncAnalyzer.pickBestFromSweep(samples)
        assertNotNull(picked)
        assertEquals(110, picked!!.bestDelayMs)
        assertEquals(SyncAnalyzer.SyncVerdict.PERFECT, picked.bestSample.analysis.verdict)
    }
}
