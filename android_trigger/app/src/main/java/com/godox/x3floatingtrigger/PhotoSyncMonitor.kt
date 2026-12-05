package com.godox.x3floatingtrigger

import android.content.ContentUris
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.provider.MediaStore

/**
 * 相册最新照片测光监测器：
 * 配合原厂相机专业模式拍摄后，自动从 MediaStore 读取刚写入的最新照片缩略采样（约 96px 宽），
 * 交由 SyncAnalyzer 计算上/中/下三区亮度与卷帘同步得分。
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
                if (c.moveToFirst()) {
                    PhotoRef(c.getLong(0), c.getLong(1))
                } else null
            }
        }.getOrNull()
    }

    /**
     * 轮询等待新照片落盘（默认最多等 timeoutMs，每 180ms 查一次），并完成三区亮度分析。
     */
    fun waitForNewPhotoAndAnalyze(
        previousId: Long,
        timeoutMs: Long = 2600L
    ): SyncAnalyzer.FrameAnalysis? {
        val deadline = System.currentTimeMillis() + timeoutMs
        while (System.currentTimeMillis() < deadline) {
            val latest = queryLatestPhoto()
            if (latest != null && latest.id > previousId) {
                // 稍微等 120ms 确保相机写完 JPEG 文件尾部
                Thread.sleep(120)
                val analysis = analyzePhotoById(latest.id)
                if (analysis != null) return analysis
            }
            Thread.sleep(180)
        }
        return null
    }

    fun analyzePhotoById(photoId: Long): SyncAnalyzer.FrameAnalysis? {
        val uri = ContentUris.withAppendedId(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, photoId)
        return runCatching {
            // 先读尺寸计算降采样率，内存占用 < 50 KB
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
                    // Rec.601 亮度近似
                    luma[i] = (77 * r + 150 * g + 29 * b) ushr 8
                }
                SyncAnalyzer.analyzeLumaGrid(luma, w, h)
            } finally {
                bmp.recycle()
            }
        }.getOrNull()
    }
}
