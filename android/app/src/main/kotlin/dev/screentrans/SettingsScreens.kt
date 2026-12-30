package dev.screentrans

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.view.View
import android.widget.PopupMenu
import android.widget.Toast
import dev.screentrans.core.Layout
import dev.screentrans.core.history.CorrectionDraft
import dev.screentrans.core.history.CorrectionSaver
import dev.screentrans.core.history.HistoryEntry
import dev.screentrans.core.history.Saved
import dev.screentrans.core.history.clearHistory
import dev.screentrans.core.llm.LlmSettings
import dev.screentrans.core.llm.NAMES
import dev.screentrans.core.llm.UsageStore
import dev.screentrans.core.model.CatalogItem
import dev.screentrans.core.model.HyMt
import dev.screentrans.core.model.InUse
import dev.screentrans.core.model.ManifestModel
import dev.screentrans.core.model.ModelCatalog
import dev.screentrans.core.model.ModelRow
import dev.screentrans.core.model.ModelStore
import dev.screentrans.core.model.OFFLINE
import dev.screentrans.core.model.ONLINE
import dev.screentrans.core.model.OfflineProvider
import dev.screentrans.core.model.OnlineProvider
import dev.screentrans.core.model.PickerState
import dev.screentrans.core.model.ResolvedTranslator
import dev.screentrans.core.model.TranslatorCatalog
import dev.screentrans.core.model.TranslatorChoice
import dev.screentrans.core.model.TranslatorSetup
import dev.screentrans.core.model.providerName
import dev.screentrans.core.model.translatorKind
import dev.screentrans.core.profile.Profile
import dev.screentrans.core.subtitles.SubtitleError
import dev.screentrans.core.subtitles.SubtitleFile
import dev.screentrans.core.subtitles.SubtitleHub
import dev.screentrans.core.subtitles.SubtitleListing
import dev.screentrans.core.subtitles.SubtitleStore
import dev.screentrans.core.ui.GameAction
import dev.screentrans.core.ui.GameChoice
import dev.screentrans.core.ui.LlmPrefsLogic
import dev.screentrans.core.ui.PageDrafts
import dev.screentrans.core.ui.Questions
import dev.screentrans.core.ui.SettingsNow
import dev.screentrans.core.ui.Tokens
import dev.screentrans.core.ui.gameChoices
import dev.screentrans.core.ui.settingsSummary
import dev.screentrans.engine.AppEngine
import dev.screentrans.engine.HyMtApp
import dev.screentrans.engine.KeyVault
import dev.screentrans.profile.GameDetector
import dev.screentrans.profile.ProfileRepo
import dev.screentrans.profile.askForUsageAccess
import dev.screentrans.ui.DataPanel
import dev.screentrans.ui.DataState
import dev.screentrans.ui.DisplayActions
import dev.screentrans.ui.DisplayPage
import dev.screentrans.ui.GameView
import dev.screentrans.ui.GroupList
import dev.screentrans.ui.LlmEdit
import dev.screentrans.ui.LlmPanel
import dev.screentrans.ui.KeepsTyped
import dev.screentrans.ui.LlmValues
import dev.screentrans.ui.ModelsPanel
import dev.screentrans.ui.OCR_OPTIONS
import dev.screentrans.ui.OcrPage
import dev.screentrans.ui.PanelTile
import dev.screentrans.ui.Prefs
import dev.screentrans.ui.SettingsPanel
import dev.screentrans.ui.SettingsValues
import dev.screentrans.ui.ShowsSettings
import dev.screentrans.ui.SubtitlesPanel
import dev.screentrans.ui.TermsPanel
import dev.screentrans.ui.TranslatorBadge
import dev.screentrans.ui.TranslatorPage
import dev.screentrans.ui.TranslatorPicker
import dev.screentrans.ui.UpdatePanel
import dev.screentrans.ui.askFirst
import dev.screentrans.ui.choiceText
import java.io.File
import java.io.IOException
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.flow.dropWhile
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import screentrans.text.TranslationCache
import screentrans.text.TermEdit

/** What a settings change needs from the running app (engine / Live). */
enum class SettingsChange { STYLE, GAME, OCR, SCOPE, SUBTITLES }

private const val BACKUP_BUSY = "Lần sao lưu hoặc khôi phục trước chưa xong. Hãy đợi rồi thử lại."
private val DATA_FILES = listOf("translations.jsonl", "corrections.jsonl")
private const val HF_TOKEN = "hf"  // KeyVault name of the private model list's read-only Hugging Face token
private const val PRIVATE_FAILED = "Không đọc được danh sách riêng tư (token sai / hết hạn / mất mạng)."

/** Where the settings screens are shown: the floating overlays (Controller) or the app's own screen (MainActivity). */
interface SettingsHost {
    /** Show [panel] instead of what this host shows now; [focusable]: it has text fields (keyboard); [page]: its name,
     * which [SettingsScreens.open] opens it by. */
    fun present(panel: View, focusable: Boolean, page: String)

    fun dismiss()

    /** The user closes the page in front without saving: a host may ask first. */
    fun close() = dismiss()

    /** The game the settings are for. */
    fun gameId(): String

    /** Its pages lie over the game: each has "Đóng", and saving a form closes it. */
    val floating: Boolean

    /** A change was saved: apply it to the running engine / Live. */
    fun changed(change: SettingsChange)

    /** Something this host shows changed without a setting (download progress): draw it again. */
    fun refresh() {}
}

/**
 * The settings and their pages, the same over the game and on the app's own screen: this class reads and saves, the [host]
 * shows the pages and applies the changes.
 */
class SettingsScreens(private val context: Context, private val scope: CoroutineScope, private val host: SettingsHost) : DisplayActions {
    companion object {
        /** The pages with something to type: over the game they need the keyboard. */
        private val TYPED_PAGES = setOf("translator", "keys", "models", "terms")

        const val REQ_BACKUP = 3
        const val REQ_RESTORE = 4
        const val REQ_SUBTITLES = 5
    }

    private val prefs = Prefs(context)
    private val repo = ProfileRepo(context)
    private val keyVault by lazy { KeyVault(context) }
    private val modelStore by lazy { AppEngine.store(context) }
    private val hyMtStore by lazy { HyMtApp.store(context) }
    private val hyMtUnsupported by lazy { HyMtApp.unsupported(context) }
    private var modelsPanel: ModelsPanel? = null
    private var modelsGame = ""       // the game the Model page was opened for
        get() = field.ifEmpty { host.gameId() }
    @Volatile private var manifest: List<ManifestModel>? = null
    private var privateIds: Set<String> = emptySet()
    private val subtitleStore by lazy { SubtitleStore(File(context.filesDir, "subtitles")) }
    private var subtitlesPanel: SubtitlesPanel? = null
    private var subtitlesGame = ""  // empty in an Activity made anew (e.g. back from the file picker): the game now
        get() = field.ifEmpty { host.gameId() }
    private var subtitleListings: List<SubtitleListing>? = null  // null: being read
    private var subtitleMessage: String? = null
    private var subtitleListError: String? = null  // apart: it must not replace the result of an import

    init {  // wherever a download was started, also before this screen was turned
        scope.launch {
            AppDownloads.models.state.collect {
                renderModels(null)
                host.refresh()
            }
        }
        scope.launch {
            AppDownloads.subtitles.state.collect {
                renderSubtitles()
                host.refresh()
            }
        }
    }

    /** The settings page "Cài đặt" of the app's own screen: each group with what is set there. */
    fun groupList(): View = GroupList(context, ::open)

    /** The page of a group, [id] as in Tokens.SETTINGS_GROUPS. */
    fun group(id: String): View = when (id) {
        "translator" -> translatorPage()
        "display" -> followed(DisplayPage(context, this, onClose))
        "ocr" -> followed(OcrPage(context, ::showOcrChoices, ::setOcrScale, onClose))
        "keys" -> keysPage()
        "models" -> modelsPage()
        "subtitles" -> subtitlesPage()
        "data" -> dataPage()
        "update" -> updatePage()
        else -> throw IllegalArgumentException(id)
    }

    /** Open a page by its name: a group, or "terms". */
    fun open(page: String) {
        if (page == "terms") showTerms()
        else if (Tokens.SETTINGS_GROUPS.any { it.first == page }) present(group(page), page)
    }

    // Over the game one page closes when another one opens; what is typed on it waits here. In the app the pages stay.
    private val drafts = PageDrafts()
    private var typing: Pair<String, KeepsTyped>? = null  // the page in front, when it has something to type

    private fun present(panel: View, page: String) {
        if (host.floating) {
            keepTyped()
            (panel as? KeepsTyped)?.let { drafts.back(page, it.typedFor, it::typeAgain) }
        }
        host.present(panel, focusable = page in TYPED_PAGES, page = page)
        if (host.floating) typing = (panel as? KeepsTyped)?.let { page to it }
    }

    /** The page over the game closes, but not because the user is done with it. */
    fun keepTyped() {
        typing?.let { (page, panel) -> drafts.leave(page, panel.typedFor, panel.typed()) }
        typing = null
    }

    /** Over the game: the page closes, all of it is saved. */
    private fun saved() {
        dropTyped()
        host.dismiss()
    }

    /** "Đóng": what is not saved goes. */
    fun dropTyped() {
        typing = null
    }

    private val onClose: (() -> Unit)? = if (host.floating) host::close else null

    /** Follow [view] while it is on the screen, and only then: views that are gone would keep their work going. */
    private fun <V : View> whileShown(view: V, among: MutableSet<V>): V = view.apply {
        addOnAttachStateChangeListener(object : View.OnAttachStateChangeListener {
            override fun onViewAttachedToWindow(v: View) { among += view }
            override fun onViewDetachedFromWindow(v: View) { among -= view }
        })
    }

    private val following = mutableSetOf<View>()

    /** A page that shows the settings, filled with those of now. */
    private fun <V : View> followed(page: V): V = page.also {
        (it as ShowsSettings).show(values())
        whileShown<View>(it, following)
    }

    /** Saved: apply it, and show it on the page in front at once. */
    private fun displayChanged(change: SettingsChange) {
        host.changed(change)
        if (host.floating && pickers.isNotEmpty()) renderTranslator() else showValues(profile())
    }

    private fun showValues(p: Profile) {
        if (following.isEmpty()) return
        val now = values(p)
        following.toList().forEach { (it as ShowsSettings).show(now) }
    }

    fun profile(id: String = host.gameId()) = repo.getOrDefault(id, repo.label(id))

    fun values(p: Profile = profile()) = SettingsValues(
        readable = p.style == "classic", textScale = prefs.textScale,
        growLong = prefs.longText != "shrink", game = repo.nameOf(p), gameId = p.id,
        screenScope = p.scope == "screen",
        ocrScale = prefs.ocrScale, dim = prefs.dim,
    )

    /** Reads the profile, the keys and the models of the phone: not for the main thread. [summary]: the groups' lines, too. */
    fun read(game: String, summary: Boolean = false): GameView {
        val p = profile(game)
        val setup = setup()
        val picker = pickerState(p, setup)
        val ocr = listOf(Profile.ONE_SHOT, Profile.LIVE).associateWith { ocrChoice(it, p) to ocrInUse(it, p) }
        val values = values(p)
        return GameView(game, values, picker, ocr, needsRegion = p.scope != "screen" && p.regions.isEmpty(), notes = p.llmNotes,
            summary = if (!summary) emptyMap() else settingsSummary(SettingsNow(
                translator = picker.status, translatorLabel = picker.currentLabel, readable = values.readable, textScale = values.textScale,
                ocr = ocr.getValue(Profile.ONE_SHOT).first to ocr.getValue(Profile.LIVE).first,
                keys = NAMES.filterKeys { it in setup.keys }.values.toList(), models = setup.installed.size + setup.helpers.values.count { it.isEmpty() },
                downloading = AppDownloads.models.state.value.let { if (it.running) it.percent else null },
                subtitles = subtitleStore.index(game)?.file?.let { SubtitleStore.summary(it) },
                saveHistory = prefs.saveHistory, savePairs = prefs.savePairs, version = build.version,
                newVersion = UpdateCenter.flow.info?.version, updatePhase = UpdateCenter.flow.phase, updatePercent = UpdateCenter.flow.percent,
            )))
    }

    private val build by lazy { UpdateCenter.buildInfo(context) }

    fun name(game: String): String = repo.nameOf(profile(game))

    // ---- which game (the home page's title) --------------------------------------------------------
    private val detector by lazy { GameDetector(context) }

    /** The game's name was tapped: let the app find the game itself, allow it to, or name one that has a profile. */
    fun showGameChoices(anchor: View) {
        scope.launch {
            val choices = withContext(Dispatchers.IO) { gameList() }
            if (!anchor.isAttachedToWindow) return@launch
            PopupMenu(context, anchor).apply {
                for (choice in choices) {
                    menu.add(choiceText(choice.label, "", choice.current)).setOnMenuItemClickListener { chooseGame(choice); true }
                }
                show()
            }
        }
    }

    /** Reads every profile: not for the main thread. */
    fun gameList(): List<GameChoice> = gameChoices(prefs.manualGame, detector.hasAccess(),
        repo.all().filterNot { detector.neverGame(it.id) }.map { it.id to repo.nameOf(it) })

    fun chooseGame(choice: GameChoice) {
        if (choice.action == GameAction.GRANT) {
            askForUsageAccess(context)
            return
        }
        prefs.manualGame = choice.game
        if (CaptureService.liveRunning.value) {
            Toast.makeText(context, "Live giữ game đang dịch. Lựa chọn này dùng khi Live dừng.", Toast.LENGTH_LONG).show()
        }
        host.changed(SettingsChange.GAME)
    }

    fun setScreenScope(screen: Boolean) {
        val p = profile()
        val newScope = if (screen) "screen" else "region"
        if (p.scope == newScope) return
        repo.change(p.id) { it.copy(scope = newScope) }
        host.changed(SettingsChange.SCOPE)
    }

    // ---- per-mode OCR (home page, spec 2026-12-22 §3) --------------------------------------------
    /** "auto": the OCR saved before choices were per game (new phones: PaddleOCR). */
    private fun ocrName(key: String): String = if (key == "paddle" || key == "mlkit") key else prefs.ocrEngine

    /** The engine's label of an OCR (AppEngine.PADDLE / ML_KIT), shown with its full name. */
    private fun ocrDisplay(label: String): String = when (label) {
        AppEngine.PADDLE -> OCR_OPTIONS.getValue("paddle")
        AppEngine.ML_KIT -> OCR_OPTIONS.getValue("mlkit")
        else -> label
    }

    private fun ocrLabel(key: String): String =
        if (key == "paddle" || key == "mlkit") OCR_OPTIONS.getValue(key) else "Tự động (${OCR_OPTIONS[prefs.ocrEngine] ?: prefs.ocrEngine})"

    private fun ocrChoice(mode: String, p: Profile): String = ocrLabel(p.ocrFor(mode))

    private fun ocrInUse(mode: String, p: Profile): String {
        val chosen = if (ocrName(p.ocrFor(mode)) == "paddle") AppEngine.PADDLE else AppEngine.ML_KIT
        val state = CaptureService.inUse.value
        val used = state.ocr[mode] ?: return InUse.line(ocrDisplay(chosen), null)
        return InUse.line(ocrDisplay(used), InUse.reason(chosen, used, fellBack(mode)))
    }

    fun showOcrChoices(anchor: View, mode: String, game: String) {
        val current = profile(game).ocrFor(mode)
        PopupMenu(context, anchor).apply {
            for (key in listOf("auto", "paddle", "mlkit")) {
                menu.add(choiceText(ocrLabel(key), "", key == current || (key == "auto" && current !in OCR_OPTIONS)))
                    .setOnMenuItemClickListener { setOcr(game, mode, key); true }
            }
            show()
        }
    }

    private fun setOcr(game: String, mode: String, engine: String) {
        val p = profile(game)
        if (p.ocrFor(mode) == engine) return
        repo.change(p.id) { it.withChoice(mode, ocr = engine) }
        CaptureService.forgetUsed(mode)
        host.changed(SettingsChange.GAME)  // the engine reads with the game's choice (no reload)
    }

    private fun fellBack(mode: String): Map<String, Pair<String, String>> =
        CaptureService.inUse.value.fellBack.filterKeys { it.first == mode }.mapKeys { it.key.second }

    // ---- the game's one translator (rules: TranslatorSetup) ----------------------------------------
    private val usage by lazy { UsageStore(File(context.filesDir, "llm")) }
    // those on the screen; see whileShown
    private val pickers = mutableSetOf<TranslatorPicker>()
    private val badges = mutableSetOf<TranslatorBadge>()

    /** What this phone has now; only the keys of [providers] are looked up (each new one is decrypted once). */
    private fun setup(providers: Collection<String> = NAMES.keys): TranslatorSetup {
        val installed = modelStore.installed().keys + AppEngine.MODEL_ID
        return TranslatorSetup(
            installed = installed,
            defaultModel = prefs.modelId.takeIf { it in installed } ?: AppEngine.MODEL_ID,  // deleted: the bundled one
            keys = providers.filter { it in NAMES && keyVault.has(it) }.toSet(), hasUrl = prefs.kaggleUrl.isNotBlank(),
            models = prefs.llmModels, last = prefs.lastTranslator, limitReached = !usage.allows(1, prefs.dailyLimit),
            helpers = mapOf(HyMt.PROVIDER to HyMt.unusable(hyMtUnsupported, hyMtInstalled())),
        )
    }

    private fun hyMtInstalled() = hyMtStore.dirFor(HyMt.PROVIDER) != null

    /** What the engine is told to translate [p] with. */
    fun engineTranslator(p: Profile): Pair<ResolvedTranslator, LlmSettings> {
        val (provider, model) = p.translator()
        val resolved = setup(listOf(provider)).resolve(p.translator())
        return resolved to if (translatorKind(resolved.provider) == OFFLINE) LlmSettings() else LlmSettings(
            model = model.ifBlank { prefs.llmModels[provider].orEmpty() }, url = if (provider == "kaggle") prefs.kaggleUrl else "",
            dailyLimit = prefs.dailyLimit, notes = p.llmNotes,
        )
    }

    /** Every translator of the phone with its status; "Đang dùng" at the one of [p]. */
    private fun catalog(setup: TranslatorSetup, p: Profile): List<CatalogItem> {
        val download = AppDownloads.models.state.value
        return TranslatorCatalog.build(modelRows(p),
            listOf(OfflineProvider(HyMt.PROVIDER, providerName(HyMt.PROVIDER), hyMtInstalled(), HyMt.model.files.sumOf { it.size }, hyMtUnsupported)),
            NAMES.map { (id, name) -> OnlineProvider(id, name, id in setup.keys, needsUrl = id == "kaggle", hasUrl = setup.hasUrl) },
            if (download.running) mapOf(TranslatorCatalog.downloadKey(download.of) to download.percent) else emptyMap(),
            download.failed.map(TranslatorCatalog::downloadKey).toSet(), setup.named(p.translator()))
    }

    private fun pickerState(p: Profile = profile(), setup: TranslatorSetup = setup()): PickerState {
        return setup.picker(p.id, catalog(setup, p), p.translator(), CaptureService.inUse.value.translator)
    }

    /** A picker / badge that follows the game's translator while it is on the screen. */
    fun translatorPicker(): TranslatorPicker = newPicker().also { it.render(pickerState()) }

    fun translatorBadge(): TranslatorBadge = newBadge().also { it.render(pickerState().status) }

    /** The same two, empty until the next [renderTranslator]. */
    fun newPicker(): TranslatorPicker = whileShown(TranslatorPicker(context, ::chooseTranslator, onOpen = ::prefetchModels), pickers)

    fun newBadge(): TranslatorBadge = whileShown(TranslatorBadge(context), badges)

    /** Something about the translator changed (a choice, a key, a download, a failure): every picker and badge shows it. */
    fun renderTranslator() {
        if (pickers.isEmpty() && badges.isEmpty()) return
        val p = profile()
        renderTranslator(pickerState(p))
        showValues(p)  // the name beside the picker is of the same game
    }

    fun renderTranslator(state: PickerState) {
        pickers.forEach { it.render(state) }
        badges.forEach { it.render(state.status) }
    }

    /** [game] translates with [provider] / [model] from now on, or the place opens where that is made usable. */
    private fun chooseTranslator(game: String, provider: String, model: String) {
        val p = profile(game)
        when (val choice = setup().choose(p.translator(), provider to model)) {
            TranslatorChoice.Same -> renderTranslator()
            is TranslatorChoice.SetUp ->
                if (provider in NAMES) showKeys(provider)
                else showModels(game, if (provider == HyMt.PROVIDER && hyMtUnsupported.isNotEmpty()) "$hyMtUnsupported."
                    else "Tải ${if (provider == "local") model else providerName(provider)} về rồi chọn lại để dùng.")
            is TranslatorChoice.Use -> {
                CaptureService.stopSending(game)  // before anything else: not one more request the old way
                if (repo.change(game) { it.withTranslator(choice.provider, choice.model) }) prefs.lastTranslator = choice.last
                translatorChanged()
                renderModels(null)
            }
        }
    }

    private fun translatorChanged() {
        CaptureService.translatorChanged()
        host.changed(SettingsChange.GAME)
        renderTranslator()
    }

    override fun setReadable(game: String, readable: Boolean) {
        repo.change(game) { it.copy(style = if (readable) "classic" else "match") }
        displayChanged(SettingsChange.STYLE)
    }

    override fun stepTextScale(up: Boolean) {
        prefs.textScale = if (up) Layout.nextScale(prefs.textScale) else Layout.prevScale(prefs.textScale)
        displayChanged(SettingsChange.STYLE)
    }

    override fun stepDim(up: Boolean) {
        prefs.dim = if (up) Layout.nextDim(prefs.dim) else Layout.prevDim(prefs.dim)
        displayChanged(SettingsChange.STYLE)
    }

    override fun setGrowLong(grow: Boolean) {
        prefs.longText = if (grow) "grow" else "shrink"
        displayChanged(SettingsChange.STYLE)
    }

    private fun setOcrScale(scale: Float) {
        if (prefs.ocrScale == scale) return
        prefs.ocrScale = scale
        displayChanged(SettingsChange.OCR)
    }

    /** The compact settings over the game; [tools]: the host's. */
    fun settingsPanel(tools: List<PanelTile>, onClose: () -> Unit): SettingsPanel = followed(SettingsPanel(
        context, translatorPicker(), this, ::setOcrScale,
        translatorTools = listOf(
            PanelTile(R.drawable.ic_outline_key, "Khóa API") { open("keys") },
            PanelTile(R.drawable.ic_outline_edit_note, "Ghi chú game") { open("translator") },
            PanelTile(R.drawable.ic_outline_model, "Quản lý model") { open("models") },
        ),
        tools = tools + listOf(
            PanelTile(R.drawable.ic_outline_terms, "Thuật ngữ", ::showTerms),
            PanelTile(R.drawable.ic_outline_data, "Dữ liệu") { open("data") },
            PanelTile(R.drawable.ic_outline_update, UpdateCenter.flow.info?.let { "Cập nhật ${it.version}" } ?: "Cập nhật") { open("update") },
        ),
        onClose = onClose,
    ))

    private fun translatorPage(): View {
        val p = profile()
        return followed(TranslatorPage(context, p.id, repo.nameOf(p), translatorPicker(), p.llmNotes, onSaveNotes = { game, notes ->
            repo.change(game) { it.copy(llmNotes = notes) }.also {
                if (it) {
                    host.changed(SettingsChange.GAME)
                    if (host.floating) saved()
                }
            }
        }, onClose = onClose))
    }

    // ---- stable release update -----------------------------------------------------------------
    private fun updatePage(): View {
        lateinit var page: UpdatePanel
        page = UpdatePanel(context, build, onCheck = { UpdateCenter.checkNow(context) }, onDownload = { UpdateCenter.download(context) },
            onInstall = { UpdateCenter.install(context) }, onClose = onClose)
        var shown: Job? = null
        page.addOnAttachStateChangeListener(object : View.OnAttachStateChangeListener {
            override fun onViewAttachedToWindow(v: View) {
                shown = scope.launch { UpdateCenter.changes.collect { page.render(UpdateCenter.flow, UpdateCenter.check) } }
            }
            override fun onViewDetachedFromWindow(v: View) { shown?.cancel() }
        })
        return page.also { it.render(UpdateCenter.flow, UpdateCenter.check) }
    }

    /** "Cập nhật ngay": the download starts at once, its page shows how far it is. */
    fun confirmUpdate() {
        UpdateCenter.download(context)
        open("update")
    }

    // ---- "Dữ liệu": history, training data, backup ---------------------------------------------------
    private var dataPanel: DataPanel? = null
    private var dataMessage: String? = null  // null: how the last backup / restore went
    private var dataState: Job? = null
    private var historyMessage = ""
    private var undeleted = false            // a deletion has not reached the disk
    private var clearing = false
    private var historyGames: List<Pair<String, String>> = emptyList()
    private var historyGame = ""
    private var dataFiles: List<Pair<String, Long>> = emptyList()
    private var remembered = false  // translations are kept, maybe without any history

    private fun dataPage(): View {
        val panel = DataPanel(context, dataActions, onClose)
        dataPanel = panel
        dataMessage = null
        historyMessage = ""
        undeleted = false
        historyGame = ""
        renderData()
        loadData()
        val state = AppBackup.runner(context).state
        val shown = state.value
        dataState?.cancel()
        // only a change since now: a message about this page (such as "Đã hủy.") may come before the first value does
        dataState = scope.launch {
            state.dropWhile { it == shown }.collect {
                dataMessage = null
                renderData()
                if (!it.running) loadData()
            }
        }
        return panel
    }

    /** At once, with what is known: a restore keeps the history busy while its message must show. */
    private fun renderData() {
        val state = AppBackup.runner(context).state.value
        dataPanel?.render(DataState(prefs.saveHistory, prefs.savePairs, historyGames, historyGame, historyMessage, undeleted,
            busy = clearing || state.running, restoring = state.restoring, backupMessage = dataMessage ?: state.message.orEmpty(), files = dataFiles, remembered = remembered))
    }

    private fun loadData() {
        val panel = dataPanel
        scope.launch {
            val (games, pending) = withContext(AppHistory.dispatcher) { AppHistory.store(context).let { it.games() to it.clearPending() } }
            val (named, files, now) = withContext(Dispatchers.IO) {
                Triple(games.map { it to name(it) }, DATA_FILES.map { name ->
                    name to File(context.filesDir, name).let { if (it.isFile) it.length() else -1L }
                }, host.gameId())
            }
            val kept = withContext(Dispatchers.IO) { AppEngine.remembered(context).exists() }
            if (dataPanel !== panel) return@launch
            historyGames = named
            dataFiles = files
            remembered = kept
            if (games.none { it == historyGame }) historyGame = now.takeIf { it in games } ?: games.firstOrNull().orEmpty()
            if (pending && !undeleted && !clearing) notDeleted("đã xóa")
            renderData()
        }
    }

    private fun notDeleted(of: String) {
        undeleted = true
        historyMessage = "Lịch sử cũ $of không còn hiện trong app, nhưng chưa xóa được file trên máy. App cũng tự thử lại khi bạn rời app."
    }

    private val dataActions = object : DataPanel.Actions {
        override fun saveHistory(on: Boolean) {
            if (restoring) return renderData()
            AppHistory.setSaving(context, on)
            renderData()
            host.refresh()
        }

        override fun chooseGame(id: String) {
            historyGame = id
            renderData()
        }

        override fun clearHistory(game: Pair<String, String>?) {
            dataPanel?.let { askFirst(it, Questions.clearHistory(game?.second)) { deleteHistory(game) } }
        }

        override fun deleteAgain() = deleting({
            val forgotten = TranslationCache.forget(AppEngine.remembered(context))
            AppHistory.store(context).run { flush(); !clearPending() } && forgotten
        }, "đã xóa", "Đã xóa xong.")

        override fun savePairs(on: Boolean) {
            if (restoring) return renderData()
            prefs.savePairs = on
            renderData()
            host.refresh()
        }

        override fun share(name: String) = shareData(name)
        override fun backup() = backupData()

        override fun restore() {
            if (canStartBackup()) dataPanel?.let { askFirst(it, Questions.restore, ::restoreData) }
        }
    }

    private fun deleteHistory(game: Pair<String, String>?) {
        val of = "của ${game?.second ?: "mọi game"}"
        deleting({
            // what the translators remember has no game: all of it goes
            val forgotten = TranslationCache.forget(AppEngine.remembered(context))
            clearHistory(AppHistory.store(context), game?.first) && forgotten
        }, of, "Đã xóa lịch sử $of.")
    }

    /** [work] on the history's thread, to its end even when this screen goes; it says whether the disk has nothing left. */
    private fun deleting(work: () -> Boolean, of: String, done: String) {
        if (clearing) return
        clearing = true
        undeleted = false
        historyMessage = "Đang xóa…"
        renderData()
        scope.launch {
            val gone = withContext(NonCancellable + AppHistory.dispatcher) {
                try { work() } catch (e: Exception) { false }  // its message could name a game
            }
            clearing = false
            if (gone) historyMessage = done else notDeleted(of)
            renderData()
            loadData()
            host.refresh()
        }
    }

    // ---- backup/restore (đổi chữ ký release, spec §7) --------------------------------------------
    /** SAF needs an Activity: over the game the user is pointed to the app's own screen. Says why not. */
    private fun canStartBackup(): Boolean {
        dataMessage = when {
            context !is Activity -> "Mở app ScreenTrans từ màn hình chính để sao lưu/khôi phục."
            AppBackup.runner(context).state.value.running -> BACKUP_BUSY
            else -> return true
        }
        renderData()
        return false
    }

    private fun backupData() {
        if (!canStartBackup()) return
        val name = "screentrans-backup-${SimpleDateFormat("yyyyMMdd-HHmm", Locale.US).format(Date())}.zip"
        (context as Activity).startActivityForResult(Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "application/zip"
            putExtra(Intent.EXTRA_TITLE, name)
        }, REQ_BACKUP)
    }

    private fun restoreData() {
        if (!canStartBackup()) return
        (context as Activity).startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "application/zip"
        }, REQ_RESTORE)
    }

    // ---- phụ đề dịch sẵn (spec 2026-12-22-prebuilt-subtitles): import / remove / download for the game ----------
    private fun subtitlesPage(): View {
        val p = profile()
        subtitlesGame = p.id
        subtitleMessage = null
        AppDownloads.subtitles.run { if (state.value.shown) forget() }
        val panel = SubtitlesPanel(context, repo.nameOf(p), onImport = ::importSubtitles,
            onRemove = ::removeSubtitles, onRefresh = ::loadSubtitleList, onDownload = ::downloadSubtitles, onClose = onClose)
        subtitlesPanel = panel
        loadSubtitleList()
        return panel
    }

    private fun renderSubtitles() {
        val panel = subtitlesPanel ?: return
        val current = subtitleStore.index(subtitlesGame)?.file?.let { SubtitleStore.summary(it) }
        val download = AppDownloads.subtitles.state.value
        val message = when {
            download.message.isEmpty() -> subtitleMessage
            download.of == subtitlesGame -> download.message
            download.running -> "Đang gắn phụ đề cho game khác. Hãy đợi rồi thử lại."
            else -> subtitleMessage
        }
        panel.render(current, subtitleListings, message, subtitleListError, busy = download.running)
        if (download.of == subtitlesGame && panel.inSight()) AppDownloads.subtitles.shown()
    }

    /** Not while another app is in front: the page may be made again before the user is back. */
    private fun View.inSight() = isShown && windowVisibility == View.VISIBLE

    /** What a button of the page did takes the place of the result of the last download. */
    private fun saySubtitles(message: String) {
        AppDownloads.subtitles.forget()
        subtitleMessage = message
        renderSubtitles()
    }

    private fun loadSubtitleList() {
        subtitleListings = null
        subtitleListError = null
        renderSubtitles()
        scope.launch {
            val result = withContext(Dispatchers.IO) { runCatching { SubtitleHub.fetchIndex(SubtitleHub.DEFAULT_REPO) } }
            subtitleListings = result.getOrDefault(emptyList())
            subtitleListError = result.exceptionOrNull()?.message
            renderSubtitles()
        }
    }

    /** The game gets what [read] gives, also when this screen is turned or closed meanwhile. */
    private fun attachSubtitles(doing: String, how: String, read: () -> SubtitleFile) {
        val game = subtitlesGame
        val store = subtitleStore
        AppDownloads.subtitles.start(game, doing, failed = { it }) {
            val f = read()
            store.save(game, f)
            CaptureService.settingsChanged(SettingsChange.SUBTITLES)
            "Đã gắn phụ đề $how: ${SubtitleStore.summary(f)}."
        }
    }

    private fun downloadSubtitles(listing: SubtitleListing) =
        attachSubtitles("Đang tải ${listing.title}", "từ Hugging Face") { SubtitleHub.download(listing, SubtitleHub.DEFAULT_REPO) }

    private fun removeSubtitles() {
        subtitleStore.remove(subtitlesGame)
        host.changed(SettingsChange.SUBTITLES)
        saySubtitles("Đã bỏ phụ đề của game này.")
    }

    // SAF needs an Activity: from the floating panel we point the user to the app's start screen.
    private fun importSubtitles() {
        val activity = context as? Activity
        if (activity == null) {
            saySubtitles("Mở app ScreenTrans từ màn hình chính để nhập file phụ đề.")
            return
        }
        activity.startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "*/*"
            putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("application/json", "text/plain", "application/octet-stream"))
        }, REQ_SUBTITLES)
    }

    private fun onSubtitleFile(uri: android.net.Uri?) {
        if (uri == null) return saySubtitles("Đã hủy.")
        val resolver = context.applicationContext.contentResolver
        attachSubtitles("Đang đọc file", "từ file") {
            SubtitleFile.parse(try {
                resolver.openInputStream(uri)!!.use { it.readBytes().toString(Charsets.UTF_8) }
            } catch (e: Exception) {
                throw SubtitleError("File phụ đề không đọc được.")
            })
        }
    }

    /** The host Activity forwards its result; returns true when the request was ours. */
    fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?): Boolean {
        if (requestCode == REQ_SUBTITLES) {
            onSubtitleFile(if (resultCode == Activity.RESULT_OK) data?.data else null)
            return true
        }
        if (requestCode != REQ_BACKUP && requestCode != REQ_RESTORE) return false
        val uri = if (resultCode == Activity.RESULT_OK) data?.data else null
        if (uri == null) {
            dataMessage = "Đã hủy."
            renderData()
            return true
        }
        // for the whole process: it goes on, and its result is shown, when this screen is rotated or closed
        val runner = AppBackup.runner(context)
        val started = if (requestCode == REQ_BACKUP) runner.backup(PickedZip(context, uri,
            Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION))
        else runner.restore(PickedZip(context, uri, Intent.FLAG_GRANT_READ_URI_PERMISSION))
        dataMessage = if (started) null else BACKUP_BUSY
        renderData()
        return true
    }

    private fun shareData(name: String) {
        val f = File(context.filesDir, name)
        if (!f.isFile) return
        val uri = androidx.core.content.FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", f)
        val send = android.content.Intent(android.content.Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(android.content.Intent.EXTRA_STREAM, uri)
            addFlags(android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        context.startActivity(android.content.Intent.createChooser(send, "Chia sẻ $name")
            .addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    /** "Khóa API": key, model, address and limit of the online translators. */
    fun showKeys(provider: String? = null) {
        val page = keysPage(provider)
        present(page, "keys")
        provider?.let(page::pick)  // what was typed before may have been for another one
    }

    private fun keysPage(provider: String? = null): LlmPanel {
        val first = provider ?: profile().translator().first.takeIf { it in NAMES } ?: prefs.lastTranslator[ONLINE]?.first
        return LlmPanel(context, llmValues(first.orEmpty()), onSave = ::saveKeys, onAllSaved = { if (host.floating) saved() }, onDeleteKey = { engine, done ->
            CaptureService.stopSending(null)  // before anything else: not one more request with it
            deleteSecret(engine) {
                translatorChanged()
                done(llmValues(engine))
            }
        }, onClose = onClose)
    }

    /** [done]: the key is gone, also after a restart; false: it is still there. Told also when the screen closes meanwhile. */
    private fun deleteSecret(name: String, done: (Boolean) -> Unit) {
        val gone = keyVault.delete(name)  // now: no request may find it while its deletion waits for the disk
        scope.launch { withContext(NonCancellable) { done(withContext(Dispatchers.IO) { gone() }) } }
    }

    private fun llmValues(engine: String) = LlmValues(engine, savedKeys = NAMES.keys.filter { keyVault.has(it) }.toSet(),
        models = prefs.llmModels, kaggleUrl = prefs.kaggleUrl, dailyLimit = prefs.dailyLimit, usedToday = usage.used())

    private fun saveKeys(e: LlmEdit): LlmPanel.SavedKeys {
        if (e.engine == "kaggle" && e.kaggleUrl != prefs.kaggleUrl) CaptureService.stopSending(null)
        // encrypted (Android Keystore), never in prefs or logs
        val saved = e.key?.let { keyVault.set(e.engine, it) } ?: true
        prefs.llmModels = LlmPrefsLogic.models(prefs.llmModels, e.engine, e.model)
        if (e.engine == "kaggle") prefs.kaggleUrl = e.kaggleUrl
        prefs.dailyLimit = e.dailyLimit
        translatorChanged()
        return LlmPanel.SavedKeys(llmValues(e.engine),
            if (saved) "" else "Không lưu được khóa (Android Keystore lỗi). Nội dung vẫn còn ở đây, hãy thử lại.")
    }

    /** "Thuật ngữ" over the game; in the app it is a tab. */
    private fun showTerms() = present(termsPage(onReadAgain = ::showTerms), "terms")

    /** The game's own glossary terms; saved to its file and sent to the engine at once. */
    fun termsPage(onReadAgain: () -> Unit): TermsPanel {
        val p = profile()
        val rows = try {
            repo.files.terms(p.id)
        } catch (e: IOException) {
            null
        }
        return TermsPanel(context, p.id, repo.nameOf(p), rows, onSave = { game, before, edited ->
            try {
                repo.files.saveTerms(game, before, edited).also {
                    host.changed(SettingsChange.GAME)  // reload the game's glossaries in the engine
                    if (host.floating) saved()
                }
            } catch (e: IOException) {
                null
            }
        }, onReadAgain = onReadAgain, onClose = onClose)
    }

    // ---- corrections (the history page, and "Sửa bản dịch" over the game) -------------------------------------------
    private val saver = CorrectionSaver(repo.files) { AppHistory.store(context) }

    /** A restore replaces the user's files: nothing can be corrected until it is over. */
    val restoring: Boolean get() = AppBackup.runner(context).state.value.restoring

    /**
     * Saves [text] as the translation of [entry], and [terms], for [game], whichever game is current now; a running session
     * takes them over. It is not given up halfway when this screen closes.
     */
    suspend fun saveCorrection(game: String, entry: HistoryEntry, text: String, terms: List<Pair<String, String?>>): Saved =
        withContext(NonCancellable) {
            if (restoring) return@withContext Saved(text = false, terms = false)
            val corrected = CorrectionDraft(entry).correction(text)
            val saved = withContext(AppHistory.dispatcher) {  // a restore runs there too, never at the same time
                saver.save(game, repo.label(game), entry, text, terms).also {
                    if (it.text && corrected.isNotEmpty()) try {
                        repo.logCorrection(game, entry.engine.ifEmpty { AppEngine.MODEL_ID }, entry.source, entry.translation, corrected)
                    } catch (e: IOException) {
                        // only training data; the correction itself is saved
                    }
                }
            }
            CaptureService.corrected(game, entry.source, if (saved.text) corrected else "", if (saved.terms) terms else emptyList())
            saved
        }

    /** Common English words (names are not among them) and the terms [game] has: neither is suggested as a term. */
    suspend fun termHints(game: String): Pair<Set<String>, Set<String>> = withContext(Dispatchers.IO) {
        commonWords to try {
            TermEdit.parse(repo.files.glossary(game).readText()).orEmpty().map { it.source }.toSet()
        } catch (e: IOException) {
            emptySet()
        }
    }

    private val commonWords: Set<String> by lazy {
        try {
            context.assets.open("glossary/common_words_en.txt").bufferedReader().useLines { lines -> lines.map { it.trim().lowercase() }.toSet() }
        } catch (e: IOException) {
            emptySet()
        }
    }

    // ---- models ---------------------------------------------------------------------------------
    /** The models on the phone and the published ones, and the one [p] chose even when its files are gone. */
    private fun modelRows(p: Profile): List<ModelRow> {
        // the bundled model is updated with the app: never shown as "Có bản mới"
        val bundledVersion = manifest?.firstOrNull { it.id == AppEngine.MODEL_ID }?.version ?: "app"
        val rows = ModelCatalog.rows(manifest.orEmpty(), modelStore.installed(), mapOf(AppEngine.MODEL_ID to bundledVersion), prefs.modelId)
        val (provider, model) = p.translator()
        return if (provider != "local" || model.isEmpty() || rows.any { it.id == model }) rows
            else rows + ModelRow(model, model, "missing", null, null, 0, deletable = false, active = false)
    }

    private var modelsMessage = ""
    private var modelsHint = ""  // why the page opened: a model was chosen that is not here yet

    /** [message]: the note under the title (null keeps the last one); that of a download comes before it. */
    private fun renderModels(message: String?) {
        if (message != null) modelsMessage = message
        modelsPanel?.let { panel ->
            val p = profile(modelsGame)
            val download = AppDownloads.models.state.value
            if (!download.running && download.message.isNotEmpty() && download.of !in download.failed) modelsHint = ""
            val setup = setup()
            val rows = modelRows(p) + HyMt.row(hyMtInstalled(), hyMtStore.started(HyMt.PROVIDER))
            panel.render(catalog(setup, p), rows.associateBy { it.id }, download.of.takeIf { download.running },
                listOf(modelsHint, download.message.ifEmpty { modelsMessage }).filter { it.isNotEmpty() }.joinToString("\n"),
                if (hyMtUnsupported.isEmpty()) mapOf(HyMt.PROVIDER to HyMt.liveNote(setup.fallbackModel)) else emptyMap())
            if (panel.inSight()) AppDownloads.models.shown()
        }
        renderTranslator()
    }

    /** "Model": every translator in one list (spec 2026-12-22 §4), for [game]; the private list's token; [hint]: why it opened. */
    private fun showModels(game: String, hint: String) = present(modelsPage(game, hint), "models")

    private fun modelsPage(game: String = host.gameId(), hint: String = ""): View {
        modelsGame = game
        modelsHint = hint
        AppDownloads.models.run { if (state.value.shown) forget() }
        val panel = ModelsPanel(context, name(game),
            onDownload = ::downloadModel,
            onUse = { item -> chooseTranslator(game, item.provider, item.model) },
            onDelete = ::deleteModel,
            onConfigure = ::showKeys,
            onReadAgain = ::readListsAgain,
            repo = prefs.privateModelsRepo,
            onSaveToken = { repo, token ->
                (token.isEmpty() || keyVault.set(HF_TOKEN, token)).also {
                    if (it) {
                        if (repo.isNotBlank()) prefs.privateModelsRepo = repo
                        readListsAgain()
                    }
                }
            },
            onDeleteToken = { done ->
                deleteSecret(HF_TOKEN) {
                    readListsAgain()
                    done(it)
                }
            },
            onClose = onClose)
        modelsPanel = panel
        loadModelLists()
        return panel
    }

    /** Asks first and names the games that chose it; the default model can go too: the bundled one takes its place. */
    private fun deleteModel(r: ModelRow) {
        val panel = modelsPanel ?: return
        scope.launch {
            val hyMt = r.id == HyMt.PROVIDER
            val users = withContext(Dispatchers.IO) {
                repo.all().filter { it.translator().let { t -> if (hyMt) t.first == r.id else t == ("local" to r.id) } }.map { repo.nameOf(it) }
            }
            val question = if (hyMt) Questions.deleteModel(r.label, users, isDefault = false, listed = true, instead = setup().fallbackModel)
                else Questions.deleteModel(r.label, users, isDefault = r.active, listed = manifest?.any { it.id == r.id } == true)
            askFirst(panel, question) {
                if (!AppDownloads.models.state.value.running) deleteNow(r)
            }
        }
    }

    private fun deleteNow(r: ModelRow) {
        if (r.active) prefs.modelId = AppEngine.MODEL_ID
        val gone = (if (r.id == HyMt.PROVIDER) hyMtStore else modelStore).delete(r.id)
        host.changed(if (r.active) SettingsChange.OCR else SettingsChange.GAME)  // the engine holds the default one: load it anew
        AppDownloads.models.forget()
        renderModels(if (gone) "Đã xóa ${r.label}." else "Chưa xóa hết ${r.label}: máy không xóa được file. Hãy thử lại.")
        host.refresh()
    }

    /** The home page reads the published list too (its menu shows models not downloaded yet). */
    fun prefetchModels() {
        if (manifest == null) loadModelLists()
    }

    /** Asked for: what comes of it is shown, not the result of the last download any more. */
    private fun readListsAgain() {
        AppDownloads.models.forget()
        loadModelLists()
    }

    private var readingLists = false

    private fun loadModelLists() {
        modelsPanel?.setTokenSaved(keyVault.has(HF_TOKEN))
        renderModels("Đang đọc danh sách model…")
        if (readingLists) return
        readingLists = true
        scope.launch {
            val token = withContext(Dispatchers.IO) { keyVault.key(HF_TOKEN) }.takeIf { it.isNotEmpty() }
            val repo = prefs.privateModelsRepo.trim()
            val publicList = withContext(Dispatchers.IO) { runCatching { modelStore.manifest() }.getOrNull() }
            val privateList = if (token == null || repo.isEmpty()) emptyList<ManifestModel>() else withContext(Dispatchers.IO) {
                runCatching { modelStore.manifest(ModelStore.privateManifestUrl(repo), token = token) }.getOrNull()
            }
            val (merged, ids) = ModelCatalog.refreshLists(manifest, privateIds, publicList, privateList)
            if (merged != null) manifest = merged  // offline: the remembered public rows stay
            privateIds = ids
            val notes = mutableListOf(if (publicList == null) "Không đọc được danh sách model trên mạng: chỉ hiện model trên máy."
                else "Model tải về nằm trong bộ nhớ của app. Đang tải thì vẫn rời trang này được.")
            if (privateList == null) notes.add(PRIVATE_FAILED)  // never the token, never the server's text
            readingLists = false
            renderModels(notes.joinToString("\n"))
            host.refresh()
        }
    }

    /** Hy-MT3 is large: asked first, whatever is left of an earlier download. */
    private fun downloadHyMt(r: ModelRow) {
        val panel = modelsPanel ?: return
        val network = context.getSystemService(ConnectivityManager::class.java)
        val mobile = network.getNetworkCapabilities(network.activeNetwork)?.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) == true
        val store = hyMtStore
        askFirst(panel, Questions.downloadHyMt(metered = mobile)) {
            AppDownloads.models.start(r.id, "Đang tải ${r.label}", failed = { "Không tải được: $it" }) { progress ->
                store.download(HyMt.model, progress = progress)
                CaptureService.settingsChanged(SettingsChange.GAME)  // a game that chose it uses it now
                "Đã tải ${r.label}."
            }
        }
    }

    private fun downloadModel(r: ModelRow) {
        if (r.id == HyMt.PROVIDER) return downloadHyMt(r)
        val m = manifest?.firstOrNull { it.id == r.id } ?: return
        val vault = KeyVault(context.applicationContext).takeIf { r.id in privateIds }  // public: never the token
        val store = modelStore
        AppDownloads.models.start(r.id, "Đang tải ${r.label}", failed = { "Không tải được: $it" }) { progress ->
            store.download(m, vault?.key(HF_TOKEN), progress)
            CaptureService.settingsChanged(SettingsChange.GAME)  // a game that chose it uses it now
            "Đã tải ${r.label}."
        }
    }
}
