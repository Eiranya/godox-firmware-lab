package com.godox.x3floatingtrigger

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
import java.net.HttpURLConnection
import java.net.URL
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
        "nano-banana-2-cl",
        "nano-banana-2-4k-cl",
        "nano-banana-fast",
        "nano-banana-pro",
        "nano-banana-pro-vip"
    )

    val RESOLUTIONS = listOf("1K", "2K", "4K")

    data class Preset(
        val name: String,
        val prompt: String,
        val category: String
    )

    data class RetouchResult(
        val ok: Boolean,
        val bitmap: Bitmap? = null,
        val message: String = ""
    )

    fun loadPresets(ctx: Context): List<Preset> {
        return runCatching {
            val raw = ctx.assets.open("yushe.json").bufferedReader(Charsets.UTF_8).use { it.readText() }
            val arr = JSONArray(raw)
            val list = ArrayList<Preset>(arr.length())
            for (i in 0 until arr.length()) {
                val obj = arr.getJSONObject(i)
                val name = obj.optString("name").trim()
                val prompt = obj.optString("prompt").trim()
                val cat = obj.optString("category", "通用").trim().ifEmpty { "通用" }
                if (name.isNotEmpty() && prompt.isNotEmpty()) {
                    list.add(Preset(name, prompt, cat))
                }
            }
            list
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
        sourceBitmap: Bitmap,
        prompt: String,
        onProgress: (Int, String) -> Unit
    ): RetouchResult {
        if (apiKey.isBlank()) return RetouchResult(false, message = "MISSING API KEY")
        if (prompt.isBlank()) return RetouchResult(false, message = "EMPTY PROMPT")

        val jpeg = encodeBitmapJpeg(sourceBitmap)
        val root = normalizeBaseUrl(baseUrl.ifBlank { provider.defaultUrl })
        val mdl = model.trim().ifBlank { provider.defaultModel }
        val res = imageSize.ifBlank { "1K" }

        return runCatching {
            when (provider) {
                Provider.GRS -> callGrsGenerate(root, apiKey, mdl, res, jpeg, prompt, onProgress)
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
        jpeg: ByteArray,
        prompt: String,
        onProgress: (Int, String) -> Unit
    ): RetouchResult {
        onProgress(10, "UPLOAD")
        val dataUrl = "data:image/jpeg;base64," + Base64.encodeToString(jpeg, Base64.NO_WRAP)
        val payload = JSONObject().apply {
            put("model", model)
            put("prompt", prompt)
            put("aspectRatio", "auto")
            put("imageSize", imageSize)
            put("replyType", "json")
            put("images", JSONArray().put(dataUrl))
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
            val filename = "GodoxAI_${System.currentTimeMillis()}.jpg"
            val values = ContentValues().apply {
                put(MediaStore.Images.Media.DISPLAY_NAME, filename)
                put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg")
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/GodoxAI")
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
