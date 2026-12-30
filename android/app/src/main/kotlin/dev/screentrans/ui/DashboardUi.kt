package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Typeface
import android.graphics.drawable.Drawable
import android.graphics.drawable.RippleDrawable
import android.text.Editable
import android.text.SpannableString
import android.text.Spanned
import android.text.TextWatcher
import android.text.style.ForegroundColorSpan
import android.text.style.RelativeSizeSpan
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import dev.screentrans.core.Layout
import kotlin.math.ceil

internal val OCR_OPTIONS = mapOf("paddle" to "PaddleOCR · PP-OCRv5", "mlkit" to "ML Kit")

/** A menu row: "✓ " when [current], [label], then [status] smaller and muted ("Chưa tải · 300 MB"). */
internal fun choiceText(label: String, status: String, current: Boolean = false): CharSequence {
    val head = (if (current) "✓ " else "") + label
    if (status.isEmpty()) return head
    return SpannableString("$head · $status").apply {
        setSpan(ForegroundColorSpan(ScreenTheme.muted), head.length, length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        setSpan(RelativeSizeSpan(0.85f), head.length, length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
    }
}

internal fun Context.dashboardLabel(label: String, size: Float, color: Int = ScreenTheme.text, bold: Boolean = false) =
    TextView(this).apply {
        text = label
        textSize = size
        setTextColor(color)
        if (bold) typeface = Typeface.DEFAULT_BOLD
    }

private const val BUTTON_SIDE_DP = 10  // the least room beside icon and label

internal fun Context.dashboardButton(label: String, fill: Int = ScreenTheme.elevated, icon: Drawable? = null, action: () -> Unit) =
    Button(this).apply {
        text = label
        isAllCaps = false
        textSize = 14f
        minWidth = 0
        minimumWidth = 0
        minHeight = context.dp(48)
        stateListAnimator = null
        setPadding(context.dp(BUTTON_SIDE_DP), context.dp(6), context.dp(BUTTON_SIDE_DP), context.dp(6))
        if (icon != null) setCompoundDrawablesWithIntrinsicBounds(icon, null, null, null)
        compoundDrawablePadding = context.space("s")
        centerIconAndText()
        paintDashboardButton(fill)
        setOnClickListener { action() }
    }

/**
 * The icon and the label sit together in the middle of the button (the user's rule for icon and text buttons),
 * however wide it is laid out: a left icon is drawn at the left padding, so equal side padding that leaves just
 * room for icon + gap + label centres the pair. Follows later text and size changes; call after the button's own
 * padding is set (it is the least the sides get).
 */
internal fun TextView.centerIconAndText() {
    gravity = Gravity.CENTER
    val minSide = maxOf(paddingLeft, paddingRight)
    val recenter = Runnable {
        if (width <= 0) return@Runnable
        val icon = compoundDrawables[0] ?: compoundDrawables[2]
        val iconWidth = icon?.let { if (it.bounds.width() > 0) it.bounds.width() else it.intrinsicWidth } ?: 0
        val gap = if (icon != null) compoundDrawablePadding else 0
        // +2: a label measured exactly to its room may still wrap on rounding
        val textWidth = ceil(android.text.Layout.getDesiredWidth(text, paint)).toInt() + 2
        val side = Layout.centeredSidePadding(width, iconWidth, gap, textWidth, minSide)
        if (paddingLeft != side || paddingRight != side) setPadding(side, paddingTop, side, paddingBottom)
    }
    addOnLayoutChangeListener { view, left, _, right, _, oldLeft, _, oldRight, _ ->
        if (right - left != oldRight - oldLeft) view.post(recenter)
    }
    addTextChangedListener(object : TextWatcher {
        override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
        override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = Unit
        override fun afterTextChanged(s: Editable?) { post(recenter) }
    })
}

internal fun Button.paintDashboardButton(fill: Int) {
    val shape = ScreenTheme.box(context, fill, if (fill == ScreenTheme.elevated) ScreenTheme.border else fill)
    val ripple = if (fill == ScreenTheme.primary) ScreenTheme.translucent(ScreenTheme.page, 38) else ScreenTheme.glow
    background = RippleDrawable(ColorStateList.valueOf(ripple), shape, null)
    setTextColor(ScreenTheme.textOn(fill))
}

internal fun LinearLayout.addDashboardItem(view: View, gap: Int = 7) {
    addView(view, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = context.dp(gap) })
}

internal fun Context.dashboardRow(vararg views: View) = LinearLayout(this).apply {
    orientation = LinearLayout.HORIZONTAL
    gravity = Gravity.CENTER_VERTICAL
    views.forEachIndexed { index, view ->
        // as high as the highest, whose label may need two lines
        addView(view, LinearLayout.LayoutParams(0, MATCH_PARENT, 1f).apply { if (index != 0) marginStart = context.dp(6) })
    }
}

/** Two buttons side by side, or one under the other where a label would not fit on one line (large text). */
@SuppressLint("ViewConstructor")
internal class ButtonPair(context: Context, private val first: Button, private val second: Button) : LinearLayout(context) {
    init {
        for (button in listOf(first, second)) addView(button, LayoutParams(0, MATCH_PARENT, 1f))
    }

    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        val gap = context.dp(6)
        val room = (MeasureSpec.getSize(widthMeasureSpec) - gap) / 2
        val stacked = listOf(first, second).any { it.leastWidth() > room }
        orientation = if (stacked) VERTICAL else HORIZONTAL
        for (button in listOf(first, second)) (button.layoutParams as LayoutParams).run {
            width = if (stacked) MATCH_PARENT else 0
            height = if (stacked) WRAP_CONTENT else MATCH_PARENT
            weight = if (stacked) 0f else 1f
            leftMargin = if (!stacked && button === second) gap else 0  // marginStart is not looked at again while measuring
            topMargin = if (stacked && button === second) gap else 0
        }
        super.onMeasure(widthMeasureSpec, heightMeasureSpec)
    }

    fun enable(on: Boolean) = listOf(first, second).forEach { it.enable(on) }

    private fun Button.leastWidth(): Int {
        val icon = compoundDrawables[0]?.let { it.intrinsicWidth + compoundDrawablePadding } ?: 0
        return 2 * context.dp(BUTTON_SIDE_DP) + icon + ceil(android.text.Layout.getDesiredWidth(text, paint)).toInt() + 2
    }
}
