package com.godox.x3floatingtrigger

import android.annotation.SuppressLint
import android.content.Intent
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Bundle
import android.util.Base64
import android.view.Gravity
import android.view.ViewGroup
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.webkit.WebViewAssetLoader

/**
 * 幻梦 AI 修图工作台 v2.0.1：
 * - 完整保留 Dream-ps-ai-blendrr 原版主界面与主逻辑，仅通过 mobile-adapter 精简为 GRS / New API 渠道
 * - 已修复原版 index.js 在浏览器/WebView 模式下 MutationObserver 死循环导致的界面无法点击问题
 * - 顶栏采用赛博朋克零 Emoji SVG 导航条，全程屏幕常亮防休眠 (FLAG_KEEP_SCREEN_ON)
 */
class AiRetouchActivity : AppCompatActivity() {

    private lateinit var webView: WebView
    private var filePathCallback: ValueCallback<Array<Uri>>? = null

    private val fileChooserLauncher =
        registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
            val cb = filePathCallback
            filePathCallback = null
            if (cb == null) return@registerForActivityResult
            val data = result.data
            val clip = data?.clipData
            val uris = if (result.resultCode == RESULT_OK && clip != null && clip.itemCount > 0) {
                Array(clip.itemCount) { i -> clip.getItemAt(i).uri }
            } else {
                WebChromeClient.FileChooserParams.parseResult(result.resultCode, data)
            }
            cb.onReceiveValue(uris)
        }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        window.statusBarColor = Color.parseColor(CyberUi.BG)
        window.navigationBarColor = Color.parseColor(CyberUi.BG)

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.parseColor(CyberUi.BG))
        }

        // 赛博朋克极简零 Emoji SVG 顶栏
        val bar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setBackgroundColor(Color.parseColor(CyberUi.SURFACE))
            setPadding(CyberUi.dp(10), CyberUi.dp(8), CyberUi.dp(10), CyberUi.dp(8))
        }
        bar.addView(
            CyberUi.iconBtn(this, R.drawable.ic_cyber_back, CyberUi.TEXT, CyberUi.SURFACE_ALT, CyberUi.BORDER, 34, 17) {
                finish()
            }
        )
        val titleWrap = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(CyberUi.dp(10), 0, 0, 0)
        }
        titleWrap.addView(CyberUi.icon(this, R.drawable.ic_cyber_spark, 16, CyberUi.MAGENTA).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = CyberUi.dp(6)
        })
        titleWrap.addView(TextView(this).apply {
            text = "DREAM AI"
            textSize = 14f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor(CyberUi.TEXT))
        })
        bar.addView(titleWrap, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        bar.addView(
            CyberUi.iconBtn(this, R.drawable.ic_cyber_bolt, CyberUi.CYAN, "#0C2135", CyberUi.CYAN, 34, 17) {
                startActivity(Intent(this, TriggerManageActivity::class.java))
            }
        )
        root.addView(bar)

        val assetLoader = WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(this))
            .build()

        webView = WebView(this).apply {
            setBackgroundColor(Color.parseColor("#0B1220"))
            isFocusable = true
            isFocusableInTouchMode = true
            settings.apply {
                javaScriptEnabled = true
                domStorageEnabled = true
                databaseEnabled = true
                allowFileAccess = true
                allowContentAccess = true
                mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
                useWideViewPort = true
                loadWithOverviewMode = true
            }
            addJavascriptInterface(GodoxJsBridge(), "GodoxBridge")
            webViewClient = object : WebViewClient() {
                override fun shouldInterceptRequest(
                    view: WebView,
                    request: WebResourceRequest
                ): WebResourceResponse? = assetLoader.shouldInterceptRequest(request.url)
            }
            webChromeClient = object : WebChromeClient() {
                override fun onShowFileChooser(
                    webView: WebView?,
                    filePathCallback: ValueCallback<Array<Uri>>?,
                    fileChooserParams: FileChooserParams?
                ): Boolean {
                    this@AiRetouchActivity.filePathCallback?.onReceiveValue(null)
                    this@AiRetouchActivity.filePathCallback = filePathCallback
                    val intent = runCatching { fileChooserParams?.createIntent() }.getOrNull()
                        ?: Intent(Intent.ACTION_GET_CONTENT).apply {
                            addCategory(Intent.CATEGORY_OPENABLE)
                            type = "image/*"
                        }
                    if (fileChooserParams?.mode == FileChooserParams.MODE_OPEN_MULTIPLE) {
                        intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
                    }
                    return runCatching {
                        fileChooserLauncher.launch(intent)
                        true
                    }.getOrElse {
                        this@AiRetouchActivity.filePathCallback = null
                        false
                    }
                }
            }
        }
        root.addView(webView, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        setContentView(root)

        webView.loadUrl("https://appassets.androidplatform.net/assets/dream_ai/index.html")
    }

    override fun onDestroy() {
        runCatching { webView.destroy() }
        super.onDestroy()
    }

    inner class GodoxJsBridge {
        @JavascriptInterface
        fun saveDataUrl(dataUrl: String) {
            runCatching {
                val comma = dataUrl.indexOf(',')
                if (comma < 0) return
                val b64 = dataUrl.substring(comma + 1)
                val bytes = Base64.decode(b64, Base64.DEFAULT)
                val bmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.size) ?: return
                val ok = AiRetouchClient.saveBitmapToGallery(this@AiRetouchActivity, bmp)
                bmp.recycle()
                runOnUiThread {
                    Toast.makeText(
                        this@AiRetouchActivity,
                        if (ok) "SAVED TO Pictures/GodoxAI" else "SAVE FAILED",
                        Toast.LENGTH_SHORT
                    ).show()
                }
            }
        }
    }
}
