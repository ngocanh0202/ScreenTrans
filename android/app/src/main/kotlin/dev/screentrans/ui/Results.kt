package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import dev.screentrans.live.sampleStyle
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.Layout as TextLayout
import android.text.SpannableStringBuilder
import android.text.StaticLayout
import android.text.TextPaint
import android.text.style.ForegroundColorSpan
import android.text.style.StyleSpan
import android.view.MotionEvent
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import dev.screentrans.R
import dev.screentrans.core.Layout
import dev.screentrans.core.live.BlockStyle
import screentrans.text.Kind
import screentrans.text.Segment

/** Dark card with the translation of a region; Sửa / Copy buttons; touching outside closes it. */
@SuppressLint("ViewConstructor")
class ResultCard(
    context: Context,
    dim: Float = Layout.DEFAULT_DIM,  // settings "Độ tối nền"
    private val onClose: () -> Unit,
    private val onEdit: ((List<Segment>) -> Unit)? = null,
) : LinearLayout(context) {
    private val scroll = android.widget.ScrollView(context)
    private val text = TextView(context).apply {
        setTextColor(ScreenTheme.text)
        textSize = 16f
        setLineSpacing(0f, 1.15f)
    }
    private val copy = Button(context).apply {
        text = "Copy"
        isAllCaps = false
        setTextColor(ScreenTheme.text)
        setBackgroundColor(ScreenTheme.elevated)
        setCompoundDrawablesWithIntrinsicBounds(context.getDrawable(R.drawable.ic_outline_copy), null, null, null)
        compoundDrawablePadding = context.dp(4)
        centerIconAndText()
    }
    private val edit = Button(context).apply {
        text = "Sửa"
        isAllCaps = false
        setTextColor(ScreenTheme.text)
        setBackgroundColor(ScreenTheme.elevated)
        setCompoundDrawablesWithIntrinsicBounds(context.getDrawable(R.drawable.ic_outline_edit), null, null, null)
        compoundDrawablePadding = context.dp(4)
        centerIconAndText()
        visibility = GONE
    }
    private var translations: List<String> = emptyList()
    private var segments: List<Segment> = emptyList()

    init {
        orientation = VERTICAL
        background = GradientDrawable().apply {
            setColor(ScreenTheme.translucent(ScreenTheme.page, Layout.dimAlpha(dim, 1f)))
            cornerRadius = context.dp(10).toFloat()
        }
        setPadding(context.dp(14), context.dp(10), context.dp(14), context.dp(8))
        scroll.addView(text)
        addView(scroll, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        val buttons = LinearLayout(context).apply { orientation = HORIZONTAL }
        buttons.addView(edit, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { marginEnd = context.dp(8) })
        buttons.addView(copy)
        addView(buttons, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { topMargin = context.dp(6) })
        edit.setOnClickListener { onEdit?.invoke(segments) }
        copy.setOnClickListener {
            val cm = context.getSystemService(ClipboardManager::class.java)
            cm.setPrimaryClip(ClipData.newPlainText("ScreenTrans", translations.joinToString("\n")))
            copy.text = "Đã copy"
        }
    }

    fun showMessage(message: String, error: Boolean = false) {
        translations = emptyList()
        text.text = message
        text.setTextColor(if (error) ScreenTheme.warning else ScreenTheme.text)
        copy.visibility = GONE
        edit.visibility = GONE
    }

    fun showSegments(segments: List<Segment>, showSource: Boolean = false) {
        val sb = SpannableStringBuilder()
        translations = segments.filter { it.kind == Kind.TEXT }.mapNotNull { it.translation }
        for (s in segments) {
            if (sb.isNotEmpty()) sb.append("\n")
            if (s.kind == Kind.NAME) {
                val start = sb.length
                sb.append("[${s.source}]")
                sb.setSpan(StyleSpan(Typeface.BOLD), start, sb.length, 0)
                continue
            }
            if (showSource) {
                val start = sb.length
                sb.append(s.source).append("\n")
                sb.setSpan(ForegroundColorSpan(ScreenTheme.muted), start, sb.length, 0)
            }
            sb.append(s.translation ?: "")
        }
        text.setTextColor(ScreenTheme.text)
        text.text = if (sb.isEmpty()) "(không tìm thấy chữ)" else sb
        copy.text = "Copy"
        copy.visibility = if (translations.isEmpty()) GONE else VISIBLE
        this.segments = segments
        edit.visibility = if (translations.isEmpty() || onEdit == null) GONE else VISIBLE
    }

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: MotionEvent): Boolean {
        if (e.actionMasked == MotionEvent.ACTION_OUTSIDE) {
            onClose()
            return true
        }
        return super.onTouchEvent(e)
    }
}

/** Full-screen layer: each translated block drawn over its source text; tap a block for details. */
@SuppressLint("ViewConstructor")
class FullScreenLayer(
    context: Context,
    private val onBlockTapped: (Segment) -> Unit,
    private val onClose: () -> Unit,
    private var styleFrame: Bitmap? = null,
    dim: Float = Layout.DEFAULT_DIM,  // settings "Độ tối nền" (Dễ đọc style)
) : View(context) {
    private val dimBg = ScreenTheme.translucent(ScreenTheme.page, Layout.dimAlpha(dim, 1f))
    private class Block(val segment: Segment, val rect: RectF, val layout: StaticLayout?, val background: Int,
                        val rowText: dev.screentrans.live.RowText? = null)

    private val blocks = mutableListOf<Block>()
    private val bg = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = ScreenTheme.translucent(ScreenTheme.page, 217) }
    private val namePaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
        color = ScreenTheme.warning; textSize = Layout.MIN_TEXT_PX; isFakeBoldText = true
    }
    private val chipPaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply { color = ScreenTheme.text; textSize = context.dp(13).toFloat() }
    private val basePx = context.dp(16).toFloat()
    private val onScreen = IntArray(2)  // window origin, in case the system still offsets the layer
    private val pad = context.dp(4).toFloat()
    var translating = true
        private set
    /** Nothing was translated yet. */
    val isEmpty: Boolean get() = blocks.isEmpty()

    fun add(seg: Segment) {
        val rect = RectF(seg.left, seg.top, seg.right, seg.bottom)
        val colors = styleFrame?.sampleStyle(floatArrayOf(seg.left, seg.top, seg.right, seg.bottom),
            seg.lineHeight, seg.angle)
        val background = colors?.let { (it.bgArgb and 0xFFFFFF) or (204 shl 24) }
            ?: dimBg
        val rows = if (seg.kind == Kind.TEXT) dev.screentrans.live.RowText.fit(seg.translation ?: "", rect,
            seg.lineHeight, seg.linePitch, maxOf(Layout.MIN_TEXT_PX, seg.lineHeight * BlockStyle.FONT_PER_LINE),
            Layout.MIN_TEXT_PX, (resources.displayMetrics.widthPixels - rect.left).toInt(),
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
                .setEllipsize(android.text.TextUtils.TruncateAt.END)
                .build()
            rect.bottom = maxOf(rect.bottom, rect.top + layout.height + 2 * pad)
            blocks.add(Block(seg, rect, layout, background))
        }
        invalidate()
    }

    fun finish() {
        styleFrame = null
        translating = false
        invalidate()
    }

    override fun onDraw(canvas: Canvas) {
        getLocationOnScreen(onScreen)
        canvas.save()
        canvas.translate(-onScreen[0].toFloat(), -onScreen[1].toFloat())  // blocks are in screen coords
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
        canvas.restore()
        if (translating) {
            val label = "Đang dịch…"
            val w = chipPaint.measureText(label) + 2 * pad * 3
            val r = RectF(width - w - pad * 4, pad * 12, width - pad * 4, pad * 12 + chipPaint.textSize * 2)
            bg.color = ScreenTheme.translucent(ScreenTheme.page, 217)
            canvas.drawRoundRect(r, pad * 2, pad * 2, bg)
            canvas.drawText(label, r.left + pad * 3, r.centerY() - (chipPaint.descent() + chipPaint.ascent()) / 2, chipPaint)
        }
    }

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: MotionEvent): Boolean {
        if (e.actionMasked != MotionEvent.ACTION_UP) return true
        val hit = blocks.lastOrNull { b ->
            val (x, y) = screentrans.text.Deskew.rotate(e.rawX, e.rawY, b.segment.angle)  // into the block's frame
            (b.layout != null || b.rowText != null) && b.rect.contains(x, y)
        }
        if (hit == null) onClose() else onBlockTapped(hit.segment)
        return true
    }
}
