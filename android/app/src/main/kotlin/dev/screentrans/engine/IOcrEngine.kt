package dev.screentrans.engine

import android.graphics.Bitmap
import screentrans.text.Line

/** Common OCR engine interface — both ML Kit and PaddleOCR implement this. */
interface IOcrEngine : AutoCloseable {
    fun recognize(bitmap: Bitmap): List<Line>
}


/**
 * [primary] (PaddleOCR) until it fails 3 times in a row, then [fallback] (ML Kit) for the rest of this engine's life:
 * a broken native library must not make every capture fail. A failed image is read again by the fallback at once.
 */
class FallbackOcr(private val primary: IOcrEngine, private val makeFallback: () -> IOcrEngine) : IOcrEngine {
    @Volatile
    private var failures = 0
    private var fallback: IOcrEngine? = null

    @Synchronized
    private fun fallback(): IOcrEngine = fallback ?: makeFallback().also { fallback = it }

    override fun recognize(bitmap: Bitmap): List<Line> {
        if (failures < 3) {
            try {
                return primary.recognize(bitmap).also { failures = 0 }
            } catch (e: Throwable) {
                failures++
                android.util.Log.e("ScreenTrans", "PaddleOCR failed ($failures)", e)
            }
        }
        return fallback().recognize(bitmap)
    }

    override fun close() {
        try { primary.close() } finally { fallback?.close() }
    }
}
