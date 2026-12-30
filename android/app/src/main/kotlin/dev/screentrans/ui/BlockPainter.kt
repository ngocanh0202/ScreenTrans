package dev.screentrans.ui

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import android.text.Layout as TextLayout
import android.text.StaticLayout
import android.text.TextPaint
import android.text.TextUtils
import dev.screentrans.core.Layout
import dev.screentrans.core.live.BlockStyle
import dev.screentrans.live.RowText
import screentrans.text.Deskew
import screentrans.text.Kind
import screentrans.text.Segment

/**
 * Translated blocks over their source text, in screen pixels: what FullScreenLayer shows in the game and PreviewView,
 * scaled down, on the home page.
 */
internal class BlockPainter(context: Context, dim: Float) {
    private class Block(val segment: Segment, val rect: RectF, val layout: StaticLayout?, val background: Int,
                        val rowText: RowText? = null)

    private val dimBg = ScreenTheme.translucent(ScreenTheme.page, Layout.dimAlpha(dim, 1f))
    private val blocks = mutableListOf<Block>()
    private val bg = Paint(Paint.ANTI_ALIAS_FLAG)
    private val namePaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
        color = ScreenTheme.warning; textSize = Layout.MIN_TEXT_PX; isFakeBoldText = true
    }
    private val basePx = context.dp(16).toFloat()
    private val pad = context.dp(4).toFloat()

    val isEmpty: Boolean get() = blocks.isEmpty()

    /** [colors]: those of the game around the text, null = light on dark; [screenW]: the width of the screen. */
    fun add(seg: Segment, colors: BlockStyle?, screenW: Int) {
        val rect = RectF(seg.left, seg.top, seg.right, seg.bottom)
        val background = colors?.let { (it.bgArgb and 0xFFFFFF) or (204 shl 24) }
            ?: dimBg
        val rows = if (seg.kind == Kind.TEXT) RowText.fit(seg.translation ?: "", rect,
            seg.lineHeight, seg.linePitch, maxOf(Layout.MIN_TEXT_PX, seg.lineHeight * BlockStyle.FONT_PER_LINE),
            Layout.MIN_TEXT_PX, (screenW - rect.left).toInt(),
            colors?.textArgb ?: ScreenTheme.text) else null
        if (rows != null) {  // drawn on the source's rows
            blocks.add(Block(seg, RectF(rows.rect), null, background, rows))
        } else if (seg.kind == Kind.NAME && colors == null) {
            blocks.add(Block(seg, rect, null, background))
        } else {
            val text = if (seg.kind == Kind.NAME) seg.source else seg.translation ?: ""
            val w = maxOf(1, (rect.width() - 2 * pad).toInt())
            val paint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
                color = colors?.textArgb ?: ScreenTheme.text
                val preferred = if (colors != null && seg.lineHeight > 0) seg.lineHeight * 0.8f else basePx
                textSize = Layout.fitTextPx(text.length, rect.width().toInt(), rect.height().toInt(), preferred)
            }
            val layout = StaticLayout.Builder.obtain(text, 0, text.length, paint, w)
                .setAlignment(TextLayout.Alignment.ALIGN_NORMAL)
                .setMaxLines(maxOf(1, ((rect.height() * 1.5f) / (paint.textSize * 1.25f)).toInt()))
                .setEllipsize(TextUtils.TruncateAt.END)
                .build()
            rect.bottom = maxOf(rect.bottom, rect.top + layout.height + 2 * pad)
            blocks.add(Block(seg, rect, layout, background))
        }
    }

    /** Onto a [canvas] whose origin is the screen's. */
    fun draw(canvas: Canvas) {
        for (b in blocks) {
            canvas.save()
            if (b.segment.angle != 0f) canvas.rotate(b.segment.angle)  // tilted text: its frame turns around (0, 0)
            if (b.rowText != null) {
                bg.color = b.background
                canvas.drawRoundRect(b.rect, pad, pad, bg)
                b.rowText.draw(canvas, b.rect)
            } else if (b.layout == null) {
                canvas.drawText(b.segment.source, b.rect.left, b.rect.bottom - namePaint.descent(), namePaint)
            } else {
                bg.color = b.background
                canvas.drawRoundRect(b.rect, pad, pad, bg)
                canvas.translate(b.rect.left + pad, b.rect.top + pad)
                b.layout.draw(canvas)
            }
            canvas.restore()
        }
    }

    /** The translated text at a place of the screen; a name in light on dark cannot be tapped. */
    fun at(screenX: Float, screenY: Float): Segment? = blocks.lastOrNull { b ->
        val (x, y) = Deskew.rotate(screenX, screenY, b.segment.angle)  // into the block's frame
        (b.layout != null || b.rowText != null) && b.rect.contains(x, y)
    }?.segment
}
