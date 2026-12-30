package dev.screentrans

import android.content.Context
import android.graphics.Bitmap
import android.content.ContentValues
import android.graphics.Color
import android.provider.MediaStore
import android.os.Build
import android.media.projection.MediaProjection
import android.os.SystemClock
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowManager
import dev.screentrans.capture.ScreenCapturer
import dev.screentrans.core.EngineControl
import dev.screentrans.core.EngineEvent
import dev.screentrans.core.EngineJob
import dev.screentrans.core.EngineState
import dev.screentrans.core.CaptureProbe
import dev.screentrans.core.Frames
import dev.screentrans.core.LatestOnly
import dev.screentrans.core.Layout
import dev.screentrans.core.OTHER_GAME
import dev.screentrans.core.RelRect
import dev.screentrans.core.SUPERSEDED
import dev.screentrans.core.TRANSLATOR_CHANGED
import dev.screentrans.core.TranslationEngine
import dev.screentrans.engine.AppEngine
import dev.screentrans.core.history.Fix
import dev.screentrans.core.history.HistoryEntry
import dev.screentrans.core.history.HistoryRecorder
import dev.screentrans.core.history.OneShot
import dev.screentrans.core.history.Saved
import dev.screentrans.core.history.correctable
import dev.screentrans.core.live.LiveParams
import dev.screentrans.core.model.EngineGame
import dev.screentrans.core.model.EngineGames
import dev.screentrans.core.model.TranslatorFailure
import dev.screentrans.core.profile.Profile
import dev.screentrans.core.profile.ProfileLogic
import dev.screentrans.live.LiveController
import dev.screentrans.profile.GameDetector
import dev.screentrans.profile.ProfileRepo
import dev.screentrans.core.ui.GameChoice
import dev.screentrans.core.ui.PanelAction
import dev.screentrans.core.ui.PanelEffect
import dev.screentrans.core.ui.PanelState
import dev.screentrans.core.ui.TranslateMode
import dev.screentrans.ui.ControlPanel
import dev.screentrans.ui.PanelTile
import dev.screentrans.ui.CorrectView
import dev.screentrans.ui.Bubble
import dev.screentrans.ui.FullScreenLayer
import dev.screentrans.ui.MenuPanel
import dev.screentrans.ui.Overlays
import dev.screentrans.ui.Prefs
import dev.screentrans.ui.RESTORING
import dev.screentrans.ui.RegionEditView
import dev.screentrans.ui.ResultCard
import dev.screentrans.ui.dp
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import screentrans.text.Kind
import screentrans.text.Segment
import screentrans.text.replaceTranslation
import java.util.concurrent.Executors

/**
 * Everything the service shows: bubble -> menu -> capture (overlays hidden) -> engine -> results.
 * Lives on the main thread; OCR + translation run on the engine's single thread.
 */
private const val KEEP_CAPTURE_MS = 2_000L
private const val FRONT_MS = 500L  // between two looks at which app is in front
private const val PANEL_W_DP = 248
private const val BLOCKED = "Game này chặn chụp màn hình (FLAG_SECURE), không dịch được."

class Controller(
    private val context: Context,
    projection: MediaProjection,
    private val onLiveChanged: (Boolean) -> Unit,
) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val engineThread = Executors.newSingleThreadExecutor { r -> Thread(r, "screentrans-engine") }
    private val capturer = ScreenCapturer(projection, context)
    private val overlays = Overlays(context)
    private val prefs = Prefs(context)
    // Live OCR on its own thread: a slow (remote) translation never stops Live from reading the screen
    private val ocrThread = Executors.newSingleThreadExecutor { r -> Thread(r, "screentrans-live-ocr") }
    private val engine = TranslationEngine({ AppEngine.bundle(context) }, scope, engineThread.asCoroutineDispatcher(),
        ocrDispatcher = ocrThread.asCoroutineDispatcher(), holdSending = { CaptureService.sendingHeld })

    private val bubble = Bubble(context, onTap = ::showMenu, onMoved = { x, y -> prefs.bubbleX = x; prefs.bubbleY = y })
    private var menu: View? = null
    private var menuPlace: ((View) -> WindowManager.LayoutParams)? = null  // null: the bubble's panel, which stays at the bubble
    private val cards = mutableListOf<ResultCard>()
    private var layer: FullScreenLayer? = null
    private var selector: View? = null
    private var nextId = 1
    private var regionJob = -1
    private var regionsPx: List<IntArray> = emptyList()
    private var fullJob = -1
    private val maybeBlocked = HashSet<Int>()  // jobs whose frame looked black (FLAG_SECURE?)
    private val repo = ProfileRepo(context)
    private val detector = GameDetector(context)
    private val told = EngineGames()             // the game and translator the engine has; CaptureService.inUse is about them
    private var translatorSet = -1               // the job that gave the engine its translator: older reports say nothing
    @Volatile private var liveGame: String? = null
    private val subtitles = dev.screentrans.core.subtitles.SubtitleStore(java.io.File(context.filesDir, "subtitles"))
    private var lastSegments: List<Segment> = emptyList()  // last one-shot result, for "Sửa"
    private var lastSegmentsGame: String? = null           // the game it belongs to
    private var layerGame: String? = null                  // the same for the full-screen layer
    private val history = HistoryRecorder<Bitmap>({ AppHistory.post(it) }, { AppHistory.store(context) },
        translated = { rememberGame(it) },
        ownScreen = { OwnScreen.open })
    /** Full-size frames offered here are shrunk off the main thread; Live offers one after every read. */
    private val captures = LatestOnly<LastCapture>(scope, KEEP_CAPTURE_MS, SystemClock::uptimeMillis) { full ->
        withContext(Dispatchers.Default) { full.shrunk() }?.let { CaptureService.keepCapture(it) }
    }
    private var correctView: View? = null
    // Live notices are toasts: a result card would pause Live until it is closed.
    private val live = LiveController(context, scope, capturer, engine, overlays, newId = { nextId++ },
        notify = { msg -> android.widget.Toast.makeText(context, msg, android.widget.Toast.LENGTH_LONG).show() },
        hideOthers = { hidden -> bubble.visibility = if (hidden) View.INVISIBLE else View.VISIBLE },
    )
    private var restartLiveOnClose = false  // settings changed while Live runs: redraw with them

    fun start() {
        repo.migrateOnce(prefs)
        scope.launch { engine.events.collect(::onEvent) }  // collect before the first submit (no replay)
        scope.launch { CaptureService.inUse.collect { screens.renderTranslator() } }
        scope.launch { engine.state.collect { CaptureService.reportEngine(it) } }
        engine.start()
        val p = overlays.params(context.dp(Bubble.TAB_W_DP), context.dp(Bubble.TAB_H_DP)).apply {
            x = prefs.bubbleX; y = prefs.bubbleY
        }
        bubble.snap(p, capturer.width, capturer.height)  // tucked into the nearest screen edge
        bubble.params = p
        overlays.add(bubble, p)
    }

    fun onRotated() {
        if (!capturer.resize()) return  // night mode / font scale: same screen, keep Live and its translations
        // sized for the old orientation it would hide its buttons and block the game; what is typed there stays
        val place = menuPlace
        if (place == null) closeMenu() else menu?.let { overlays.update(it, place(it)) }
        correctView?.let { overlays.update(it, correctParams()) }  // what is typed there stays
        keepBubbleOnScreen()
        if (live.running) startLive()  // region pixels changed with the screen size
    }

    /** A position saved in portrait can be off a landscape screen: pull the bubble back inside. */
    private fun keepBubbleOnScreen() {
        val p = bubble.params ?: return
        val x = p.x
        val y = p.y
        bubble.snap(p, capturer.width, capturer.height)
        if (x != p.x || y != p.y) {
            if (bubble.isAttachedToWindow) overlays.update(bubble, p)
            bubble.invalidate()
        }
    }

    /** The phone is short of memory. */
    fun freeMemory() = engine.freeMemory()

    fun stop() {
        live.stop()
        (listOf(menu, layer, selector, correctView, bubble) + cards).forEach { overlays.remove(it) }
        cards.clear()
        engine.close()  // queued on the engine thread: ONNX sessions + ML Kit
        scope.cancel()
        capturer.release()
        engineThread.shutdown()
        ocrThread.shutdown()
    }

    // ---- menu -----------------------------------------------------------------------------------
    private fun panelState() = PanelState(TranslateMode.parse(prefs.translateMode), profile().scope == "screen", live.running)

    /** The bubble's panel: mode and scope toggles, "Chọn vùng…", one main button, "Thêm ▾" for the rest. */
    private fun showMenu() {
        closeMenu()
        lateinit var panel: ControlPanel
        panel = ControlPanel(
            context, panelState(),
            onMode = { mode ->
                if (panelState().onModeChanged(mode) == PanelEffect.STOP_LIVE) stopLive()
                prefs.translateMode = mode.key
                panel.render(panelState())
            },
            onScope = { screen ->
                val effect = panelState().onScopeChanged(screen)
                repo.change(gameId()) { it.copy(scope = if (screen) "screen" else "region") }
                if (effect == PanelEffect.RESTART_LIVE) { closeMenu(); startLive() } else panel.render(panelState())
            },
            onChooseRegion = { closeMenu(); chooseRegion(gameId(), null) },
            onPrimary = { action ->
                closeMenu()
                when (action) {
                    PanelAction.TRANSLATE_REGION -> translateRegion()
                    PanelAction.TRANSLATE_SCREEN -> translateFullScreen()
                    PanelAction.START_LIVE -> startLive()
                    PanelAction.STOP_LIVE -> stopLive()
                }
            },
            extras = listOf(
                PanelTile(R.drawable.ic_outline_edit_note, "Sửa bản dịch", ::editLast),
                PanelTile(R.drawable.ic_outline_settings, "Cài đặt", ::showSettings),
                PanelTile(R.drawable.ic_outline_power, "Tắt", ::quit),
            ),
            badge = screens.translatorBadge(),
            picker = screens.translatorPicker(),
            onClose = ::closeMenu,
        )
        val bp = bubble.params ?: return
        val tabW = context.dp(Bubble.TAB_W_DP)
        // a fixed width: the translator's texts wrap or are cut in it; a low screen scrolls the panel
        val w = minOf(context.dp(PANEL_W_DP), (capturer.width * 0.9f).toInt())
        panel.measure(View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY), View.MeasureSpec.UNSPECIFIED)
        val h = minOf(panel.measuredHeight, (capturer.height * 0.95f).toInt())
        val lp = overlays.params(w, h).apply {
            x = (if (bp.x < capturer.width / 2) bp.x + tabW + context.dp(6) else bp.x - w - context.dp(6))
                .coerceIn(0, maxOf(0, capturer.width - w))
            y = (bp.y + context.dp(Bubble.TAB_H_DP) / 2 - h / 2).coerceIn(0, maxOf(0, capturer.height - h))
        }
        overlays.add(panel, lp)
        menu = panel
        syncLivePause()
    }

    /** The ⚙ settings screens (the same on the app's start screen), shown as overlays here. */
    private val screens: SettingsScreens = SettingsScreens(context, scope, object : SettingsHost {
        override fun present(panel: View, focusable: Boolean, page: String) {
            closeMenu()
            showPage(panel) {
                val w = (capturer.width * 0.9f).toInt()
                val h = (capturer.height * 0.85f).toInt()
                overlays.params(w, h, focusable = focusable).apply {
                    x = (capturer.width - w) / 2; y = (capturer.height - h) / 4
                }
            }
        }

        override fun dismiss() = closeMenu()

        override fun close() {
            screens.dropTyped()
            closeMenu()
        }

        override val floating = true

        override fun gameId(): String = this@Controller.gameId()

        override fun changed(change: SettingsChange) = onSettingsChanged(change)
    })

    /** A setting changed in ⚙ here or on the app's start screen (CaptureService passes it on). */
    fun onSettingsChanged(change: SettingsChange) {
        when (change) {
            SettingsChange.STYLE -> if (menu != null) restartLiveOnClose = true else if (live.running) startLive()
            SettingsChange.SCOPE -> if (live.running) startLive()
            SettingsChange.SUBTITLES -> {  // imported / downloaded / removed: the engine and Live use them at once
                told.forget()
                useGame(profile(gameId()))
                liveGame?.takeIf { live.running }?.let { live.setSubtitles(subtitles.index(it)) }
            }
            SettingsChange.GAME -> {
                told.forget()  // send the game (glossary, engine) to the engine again
                useGame(profile(gameId()))
            }
            SettingsChange.OCR -> {
                engine.reload()  // switch OCR engine requires a new bundle
                told.forget()
                useGame(profile(gameId()))
            }
        }
    }

    /** Main thread, at once: see CaptureService.stopSending. The new settings follow with onSettingsChanged. */
    internal fun stopSending(game: String?) {
        engine.stopSending(game)
        if (game == null || game == told.gameId) {
            translatorSet = -1
            told.forget()
        }
    }

    internal fun liveGameId(): String? = liveGame?.takeIf { live.running }

    /** A button of the home page, for the [game] it shows. */
    internal fun runDashboard(action: DashboardAction, game: String) {
        closeMenu()
        when (action) {
            DashboardAction.REGION -> chooseRegion(gameId(game), null)
            DashboardAction.ONCE -> {
                prefs.translateMode = TranslateMode.ONCE.key
                stopLive()
                val id = gameId(game)
                scope.launch {
                    if (noGameInFront()) toast("Mở game rồi bấm nút nổi ScreenTrans để dịch.")
                    else if (profile(id).scope == "screen") translateFullScreen(id) else translateRegion(id)
                }
            }
            DashboardAction.START_LIVE -> {
                prefs.translateMode = TranslateMode.LIVE.key
                startLive(gameId(game))
            }
            DashboardAction.STOP_LIVE -> stopLive()
        }
    }

    private fun toast(text: String) = android.widget.Toast.makeText(context, text, android.widget.Toast.LENGTH_LONG).show()

    /** The page just made room: the app under it may say a moment later that it is in front. */
    private suspend fun noGameInFront(): Boolean {
        repeat(2) {
            if (it > 0) delay(FRONT_MS)
            if (!withContext(Dispatchers.IO) { detector.noGameInFront() }) return false
        }
        return true
    }

    private var watchingFront: kotlinx.coroutines.Job? = null

    /**
     * Live keeps its game wherever the user goes, so it waits while the home screen or Android's settings are in front:
     * their text is not that game's. Asked twice a second, apart from Live's frames.
     */
    private fun watchFront() {
        watchingFront?.cancel()
        if (!detector.hasAccess()) return
        watchingFront = scope.launch {
            var asked = 0
            while (live.running) {
                val away = withContext(Dispatchers.IO) { detector.noGameInFront() }
                live.setAway(away)
                if (away && ++asked == 2) toast("Live chờ tới khi bạn mở game.") else if (!away) asked = 2
                delay(FRONT_MS)
            }
        }
    }

    /** Settings: style, text size, long translations, and the tools. */
    private fun showSettings() {
        closeMenu()
        val panel = screens.settingsPanel(listOf(
            PanelTile(R.drawable.ic_outline_block, "Vùng bỏ qua", ::chooseIgnore),
            PanelTile(R.drawable.ic_outline_game, "Game: ${repo.label(gameId())}", ::showGameMenu),
            PanelTile(R.drawable.ic_outline_camera, "Kiểm tra chụp", ::probeCapture),
            PanelTile(R.drawable.ic_outline_notes, "Nhật ký Live", ::saveLiveLog),
        ), onClose = ::closeMenu)
        // a fixed width: measured "unspecified" the rows were narrow, laid out on screen they stretched past the edge
        showPage(panel) {
            val w = minOf(context.dp(460), (capturer.width * 0.9f).toInt())
            it.measure(View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY), View.MeasureSpec.UNSPECIFIED)
            // at most 90% of the screen height: the sections scroll, "Đóng" stays on screen
            val h = minOf(it.measuredHeight, (capturer.height * 0.9f).toInt())
            overlays.params(w, h).apply {
                x = ((capturer.width - w) / 2).coerceAtLeast(0)
                y = ((capturer.height - h) / 2).coerceAtLeast(0)
            }
        }
    }

    /** [place]: its size and position on the screen as it is held now. */
    private fun showPage(panel: View, place: (View) -> WindowManager.LayoutParams) {
        overlays.add(panel, place(panel))
        menu = panel
        menuPlace = place
        syncLivePause()
    }

    /** "Tắt" in the floating panel: stop ScreenTrans (the bubble, Live and the capture). */
    private fun quit() {
        closeMenu()
        CaptureService.stop(context)
    }

    private fun stopLive() {
        loadingJob?.cancel()
        closeLoadingCard()
        live.stop()
        watchingFront?.cancel()
        bubble.live = false
        onLiveChanged(false)
    }

    private fun closeMenu() {
        screens.keepTyped()
        overlays.remove(menu)
        menu = null
        menuPlace = null
        syncLivePause()
        if (restartLiveOnClose) {
            restartLiveOnClose = false
            if (live.running) startLive()
        }
    }

    private fun closeResults() {
        cards.forEach { overlays.remove(it) }
        cards.clear()
        overlays.remove(layer)
        layer = null
        syncLivePause()
    }

    /** Our menu and one-shot results are not hidden from Live frames: Live waits while they are shown. */
    private fun syncLivePause() {
        live.paused = menu != null || cards.isNotEmpty() || layer != null || selector != null || correctView != null
    }

    // ---- region ---------------------------------------------------------------------------------
    /** Edit the saved regions of [game]; [after] runs once regions were saved (none when cancelled / empty). */
    private fun chooseRegion(game: String, after: (() -> Unit)?) {
        closeResults()
        val wasLive = live.running
        stopLive()
        val p = profile(game)
        val view = RegionEditView(context, capturer.width, capturer.height, ProfileLogic.regionsOf(p)) { regions ->
            overlays.remove(selector)
            selector = null
            syncLivePause()
            // what was saved while the editor was open stays, above all its translator
            if (regions != null) repo.change(p.id) { now ->
                ProfileLogic.withRegions(if (regions.isNotEmpty()) now.copy(scope = "region") else now, regions)
            }
            when {
                regions != null && regions.isNotEmpty() && after != null -> after()
                wasLive -> startLive(p.id)
            }
        }
        overlays.add(view, overlays.params(MATCH_PARENT, MATCH_PARENT, focusable = true))
        selector = view
        syncLivePause()
    }

    /** Parts of the screen left out of Live's change detection (blinking arrow, animated HUD). */
    private fun chooseIgnore() {
        closeResults()
        val wasLive = live.running
        val p = profile()  // while Live runs: its game
        stopLive()
        val view = RegionEditView(context, capturer.width, capturer.height, ProfileLogic.ignoreOf(p)) { rects ->
            overlays.remove(selector)
            selector = null
            syncLivePause()
            if (rects != null) repo.change(p.id) { ProfileLogic.withIgnore(it, rects) }
            if (wasLive) startLive(p.id)
        }
        overlays.add(view, overlays.params(MATCH_PARENT, MATCH_PARENT, focusable = true))
        selector = view
        syncLivePause()
    }

    // ---- games ----------------------------------------------------------------------------------
    /** The game everything here is about, see [ProfileLogic.sessionGame]. */
    private fun gameId(asked: String? = null): String =
        ProfileLogic.sessionGame(asked, liveGameId(), prefs.manualGame, detector.current())

    private fun profile(id: String = gameId()): Profile = repo.getOrDefault(id, repo.label(id))

    /**
     * The engine translates with the game's glossary, the user's corrections for it, its translator and its OCRs. Nothing
     * here may keep the engine at the game before: what cannot be read is left out. Nothing happens while the engine has
     * what the settings say now.
     */
    private fun useGame(p: Profile) {
        val (translator, llm) = screens.engineTranslator(p)
        when (told.update(EngineGame(p.id, translator, llm)) ?: return) {
            EngineGames.Change.OTHER_GAME -> CaptureService.forgetAllUsed()  // the last game's runs say nothing about this one
            EngineGames.Change.OTHER_TRANSLATOR -> CaptureService.translatorChanged()
            EngineGames.Change.SAME_AGAIN -> CaptureService.translatorSetAgain()
        }
        fun asset(name: String) = runCatching { context.assets.open(name).bufferedReader().use { it.readText() } }.getOrNull()
        val shipped = runCatching { context.assets.list("glossary/games") }.getOrNull().orEmpty().sorted()
        val user = runCatching { repo.files.glossary(p.id).takeIf { it.isFile }?.readText() }.getOrNull()
        val json = listOfNotNull(user) + (shipped.map { "glossary/games/$it" } + "glossary/common.json").mapNotNull(::asset)
        translatorSet = nextId++
        engine.submit(EngineJob<Bitmap>(translatorSet, fullScreen = false, image = null,
            control = EngineControl.SetGame(json, p.overrides, game = p.id, provider = translator.provider, model = translator.model,
                llm = llm, ocr = listOf(Profile.ONE_SHOT, Profile.LIVE).associateWith { p.ocrFor(it) },
                subtitles = runCatching { subtitles.index(p.id) }.getOrNull())))
    }

    /** Time has passed since the job was asked for: the engine may be at another game, or the settings may be others. */
    private fun useGameOf(id: String) = useGame(profile(id))

    /** The same list as behind the game's name on the home page. */
    private fun showGameMenu() {
        val from = menu
        scope.launch {
            val choices = withContext(Dispatchers.IO) { screens.gameList() }
            if (menu === from) showGameMenu(choices)
        }
    }

    private fun showGameMenu(choices: List<GameChoice>) {
        val panel = MenuPanel(context, choices.map { it.label to { screens.chooseGame(it) } }, onClose = ::closeMenu)
        val bp = bubble.params ?: return
        val lp = overlays.params(WRAP_CONTENT, WRAP_CONTENT).apply {
            x = if (bp.x < capturer.width / 2) bp.x + context.dp(52) else (bp.x - context.dp(220)).coerceAtLeast(0)
            y = bp.y
        }
        closeMenu()
        overlays.add(panel, lp)
        menu = panel
        syncLivePause()
    }

    /** One capture, one OCR, every saved region translated in one batch, one card per region. */
    private fun translateRegion(game: String = gameId()) {
        val p = profile(game)
        val regions = ProfileLogic.regionsOf(p).filter { it.isUsable(capturer.width, capturer.height) }
        if (regions.isEmpty()) {
            chooseRegion(p.id) { translateRegion(p.id) }
            return
        }
        useGame(p)
        scope.launch {
            val cap = captureWithoutOverlays() ?: return@launch showCard(null, "Không chụp được màn hình.", true)
            val frame = cap.frame
            val px = regions.map { rel ->
                val r = rel.toPx(frame.width, frame.height)
                Frames.clampRect(frame.width, frame.height, r[0], r[1], r[2], r[3])
            }.filter { it[2] - it[0] >= RelRect.MIN_PX && it[3] - it[1] >= RelRect.MIN_PX }
            if (px.isEmpty()) return@launch chooseRegion(p.id) { translateRegion(p.id) }
            regionsPx = px
            regionJob = nextId++
            translatingCard = null
            if (cap.looksBlack) maybeBlocked.add(regionJob)
            history.sent(regionJob, oneShot(p, cap, px))
            useGameOf(p.id)
            engine.submit(EngineJob(regionJob, fullScreen = false, image = frame, regions = px, game = p.id))
            when (val s = engine.state.value) {
                is EngineState.Failed -> showCard(px.first(), s.message, true)
                is EngineState.Loading -> showLoadingStages(px.first())  // follows MODEL → OCR like Live / full screen
                EngineState.Ready -> {
                    val id = regionJob
                    delay(300)
                    if (regionJob == id && translatingCard == null) {
                        showCard(px.first(), "Đang dịch…")
                        translatingCard = cards.lastOrNull()
                    }
                }
            }
        }
    }

    private fun showRegionResults(segments: List<Segment>, game: String?) {
        fun inside(seg: Segment, r: IntArray): Boolean {
            val cx = (seg.left + seg.right) / 2
            val cy = (seg.top + seg.bottom) / 2
            return cx >= r[0] && cx < r[2] && cy >= r[1] && cy < r[3]
        }
        lastSegments = segments
        lastSegmentsGame = game
        var first = true
        for (r in regionsPx) {
            val mine = segments.filter { inside(it, r) }
            if (mine.isEmpty()) continue
            showCard(r, null, segments = mine, replace = first)
            first = false
        }
        if (first) showCard(regionsPx.firstOrNull(), null, segments = emptyList())  // no text anywhere
    }

    // ---- history --------------------------------------------------------------------------------
    private fun oneShot(p: Profile, cap: Captured, regions: List<IntArray>): OneShot<Bitmap> =
        OneShot(p.id, cap.frame, regions, cap.ownScreen)

    /** The recorded result [segments] of [job] is the home page's picture too. */
    private fun keepPicture(job: OneShot<Bitmap>, segments: List<Segment>) =
        captures.offer(LastCapture(job.game, job.frame, segments, job.regions))

    /** History thread. */
    private fun rememberGame(game: String) {
        if (game != prefs.lastGame && !detector.neverGame(game)) prefs.lastGame = game
    }

    // ---- live -----------------------------------------------------------------------------------
    private var loadingJob: kotlinx.coroutines.Job? = null

    /**
     * While the engine loads, a card names the stage (at [region], or centred); it goes away once the engine is
     * Ready (or Failed).
     */
    private fun showLoadingStages(region: IntArray? = null) {
        loadingJob?.cancel()
        closeLoadingCard()
        if (engine.state.value !is EngineState.Loading) return
        loadingJob = scope.launch {
            var shown: String? = null
            engine.state.collect { s ->
                if (s is EngineState.Loading) {
                    if (s.stage != shown) {
                        shown = s.stage
                        showCard(region, s.stage)
                        loadingCard = cards.lastOrNull()
                    }
                } else {
                    closeLoadingCard()
                    if (shown != null && s is EngineState.Failed) {
                        layer?.finish()  // a full-screen layer already shown stays empty: end it, as the immediate-Failed path does
                        showCard(region, s.message, true)
                    }
                    loadingJob?.cancel()
                }
            }
        }
    }

    private var loadingCard: ResultCard? = null
    private var translatingCard: ResultCard? = null  // "Đang dịch…" of the region job

    private fun closeLoadingCard() {
        loadingCard?.let { overlays.remove(it); cards.remove(it); syncLivePause() }
        loadingCard = null
    }

    /** Live keeps [game] until it is stopped, also when it starts again with other settings. */
    private fun startLive(game: String = gameId()) {
        closeResults()
        capturer.resize()
        val p = profile(game)
        useGame(p)
        showLoadingStages()
        liveGame = p.id
        val params = LiveParams(intervalMs = p.intervalMs, settleMs = p.settleMs,
            changeThreshold = p.changeThreshold.toFloat(), partialIntervalMs = 500)
        val ignorePx = ProfileLogic.ignoreOf(p).map { it.toPx(capturer.width, capturer.height) }
        val onSentence = history.live(p.id)
        val beforeTranslate = { useGameOf(p.id) }
        val onShown = { frame: Bitmap, segments: List<Segment>, regions: List<IntArray> ->
            captures.offer(LastCapture(p.id, frame, segments, regions))
        }
        if (p.scope == "screen") {
            live.start(listOf(intArrayOf(0, 0, capturer.width, capturer.height)), "screen", ignorePx, params, p.style,
                prefs.textScale, prefs.longText != "shrink", prefs.dim, subtitles.index(p.id), p.id, beforeTranslate, onSentence,
                onShown)
            watchFront()
            bubble.live = true
            onLiveChanged(true)
            return
        }
        val px = ProfileLogic.regionsOf(p).filter { it.isUsable(capturer.width, capturer.height) }.map { rel ->
            val r = rel.toPx(capturer.width, capturer.height)
            Frames.clampRect(capturer.width, capturer.height, r[0], r[1], r[2], r[3])
        }.filter { it[2] - it[0] >= RelRect.MIN_PX && it[3] - it[1] >= RelRect.MIN_PX }
        if (px.isEmpty()) {
            chooseRegion(p.id) { startLive(p.id) }
            return
        }
        live.start(px, "region", ignorePx, params, p.style, prefs.textScale, prefs.longText != "shrink", prefs.dim,
            subtitles.index(p.id), p.id, beforeTranslate, onSentence, onShown)
        watchFront()
        bubble.live = true
        onLiveChanged(true)
    }

    // ---- corrections ----------------------------------------------------------------------------
    private fun editLast() {
        val segments = live.shownSegments()
        if (segments.isNotEmpty()) openCorrect(segments, liveGame) else openCorrect(lastSegments, lastSegmentsGame)
    }

    /** [game]: the one the sentences belong to, and the corrections; another may be in front when the user saves. */
    private fun openCorrect(segments: List<Segment>, game: String?) {
        val sentences = correctable(segments)  // both ways in (Sửa bản dịch, the card's button) come through here
        if (sentences.isEmpty()) {
            showCard(null, "Chưa có bản dịch nào để sửa.")
            return
        }
        val id = game ?: gameId()
        scope.launch {
            val (common, known) = screens.termHints(id)
            closeResults()
            closeCorrect()
            lateinit var v: CorrectView
            v = CorrectView(context, sentences, common, known, onDone = { fixes, terms -> saveCorrections(v, fixes, terms, id) },
                onCancel = ::closeCorrect)
            overlays.add(v, correctParams())
            correctView = v
            syncLivePause()
        }
    }

    private fun closeCorrect() {
        overlays.remove(correctView)
        correctView = null
        syncLivePause()
    }

    private fun correctParams(): WindowManager.LayoutParams {
        val w = (capturer.width * 0.9f).toInt()
        val h = (capturer.height * 0.8f).toInt()
        return overlays.params(w, h, focusable = true).apply { x = (capturer.width - w) / 2; y = (capturer.height - h) / 4 }
    }

    /** [view] goes only when all of it is saved. */
    private fun saveCorrections(view: CorrectView, fixes: List<Fix>, terms: List<Pair<String, String?>>, game: String) {
        if (fixes.isEmpty() && terms.isEmpty()) return closeCorrect()
        val model = engine.activeModelId  // the engine that translated (e.g. gemini:…)
        view.saving(true)
        scope.launch {
            val saved = fixes.map {
                screens.saveCorrection(game, HistoryEntry(0.0, game, it.source, it.machine, model), it.corrected, emptyList())
            } + screens.saveCorrection(game, HistoryEntry(0.0, game, "", ""), "", terms)
            view.saving(false)
            Saved(text = saved.all { it.text }, terms = saved.all { it.terms }).failed(fixes.isNotEmpty(), terms.isNotEmpty())?.let {
                return@launch toast(if (screens.restoring) RESTORING else it)
            }
            if (correctView === view) closeCorrect()
            showCard(null, "Đã lưu ${fixes.size} câu sửa" + if (terms.isEmpty()) "." else " và ${terms.size} thuật ngữ.")
        }
    }

    /** See CaptureService.corrected. The engine and Live only take what is for the game they are at. */
    internal fun corrected(game: String, source: String, text: String, terms: List<Pair<String, String?>>) {
        if (text.isEmpty() && terms.isEmpty()) return
        val fixed = if (text.isEmpty()) emptyMap() else mapOf(source to text)
        engine.submit(EngineJob<Bitmap>(nextId++, fullScreen = false, image = null,
            control = EngineControl.Correct(fixed.toList(), terms, game)))
        if (fixed.isEmpty()) return
        if (liveGameId() == game) live.applyCorrection(source, text)
        history.edited(game, fixed)  // also a result that is still on its way
        if (lastSegmentsGame == game) lastSegments = lastSegments.map { replaceTranslation(it, fixed) }
        CaptureService.lastCapture.value?.takeIf { it.game == game }?.let { picture ->
            CaptureService.keepCapture(picture.copy(segments = picture.segments.map { replaceTranslation(it, fixed) }))
        }
    }

    // ---- capture probe (debug) ------------------------------------------------------------------
    /** Draw a magenta square, capture, and report whether our overlays appear in the captured frames. */
    private fun probeCapture() {
        scope.launch {
            closeResults()
            live.setVisible(false)
            capturer.resize()
            val size = context.dp(120)
            val x = (capturer.width - size) / 2
            val y = (capturer.height - size) / 2
            val probe = View(context).apply { setBackgroundColor(Color.MAGENTA) }
            overlays.add(probe, overlays.params(size, size, touchable = false).apply { this.x = x; this.y = y })
            val shownAt = SystemClock.uptimeMillis()
            delay(400)
            val frame = capturer.capture(newerThan = shownAt)
            val frameAge = SystemClock.uptimeMillis() - capturer.lastFrameAt
            val frameNew = capturer.lastFrameAt > shownAt
            overlays.remove(probe)
            live.setVisible(true)
            if (frame == null) return@launch showCard(null, "Không chụp được màn hình.", true)
            val inset = size / 5  // look at the middle of the square only
            val l = (x + inset).coerceIn(0, frame.width - 1)
            val t = (y + inset).coerceIn(0, frame.height - 1)
            val w = minOf(size - 2 * inset, frame.width - l)
            val h = minOf(size - 2 * inset, frame.height - t)
            val pixels = IntArray(w * h)
            frame.getPixels(pixels, 0, w, l, t, w, h)
            val verdict = CaptureProbe.verdict(pixels, Color.MAGENTA)
            val what = when (verdict) {
                CaptureProbe.Verdict.OVERLAY_HIDDEN ->
                    "KHÔNG DÍNH: ảnh chụp không thấy ô hồng của app → bản dịch có thể đè lên chữ gốc mà không cần nháy."
                CaptureProbe.Verdict.OVERLAY_CAPTURED ->
                    "CÓ DÍNH: ảnh chụp thấy ô hồng của app → phải ẩn bản dịch khi chụp (nháy nhẹ)."
                CaptureProbe.Verdict.BLACK ->
                    "ẢNH ĐEN: chỗ ô hồng trong ảnh chụp bị đen (xem số liệu và ảnh đã lưu bên dưới)."
            }
            val small = Bitmap.createScaledBitmap(frame, 160, maxOf(1, 160 * frame.height / maxOf(1, frame.width)), false)
            val all = IntArray(small.width * small.height)
            small.getPixels(all, 0, small.width, 0, 0, small.width, small.height)
            val avg = pixels.fold(LongArray(3)) { acc, c ->
                acc[0] += (c shr 16) and 0xFF; acc[1] += (c shr 8) and 0xFF; acc[2] += c and 0xFF; acc
            }.map { it / maxOf(1, pixels.size) }
            val saved = saveProbe(frame)
            showCard(null, "Kiểm tra chụp màn hình\n$what\n\nAndroid ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT}), " +
                "${Build.MANUFACTURER} ${Build.MODEL}\nẢnh ${frame.width}×${frame.height}, màn hình ${capturer.width}×${capturer.height}\n" +
                "Cả ảnh đen: ${Frames.isMostlyBlack(all)} · màu giữa ô: rgb(${avg[0]}, ${avg[1]}, ${avg[2]})\n" +
                "Khung hình mới sau khi vẽ ô: $frameNew (cũ ${frameAge} ms)\n" +
                (saved?.let { "Đã lưu ảnh chụp: Ảnh › Pictures/ScreenTrans/$it" } ?: "Không lưu được ảnh chụp"))
        }
    }

    /** Save Live's event log to Download/ScreenTrans so the user can send it when something looks wrong. */
    private fun saveLiveLog() {
        val text = live.logText()
        if (text.isEmpty()) return showCard(null, "Chưa có nhật ký: bật Live trước.")
        scope.launch {
            val name = kotlinx.coroutines.withContext(Dispatchers.IO) {
                runCatching {
                    val name = "live-log-${System.currentTimeMillis()}.txt"
                    val values = ContentValues().apply {
                        put(MediaStore.MediaColumns.DISPLAY_NAME, name)
                        put(MediaStore.MediaColumns.MIME_TYPE, "text/plain")
                        put(MediaStore.MediaColumns.RELATIVE_PATH, "Download/ScreenTrans")
                    }
                    val uri = context.contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values) ?: return@runCatching null
                    context.contentResolver.openOutputStream(uri)?.use { it.write(text.toByteArray()) } ?: return@runCatching null
                    name
                }.getOrNull()
            }
            showCard(null, if (name != null) "Đã lưu: Download/ScreenTrans/$name" else "Không lưu được nhật ký.", name == null)
        }
    }

    /** Save the probe frame to Pictures/ScreenTrans so the user can share what the app really captured. */
    private suspend fun saveProbe(frame: Bitmap): String? = kotlinx.coroutines.withContext(Dispatchers.IO) {
        runCatching {
            val name = "probe-${System.currentTimeMillis()}.png"
            val values = ContentValues().apply {
                put(MediaStore.Images.Media.DISPLAY_NAME, name)
                put(MediaStore.Images.Media.MIME_TYPE, "image/png")
                put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/ScreenTrans")
            }
            val resolver = context.contentResolver
            val uri = resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values) ?: return@runCatching null
            resolver.openOutputStream(uri)?.use { frame.compress(Bitmap.CompressFormat.PNG, 100, it) } ?: return@runCatching null
            name
        }.getOrNull()
    }

    // ---- full screen ----------------------------------------------------------------------------
    private fun translateFullScreen(game: String = gameId()) {
        val profile = profile(game)
        useGame(profile)
        scope.launch {
            val cap = captureWithoutOverlays() ?: return@launch showCard(null, "Không chụp được màn hình.", true)
            val frame = cap.frame
            fullJob = nextId++
            if (cap.looksBlack) maybeBlocked.add(fullJob)
            val l = FullScreenLayer(context, onBlockTapped = ::showDetail, onClose = ::closeResults,
                styleFrame = frame.takeIf { profile.style == "match" }, dim = prefs.dim)
            overlays.add(l, overlays.params(MATCH_PARENT, MATCH_PARENT))
            layer = l
            layerGame = profile.id
            syncLivePause()
            (engine.state.value as? EngineState.Failed)?.let { l.finish(); showCard(null, it.message, true) }
            showLoadingStages()
            history.sent(fullJob, oneShot(profile, cap, emptyList()))
            useGameOf(profile.id)
            engine.submit(EngineJob(fullJob, fullScreen = true, image = frame, game = profile.id))
        }
    }

    private fun showDetail(seg: Segment) {
        val r = intArrayOf(seg.left.toInt(), seg.top.toInt(), seg.right.toInt(), seg.bottom.toInt())
        showCard(r, null, false, listOf(seg), showSource = true, game = layerGame)
    }

    // ---- capture --------------------------------------------------------------------------------
    /** Hide our own windows, wait for a frame without them, capture, show them again. */
    private class Captured(val frame: Bitmap, val looksBlack: Boolean, val ownScreen: Boolean)

    private suspend fun captureWithoutOverlays(): Captured? {
        val before = OwnScreen.mark()  // our own screen may close or open while we wait for the frame
        closeMenu()
        closeResults()
        live.setVisible(false)
        capturer.resize()  // the rotation callback may not fire while our activity sits in the background
        keepBubbleOnScreen()
        bubble.visibility = View.INVISIBLE
        val hiddenAt = SystemClock.uptimeMillis()
        delay(50)
        val frame = capturer.capture(newerThan = hiddenAt)
        bubble.visibility = View.VISIBLE
        live.setVisible(true)
        if (frame == null) return null
        val small = Bitmap.createScaledBitmap(frame, 160, maxOf(1, 160 * frame.height / maxOf(1, frame.width)), false)
        val pixels = IntArray(small.width * small.height)
        small.getPixels(pixels, 0, small.width, 0, 0, small.width, small.height)
        // A black-looking frame may still be a dark scene with thin text: OCR decides (see onEvent).
        return Captured(frame, Frames.isMostlyBlack(pixels), ownScreen = !OwnScreen.closedSince(before))
    }

    // ---- results --------------------------------------------------------------------------------
    private fun showCard(
        region: IntArray?, message: String?, error: Boolean = false,
        segments: List<Segment>? = null, showSource: Boolean = false, replace: Boolean = true,
        game: String? = lastSegmentsGame,
    ) {
        if (replace) closeCards()
        lateinit var c: ResultCard
        c = ResultCard(context, dim = prefs.dim, onClose = { overlays.remove(c); cards.remove(c); syncLivePause() },
            onEdit = if (segments.isNullOrEmpty()) null else { segs -> openCorrect(segs, game) })
        if (segments != null) c.showSegments(segments, showSource) else c.showMessage(message ?: "", error)
        val maxW = (capturer.width * 0.9f).toInt()
        val maxH = (capturer.height * 0.8f).toInt()  // long text scrolls inside the card
        val width = if (region == null) maxW else minOf(maxW, maxOf(region[2] - region[0], context.dp(280)))
        c.measure(
            View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(maxH, View.MeasureSpec.AT_MOST),
        )
        val reg = region ?: intArrayOf(
            (capturer.width - width) / 2, capturer.height / 3, (capturer.width + width) / 2, capturer.height / 3,
        )
        val pos = Layout.placeOverlay(reg, width, c.measuredHeight, capturer.width, capturer.height)
        val p = overlays.params(width, minOf(c.measuredHeight, maxH)).apply { x = pos[0]; y = pos[1] }
        overlays.add(c, p)
        cards.add(c)
        syncLivePause()
    }

    private fun closeCards() {
        cards.forEach { overlays.remove(it) }
        cards.clear()
        syncLivePause()
    }

    /**
     * The one-shot job took its text back (another translator, another game) or a newer one replaced it: nothing says "Đang
     * dịch…" any more, what is translated already stays.
     */
    private fun endWithdrawn(jobId: Int) {
        when (jobId) {
            regionJob -> {
                regionJob = -1
                translatingCard?.let { overlays.remove(it); cards.remove(it) }
                translatingCard = null
            }
            fullJob -> {
                fullJob = -1
                val shown = layer ?: return
                shown.finish()
                if (shown.isEmpty) { overlays.remove(shown); layer = null }
                history.failed(jobId, onScreen = layer != null)?.let { (job, segments) -> keepPicture(job, segments) }
            }
        }
        syncLivePause()
    }

    private fun onEvent(e: EngineEvent) {
        when (e) {
            is EngineEvent.SegmentReady -> if (e.jobId == fullJob) {
                layer?.add(e.segment)
                history.partial(e.jobId, e.segment, e.translator)
            }
            is EngineEvent.SoFar -> if (e.jobId == regionJob && translatingCard.let { it == null || it in cards }) {  // closed: until it is done
                showCard(regionsPx.firstOrNull(), e.segments.joinToString("\n") { it.translation.orEmpty() })
                translatingCard = cards.lastOrNull()
            }
            is EngineEvent.Done -> {
                val game = history.gameOf(e.jobId)
                val blocked = Frames.reportBlocked(
                    mostlyBlack = maybeBlocked.remove(e.jobId), textFound = e.segments.any { it.kind == Kind.TEXT },
                )
                when (e.jobId) {
                    regionJob -> {
                        regionJob = -1
                        if (blocked) showCard(regionsPx.firstOrNull(), BLOCKED, true) else showRegionResults(e.segments, game)
                        history.done(e.jobId, e.segments, e.translator)?.let { keepPicture(it, e.segments) }
                    }
                    fullJob -> {
                        fullJob = -1
                        lastSegments = e.segments
                        lastSegmentsGame = game
                        layer?.finish()
                        if (blocked) showCard(null, BLOCKED, true)
                        // the user may have closed the layer before the end
                        history.done(e.jobId, e.segments, e.translator, onScreen = layer != null)?.let { keepPicture(it, e.segments) }
                    }
                    else -> history.dropped(e.jobId)  // a newer press replaced it: not shown
                }
            }
            is EngineEvent.JobFailed -> {
                when {
                    e.why == TRANSLATOR_CHANGED && (e.jobId == regionJob || e.jobId == fullJob) -> {
                        endWithdrawn(e.jobId)
                        android.widget.Toast.makeText(context, "Đã dừng lần dịch vì bộ dịch vừa đổi.",
                            android.widget.Toast.LENGTH_LONG).show()
                    }
                    e.why == SUPERSEDED || e.why == OTHER_GAME -> endWithdrawn(e.jobId)
                    e.jobId == regionJob -> { regionJob = -1; showCard(regionsPx.firstOrNull(), e.why, true) }
                    e.jobId == fullJob -> {
                        fullJob = -1; layer?.finish(); showCard(null, e.why, true)
                        history.failed(e.jobId, onScreen = layer != null)?.let { (job, shown) -> keepPicture(job, shown) }
                    }
                }
                history.dropped(e.jobId)
            }
            is EngineEvent.Notice -> android.widget.Toast.makeText(context, e.message, android.widget.Toast.LENGTH_LONG).show()
            is EngineEvent.Used -> CaptureService.reportUsed(e.mode, e.ocr)
            is EngineEvent.Fallback -> {
                CaptureService.reportFallback(e.mode, e.wanted, e.used, e.reason)
                android.widget.Toast.makeText(context,  // once per new reason (the engine dedupes)
                    "${if (e.mode == Profile.LIVE) "Live" else "Dịch một lần"}: dùng ${e.used} thay ${e.wanted} — ${e.reason}",
                    android.widget.Toast.LENGTH_LONG).show()
            }
            is EngineEvent.Translator -> told.gameId?.takeIf { e.setGameId == translatorSet }?.let { game ->
                CaptureService.reportTranslator(e.fallback.takeIf { it.isNotEmpty() }?.let { TranslatorFailure(game, e.name, it, e.reason) })
            }
            else -> Unit  // live events: LiveController collects them

        }
    }
}
