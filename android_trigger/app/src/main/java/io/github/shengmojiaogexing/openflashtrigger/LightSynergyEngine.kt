package io.github.shengmojiaogexing.openflashtrigger

import android.content.Context
import android.os.Handler
import android.os.Looper
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit

enum class SyncPolicy(val label: String) {
    FOLLOW("常亮"),
    FLASH("闪光"),
    BOTH("协同")
}

enum class LightWorkMode(val label: String) {
    CCT("CCT"),
    HSI("HSI"),
    FX("FX")
}

data class BoundLight(
    val mac: String,
    var name: String,
    var brand: LightBrand,
    var boundGroup: Int = 0,          // 0..5 -> A..F, -1 -> 未绑定
    var policy: SyncPolicy = SyncPolicy.BOTH,
    var mode: LightWorkMode = LightWorkMode.CCT,
    var powerOn: Boolean = true,
    var dim: Int = 50,                // 0..100
    var cctKelvin: Int = 5600,        // 2500..9900
    var gm: Int = 0,                  // -50..+50
    var hue: Int = 0,                 // 0..360
    var sat: Int = 100,               // 0..100
    var fxGrp: Int = 1,               // 1..9
    var fxSub: Int = 1,               // 1..4
    var flashPulseMs: Int = 90,       // 30..400 ms
    var flashBaseDim: Int = 0,        // 闪光模式待命底亮 0..100
    var meshDstAddr: Int = 0x0002,
    var meshIvIndex: Int = BleLightProtocols.GodoxMesh.TELINK_DEFAULT_IV_INDEX,
    var meshNetKeyHex: String = "a1d7364cd842ad18c17c74656c696e6b",
    var meshAppKeyHex: String = "a2964771734fbd76e3b474656c696e6b",
    var isLcp: Boolean = false
)

data class TriggerGroupState(
    val groupIndex: Int,              // 0..5 -> A..F
    var powerRaw: Int = 0x1E,         // 0x00=1/1, 0x14=1/4, 0x1E=1/8, 0x32=1/32, 0x64=1/1024, 0xFF=OFF
    var modelingOn: Boolean = false,
    var cctKelvin: Int = 5600
) {
    val label: String get() = ('A' + groupIndex).toString()
    val powerText: String get() = BleLightProtocols.GodoxPowerCodec.formatPowerRaw(powerRaw)
    val dimPercent: Int get() = BleLightProtocols.GodoxPowerCodec.powerRawToDim(powerRaw)
}

data class TimelineStep(
    var targetGroup: Int = 0,         // 0..5 -> A..F, -1 -> ALL
    var mode: LightWorkMode = LightWorkMode.CCT,
    var dim: Int = 80,
    var cctKelvin: Int = 5600,
    var hue: Int = 0,
    var sat: Int = 100,
    var fxGrp: Int = 1,
    var fxSub: Int = 1,
    var durationMs: Int = 1200,
    var waitTrigger: Boolean = false
)

/**
 * 引闪器 Group A–F ↔ 三品牌蓝牙常亮灯 双向协同与 16 步灯光编程引擎。
 *
 * 正向：手机 App / 悬浮窗调 A–F 组功率、色温、造型灯、按闪光快门 -> 同步驱动引闪器 + 该组绑定的所有蓝牙常亮灯；
 * 反向：X3 (USB HID IN) / X3 Pro (BLE Notify) 物理机身调参或相机热靴按快门 -> 毫秒级驱动对应组别常亮灯跟随调参或爆闪。
 */
object LightSynergyEngine {

    const val MAX_TIMELINE_STEPS = 16

    private var appCtx: Context? = null
    private val mainHandler = Handler(Looper.getMainLooper())
    private val tlExecutor = Executors.newSingleThreadScheduledExecutor()
    private val listeners = CopyOnWriteArrayList<() -> Unit>()

    private val lights = ArrayList<BoundLight>()
    private val groups = Array(6) { TriggerGroupState(it) }
    private val timeline = ArrayList<TimelineStep>()

    @Volatile
    var synergyEnabled: Boolean = true
        private set

    @Volatile
    var timelinePlaying: Boolean = false
        private set

    @Volatile
    var timelineLoop: Boolean = true

    @Volatile
    var timelineActiveStep: Int = -1
        private set

    @Volatile
    var lastMirrorLog: String = "IDLE"
        private set

    private var tlFuture: ScheduledFuture<*>? = null
    private var initialized = false

    fun init(ctx: Context) {
        val ac = ctx.applicationContext
        appCtx = ac
        BleLightManager.init(ac)
        if (initialized) return
        initialized = true
        synergyEnabled = Prefs.isSynergyEnabled(ac)
        loadFromPrefs(ac)
        if (timeline.isEmpty()) loadPreset(0, save = false)
    }

    fun addListener(l: () -> Unit) {
        if (!listeners.contains(l)) listeners.add(l)
    }

    fun removeListener(l: () -> Unit) {
        listeners.remove(l)
    }

    private fun notifyStateChanged() {
        mainHandler.post { listeners.forEach { runCatching { it() } } }
    }

    fun setSynergyEnabled(enabled: Boolean) {
        synergyEnabled = enabled
        appCtx?.let { Prefs.setSynergyEnabled(it, enabled) }
        notifyStateChanged()
    }

    // =========================================================================
    // 组状态 & 灯具固定绑定管理
    // =========================================================================

    @Synchronized
    fun getGroups(): List<TriggerGroupState> = groups.map { it.copy() }

    @Synchronized
    fun getGroup(groupIndex: Int): TriggerGroupState = groups[groupIndex.coerceIn(0, 5)].copy()

    @Synchronized
    fun getBoundLights(): List<BoundLight> = lights.map { it.copy() }

    @Synchronized
    fun getLightsInGroup(groupIndex: Int): List<BoundLight> =
        lights.filter { it.boundGroup == groupIndex }.map { it.copy() }

    @Synchronized
    fun upsertLight(light: BoundLight) {
        val key = light.mac.uppercase()
        val idx = lights.indexOfFirst { it.mac.equals(key, ignoreCase = true) }
        val normalized = light.copy(mac = key)
        if (idx >= 0) lights[idx] = normalized else lights.add(normalized)
        saveLights()
        notifyStateChanged()
    }

    @Synchronized
    fun removeLight(mac: String) {
        val key = mac.uppercase()
        BleLightManager.disconnect(key)
        lights.removeAll { it.mac.equals(key, ignoreCase = true) }
        saveLights()
        notifyStateChanged()
    }

    @Synchronized
    fun bindLightToGroup(mac: String, groupIndex: Int) {
        val target = lights.firstOrNull { it.mac.equals(mac, ignoreCase = true) } ?: return
        target.boundGroup = groupIndex.coerceIn(-1, 5)
        if (target.boundGroup in 0..5) {
            val g = groups[target.boundGroup]
            target.cctKelvin = g.cctKelvin
            if (target.policy == SyncPolicy.FLASH) {
                BleLightManager.armFlashStandby(target)
            } else {
                target.dim = g.dimPercent
                target.powerOn = g.powerRaw != 0xFF
                BleLightManager.applyLightState(target)
            }
        }
        saveLights()
        notifyStateChanged()
    }

    @Synchronized
    fun updateLightPolicy(mac: String, policy: SyncPolicy) {
        val target = lights.firstOrNull { it.mac.equals(mac, ignoreCase = true) } ?: return
        target.policy = policy
        if (policy == SyncPolicy.FLASH) {
            BleLightManager.armFlashStandby(target)
        } else {
            BleLightManager.applyLightState(target)
        }
        saveLights()
        notifyStateChanged()
    }

    @Synchronized
    fun updateLightParams(
        mac: String,
        powerOn: Boolean? = null,
        dim: Int? = null,
        cctKelvin: Int? = null,
        gm: Int? = null,
        mode: LightWorkMode? = null,
        hue: Int? = null,
        sat: Int? = null,
        fxGrp: Int? = null,
        fxSub: Int? = null,
        flashPulseMs: Int? = null,
        flashBaseDim: Int? = null,
        meshDstAddr: Int? = null,
        meshNetKeyHex: String? = null,
        meshAppKeyHex: String? = null
    ) {
        val target = lights.firstOrNull { it.mac.equals(mac, ignoreCase = true) } ?: return
        powerOn?.let { target.powerOn = it }
        dim?.let { target.dim = it.coerceIn(0, 100) }
        cctKelvin?.let { target.cctKelvin = it.coerceIn(2500, 9900) }
        gm?.let { target.gm = it.coerceIn(-50, 50) }
        mode?.let { target.mode = it }
        hue?.let { target.hue = it.coerceIn(0, 360) }
        sat?.let { target.sat = it.coerceIn(0, 100) }
        fxGrp?.let { target.fxGrp = it.coerceIn(1, 9) }
        fxSub?.let { target.fxSub = it.coerceIn(1, 4) }
        flashPulseMs?.let { target.flashPulseMs = it.coerceIn(30, 400) }
        flashBaseDim?.let { target.flashBaseDim = it.coerceIn(0, 100) }
        meshDstAddr?.let { target.meshDstAddr = it and 0xFFFF }
        meshNetKeyHex?.takeIf { it.length == 32 }?.let { target.meshNetKeyHex = it.lowercase() }
        meshAppKeyHex?.takeIf { it.length == 32 }?.let { target.meshAppKeyHex = it.lowercase() }
        BleLightManager.applyLightState(target)
        saveLights()
        notifyStateChanged()
    }

    // =========================================================================
    // 正向协同（App / 悬浮窗操作 -> 引闪器 + 绑定常亮灯）
    // =========================================================================

    fun setGroupPowerRaw(groupIndex: Int, powerRaw: Int, sendToTrigger: Boolean = true) {
        if (groupIndex !in 0..5) return
        val clampedRaw = when {
            powerRaw == 0xFF -> 0xFF
            powerRaw == 0xFE -> 0xFE
            else -> powerRaw.coerceIn(0x00, 0x64)
        }
        synchronized(this) {
            groups[groupIndex].powerRaw = clampedRaw
            saveGroups()
        }
        if (sendToTrigger) {
            TriggerHub.sendGroupPowerRawOnly(groupIndex, clampedRaw)
        }
        if (synergyEnabled) {
            syncGroupLightsForPower(groupIndex, clampedRaw)
        }
        notifyStateChanged()
    }

    fun adjustGroupPowerStep(groupIndex: Int, stepEvTenths: Int, sendToTrigger: Boolean = true) {
        if (groupIndex !in 0..5) return
        val cur = synchronized(this) { groups[groupIndex].powerRaw }
        val next = when {
            cur == 0xFF && stepEvTenths > 0 -> 0x64 // OFF -> 1/1024
            cur == 0xFF -> 0xFF
            stepEvTenths < 0 && cur >= 0x64 -> 0xFF // 低于 1/1024 -> OFF
            else -> (cur - stepEvTenths).coerceIn(0x00, 0x64)
        }
        setGroupPowerRaw(groupIndex, next, sendToTrigger)
    }

    fun setGroupCct(
        groupIndex: Int,
        kelvin: Int,
        sendToTrigger: Boolean = true,
        notifyUi: Boolean = true
    ) {
        if (groupIndex !in 0..5) return
        val k = kelvin.coerceIn(2500, 9900)
        synchronized(this) {
            groups[groupIndex].cctKelvin = k
            if (notifyUi) saveGroups()
        }
        if (sendToTrigger) {
            TriggerHub.sendGroupCctOnly(groupIndex, k)
        }
        if (synergyEnabled) {
            synchronized(this) {
                lights.filter { it.boundGroup == groupIndex }.forEach { l ->
                    l.cctKelvin = k
                    l.mode = LightWorkMode.CCT
                    if (l.policy == SyncPolicy.FLASH) {
                        BleLightManager.armFlashStandby(l)
                    } else {
                        BleLightManager.applyLightState(l)
                    }
                }
                if (notifyUi) saveLights()
            }
        }
        if (notifyUi) notifyStateChanged()
    }

    fun setGroupModeAndHsi(groupIndex: Int, mode: LightWorkMode, hue: Int? = null, sat: Int? = null, fxGrp: Int? = null, fxSub: Int? = null) {
        if (groupIndex !in 0..5) return
        synchronized(this) {
            lights.filter { it.boundGroup == groupIndex }.forEach { l ->
                l.mode = mode
                hue?.let { l.hue = it.coerceIn(0, 360) }
                sat?.let { l.sat = it.coerceIn(0, 100) }
                fxGrp?.let { l.fxGrp = it.coerceIn(1, 9) }
                fxSub?.let { l.fxSub = it.coerceIn(1, 4) }
                BleLightManager.applyLightState(l)
            }
            saveLights()
        }
        notifyStateChanged()
    }

    fun onLocalModelingLampChanged(on: Boolean) {
        synchronized(this) {
            groups.forEach { it.modelingOn = on }
            saveGroups()
        }
        if (synergyEnabled) {
            synchronized(this) {
                lights.filter { it.boundGroup in 0..5 && it.policy != SyncPolicy.FLASH }.forEach { l ->
                    l.powerOn = on
                    BleLightManager.applyLightState(l)
                }
                saveLights()
            }
        }
        notifyStateChanged()
    }

    /** 手机快门 / TEST 触发 -> 瞬间触发所有 FLASH / BOTH 绑定灯爆闪，并推进 waitTrigger 时间轴 */
    fun onLocalFireTriggered() {
        if (!synergyEnabled) return
        fireAllBoundFlashLights()
        advanceWaitingTimelineStep()
    }

    fun armAllFlashLights() {
        synchronized(this) {
            lights.filter { it.boundGroup in 0..5 && it.policy == SyncPolicy.FLASH }.forEach {
                BleLightManager.armFlashStandby(it)
            }
        }
    }

    private fun syncGroupLightsForPower(groupIndex: Int, powerRaw: Int) {
        val dim = BleLightProtocols.GodoxPowerCodec.powerRawToDim(powerRaw)
        val isOn = powerRaw != 0xFF
        synchronized(this) {
            lights.filter { it.boundGroup == groupIndex }.forEach { l ->
                l.dim = if (isOn) dim.coerceAtLeast(1) else 0
                l.powerOn = isOn
                when (l.policy) {
                    SyncPolicy.FOLLOW, SyncPolicy.BOTH -> BleLightManager.applyLightState(l)
                    SyncPolicy.FLASH -> BleLightManager.armFlashStandby(l)
                }
            }
            saveLights()
        }
    }

    private fun fireAllBoundFlashLights(targetGroup: Int = -1, peakOverride: Int? = null, cctOverride: Int? = null) {
        val snapshot = synchronized(this) {
            lights.filter { l ->
                (targetGroup < 0 || l.boundGroup == targetGroup) &&
                    l.boundGroup in 0..5 &&
                    (l.policy == SyncPolicy.FLASH || l.policy == SyncPolicy.BOTH) &&
                    groups[l.boundGroup].powerRaw != 0xFF
            }.map { it.copy() }
        }
        snapshot.forEach { l ->
            val grpDim = synchronized(this) { groups[l.boundGroup].dimPercent }
            val peak = peakOverride ?: grpDim.coerceAtLeast(10)
            BleLightManager.triggerFlashPulse(l, peakDimOverride = peak, cctOverride = cctOverride)
        }
    }

    // =========================================================================
    // 反向协同（X3 USB HID IN / X3 Pro BLE Notify 物理机身与热靴事件）
    // =========================================================================

    fun onRemoteTriggerEvent(ev: BleLightProtocols.TriggerMirrorEvent) {
        when (ev) {
            is BleLightProtocols.TriggerMirrorEvent.HandshakePong -> {
                lastMirrorLog = "MIRROR v${ev.protoVer} ${if (ev.mirrorEnabled) "ON" else "OFF"}"
                notifyStateChanged()
            }
            is BleLightProtocols.TriggerMirrorEvent.GroupProp -> {
                val gi = ev.groupIndex
                val gLbl = BleLightProtocols.groupIndexLabel(gi)
                when (ev.key) {
                    TriggerProtocol.RF_KEY_POWER -> {
                        lastMirrorLog = "RX $gLbl ${BleLightProtocols.GodoxPowerCodec.formatPowerRaw(ev.value)}"
                        if (gi in 0..5) {
                            setGroupPowerRaw(gi, ev.value, sendToTrigger = false)
                        } else if (gi == -1) {
                            for (i in 0..5) setGroupPowerRaw(i, ev.value, sendToTrigger = false)
                        }
                    }
                    TriggerProtocol.RF_KEY_MODEL_CCT, TriggerProtocol.RF_KEY_LED_CCT -> {
                        val kelvin = (ev.value * 100).coerceIn(2500, 9900)
                        lastMirrorLog = "RX $gLbl ${kelvin}K"
                        if (gi in 0..5) {
                            setGroupCct(gi, kelvin, sendToTrigger = false)
                        } else if (gi == -1) {
                            for (i in 0..5) setGroupCct(i, kelvin, sendToTrigger = false)
                        }
                    }
                    TriggerProtocol.RF_KEY_MODEL_DIM -> {
                        val dim = ev.value.coerceIn(0, 100)
                        lastMirrorLog = "RX $gLbl DIM $dim%"
                        if (synergyEnabled && gi in 0..5) {
                            synchronized(this) {
                                lights.filter { it.boundGroup == gi && it.policy != SyncPolicy.FLASH }.forEach { l ->
                                    l.dim = dim
                                    l.powerOn = dim > 0
                                    BleLightManager.applyLightState(l)
                                }
                                saveLights()
                            }
                        }
                    }
                    TriggerProtocol.RF_KEY_MODEL_SW -> {
                        val on = ev.value != 0
                        lastMirrorLog = "RX $gLbl LAMP ${if (on) "ON" else "OFF"}"
                        if (gi in 0..5) {
                            synchronized(this) {
                                groups[gi].modelingOn = on
                                if (synergyEnabled) {
                                    lights.filter { it.boundGroup == gi && it.policy != SyncPolicy.FLASH }.forEach { l ->
                                        l.powerOn = on
                                        BleLightManager.applyLightState(l)
                                    }
                                    saveLights()
                                }
                            }
                        }
                    }
                }
                notifyStateChanged()
            }
            is BleLightProtocols.TriggerMirrorEvent.GlobalLamp -> {
                lastMirrorLog = "RX ALL LAMP ${if (ev.on) "ON" else "OFF"}"
                onLocalModelingLampChanged(ev.on)
            }
            is BleLightProtocols.TriggerMirrorEvent.ShutterFire -> {
                lastMirrorLog = "RX SHUTTER 0x%02X".format(ev.cmd)
                if (synergyEnabled) {
                    fireAllBoundFlashLights()
                    advanceWaitingTimelineStep()
                }
                notifyStateChanged()
            }
            is BleLightProtocols.TriggerMirrorEvent.FlashPulse -> {
                lastMirrorLog = "RX PULSE P${ev.phase} ${ev.dim}% ${ev.cctKelvin}K"
                if (synergyEnabled && ev.phase == 1) {
                    fireAllBoundFlashLights(ev.groupIndex, ev.dim, ev.cctKelvin)
                }
                notifyStateChanged()
            }
        }
    }

    // =========================================================================
    // 16 步灯光编程（序列时间轴引擎）
    // =========================================================================

    @Synchronized
    fun getTimelineSteps(): List<TimelineStep> = timeline.map { it.copy() }

    @Synchronized
    fun addTimelineStep(step: TimelineStep): Boolean {
        if (timeline.size >= MAX_TIMELINE_STEPS) return false
        timeline.add(step.copy())
        saveTimeline()
        notifyStateChanged()
        return true
    }

    @Synchronized
    fun updateTimelineStep(index: Int, step: TimelineStep) {
        if (index !in timeline.indices) return
        timeline[index] = step.copy()
        saveTimeline()
        notifyStateChanged()
    }

    @Synchronized
    fun removeTimelineStep(index: Int) {
        if (index !in timeline.indices) return
        timeline.removeAt(index)
        if (timelineActiveStep >= timeline.size) timelineActiveStep = -1
        saveTimeline()
        notifyStateChanged()
    }

    @Synchronized
    fun loadPreset(presetId: Int, save: Boolean = true) {
        stopTimeline()
        timeline.clear()
        when (presetId) {
            0 -> { // 暖冷交替人像
                timeline.add(TimelineStep(-1, LightWorkMode.CCT, 80, 3200, durationMs = 1500))
                timeline.add(TimelineStep(-1, LightWorkMode.CCT, 100, 4400, durationMs = 1500))
                timeline.add(TimelineStep(-1, LightWorkMode.CCT, 90, 5600, durationMs = 1500))
                timeline.add(TimelineStep(-1, LightWorkMode.CCT, 65, 6500, durationMs = 1500))
            }
            1 -> { // 赛博霓虹频谱
                listOf(180, 210, 280, 320, 35, 145).forEach { h ->
                    timeline.add(TimelineStep(-1, LightWorkMode.HSI, 95, 5600, hue = h, sat = 100, durationMs = 900))
                }
            }
            2 -> { // 闪电爆闪节奏
                timeline.add(TimelineStep(-1, LightWorkMode.CCT, 5, 5600, durationMs = 1000))
                timeline.add(TimelineStep(-1, LightWorkMode.CCT, 100, 6500, durationMs = 160))
                timeline.add(TimelineStep(-1, LightWorkMode.CCT, 0, 5600, durationMs = 140))
                timeline.add(TimelineStep(-1, LightWorkMode.CCT, 100, 6500, durationMs = 200))
                timeline.add(TimelineStep(-1, LightWorkMode.CCT, 5, 5600, durationMs = 1400))
            }
            else -> { // 日出到正午色温曲线
                listOf(
                    Pair(20, 2700), Pair(40, 3200), Pair(60, 3800),
                    Pair(80, 4600), Pair(100, 5600), Pair(90, 6500)
                ).forEach { (d, k) ->
                    timeline.add(TimelineStep(-1, LightWorkMode.CCT, d, k, durationMs = 1800))
                }
            }
        }
        if (save) saveTimeline()
        notifyStateChanged()
    }

    fun startTimeline() {
        val count = synchronized(this) { timeline.size }
        if (count == 0) return
        stopTimeline()
        timelinePlaying = true
        executeStep(0)
    }

    fun stopTimeline() {
        timelinePlaying = false
        timelineActiveStep = -1
        tlFuture?.cancel(false)
        tlFuture = null
        notifyStateChanged()
    }

    private fun advanceWaitingTimelineStep() {
        if (!timelinePlaying) return
        val cur = timelineActiveStep
        val step = synchronized(this) { timeline.getOrNull(cur) } ?: return
        if (!step.waitTrigger) return
        val next = cur + 1
        val total = synchronized(this) { timeline.size }
        if (next < total) {
            executeStep(next)
        } else if (timelineLoop && total > 0) {
            executeStep(0)
        } else {
            stopTimeline()
        }
    }

    private fun executeStep(index: Int) {
        if (!timelinePlaying) return
        val step = synchronized(this) { timeline.getOrNull(index)?.copy() }
        if (step == null) {
            stopTimeline()
            return
        }
        timelineActiveStep = index
        applyTimelineStepToLights(step)
        notifyStateChanged()

        if (step.waitTrigger) return
        val dur = step.durationMs.coerceIn(100, 60_000).toLong()
        tlFuture?.cancel(false)
        tlFuture = tlExecutor.schedule({
            if (!timelinePlaying) return@schedule
            val total = synchronized(this) { timeline.size }
            val next = index + 1
            if (next < total) {
                executeStep(next)
            } else if (timelineLoop && total > 0) {
                executeStep(0)
            } else {
                stopTimeline()
            }
        }, dur, TimeUnit.MILLISECONDS)
    }

    private fun applyTimelineStepToLights(step: TimelineStep) {
        val targets = synchronized(this) {
            lights.filter { step.targetGroup < 0 || it.boundGroup == step.targetGroup }.map { l ->
                l.mode = step.mode
                l.powerOn = step.dim > 0
                l.dim = step.dim.coerceIn(0, 100)
                l.cctKelvin = step.cctKelvin.coerceIn(2500, 9900)
                l.hue = step.hue.coerceIn(0, 360)
                l.sat = step.sat.coerceIn(0, 100)
                l.fxGrp = step.fxGrp.coerceIn(1, 9)
                l.fxSub = step.fxSub.coerceIn(1, 4)
                l.copy()
            }
        }
        targets.forEach { BleLightManager.applyLightState(it) }
    }

    // =========================================================================
    // JSON 持久化
    // =========================================================================

    private fun saveLights() {
        val ctx = appCtx ?: return
        val arr = JSONArray()
        lights.forEach { l ->
            arr.put(JSONObject().apply {
                put("mac", l.mac)
                put("name", l.name)
                put("brand", l.brand.name)
                put("boundGroup", l.boundGroup)
                put("policy", l.policy.name)
                put("mode", l.mode.name)
                put("powerOn", l.powerOn)
                put("dim", l.dim)
                put("cctKelvin", l.cctKelvin)
                put("gm", l.gm)
                put("hue", l.hue)
                put("sat", l.sat)
                put("fxGrp", l.fxGrp)
                put("fxSub", l.fxSub)
                put("flashPulseMs", l.flashPulseMs)
                put("flashBaseDim", l.flashBaseDim)
                put("meshDstAddr", l.meshDstAddr)
                put("meshIvIndex", l.meshIvIndex)
                put("meshNetKeyHex", l.meshNetKeyHex)
                put("meshAppKeyHex", l.meshAppKeyHex)
                put("isLcp", l.isLcp)
            })
        }
        Prefs.setBoundLightsJson(ctx, arr.toString())
    }

    private fun saveGroups() {
        val ctx = appCtx ?: return
        val arr = JSONArray()
        groups.forEach { g ->
            arr.put(JSONObject().apply {
                put("groupIndex", g.groupIndex)
                put("powerRaw", g.powerRaw)
                put("modelingOn", g.modelingOn)
                put("cctKelvin", g.cctKelvin)
            })
        }
        Prefs.setGroupStatesJson(ctx, arr.toString())
    }

    private fun saveTimeline() {
        val ctx = appCtx ?: return
        val arr = JSONArray()
        timeline.forEach { s ->
            arr.put(JSONObject().apply {
                put("targetGroup", s.targetGroup)
                put("mode", s.mode.name)
                put("dim", s.dim)
                put("cctKelvin", s.cctKelvin)
                put("hue", s.hue)
                put("sat", s.sat)
                put("fxGrp", s.fxGrp)
                put("fxSub", s.fxSub)
                put("durationMs", s.durationMs)
                put("waitTrigger", s.waitTrigger)
            })
        }
        Prefs.setTimelineJson(ctx, arr.toString())
    }

    private fun loadFromPrefs(ctx: Context) {
        Prefs.getBoundLightsJson(ctx)?.let { raw ->
            runCatching {
                val arr = JSONArray(raw)
                lights.clear()
                for (i in 0 until arr.length()) {
                    val o = arr.getJSONObject(i)
                    lights.add(
                        BoundLight(
                            mac = o.getString("mac").uppercase(),
                            name = o.optString("name", "BLE Light"),
                            brand = runCatching { LightBrand.valueOf(o.optString("brand")) }.getOrDefault(LightBrand.GODOX_MESH),
                            boundGroup = o.optInt("boundGroup", 0).coerceIn(-1, 5),
                            policy = runCatching { SyncPolicy.valueOf(o.optString("policy")) }.getOrDefault(SyncPolicy.BOTH),
                            mode = runCatching { LightWorkMode.valueOf(o.optString("mode")) }.getOrDefault(LightWorkMode.CCT),
                            powerOn = o.optBoolean("powerOn", true),
                            dim = o.optInt("dim", 50),
                            cctKelvin = o.optInt("cctKelvin", 5600),
                            gm = o.optInt("gm", 0),
                            hue = o.optInt("hue", 0),
                            sat = o.optInt("sat", 100),
                            fxGrp = o.optInt("fxGrp", 1),
                            fxSub = o.optInt("fxSub", 1),
                            flashPulseMs = o.optInt("flashPulseMs", 90),
                            flashBaseDim = o.optInt("flashBaseDim", 0),
                            meshDstAddr = o.optInt("meshDstAddr", 0x0002),
                            meshIvIndex = o.optInt("meshIvIndex", BleLightProtocols.GodoxMesh.TELINK_DEFAULT_IV_INDEX),
                            meshNetKeyHex = o.optString("meshNetKeyHex", "a1d7364cd842ad18c17c74656c696e6b"),
                            meshAppKeyHex = o.optString("meshAppKeyHex", "a2964771734fbd76e3b474656c696e6b"),
                            isLcp = o.optBoolean("isLcp", false)
                        )
                    )
                }
            }
        }
        Prefs.getGroupStatesJson(ctx)?.let { raw ->
            runCatching {
                val arr = JSONArray(raw)
                for (i in 0 until minOf(6, arr.length())) {
                    val o = arr.getJSONObject(i)
                    val gi = o.optInt("groupIndex", i).coerceIn(0, 5)
                    groups[gi].powerRaw = o.optInt("powerRaw", 0x1E)
                    groups[gi].modelingOn = o.optBoolean("modelingOn", false)
                    groups[gi].cctKelvin = o.optInt("cctKelvin", 5600)
                }
            }
        }
        Prefs.getTimelineJson(ctx)?.let { raw ->
            runCatching {
                val arr = JSONArray(raw)
                timeline.clear()
                for (i in 0 until minOf(MAX_TIMELINE_STEPS, arr.length())) {
                    val o = arr.getJSONObject(i)
                    timeline.add(
                        TimelineStep(
                            targetGroup = o.optInt("targetGroup", 0),
                            mode = runCatching { LightWorkMode.valueOf(o.optString("mode")) }.getOrDefault(LightWorkMode.CCT),
                            dim = o.optInt("dim", 80),
                            cctKelvin = o.optInt("cctKelvin", 5600),
                            hue = o.optInt("hue", 0),
                            sat = o.optInt("sat", 100),
                            fxGrp = o.optInt("fxGrp", 1),
                            fxSub = o.optInt("fxSub", 1),
                            durationMs = o.optInt("durationMs", 1200),
                            waitTrigger = o.optBoolean("waitTrigger", false)
                        )
                    )
                }
            }
        }
    }
}
