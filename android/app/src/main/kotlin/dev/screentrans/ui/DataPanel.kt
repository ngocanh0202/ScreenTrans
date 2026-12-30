package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.widget.LinearLayout
import dev.screentrans.R
import dev.screentrans.core.subtitles.SubtitleHub

/** What "Dữ liệu" shows. */
data class DataState(
    val saveHistory: Boolean,
    val savePairs: Boolean,
    /** (id, name) of each game that has a history. */
    val games: List<Pair<String, String>>,
    /** Which of them "Xóa lịch sử của game này" means; "": none. */
    val game: String,
    /** What came of the last deletion, "" when none; [undeleted]: a file could not be deleted yet. */
    val historyMessage: String,
    val undeleted: Boolean,
    /** The history is being deleted, or a backup or a restore runs: nothing else may start. */
    val busy: Boolean,
    val restoring: Boolean,
    val backupMessage: String,
    /** Each data file with its size in bytes, -1: not recorded yet. */
    val files: List<Pair<String, Long>>,
    /** Translations are kept for the next start: there may be some without any history. */
    val remembered: Boolean = false,
)

/** "Dữ liệu": what the app keeps on this phone: the history, the data for training a model, and the backup of all of it. */
@SuppressLint("ViewConstructor")
class DataPanel(context: Context, private val actions: Actions, onClose: (() -> Unit)?) : SettingsPage(context, "Dữ liệu", onClose) {
    interface Actions {
        fun saveHistory(on: Boolean)
        fun chooseGame(id: String)
        /** Null: of all games. Not asked yet. */
        fun clearHistory(game: Pair<String, String>?)
        fun deleteAgain()
        fun savePairs(on: Boolean)
        fun share(name: String)
        fun backup()
        fun restore()
    }

    private var state: DataState? = null
    private val history = SwitchRow(context, "Lưu lịch sử", "Câu đã dịch nằm trên máy này và không gửi đi đâu. Khi tắt, câu mới " +
        "chỉ giữ đến lúc thoát app; lịch sử cũ còn đến khi bạn xóa.") { actions.saveHistory(it) }
    private val game = ChoiceButton(context, "Game") { actions.chooseGame(it) }
    private val gameRow = context.field("Game", game)
    private val clearOne = context.button("Xóa lịch sử của game này", R.drawable.ic_outline_delete) {
        state?.let { s -> s.games.firstOrNull { it.first == s.game }?.let(actions::clearHistory) }
    }
    private val clearAll = context.button("Xóa lịch sử của mọi game", R.drawable.ic_outline_delete) { actions.clearHistory(null) }
    private val none = note("Chưa có lịch sử")
    private val historyMessage = MessageLine(context)
    private val again = context.button("Thử xóa lại", R.drawable.ic_outline_refresh) { actions.deleteAgain() }
    private val pairs = SwitchRow(context, "Ghi dữ liệu dịch", "Ghi câu gốc, bản dịch và lỗi bạn sửa để cải tiến model. App không " +
        "gửi các file này đi đâu; bạn tự chia sẻ khi muốn.") { actions.savePairs(it) }
    private val files = LinearLayout(context).apply { orientation = VERTICAL }
    private val backup = context.button("Sao lưu dữ liệu…", R.drawable.ic_outline_backup) { actions.backup() }
    private val restore = context.button("Khôi phục từ bản sao lưu…", R.drawable.ic_outline_restore) { actions.restore() }
    private val backupMessage = MessageLine(context)

    init {
        add(history)
        add(pairs, "l")
        section("Xóa lịch sử")
        add(none, "xs")
        add(gameRow)
        add(clearOne, "s")
        add(clearAll, "s")
        add(historyMessage, "s")
        add(again, "s")
        section("File dữ liệu dịch")
        add(files, null)
        section("Sao lưu")
        add(note("Gồm thiết lập, thuật ngữ, lịch sử và dữ liệu dịch. Không gồm khóa API, model và phụ đề."), "xs")
        add(backup, "s")
        add(restore, "s")
        add(backupMessage, "s")
    }

    fun render(now: DataState) {
        history.show(now.saveHistory)
        pairs.show(now.savePairs)
        // a restore replaces both choices
        for (view in listOf(history, pairs)) view.enable(!now.restoring)
        val any = now.games.isNotEmpty()
        none.visibility = if (any) GONE else VISIBLE
        for (view in listOf(gameRow, clearOne)) view.visibility = if (any) VISIBLE else GONE
        clearAll.visibility = if (any || now.remembered) VISIBLE else GONE
        game.show(now.games, now.game)
        for (view in listOf(game, clearOne, clearAll, again, backup, restore)) view.enable(!now.busy)
        historyMessage.say(now.historyMessage, if (now.undeleted) ScreenTheme.errorText else ScreenTheme.text)
        again.visibility = if (now.undeleted) VISIBLE else GONE
        backupMessage.say(now.backupMessage)
        if (now.files != state?.files) showFiles(now.files)
        state = now
    }

    private fun showFiles(all: List<Pair<String, Long>>) {
        files.removeAllViews()
        for ((name, size) in all) {
            files.addDashboardItem(context.textLabel(name), 12)
            files.addDashboardItem(note(if (size < 0) "Chưa có dữ liệu" else SubtitleHub.sizeText(size)), 0)
            if (size >= 0) files.addDashboardItem(context.button("Chia sẻ", R.drawable.ic_outline_share) { actions.share(name) }
                .apply { contentDescription = "Chia sẻ $name" }, 8)
        }
    }
}
