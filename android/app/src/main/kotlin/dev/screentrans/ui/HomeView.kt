package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Typeface
import android.graphics.drawable.RippleDrawable
import android.text.TextUtils
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.Button
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.TextView
import dev.screentrans.R
import dev.screentrans.core.Layout
import dev.screentrans.core.history.HistoryEntry
import dev.screentrans.core.profile.Profile
import dev.screentrans.core.ui.HomeState
import dev.screentrans.core.ui.SetupStep
import dev.screentrans.core.ui.StepState
import dev.screentrans.core.ui.Tone

private const val ACTION_DP = 52
private const val MARK_DP = 26
private const val BIG_TEXT = 1.5f  // from this system text size on, what stands side by side goes below each other
private val OCR_TITLES = listOf(Profile.ONE_SHOT to "Nhận diện chữ, Dịch một lần", Profile.LIVE to "Nhận diện chữ, Live")

/**
 * "Trang chính", like windows/app/gui/home_page.py: the game and what the app is doing; the steps before the first
 * picture, or the picture and the main actions; the newest sentences; the quick settings. It shows the HomeState it is
 * given and asks through [actions].
 */
@SuppressLint("ViewConstructor")
class HomeView(context: Context, badge: View, picker: View, private val actions: Actions) : ScrollView(context) {
    interface Actions {
        fun chooseGame(anchor: View)
        fun stopCapture()
        fun retry()
        /** The button of HomeState.nextStep. */
        fun nextStep()
        fun changeSource()
        fun chooseRegion()
        fun translateOnce()
        fun toggleLive()
        fun setScreenScope(screen: Boolean)
        fun openEntry(entry: HistoryEntry)
        fun chooseOcr(anchor: View, mode: String)
        fun setReadable(readable: Boolean)
        fun stepTextScale(up: Boolean)
    }

    private val sideBySide = resources.configuration.fontScale < BIG_TEXT

    // ---- header
    private val game = context.textLabel("", "title", bold = true).apply {
        maxLines = 2
        ellipsize = TextUtils.TruncateAt.END
        gravity = Gravity.CENTER_VERTICAL
        minHeight = context.dp(48)
        setCompoundDrawablesWithIntrinsicBounds(null, null, context.outlineIcon(R.drawable.ic_outline_arrow_down, ScreenTheme.muted), null)
        tapsAsButton { actions.chooseGame(this) }
    }
    private val stop = context.button("Dừng chụp", R.drawable.ic_outline_stop, actions::stopCapture)
    private val status = context.textLabel("").apply { accessibilityLiveRegion = ACCESSIBILITY_LIVE_REGION_POLITE }
    private val retry = context.button("Thử lại", R.drawable.ic_outline_refresh, actions::retry)
    private val loading = ProgressBar(context, null, android.R.attr.progressBarStyleHorizontal).apply {
        isIndeterminate = true
        contentDescription = "Đang tải"
    }

    // ---- no source yet
    private val setup = column()
    private val steps = column()
    private val next = context.primaryButton("", onClick = actions::nextStep)
    private var shownSteps: List<SetupStep>? = null

    // ---- a source is captured
    private val work = column()
    val preview = PreviewView(context, actions::chooseRegion)
    private val once = context.primaryButton("Dịch một lần", R.drawable.ic_outline_translate, actions::translateOnce)
    private val live = context.button("Bật Live", onClick = actions::toggleLive).apply { typeface = Typeface.DEFAULT_BOLD }
    private var liveShown: Boolean? = null

    // ---- the sentences
    private val lower = column()
    private val recentTitle = heading("").apply { maxLines = 2; ellipsize = TextUtils.TruncateAt.END }
    private val recentNote = context.textLabel("", color = ScreenTheme.muted)
    private val recent = column()
    private val guide = column()

    // ---- quick settings
    private val quick = column()
    private val source = context.button("Đổi nguồn…", R.drawable.ic_outline_camera, actions::changeSource)
    private val scopes = context.segmented(listOf("region" to "Vùng", "screen" to "Toàn màn hình")) { actions.setScreenScope(it == "screen") }
    private val scope = context.field("Phạm vi dịch", scopes)
    private val ocrButtons = HashMap<String, Button>()
    private val ocrInUse = HashMap<String, TextView>()
    private val styles = context.segmented(listOf("classic" to "Dễ đọc", "match" to "Giống game")) { actions.setReadable(it == "classic") }
    private val scale = context.stepper("Cỡ chữ", actions::stepTextScale)

    init {
        isFillViewport = true
        val s = space("s")
        val m = space("m")
        val l = space("l")
        val page = column()
        addView(page, LayoutParams(MATCH_PARENT, WRAP_CONTENT))

        val name = FrameLayout(context).apply { addView(game, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT)) }
        page.addView(LinearLayout(context).apply {
            orientation = if (sideBySide) LinearLayout.HORIZONTAL else LinearLayout.VERTICAL
            gravity = if (sideBySide) Gravity.CENTER_VERTICAL else Gravity.START
            addView(name, if (sideBySide) LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f) else LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            addView(stop, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { if (sideBySide) marginStart = s })
        })
        page.add(badge, s)
        page.add(LinearLayout(context).apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(status, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            addView(retry, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { marginStart = s })
        }, s)
        page.add(loading, 0)

        setup.addView(steps)
        next.minHeight = context.dp(ACTION_DP)
        setup.add(next, m)
        page.add(setup, m)

        for (button in listOf(once, live)) button.minHeight = context.dp(ACTION_DP)
        work.addView(preview)
        if (sideBySide) work.add(context.dashboardRow(once, live), m) else listOf(once, live).forEach { work.add(it, s) }
        page.add(work, m)

        for (line in HomeState.GUIDE) guide.add(context.textLabel("•  $line", color = ScreenTheme.muted), s)
        lower.addView(recentTitle)
        lower.add(recentNote, s)
        lower.add(guide, 0)
        lower.add(recent, 0)

        quick.addView(heading("Thiết lập nhanh"))
        quick.add(source, s)
        quick.add(heading("Bộ dịch"), l)
        quick.add(picker, s)
        for ((mode, title) in OCR_TITLES) {
            val button = context.button("") { actions.chooseOcr(ocrButtons.getValue(mode), mode) }
            val used = context.textLabel("", "caption", ScreenTheme.muted)
            ocrButtons[mode] = button
            ocrInUse[mode] = used
            quick.add(context.field(title, button, used), l)
        }
        quick.add(context.field("Kiểu bản dịch", styles), l)
        quick.add(context.field("Cỡ chữ", scale), l)
        lower.add(quick, l)
        page.add(lower, l)
    }

    fun render(state: HomeState) {
        showHeader(state)
        showSetup(state)
        setup.visibility = shownIf(!state.canTranslate)
        work.visibility = shownIf(state.canTranslate)
        source.visibility = shownIf(state.canTranslate)
        showLive(state.live)
        placeScope(state.canTranslate)
        // read on another thread: nothing to show for a moment after the start
        lower.visibility = if (state.game.isEmpty()) INVISIBLE else VISIBLE
        showRecent(state)
        scopes.show(if (state.screenScope) "screen" else "region")
        preview.set(state.readable, state.dim, state.needsRegion)
        styles.show(if (state.readable) "classic" else "match")
        val size = state.textScale
        scale.show("${Math.round(size * 100)}%", Layout.prevScale(size) < size, Layout.nextScale(size) > size)
        for ((mode, title) in OCR_TITLES) {
            val (choice, used) = state.ocr[mode] ?: continue
            ocrButtons.getValue(mode).apply {
                if (text.toString() != choice) text = choice
                contentDescription = "$title. Đang chọn $choice"
            }
            ocrInUse.getValue(mode).text = used
        }
    }

    private fun showHeader(state: HomeState) {
        game.text = state.game
        game.visibility = if (state.game.isEmpty()) INVISIBLE else VISIBLE
        game.contentDescription = "Game: ${state.game}. Đổi game"
        stop.visibility = shownIf(state.running)
        val now = state.status
        if (status.text.toString() != now.text) status.text = now.text  // a screen reader reads each new text out
        status.setTextColor(when (now.tone) {
            Tone.PLAIN -> ScreenTheme.muted
            Tone.LIVE -> ScreenTheme.successText
            Tone.PROBLEM -> ScreenTheme.warning
        })
        retry.visibility = shownIf(now.canRetry)
        loading.visibility = shownIf(now.busy)
    }

    private fun showSetup(state: HomeState) {
        state.nextStep?.let { if (next.text.toString() != it) next.text = it }
        if (state.steps == shownSteps) return
        shownSteps = state.steps
        steps.removeAllViews()
        state.steps.forEachIndexed { i, step -> steps.addView(stepRow(i + 1, step)) }
    }

    private fun stepRow(number: Int, step: SetupStep) = LinearLayout(context).apply {
        gravity = Gravity.CENTER_VERTICAL
        minimumHeight = context.dp(48)
        val gap = space("s")
        setPadding(0, gap, 0, gap)
        val isNext = step.state == StepState.NEXT
        val mark: View = if (step.state == StepState.DONE) ImageView(context).apply {
            setImageDrawable(context.outlineIcon(R.drawable.ic_outline_check, ScreenTheme.successText))
        } else context.textLabel("$number", color = if (isNext) ScreenTheme.text else ScreenTheme.muted, bold = isNext).apply {
            gravity = Gravity.CENTER
            setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13f)  // it stays in its circle
            background = ScreenTheme.box(context, ScreenTheme.page, if (isNext) ScreenTheme.primary else ScreenTheme.border)
                .apply { cornerRadius = context.dp(MARK_DP) / 2f }
        }
        addView(mark, LinearLayout.LayoutParams(context.dp(MARK_DP), context.dp(MARK_DP)))
        addView(column().apply {
            addView(context.textLabel(step.title, color = if (step.state == StepState.LATER) ScreenTheme.muted else ScreenTheme.text, bold = isNext))
            addView(context.textLabel(step.note, "caption", ScreenTheme.muted))
        }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = space("m") })
        isScreenReaderFocusable = true
        contentDescription = "Bước $number: ${step.title}. ${step.note}" + if (step.state == StepState.DONE) ". Đã xong" else ""
    }

    private fun showLive(running: Boolean) {
        if (running == liveShown) return
        liveShown = running
        live.text = if (running) "Dừng Live" else "Bật Live"
        val color = if (running) ScreenTheme.successText else ScreenTheme.primary
        live.background = RippleDrawable(ColorStateList.valueOf(ScreenTheme.glow),
            ScreenTheme.box(context, ScreenTheme.elevated, if (running) color else ScreenTheme.border), null)
        live.setTextColor(if (running) color else ScreenTheme.text)
        live.setCompoundDrawablesWithIntrinsicBounds(
            context.outlineIcon(if (running) R.drawable.ic_outline_stop else R.drawable.ic_outline_live, color), null, null, null)
    }

    /** Right under the main actions; while there are none, among the quick settings. */
    private fun placeScope(working: Boolean) {
        val place = if (working) work else quick
        if (scope.parent === place) return
        (scope.parent as? ViewGroup)?.removeView(scope)
        val at = if (working) place.childCount else place.indexOfChild(source) + 1
        place.addView(scope, at, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = space("m") })
    }

    private fun showRecent(state: HomeState) {
        recentTitle.text = state.recentTitle
        recentNote.text = state.recentNote.orEmpty()
        recentNote.visibility = shownIf(state.recentNote != null)
        guide.visibility = shownIf(state.showGuide)
        for (i in 0 until maxOf(state.sentences.size, recent.childCount)) {
            val entry = state.sentences.getOrNull(i)
            val row = recent.getChildAt(i) as SentenceRow?
            if (entry == null) row?.visibility = GONE
            else if (row == null) recent.addView(context.sentenceRow(entry, actions::openEntry))
            else {
                row.show(entry)
                row.visibility = VISIBLE
            }
        }
    }

    private fun space(name: String) = context.space(name)
    private fun shownIf(yes: Boolean) = if (yes) VISIBLE else GONE
    private fun column() = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
    private fun heading(text: String) = context.textLabel(text, "section", bold = true).apply { isAccessibilityHeading = true }

    private fun LinearLayout.add(view: View, gapPx: Int) =
        addView(view, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = gapPx })
}
