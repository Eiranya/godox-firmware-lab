package io.github.shengmojiaogexing.openflashtrigger

import android.content.Context

object Prefs {
    private const val NAME = "godox_x3_floating_prefs"
    private const val KEY_DELAY_MS = "sync_delay_ms"
    private const val KEY_SHUTTER_PORT_X = "shutter_port_x"
    private const val KEY_SHUTTER_PORT_Y = "shutter_port_y"
    private const val KEY_SHUTTER_LAND_X = "shutter_land_x"
    private const val KEY_SHUTTER_LAND_Y = "shutter_land_y"
    private const val KEY_BIG_BTN_PORT_X = "big_btn_port_x"
    private const val KEY_BIG_BTN_PORT_Y = "big_btn_port_y"
    private const val KEY_BIG_BTN_LAND_X = "big_btn_land_x"
    private const val KEY_BIG_BTN_LAND_Y = "big_btn_land_y"
    private const val KEY_BLE_CODE = "ble_radio_code"
    private const val KEY_GROUP_A_PWR = "group_a_pwr"
    private const val KEY_MODE = "device_mode"
    private const val KEY_AUTO_MONITOR = "auto_monitor_sync"
    private const val KEY_DOUBLE_FLASH = "double_flash_envelope"
    private const val KEY_LAST_CALIB = "last_calib_summary"
    private const val KEY_AI_PROVIDER = "ai_provider"
    private const val KEY_AI_BASE_URL = "ai_base_url"
    private const val KEY_AI_API_KEY = "ai_api_key"
    private const val KEY_AI_MODEL = "ai_model"
    private const val KEY_BOUND_LIGHTS_JSON = "bound_lights_json_v1"
    private const val KEY_GROUP_STATES_JSON = "group_states_json_v1"
    private const val KEY_TIMELINE_JSON = "timeline_steps_json_v1"
    private const val KEY_MESH_SEQ = "godox_mesh_seq"
    private const val KEY_ACTIVE_GROUP = "floating_active_group"
    private const val KEY_SYNERGY_ENABLED = "light_synergy_enabled"

    fun isLandscape(ctx: Context): Boolean {
        val dm = ctx.resources.displayMetrics
        return dm.widthPixels > dm.heightPixels
    }

    fun getDelayMs(ctx: Context): Int =
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).getInt(KEY_DELAY_MS, 120)

    fun setDelayMs(ctx: Context, ms: Int) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putInt(KEY_DELAY_MS, ms.coerceIn(0, 1000)).apply()
    }

    /** 自动按当前横屏/竖屏读取对应的原厂相机快门标定坐标 */
    fun getShutterPos(ctx: Context, landscape: Boolean = isLandscape(ctx)): Pair<Float, Float> {
        val sp = ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
        val dm = ctx.resources.displayMetrics
        return if (landscape) {
            val defX = dm.widthPixels * 0.90f
            val defY = dm.heightPixels * 0.50f
            Pair(sp.getFloat(KEY_SHUTTER_LAND_X, defX), sp.getFloat(KEY_SHUTTER_LAND_Y, defY))
        } else {
            val defX = dm.widthPixels * 0.50f
            val defY = dm.heightPixels * 0.86f
            Pair(sp.getFloat(KEY_SHUTTER_PORT_X, defX), sp.getFloat(KEY_SHUTTER_PORT_Y, defY))
        }
    }

    fun setShutterPos(ctx: Context, x: Float, y: Float, landscape: Boolean = isLandscape(ctx)) {
        val ed = ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).edit()
        if (landscape) {
            ed.putFloat(KEY_SHUTTER_LAND_X, x).putFloat(KEY_SHUTTER_LAND_Y, y)
        } else {
            ed.putFloat(KEY_SHUTTER_PORT_X, x).putFloat(KEY_SHUTTER_PORT_Y, y)
        }
        ed.apply()
    }

    fun getBigBtnPos(ctx: Context, landscape: Boolean = isLandscape(ctx)): Pair<Int, Int> {
        val sp = ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
        val dm = ctx.resources.displayMetrics
        return if (landscape) {
            val defX = (dm.widthPixels * 0.76f).toInt()
            val defY = (dm.heightPixels * 0.62f).toInt()
            Pair(sp.getInt(KEY_BIG_BTN_LAND_X, defX), sp.getInt(KEY_BIG_BTN_LAND_Y, defY))
        } else {
            val defX = (dm.widthPixels * 0.72f).toInt()
            val defY = (dm.heightPixels * 0.66f).toInt()
            Pair(sp.getInt(KEY_BIG_BTN_PORT_X, defX), sp.getInt(KEY_BIG_BTN_PORT_Y, defY))
        }
    }

    fun setBigBtnPos(ctx: Context, x: Int, y: Int, landscape: Boolean = isLandscape(ctx)) {
        val ed = ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).edit()
        if (landscape) {
            ed.putInt(KEY_BIG_BTN_LAND_X, x).putInt(KEY_BIG_BTN_LAND_Y, y)
        } else {
            ed.putInt(KEY_BIG_BTN_PORT_X, x).putInt(KEY_BIG_BTN_PORT_Y, y)
        }
        ed.apply()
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

    fun isAutoMonitorEnabled(ctx: Context): Boolean =
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).getBoolean(KEY_AUTO_MONITOR, true)

    fun setAutoMonitorEnabled(ctx: Context, enabled: Boolean) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putBoolean(KEY_AUTO_MONITOR, enabled).apply()
    }

    fun isDoubleFlashEnabled(ctx: Context): Boolean =
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).getBoolean(KEY_DOUBLE_FLASH, false)

    fun setDoubleFlashEnabled(ctx: Context, enabled: Boolean) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putBoolean(KEY_DOUBLE_FLASH, enabled).apply()
    }

    fun getLastCalibSummary(ctx: Context): String =
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .getString(KEY_LAST_CALIB, "UNCALIBRATED")
            ?: "UNCALIBRATED"

    fun setLastCalibSummary(ctx: Context, text: String) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putString(KEY_LAST_CALIB, text).apply()
    }

    fun getAiProvider(ctx: Context): AiRetouchClient.Provider {
        val raw = ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .getString(KEY_AI_PROVIDER, AiRetouchClient.Provider.GRS.name)
        return runCatching { AiRetouchClient.Provider.valueOf(raw ?: "") }
            .getOrDefault(AiRetouchClient.Provider.GRS)
    }

    fun setAiProvider(ctx: Context, p: AiRetouchClient.Provider) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putString(KEY_AI_PROVIDER, p.name).apply()
    }

    fun getAiBaseUrl(ctx: Context): String = getAiBaseUrl(ctx, getAiProvider(ctx))

    fun getAiBaseUrl(ctx: Context, p: AiRetouchClient.Provider): String =
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .getString("${KEY_AI_BASE_URL}_${p.name}", null)
            ?.takeIf { it.isNotBlank() }
            ?: p.defaultUrl

    fun setAiBaseUrl(ctx: Context, url: String) = setAiBaseUrl(ctx, getAiProvider(ctx), url)

    fun setAiBaseUrl(ctx: Context, p: AiRetouchClient.Provider, url: String) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putString("${KEY_AI_BASE_URL}_${p.name}", url.trim()).apply()
    }

    fun getAiApiKey(ctx: Context): String = getAiApiKey(ctx, getAiProvider(ctx))

    fun getAiApiKey(ctx: Context, p: AiRetouchClient.Provider): String =
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .getString("${KEY_AI_API_KEY}_${p.name}", "") ?: ""

    fun setAiApiKey(ctx: Context, key: String) = setAiApiKey(ctx, getAiProvider(ctx), key)

    fun setAiApiKey(ctx: Context, p: AiRetouchClient.Provider, key: String) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putString("${KEY_AI_API_KEY}_${p.name}", key.trim()).apply()
    }

    fun getAiModel(ctx: Context): String = getAiModel(ctx, getAiProvider(ctx))

    fun getAiModel(ctx: Context, p: AiRetouchClient.Provider): String =
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .getString("${KEY_AI_MODEL}_${p.name}", null)
            ?.takeIf { it.isNotBlank() }
            ?: p.defaultModel

    fun setAiModel(ctx: Context, model: String) = setAiModel(ctx, getAiProvider(ctx), model)

    fun setAiModel(ctx: Context, p: AiRetouchClient.Provider, model: String) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putString("${KEY_AI_MODEL}_${p.name}", model.trim()).apply()
    }

    fun getBoundLightsJson(ctx: Context): String? =
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).getString(KEY_BOUND_LIGHTS_JSON, null)

    fun setBoundLightsJson(ctx: Context, json: String) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putString(KEY_BOUND_LIGHTS_JSON, json).apply()
    }

    fun getGroupStatesJson(ctx: Context): String? =
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).getString(KEY_GROUP_STATES_JSON, null)

    fun setGroupStatesJson(ctx: Context, json: String) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putString(KEY_GROUP_STATES_JSON, json).apply()
    }

    fun getTimelineJson(ctx: Context): String? =
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).getString(KEY_TIMELINE_JSON, null)

    fun setTimelineJson(ctx: Context, json: String) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putString(KEY_TIMELINE_JSON, json).apply()
    }

    fun nextMeshSeq(ctx: Context, step: Int = 1): Int {
        val sp = ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
        val cur = sp.getInt(KEY_MESH_SEQ, 100)
        val next = (cur + step.coerceAtLeast(1)) and 0x00FFFFFF
        sp.edit().putInt(KEY_MESH_SEQ, next.coerceAtLeast(1)).apply()
        return cur
    }

    fun getActiveGroup(ctx: Context): Int =
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).getInt(KEY_ACTIVE_GROUP, 0).coerceIn(0, 5)

    fun setActiveGroup(ctx: Context, groupIndex: Int) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putInt(KEY_ACTIVE_GROUP, groupIndex.coerceIn(0, 5)).apply()
    }

    fun isSynergyEnabled(ctx: Context): Boolean =
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).getBoolean(KEY_SYNERGY_ENABLED, true)

    fun setSynergyEnabled(ctx: Context, enabled: Boolean) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
            .edit().putBoolean(KEY_SYNERGY_ENABLED, enabled).apply()
    }
}
