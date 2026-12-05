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
 * 幻梦 AI 修图引擎（移植自 Dream-ps-ai-blendrr 插件核心协议与 yushe.json 预设库）：
 * 支持三大渠道：
 * 1. OPENAI_COMPAT: New API / Sub2API / grok2api 等 OpenAI 兼容网关 (/v1/images/edits)
 * 2. VOLCENGINE:    火山方舟 SeeDream (/api/v3/images/generations, 如 doubao-seedream-5-0-260128)
 * 3. GEMINI:        Google AI Studio 原生生图/修图 (gemini-3-pro-image / gemini-3.1-flash-image)
 */
object AiRetouchClient {

    enum class Provider(val title: String, val defaultUrl: String, val defaultModel: String) {
        OPENAI_COMPAT("OpenAI 兼容网关 (New API / Sub2API / grok2api)", "http://127.0.0.1:3000", "grok-imagine-image-2.0"),
        VOLCENGINE("火山方舟 SeeDream (豆包修图)", "https://ark.cn-beijing.volces.com", "doubao-seedream-5-0-260128"),
        GEMINI("Google Gemini (Nano Banana)", "https://generativelanguage.googleapis.com", "gemini-3-pro-image")
    }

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
        }.getOrElse {
            listOf(
                Preset("一键场照", "保持构图、姿势、服装和场景不变，做完整场照精修。优化面部轮廓与肤质，清理杂发与碎发，统一光影过渡。", "人像精修"),
                Preset("一键修脸", "保持原构图、表情、透视和光比不变，只优化面部。统一肤色，弱化黑眼圈、法令纹、痘印，保留真实皮肤纹理。", "人像精修")
            )
        }
    }

    /** 将原图按最大边 1600px 压缩为 JPEG 字节，兼顾画质与移动端上传速度 */
    fun encodeBitmapJpeg(bmp: Bitmap, maxSide: Int = 1600, quality: Int = 90): ByteArray {
        val w = bmp.width
        val h = bmp.height
        val scaled = if (w > maxSide || h > maxSide) {
            val scale = maxSide.toFloat() / maxOf(w, h).toFloat()
            Bitmap.createScaledBitmap(bmp, (w * scale).toInt().coerceAtLeast(1), (h * scale).toInt().coerceAtLeast(1), true)
        } else {
            bmp
        }
        val out = ByteArrayOutputStream()
        scaled.compress(Bitmap.CompressFormat.JPEG, quality, out)
        if (scaled !== bmp) scaled.recycle()
        return out.toByteArray()
    }

    /** 规范化网关根地址（去掉末尾斜杠与多余 /v1） */
    fun normalizeBaseUrl(raw: String): String {
        var u = raw.trim().trimEnd('/')
        if (u.endsWith("/v1")) u = u.dropLast(3)
        return u
    }

    fun testConnection(provider: Provider, baseUrl: String, apiKey: String): Pair<Boolean, String> {
        if (apiKey.isBlank()) return Pair(false, "请先填写 API Key")
        return runCatching {
            val root = normalizeBaseUrl(baseUrl.ifBlank { provider.defaultUrl })
            val urlStr = when (provider) {
                Provider.OPENAI_COMPAT -> "$root/v1/models"
                Provider.VOLCENGINE -> "$root/api/v3/models"
                Provider.GEMINI -> "$root/v1beta/models?key=$apiKey"
            }
            val conn = (URL(urlStr).openConnection() as HttpURLConnection).apply {
                requestMethod = "GET"
                connectTimeout = 10_000
                readTimeout = 10_000
                if (provider != Provider.GEMINI) {
                    setRequestProperty("Authorization", "Bearer $apiKey")
                }
            }
            val code = conn.responseCode
            val body = runCatching {
                (if (code in 200..299) conn.inputStream else conn.errorStream)
                    ?.bufferedReader()?.use { it.readText() } ?: ""
            }.getOrDefault("")
            conn.disconnect()
            if (code in 200..299) {
                Pair(true, "✅ 网关连接正常 (HTTP $code)")
            } else {
                Pair(false, "❌ HTTP $code: ${body.take(120)}")
            }
        }.getOrElse { e ->
            Pair(false, "❌ 连接失败: ${e.message}")
        }
    }

    fun retouchImage(
        provider: Provider,
        baseUrl: String,
        apiKey: String,
        model: String,
        sourceBitmap: Bitmap,
        prompt: String
    ): RetouchResult {
        if (apiKey.isBlank()) return RetouchResult(false, message = "请先填写 API Key")
        if (prompt.isBlank()) return RetouchResult(false, message = "请先选择预设或输入修图提示词")
        val jpeg = encodeBitmapJpeg(sourceBitmap)
        val root = normalizeBaseUrl(baseUrl.ifBlank { provider.defaultUrl })
        val mdl = model.trim().ifBlank { provider.defaultModel }

        return runCatching {
            when (provider) {
                Provider.OPENAI_COMPAT -> callOpenAiEdits(root, apiKey, mdl, jpeg, prompt)
                Provider.VOLCENGINE -> callVolcengineSeedream(root, apiKey, mdl, jpeg, prompt)
                Provider.GEMINI -> callGeminiImage(root, apiKey, mdl, jpeg, prompt)
            }
        }.getOrElse { e ->
            RetouchResult(false, message = "请求异常: ${e.message}")
        }
    }

    private fun callOpenAiEdits(
        root: String,
        apiKey: String,
        model: String,
        jpeg: ByteArray,
        prompt: String
    ): RetouchResult {
        val boundary = "----GodoxDreamAI${UUID.randomUUID().toString().replace("-", "")}"
        val conn = (URL("$root/v1/images/edits").openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            doOutput = true
            connectTimeout = 20_000
            readTimeout = 120_000
            setRequestProperty("Authorization", "Bearer $apiKey")
            setRequestProperty("Content-Type", "multipart/form-data; boundary=$boundary")
        }
        DataOutputStream(conn.outputStream).use { dos ->
            fun writeField(name: String, value: String) {
                dos.writeBytes("--$boundary\r\n")
                dos.writeBytes("Content-Disposition: form-data; name=\"$name\"\r\n\r\n")
                dos.write(value.toByteArray(Charsets.UTF_8))
                dos.writeBytes("\r\n")
            }
            writeField("model", model)
            writeField("prompt", prompt)
            writeField("response_format", "b64_json")

            dos.writeBytes("--$boundary\r\n")
            dos.writeBytes("Content-Disposition: form-data; name=\"image\"; filename=\"photo.jpg\"\r\n")
            dos.writeBytes("Content-Type: image/jpeg\r\n\r\n")
            dos.write(jpeg)
            dos.writeBytes("\r\n--$boundary--\r\n")
            dos.flush()
        }
        return parseOpenAiImageResponse(conn)
    }

    private fun callVolcengineSeedream(
        root: String,
        apiKey: String,
        model: String,
        jpeg: ByteArray,
        prompt: String
    ): RetouchResult {
        val b64 = Base64.encodeToString(jpeg, Base64.NO_WRAP)
        val payload = JSONObject().apply {
            put("model", model)
            put("prompt", prompt)
            put("image", "data:image/jpeg;base64,$b64")
            put("response_format", "b64_json")
            put("size", "2K")
            put("watermark", false)
        }
        val conn = (URL("$root/api/v3/images/generations").openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            doOutput = true
            connectTimeout = 20_000
            readTimeout = 120_000
            setRequestProperty("Authorization", "Bearer $apiKey")
            setRequestProperty("Content-Type", "application/json; charset=utf-8")
        }
        conn.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }
        return parseOpenAiImageResponse(conn)
    }

    private fun callGeminiImage(
        root: String,
        apiKey: String,
        model: String,
        jpeg: ByteArray,
        prompt: String
    ): RetouchResult {
        val b64 = Base64.encodeToString(jpeg, Base64.NO_WRAP)
        val parts = JSONArray().apply {
            put(JSONObject().put("text", prompt))
            put(JSONObject().put("inline_data", JSONObject().apply {
                put("mime_type", "image/jpeg")
                put("data", b64)
            }))
        }
        val payload = JSONObject().apply {
            put("contents", JSONArray().put(JSONObject().put("parts", parts)))
            put("generationConfig", JSONObject().put("responseModalities", JSONArray().put("TEXT").put("IMAGE")))
        }
        val url = "$root/v1beta/models/$model:generateContent?key=$apiKey"
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            doOutput = true
            connectTimeout = 20_000
            readTimeout = 120_000
            setRequestProperty("Content-Type", "application/json; charset=utf-8")
        }
        conn.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }
        val code = conn.responseCode
        val text = (if (code in 200..299) conn.inputStream else conn.errorStream)
            ?.bufferedReader()?.use { it.readText() } ?: ""
        conn.disconnect()
        if (code !in 200..299) return RetouchResult(false, message = "HTTP $code: ${text.take(180)}")

        val json = JSONObject(text)
        val cands = json.optJSONArray("candidates") ?: return RetouchResult(false, message = "返回无 candidates")
        for (i in 0 until cands.length()) {
            val pArr = cands.getJSONObject(i).optJSONObject("content")?.optJSONArray("parts") ?: continue
            for (j in 0 until pArr.length()) {
                val part = pArr.getJSONObject(j)
                val inline = part.optJSONObject("inlineData") ?: part.optJSONObject("inline_data")
                val dataB64 = inline?.optString("data")
                if (!dataB64.isNullOrEmpty()) {
                    val bytes = Base64.decode(dataB64, Base64.DEFAULT)
                    val bmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                    if (bmp != null) return RetouchResult(true, bmp, "✅ AI 修图完成 (${bmp.width}×${bmp.height})")
                }
            }
        }
        return RetouchResult(false, message = "模型未返回图像数据")
    }

    private fun parseOpenAiImageResponse(conn: HttpURLConnection): RetouchResult {
        val code = conn.responseCode
        val text = (if (code in 200..299) conn.inputStream else conn.errorStream)
            ?.bufferedReader()?.use { it.readText() } ?: ""
        conn.disconnect()
        if (code !in 200..299) return RetouchResult(false, message = "HTTP $code: ${text.take(180)}")

        val json = JSONObject(text)
        val dataArr = json.optJSONArray("data") ?: return RetouchResult(false, message = "响应缺少 data 字段")
        if (dataArr.length() == 0) return RetouchResult(false, message = "响应 data 为空")
        val first = dataArr.getJSONObject(0)
        val b64 = first.optString("b64_json")
        if (b64.isNotEmpty()) {
            val bytes = Base64.decode(b64, Base64.DEFAULT)
            val bmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
            return if (bmp != null) RetouchResult(true, bmp, "✅ AI 修图完成 (${bmp.width}×${bmp.height})")
            else RetouchResult(false, message = "Base64 图像解码失败")
        }
        val imgUrl = first.optString("url")
        if (imgUrl.isNotEmpty()) {
            val dl = URL(imgUrl).openStream().use { it.readBytes() }
            val bmp = BitmapFactory.decodeByteArray(dl, 0, dl.size)
            return if (bmp != null) RetouchResult(true, bmp, "✅ AI 修图完成 (${bmp.width}×${bmp.height})")
            else RetouchResult(false, message = "结果图片下载解码失败")
        }
        return RetouchResult(false, message = "未找到 b64_json 或 url")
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
