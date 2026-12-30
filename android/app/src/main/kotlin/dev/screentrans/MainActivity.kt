package dev.screentrans

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.app.Dialog
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.media.projection.MediaProjectionManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.provider.Settings
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.Window
import android.view.WindowInsets
import android.view.inputmethod.InputMethodManager
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.Toast
import android.window.OnBackInvokedCallback
import android.window.OnBackInvokedDispatcher
import dev.screentrans.core.LatestOnly
import dev.screentrans.core.Step
import dev.screentrans.core.history.HistoryEntry
import dev.screentrans.core.nextStep
import dev.screentrans.core.profile.ProfileLogic
import dev.screentrans.core.ui.HistoryState
import dev.screentrans.core.ui.HomeState
import dev.screentrans.core.ui.PageStack
import dev.screentrans.core.ui.Tokens
import dev.screentrans.core.ui.historyGame
import dev.screentrans.core.ui.sameSentence
import dev.screentrans.profile.GameDetector
import dev.screentrans.ui.BottomNav
import dev.screentrans.ui.GroupList
import dev.screentrans.ui.HistoryEditView
import dev.screentrans.ui.HistoryView
import dev.screentrans.ui.HomeView
import dev.screentrans.ui.KeepsTyped
import dev.screentrans.ui.Prefs
import dev.screentrans.ui.ScreenTheme
import dev.screentrans.ui.ShowsSettings
import dev.screentrans.ui.TypedPage
import dev.screentrans.ui.UpdateDialog
import dev.screentrans.ui.UpdatePanel
import dev.screentrans.ui.bottomNav
import dev.screentrans.ui.button
import dev.screentrans.ui.dp
import dev.screentrans.ui.space
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.merge
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class MainActivity : Activity() {
    private lateinit var content: FrameLayout
    private lateinit var nav: BottomNav
    private lateinit var home: HomeView
    private val stack = PageStack()
    private lateinit var tabView: View                      // the page of stack.tab
    private val children = HashMap<String, View>()          // the pages of stack.pages, by name
    private var unregisterBack: (() -> Unit)? = null
    private var leaveDialog: Dialog? = null
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val prefs by lazy { Prefs(this) }
    private val detector by lazy { GameDetector(this) }
    private var homeState = HomeState()
    /** One at a time, the newest last: what the page shows comes from files and is read off the main thread. */
    private val loads = LatestOnly<Unit>(scope, 0, SystemClock::uptimeMillis) { load() }
    private var watching: Job? = null  // only while the app's screen is shown
    private var watchingUpdate: Job? = null
    private var actionAfterBackground: Pair<DashboardAction, String>? = null  // with the game the page showed
    private var updateDialog: Dialog? = null

    private val screens by lazy {
        SettingsScreens(this, scope, object : SettingsHost {
            override fun present(panel: View, focusable: Boolean, page: String) = openPage(page, panel)

            override fun dismiss() {
                if (stack.page != null) goBack()
            }

            override fun close() = leave(listOf(frontPage()), ::goBack)

            override fun gameId(): String = homeGame()

            override val floating = false

            override fun changed(change: SettingsChange) {
                CaptureService.settingsChanged(change)
                this@MainActivity.refresh()
            }

            override fun refresh() = this@MainActivity.refresh()
        })
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        content = FrameLayout(this).apply {
            val pad = space("l")
            setPadding(pad, pad, pad, pad)
        }
        nav = bottomNav(Tokens.NAV) { tab -> if (tab != stack.tab || stack.page != null) leave(children.values + tabView) { selectTab(tab) } }
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(ScreenTheme.page)
            addView(content, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
            addView(nav, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            setOnApplyWindowInsetsListener { v, insets ->
                if (Build.VERSION.SDK_INT >= 30) {
                    val bars = insets.getInsets(WindowInsets.Type.systemBars() or
                        WindowInsets.Type.displayCutout() or WindowInsets.Type.ime())
                    v.setPadding(bars.left, bars.top, bars.right, bars.bottom)
                }
                insets
            }
        }
        home = buildHome()
        setContentView(root)
        // The bar makes room for the keyboard. Asked at the window's top view: before Android 15 the insets that reach
        // our own views no longer say anything about the keyboard.
        window.decorView.setOnApplyWindowInsetsListener { v, insets ->
            nav.visibility = if (keyboardOpen(insets)) View.GONE else View.VISIBLE
            v.onApplyWindowInsets(insets)
        }
        root.requestApplyInsets()
        val shown = savedInstanceState?.getStringArrayList(PAGES).orEmpty()
        val typedBefore = lastNonConfigurationInstance as? Map<*, *>  // null after a restart: it was only in memory
        fun typeAgain(name: String, page: View?) = typedBefore?.get(name)?.let { (page as? KeepsTyped)?.typeAgain(it) }
        selectTab(shown.firstOrNull() ?: PageStack.HOME)
        typeAgain(stack.tab, tabView)
        savedInstanceState?.getBundle(HISTORY)?.let { (tabView as? HistoryView)?.restore(it) }
        for (page in shown.drop(1)) {
            val typed = savedInstanceState?.getBundle(SENTENCE)
            if (page != SENTENCE) {
                screens.open(page)
                typeAgain(page, children[page])
            }
            else if (typed != null) HistoryEditView.entryOf(typed)?.let { openSentence(it, typed) }
        }
        AppBackup.runner(this).cleanUp()
        screens.prefetchModels()  // the translator list shows the published models too
        UpdateCenter.maybeCheck(this)
    }

    private fun buildHome() = HomeView(this, screens.newBadge(), screens.newPicker(), object : HomeView.Actions {
        override fun chooseGame(anchor: View) = screens.showGameChoices(anchor)
        override fun stopCapture() = CaptureService.stop(this@MainActivity)
        override fun retry() = CaptureService.retryEngine()
        override fun nextStep() = requestSource()
        override fun changeSource() = askForSource()
        override fun chooseRegion() = runOnSource(DashboardAction.REGION)
        override fun translateOnce() = runOnSource(DashboardAction.ONCE)
        override fun toggleLive() {
            if (CaptureService.liveRunning.value) CaptureService.runDashboard(DashboardAction.STOP_LIVE, shownGame())
            else runOnSource(DashboardAction.START_LIVE)
        }
        override fun setScreenScope(screen: Boolean) = screens.setScreenScope(screen)
        override fun openEntry(entry: HistoryEntry) {
            selectTab("history")
            (tabView as? HistoryView)?.turnTo(entry.game)
            openSentence(entry)
        }
        override fun chooseOcr(anchor: View, mode: String) = screens.showOcrChoices(anchor, mode, shownGame())
        override fun setReadable(readable: Boolean) = screens.setReadable(shownGame(), readable)
        override fun stepTextScale(up: Boolean) = screens.stepTextScale(up)
    })

    private fun buildHistory() = HistoryView(this, object : HistoryView.Actions {
        override fun changed() = refresh()
        override fun open(entry: HistoryEntry) = openSentence(entry)
        override fun goHome() = selectTab(PageStack.HOME)
    })

    /** [before]: what was typed there before the screen was made again. */
    private fun openSentence(entry: HistoryEntry, before: Bundle? = null) {
        val view = HistoryEditView(this, entry, before) { page, text, terms ->
            scope.launch {
                val result = screens.saveCorrection(entry.game, page.entry, text, terms)  // its own game, whichever is current
                page.saved(result, text, terms)
                refresh()
            }
        }
        openPage(SENTENCE, view)
        scope.launch {
            val (common, known) = screens.termHints(entry.game)
            view.show(withContext(Dispatchers.IO) { screens.name(entry.game) }, common, known)
        }
    }

    /** The page of a tab, made anew each time the tab is chosen: what it shows may have changed meanwhile. */
    private fun tabPage(tab: String): View = when (tab) {
        "history" -> buildHistory()
        "terms" -> screens.termsPage(onReadAgain = {
            val typed = (tabView as? KeepsTyped)?.typed()
            selectTab(tab)
            typed?.let { (tabView as? KeepsTyped)?.typeAgain(it) }
        })
        "settings" -> screens.groupList()
        else -> home
    }

    private fun selectTab(tab: String) {
        stack.select(tab)
        tabView = tabPage(stack.tab)
        renderPage()
        refresh()
    }

    private fun openPage(name: String, panel: View) {
        stack.push(name)
        children[name] = panel
        renderPage()
        refresh()
    }

    /** What the Back button does while stack.canGoBack. */
    private fun goBack() {
        val tab = stack.tab
        stack.back()
        if (stack.tab != tab) return selectTab(stack.tab)
        renderPage()
        refresh()
    }

    /** Do [go], which drops [pages]; first ask when one of them holds text that is not saved. */
    private fun leave(pages: List<View>, go: () -> Unit) {
        if (pages.none { it is TypedPage && it.unsaved() }) return go()
        leaveDialog?.dismiss()
        leaveDialog = AlertDialog.Builder(this)
            .setTitle("Có thay đổi chưa lưu")
            .setMessage("Rời trang này thì thay đổi sẽ mất.")
            .setPositiveButton("Ở lại", null)
            .setNegativeButton("Bỏ thay đổi") { _, _ -> go() }
            .show()
    }

    private fun frontPage(): View = stack.page?.let { children[it] } ?: tabView

    private fun hideEditor() {
        val focused = currentFocus ?: return
        getSystemService(InputMethodManager::class.java).hideSoftInputFromWindow(focused.windowToken, 0)
        focused.clearFocus()
    }

    private fun renderPage() {
        hideEditor()
        children.keys.retainAll(stack.pages.toSet())
        nav.show(stack.tab)
        content.removeAllViews()
        val panel = frontPage()
        if (stack.page == null) {
            content.addView(panel, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        } else {
            (panel.parent as? LinearLayout)?.removeView(panel)  // the wrapper it was shown in before
            content.addView(LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                addView(button("Quay lại", R.drawable.ic_outline_arrow_back) { leave(listOf(frontPage()), ::goBack) }, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
                addView(panel, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f).apply { topMargin = dp(10) })
            }, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        }
        listenForBack()
    }

    /** Android 13+: Back is ours only while there is somewhere to go back to. */
    private fun listenForBack() {
        if (Build.VERSION.SDK_INT < 33) return
        if (!stack.canGoBack) {
            unregisterBack?.invoke()
            unregisterBack = null
        } else if (unregisterBack == null) {
            val dispatcher = onBackInvokedDispatcher
            val callback = OnBackInvokedCallback { leave(listOf(frontPage()), ::goBack) }
            dispatcher.registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT, callback)
            unregisterBack = { dispatcher.unregisterOnBackInvokedCallback(callback) }
        }
    }

    private fun keyboardOpen(insets: WindowInsets): Boolean {
        if (Build.VERSION.SDK_INT >= 30) return insets.getInsets(WindowInsets.Type.ime()).bottom > 0
        @Suppress("DEPRECATION")  // the stable inset is the navigation bar alone
        return insets.systemWindowInsetBottom > insets.stableInsetBottom
    }

    // Before Android 13. From then on the system calls the callback of listenForBack instead, as the manifest's
    // enableOnBackInvokedCallback asks; without callback handling this still does the same.
    @android.annotation.SuppressLint("GestureBackNavigation")
    @Deprecated("Android 13 and later use OnBackInvokedCallback.")
    override fun onBackPressed() {
        @Suppress("DEPRECATION")
        if (stack.canGoBack) leave(listOf(frontPage()), ::goBack) else super.onBackPressed()
    }

    /** For the Activity that takes the place of this one when the screen is turned; see [KeepsTyped]. */
    override fun onRetainNonConfigurationInstance(): Any = (children + (stack.tab to tabView))
        .mapNotNull { (name, page) -> (page as? KeepsTyped)?.typed()?.let { name to it } }.toMap()

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putStringArrayList(PAGES, ArrayList(listOf(stack.tab) + stack.pages))
        (tabView as? HistoryView)?.let { outState.putBundle(HISTORY, it.state()) }
        (children[SENTENCE] as? HistoryEditView)?.let { outState.putBundle(SENTENCE, it.state()) }
        super.onSaveInstanceState(outState)
    }

    override fun onResume() {
        super.onResume()
        refresh()
        maybeAskUpdate()
    }

    override fun onRestart() {
        super.onRestart()
        // the user comes back from a game, maybe another one, where terms can be added too
        if (stack.tab == "terms" && stack.page == null && (tabView as? TypedPage)?.unsaved() == false) selectTab(stack.tab)
    }

    override fun onStart() {
        super.onStart()
        OwnScreen.started()
        watching = scope.launch {
            merge(CaptureService.running, CaptureService.liveRunning, CaptureService.inUse, CaptureService.engineState,
                CaptureService.lastCapture, AppBackup.runner(this@MainActivity).state).collect { refresh() }
        }
        watchingUpdate = scope.launch {
            UpdateCenter.changes.collect {
                if (frontPage() is GroupList) refresh()
                maybeAskUpdate()
            }
        }
    }

    override fun onStop() {
        super.onStop()
        OwnScreen.stopped()
        watching?.cancel()
        watching = null
        watchingUpdate?.cancel()
        home.preview.show(null)  // nobody would tell it that the capture ended; onStart shows the picture again
        actionAfterBackground?.let { (action, game) -> CaptureService.runDashboard(action, game) }
        actionAfterBackground = null
        AppHistory.flushSoon()
    }

    override fun onDestroy() {
        unregisterBack?.invoke()
        leaveDialog?.dismiss()
        if (updateDialog != null) UpdateCenter.flow.asked(answered = false)
        updateDialog?.dismiss()
        scope.cancel()
        super.onDestroy()
    }

    private fun runOnSource(action: DashboardAction) {
        if (step() != Step.RUNNING) return
        // Let the target app come to the front before using its frame or showing the region selector.
        actionAfterBackground = action to shownGame()
        if (!moveTaskToBack(true)) {
            actionAfterBackground = null
            Toast.makeText(this, "Mở ứng dụng cần dịch và dùng nút nổi ScreenTrans.", Toast.LENGTH_SHORT).show()
        }
    }

    private fun maybeAskUpdate() {
        val info = UpdateCenter.flow.toAsk(prefs.deferredReleaseVersion) ?: return
        if (isFinishing || isDestroyed || updateDialog?.isShowing == true) return
        UpdateCenter.flow.asked()
        if (frontPage() is UpdatePanel) return  // it says so itself
        updateDialog = Dialog(this).apply {
            requestWindowFeature(Window.FEATURE_NO_TITLE)
            setContentView(UpdateDialog(this@MainActivity, info.version,
                onConfirm = { dismiss(); screens.confirmUpdate() },
                onDefer = { prefs.deferredReleaseVersion = info.version; dismiss() },
                notes = info.notes,
            ))
            window?.setBackgroundDrawable(ColorDrawable(Color.TRANSPARENT))
            setCanceledOnTouchOutside(false)
            setOnDismissListener { updateDialog = null }
            show()
            window?.setLayout((resources.displayMetrics.widthPixels * 0.9f).toInt(), WRAP_CONTENT)
        }
    }

    private fun notificationsAllowed() = Build.VERSION.SDK_INT < 33 ||
        checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    private fun step() = nextStep(
        Settings.canDrawOverlays(this),
        notificationsAllowed(),
        CaptureService.running.value,
        notificationsAsked = prefs.getBoolean("notifications_asked", false),
    )

    /** Show what is known at once, and read the rest again. Nothing while the app's screen is not shown. */
    private fun refresh() {
        if (watching == null) return
        homeState = homeState.copy(step = step(), notificationsOk = notificationsAllowed(), running = CaptureService.running.value,
            live = CaptureService.liveRunning.value, engine = CaptureService.engineState.value)
        showPicture()
        if (frontPage() === home) home.render(homeState)
        (frontPage() as? HistoryEditView)?.restoring(screens.restoring)
        loads.offer(Unit)
    }

    /** Also behind another page: the frame of a capture that ended does not stay in memory. */
    private fun showPicture() = home.preview.show(CaptureService.lastCapture.value?.takeIf { it.game == homeState.gameId })

    /** The game this page and its settings are about. */
    private fun homeGame(): String = ProfileLogic.homeGame(CaptureService.liveGameId(), prefs.manualGame,
        front = if (CaptureService.running.value) detector.current() else null, prefs.lastGame, detector.hasAccess())

    /** The game in the page's title and badge: what the user sees when tapping a button. */
    private fun shownGame(): String = homeState.gameId.ifEmpty(::homeGame)

    private suspend fun load() {
        val page = frontPage()
        if (watching == null) return
        if (page is HistoryView) return loadHistory(page)
        if (page is HistoryEditView) return loadSentence(page)
        if (page !== home && page !is ShowsSettings) return
        withContext(AppHistory.dispatcher) {}  // what was translated last is in the history, and its game is known
        val (id, view) = withContext(Dispatchers.IO) { homeGame().let { it to screens.read(it, summary = page is GroupList) } }
        var next = homeState.copy(game = view.values.game, gameId = id, screenScope = view.values.screenScope,
            needsRegion = view.needsRegion, readable = view.values.readable, dim = view.values.dim,
            textScale = view.values.textScale, ocr = view.ocr)
        if (page === home) {
            // while nothing is captured: the last time, whatever game is chosen now
            val running = CaptureService.running.value
            val (from, recent) = withContext(AppHistory.dispatcher) {
                val history = AppHistory.store(applicationContext)
                val from = if (running) id else history.games().firstOrNull { !detector.neverGame(it) }
                from to from?.let { history.entries(it).take(HomeState.RECENT) }.orEmpty()
            }
            val recentGame = if (from == null) "" else withContext(Dispatchers.IO) { screens.name(from) }
            next = next.copy(recent = recent, recentFor = from.takeIf { running }, recentGame = recentGame)
        }
        if (watching == null || frontPage() !== page) return
        // title and badge change together; what the flows said meanwhile stays
        homeState = next.copy(step = homeState.step, notificationsOk = homeState.notificationsOk, running = homeState.running,
            live = homeState.live, engine = homeState.engine)
        screens.renderTranslator(view.translator)
        if (page is ShowsSettings) return page.show(view)
        showPicture()
        home.render(homeState)
    }

    /** What the history page shows; the names of games it knows already are not read again for every typed letter. */
    private suspend fun loadHistory(page: HistoryView) {
        val (asked, query, known) = Triple(page.game, page.query, page.games.toMap())
        val home = asked.ifEmpty { withContext(Dispatchers.IO) { homeGame() } }
        val (game, games, texts) = withContext(AppHistory.dispatcher) {
            val history = AppHistory.store(applicationContext)
            val games = history.games()
            val game = asked.ifEmpty { historyGame(home, games.filterNot(detector::neverGame)) }
            Triple(game, if (game in games) games else listOf(game) + games, history.entries(game).size to history.entries(game, query))
        }
        val names = withContext(Dispatchers.IO) { games.map { it to (known[it] ?: screens.name(it)) } }
        if (page.game == asked) page.render(HistoryState(game, names, texts.first, texts.second))  // else it is being read again
    }

    private suspend fun loadSentence(page: HistoryEditView) {
        val now = withContext(AppHistory.dispatcher) {
            AppHistory.store(applicationContext).entries(page.entry.game).firstOrNull { sameSentence(it, page.entry) }
        }
        page.follow(now)
    }

    private fun requestSource() {
        when (step()) {
            Step.OVERLAY -> startActivity(
                Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName"))
            )
            Step.NOTIFICATIONS -> if (Build.VERSION.SDK_INT >= 33) {
                prefs.edit().putBoolean("notifications_asked", true).apply()
                requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), REQ_NOTIFY)
            }
            Step.CAPTURE -> askForSource()
            Step.RUNNING -> Unit
        }
    }

    /** Android's own question. While a source is captured its answer takes the place of that one; "no" changes nothing. */
    private fun askForSource() {
        val manager = getSystemService(MediaProjectionManager::class.java)
        @Suppress("DEPRECATION")
        startActivityForResult(manager.createScreenCaptureIntent(), REQ_CAPTURE)
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        refresh()
    }

    @Deprecated("Permission and document results still use Activity callbacks.")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        @Suppress("DEPRECATION")
        super.onActivityResult(requestCode, resultCode, data)
        if (screens.onActivityResult(requestCode, resultCode, data)) return
        if (requestCode == REQ_CAPTURE && resultCode == RESULT_OK && data != null) {
            CaptureService.start(this, resultCode, data)
            moveTaskToBack(true)
        }
        refresh()
    }

    private companion object {
        const val REQ_NOTIFY = 1
        const val REQ_CAPTURE = 2
        const val SENTENCE = "sentence"   // the child page of the history, and its state
        const val HISTORY = "history_page"
        const val PAGES = "screen_pages"  // the tab, then the child pages
    }
}
