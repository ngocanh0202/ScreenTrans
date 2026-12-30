package dev.screentrans

import android.graphics.Bitmap
import dev.screentrans.core.CaptureScale
import screentrans.text.Segment

/**
 * The frame that was translated last, for the home page. Only in memory. Nobody recycles [frame]: a view may still draw
 * it when the next one comes, and its memory is freed with the last reference to it.
 *
 * [segments] and [regions] (l, t, r, b; empty: the whole screen) are in pixels of [frame], which is [scale] times the
 * size it was captured in.
 */
data class LastCapture(val game: String, val frame: Bitmap, val segments: List<Segment>, val regions: List<IntArray>,
                       val scale: Float = 1f) {
    /** A copy whose longer side is at most [CaptureScale.MAX_SIDE]; null when there is no memory for it. */
    internal fun shrunk(): LastCapture? = try {
        val f = CaptureScale.factor(frame.width, frame.height)
        val (w, h) = CaptureScale.size(frame.width, frame.height)
        val small: Bitmap? = if (f == 1f) frame.copy(Bitmap.Config.ARGB_8888, false) else Bitmap.createScaledBitmap(frame, w, h, true)
        small?.let {
            LastCapture(game, it, segments.map { s -> CaptureScale.segment(s, f) }, regions.map { r -> CaptureScale.region(r, f) }, f)
        }
    } catch (e: Exception) {
        null
    } catch (e: OutOfMemoryError) {  // only the home page's picture is missing
        null
    }
}
