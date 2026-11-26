package dev.screentrans.engine

import android.graphics.Bitmap
import screentrans.text.Line

/** Common OCR engine interface — both ML Kit and PaddleOCR implement this. */
interface IOcrEngine : AutoCloseable {
    fun recognize(bitmap: Bitmap): List<Line>
}
