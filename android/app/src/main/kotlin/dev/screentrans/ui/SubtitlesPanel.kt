package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import dev.screentrans.R
import dev.screentrans.core.subtitles.SubtitleHub
import dev.screentrans.core.subtitles.SubtitleListing

/**
 * "Phụ đề dịch sẵn" (spec 2026-12-22-prebuilt-subtitles): this game's subtitles (import a file, remove) and the list
 * shared on Hugging Face (download for this game). Android does not upload: that is the Windows app's job.
 */
@SuppressLint("ViewConstructor")
class SubtitlesPanel(
    context: Context,
    private val game: String,
    private val onImport: () -> Unit,
    private val onRemove: () -> Unit,
    private val onRefresh: () -> Unit,
    private val onDownload: (SubtitleListing) -> Unit,
    private val onClose: () -> Unit,
) : LinearLayout(context) {
    private val accent = ScreenTheme.primary
    private val list = LinearLayout(context).apply { orientation = VERTICAL }

    init {
        orientation = VERTICAL
        background = ScreenTheme.panel(context)
        val pad = context.dp(12)
        setPadding(pad, pad, pad, pad)
        addView(TextView(context).apply { text = "Phụ đề dịch sẵn — $game"; textSize = 16f; setTextColor(ScreenTheme.text) })
        addView(TextView(context).apply {
            text = "Đoạn nào có trong file phụ đề của game thì hiện bản dịch sẵn, cuộn theo khung chữ của game; " +
                "chữ khác vẫn dùng bộ dịch."
            textSize = 12f; setTextColor(ScreenTheme.muted); setPadding(0, context.dp(6), 0, context.dp(6))
        })
        addView(ScrollView(context).apply { addView(list) }, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        addView(Button(context).apply {
            text = "Đóng"; isAllCaps = false; setTextColor(ScreenTheme.text); setBackgroundColor(Color.TRANSPARENT)
            setCompoundDrawablesWithIntrinsicBounds(context.getDrawable(R.drawable.ic_outline_close), null, null, null)
            compoundDrawablePadding = context.dp(4)
            centerIconAndText()
            setOnClickListener { onClose() }
        })
    }

    /** [current]: this game's subtitles in one line, null without one; [listings] null while the list is read. */
    fun render(current: String?, listings: List<SubtitleListing>?, message: String?, busy: Boolean) {
        list.removeAllViews()
        list.addView(line(current ?: "Chưa có (dùng bộ dịch)", 14f, ScreenTheme.text))
        list.addView(LinearLayout(context).apply {
            orientation = HORIZONTAL
            addView(action("Nhập từ file…", !busy, R.drawable.ic_outline_folder) { onImport() })
            addView(action("Bỏ phụ đề", !busy && current != null, R.drawable.ic_outline_delete) { onRemove() })
        })
        if (message != null) list.addView(line(message, 12f, ScreenTheme.muted))
        list.addView(line("Tải về từ Hugging Face", 14f, ScreenTheme.text).apply { setPadding(0, context.dp(10), 0, 0) })
        list.addView(action("Làm mới", !busy, R.drawable.ic_outline_refresh) { onRefresh() })
        when {
            listings == null -> list.addView(line("Đang đọc danh sách…", 12f, ScreenTheme.muted))
            listings.isEmpty() -> list.addView(line("Chưa có phụ đề nào được chia sẻ.", 12f, ScreenTheme.muted))
        }
        for (x in listings.orEmpty()) {
            list.addView(LinearLayout(context).apply {
                orientation = VERTICAL
                background = GradientDrawable().apply { setColor(ScreenTheme.elevated); cornerRadius = context.dp(9).toFloat() }
                setPadding(context.dp(10), context.dp(8), context.dp(10), context.dp(8))
                addView(line(listOf(x.title, x.version).filter { it.isNotEmpty() }.joinToString(" · "), 14f, ScreenTheme.text))
                addView(line("${SubtitleHub.sizeText(x.size)} · ${x.entries} đoạn · ${x.updated}", 12f, ScreenTheme.muted))
                addView(action("Tải về cho game này", !busy, R.drawable.ic_outline_download) { onDownload(x) })
            }, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply { setMargins(0, context.dp(4), 0, context.dp(4)) })
        }
    }

    private fun line(value: String, size: Float, color: Int) = TextView(context).apply {
        text = value; textSize = size; setTextColor(color); setPadding(0, context.dp(4), 0, context.dp(4))
    }

    private fun action(label: String, enabled: Boolean, icon: Int? = null, run: () -> Unit) = TextView(context).apply {
        text = label
        textSize = 13f
        setTextColor(ScreenTheme.onPrimary)
        setPadding(context.dp(12), context.dp(6), context.dp(12), context.dp(6))
        centerIconAndText()
        if (icon != null) {
            setCompoundDrawablesWithIntrinsicBounds(context.getDrawable(icon)?.apply { setTint(ScreenTheme.onPrimary) }, null, null, null)
            compoundDrawablePadding = context.dp(4)
        }
        background = GradientDrawable().apply { setColor(accent); cornerRadius = context.dp(7).toFloat() }
        isEnabled = enabled
        alpha = if (enabled) 1f else 0.4f
        layoutParams = LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { setMargins(0, context.dp(6), context.dp(6), context.dp(4)) }
        setOnClickListener { if (isEnabled) run() }
    }
}
