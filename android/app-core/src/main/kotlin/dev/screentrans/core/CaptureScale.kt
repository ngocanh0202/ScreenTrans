package dev.screentrans.core

import screentrans.text.Segment
import kotlin.math.roundToInt

/** The small copy of a translated frame the home page shows: at most [MAX_SIDE] px, its boxes scaled along. */
object CaptureScale {
    const val MAX_SIDE = 1280

    fun factor(width: Int, height: Int): Float = minOf(1f, MAX_SIDE.toFloat() / maxOf(width, height, 1))

    fun size(width: Int, height: Int): Pair<Int, Int> {
        val f = factor(width, height)
        return maxOf(1, (width * f).roundToInt()) to maxOf(1, (height * f).roundToInt())
    }

    /** Tilted boxes too: their frame is rotated around (0, 0), which scaling keeps. */
    fun segment(s: Segment, f: Float): Segment = s.copy(left = s.left * f, top = s.top * f, right = s.right * f,
        bottom = s.bottom * f, lineHeight = s.lineHeight * f, linePitch = s.linePitch * f)

    fun region(r: IntArray, f: Float): IntArray = IntArray(r.size) { (r[it] * f).roundToInt() }
}
