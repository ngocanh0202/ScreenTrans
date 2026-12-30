package dev.screentrans.live

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Canvas
import dev.screentrans.ui.ScreenTheme
import android.graphics.Paint
import android.graphics.Point
import android.graphics.RectF
import android.text.StaticLayout
import android.text.TextPaint
import android.view.View
import dev.screentrans.core.Layout
import dev.screentrans.core.live.BlockStyle
import screentrans.text.Kind
import android.text.Layout as TextLayout

/**
 * Live: the translation of each tracked text block drawn over it (screen coordinates, click-through).
 * Font size follows the source text; colours are sampled from the game ("match") or white on dark.
 * Android caps the opacity of click-through overlays at 0.8 whatever we draw.
 */
@SuppressLint("ViewConstructor")
class LiveAreaLayer(
    context: Context,
    /** Only for the settings' picture: its size, and its pixels for each dp. Null: the screen. */
    private val picture: Point? = null,
    private val density: Float = context.resources.displayMetrics.density,
) : View(context) {
    private class Block(
        val kind: Kind, val text: String, val rect: RectF, val layout: StaticLayout?, val name: TextPaint?, val bg: Paint,
        val angle: Float = 0f,  // tilted text: drawn rotated by angle around the screen origin
        val rowText: RowText? = null,  // drawn on the source's rows
    )

    private val blocks = LinkedHashMap<String, Block>()
    private val basePx = (16 * density).toInt().toFloat()
    private val minPx = (9 * density).toInt().toFloat()
    private val pad = (3 * density).toInt().toFloat()
    private val onScreen = IntArray(2)

    /** Translation text size factor (settings "Cỡ chữ"). */
    var scale = 1f

    /** Long translations: extend the box downwards first (true) or only shrink the font (false). */
    var growLong = true

    /** "Độ tối nền" (Dễ đọc style): this layer is click-through, so it shows at most 80 %. */
    var dim = Layout.DEFAULT_DIM

    /**
     * [box] = l, t, r, b in screen pixels; [fontPx] = the source text size (null: default size).
     * [lineHeight] / [linePitch]: the source rows; known, the translation is drawn on them (RowText).
     * The whole translation is drawn: the box may run past the source text (moved up near the screen bottom).
     */
    fun set(key: String, text: String, box: FloatArray, kind: Kind, fontPx: Float? = null, style: BlockStyle? = null,
            angle: Float = 0f, lineHeight: Float = 0f, linePitch: Float = 0f) {
        val rect = RectF(box[0], box[1], box[2], box[3])
        val bg = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = style?.bgArgb ?: ScreenTheme.translucent(ScreenTheme.page, Layout.dimAlpha(dim, Layout.CLICK_THROUGH_ALPHA)) }
        val fg = style?.textArgb ?: if (kind == Kind.NAME) ScreenTheme.warning else ScreenTheme.text
        val base = ((fontPx ?: basePx) * scale).coerceAtLeast(minPx)
        if (kind == Kind.NAME) {
            val p = TextPaint(Paint.ANTI_ALIAS_FLAG).apply { color = fg; textSize = base; isFakeBoldText = true }
            blocks[key] = Block(kind, text, rect, null, p, bg, angle)
        } else {
            val screen = realScreenSize()  // like the captured frames (with the navigation bar)
            val screenH = screen.y
            val rows = RowText.fit(text, rect, lineHeight, linePitch, base, minPx, (screen.x - rect.left).toInt(), fg)
            if (rows != null && (growLong || !rows.overflows)) {
                val r = RectF(rows.rect)
                if (angle == 0f) r.offsetTo(r.left, Layout.onScreenTop(r.top, r.height().toInt(), screenH))
                blocks[key] = Block(kind, text, r, null, null, bg, angle, rows)
                invalidate()
                return
            }
            if (angle == 0f) {  // a short source ("Hello" -> "Xin chào") must not drop its last word to a new line
                val probe = TextPaint(Paint.ANTI_ALIAS_FLAG).apply { textSize = base }
                val lines = { bw: Int ->
                    StaticLayout.Builder.obtain(text, 0, text.length, probe, maxOf(1, (bw - 2 * pad).toInt())).build().lineCount
                }
                rect.right = rect.left + Layout.widen(rect.width().toInt(), lines, (screen.x - rect.left).toInt(), base)
            }
            val w = maxOf(1, (rect.width() - 2 * pad).toInt())
            val fit = Layout.fitBlock(text.length, rect.width().toInt(), rect.height().toInt(), base,
                grow = growLong && angle == 0f)
            val paint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply { color = fg; textSize = maxOf(minPx, fit.px) }
            val layout = StaticLayout.Builder.obtain(text, 0, text.length, paint, w)
                .setAlignment(TextLayout.Alignment.ALIGN_NORMAL)
                .build()
            rect.bottom = maxOf(rect.bottom, rect.top + layout.height + 2 * pad)
            rect.top = Layout.liftedTop(rect.top, paint.textSize, tilted = angle != 0f)
            if (angle == 0f) rect.offsetTo(rect.left, Layout.onScreenTop(rect.top, rect.height().toInt(), screenH))
            blocks[key] = Block(kind, text, rect, layout, null, bg, angle)
        }
        invalidate()
    }

    private fun realScreenSize(): Point {
        if (picture != null) return picture
        val wm = context.getSystemService(android.view.WindowManager::class.java)
        if (android.os.Build.VERSION.SDK_INT >= 30) {
            val b = wm.currentWindowMetrics.bounds
            return Point(b.width(), b.height())
        }
        val m = android.util.DisplayMetrics().also { @Suppress("DEPRECATION") wm.defaultDisplay.getRealMetrics(it) }
        return Point(m.widthPixels, m.heightPixels)
    }

    fun remove(key: String) {
        if (blocks.remove(key) != null) invalidate()
    }

    override fun onDraw(canvas: Canvas) {
        getLocationOnScreen(onScreen)
        canvas.save()
        canvas.translate(-onScreen[0].toFloat(), -onScreen[1].toFloat())
        // straight blocks moved down so none covers another (a tall translation covered the next one)
        val straight = blocks.values.filter { it.angle == 0f }
        val placed = straight.zip(Layout.separate(straight.map { floatArrayOf(it.rect.left, it.rect.top, it.rect.right, it.rect.bottom) }))
            .associate { (b, r) -> b to RectF(r[0], r[1], r[2], r[3]) }
        for (b in blocks.values) {
            val rect = placed[b] ?: b.rect
            canvas.save()
            if (b.angle != 0f) canvas.rotate(b.angle)  // the block is in a frame tilted around the screen origin
            canvas.drawRoundRect(rect, pad, pad, b.bg)
            val layout = b.layout
            if (b.rowText != null) {
                b.rowText.draw(canvas, rect)
            } else if (layout == null) {
                b.name?.let { p -> canvas.drawText(b.text, rect.left + pad, rect.bottom - p.descent(), p) }
            } else {
                canvas.translate(rect.left + pad, rect.top + pad)
                layout.draw(canvas)
            }
            canvas.restore()
        }
        canvas.restore()
    }
}
