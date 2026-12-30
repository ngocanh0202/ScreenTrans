package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.view.Gravity
import android.view.View
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import dev.screentrans.LastCapture
import dev.screentrans.R
import dev.screentrans.core.CaptureScale
import dev.screentrans.core.ui.PreviewFit
import dev.screentrans.core.ui.previewNote
import dev.screentrans.live.sampleStyle
import screentrans.text.Kind

private const val LOWEST_DP = 120
private const val HIGHEST = 0.45f  // of the screen: the main buttons stay in sight on an upright phone
private const val REGION_DP = 2

/**
 * The frame that was translated last, with its translations drawn as in the game and a line around what was translated.
 * Only what [show] is given, only in memory. Without one: how to get a first one.
 */
@SuppressLint("ViewConstructor")
class PreviewView(context: Context, onChooseRegion: () -> Unit) : LinearLayout(context) {
    private val picture = Picture(context)
    private val framed = FrameLayout(context)
    private val caption = context.textLabel("", "caption", ScreenTheme.muted)
    private val empty = LinearLayout(context)
    private val emptyNote: TextView = context.textLabel("", "caption", ScreenTheme.muted).apply { gravity = Gravity.CENTER }
    private var capture: LastCapture? = null
    private var needsRegion = false

    init {
        orientation = VERTICAL
        fun regionButton() = context.button("Chọn vùng dịch…", R.drawable.ic_outline_crop, onChooseRegion)
        val gap = context.space("s")
        framed.addView(picture, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        framed.addView(regionButton(), FrameLayout.LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT,
            Gravity.TOP or Gravity.END).apply { setMargins(gap, gap, gap, gap) })
        empty.apply {
            orientation = VERTICAL
            gravity = Gravity.CENTER
            minimumHeight = context.dp(LOWEST_DP)
            background = ScreenTheme.box(context, ScreenTheme.surface)
            val pad = context.space("l")
            setPadding(pad, pad, pad, pad)
            addView(emptyNote, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
            addView(regionButton(), LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { topMargin = pad })
        }
        for (view in listOf(framed, caption, empty)) addDashboardItem(view, if (view === caption) 4 else 0)
        showNotes()
    }

    /** null: no picture any more, or none yet. */
    fun show(capture: LastCapture?) {
        this.capture = capture?.takeUnless { it.frame.isRecycled }
        picture.show(this.capture)
        showNotes()
    }

    /** How the game draws its translations, and whether a region is still to be chosen. */
    fun set(readable: Boolean, dim: Float, needsRegion: Boolean) {
        this.needsRegion = needsRegion
        picture.setStyle(readable, dim)
        showNotes()
    }

    private fun showNotes() {
        val shown = capture != null
        val note = previewNote(shown, needsRegion)
        framed.visibility = if (shown) VISIBLE else GONE
        caption.visibility = framed.visibility
        empty.visibility = if (shown) GONE else VISIBLE
        caption.text = note
        emptyNote.text = note
    }

    private class Picture(context: Context) : View(context) {
        private var capture: LastCapture? = null
        private var readable = false
        private var dim = 1f
        private var blocks: BlockPainter? = null  // laid out when first drawn
        private val smooth = Paint(Paint.FILTER_BITMAP_FLAG)
        private val edge = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; color = ScreenTheme.primary }

        init {
            background = ScreenTheme.box(context, ScreenTheme.surface)
            contentDescription = "Ảnh lần dịch gần nhất, có bản dịch"
        }

        fun show(capture: LastCapture?) {
            if (capture === this.capture) return
            this.capture = capture
            blocks = null
            requestLayout()
            invalidate()
        }

        fun setStyle(readable: Boolean, dim: Float) {
            if (readable == this.readable && dim == this.dim) return
            this.readable = readable
            this.dim = dim
            blocks = null
            invalidate()
        }

        override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
            val w = MeasureSpec.getSize(widthMeasureSpec)
            val frame = capture?.frame
            setMeasuredDimension(w, PreviewFit.height(w, frame?.width ?: 0, frame?.height ?: 0, context.dp(LOWEST_DP),
                (resources.displayMetrics.heightPixels * HIGHEST).toInt()))
        }

        override fun onDraw(canvas: Canvas) {
            val c = capture ?: return
            if (c.frame.isRecycled) return
            val painter = blocks ?: layOut(c).also { blocks = it }
            val (left, top, scale) = PreviewFit.place(width, height, c.frame.width, c.frame.height)
            canvas.save()
            canvas.translate(left, top)
            canvas.scale(scale, scale)
            canvas.clipRect(0f, 0f, c.frame.width.toFloat(), c.frame.height.toFloat())
            canvas.drawBitmap(c.frame, 0f, 0f, smooth)
            canvas.save()
            canvas.scale(c.scale, c.scale)  // the blocks are in the pixels of the screen
            painter.draw(canvas)
            canvas.restore()
            edge.strokeWidth = context.dp(REGION_DP) / scale
            for (r in c.regions) canvas.drawRect(r[0].toFloat(), r[1].toFloat(), r[2].toFloat(), r[3].toFloat(), edge)
            canvas.restore()
        }

        /** At the size of the screen, as in the game: text that fits there fits here. */
        private fun layOut(c: LastCapture) = BlockPainter(context, dim).also { painter ->
            for (s in c.segments) {
                if (s.translation.isNullOrEmpty() && s.kind != Kind.NAME) continue
                val colors = if (readable) null
                    else c.frame.sampleStyle(floatArrayOf(s.left, s.top, s.right, s.bottom), s.lineHeight, s.angle)
                painter.add(CaptureScale.segment(s, 1 / c.scale), colors, (c.frame.width / c.scale).toInt())
            }
        }
    }
}
