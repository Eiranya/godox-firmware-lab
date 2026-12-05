package com.godox.x3floatingtrigger

import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * 闪光同步视觉分析器 v4（前帘起扫精准定位 + 全亮区自动延伸 + 目标快门中心换算）：
 *
 * 基于 OPPO 实机 1s 快门 Δt=149ms 半边亮实证：
 * - 0..135ms：未开快门 (NO_FLASH)
 * - 135..165ms：前帘起扫期 (TOO_EARLY，半边亮半边暗)
 * - 170ms+：全画幅 100% 敞开区 (PERFECT)
 *
 * v4 核心改进：
 * 1. 全画幅均匀帧 (PERFECT) 权重绝对碾压半边亮帧 (TOO_EARLY/TOO_LATE)，绝不再被高亮度半边帧骗停！
 * 2. 若精扫区间末尾仍为 TOO_EARLY（刚过前帘一半），自动向右延伸探测 (+30/+60/+95ms) 直到找到真正的 PERFECT 全亮帧！
 * 3. 支持按目标快门速度（1/8s, 1/10s, 1/15s, 1s）自动计算避开前帘起扫的安全中心 Δt！
 */
object SyncAnalyzer {

    enum class SyncVerdict {
        PERFECT,       // 全画幅均匀吃满闪光
        TOO_EARLY,     // 前帘刚扫一半（半边亮）-> 必须继续增大 Δt
        TOO_LATE,      // 后帘刚扫一半（另一半亮）-> 必须减小 Δt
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
        val hasPerfectFrame: Boolean,
        val allSamples: List<SweepSample>
    )

    /** 阶段 1：12 档无缝宽包络粗扫起点（每档发 T / T+20 / T+40ms，无缝覆盖 0..720ms） */
    val WIDE_PROBE_STARTS_MS = listOf(0, 60, 120, 180, 240, 300, 360, 420, 480, 540, 600, 660)
    val WIDE_PROBE_OFFSETS_MS = listOf(0, 20, 40)

    /** 阶段 2：命中粗扫区间后，以 15ms 步进单闪扫描（并多向右覆盖 +75ms 确保越过前帘起扫期！） */
    fun buildFineSweep(coarseStartMs: Int): List<Int> {
        return listOf(-10, 5, 20, 35, 50, 65, 85)
            .map { (coarseStartMs + it).coerceIn(0, 1000) }
            .distinct()
    }

    /** 若精扫末尾仍是 TOO_EARLY，生成继续向右推进找全亮区的延伸点 */
    fun buildExtendRightSweep(lastTestedMs: Int): List<Int> {
        return listOf(25, 55, 90)
            .map { (lastTestedMs + it).coerceIn(0, 1000) }
            .distinct()
    }

    /**
     * 已知实测最早进入全亮区的时刻 firstFullOpenMs（或前帘半开时刻），
     * 按日常目标快门速度（如 1/8s=125ms, 1/10s=100ms, 1/15s=66ms）推荐稳妥安全中心 Δt。
     */
    fun recommendSafeDelayForShutter(firstFullOpenMs: Int, shutterDenom: Int): Int {
        val shutterMs = (1000.0 / shutterDenom.coerceAtLeast(1)).roundToInt()
        val readoutMargin = 32
        val safeWindow = (shutterMs - readoutMargin).coerceAtLeast(10)
        // 落在全开窗口的 ~45% 位置，最大化抗 ±25ms 系统抖动余量
        val offset = (safeWindow * 0.45).roundToInt().coerceIn(15, 80)
        return (firstFullOpenMs + offset).coerceIn(0, 1000)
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
        // v4：大幅提高均匀度权重（uniformity^2），彻底防止“超亮半边图”打败“全屏均匀图”！
        val score = effectiveDelta * (0.10 + 0.90 * uniformity * uniformity)

        val noFlashThreshold = if (baseline != null) 10.0 else 30.0
        val peakThreshold = if (baseline != null) 15.0 else 38.0

        val diffV = dTop - dBot
        val diffH = dRight - dLeft   // OPPO 竖屏前帘从右往左扫，右亮左暗同样是偏早！
        val absV = abs(diffV)
        val absH = abs(diffH)
        val mainDiff = if (absH >= absV) diffH else diffV

        return when {
            peakDelta < peakThreshold && effectiveDelta < noFlashThreshold -> FrameAnalysis(
                shot, deltaAvg, uniformity, score,
                SyncVerdict.NO_FLASH, 0,
                "🔴 未吃上闪光 (Δ亮 ${deltaAvg.roundToInt()})"
            )
            uniformity >= 0.74 && effectiveDelta >= noFlashThreshold -> FrameAnalysis(
                shot, deltaAvg, uniformity, score,
                SyncVerdict.PERFECT, 0,
                "🟢 全画幅同步 (+${effectiveDelta.roundToInt()} 匀${(uniformity * 100).roundToInt()}%)"
            )
            mainDiff > 14.0 -> {
                val step = when {
                    mainDiff > 60.0 -> 35
                    mainDiff > 30.0 -> 25
                    else -> 15
                }
                FrameAnalysis(
                    shot, deltaAvg, uniformity, score,
                    SyncVerdict.TOO_EARLY, +step,
                    "🟡 前帘偏早半边亮 (+${effectiveDelta.roundToInt()}) → 应 +${step}ms"
                )
            }
            mainDiff < -14.0 -> {
                val step = when {
                    abs(mainDiff) > 60.0 -> 35
                    abs(mainDiff) > 30.0 -> 25
                    else -> 15
                }
                FrameAnalysis(
                    shot, deltaAvg, uniformity, score,
                    SyncVerdict.TOO_LATE, -step,
                    "🟡 后帘偏晚半边亮 (+${effectiveDelta.roundToInt()}) → 应 -${step}ms"
                )
            }
            (dMid > dTop + 14.0 && dMid > dBot + 14.0) || (dCenter > dLeft + 14.0 && dCenter > dRight + 14.0) -> FrameAnalysis(
                shot, deltaAvg, uniformity, score,
                SyncVerdict.BAND_MIDDLE, 0,
                "🟠 中间亮带 (+${effectiveDelta.roundToInt()}) · 请把快门调慢至1/8s"
            )
            else -> FrameAnalysis(
                shot, deltaAvg, uniformity, score,
                SyncVerdict.PERFECT, 0,
                "🟢 已同步 (+${effectiveDelta.roundToInt()} 匀${(uniformity * 100).roundToInt()}%)"
            )
        }
    }

    /**
     * v4 择优策略：
     * 1. 若存在 PERFECT（全画幅均匀）帧：只在 PERFECT 帧中择优，若有多档 PERFECT 则取窗口安全中心（偏离前帘至少 +20ms）！
     * 2. 若全是半边亮帧：按 suggestedDeltaMs 主动推离边缘（+35ms）避免停在起扫线上！
     */
    fun pickBestFromSweep(samples: List<SweepSample>): SweepResult? {
        if (samples.isEmpty()) return null

        val perfects = samples.filter { it.analysis.verdict == SyncVerdict.PERFECT }
        if (perfects.isNotEmpty()) {
            val sortedP = perfects.sortedBy { it.delayMs }
            val bestP = perfects.maxByOrNull { it.analysis.score }!!
            val targetMs = if (sortedP.size >= 2) {
                // 取全部全亮帧的中位数偏右一点，彻底避开前帘起扫边缘
                val midIdx = sortedP.size / 2
                sortedP[midIdx].delayMs
            } else {
                bestP.delayMs
            }
            return SweepResult(targetMs.coerceIn(0, 1000), bestP, true, true, samples)
        }

        val hits = samples.filter { it.analysis.verdict != SyncVerdict.NO_FLASH }
        if (hits.isEmpty()) {
            return SweepResult(samples.first().delayMs, samples.first(), false, false, samples)
        }
        val bestHit = hits.maxByOrNull { it.analysis.score }!!
        val pushed = (bestHit.delayMs + bestHit.analysis.suggestedDeltaMs).coerceIn(0, 1000)
        return SweepResult(pushed, bestHit, true, false, samples)
    }
}
