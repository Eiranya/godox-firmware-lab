package io.github.shengmojiaogexing.openflashtrigger

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Path
import android.view.accessibility.AccessibilityEvent

/**
 * 无障碍快门联动服务：
 * 点击悬浮窗“闪光快门”时，通过 dispatchGesture (10ms 极速轻触) 点击系统原厂相机专业模式的真实快门位置。
 */
class ShutterAccessibilityService : AccessibilityService() {

    companion object {
        @Volatile
        var instance: ShutterAccessibilityService? = null
            private set

        fun isRunning(): Boolean = instance != null
    }

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        // 仅按需执行快门手势，不监听界面内容
    }

    override fun onInterrupt() = Unit

    override fun onDestroy() {
        super.onDestroy()
        if (instance === this) instance = null
    }

    fun tapShutter(
        x: Float,
        y: Float,
        onCompleted: (() -> Unit)? = null,
        onCancelled: (() -> Unit)? = null
    ): Boolean {
        val path = Path().apply { moveTo(x, y) }
        // 25ms 干脆点击：兼顾原厂相机识别率与超低起始延迟
        val stroke = GestureDescription.StrokeDescription(path, 0L, 25L)
        val gesture = GestureDescription.Builder().addStroke(stroke).build()
        return dispatchGesture(gesture, object : GestureResultCallback() {
            override fun onCompleted(gestureDescription: GestureDescription?) {
                onCompleted?.invoke()
            }

            override fun onCancelled(gestureDescription: GestureDescription?) {
                onCancelled?.invoke()
            }
        }, null)
    }
}
