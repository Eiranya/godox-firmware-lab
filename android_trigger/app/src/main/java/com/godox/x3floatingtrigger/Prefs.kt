package com.godox.x3floatingtrigger

import android.content.Context

object Prefs {
    private const val NAME = "godox_x3_floating_prefs"
    private const val KEY_DELAY_MS = "sync_delay_ms"
    private const val KEY_SHUTTER_X = "shutter_x"
    private const val KEY_SHUTTER_Y = "shutter_y"
    private const val KEY_BLE_CODE = "ble_radio_code"
    private const val KEY_GROUP_A_PWR = "group_a_pwr"
    private const val KEY_MODE = "device_mode"

    fun getDelayMs(ctx: Context): Int =
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).getInt(KEY_DELAY_MS, 65)

    fun setDelayMs(ctx: Context, ms: Int) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putInt(KEY_DELAY_MS, ms.coerceIn(0, 1000)).apply()
    }

    fun getShutterPos(ctx: Context): Pair<Float, Float> {
        val sp = ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
        val dm = ctx.resources.displayMetrics
        val defX = dm.widthPixels * 0.5f
        val defY = dm.heightPixels * 0.86f
        return Pair(sp.getFloat(KEY_SHUTTER_X, defX), sp.getFloat(KEY_SHUTTER_Y, defY))
    }

    fun setShutterPos(ctx: Context, x: Float, y: Float) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putFloat(KEY_SHUTTER_X, x).putFloat(KEY_SHUTTER_Y, y).apply()
    }

    fun getBleCode(ctx: Context): String =
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).getString(KEY_BLE_CODE, "000000") ?: "000000"

    fun setBleCode(ctx: Context, code: String) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putString(KEY_BLE_CODE, code).apply()
    }

    fun getGroupAPower(ctx: Context): Int =
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).getInt(KEY_GROUP_A_PWR, 50)

    fun setGroupAPower(ctx: Context, pwr: Int) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putInt(KEY_GROUP_A_PWR, pwr.coerceIn(0, 100)).apply()
    }

    fun getMode(ctx: Context): DeviceMode {
        val raw = ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).getString(KEY_MODE, DeviceMode.X3_USB.name)
        return runCatching { DeviceMode.valueOf(raw ?: DeviceMode.X3_USB.name) }.getOrDefault(DeviceMode.X3_USB)
    }

    fun setMode(ctx: Context, mode: DeviceMode) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putString(KEY_MODE, mode.name).apply()
    }
}
