package com.godox.x3floatingtrigger

import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/**
 * 闪光同步视觉分析器（纯算法层，零 Android 依赖，便于单元测试）：
 * 通过分析原厂相机刚拍出照片的上/中/下三区亮度，判断：
 * 1. 是否吃上闪光（整体亮度 vs 暗阈值）
 * 2. 是否存在卷帘电子快门黑带（顶部亮=偏早需 +Δt；底部亮=偏晚需 -Δt）
 * 3. 自动扫描多组 Δt 后选出综合得分最高（既亮又均匀）的最佳延迟。
 */
object SyncAnalyzer {

    enum class SyncVerdict {
        PERFECT,       // 全画幅均匀吃满闪光
        TOO_EARLY,     // 顶部偏亮、底部偏暗 -> 闪光太早，应增大 Δt
        TOO_LATE,      // 底部偏亮、顶部偏暗 -> 闪光太晚，应减小 Δt
        NO_FLASH,      // 整体过暗 -> 完全没吃上闪光
        BAND_MIDDLE    // 仅中间亮带 -> 快门速度可能过快（卷帘窗口太窄）
    }

    data class FrameAnalysis(
        val topLuma: Double,
        val midLuma: Double,
        val botLuma: Double,
        val avgLuma: Double,
        val uniformity: Double,      // 0.0..1.0 (minZone / maxZone)
        val score: Double,           // 综合同步分 (0..255)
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
        val allSamples: List<SweepSample>
    )

    /** 默认自动扫描阶梯（覆盖绝大多数 Android 手机原厂相机快门响应延迟 20ms..320ms） */
    val DEFAULT_SWEEP_DELAYS_MS = listOf(20, 55, 90, 130, 175, 225, 285)

    /**
     * 对一组灰度亮度矩阵（rows x cols，每像素 0..255）进行上/中/下三区分析。
     */
    fun analyzeLumaGrid(luma: IntArray, width: Int, height: Int): FrameAnalysis {
        if (luma.isEmpty() || width <= 0 || height <= 0) {
            return FrameAnalysis(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, SyncVerdict.NO_FLASH, 0, "无有效图像数据")
        }
        val r1 = (height / 3).coerceAtLeast(1)
        val r2 = ((height * 2) / 3).coerceAtLeast(r1 + 1)

        var sumTop = 0L; var cntTop = 0L
        var sumMid = 0L; var cntMid = 0L
        var sumBot = 0L; var cntBot = 0L

        for (y in 0 until height) {
            val rowOff = y * width
            for (x in 0 until width) {
                val idx = rowOff + x
                if (idx >= luma.size) break
                val v = luma[idx].coerceIn(0, 255)
                when {
                    y < r1 -> { sumTop += v; cntTop++ }
                    y < r2 -> { sumMid += v; cntMid++ }
                    else -> { sumBot += v; cntBot++ }
                }
            }
        }
        val top = if (cntTop > 0) sumTop.toDouble() / cntTop else 0.0
        val mid = if (cntMid > 0) sumMid.toDouble() / cntMid else 0.0
        val bot = if (cntBot > 0) sumBot.toDouble() / cntBot else 0.0
        return classifyZones(top, mid, bot)
    }

    fun classifyZones(top: Double, mid: Double, bot: Double): FrameAnalysis {
        val avg = (top + mid + bot) / 3.0
        val hi = max(top, max(mid, bot))
        val lo = min(top, min(mid, bot))
        val uniformity = if (hi > 1.0) (lo / hi).coerceIn(0.0, 1.0) else 0.0
        val score = avg * (0.35 + 0.65 * uniformity)

        val diffTopBot = top - bot

        return when {
            hi < 38.0 && avg < 30.0 -> FrameAnalysis(
                top, mid, bot, avg, uniformity, score,
                SyncVerdict.NO_FLASH, 0,
                "🔴 未吃上闪光 (亮度${avg.toInt()}) · 建议点✨测延迟"
            )
            uniformity >= 0.72 && avg >= 42.0 -> FrameAnalysis(
                top, mid, bot, avg, uniformity, score,
                SyncVerdict.PERFECT, 0,
                "🟢 同步完美 (亮${avg.toInt()} 匀${(uniformity * 100).toInt()}%)"
            )
            diffTopBot > 22.0 -> {
                val step = if (diffTopBot > 55.0) 25 else 15
                FrameAnalysis(
                    top, mid, bot, avg, uniformity, score,
                    SyncVerdict.TOO_EARLY, +step,
                    "🟡 顶部亮/偏早 → 自动 +${step}ms"
                )
            }
            diffTopBot < -22.0 -> {
                val step = if (abs(diffTopBot) > 55.0) 25 else 15
                FrameAnalysis(
                    top, mid, bot, avg, uniformity, score,
                    SyncVerdict.TOO_LATE, -step,
                    "🟡 底部亮/偏晚 → 自动 -${step}ms"
                )
            }
            mid > top + 20.0 && mid > bot + 20.0 -> FrameAnalysis(
                top, mid, bot, avg, uniformity, score,
                SyncVerdict.BAND_MIDDLE, 0,
                "🟠 中间亮带 · 请将专业模式快门调慢到 1/15s"
            )
            else -> FrameAnalysis(
                top, mid, bot, avg, uniformity, score,
                SyncVerdict.PERFECT, 0,
                "🟢 已同步 (亮${avg.toInt()} 匀${(uniformity * 100).toInt()}%)"
            )
        }
    }

    /**
     * 从扫描样本中选出最优延迟：优先选 PERFECT 且得分最高者，否则选综合分最高者并叠加方向微调。
     */
    fun pickBestFromSweep(samples: List<SweepSample>): SweepResult? {
        if (samples.isEmpty()) return null
        val best = samples.maxByOrNull { s ->
            val bonus = if (s.analysis.verdict == SyncVerdict.PERFECT) 40.0 else 0.0
            s.analysis.score + bonus
        } ?: return null

        val refinedDelay = (best.delayMs + best.analysis.suggestedDeltaMs).coerceIn(0, 1000)
        return SweepResult(refinedDelay, best, samples)
    }
}
