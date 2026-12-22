package dev.screentrans.live

import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import android.text.StaticLayout
import android.text.TextPaint
import dev.screentrans.core.Layout
import kotlin.math.ceil

/**
 * A translation drawn on the source's own rows (Layout.fitLines, same as windows translation_layout._fit_rows):
 * left edge on the source's, row i centred on source row i, extra rows below on the same pitch. Offsets are from
 * the top-left of [rect], so a block moved by Layout.separate keeps its rows.
 */
class RowText private constructor(
    val rect: RectF,
    val rows: List<String>,
    val paint: TextPaint,
    private val textLeft: Float,
    private val centers: List<Float>,
    /** More rows than the source: the box runs past the source text. */
    val overflows: Boolean,
) {
    fun draw(canvas: Canvas, at: RectF = rect) {
        val lift = -(paint.ascent() + paint.descent()) / 2
        for ((row, center) in rows.zip(centers)) canvas.drawText(row, at.left + textLeft, at.top + center + lift, paint)
    }

    companion object {
        /** Background past the source text on every side, so the English glyph edges are covered. */
        fun margin(lineHeight: Float): Float = (0.15f * lineHeight).coerceIn(2f, 4f)

        private fun wrap(text: String, paint: TextPaint, width: Int): List<String> {
            val layout = StaticLayout.Builder.obtain(text, 0, text.length, paint, maxOf(1, width))
                .setIncludePad(false).build()
            return (0 until layout.lineCount).map { text.substring(layout.getLineStart(it), layout.getLineEnd(it)).trimEnd() }
        }

        /** Null when the source rows are unknown ([lineHeight] <= 0 or taller than the box) or the text is empty. */
        fun fit(text: String, box: RectF, lineHeight: Float, linePitch: Float, basePx: Float, minPx: Float,
                room: Int, color: Int): RowText? {
            if (lineHeight <= 0f || lineHeight > box.height() + 1f || text.isBlank() || box.width() < 1f) return null
            val probe = TextPaint(Paint.ANTI_ALIAS_FLAG)
            val fit = Layout.fitLines(box.width().toInt(), box.height(), lineHeight, linePitch, basePx,
                { w, px -> probe.textSize = px; wrap(text, probe, w).size }, room, minPx)
            val paint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply { this.color = color; textSize = fit.px }
            val rows = wrap(text, paint, fit.width)
            val m = margin(lineHeight)
            val covered = maxOf(box.height(), ceil((rows.size - 1) * fit.pitch + lineHeight))
            val rect = RectF(box.left - m, box.top - m, box.left + maxOf(box.width(), fit.width.toFloat()) + m,
                box.top + covered + m)
            val centers = rows.indices.map { m + lineHeight / 2 + it * fit.pitch }
            return RowText(rect, rows, paint, m, centers, rows.size > fit.rows)
        }
    }
}
