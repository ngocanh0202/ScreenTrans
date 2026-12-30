package dev.screentrans

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.SystemClock
import android.view.View
import android.widget.PopupMenu
import android.widget.Toast
import dev.screentrans.core.Layout
import dev.screentrans.core.history.CorrectionDraft
import dev.screentrans.core.history.CorrectionSaver
import dev.screentrans.core.history.HistoryEntry
import dev.screentrans.core.history.Saved
import dev.screentrans.core.llm.LlmSettings
import dev.screentrans.core.llm.NAMES
import dev.screentrans.core.llm.UsageStore
import dev.screentrans.core.model.CatalogItem
import dev.screentrans.core.model.InUse
import dev.screentrans.core.model.ManifestModel
import dev.screentrans.core.model.ModelCatalog
import dev.screentrans.core.model.ModelRow
import dev.screentrans.core.model.ModelStore
import dev.screentrans.core.model.ONLINE
import dev.screentrans.core.model.OnlineProvider
import dev.screentrans.core.model.PickerState
import dev.screentrans.core.model.ResolvedTranslator
import dev.screentrans.core.model.TranslatorCatalog
import dev.screentrans.core.model.TranslatorChoice
import dev.screentrans.core.model.TranslatorSetup
import dev.screentrans.core.model.providerName
import dev.screentrans.core.profile.Profile
import dev.screentrans.core.ui.GameAction
import dev.screentrans.core.ui.GameChoice
import dev.screentrans.core.ui.gameChoices
import dev.screentrans.core.subtitles.SubtitleError
import dev.screentrans.core.subtitles.SubtitleFile
import dev.screentrans.core.subtitles.SubtitleHub
import dev.screentrans.core.subtitles.SubtitleListing
import dev.screentrans.core.subtitles.SubtitleStore
import dev.screentrans.engine.AppEngine
import dev.screentrans.engine.KeyVault
import dev.screentrans.profile.GameDetector
import dev.screentrans.profile.ProfileRepo
import dev.screentrans.profile.askForUsageAccess
import dev.screentrans.ui.LlmPanel
import dev.screentrans.ui.LlmValues
import dev.screentrans.ui.ModelsPanel
import dev.screentrans.ui.OCR_OPTIONS
import dev.screentrans.ui.PanelTile
import dev.screentrans.ui.Prefs
import dev.screentrans.ui.SettingsPanel
import dev.screentrans.ui.SettingsValues
import dev.screentrans.ui.TermsPanel
import dev.screentrans.ui.TranslatorBadge
import dev.screentrans.ui.TranslatorPicker
import dev.screentrans.ui.choiceText
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.flow.dropWhile
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import screentrans.text.TermEdit
import java.io.File
import java.io.IOException
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Collections
import java.util.Locale
import java.util.WeakHashMap

/** What a settings change needs from the running app (engine / Live). */
enum class SettingsChange { STYLE, GAME, OCR, SCOPE, SUBTITLES }

private const val BACKUP_BUSY = "Lần sao lưu hoặc khôi phục trước chưa xong. Hãy đợi rồi thử lại."
private const val TERMS_UNREAD = "Chưa đọc được file thuật ngữ của game này. Hãy mở lại trang."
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

    /** A change was saved: apply it to the running engine / Live. */
    fun changed(change: SettingsChange)

    /** Something this host shows changed without a setting (download progress): draw it again. */
    fun refresh() {}
}

/**
 * The ⚙ settings and its screens (Khóa API, 📖 Thuật ngữ, 🧠 Model), the same in the floating panel and on the
 * app's start screen: this class saves, the [host] shows the panels and applies the changes.
 */
class SettingsScreens(private val context: Context, private val scope: CoroutineScope, private val host: SettingsHost) {
    companion object {
        const val REQ_BACKUP = 3
        const val REQ_RESTORE = 4
        const val REQ_SUBTITLES = 5
    }

    private val prefs = Prefs(context)
    private val repo = ProfileRepo(context)
    private val keyVault by lazy { KeyVault(context) }
    private val modelStore by lazy { AppEngine.store(context) }
    private var modelsPanel: ModelsPanel? = null
    private var modelsGame = ""       // the game the Model page was opened for
        get() = field.ifEmpty { host.gameId() }
    @Volatile private var manifest: List<ManifestModel>? = null
    private var modelBusy: String? = null
    // replaced, never changed: [read] looks at them on another thread
    @Volatile private var downloading: Map<String, Int> = emptyMap()  // "local/<id>" → percent (TranslatorCatalog keys)
    @Volatile private var failedDownloads: Set<String> = emptySet()
    private var deleteArmed: String? = null           // a model other games use: the second "Xóa" deletes it
    private var privateIds: Set<String> = emptySet()
    private var dataPanel: dev.screentrans.ui.DataPanel? = null
    private val subtitleStore by lazy { SubtitleStore(File(context.filesDir, "subtitles")) }
    private var subtitlesPanel: dev.screentrans.ui.SubtitlesPanel? = null
    private var subtitlesGame = ""  // empty in an Activity made anew (e.g. back from the file picker): the game now
        get() = field.ifEmpty { host.gameId() }
    private var subtitleListings: List<SubtitleListing>? = null  // null: being read
    private var subtitleMessage: String? = null
    private var subtitleListError: String? = null  // apart: it must not replace the result of an import
    private var subtitleBusy = false

    /** Open a page again by the name it was presented with (the Activity was made anew). */
    fun open(page: String) {
        when (page) {
            "terms" -> showTerms()
            "keys" -> showLlm()
            "models" -> showModels()
            "subtitles" -> showSubtitles()
            "data" -> showData()
            // a download ends with the Activity that started it: its page would wait forever
            "update" -> if (UpdateCenter.flow.phase in listOf("available", "ready")) showUpdate()
        }
    }

    fun profile(id: String = host.gameId()) = repo.getOrDefault(id, repo.label(id))

    fun values(p: Profile = profile()) = SettingsValues(
        readable = p.style == "classic", textScale = prefs.textScale,
        growLong = prefs.longText != "shrink", game = repo.nameOf(p),
        screenScope = p.scope == "screen",
        ocrScale = prefs.ocrScale, dim = prefs.dim,
    )

    /** What the app's own pages show of a game. */
    class GameView(val values: SettingsValues, val translator: PickerState,
                   /** Mode to its chosen OCR and the "Đang dùng: …" line. */
                   val ocr: Map<String, Pair<String, String>>, val needsRegion: Boolean)

    /** Reads the profile, the keys and the models of the phone: not for the main thread. */
    fun read(game: String): GameView {
        val p = profile(game)
        return GameView(values(p), pickerState(p),
            listOf(Profile.ONE_SHOT, Profile.LIVE).associateWith { ocrChoice(it, p) to ocrInUse(it, p) },
            needsRegion = p.scope != "screen" && p.regions.isEmpty())
    }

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

    fun showOcrChoices(anchor: View, mode: String) {
        val current = profile().ocrFor(mode)
        PopupMenu(context, anchor).apply {
            for (key in listOf("auto", "paddle", "mlkit")) {
                menu.add(choiceText(ocrLabel(key), "", key == current || (key == "auto" && current !in OCR_OPTIONS)))
                    .setOnMenuItemClickListener { setOcr(mode, key); true }
            }
            show()
        }
    }

    fun setOcr(mode: String, engine: String) {
        val p = profile()
        if (p.ocrFor(mode) == engine) return
        repo.change(p.id) { it.withChoice(mode, ocr = engine) }
        CaptureService.forgetUsed(mode)
        host.changed(SettingsChange.GAME)  // the engine reads with the game's choice (no reload)
    }

    private fun fellBack(mode: String): Map<String, Pair<String, String>> =
        CaptureService.inUse.value.fellBack.filterKeys { it.first == mode }.mapKeys { it.key.second }

    // ---- the game's one translator (rules: TranslatorSetup) ----------------------------------------
    private val usage by lazy { UsageStore(File(context.filesDir, "llm")) }
    private val pickers = Collections.newSetFromMap(WeakHashMap<TranslatorPicker, Boolean>())
    private val badges = Collections.newSetFromMap(WeakHashMap<TranslatorBadge, Boolean>())

    /** What this phone has now; only the keys of [providers] are looked up (each is decrypted). */
    private fun setup(providers: Collection<String> = NAMES.keys): TranslatorSetup {
        val installed = modelStore.installed().keys + AppEngine.MODEL_ID
        return TranslatorSetup(
            installed = installed,
            defaultModel = prefs.modelId.takeIf { it in installed } ?: AppEngine.MODEL_ID,  // deleted: the bundled one
            keys = providers.filter { it in NAMES && keyVault.has(it) }.toSet(), hasUrl = prefs.kaggleUrl.isNotBlank(),
            models = prefs.llmModels, last = prefs.lastTranslator, limitReached = !usage.allows(1, prefs.dailyLimit),
        )
    }

    /** What the engine is told to translate [p] with. */
    fun engineTranslator(p: Profile): Pair<ResolvedTranslator, LlmSettings> {
        val (provider, model) = p.translator()
        val resolved = setup(listOf(provider)).resolve(p.translator())
        return resolved to if (resolved.provider == "local") LlmSettings() else LlmSettings(
            model = model.ifBlank { prefs.llmModels[provider].orEmpty() }, url = if (provider == "kaggle") prefs.kaggleUrl else "",
            dailyLimit = prefs.dailyLimit, notes = p.llmNotes,
        )
    }

    /** Every translator of the phone with its status; "Đang dùng" at the one of [p]. */
    private fun catalog(setup: TranslatorSetup, p: Profile): List<CatalogItem> = TranslatorCatalog.build(modelRows(p), emptyList(),
        NAMES.map { (id, name) -> OnlineProvider(id, name, id in setup.keys, needsUrl = id == "kaggle", hasUrl = setup.hasUrl) },
        downloading, failedDownloads, setup.named(p.translator()))

    private fun pickerState(p: Profile = profile()): PickerState {
        val setup = setup()
        return setup.picker(p.id, catalog(setup, p), p.translator(), CaptureService.inUse.value.translator)
    }

    /** A picker / badge that follows the game's translator for as long as its screen lives. */
    fun translatorPicker(): TranslatorPicker = newPicker().also { it.render(pickerState()) }

    fun translatorBadge(): TranslatorBadge = newBadge().also { it.render(pickerState().status) }

    /** The same two, empty until the next [renderTranslator]. */
    fun newPicker(): TranslatorPicker = TranslatorPicker(context, ::chooseTranslator, onOpen = ::prefetchModels).also { pickers += it }

    fun newBadge(): TranslatorBadge = TranslatorBadge(context).also { badges += it }

    /** Something about the translator changed (a choice, a key, a download, a failure): every picker and badge shows it. */
    fun renderTranslator() {
        if (pickers.isNotEmpty() || badges.isNotEmpty()) renderTranslator(pickerState())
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
                if (provider in NAMES) showLlm(provider)
                else showModels(game, "Tải ${if (provider == "local") model else providerName(provider)} về rồi chọn lại để dùng.")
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

    fun setReadable(readable: Boolean) {
        repo.change(host.gameId()) { it.copy(style = if (readable) "classic" else "match") }
        host.changed(SettingsChange.STYLE)
    }

    fun stepTextScale(up: Boolean) {
        prefs.textScale = if (up) Layout.nextScale(prefs.textScale) else Layout.prevScale(prefs.textScale)
        host.changed(SettingsChange.STYLE)
    }

    /** The ⚙ panel: style, text size, long translations, OCR, then [tools] (the host's) and this class's screens. */
    fun settingsPanel(tools: List<PanelTile>, onClose: (() -> Unit)?): SettingsPanel {
        lateinit var panel: SettingsPanel
        panel = SettingsPanel(
            context, values(),
            onReadable = { readable ->
                setReadable(readable)
                panel.render(values())
            },
            onScale = { up ->
                stepTextScale(up)
                panel.render(values())
            },
            onDim = { up ->
                prefs.dim = if (up) Layout.nextDim(prefs.dim) else Layout.prevDim(prefs.dim)
                host.changed(SettingsChange.STYLE)
                panel.render(values())
            },
            onGrowLong = { growLong ->
                prefs.longText = if (growLong) "grow" else "shrink"
                host.changed(SettingsChange.STYLE)
                panel.render(values())
            },
            onOcrScale = { scale ->
                if (prefs.ocrScale != scale) {
                    prefs.ocrScale = scale
                    host.changed(SettingsChange.OCR)
                    panel.render(values())
                }
            },
            translator = translatorPicker(),
            onKeys = { showLlm() },
            onModels = { showModels() },
            tools = tools + listOf(
                PanelTile(R.drawable.ic_outline_terms, "Thuật ngữ", ::showTerms),
                PanelTile(R.drawable.ic_outline_data, "Dữ liệu", ::showData),
            ),
            updateTiles = updateTiles(),
            onClose = onClose,
        )
        settingsPanel = panel
        return panel
    }

    // ---- stable release update -----------------------------------------------------------------
    private var updatePanel: dev.screentrans.ui.UpdatePanel? = null

    /** Single update entry at the bottom of Settings; idle → manual check, otherwise existing update flow. */
    private fun updateTiles(): List<PanelTile> {
        val info = UpdateCenter.flow.info
        val label = if (info != null) "Cập nhật ${info.version}" else "Cập nhật"
        return listOf(PanelTile(R.drawable.ic_outline_update, label, ::showUpdate))
    }

    /** Shows the confirmation dialog first; after confirming, presents the download/install panel. */
    fun showUpdate() {
        val flow = UpdateCenter.flow
        if (flow.phase in listOf("available", "ready", "downloading")) {
            val info = flow.info ?: return

            // If already downloading or ready to install, skip confirmation and go straight to the panel
            if (flow.phase in listOf("downloading", "ready")) {
                showInstallPanel()
                return
            }

            val dialog = dev.screentrans.ui.UpdateDialog(context, info.version,
                onConfirm = ::confirmUpdate,
                onDefer = {
                    prefs.deferredReleaseVersion = info.version
                    host.dismiss()
                },
                notes = info.notes)
            host.present(dialog, focusable = false, page = "update")
            return
        }

        // idle: the tap is the manual check — run it and ask through the update it finds
        UpdateCenter.checkNow(context, scope, onUpToDate = {
            Toast.makeText(context, "Bạn đang dùng phiên bản mới nhất.", Toast.LENGTH_LONG).show()
            renderUpdate()
        }) { found ->
            renderUpdate()
            val dialog = dev.screentrans.ui.UpdateDialog(context, found.version,
                onConfirm = ::confirmUpdate,
                onDefer = {
                    prefs.deferredReleaseVersion = found.version
                    host.dismiss()
                },
                notes = found.notes)
            host.present(dialog, focusable = false, page = "update")
        }
    }

    /** "Cập nhật ngay": the progress panel, and the download starts at once (it used to need a second tap). */
    fun confirmUpdate() {
        showInstallPanel()
        UpdateCenter.download(context, scope, ::renderUpdate)
    }

    private var settingsPanel: SettingsPanel? = null

    /** Called from MainActivity after download/install panel actions. */
    fun renderUpdate() {
        updatePanel?.render(UpdateCenter.flow)
        settingsPanel?.renderUpdate(updateTiles())
    }

    /** Shows the install panel directly (called after user confirms in UpdateDialog). */
    fun showInstallPanel() {
        val panel = dev.screentrans.ui.UpdatePanel(context,
            onDownload = { UpdateCenter.download(context, scope, ::renderUpdate) },
            onInstall = { UpdateCenter.install(context) },
            onClose = host::dismiss)
        updatePanel = panel
        host.present(panel, focusable = false, page = "update")
        renderUpdate()
    }

    // ---- training data (📊 Dữ liệu) -----------------------------------------------------------
    /** 📊 Dữ liệu: the recording switch (default off) and sharing the two JSONL files by hand. */
    fun showData() {
        val panel = dev.screentrans.ui.DataPanel(context,
            onToggle = {
                prefs.savePairs = !prefs.savePairs
                renderData()
            },
            onShare = ::shareData,
            onBackup = ::backupData,
            onRestore = ::restoreData,
            onClose = host::dismiss)
        dataPanel = panel
        dataMessage = null
        host.present(panel, focusable = false, page = "data")
        renderData()
        dataState?.cancel()
        val state = AppBackup.runner(context).state
        val shown = state.value
        // only a change since now: a message about this page (such as "Đã hủy.") may come before the first value does
        dataState = scope.launch { state.dropWhile { it == shown }.collect { dataMessage = null; renderData() } }
    }

    private var dataMessage: String? = null  // null: how the last backup / restore went
    private var dataState: Job? = null

    private fun renderData() {
        val files = listOf("translations.jsonl", "corrections.jsonl").map { name ->
            val f = File(context.filesDir, name)
            name to if (f.isFile) f.length() else -1L
        }
        dataPanel?.render(prefs.savePairs, files, dataMessage ?: AppBackup.runner(context).state.value.message)
    }

    // ---- backup/restore (đổi chữ ký release, spec §7) --------------------------------------------
    // SAF needs an Activity: from the floating panel we point the user to the app's start screen.
    private fun backupData() {
        val activity = context as? Activity
        if (activity == null) {
            dataMessage = "Mở app ScreenTrans từ màn hình chính để sao lưu/khôi phục."
            renderData()
            return
        }
        if (AppBackup.runner(context).state.value.running) {
            dataMessage = BACKUP_BUSY
            renderData()
            return
        }
        val name = "screentrans-backup-${SimpleDateFormat("yyyyMMdd-HHmm", Locale.US).format(Date())}.zip"
        activity.startActivityForResult(Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "application/zip"
            putExtra(Intent.EXTRA_TITLE, name)
        }, REQ_BACKUP)
    }

    private fun restoreData() {
        val activity = context as? Activity
        if (activity == null) {
            dataMessage = "Mở app ScreenTrans từ màn hình chính để sao lưu/khôi phục."
            renderData()
            return
        }
        if (AppBackup.runner(context).state.value.running) {
            dataMessage = BACKUP_BUSY
            renderData()
            return
        }
        activity.startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "application/zip"
        }, REQ_RESTORE)
    }

    // ---- phụ đề dịch sẵn (spec 2026-12-22-prebuilt-subtitles): import / remove / download for the game ----------
    /** This game's subtitles in one line (home card). */
    fun subtitleSummary(): String = SubtitleStore.summary(subtitleStore.index(host.gameId())?.file)

    fun showSubtitles() {
        val id = host.gameId()
        subtitlesGame = id
        subtitleMessage = null
        subtitleBusy = false
        val panel = dev.screentrans.ui.SubtitlesPanel(context, repo.label(id), onImport = ::importSubtitles,
            onRemove = ::removeSubtitles, onRefresh = ::loadSubtitleList, onDownload = ::downloadSubtitles,
            onClose = { subtitlesPanel = null; host.dismiss() })
        subtitlesPanel = panel
        host.present(panel, focusable = false, page = "subtitles")
        loadSubtitleList()
    }

    private fun renderSubtitles() {
        val current = subtitleStore.index(subtitlesGame)?.file?.let { SubtitleStore.summary(it) }
        val message = listOfNotNull(subtitleMessage, subtitleListError).joinToString("\n").ifEmpty { null }
        subtitlesPanel?.render(current, subtitleListings, message, subtitleBusy)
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

    private fun attachSubtitles(f: SubtitleFile, how: String) {
        subtitleStore.save(subtitlesGame, f)
        subtitleMessage = "Đã gắn phụ đề $how: ${SubtitleStore.summary(f)}."
        host.changed(SettingsChange.SUBTITLES)
        renderSubtitles()
    }

    private fun downloadSubtitles(listing: SubtitleListing) {
        subtitleBusy = true
        subtitleMessage = "Đang tải ${listing.title}…"
        renderSubtitles()
        scope.launch {
            val result = withContext(Dispatchers.IO) { runCatching { SubtitleHub.download(listing, SubtitleHub.DEFAULT_REPO) } }
            subtitleBusy = false
            result.fold(onSuccess = { attachSubtitles(it, "từ Hugging Face") },
                onFailure = { subtitleMessage = it.message; renderSubtitles() })
        }
    }

    private fun removeSubtitles() {
        subtitleStore.remove(subtitlesGame)
        subtitleMessage = "Đã bỏ phụ đề của game này."
        host.changed(SettingsChange.SUBTITLES)
        renderSubtitles()
    }

    // SAF needs an Activity: from the floating panel we point the user to the app's start screen.
    private fun importSubtitles() {
        val activity = context as? Activity
        if (activity == null) {
            subtitleMessage = "Mở app ScreenTrans từ màn hình chính để nhập file phụ đề."
            renderSubtitles()
            return
        }
        activity.startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "*/*"
            putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("application/json", "text/plain", "application/octet-stream"))
        }, REQ_SUBTITLES)
    }

    private fun onSubtitleFile(uri: android.net.Uri?) {
        if (uri == null) {
            subtitleMessage = "Đã hủy."
            renderSubtitles()
            return
        }
        scope.launch {
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    val text = try {
                        context.contentResolver.openInputStream(uri)!!.use { it.readBytes().toString(Charsets.UTF_8) }
                    } catch (e: Exception) {
                        throw SubtitleError("File phụ đề không đọc được.")
                    }
                    SubtitleFile.parse(text)
                }
            }
            result.fold(onSuccess = { attachSubtitles(it, "từ file") },
                onFailure = { subtitleMessage = it.message; renderSubtitles() })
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

    /** "Khóa API": key, model, address and limit of the online translators ([provider] first), notes of the game. */
    fun showLlm(provider: String? = null) {
        val p = profile()
        val first = provider ?: p.translator().first.takeIf { it in NAMES } ?: prefs.lastTranslator[ONLINE]?.first
        val values = LlmValues(
            game = repo.label(p.id), engine = first.orEmpty(), savedKeys = NAMES.keys.filter { keyVault.has(it) }.toSet(),
            models = prefs.llmModels, kaggleUrl = prefs.kaggleUrl, dailyLimit = prefs.dailyLimit, usedToday = usage.used(),
            notes = p.llmNotes,
        )
        var notes = p.llmNotes  // what the file holds, as far as this page knows
        host.present(LlmPanel(context, values, onSave = { e ->
            if (e.deleteKey || (e.engine == "kaggle" && e.kaggleUrl != prefs.kaggleUrl)) CaptureService.stopSending(null)
            if (e.deleteKey) keyVault.set(e.engine, "")
            var all = true
            e.key?.let {  // encrypted (Android Keystore), never in prefs or logs
                all = keyVault.set(e.engine, it)
                if (!all) Toast.makeText(context, "Không lưu được key (Keystore lỗi).", Toast.LENGTH_LONG).show()
            }
            prefs.llmModels = dev.screentrans.core.ui.LlmPrefsLogic.models(prefs.llmModels, e.engine, e.model)
            if (e.engine == "kaggle") prefs.kaggleUrl = e.kaggleUrl
            prefs.dailyLimit = e.dailyLimit
            // the game the panel showed; notes the user did not touch may be defaults, shown while the file could not be read
            if (e.notes != notes) {
                if (repo.change(p.id) { it.copy(llmNotes = e.notes) }) notes = e.notes else all = false
            }
            translatorChanged()
            if (all) host.dismiss()  // else what is typed stays, to try again
        }, onClose = host::dismiss), focusable = true, page = "keys")
    }

    /** 📖 Thuật ngữ: the game's own glossary terms; saved to its file and sent to the engine at once. */
    fun showTerms() = host.present(termsPanel(onSaved = host::dismiss, onClose = host::dismiss), focusable = true, page = "terms")

    fun termsPanel(onSaved: () -> Unit, onClose: () -> Unit): TermsPanel {
        val id = host.gameId()
        fun tell(text: String) = Toast.makeText(context, text, Toast.LENGTH_LONG).show()
        val rows = try {
            repo.files.terms(id)
        } catch (e: IOException) {
            null
        }
        if (rows == null) tell(TERMS_UNREAD)
        return TermsPanel(context, repo.label(id), rows.orEmpty(), onSave = { edited ->
            if (rows == null) tell(TERMS_UNREAD)  // what the page shows are not the user's terms
            else try {
                repo.files.saveTerms(id, edited)
                host.changed(SettingsChange.GAME)  // reload the game's glossaries in the engine
                onSaved()
            } catch (e: IOException) {
                tell("Không lưu được thuật ngữ. Hãy thử lại.")
            }
        }, onClose = onClose)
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

    /** [message]: the note under the title (null keeps the last one). */
    private fun renderModels(message: String?) {
        if (message != null) modelsMessage = message
        modelsPanel?.let { panel ->
            val p = profile(modelsGame)
            panel.render(catalog(setup(), p), modelRows(p).associateBy { it.id }, modelBusy,
                listOf(modelsHint, modelsMessage).filter { it.isNotEmpty() }.joinToString("\n"))
        }
        renderTranslator()
    }

    /** Quản lý model: every translator in one list (spec 2026-12-22 §4), for [game]; the private list's token;
     * download / use / configure / delete. */
    fun showModels(game: String = host.gameId(), hint: String = "") {
        deleteArmed = null
        modelsGame = game
        modelsHint = hint
        val panel = ModelsPanel(context,
            onDownload = ::downloadModel,
            onUse = { item -> chooseTranslator(game, item.provider, item.model) },
            onDelete = ::deleteModel,
            onConfigure = ::showLlm,
            onClose = host::close,
            repo = prefs.privateModelsRepo,
            onSaveToken = { repo, token ->
                if (repo.isNotBlank()) prefs.privateModelsRepo = repo
                if (token.isNotEmpty() && !keyVault.set(HF_TOKEN, token)) {
                    renderModels("Không lưu được token (Android Keystore lỗi). Thử lại, hoặc khởi động lại máy.")
                } else {
                    loadModelLists()
                }
            },
            onDeleteToken = {
                keyVault.set(HF_TOKEN, "")
                loadModelLists()
            })
        modelsPanel = panel
        host.present(panel, focusable = true, page = "models")  // the token field needs the keyboard
        loadModelLists()
    }

    /** A model other games use is deleted on the second tap; they then use the default model (spec decision 2). */
    private fun deleteModel(r: ModelRow) {
        val users = repo.all().filter { it.translator() == ("local" to r.id) }
        if (users.isNotEmpty() && deleteArmed != r.id) {
            deleteArmed = r.id
            renderModels("${users.joinToString { repo.label(it.id) }} đang dùng ${r.label}: các game này sẽ dùng model mặc định. " +
                "Nhấn Xóa lần nữa để xóa.")
            return
        }
        deleteArmed = null
        modelStore.delete(r.id)
        host.changed(SettingsChange.GAME)  // a game using it falls back now
        renderModels("Đã xóa ${r.label}.")
        host.refresh()
    }

    /** The home page reads the published list too (its menu shows models not downloaded yet). */
    fun prefetchModels() {
        if (manifest == null) loadModelLists()
    }

    private var readingLists = false

    private fun loadModelLists() {
        modelsPanel?.setTokenSaved(keyVault.has(HF_TOKEN))
        renderModels("Đang đọc danh sách model…")
        if (readingLists) return
        readingLists = true
        scope.launch {
            val token = keyVault.key(HF_TOKEN).takeIf { it.isNotEmpty() }
            val repo = prefs.privateModelsRepo.trim()
            val publicList = withContext(Dispatchers.IO) { runCatching { modelStore.manifest() }.getOrNull() }
            val privateList = if (token == null || repo.isEmpty()) emptyList<ManifestModel>() else withContext(Dispatchers.IO) {
                runCatching { modelStore.manifest(ModelStore.privateManifestUrl(repo), token = token) }.getOrNull()
            }
            val (merged, ids) = ModelCatalog.refreshLists(manifest, privateIds, publicList, privateList)
            if (merged != null) manifest = merged  // offline: the remembered public rows stay
            privateIds = ids
            val notes = mutableListOf(if (publicList == null) "Không đọc được danh sách model trên mạng: chỉ hiện model trên máy."
                else "Model tải về nằm trong bộ nhớ của app. Đang tải thì vẫn đóng bảng này được.")
            if (privateList == null) notes.add(PRIVATE_FAILED)  // never the token, never the server's text
            readingLists = false
            renderModels(notes.joinToString("\n"))
            host.refresh()
        }
    }

    private fun downloadModel(r: ModelRow) {
        val m = manifest?.firstOrNull { it.id == r.id } ?: return
        if (modelBusy != null) return
        val key = "local/${r.id}"
        modelBusy = r.id
        downloading = downloading + (key to 0)
        failedDownloads = failedDownloads - key
        renderModels("Đang tải ${r.label}…")
        host.refresh()
        scope.launch {
            var shownAt = 0L
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    val token = if (r.id in privateIds) keyVault.key(HF_TOKEN) else null  // public: never the token
                    modelStore.download(m, token) { done, total ->
                        val now = SystemClock.uptimeMillis()
                        if (now - shownAt > 300) {
                            shownAt = now
                            val percent = (done * 100 / maxOf(total, 1L)).toInt()
                            scope.launch {
                                if (modelBusy == r.id) downloading = downloading + (key to percent)
                                renderModels("Đang tải ${r.label}: $percent%")
                                host.refresh()
                            }
                        }
                    }
                }
            }
            modelBusy = null
            downloading = downloading - key
            result.fold(
                onSuccess = {
                    host.changed(SettingsChange.GAME)  // a game that chose it uses it now
                    modelsHint = ""
                    renderModels("Đã tải ${r.label}.")
                },
                onFailure = {
                    failedDownloads = failedDownloads + key
                    renderModels("Không tải được: ${it.message}")
                },
            )
            host.refresh()
        }
    }
}
