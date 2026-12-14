package com.astock.assistant

import android.app.Service
import android.content.Intent
import android.os.IBinder
import androidx.core.app.NotificationCompat
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform

class AStockService : Service() {
    companion object {
        @Volatile
        var serverUrl: String = "http://127.0.0.1:8899"
    }

    override fun onCreate() {
        super.onCreate()
        val helper = NotificationHelper(this)
        val fgNotif = NotificationCompat.Builder(this, NotificationHelper.CHANNEL_SERVICE)
            .setSmallIcon(android.R.drawable.stat_notify_sync)
            .setContentTitle("A股助手后台守护中")
            .setContentText("已就绪：9:26竞价 / 秒板监测 / 收盘复盘")
            .setOngoing(true)
            .build()
        startForeground(1001, fgNotif)

        Thread {
            if (!Python.isStarted()) {
                Python.start(AndroidPlatform(this))
            }
            val py = Python.getInstance()
            val entry = py.getModule("android_entry")
            entry.callAttr("set_android_notifier", PyObject.fromJava { title: String, body: String ->
                helper.showAlert(title, body)
            })
            val url = entry.callAttr("start_backend", filesDir.absolutePath, "127.0.0.1", 8899).toString()
            serverUrl = url
        }.start()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int = START_STICKY
    override fun onBind(intent: Intent?): IBinder? = null
}
