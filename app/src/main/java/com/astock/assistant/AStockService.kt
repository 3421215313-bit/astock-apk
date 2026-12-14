package com.astock.assistant

import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform

object BackendManager {
    @Volatile
    var serverUrl: String = ""

    @Volatile
    var lastError: String = ""

    @Volatile
    private var starting: Boolean = false

    fun ensureStarted(context: Context) {
        if (serverUrl.isNotEmpty() || starting) return
        starting = true
        val appCtx = context.applicationContext
        Thread({
            try {
                val helper = NotificationHelper(appCtx)
                if (!Python.isStarted()) {
                    Python.start(AndroidPlatform(appCtx))
                }
                val py = Python.getInstance()
                val entry = py.getModule("android_entry")
                entry.callAttr("set_android_notifier", AlertCallback { title, body ->
                    helper.showAlert(title, body)
                })
                val url = entry.callAttr("start_backend", appCtx.filesDir.absolutePath, "127.0.0.1", 8899).toString()
                serverUrl = url
                lastError = ""
            } catch (t: Throwable) {
                lastError = t.stackTraceToString()
            } finally {
                starting = false
            }
        }, "AStockBackendInit").start()
    }
}

class AStockService : Service() {
    override fun onCreate() {
        super.onCreate()
        try {
            NotificationHelper(this)
            val fgNotif = NotificationCompat.Builder(this, NotificationHelper.CHANNEL_SERVICE)
                .setSmallIcon(android.R.drawable.stat_notify_sync)
                .setContentTitle("A股助手后台守护中")
                .setContentText("已就绪：9:26竞价 / 秒板监测 / 收盘复盘")
                .setOngoing(true)
                .build()
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                ServiceCompat.startForeground(
                    this,
                    1001,
                    fgNotif,
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC
                )
            } else {
                startForeground(1001, fgNotif)
            }
        } catch (_: Throwable) {
        }
        BackendManager.ensureStarted(this)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        BackendManager.ensureStarted(this)
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
