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
    }

    @Test
    fun testWideProbeCovers0To720MsAndFineSweep10ms() {
        assertEquals(0, SyncAnalyzer.WIDE_PROBE_STARTS_MS.first())
        assertEquals(660, SyncAnalyzer.WIDE_PROBE_STARTS_MS.last())
        assertEquals(listOf(0, 20, 40), SyncAnalyzer.WIDE_PROBE_OFFSETS_MS)
        assertEquals(listOf(290, 300, 310, 320, 330, 340, 350), SyncAnalyzer.buildFineSweep10ms(300))
    }

    @Test
    fun testFineSweepCentroidLocksExactCenter() {
        val base = zones(35.0, 35.0, 35.0)
        val samples = listOf(
            SyncAnalyzer.SweepSample(300, SyncAnalyzer.analyzeWithBaseline(zones(36.0, 35.0, 35.0), base)),
            SyncAnalyzer.SweepSample(310, SyncAnalyzer.analyzeWithBaseline(zones(145.0, 148.0, 140.0), base)),
            SyncAnalyzer.SweepSample(320, SyncAnalyzer.analyzeWithBaseline(zones(165.0, 168.0, 162.0), base)),
            SyncAnalyzer.SweepSample(330, SyncAnalyzer.analyzeWithBaseline(zones(148.0, 150.0, 144.0), base)),
            SyncAnalyzer.SweepSample(340, SyncAnalyzer.analyzeWithBaseline(zones(36.0, 35.0, 35.0), base))
        )
        val picked = SyncAnalyzer.pickBestFromSweep(samples)
        assertNotNull(picked)
        assertTrue(picked!!.hitFlash)
        assertTrue("Expected centroid ~320ms, got ${picked.bestDelayMs}", picked.bestDelayMs in 318..322)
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
