package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import dev.screentrans.R

/** Prompt to download a newer stable version. */
@SuppressLint("ViewConstructor")
class UpdateDialog(
    context: Context,
    private val version: String,
    private val onConfirm: () -> Unit,
    private val onDefer: () -> Unit,
    private val notes: String = "",
) : LinearLayout(context) {
    private val accent = ScreenTheme.primary

    init {
        orientation = VERTICAL
        background = ScreenTheme.panel(context)
        val pad = context.dp(16)
        setPadding(pad, pad, pad, pad)

        // Title
        addView(TextView(context).apply {
            text = "Có bản cập nhật mới"
            textSize = 18f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(ScreenTheme.text)
            setPadding(0, 0, 0, context.dp(4))
        })

        // Version info
        addView(TextView(context).apply {
            text = "Phiên bản $version trên GitHub. Android sẽ hỏi xác nhận trước khi cài đặt."
            textSize = 13f
            setTextColor(ScreenTheme.muted)
            setPadding(0, 0, 0, context.dp(16))
        })

        // What's new in this version (release notes from CHANGELOG / GitHub body)
        if (notes.isNotBlank()) {
            addView(TextView(context).apply {
                text = "Có gì mới:"
                textSize = 13f
                typeface = Typeface.DEFAULT_BOLD
                setTextColor(ScreenTheme.text)
                setPadding(0, 0, 0, context.dp(4))
            })
            addView(android.widget.ScrollView(context).apply {
                addView(TextView(context).apply {
                    text = notes.trim()
                    textSize = 12f
                    setTextColor(ScreenTheme.muted)
                })
                layoutParams = LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, context.dp(160))
            })
        }

        // Buttons row
        val btnRow = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, 0, 0, 0)
        }
        val updateBtn = Button(context).apply {
            text = "Cập nhật ngay"
            isAllCaps = false
            textSize = 14f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(ScreenTheme.onPrimary)
            setCompoundDrawablesWithIntrinsicBounds(context.getDrawable(R.drawable.ic_outline_download)?.apply { setTint(ScreenTheme.onPrimary) }, null, null, null)
            compoundDrawablePadding = context.dp(4)
            centerIconAndText()
            setBackgroundColor(accent)
            layoutParams = LinearLayout.LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply {
                rightMargin = context.dp(8)
            }
            setOnClickListener { onConfirm() }
        }
        val deferBtn = Button(context).apply {
            text = "Để sau"
            isAllCaps = false
            textSize = 14f
            setTextColor(ScreenTheme.muted)
            setCompoundDrawablesWithIntrinsicBounds(context.getDrawable(R.drawable.ic_outline_close)?.apply { setTint(ScreenTheme.muted) }, null, null, null)
            compoundDrawablePadding = context.dp(4)
            centerIconAndText()
            setBackgroundColor(Color.TRANSPARENT)
            layoutParams = LinearLayout.LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply {
                leftMargin = context.dp(8)
            }
            setOnClickListener { onDefer() }
        }
        btnRow.addView(updateBtn)
        btnRow.addView(deferBtn)
        addView(btnRow)
    }
}
