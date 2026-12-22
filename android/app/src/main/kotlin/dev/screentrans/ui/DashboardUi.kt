package dev.screentrans.ui

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Typeface
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.text.SpannableString
import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.text.style.RelativeSizeSpan
import android.text.style.StyleSpan
import android.view.Gravity
import android.view.Menu
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView

internal val OCR_OPTIONS = mapOf("paddle" to "PaddleOCR · PP-OCRv5", "mlkit" to "ML Kit")

internal fun Menu.addConnectionHeading(title: String) {
    val highlighted = SpannableString(title).apply {
        setSpan(ForegroundColorSpan(ScreenTheme.primary), 0, length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        setSpan(StyleSpan(Typeface.BOLD), 0, length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
    }
    add(highlighted).isEnabled = false
}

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

internal fun Context.dashboardButton(label: String, fill: Int = ScreenTheme.elevated, icon: Drawable? = null, action: () -> Unit) =
    Button(this).apply {
        text = label
        isAllCaps = false
        textSize = 14f
        minWidth = 0
        minimumWidth = 0
        minHeight = context.dp(48)
        stateListAnimator = null
        setPadding(context.dp(10), context.dp(6), context.dp(10), context.dp(6))
        if (icon != null) setCompoundDrawablesWithIntrinsicBounds(icon, null, null, null)
        paintDashboardButton(fill)
        setOnClickListener { action() }
    }

internal fun Button.paintDashboardButton(fill: Int) {
    val shape = GradientDrawable().apply {
        setColor(fill)
        cornerRadius = context.dp(8).toFloat()
        setStroke(context.dp(1).coerceAtLeast(1), if (fill == ScreenTheme.elevated) ScreenTheme.border else fill)
    }
    val ripple = if (fill == ScreenTheme.primary) ScreenTheme.translucent(ScreenTheme.page, 38) else ScreenTheme.glow
    background = RippleDrawable(ColorStateList.valueOf(ripple), shape, null)
    setTextColor(ScreenTheme.textOn(fill))
}

internal fun Button.markDashboardChoice(selected: Boolean) {
    if (isSelected == selected) return
    isSelected = selected
    paintDashboardButton(if (selected) ScreenTheme.primary else ScreenTheme.elevated)
    // The glyph follows the label: dark on the accent fill, accent-coloured again when idle.
    // mutate() keeps the tint local to this button (drawables share their constant state).
    val icon = compoundDrawables[0]?.mutate() ?: return
    icon.setTint(if (selected) ScreenTheme.onPrimary else ScreenTheme.primary)
    setCompoundDrawablesWithIntrinsicBounds(icon, null, null, null)
}

internal fun LinearLayout.addDashboardCard(title: String): LinearLayout = LinearLayout(context).also { card ->
    card.orientation = LinearLayout.VERTICAL
    card.background = ScreenTheme.panel(context)
    val padding = context.dp(12)
    card.setPadding(padding, padding, padding, padding)
    card.addView(context.dashboardLabel(title, 15f, bold = true))
    addDashboardItem(card, 10)
}

internal fun LinearLayout.addDashboardItem(view: View, gap: Int = 7) {
    addView(view, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = context.dp(gap) })
}

internal fun Context.dashboardRow(vararg views: View) = LinearLayout(this).apply {
    orientation = LinearLayout.HORIZONTAL
    gravity = Gravity.CENTER_VERTICAL
    views.forEachIndexed { index, view ->
        addView(view, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply {
            if (index != 0) marginStart = context.dp(6)
        })
    }
}
