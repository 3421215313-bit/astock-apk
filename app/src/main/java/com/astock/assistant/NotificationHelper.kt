package com.astock.assistant

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.core.app.NotificationCompat

fun interface AlertCallback {
    fun onAlert(title: String, body: String): Boolean
}

class NotificationHelper(private val context: Context) {
    companion object {
        const val CHANNEL_SERVICE = "astock_service"
        const val CHANNEL_ALERT = "astock_alert"
    }

    private val mgr = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager

    init {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && mgr != null) {
            try {
                mgr.createNotificationChannel(
                    NotificationChannel(CHANNEL_SERVICE, "后台行情守护", NotificationManager.IMPORTANCE_LOW)
                )
                mgr.createNotificationChannel(
                    NotificationChannel(CHANNEL_ALERT, "打板与风控提醒", NotificationManager.IMPORTANCE_HIGH).apply {
                        enableVibration(true)
                    }
                )
            } catch (_: Throwable) {
            }
        }
    }

    fun showAlert(title: String, body: String): Boolean {
        return try {
            val intent = Intent(context, MainActivity::class.java)
            val pi = PendingIntent.getActivity(context, 0, intent, PendingIntent.FLAG_IMMUTABLE)
            val n = NotificationCompat.Builder(context, CHANNEL_ALERT)
                .setSmallIcon(android.R.drawable.ic_dialog_info)
                .setContentTitle(title)
                .setContentText(body)
                .setStyle(NotificationCompat.BigTextStyle().bigText(body))
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setAutoCancel(true)
                .setContentIntent(pi)
                .build()
            mgr?.notify((System.currentTimeMillis() % 100000).toInt(), n)
            true
        } catch (_: Throwable) {
            false
        }
    }
}
