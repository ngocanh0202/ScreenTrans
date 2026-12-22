package dev.screentrans.engine

import android.graphics.Bitmap
import screentrans.text.Line
import kotlin.math.roundToInt

/** Common OCR engine interface — both ML Kit and PaddleOCR implement this. */
interface IOcrEngine : AutoCloseable {
    fun recognize(bitmap: Bitmap): List<Line>
}

internal fun recognizeScaled(ocr: IOcrEngine, bitmap: Bitmap, scale: Float): List<Line> {
    if (scale != 1.5f && scale != 2f) return ocr.recognize(bitmap)
    val scaled = Bitmap.createScaledBitmap(bitmap, (bitmap.width * scale).roundToInt(),
        (bitmap.height * scale).roundToInt(), true)
    return try {
        ocr.recognize(scaled).map {
            it.copy(left = it.left / scale, top = it.top / scale,
                width = it.width / scale, height = it.height / scale)
        }
    } finally {
        if (scaled !== bitmap) scaled.recycle()
    }
}


/**
 * [primary] (PaddleOCR) until it fails 3 times in a row, then [fallback] (ML Kit) for the rest of this engine's life:
 * a broken native library must not make every capture fail. A failed image is read again by the fallback at once.
 */
class FallbackOcr(private val primary: IOcrEngine, private val makeFallback: () -> IOcrEngine) : IOcrEngine {
    @Volatile
    private var failures = 0
    private var fallback: IOcrEngine? = null

    /** Why reading moved to the fallback (null while the primary still reads). */
    @Volatile
    var fellBack: String? = null
        private set

    @Synchronized
    private fun fallback(): IOcrEngine = fallback ?: makeFallback().also { fallback = it }

    override fun recognize(bitmap: Bitmap): List<Line> {
        if (failures < 3) {
            try {
                return primary.recognize(bitmap).also { failures = 0 }
            } catch (e: Throwable) {
                failures++
                android.util.Log.e("ScreenTrans", "PaddleOCR failed ($failures)", e)
                if (failures >= 3) fellBack = "PaddleOCR lỗi nhiều lần (${e.message ?: e.javaClass.simpleName})"
            }
        }
        return fallback().recognize(bitmap)
    }

    override fun close() {
        try { primary.close() } finally { fallback?.close() }
    }
}
