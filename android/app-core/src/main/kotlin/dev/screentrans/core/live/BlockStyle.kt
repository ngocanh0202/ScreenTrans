package dev.screentrans.core.live

import kotlin.math.pow
import kotlin.math.roundToInt

/**
 * Live "giống game" colours — port of windows/app/live/style.py; rules in shared/fixtures/live_style/README.md.
 */
data class BlockStyle(val textR: Int, val textG: Int, val textB: Int, val bgR: Int, val bgG: Int, val bgB: Int) {
    val textArgb: Int get() = (0xFF shl 24) or (textR shl 16) or (textG shl 8) or textB
    val bgArgb: Int get() = (0xFF shl 24) or (bgR shl 16) or (bgG shl 8) or bgB

    companion object {
        private const val BORDER = 2
        private const val MIN_BACKGROUND_SHARE = 0.25
        private const val TEXT_SHARE = 0.15
        private const val MIN_CONTRAST = 3.0
        private const val FONT_PER_LINE = 0.8f

        const val STYLE_CELLS = 6

        /**
         * Which remembered "match" style a block uses (rules: shared/fixtures/live_style_cells): [left] / [top] of the
         * block inside its region of [w] x [h] px. Sampling every new block made the colours change all the time.
         */
        fun styleCell(left: Float, top: Float, w: Int, h: Int, kind: String): String {
            val col = (left * STYLE_CELLS / maxOf(1, w)).toInt().coerceIn(0, STYLE_CELLS - 1)
            val row = (top * STYLE_CELLS / maxOf(1, h)).toInt().coerceIn(0, STYLE_CELLS - 1)
            return "$kind:$col:$row"
        }

        /** Font size (px) for a source line of [lineHeight] px; null when unknown. */
        fun fontPxFor(lineHeight: Float): Float? = if (lineHeight > 0) lineHeight * FONT_PER_LINE else null

        private fun ch(c: Double): Double { val v = c / 255; return if (v <= 0.03928) v / 12.92 else ((v + 0.055) / 1.055).pow(2.4) }
        private fun lum(r: Double, g: Double, b: Double) = 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)

        fun contrast(a: DoubleArray, b: DoubleArray): Double {
            val la = lum(a[0], a[1], a[2])
            val lb = lum(b[0], b[1], b[2])
            return (maxOf(la, lb) + 0.05) / (minOf(la, lb) + 0.05)
        }

        private fun median(v: DoubleArray): Double {
            val s = v.sorted()
            val n = s.size
            return if (n % 2 == 1) s[n / 2] else (s[n / 2 - 1] + s[n / 2]) / 2
        }

        private fun rgb(c: Int) = doubleArrayOf(((c shr 16) and 0xFF).toDouble(), ((c shr 8) and 0xFF).toDouble(), (c and 0xFF).toDouble())

        /** Sample the background around the OCR box and the glyph colors inside it. */
        fun sample(argb: IntArray, w: Int, h: Int, box: IntArray? = null, lineHeight: Float = 0f): BlockStyle? {
            if (w <= 0 || h <= 0 || argb.size < w * h) return null
            var left = maxOf(0, box?.get(0) ?: 0)
            var top = maxOf(0, box?.get(1) ?: 0)
            var right = minOf(w, box?.get(2) ?: w)
            var bottom = minOf(h, box?.get(3) ?: h)
            if (right <= left || bottom <= top) return null
            val margin = (0.35 * (if (lineHeight > 0) lineHeight.toDouble() else (bottom - top).toDouble()))
                .roundToInt().coerceIn(3, 12)
            val x0 = maxOf(0, left - margin)
            val y0 = maxOf(0, top - margin)
            val x1 = minOf(w, right + margin)
            val y1 = minOf(h, bottom + margin)
            if (x0 == left && y0 == top && x1 == right && y1 == bottom) {
                left += BORDER
                top += BORDER
                right -= BORDER
                bottom -= BORDER
                if (right <= left || bottom <= top) return null
            }
            val counts = IntArray(4096)
            val ring = ArrayList<Int>()
            val inner = ArrayList<Int>()
            for (y in y0 until y1) for (x in x0 until x1) {
                val pixel = argb[y * w + x]
                if (x in left until right && y in top until bottom) {
                    inner.add(pixel)
                } else {
                    ring.add(pixel)
                    counts[colorBin(pixel)]++
                }
            }
            val dominant = counts.indices.maxBy { counts[it] }
            if (counts[dominant] < ring.size * MIN_BACKGROUND_SHARE) return null
            val bg = medianColor(ring.filter { colorBin(it) == dominant })
            val k = maxOf(1, (inner.size * TEXT_SHARE).toInt())
            val far = inner.map { pixel ->
                val p = rgb(pixel)
                pixel to (0..2).sumOf { (p[it] - bg[it]) * (p[it] - bg[it]) }
            }.sortedBy { it.second }.takeLast(k).map { it.first }
            val b = bg.map { it.roundToInt() }
            var t = medianColor(far).map { it.roundToInt() }
            val roundedBg = b.map { it.toDouble() }.toDoubleArray()
            if (contrast(t.map { it.toDouble() }.toDoubleArray(), roundedBg) < MIN_CONTRAST) {
                val black = doubleArrayOf(0.0, 0.0, 0.0)
                val white = doubleArrayOf(255.0, 255.0, 255.0)
                t = List(3) { if (contrast(black, roundedBg) >= contrast(white, roundedBg)) 0 else 255 }
            }
            return BlockStyle(t[0], t[1], t[2], b[0], b[1], b[2])
        }

        private fun colorBin(pixel: Int) =
            ((pixel shr 12) and 0xF00) or ((pixel shr 8) and 0xF0) or ((pixel shr 4) and 0xF)

        private fun medianColor(pixels: List<Int>) =
            DoubleArray(3) { c ->
                val shift = 16 - 8 * c
                median(DoubleArray(pixels.size) { ((pixels[it] shr shift) and 0xFF).toDouble() })
            }
    }
}
