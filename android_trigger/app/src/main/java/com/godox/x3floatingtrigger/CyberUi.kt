package com.godox.x3floatingtrigger

import android.content.Context
import android.content.res.Resources
import android.graphics.Color
import android.graphics.PorterDuff
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView

/**
 * 赛博朋克霓虹视觉系统（零 Emoji · 全 Vector SVG · 极简布局自解释）
 */
object CyberUi {
    const val BG = "#06080F"
    const val SURFACE = "#0D1322"
    const val SURFACE_ALT = "#111A2E"
    const val BORDER = "#1C2A44"
    const val BORDER_GLOW = "#00F0FF"
    const val CYAN = "#00F0FF"
    const val BLUE = "#0077FF"
    const val MAGENTA = "#FF2A85"
    const val VIOLET = "#7B2FFF"
    const val GREEN = "#00E676"
    const val AMBER = "#FFB300"
    const val RED = "#FF3B5C"
    const val TEXT = "#F1F5F9"
    const val SUBTEXT = "#8FA3BF"
    const val MUTED = "#4E617E"

    fun dp(v: Int): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v.toFloat(), Resources.getSystem().displayMetrics).toInt()

    fun dp(ctx: Context, v: Int): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v.toFloat(), ctx.resources.displayMetrics).toInt()

    fun box(
        ctx: Context,
        fill: String = SURFACE,
        stroke: String = BORDER,
        radiusDp: Int = 12,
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
        radiusDp: Int = 12,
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
        background = box(ctx, bgHex, strokeHex, 9)
        setPadding(dp(ctx, 10), dp(ctx, 6), dp(ctx, 10), dp(ctx, 6))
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
        startHex: String = CYAN,
        endHex: String = BLUE,
        fgHex: String = BG,
        onClick: () -> Unit
    ): LinearLayout = LinearLayout(ctx).apply {
        orientation = LinearLayout.HORIZONTAL
        gravity = Gravity.CENTER
        background = gradientBox(ctx, startHex, endHex, 12)
        setPadding(dp(ctx, 14), dp(ctx, 12), dp(ctx, 14), dp(ctx, 12))
        if (iconRes != null) {
            val iv = icon(ctx, iconRes, 18, fgHex)
            (iv.layoutParams as LinearLayout.LayoutParams).marginEnd = dp(ctx, 7)
            addView(iv)
        }
        addView(TextView(ctx).apply {
            text = label
            textSize = 14f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.parseColor(fgHex))
        })
        setOnClickListener { onClick() }
    }
}
