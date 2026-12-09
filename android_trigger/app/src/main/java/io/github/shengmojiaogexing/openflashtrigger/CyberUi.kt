package io.github.shengmojiaogexing.openflashtrigger

import android.content.Context
import android.content.res.Resources
import android.graphics.Color
import android.graphics.PorterDuff
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView

/**
 * Aurora Studio 深空极光视觉系统（零 Emoji · 全 Vector SVG · 极简自解释）。
 * 配色提取自 Aurora Studio 中控台：#0B0D12 深空底、#141821 玻璃卡、#6FA8A5 极光青、#7DD3CF 高光、#E2BAC8 淡粉柔光。
 * 保持 CyberUi 对象名与常量名 100% 向后兼容 AiRetouchActivity 等既有页面。
 */
object CyberUi {
    const val BG = "#0B0D12"
    const val SURFACE = "#141821"
    const val SURFACE_ALT = "#1B2130"
    const val SURFACE_INPUT = "#0E1118"
    const val BORDER = "#242B3A"
    const val BORDER_GLOW = "#6FA8A5"

    const val CYAN = "#7DD3CF"       // Aurora 极光青高光
    const val ACCENT = "#6FA8A5"     // Aurora 主按钮强调青绿
    const val BLUE = "#4A7F84"       // 深青渐变尾色
    const val MAGENTA = "#E2BAC8"    // Aurora 极光淡粉柔光
    const val VIOLET = "#8F7BA8"     // 柔紫渐变尾色
    const val GREEN = "#34D399"      // 状态在线绿
    const val AMBER = "#F59E0B"      // 警示/造型灯暖琥珀
    const val RED = "#F87171"        // 离线/危险红
    const val TEXT = "#F3F4F6"
    const val SUBTEXT = "#9CA3AF"
    const val MUTED = "#6B7280"

    fun dp(v: Int): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v.toFloat(), Resources.getSystem().displayMetrics).toInt()

    fun dp(ctx: Context, v: Int): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v.toFloat(), ctx.resources.displayMetrics).toInt()

    fun box(
        ctx: Context,
        fill: String = SURFACE,
        stroke: String = BORDER,
        radiusDp: Int = 14,
        strokeDp: Int = 1
    ): GradientDrawable = GradientDrawable().apply {
        setColor(Color.parseColor(fill))
        if (strokeDp > 0) setStroke(dp(ctx, strokeDp), Color.parseColor(stroke))
        cornerRadius = dp(ctx, radiusDp).toFloat()
    }

    fun gradientBox(
        ctx: Context,
        startHex: String,
        endHex: String,
        radiusDp: Int = 14,
        strokeHex: String? = null
    ): GradientDrawable = GradientDrawable(
        GradientDrawable.Orientation.TL_BR,
        intArrayOf(Color.parseColor(startHex), Color.parseColor(endHex))
    ).apply {
        cornerRadius = dp(ctx, radiusDp).toFloat()
        if (strokeHex != null) setStroke(dp(ctx, 1), Color.parseColor(strokeHex))
    }

    fun icon(ctx: Context, resId: Int, sizeDp: Int = 18, tintHex: String = TEXT): ImageView =
        ImageView(ctx).apply {
            setImageResource(resId)
            setColorFilter(Color.parseColor(tintHex), PorterDuff.Mode.SRC_IN)
            val s = dp(ctx, sizeDp)
            layoutParams = LinearLayout.LayoutParams(s, s)
        }

    fun iconBtn(
        ctx: Context,
        resId: Int,
        tintHex: String = CYAN,
        bgHex: String = SURFACE_ALT,
        strokeHex: String = BORDER,
        sizeDp: Int = 36,
        iconDp: Int = 18,
        onClick: () -> Unit
    ): LinearLayout = LinearLayout(ctx).apply {
        gravity = Gravity.CENTER
        background = box(ctx, bgHex, strokeHex, 10)
        val s = dp(ctx, sizeDp)
        layoutParams = LinearLayout.LayoutParams(s, s)
        addView(icon(ctx, resId, iconDp, tintHex))
        setOnClickListener { onClick() }
    }

    fun chip(
        ctx: Context,
        label: String,
        iconRes: Int? = null,
        bgHex: String = SURFACE_ALT,
        strokeHex: String = BORDER,
        fgHex: String = TEXT,
        mono: Boolean = false,
        onClick: (() -> Unit)? = null
    ): LinearLayout = LinearLayout(ctx).apply {
        orientation = LinearLayout.HORIZONTAL
        gravity = Gravity.CENTER_VERTICAL
        background = box(ctx, bgHex, strokeHex, 10)
        setPadding(dp(ctx, 10), dp(ctx, 7), dp(ctx, 10), dp(ctx, 7))
        if (iconRes != null) {
            val iv = icon(ctx, iconRes, 14, fgHex)
            (iv.layoutParams as LinearLayout.LayoutParams).marginEnd = dp(ctx, 5)
            addView(iv)
        }
        addView(TextView(ctx).apply {
            text = label
            textSize = 12f
            typeface = if (mono) Typeface.MONOSPACE else Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor(fgHex))
        })
        if (onClick != null) setOnClickListener { onClick() }
    }

    fun statusDot(ctx: Context, colorHex: String, sizeDp: Int = 8): View = View(ctx).apply {
        val s = dp(ctx, sizeDp)
        layoutParams = LinearLayout.LayoutParams(s, s)
        background = GradientDrawable().apply {
            shape = GradientDrawable.OVAL
            setColor(Color.parseColor(colorHex))
        }
    }

    fun neonButton(
        ctx: Context,
        label: String,
        iconRes: Int? = null,
        startHex: String = ACCENT,
        endHex: String = BLUE,
        fgHex: String = BG,
        onClick: () -> Unit
    ): LinearLayout = LinearLayout(ctx).apply {
        orientation = LinearLayout.HORIZONTAL
        gravity = Gravity.CENTER
        background = gradientBox(ctx, startHex, endHex, 12)
        setPadding(dp(ctx, 14), dp(ctx, 12), dp(ctx, 14), dp(ctx, 12))
        if (iconRes != null) {
            val iv = icon(ctx, iconRes, 17, fgHex)
            (iv.layoutParams as LinearLayout.LayoutParams).marginEnd = dp(ctx, 7)
            addView(iv)
        }
        addView(TextView(ctx).apply {
            text = label
            textSize = 13.5f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor(fgHex))
        })
        setOnClickListener { onClick() }
    }
}
