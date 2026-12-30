package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.widget.LinearLayout
import dev.screentrans.R
import dev.screentrans.core.subtitles.SubtitleHub
import dev.screentrans.core.subtitles.SubtitleListing
import dev.screentrans.core.ui.Questions

/**
 * "Phụ đề" (spec 2026-12-22-prebuilt-subtitles): this game's subtitles (import a file, remove) and the list shared on
 * Hugging Face (download for this game). Android does not upload: that is the Windows app's job.
 */
@SuppressLint("ViewConstructor")
class SubtitlesPanel(
    context: Context,
    game: String,
    onImport: () -> Unit,
    onRemove: () -> Unit,
    onRefresh: () -> Unit,
    private val onDownload: (SubtitleListing) -> Unit,
    onClose: (() -> Unit)?,
) : SettingsPage(context, "Phụ đề", onClose) {
    private val current = context.textLabel("")
    private val importButton = context.button("Nhập từ file…", R.drawable.ic_outline_folder, onImport)
    private val removeButton = context.button("Bỏ phụ đề", R.drawable.ic_outline_delete) {
        askFirst(this, Questions.removeSubtitles(game), onRemove)
    }
    private val empty = context.emptyState("Game này chưa có phụ đề.", "Nhập file hoặc tải từ danh sách.", "Nhập từ file…", onImport)
    private val message = MessageLine(context)
    private val refresh = context.button("Làm mới", R.drawable.ic_outline_refresh, onRefresh)
    private val listMessage = MessageLine(context)
    private val list = LinearLayout(context).apply { orientation = VERTICAL }

    init {
        add(note("Game: $game"), "xs")
        add(note("Đoạn nào có trong phụ đề được hiện bản dịch sẵn. Chữ khác vẫn dùng bộ dịch."), "xs")
        add(current, "l")
        add(importButton, "s")
        add(removeButton, "s")
        add(empty, "xl")
        add(message, "s")
        section("Danh sách trên Hugging Face")
        add(note("Phụ đề người dùng khác đã chia sẻ."), "xs")
        add(refresh, "s")
        add(listMessage, "s")
        add(list, null)
    }

    /**
     * [attached]: this game's subtitles in one line, null without one; [listings] null while the list is read, which ended
     * with [listError].
     */
    fun render(attached: String?, listings: List<SubtitleListing>?, text: String?, listError: String?, busy: Boolean) {
        val has = attached != null
        current.text = attached.orEmpty()
        for (view in listOf(current, importButton, removeButton)) view.visibility = if (has) VISIBLE else GONE
        empty.visibility = if (has || busy) GONE else VISIBLE
        for (view in listOf(importButton, removeButton, refresh)) view.enable(!busy)
        message.say(text.orEmpty())
        listMessage.say(when {
            listings == null -> "Đang đọc danh sách phụ đề…"
            listError != null -> listError
            listings.isEmpty() -> "Chưa có phụ đề nào được chia sẻ."
            else -> ""
        }, ScreenTheme.muted)
        list.removeAllViews()
        for (x in listings.orEmpty()) {
            list.addDashboardItem(context.textLabel(listOf(x.title, x.version).filter { it.isNotEmpty() }.joinToString(" · ")), 12)
            list.addDashboardItem(note("${SubtitleHub.sizeText(x.size)} · ${x.entries} đoạn · ${x.updated}"), 0)
            list.addDashboardItem(context.button("Tải về cho game này", R.drawable.ic_outline_download) { onDownload(x) }.apply {
                enable(!busy)
                contentDescription = "Tải về cho game này: ${x.title}"
            }, 8)
            list.addDashboardItem(LinearLayout(context).apply { orientation = VERTICAL; addLine() }, 12)
        }
    }
}
