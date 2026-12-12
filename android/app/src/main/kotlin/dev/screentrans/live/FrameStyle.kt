package dev.screentrans.live

import android.graphics.Bitmap
import dev.screentrans.core.live.BlockStyle
import screentrans.text.Deskew

internal fun Bitmap.sampleStyle(box: FloatArray, lineHeight: Float, angle: Float): BlockStyle? {
    val projected = Deskew.bounds(box, angle).map { it.toInt() }
    val (left, top, right, bottom) = projected
    val x = (left - 12).coerceIn(0, width)
    val y = (top - 12).coerceIn(0, height)
    val w = minOf(width, right + 12) - x
    val h = minOf(height, bottom + 12) - y
    if (w <= 0 || h <= 0) return null
    val pixels = IntArray(w * h)
    getPixels(pixels, 0, w, x, y, w, h)
    return BlockStyle.sample(pixels, w, h, intArrayOf(left - x, top - y, right - x, bottom - y), lineHeight)
}
