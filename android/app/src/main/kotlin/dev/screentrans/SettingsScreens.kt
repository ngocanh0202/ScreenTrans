package dev.screentrans

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.SystemClock
import android.view.View
import android.widget.PopupMenu
import android.widget.Toast
import dev.screentrans.core.Layout
import dev.screentrans.core.backup.BackupError
import dev.screentrans.core.backup.flushForBackup
import dev.screentrans.core.backup.restoreBackup
import dev.screentrans.core.llm.DEFAULT_MODELS
import dev.screentrans.core.llm.NAMES
import dev.screentrans.core.llm.SUGGESTED_MODELS
import dev.screentrans.core.model.CatalogItem
import dev.screentrans.core.model.InUse
import dev.screentrans.core.model.ManifestModel
import dev.screentrans.core.model.ModelCatalog
import dev.screentrans.core.model.ModelRow
import dev.screentrans.core.model.ModelStore
import dev.screentrans.core.model.OnlineProvider
import dev.screentrans.core.model.TranslatorCatalog
import dev.screentrans.core.profile.Profile
import dev.screentrans.core.subtitles.SubtitleError
import dev.screentrans.core.subtitles.SubtitleFile
import dev.screentrans.core.subtitles.SubtitleHub
import dev.screentrans.core.subtitles.SubtitleListing
import dev.screentrans.core.subtitles.SubtitleStore
import dev.screentrans.engine.AppEngine
import dev.screentrans.engine.KeyVault
import dev.screentrans.profile.ProfileRepo
import dev.screentrans.ui.LlmPanel
import dev.screentrans.ui.LlmValues
import dev.screentrans.ui.ModelsPanel
import dev.screentrans.ui.OCR_OPTIONS
import dev.screentrans.ui.PanelTile
import dev.screentrans.ui.Prefs
import dev.screentrans.ui.SettingsPanel
import dev.screentrans.ui.SettingsValues
import dev.screentrans.ui.TermsPanel
import dev.screentrans.ui.addConnectionHeading
import dev.screentrans.ui.choiceText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import screentrans.text.TermEdit
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** What a settings change needs from the running app (engine / Live). */
enum class SettingsChange { STYLE, GAME, MODEL, OCR, SCOPE, SUBTITLES }

private const val HF_TOKEN = "hf"  // KeyVault name of the private model list's read-only Hugging Face token
private const val PRIVATE_FAILED = "Không đọc được danh sách riêng tư (token sai / hết hạn / mất mạng)."

/** Where the settings screens are shown: the floating overlays (Controller) or the app's own screen (MainActivity). */
interface SettingsHost {
    /** Show [panel] instead of what this host shows now; [focusable]: it has text fields (keyboard). */
    fun present(panel: View, focusable: Boolean)

    fun dismiss()

    /** The game the settings are for. */
    fun gameId(): String

    /** A change was saved: apply it to the running engine / Live. */
    fun changed(change: SettingsChange)

    /** Something this host shows changed without a setting (download progress): draw it again. */
    fun refresh() {}
}

/**
 * The ⚙ settings and its screens (🌐 Dịch bằng, 📖 Thuật ngữ, 🧠 Model), the same in the floating panel and on the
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
    private var manifest: List<ManifestModel>? = null
    private var modelBusy: String? = null
    private val downloading = HashMap<String, Int>()  // "local/<id>" → percent (TranslatorCatalog keys)
    private val failedDownloads = HashSet<String>()
    private var deleteArmed: String? = null           // a model other games use: the second "Xóa" deletes it
    private var privateIds: Set<String> = emptySet()
    private var dataPanel: dev.screentrans.ui.DataPanel? = null
    private val subtitleStore by lazy { SubtitleStore(File(context.filesDir, "subtitles")) }
    private var subtitlesPanel: dev.screentrans.ui.SubtitlesPanel? = null
    private var subtitlesGame = ""  // empty in an Activity made anew (e.g. back from the file picker): the game now
        get() = field.ifEmpty { host.gameId() }
    private var subtitleListings: List<SubtitleListing>? = null  // null: being read
    private var subtitleMessage: String? = null
    private var subtitleBusy = false

    fun profile(id: String = host.gameId()) = repo.getOrDefault(id, repo.label(id))

    fun values() = profile().let { p ->
        SettingsValues(
            readable = p.style == "classic", textScale = prefs.textScale,
            growLong = prefs.longText != "shrink", game = repo.label(p.id),
            translation = translationName(p.providerFor(Profile.ONE_SHOT)), screenScope = p.scope == "screen",
            ocrScale = prefs.ocrScale, dim = prefs.dim,
        )
    }

    fun setScreenScope(screen: Boolean) {
        val p = profile()
        val newScope = if (screen) "screen" else "region"
        if (p.scope == newScope) return
        repo.save(p.copy(scope = newScope))
        host.changed(SettingsChange.SCOPE)
    }

    // ---- per-mode OCR and translator (home page, spec 2026-12-22 §3) ------------------------------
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

    fun ocrChoice(mode: String): String = ocrLabel(profile().ocrFor(mode))

    fun ocrInUse(mode: String): String {
        val chosen = if (ocrName(profile().ocrFor(mode)) == "paddle") AppEngine.PADDLE else AppEngine.ML_KIT
        val state = CaptureService.inUse.value
        val used = state.used[mode to "ocr"] ?: return InUse.line(ocrDisplay(chosen), null)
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
        repo.save(p.withChoice(mode, ocr = engine))
        CaptureService.forgetUsed(mode, "ocr")
        host.changed(SettingsChange.GAME)  // the engine reads with the game's choice (no reload)
    }

    private fun fellBack(mode: String): Map<String, Pair<String, String>> =
        CaptureService.inUse.value.fellBack.filterKeys { it.first == mode }.mapKeys { it.key.second }

    /** The on-device model the engine loads as everyone's default (a deleted download: the bundled one). */
    private fun defaultModelId(): String =
        prefs.modelId.takeIf { it == AppEngine.MODEL_ID || modelStore.dirFor(it) != null } ?: AppEngine.MODEL_ID

    /** A cloud provider's model when the game names none: the app-wide one of that mode (spec decision 1). */
    private fun globalModel(engine: String, mode: String): String =
        (if (mode == Profile.LIVE) prefs.llmLiveModels[engine]?.takeIf { it.isNotBlank() } else null)
            ?: prefs.llmModels[engine] ?: DEFAULT_MODELS[engine].orEmpty()

    /** (provider, model) [mode] of [p] uses: the local model id resolved, a cloud model "" = the app-wide one. */
    private fun choice(p: Profile, mode: String): Pair<String, String> {
        val provider = p.providerFor(mode)
        return provider to if (provider == "local") p.modelFor(mode).ifBlank { defaultModelId() } else p.modelFor(mode)
    }

    private fun onlineProviders(): List<OnlineProvider> = NAMES.map { (engine, name) ->
        OnlineProvider(engine, name, keyVault.has(engine), needsUrl = engine == "kaggle", hasUrl = prefs.kaggleUrl.isNotBlank())
    }

    /** Every translator of the phone with its status; [withUse]: "Đang dùng cho …" of the game being set. */
    private fun catalog(withUse: Boolean): List<CatalogItem> {
        val p = profile()
        val choices = if (withUse) mapOf(Profile.ONE_SHOT to choice(p, Profile.ONE_SHOT), Profile.LIVE to choice(p, Profile.LIVE)) else null
        return TranslatorCatalog.build(modelRows(), emptyList(), onlineProviders(), downloading, failedDownloads, choices)
    }

    private fun windowsOnly(provider: String) = when (provider) {
        "hy-mt" -> "Hy-MT"
        "firefox" -> "Firefox Translations"
        "google" -> "Google Dịch"
        else -> provider
    }

    fun translatorChoice(mode: String): String {
        val (provider, model) = choice(profile(), mode)
        return when {
            provider == "local" -> modelName(model)
            provider in NAMES -> NAMES.getValue(provider) + model.ifBlank { globalModel(provider, mode) }.let { if (it.isBlank()) "" else " · $it" }
            else -> windowsOnly(provider)
        }
    }

    /** The engine's label of a translator (a model id or a provider name), as the home page names it. */
    private fun translatorDisplay(label: String): String = if (label in NAMES.values) label else modelName(label)

    fun translatorInUse(mode: String): String {
        val (provider, model) = choice(profile(), mode)
        val used = CaptureService.inUse.value.used[mode to "translator"]
        if (provider !in Profile.ENGINES) {  // Windows-only: the engine runs the default model
            return InUse.line(translatorDisplay(used ?: defaultModelId()), "Chỉ có trên Windows")
        }
        val chosen = if (provider == "local") model else NAMES.getValue(provider)
        if (used != null) return InUse.line(translatorDisplay(used), InUse.reason(chosen, used, fellBack(mode)))
        val item = catalog(withUse = false).firstOrNull { it.provider == provider && (provider != "local" || it.model == model) }
            ?: CatalogItem("local", model, "offline", modelName(model), "missing", "")  // not in any list read yet
        val (shown, reason) = InUse.resolve(item, chosen, defaultModelId())
        return InUse.line(translatorDisplay(shown), reason)
    }

    /** What the engine will call [p]'s translator for [mode] (EngineEvent.Used), before it has run it. Any thread. */
    fun translatorLabel(p: Profile, mode: String): String {
        val (provider, model) = choice(p, mode)
        return when {
            provider == "local" -> model.takeIf { it == AppEngine.MODEL_ID || modelStore.dirFor(it) != null }
            else -> NAMES[provider]?.takeIf { keyVault.has(provider) && (provider != "kaggle" || prefs.kaggleUrl.isNotBlank()) }
        } ?: defaultModelId()
    }

    /** The home page's translator menu for [mode]: every catalog item under its group heading, with its status. */
    fun showTranslatorChoices(anchor: View, mode: String) {
        val game = host.gameId()
        val (provider, model) = choice(profile(game), mode)
        val items = catalog(withUse = false)
        val popup = PopupMenu(context, anchor)
        popup.menu.addConnectionHeading("Ngoại tuyến")
        items.filter { it.group == "offline" }.forEach { item ->
            popup.menu.add(choiceText(item.label, item.status, provider == "local" && item.model == model))
                .setOnMenuItemClickListener { chooseTranslator(game, mode, item, item.model); true }
        }
        popup.menu.addConnectionHeading("Trực tuyến")
        items.filter { it.group == "online" }.forEach { item ->
            val global = globalModel(item.provider, mode)
            val current = model.ifBlank { global }
            (listOf(global) + SUGGESTED_MODELS[item.provider].orEmpty()).distinct().forEach { m ->
                val label = if (m.isBlank()) item.label else "${item.label} · $m"
                popup.menu.add(choiceText(label, item.status, provider == item.provider && current == m))
                    .setOnMenuItemClickListener { chooseTranslator(game, mode, item, m); true }
            }
        }
        if (manifest == null) loadModelLists()  // the published models join the menu next time
        popup.show()
    }

    /**
     * [game]'s [mode] translates with [item] ([model]: a Marian id, or a cloud model). Saved at once; a model not on the
     * phone is downloaded (the mode uses the default meanwhile), a provider without key / server opens its page.
     */
    private fun chooseTranslator(game: String, mode: String, item: CatalogItem, model: String) {
        val stored = if (item.provider == "local") model.takeUnless { it == defaultModelId() }.orEmpty()
            else model.takeUnless { it == globalModel(item.provider, mode) }.orEmpty()  // "" follows the app-wide one
        repo.save(profile(game).withChoice(mode, provider = item.provider, model = stored))
        CaptureService.forgetUsed(mode, "translator")
        host.changed(SettingsChange.GAME)
        when (item.state) {
            "missing", "failed" -> modelRows().firstOrNull { it.id == item.model }?.let(::downloadModel)
            "no_key", "no_url" -> showLlm(item.provider, model.ifBlank { null }, mode)
        }
        renderModels(null)
    }

    /** The ⚙ panel: style, text size, long translations, OCR, then [tools] (the host's) and this class's screens. */
    fun settingsPanel(tools: List<PanelTile>, onClose: (() -> Unit)?): SettingsPanel {
        lateinit var panel: SettingsPanel
        panel = SettingsPanel(
            context, values(),
            onReadable = { readable ->
                repo.save(profile().copy(style = if (readable) "classic" else "match"))
                host.changed(SettingsChange.STYLE)
                panel.render(values())
            },
            onScale = { up ->
                prefs.textScale = if (up) Layout.nextScale(prefs.textScale) else Layout.prevScale(prefs.textScale)
                host.changed(SettingsChange.STYLE)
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
            onTranslation = ::showLlm,
            onModels = ::showModels,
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

    /** An on-device model's short name ("opus-mt", "ScreenTrans", or a downloaded model's id). */
    private fun modelName(id: String): String = when (id) {
        AppEngine.MODEL_ID -> "opus-mt"
        "screentrans-en-vi" -> "ScreenTrans"
        else -> id
    }

    /** The models on the phone: the bundled one, then the downloaded ones. */
    private fun localModels(): List<Pair<String, String>> =
        (listOf(AppEngine.MODEL_ID) + modelStore.installed().keys.filter { it != AppEngine.MODEL_ID }).map { it to modelName(it) }

    private fun translationName(engine: String): String {
        val provider = NAMES[engine] ?: return "Ngoại tuyến · ${modelName(prefs.modelId)}"
        val model = prefs.llmModels[engine] ?: DEFAULT_MODELS[engine].orEmpty()
        return if (model.isEmpty()) provider else "$provider · $model"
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
            host.present(dialog, focusable = false)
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
            host.present(dialog, focusable = false)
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
        host.present(panel, focusable = false)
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
        host.present(panel, focusable = false)
        renderData()
    }

    private var dataMessage: String? = null

    private fun renderData() {
        val files = listOf("translations.jsonl", "corrections.jsonl").map { name ->
            val f = File(context.filesDir, name)
            name to if (f.isFile) f.length() else -1L
        }
        dataPanel?.render(prefs.savePairs, files, dataMessage)
    }

    // ---- backup/restore (đổi chữ ký release, spec §7) --------------------------------------------
    // SAF needs an Activity: from the floating panel we point the user to the app's start screen.
    private fun backupStore() = dev.screentrans.core.backup.Backup(
        context.filesDir, File(context.filesDir.parentFile, "shared_prefs/screentrans.xml"))

    private fun backupData() {
        val activity = context as? Activity
        if (activity == null) {
            dataMessage = "Mở app ScreenTrans từ màn hình chính để sao lưu/khôi phục."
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
        host.present(panel, focusable = false)
        loadSubtitleList()
    }

    private fun renderSubtitles() {
        val current = subtitleStore.index(subtitlesGame)?.file?.let { SubtitleStore.summary(it) }
        subtitlesPanel?.render(current, subtitleListings, subtitleMessage, subtitleBusy)
    }

    private fun loadSubtitleList() {
        subtitleListings = null
        renderSubtitles()
        scope.launch {
            val result = withContext(Dispatchers.IO) { runCatching { SubtitleHub.fetchIndex(SubtitleHub.DEFAULT_REPO) } }
            subtitleListings = result.getOrDefault(emptyList())
            result.exceptionOrNull()?.let { subtitleMessage = it.message }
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
        scope.launch {
            dataMessage = try {
                if (requestCode == REQ_BACKUP) {
                    withContext(AppHistory.dispatcher) { flushForBackup(AppHistory.store(context)) }
                    withContext(Dispatchers.IO) { context.contentResolver.openOutputStream(uri)!!.use { backupStore().writeZip(it) } }
                    "Đã sao lưu. Giữ file zip này để khôi phục khi cài lại app."
                } else {
                    // read first: the history waits while its files are replaced, and the zip may come from the network
                    val zip = withContext(Dispatchers.IO) { context.contentResolver.openInputStream(uri)!!.use { it.readBytes() } }
                    withContext(AppHistory.dispatcher) { restoreBackup(AppHistory.store(context), backupStore(), zip.inputStream()) }
                    "Đã khôi phục xong — hãy đóng và mở lại app (khóa LLM cần nhập lại)."
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: BackupError) {
                "Lỗi: ${e.message}"
            } catch (e: Throwable) {  // not its message: it can hold a file name, which can be a game
                if (requestCode == REQ_BACKUP) "Lỗi: không sao lưu được." else "Lỗi: không khôi phục được."
            }
            renderData()
        }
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

    /** 🌐 Dịch bằng: the game's engine (on-device or a remote LLM), key, model, limit, notes. */
    /** [mode]: opened for one mode, saving sets only its translator; [choose] false (Cấu hình…): key / models only. */
    fun showLlm(initialEngine: String? = null, initialModel: String? = null, mode: String? = null, choose: Boolean = true) {
        val p = profile()
        val values = LlmValues(
            game = repo.label(p.id), engine = initialEngine ?: p.engine,
            savedKeys = dev.screentrans.core.llm.NAMES.keys.filter { keyVault.has(it) }.toSet(),
            models = if (initialEngine != null && initialModel != null) prefs.llmModels + (initialEngine to initialModel)
                else prefs.llmModels,
            liveModels = prefs.llmLiveModels, kaggleUrl = prefs.kaggleUrl, dailyLimit = prefs.dailyLimit,
            usedToday = dev.screentrans.core.llm.UsageStore(File(context.filesDir, "llm")).used(),
            notes = p.llmNotes, localModelId = prefs.modelId,
        )
        host.present(LlmPanel(context, values, onSave = { e ->
            if (e.deleteKey) keyVault.set(e.engine, "")
            e.key?.let {  // encrypted (Android Keystore), never in prefs or logs
                if (!keyVault.set(e.engine, it)) Toast.makeText(context, "Không lưu được key (Keystore lỗi).", Toast.LENGTH_LONG).show()
            }
            if (e.engine in dev.screentrans.core.llm.NAMES) {
                prefs.llmModels = dev.screentrans.core.ui.LlmPrefsLogic.models(prefs.llmModels, e.engine, e.model)
                prefs.llmLiveModels = dev.screentrans.core.ui.LlmPrefsLogic.liveModels(prefs.llmLiveModels, e.engine, e.liveModel, prefs.llmModels)
            }
            if (e.engine == "kaggle") prefs.kaggleUrl = e.kaggleUrl
            prefs.dailyLimit = e.dailyLimit
            // opened for one mode (its menu / Quản lý model): only that mode; from Cài đặt: the whole game
            val saved = when {
                !choose -> profile(p.id)
                mode != null -> profile(p.id).withChoice(mode, provider = e.engine)
                else -> profile(p.id).withEngine(e.engine)
            }
            repo.save(saved.copy(llmNotes = e.notes))  // the game the panel showed
            if (e.localModelId.isNotEmpty() && e.localModelId != prefs.modelId) {
                prefs.modelId = e.localModelId
                host.changed(SettingsChange.MODEL)  // reloads the model, then sends the game again
            } else {
                host.changed(SettingsChange.GAME)  // send the game (with its engine) to the engine again
            }
            host.dismiss()
        }, onClose = host::dismiss, onMoreModels = ::showModels,
            localModels = ::localModels, installedModel = { prefs.modelId }), focusable = true)
    }

    /** 📖 Thuật ngữ: the game's own glossary terms; saved to its file and sent to the engine at once. */
    fun showTerms() {
        val id = host.gameId()
        val file = repo.userGlossary(id)
        var rows = emptyList<TermEdit.Row>()
        if (file.isFile) {
            val parsed = runCatching { TermEdit.parse(file.readText()) }.getOrNull()
            if (parsed == null) {  // keep the broken file for the user, start a new one
                file.renameTo(File(file.path + ".bad"))
                Toast.makeText(context, "File thuật ngữ hỏng, đã đổi tên thành ${file.name}.bad.", Toast.LENGTH_LONG).show()
            } else rows = parsed
        }
        host.present(TermsPanel(context, repo.label(id), rows, onSave = { edited ->
            repo.saveTerms(id, edited)
            host.changed(SettingsChange.GAME)  // reload the game's glossaries in the engine
            host.dismiss()
        }, onClose = host::dismiss), focusable = true)
    }

    // ---- models ---------------------------------------------------------------------------------
    private fun modelRows(): List<ModelRow> {
        // the bundled model is updated with the app: never shown as "Có bản mới"
        val bundledVersion = manifest?.firstOrNull { it.id == AppEngine.MODEL_ID }?.version ?: "app"
        return ModelCatalog.rows(manifest.orEmpty(), modelStore.installed(), mapOf(AppEngine.MODEL_ID to bundledVersion), prefs.modelId)
    }

    private var modelsMessage = ""

    /** [message]: the note under the title (null keeps the last one). */
    private fun renderModels(message: String?) {
        if (message != null) modelsMessage = message
        val rows = modelRows()
        modelsPanel?.render(catalog(withUse = true), rows.associateBy { it.id }, modelBusy, modelsMessage)
    }

    /** Quản lý model: every translator in one list (spec 2026-12-22 §4), for the game being set; the private list's
     * token; download / use for a mode / configure / delete. */
    fun showModels() {
        deleteArmed = null
        val panel = ModelsPanel(context,
            onDownload = ::downloadModel,
            onUse = { item, mode -> chooseTranslator(host.gameId(), mode, item, if (item.provider == "local") item.model else "") },
            onDelete = ::deleteModel,
            onConfigure = { provider -> showLlm(provider, choose = false) },
            onClose = host::dismiss,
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
        host.present(panel, focusable = true)  // the token field needs the keyboard
        loadModelLists()
    }

    /** A model other games use is deleted on the second tap; they then use the default model (spec decision 2). */
    private fun deleteModel(r: ModelRow) {
        val users = repo.all().filter { p ->
            listOf(Profile.ONE_SHOT, Profile.LIVE).any { m -> p.providerFor(m) == "local" && p.modelFor(m) == r.id }
        }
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
        downloading[key] = 0
        failedDownloads.remove(key)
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
                                if (modelBusy == r.id) downloading[key] = percent
                                renderModels("Đang tải ${r.label}: $percent%")
                                host.refresh()
                            }
                        }
                    }
                }
            }
            modelBusy = null
            downloading.remove(key)
            result.fold(
                onSuccess = {
                    host.changed(SettingsChange.GAME)  // a mode that chose it uses it now
                    renderModels("Đã tải ${r.label}.")
                },
                onFailure = {
                    failedDownloads.add(key)
                    renderModels("Không tải được: ${it.message}")
                },
            )
            host.refresh()
        }
    }
}
