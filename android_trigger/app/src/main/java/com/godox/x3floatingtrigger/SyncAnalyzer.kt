package com.godox.x3floatingtrigger

import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * 闪光同步视觉分析器 v2（差分基准 + 双轴卷帘检测 + 粗/精两阶段校准）：
 *
 * 解决 v1 核心痛点：
 * 1. 引入「无闪光环境基准照 baseline」：所有闪光判定均基于 ΔLuma = 实拍亮度 - 环境基准亮度，
 *    彻底杜绝室内亮环境下把“没吃上闪光的纯环境光照片”误判为“同步完美”！
 * 2. 双轴（垂直 上/中/下 + 水平 左/中/右）同时检测卷帘黑带，横屏/竖屏通吃。
 * 3. 两阶段扫描：宽域 12 档粗扫 (0..440ms) -> 峰值附近 3 点精扫 (-15/0/+15ms) -> 能量质心锁定窗口正中心。
 */
object SyncAnalyzer {

    enum class SyncVerdict {
        PERFECT,       // 全画幅均匀吃满闪光（ΔLuma 显著且双轴均匀）
        TOO_EARLY,     // 顶部亮/底部暗 -> 闪光太早，应增大 Δt
        TOO_LATE,      // 底部亮/顶部暗 -> 闪光太晚，应减小 Δt
        NO_FLASH,      // 与环境光无明显亮度增量 -> 未吃上闪光
        BAND_MIDDLE    // 仅中间亮带 -> 快门过快（卷帘窗口太窄）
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
        val deltaLuma: Double,       // 相对环境基准的亮度增量（无基准时为 avg）
        val uniformity: Double,      // 0.0..1.0（取垂直/水平两轴中最差均匀度，防横竖屏漏检）
        val score: Double,           // 综合同步得分
        val verdict: SyncVerdict,
        val suggestedDeltaMs: Int,   // 建议自动微调量 (+ms / -ms / 0)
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

    /** 阶段 1：宽域 12 档粗扫（以按下瞬间 t=0 起算，全覆盖 0..440ms） */
    val COARSE_SWEEP_DELAYS_MS = listOf(0, 30, 60, 90, 120, 150, 185, 220, 260, 310, 370, 440)

    /** 阶段 2：在粗扫峰值附近生成精细 3 点扫描序列（步进 15ms） */
    fun buildFineSweepDelays(centerMs: Int): List<Int> {
        return listOf(centerMs - 15, centerMs, centerMs + 15)
            .map { it.coerceIn(0, 1000) }
            .distinct()
    }

    /**
     * 对灰度亮度网格（width x height，值 0..255）提取垂直(上/中/下) + 水平(左/中/右) 6 区亮度。
     */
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

    /**
     * 核心判定：支持带环境基准 baseline（强烈推荐，彻底抗环境光误判）或无基准快速分析。
     */
    fun analyzeWithBaseline(
        shot: ZoneMetrics,
        baseline: ZoneMetrics? = null
    ): FrameAnalysis {
        // 计算各区相对环境光的有效闪光增量（无基准时直接使用绝对亮度）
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

        // 综合得分：只奖励真实闪光增量 × 均匀度
        val effectiveDelta = deltaAvg.coerceAtLeast(0.0)
        val score = effectiveDelta * (0.25 + 0.75 * uniformity)

        val noFlashThreshold = if (baseline != null) 14.0 else 32.0
        val peakThreshold = if (baseline != null) 20.0 else 40.0

        val diffV = dTop - dBot
        val diffH = dLeft - dRight
        val mainDiff = if (abs(diffV) >= abs(diffH)) diffV else diffH

        return when {
            peakDelta < peakThreshold && effectiveDelta < noFlashThreshold -> FrameAnalysis(
                shot, deltaAvg, uniformity, score,
                SyncVerdict.NO_FLASH, 0,
                "🔴 未吃上闪光 (Δ亮 ${deltaAvg.roundToInt()}) · 继续扫描或放慢快门"
            )
            uniformity >= 0.72 && effectiveDelta >= noFlashThreshold -> FrameAnalysis(
                shot, deltaAvg, uniformity, score,
                SyncVerdict.PERFECT, 0,
                "🟢 同步完美 (+${effectiveDelta.roundToInt()} 匀${(uniformity * 100).roundToInt()}%)"
            )
            mainDiff > 16.0 -> {
                val step = when {
                    mainDiff > 55.0 -> 25
                    mainDiff > 30.0 -> 15
                    else -> 10
                }
                FrameAnalysis(
                    shot, deltaAvg, uniformity, score,
                    SyncVerdict.TOO_EARLY, +step,
                    "🟡 偏早半边亮 (+${effectiveDelta.roundToInt()}) → 自动 +${step}ms"
                )
            }
            mainDiff < -16.0 -> {
                val step = when {
                    abs(mainDiff) > 55.0 -> 25
                    abs(mainDiff) > 30.0 -> 15
                    else -> 10
                }
                FrameAnalysis(
                    shot, deltaAvg, uniformity, score,
                    SyncVerdict.TOO_LATE, -step,
                    "🟡 偏晚半边亮 (+${effectiveDelta.roundToInt()}) → 自动 -${step}ms"
                )
            }
            (dMid > dTop + 15.0 && dMid > dBot + 15.0) || (dCenter > dLeft + 15.0 && dCenter > dRight + 15.0) -> FrameAnalysis(
                shot, deltaAvg, uniformity, score,
                SyncVerdict.BAND_MIDDLE, 0,
                "🟠 中间亮带 (+${effectiveDelta.roundToInt()}) · 请把快门调慢至 1/15s"
            )
            else -> FrameAnalysis(
                shot, deltaAvg, uniformity, score,
                SyncVerdict.PERFECT, 0,
                "🟢 已同步 (+${effectiveDelta.roundToInt()} 匀${(uniformity * 100).roundToInt()}%)"
            )
        }
    }

    /**
     * 从扫描样本中按得分+质心计算最佳延迟：
     * 若有多个相邻档位均吃上闪光，取前 3 高分样本的能量加权质心，自动卡在曝光窗口正中心！
     */
    fun pickBestFromSweep(samples: List<SweepSample>): SweepResult? {
        if (samples.isEmpty()) return null
        val scored = samples.sortedByDescending { s ->
            val bonus = when (s.analysis.verdict) {
                SyncVerdict.PERFECT -> 35.0
                SyncVerdict.TOO_EARLY, SyncVerdict.TOO_LATE -> 10.0
                SyncVerdict.BAND_MIDDLE -> 5.0
                SyncVerdict.NO_FLASH -> -50.0
            }
            s.analysis.score + bonus
        }
        val best = scored.first()
        val hitFlash = best.analysis.verdict != SyncVerdict.NO_FLASH

        if (!hitFlash) {
            return SweepResult(best.delayMs, best, false, samples)
        }

        // 若存在 >=2 个有效同步样本且集中在同一窗口（相差 <= 50ms），取能量加权质心锁定窗口中心
        val neighbors = samples.filter {
            it.analysis.verdict != SyncVerdict.NO_FLASH &&
                abs(it.delayMs - best.delayMs) <= 50 &&
                it.analysis.score >= best.analysis.score * 0.6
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
