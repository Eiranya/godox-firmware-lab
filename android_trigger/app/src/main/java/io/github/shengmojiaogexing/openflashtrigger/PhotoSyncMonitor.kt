package io.github.shengmojiaogexing.openflashtrigger

import android.content.ContentUris
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.provider.MediaStore

/**
 * 相册最新照片测光监测器 v2：
 * 支持提取 6 区亮度（垂直上/中/下 + 水平左/中/右），并与无闪光环境基准照做差分同步分析。
 */
class PhotoSyncMonitor(private val context: Context) {

    data class PhotoRef(val id: Long, val dateAddedSec: Long)

    fun queryLatestPhoto(): PhotoRef? {
        val projection = arrayOf(
            MediaStore.Images.Media._ID,
            MediaStore.Images.Media.DATE_ADDED
        )
        val sort = "${MediaStore.Images.Media._ID} DESC"
        return runCatching {
            context.contentResolver.query(
                MediaStore.Images.Media.EXTERNAL_CONTENT_URI,
                projection,
                null,
                null,
                sort
            )?.use { c ->
                if (c.moveToFirst()) PhotoRef(c.getLong(0), c.getLong(1)) else null
            }
        }.getOrNull()
    }

    fun waitForNewPhotoZones(
        previousId: Long,
        timeoutMs: Long = 2800L
    ): SyncAnalyzer.ZoneMetrics? {
        val deadline = System.currentTimeMillis() + timeoutMs
        while (System.currentTimeMillis() < deadline) {
            val latest = queryLatestPhoto()
            if (latest != null && latest.id > previousId) {
                Thread.sleep(130)
                val zones = extractZonesById(latest.id)
                if (zones != null) return zones
            }
            Thread.sleep(160)
        }
        return null
    }

    fun waitForNewPhotoAndAnalyze(
        previousId: Long,
        baseline: SyncAnalyzer.ZoneMetrics? = null,
        timeoutMs: Long = 2800L
    ): SyncAnalyzer.FrameAnalysis? {
        val zones = waitForNewPhotoZones(previousId, timeoutMs) ?: return null
        return SyncAnalyzer.analyzeWithBaseline(zones, baseline)
    }

    fun extractZonesById(photoId: Long): SyncAnalyzer.ZoneMetrics? {
        val uri = ContentUris.withAppendedId(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, photoId)
        return runCatching {
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            context.contentResolver.openInputStream(uri)?.use {
                BitmapFactory.decodeStream(it, null, bounds)
            }
            if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null

            var sample = 1
            while ((bounds.outWidth / sample) > 160 && (bounds.outHeight / sample) > 160) {
                sample *= 2
            }
            val opts = BitmapFactory.Options().apply {
                inSampleSize = sample
                inPreferredConfig = Bitmap.Config.ARGB_8888
            }
            val bmp = context.contentResolver.openInputStream(uri)?.use {
                BitmapFactory.decodeStream(it, null, opts)
            } ?: return null

            try {
                val w = bmp.width
                val h = bmp.height
                val pixels = IntArray(w * h)
                bmp.getPixels(pixels, 0, w, 0, 0, w, h)
                val luma = IntArray(pixels.size)
                for (i in pixels.indices) {
                    val p = pixels[i]
                    val r = (p ushr 16) and 0xFF
                    val g = (p ushr 8) and 0xFF
                    val b = p and 0xFF
                    luma[i] = (77 * r + 150 * g + 29 * b) ushr 8
                }
                SyncAnalyzer.extractZones(luma, w, h)
            } finally {
                bmp.recycle()
            }
        }.getOrNull()
    }
}
