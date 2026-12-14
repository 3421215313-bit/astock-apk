package com.astock.assistant

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.TextUtils
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.ScrollView
import android.widget.TextView
import androidx.activity.OnBackPressedCallback
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import java.net.HttpURLConnection
import java.net.URL

class MainActivity : AppCompatActivity() {
    private var webView: WebView? = null
    private val handler = Handler(Looper.getMainLooper())

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        BackendManager.ensureStarted(this)

        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
                ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
            ) {
                ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.POST_NOTIFICATIONS), 100)
            }
        } catch (_: Throwable) {
        }

        try {
            val svcIntent = Intent(this, AStockService::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                startForegroundService(svcIntent)
            } else {
                startService(svcIntent)
            }
        } catch (_: Throwable) {
        }

        try {
            val wv = WebView(this).apply {
                settings.javaScriptEnabled = true
                settings.domStorageEnabled = true
                webViewClient = WebViewClient()
                webChromeClient = WebChromeClient()
                loadDataWithBaseURL(
                    null,
                    "<html><body style='font-family:sans-serif;padding:48px 24px;text-align:center;color:#222'><h3>A股助手引擎启动中...</h3><p style='color:#666;font-size:14px'>首次启动正在初始化策略内核并同步行情</p></body></html>",
                    "text/html",
                    "UTF-8",
                    null
                )
            }
            webView = wv
            setContentView(wv)
        } catch (t: Throwable) {
            showFallbackText("WebView 初始化异常:\n${t.stackTraceToString()}")
            return
        }

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                val wv = webView
                if (wv != null && wv.canGoBack()) wv.goBack() else finish()
            }
        })

        waitForServerAndLoad()
    }

    private fun showFallbackText(msg: String) {
        val tv = TextView(this).apply {
            text = msg
            setPadding(36, 48, 36, 48)
            textSize = 13f
        }
        setContentView(ScrollView(this).apply { addView(tv) })
    }

    private fun waitForServerAndLoad() {
        Thread({
            repeat(120) {
                val err = BackendManager.lastError
                if (err.isNotEmpty()) {
                    val escaped = TextUtils.htmlEncode(err)
                    handler.post {
                        webView?.loadDataWithBaseURL(
                            null,
                            "<html><body style='font-family:monospace;padding:18px;font-size:12px;color:#b00020'><h3>引擎启动遇到异常</h3><pre style='white-space:pre-wrap;word-break:break-all'>$escaped</pre></body></html>",
                            "text/html",
                            "UTF-8",
                            null
                        )
                    }
                    return@Thread
                }
                val baseUrl = BackendManager.serverUrl
                if (baseUrl.isNotEmpty()) {
                    try {
                        val conn = URL("$baseUrl/api/status").openConnection() as HttpURLConnection
                        conn.connectTimeout = 500
                        conn.readTimeout = 500
                        if (conn.responseCode == 200) {
                            handler.post { webView?.loadUrl(baseUrl) }
                            return@Thread
                        }
                    } catch (_: Throwable) {
                    }
                }
                Thread.sleep(250)
            }
        }, "AStockWaitServer").start()
    }
}
