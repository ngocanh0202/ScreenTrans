package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.os.Bundle
import android.text.InputType
import android.view.View
import android.view.ViewGroup
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.inputmethod.EditorInfo
import android.widget.AbsListView
import android.widget.BaseAdapter
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ListView
import android.widget.PopupMenu
import dev.screentrans.core.history.HistoryEntry
import dev.screentrans.core.ui.HistoryState
import dev.screentrans.core.ui.keepPlace

private const val LOW_DP = 480         // a window lower than this has no room for a list under the fields
private const val LARGE_TEXT = 1.5f    // nor has one with text from this size on

/**
 * "Lịch sử", like windows/app/gui/history_page.py: a game, a search and its sentences, the newest first. It shows the
 * HistoryState it is given and asks through [actions]; a tapped sentence opens in HistoryEditView.
 */
@SuppressLint("ViewConstructor")
class HistoryView(context: Context, private val actions: Actions) : LinearLayout(context) {
    interface Actions {
        /** Another game or another searched text: read again. */
        fun changed()
        fun open(entry: HistoryEntry)
        fun goHome()
    }

    private var state = HistoryState()

    /** The game of the page; "": the owner says which. */
    val game: String get() = state.game
    val games: List<Pair<String, String>> get() = state.games
    val query: String get() = search.text.toString()

    private val gameButton = context.button("", onClick = ::chooseGame)
    private val search = context.textBox("Tìm trong câu gốc hoặc bản dịch").apply {
        inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
        imeOptions = EditorInfo.IME_ACTION_SEARCH
        whenTyped(actions::changed)
    }
    private val searchRow = context.field("Tìm câu", search)
    private val message = FrameLayout(context)
    private val messages = mapOf(
        HistoryState.Shows.NOTHING_FOUND to context.emptyState("Không tìm thấy câu nào", "Thử chữ khác hoặc xóa ô tìm."),
        HistoryState.Shows.NO_SENTENCES to context.emptyState("Chưa có câu nào", "Câu đã dịch của game này sẽ hiện ở đây.",
            "Về Trang chính", actions::goHome),
    )
    private val rows = Rows()
    private val list = ListView(context).apply {
        divider = null  // each row draws its line
        selector = ColorDrawable(Color.TRANSPARENT)  // and lights up by itself
        itemsCanFocus = true
    }
    private var placeAgain: IntArray? = null  // from before the screen was made again: (sentence, top)

    init {
        orientation = VERTICAL
        val head = LinearLayout(context).apply {
            orientation = VERTICAL
            addView(context.textLabel("Lịch sử", "title", bold = true).apply { isAccessibilityHeading = true })
            addDashboardItem(context.textLabel("Lịch sử chỉ nằm trên máy này. Đổi trong Cài đặt → Dữ liệu.", "caption", ScreenTheme.muted), 4)
            addDashboardItem(context.field("Game", gameButton), 12)
            addDashboardItem(searchRow, 12)
            addDashboardItem(message, 12)
        }
        val config = resources.configuration
        if (config.screenHeightDp < LOW_DP || config.fontScale >= LARGE_TEXT) {
            head.layoutParams = AbsListView.LayoutParams(MATCH_PARENT, WRAP_CONTENT)
            list.addHeaderView(head, null, false)  // it scrolls away with the sentences
        } else addView(head, LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        addView(list, LayoutParams(MATCH_PARENT, 0, 1f))
        list.adapter = rows
        render(state)
    }

    fun render(now: HistoryState) {
        val before = state
        state = now
        if (gameButton.text.toString() != now.name) gameButton.text = now.name
        gameButton.contentDescription = "Game. Đang chọn ${now.name}"
        searchRow.visibility = if (now.canSearch) VISIBLE else GONE
        val view = messages[now.shows]
        if (message.getChildAt(0) !== view) {
            message.removeAllViews()
            view?.let { message.addView(it, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT)) }
        }
        if (now.found != before.found) showRows(before, now)
    }

    /** The sentence at the top stays there, while the user has not turned to another game or text. */
    private fun showRows(before: HistoryState, now: HistoryState) {
        val heads = list.headerViewsCount
        val first = list.firstVisiblePosition - heads
        val top = list.getChildAt(0)?.top ?: 0
        val again = placeAgain
        placeAgain = null
        val place = if (first > 0 && now.game == before.game && searched == query) keepPlace(before.found, first, now.found) else 0
        searched = query
        rows.notifyDataSetChanged()
        if (again != null) list.setSelectionFromTop(again[0] + heads, again[1])
        else if (place > 0) list.setSelectionFromTop(place + heads, top)
        else if (first > 0) list.setSelection(0)
    }

    private var searched = ""  // what the rows were read for

    /** Show the sentences of [id]. */
    fun turnTo(id: String) {
        if (id == state.game) return
        render(HistoryState(id, state.games))
        actions.changed()
    }

    private fun chooseGame() {
        PopupMenu(context, gameButton).apply {
            for ((id, name) in state.games) {
                menu.add(choiceText(name, "", id == state.game)).setOnMenuItemClickListener { turnTo(id); true }
            }
            show()
        }
    }

    /** For [restore] when the screen is made again. */
    fun state() = Bundle().apply {
        putString("game", state.game)
        putString("query", query)
        putIntArray("place", placeAgain ?: intArrayOf(list.firstVisiblePosition - list.headerViewsCount, list.getChildAt(0)?.top ?: 0))
    }

    fun restore(before: Bundle) {
        state = HistoryState(before.getString("game").orEmpty())
        search.setText(before.getString("query"))
        searched = query
        placeAgain = before.getIntArray("place")?.takeIf { it[0] > 0 }  // else at the top, or not read yet
    }

    /** Only the rows on the screen exist: each is given another sentence when it is scrolled back in. */
    private inner class Rows : BaseAdapter() {
        override fun getCount() = state.found.size
        override fun getItem(position: Int) = state.found[position]
        override fun getItemId(position: Int) = position.toLong()
        override fun getView(position: Int, old: View?, parent: ViewGroup): View =
            (old as? SentenceRow)?.apply { show(getItem(position)) } ?: context.sentenceRow(getItem(position), actions::open)
    }
}
