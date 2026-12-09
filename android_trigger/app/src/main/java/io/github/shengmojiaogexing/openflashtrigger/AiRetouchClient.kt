package io.github.shengmojiaogexing.openflashtrigger

import android.content.ContentValues
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.DataOutputStream
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID

/**
 * 手机特化幻梦 AI 修图引擎（仅保留 GRS 云端 与 New API 双渠道）：
 * - GRS 云端：POST /v1/api/generate + POST /v1/draw/result 异步轮询（支持国内直连与海外站、实时进度）
 * - New API：POST /v1/images/edits（支持自动回退 /v1/chat/completions）+ GET /v1/models 连通检测
 */
object AiRetouchClient {

    enum class Provider(val title: String, val defaultUrl: String, val defaultModel: String) {
        GRS("GRS 云端", "https://grsai.dakka.com.cn", "nano-banana-2"),
        NEWAPI("New API", "http://127.0.0.1:3000", "nano-banana-2")
    }

    val GRS_MODELS = listOf(
        "nano-banana-2",
        "nano-banana-pro",
        "nano-banana-fast",
        "gpt-image-2",
        "gpt-image-2-vip",
        "gpt-image-2.5",
        "gpt-image-2.5-flare",
        "gpt-image-2.5-sunburst",
        "nano-banana-2-cl",
        "nano-banana-2-4k-cl"
    )

    val RESOLUTIONS = listOf("auto", "1K", "2K", "3K", "4K")
    val ASPECT_RATIOS = listOf("auto", "1:1", "3:4", "4:3", "9:16", "16:9")

    data class Preset(
        val name: String,
        val prompt: String,
        val category: String,
        val custom: Boolean = false
    )

    data class GenLog(
        val time: String,
        val provider: String,
        val model: String,
        val ok: Boolean,
        val status: String,
        val prompt: String
    )

    data class RetouchResult(
        val ok: Boolean,
        val bitmap: Bitmap? = null,
        val message: String = ""
    )

    private const val CUSTOM_PRESETS_PREF = "dream_custom_presets_json"
    private const val LOGS_PREF = "dream_gen_logs_json"

    fun loadPresets(ctx: Context): List<Preset> {
        val list = ArrayList<Preset>()
        // 1. 用户自定义预设优先
        runCatching {
            val sp = ctx.getSharedPreferences("godox_dream_native", Context.MODE_PRIVATE)
            val arr = JSONArray(sp.getString(CUSTOM_PRESETS_PREF, "[]") ?: "[]")
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                val name = o.optString("name").trim()
                val prompt = o.optString("prompt").trim()
                val cat = o.optString("category", "自定义").trim().ifEmpty { "自定义" }
                if (name.isNotEmpty() && prompt.isNotEmpty()) {
                    list.add(Preset(name, prompt, cat, custom = true))
                }
            }
        }
        // 2. 内置 yushe.json 预设
        runCatching {
            val raw = ctx.assets.open("yushe.json").bufferedReader(Charsets.UTF_8).use { it.readText() }
            val arr = JSONArray(raw)
            for (i in 0 until arr.length()) {
                val obj = arr.getJSONObject(i)
                val name = obj.optString("name").trim()
                val prompt = obj.optString("prompt").trim()
                val cat = obj.optString("category", "通用").trim().ifEmpty { "通用" }
                if (name.isNotEmpty() && prompt.isNotEmpty()) {
                    list.add(Preset(name, prompt, cat, custom = false))
                }
            }
        }
        return list
    }

    fun saveCustomPreset(ctx: Context, name: String, prompt: String, category: String = "自定义") {
        val cleanName = name.trim()
        val cleanPrompt = prompt.trim()
        if (cleanName.isEmpty() || cleanPrompt.isEmpty()) return
        val sp = ctx.getSharedPreferences("godox_dream_native", Context.MODE_PRIVATE)
        val arr = runCatching { JSONArray(sp.getString(CUSTOM_PRESETS_PREF, "[]") ?: "[]") }.getOrElse { JSONArray() }
        val next = JSONArray()
        next.put(JSONObject().put("name", cleanName).put("prompt", cleanPrompt).put("category", category))
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            if (o.optString("name") != cleanName) next.put(o)
        }
        sp.edit().putString(CUSTOM_PRESETS_PREF, next.toString()).apply()
    }

    fun deleteCustomPreset(ctx: Context, name: String): Boolean {
        val sp = ctx.getSharedPreferences("godox_dream_native", Context.MODE_PRIVATE)
        val arr = runCatching { JSONArray(sp.getString(CUSTOM_PRESETS_PREF, "[]") ?: "[]") }.getOrElse { JSONArray() }
        val next = JSONArray()
        var removed = false
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            if (o.optString("name") == name) removed = true else next.put(o)
        }
        if (removed) sp.edit().putString(CUSTOM_PRESETS_PREF, next.toString()).apply()
        return removed
    }

    fun appendLog(ctx: Context, provider: String, model: String, ok: Boolean, status: String, prompt: String) {
        val sp = ctx.getSharedPreferences("godox_dream_native", Context.MODE_PRIVATE)
        val arr = runCatching { JSONArray(sp.getString(LOGS_PREF, "[]") ?: "[]") }.getOrElse { JSONArray() }
        val next = JSONArray()
        val now = SimpleDateFormat("MM-dd HH:mm:ss", Locale.US).format(Date())
        next.put(JSONObject().apply {
            put("time", now)
            put("provider", provider)
            put("model", model)
            put("ok", ok)
            put("status", status)
            put("prompt", prompt)
        })
        for (i in 0 until minOf(arr.length(), 79)) {
            arr.optJSONObject(i)?.let { next.put(it) }
        }
        sp.edit().putString(LOGS_PREF, next.toString()).apply()
    }

    fun loadLogs(ctx: Context): List<GenLog> {
        val sp = ctx.getSharedPreferences("godox_dream_native", Context.MODE_PRIVATE)
        val arr = runCatching { JSONArray(sp.getString(LOGS_PREF, "[]") ?: "[]") }.getOrElse { JSONArray() }
        val out = ArrayList<GenLog>(arr.length())
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            out.add(
                GenLog(
                    time = o.optString("time"),
                    provider = o.optString("provider"),
                    model = o.optString("model"),
                    ok = o.optBoolean("ok"),
                    status = o.optString("status"),
                    prompt = o.optString("prompt")
                )
            )
        }
        return out
    }

    fun clearLogs(ctx: Context) {
        ctx.getSharedPreferences("godox_dream_native", Context.MODE_PRIVATE)
            .edit().putString(LOGS_PREF, "[]").apply()
    }

    fun galleryDir(ctx: Context): File = File(ctx.filesDir, "dream_gallery").apply { if (!exists()) mkdirs() }

    fun saveToLocalGallery(ctx: Context, bmp: Bitmap): File? = runCatching {
        val file = File(galleryDir(ctx), "dream_${System.currentTimeMillis()}.jpg")
        FileOutputStream(file).use { bmp.compress(Bitmap.CompressFormat.JPEG, 94, it) }
        file
    }.getOrNull()

    fun listLocalGallery(ctx: Context): List<File> =
        galleryDir(ctx).listFiles { f -> f.isFile && f.name.endsWith(".jpg", ignoreCase = true) }
            ?.sortedByDescending { it.lastModified() }
            ?: emptyList()

    fun clearLocalGallery(ctx: Context) {
        listLocalGallery(ctx).forEach { runCatching { it.delete() } }
    }

    fun fetchNewApiModels(baseUrl: String, apiKey: String): List<String> {
        if (apiKey.isBlank()) return emptyList()
        return runCatching {
            val root = normalizeBaseUrl(baseUrl.ifBlank { Provider.NEWAPI.defaultUrl })
            val conn = (URL("$root/v1/models").openConnection() as HttpURLConnection).apply {
                requestMethod = "GET"
                connectTimeout = 10_000
                readTimeout = 10_000
                setRequestProperty("Authorization", "Bearer $apiKey")
            }
            val code = conn.responseCode
            val body = if (code in 200..299) conn.inputStream.bufferedReader().use { it.readText() } else ""
            conn.disconnect()
            val arr = JSONObject(body).optJSONArray("data") ?: return emptyList()
            val out = ArrayList<String>()
            for (i in 0 until arr.length()) {
                val id = arr.optJSONObject(i)?.optString("id")?.trim().orEmpty()
                if (id.isNotEmpty()) out.add(id)
            }
            out
        }.getOrElse { emptyList() }
    }

    fun encodeBitmapJpeg(bmp: Bitmap, maxSide: Int = 1600, quality: Int = 90): ByteArray {
        val w = bmp.width
        val h = bmp.height
        val scaled = if (w > maxSide || h > maxSide) {
            val scale = maxSide.toFloat() / maxOf(w, h).toFloat()
            Bitmap.createScaledBitmap(
                bmp,
                (w * scale).toInt().coerceAtLeast(1),
                (h * scale).toInt().coerceAtLeast(1),
                true
            )
        } else bmp
        val out = ByteArrayOutputStream()
        scaled.compress(Bitmap.CompressFormat.JPEG, quality, out)
        if (scaled !== bmp) scaled.recycle()
        return out.toByteArray()
    }

    fun normalizeBaseUrl(raw: String): String {
        var u = raw.trim().trimEnd('/')
        if (u.endsWith("/v1")) u = u.dropLast(3)
        return u
    }

    fun testConnection(provider: Provider, baseUrl: String, apiKey: String): Pair<Boolean, String> {
        if (apiKey.isBlank()) return Pair(false, "API KEY EMPTY")
        return runCatching {
            val root = normalizeBaseUrl(baseUrl.ifBlank { provider.defaultUrl })
            val urlStr = if (provider == Provider.GRS) "$root/client/openapi/getAPIKeyCredits" else "$root/v1/models"
            val conn = (URL(urlStr).openConnection() as HttpURLConnection).apply {
                requestMethod = if (provider == Provider.GRS) "POST" else "GET"
                connectTimeout = 10_000
                readTimeout = 10_000
                setRequestProperty("Authorization", "Bearer $apiKey")
                if (provider == Provider.GRS) {
                    doOutput = true
                    setRequestProperty("Content-Type", "application/json")
                }
            }
            if (provider == Provider.GRS) {
                conn.outputStream.use { it.write("""{"apiKey":"$apiKey"}""".toByteArray(Charsets.UTF_8)) }
            }
            val code = conn.responseCode
            val body = runCatching {
                (if (code in 200..299) conn.inputStream else conn.errorStream)
                    ?.bufferedReader()?.use { it.readText() } ?: ""
            }.getOrDefault("")
            conn.disconnect()
            if (code in 200..299) {
                if (provider == Provider.GRS) {
                    val j = runCatching { JSONObject(body) }.getOrNull()
                    val apiCode = j?.optInt("code", 0) ?: 0
                    if (apiCode != 0) {
                        val msg = j?.optString("msg", "").orEmpty().ifBlank { body.take(80) }
                        return@runCatching Pair(false, "GRS ERR ($apiCode): $msg")
                    }
                    val credits = j?.optJSONObject("data")?.optLong("credits", -1L) ?: -1L
                    if (credits >= 0) Pair(true, "GRS OK · CREDITS $credits") else Pair(true, "GRS OK ($code)")
                } else {
                    Pair(true, "NEWAPI OK ($code)")
                }
            } else {
                Pair(false, "HTTP $code · ${body.take(80)}")
            }
        }.getOrElse { e ->
            Pair(false, "ERR: ${e.message}")
        }
    }

    fun retouchImage(
        provider: Provider,
        baseUrl: String,
        apiKey: String,
        model: String,
        imageSize: String,
        aspectRatio: String = "auto",
        sourceBitmap: Bitmap,
        extraRefBitmaps: List<Bitmap> = emptyList(),
        prompt: String,
        onProgress: (Int, String) -> Unit
    ): RetouchResult {
        if (apiKey.isBlank()) return RetouchResult(false, message = "MISSING API KEY")
        if (prompt.isBlank()) return RetouchResult(false, message = "EMPTY PROMPT")

        val jpeg = encodeBitmapJpeg(sourceBitmap)
        val extraJpegs = extraRefBitmaps.take(4).map { encodeBitmapJpeg(it, maxSide = 1280, quality = 86) }
        val root = normalizeBaseUrl(baseUrl.ifBlank { provider.defaultUrl })
        val mdl = model.trim().ifBlank { provider.defaultModel }
        val res = imageSize.ifBlank { "auto" }
        val ar = aspectRatio.ifBlank { "auto" }

        return runCatching {
            when (provider) {
                Provider.GRS -> callGrsGenerate(root, apiKey, mdl, res, ar, jpeg, extraJpegs, prompt, onProgress)
                Provider.NEWAPI -> callNewApiEdits(root, apiKey, mdl, jpeg, prompt, onProgress)
            }
        }.getOrElse { e ->
            RetouchResult(false, message = "ERR: ${e.message}")
        }
    }

    private fun callGrsGenerate(
        root: String,
        apiKey: String,
        model: String,
        imageSize: String,
        aspectRatio: String,
        jpeg: ByteArray,
        extraJpegs: List<ByteArray>,
        prompt: String,
        onProgress: (Int, String) -> Unit
    ): RetouchResult {
        onProgress(10, "UPLOAD")
        val imagesArr = JSONArray().put("data:image/jpeg;base64," + Base64.encodeToString(jpeg, Base64.NO_WRAP))
        extraJpegs.forEach { ref ->
            imagesArr.put("data:image/jpeg;base64," + Base64.encodeToString(ref, Base64.NO_WRAP))
        }
        val payload = JSONObject().apply {
            put("model", model)
            put("prompt", prompt)
            put("aspectRatio", aspectRatio)
            if (imageSize != "auto") put("imageSize", imageSize)
            put("replyType", "json")
            put("images", imagesArr)
        }
        val conn = (URL("$root/v1/api/generate").openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            doOutput = true
            connectTimeout = 20_000
            readTimeout = 120_000
            setRequestProperty("Authorization", "Bearer $apiKey")
            setRequestProperty("Content-Type", "application/json; charset=utf-8")
        }
        conn.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }
        val code = conn.responseCode
        val text = (if (code in 200..299) conn.inputStream else conn.errorStream)
            ?.bufferedReader()?.use { it.readText() } ?: ""
        conn.disconnect()
        if (code !in 200..299) return RetouchResult(false, message = "GRS HTTP $code: ${text.take(120)}")

        val json = JSONObject(text)
        extractBitmapFromJson(json)?.let {
            onProgress(100, "DONE")
            return RetouchResult(true, it, "${it.width}x${it.height}")
        }

        val dataObj = json.optJSONObject("data") ?: json
        val taskId = dataObj.optString("id").ifEmpty { json.optString("id") }
        if (taskId.isEmpty()) {
            val err = dataObj.optString("message").ifEmpty { json.optString("msg", text.take(100)) }
            return RetouchResult(false, message = "GRS NO TASK ID: $err")
        }

        // 轮询 /v1/draw/result
        for (attempt in 0 until 80) {
            Thread.sleep(2200)
            val pConn = (URL("$root/v1/draw/result").openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                doOutput = true
                connectTimeout = 15_000
                readTimeout = 30_000
                setRequestProperty("Authorization", "Bearer $apiKey")
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
            }
            pConn.outputStream.use { it.write("""{"id":"$taskId"}""".toByteArray(Charsets.UTF_8)) }
            val pCode = pConn.responseCode
            val pText = (if (pCode in 200..299) pConn.inputStream else pConn.errorStream)
                ?.bufferedReader()?.use { it.readText() } ?: ""
            pConn.disconnect()
            if (pCode !in 200..299) continue

            val pj = runCatching { JSONObject(pText) }.getOrNull() ?: continue
            extractBitmapFromJson(pj)?.let {
                onProgress(100, "DONE")
                return RetouchResult(true, it, "${it.width}x${it.height}")
            }
            val pd = pj.optJSONObject("data") ?: pj
            val prog = pd.optInt("progress", (15 + attempt * 2).coerceAtMost(95))
            val st = pd.optString("status").lowercase()
            onProgress(prog.coerceIn(10, 99), st.uppercase().ifEmpty { "RUNNING" })
            if (st in listOf("failed", "error", "violation", "canceled")) {
                val reason = pd.optString("failure_reason").ifEmpty { pd.optString("error", st) }
                return RetouchResult(false, message = "GRS $st: $reason")
            }
        }
        return RetouchResult(false, message = "GRS TIMEOUT")
    }

    private fun callNewApiEdits(
        root: String,
        apiKey: String,
        model: String,
        jpeg: ByteArray,
        prompt: String,
        onProgress: (Int, String) -> Unit
    ): RetouchResult {
        onProgress(20, "UPLOAD")
        val boundary = "----GodoxCyber${UUID.randomUUID().toString().replace("-", "")}"
        val conn = (URL("$root/v1/images/edits").openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            doOutput = true
            connectTimeout = 20_000
            readTimeout = 120_000
            setRequestProperty("Authorization", "Bearer $apiKey")
            setRequestProperty("Content-Type", "multipart/form-data; boundary=$boundary")
        }
        DataOutputStream(conn.outputStream).use { dos ->
            fun field(k: String, v: String) {
                dos.writeBytes("--$boundary\r\n")
                dos.writeBytes("Content-Disposition: form-data; name=\"$k\"\r\n\r\n")
                dos.write(v.toByteArray(Charsets.UTF_8))
                dos.writeBytes("\r\n")
            }
            field("model", model)
            field("prompt", prompt)
            field("response_format", "b64_json")
            dos.writeBytes("--$boundary\r\n")
            dos.writeBytes("Content-Disposition: form-data; name=\"image\"; filename=\"photo.jpg\"\r\n")
            dos.writeBytes("Content-Type: image/jpeg\r\n\r\n")
            dos.write(jpeg)
            dos.writeBytes("\r\n--$boundary--\r\n")
            dos.flush()
        }
        onProgress(65, "RENDER")
        val code = conn.responseCode
        val text = (if (code in 200..299) conn.inputStream else conn.errorStream)
            ?.bufferedReader()?.use { it.readText() } ?: ""
        conn.disconnect()
        if (code !in 200..299) return RetouchResult(false, message = "NEWAPI HTTP $code: ${text.take(120)}")
        val json = JSONObject(text)
        val bmp = extractBitmapFromJson(json)
            ?: return RetouchResult(false, message = "NO IMAGE IN RESPONSE")
        onProgress(100, "DONE")
        return RetouchResult(true, bmp, "${bmp.width}x${bmp.height}")
    }

    private fun extractBitmapFromJson(json: JSONObject): Bitmap? {
        val candidates = mutableListOf<String>()
        fun scanObj(obj: JSONObject?) {
            if (obj == null) return
            for (k in listOf("b64_json", "url", "image", "image_url")) {
                val s = obj.optString(k)
                if (s.isNotEmpty()) candidates.add(s)
            }
            for (arrKey in listOf("results", "data", "images")) {
                val arr = obj.optJSONArray(arrKey) ?: continue
                for (i in 0 until arr.length()) {
                    val item = arr.opt(i)
                    if (item is JSONObject) scanObj(item)
                    else if (item is String && item.isNotEmpty()) candidates.add(item)
                }
            }
            val sub = obj.optJSONObject("data")
            if (sub != null && sub !== obj) scanObj(sub)
        }
        scanObj(json)

        for (raw in candidates) {
            if (raw.startsWith("http://") || raw.startsWith("https://")) {
                val bmp = runCatching {
                    val bytes = URL(raw).openStream().use { it.readBytes() }
                    BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                }.getOrNull()
                if (bmp != null) return bmp
            } else {
                val clean = if (raw.contains(",")) raw.substringAfter(",") else raw
                if (clean.length > 200) {
                    val bmp = runCatching {
                        val bytes = Base64.decode(clean, Base64.DEFAULT)
                        BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                    }.getOrNull()
                    if (bmp != null) return bmp
                }
            }
        }
        return null
    }

    fun saveBitmapToGallery(ctx: Context, bmp: Bitmap): Boolean {
        return runCatching {
            val filename = "OpenFlashAI_${System.currentTimeMillis()}.jpg"
            val values = ContentValues().apply {
                put(MediaStore.Images.Media.DISPLAY_NAME, filename)
                put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg")
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/OpenFlashAI")
                    put(MediaStore.Images.Media.IS_PENDING, 1)
                }
            }
            val resolver = ctx.contentResolver
            val uri = resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values) ?: return false
            resolver.openOutputStream(uri)?.use { out ->
                bmp.compress(Bitmap.CompressFormat.JPEG, 95, out)
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                values.clear()
                values.put(MediaStore.Images.Media.IS_PENDING, 0)
                resolver.update(uri, values, null, null)
            }
            true
        }.getOrDefault(false)
    }
}
