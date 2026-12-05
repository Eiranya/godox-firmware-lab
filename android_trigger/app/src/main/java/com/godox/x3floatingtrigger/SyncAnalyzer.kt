package com.godox.x3floatingtrigger

import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * 闪光同步视觉分析器 v3（宽包络 3 连探针无缝粗扫 + 10ms 单闪精扫 + 差分基准）：
 *
 * 彻底解决「完全卡不到点」的两大物理难题：
 * 1. 宽包络粗扫：覆盖 0..720ms，每档 T 发射 [T, T+20ms, T+40ms] 三连探针（60ms 无缝宽带），
 *    无论手机快门滞后在 0..720ms 的哪一毫秒，都不可能从步进缝隙中漏过去！
 * 2. 10ms 单闪精扫：粗扫命中区间 [hitT, hitT+60ms] 后，自动在 [hitT-10 .. hitT+50] 以 10ms 步进单闪精测，
 *    通过能量加权质心锁定曝光窗口正中心！
 * 3. 无闪光环境光基准差分（ΔLuma = 实拍 - 基准），彻底杜绝室内环境光误判。
 */
object SyncAnalyzer {

    enum class SyncVerdict {
        PERFECT,       // 全画幅均匀吃满闪光
        TOO_EARLY,     // 顶部/左侧偏亮 -> 偏早，应增大 Δt
        TOO_LATE,      // 底部/右侧偏亮 -> 偏晚，应减小 Δt
        NO_FLASH,      // 与环境基准无明显亮度增量 -> 未吃上闪光
        BAND_MIDDLE    // 仅中间亮带 -> 快门速度过快
    }

    data class ZoneMetrics(
        val top: Double,
        val mid: Double,
        val bot: Double,
        val left: Double,
        val center: Double,
        val right: Double,
        val avg: Double
    )

    data class FrameAnalysis(
        val metrics: ZoneMetrics,
        val deltaLuma: Double,
        val uniformity: Double,
        val score: Double,
        val verdict: SyncVerdict,
        val suggestedDeltaMs: Int,
        val summary: String
    )

    data class SweepSample(
        val delayMs: Int,
        val analysis: FrameAnalysis
    )

    data class SweepResult(
        val bestDelayMs: Int,
        val bestSample: SweepSample,
        val hitFlash: Boolean,
        val allSamples: List<SweepSample>
    )

    /** 阶段 1：12 档无缝宽包络粗扫起点（每档发 T / T+20 / T+40ms，无缝覆盖 0..720ms） */
    val WIDE_PROBE_STARTS_MS = listOf(0, 60, 120, 180, 240, 300, 360, 420, 480, 540, 600, 660)

    /** 宽包络每档内的 3 连探针相对偏移 */
    val WIDE_PROBE_OFFSETS_MS = listOf(0, 20, 40)

    /** 阶段 2：在命中的 60ms 区间内以 10ms 步进做单闪精细扫描 */
    fun buildFineSweep10ms(coarseStartMs: Int): List<Int> {
        return listOf(-10, 0, 10, 20, 30, 40, 50)
            .map { (coarseStartMs + it).coerceIn(0, 1000) }
            .distinct()
    }

    fun extractZones(luma: IntArray, width: Int, height: Int): ZoneMetrics {
        if (luma.isEmpty() || width <= 0 || height <= 0) {
            return ZoneMetrics(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        }
        val r1 = (height / 3).coerceAtLeast(1)
        val r2 = ((height * 2) / 3).coerceAtLeast(r1 + 1)
        val c1 = (width / 3).coerceAtLeast(1)
        val c2 = ((width * 2) / 3).coerceAtLeast(c1 + 1)

        var sTop = 0L; var nTop = 0L
        var sMid = 0L; var nMid = 0L
        var sBot = 0L; var nBot = 0L
        var sLeft = 0L; var nLeft = 0L
        var sCenter = 0L; var nCenter = 0L
        var sRight = 0L; var nRight = 0L
        var sAll = 0L; var nAll = 0L

        for (y in 0 until height) {
            val rowOff = y * width
            for (x in 0 until width) {
                val idx = rowOff + x
                if (idx >= luma.size) break
                val v = luma[idx].coerceIn(0, 255)
                sAll += v; nAll++
                when {
                    y < r1 -> { sTop += v; nTop++ }
                    y < r2 -> { sMid += v; nMid++ }
                    else -> { sBot += v; nBot++ }
                }
                when {
                    x < c1 -> { sLeft += v; nLeft++ }
                    x < c2 -> { sCenter += v; nCenter++ }
                    else -> { sRight += v; nRight++ }
                }
            }
        }
        fun avg(s: Long, n: Long) = if (n > 0) s.toDouble() / n else 0.0
        return ZoneMetrics(
            top = avg(sTop, nTop),
            mid = avg(sMid, nMid),
            bot = avg(sBot, nBot),
            left = avg(sLeft, nLeft),
            center = avg(sCenter, nCenter),
            right = avg(sRight, nRight),
            avg = avg(sAll, nAll)
        )
    }

    fun analyzeWithBaseline(
        shot: ZoneMetrics,
        baseline: ZoneMetrics? = null
    ): FrameAnalysis {
        val dTop = if (baseline != null) (shot.top - baseline.top).coerceAtLeast(0.0) else shot.top
        val dMid = if (baseline != null) (shot.mid - baseline.mid).coerceAtLeast(0.0) else shot.mid
        val dBot = if (baseline != null) (shot.bot - baseline.bot).coerceAtLeast(0.0) else shot.bot
        val dLeft = if (baseline != null) (shot.left - baseline.left).coerceAtLeast(0.0) else shot.left
        val dCenter = if (baseline != null) (shot.center - baseline.center).coerceAtLeast(0.0) else shot.center
        val dRight = if (baseline != null) (shot.right - baseline.right).coerceAtLeast(0.0) else shot.right
        val deltaAvg = if (baseline != null) (shot.avg - baseline.avg) else shot.avg

        val vMax = max(dTop, max(dMid, dBot))
        val vMin = min(dTop, min(dMid, dBot))
        val hMax = max(dLeft, max(dCenter, dRight))
        val hMin = min(dLeft, min(dCenter, dRight))
        val peakDelta = max(vMax, hMax)

        val vUnif = if (vMax > 1.0) (vMin / vMax).coerceIn(0.0, 1.0) else 0.0
        val hUnif = if (hMax > 1.0) (hMin / hMax).coerceIn(0.0, 1.0) else 0.0
        val uniformity = min(vUnif, hUnif)

        val effectiveDelta = deltaAvg.coerceAtLeast(0.0)
        val score = effectiveDelta * (0.25 + 0.75 * uniformity)

        val noFlashThreshold = if (baseline != null) 10.0 else 30.0
        val peakThreshold = if (baseline != null) 15.0 else 38.0

        val diffV = dTop - dBot
        val diffH = dLeft - dRight
        val mainDiff = if (abs(diffV) >= abs(diffH)) diffV else diffH

        return when {
            peakDelta < peakThreshold && effectiveDelta < noFlashThreshold -> FrameAnalysis(
                shot, deltaAvg, uniformity, score,
                SyncVerdict.NO_FLASH, 0,
                "🔴 未吃上闪光 (Δ亮 ${deltaAvg.roundToInt()})"
            )
            uniformity >= 0.72 && effectiveDelta >= noFlashThreshold -> FrameAnalysis(
                shot, deltaAvg, uniformity, score,
                SyncVerdict.PERFECT, 0,
                "🟢 同步完美 (+${effectiveDelta.roundToInt()} 匀${(uniformity * 100).roundToInt()}%)"
            )
            mainDiff > 14.0 -> {
                val step = when {
                    mainDiff > 50.0 -> 20
                    mainDiff > 26.0 -> 12
                    else -> 8
                }
                FrameAnalysis(
                    shot, deltaAvg, uniformity, score,
                    SyncVerdict.TOO_EARLY, +step,
                    "🟡 偏早半边亮 (+${effectiveDelta.roundToInt()}) → +${step}ms"
                )
            }
            mainDiff < -14.0 -> {
                val step = when {
                    abs(mainDiff) > 50.0 -> 20
                    abs(mainDiff) > 26.0 -> 12
                    else -> 8
                }
                FrameAnalysis(
                    shot, deltaAvg, uniformity, score,
                    SyncVerdict.TOO_LATE, -step,
                    "🟡 偏晚半边亮 (+${effectiveDelta.roundToInt()}) → -${step}ms"
                )
            }
            (dMid > dTop + 14.0 && dMid > dBot + 14.0) || (dCenter > dLeft + 14.0 && dCenter > dRight + 14.0) -> FrameAnalysis(
                shot, deltaAvg, uniformity, score,
                SyncVerdict.BAND_MIDDLE, 0,
                "🟠 中间亮带 (+${effectiveDelta.roundToInt()}) · 建议快门1/15s"
            )
            else -> FrameAnalysis(
                shot, deltaAvg, uniformity, score,
                SyncVerdict.PERFECT, 0,
                "🟢 已同步 (+${effectiveDelta.roundToInt()} 匀${(uniformity * 100).roundToInt()}%)"
            )
        }
    }

    fun pickBestFromSweep(samples: List<SweepSample>): SweepResult? {
        if (samples.isEmpty()) return null
        val scored = samples.sortedByDescending { s ->
            val bonus = when (s.analysis.verdict) {
                SyncVerdict.PERFECT -> 35.0
                SyncVerdict.TOO_EARLY, SyncVerdict.TOO_LATE -> 12.0
                SyncVerdict.BAND_MIDDLE -> 6.0
                SyncVerdict.NO_FLASH -> -50.0
            }
            s.analysis.score + bonus
        }
        val best = scored.first()
        val hitFlash = best.analysis.verdict != SyncVerdict.NO_FLASH
        if (!hitFlash) return SweepResult(best.delayMs, best, false, samples)

        val neighbors = samples.filter {
            it.analysis.verdict != SyncVerdict.NO_FLASH &&
                abs(it.delayMs - best.delayMs) <= 35 &&
                it.analysis.score >= best.analysis.score * 0.65
        }
        val refined = if (neighbors.size >= 2) {
            val wSum = neighbors.sumOf { it.analysis.score.coerceAtLeast(1.0) }
            val weighted = neighbors.sumOf { it.delayMs * it.analysis.score.coerceAtLeast(1.0) } / wSum
            weighted.roundToInt().coerceIn(0, 1000)
        } else {
            (best.delayMs + best.analysis.suggestedDeltaMs).coerceIn(0, 1000)
        }
        return SweepResult(refined, best, true, samples)
    }
}
