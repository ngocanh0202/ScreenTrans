package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.widget.LinearLayout
import android.widget.ScrollView
import dev.screentrans.R

private const val NOTES_DP = 160

/** Asked when the app opens and a newer stable version is out. */
@SuppressLint("ViewConstructor")
class UpdateDialog(context: Context, version: String, onConfirm: () -> Unit, onDefer: () -> Unit, notes: String = "") :
    LinearLayout(context) {
    init {
        orientation = VERTICAL
        background = ScreenTheme.panel(context)
        val pad = context.space("l")
        setPadding(pad, pad, pad, pad)
        addView(context.textLabel("Có bản cập nhật mới", "title", bold = true))
        addDashboardItem(context.textLabel("Phiên bản $version trên GitHub. Android sẽ hỏi xác nhận trước khi cài đặt.", "caption",
            ScreenTheme.muted), 4)
        if (notes.isNotBlank()) {
            addDashboardItem(context.textLabel("Có gì mới:", bold = true), 12)
            addView(ScrollView(context).apply { addView(context.textLabel(notes.trim(), "caption", ScreenTheme.muted)) },
                LayoutParams(LayoutParams.MATCH_PARENT, context.dp(NOTES_DP)))
        }
        addDashboardItem(context.dashboardRow(
            context.button("Để sau", R.drawable.ic_outline_close, onDefer),
            context.primaryButton("Cập nhật ngay", R.drawable.ic_outline_download, onConfirm),
        ), 16)
    }
}
