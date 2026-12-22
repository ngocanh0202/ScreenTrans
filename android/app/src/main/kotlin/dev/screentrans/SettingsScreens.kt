package dev.screentrans

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.SystemClock
import android.view.View
import android.widget.PopupMenu
import android.widget.Toast
import dev.screentrans.core.Layout
import dev.screentrans.core.llm.DEFAULT_MODELS
import dev.screentrans.core.llm.NAMES
import dev.screentrans.core.llm.SUGGESTED_MODELS
import dev.screentrans.core.model.ManifestModel
import dev.screentrans.core.model.ModelCatalog
import dev.screentrans.core.model.ModelRow
import dev.screentrans.core.model.ModelStore
import dev.screentrans.core.ui.LlmPrefsLogic
import dev.screentrans.engine.AppEngine
import dev.screentrans.engine.KeyVault
import dev.screentrans.profile.ProfileRepo
import dev.screentrans.ui.LlmPanel
import dev.screentrans.ui.LlmValues
import dev.screentrans.ui.ModelsPanel
import dev.screentrans.ui.PanelTile
import dev.screentrans.ui.Prefs
import dev.screentrans.ui.SettingsPanel
import dev.screentrans.ui.SettingsValues
import dev.screentrans.ui.TermsPanel
import dev.screentrans.ui.addConnectionHeading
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
enum class SettingsChange { STYLE, GAME, MODEL, OCR, SCOPE }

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
}

/**
 * The ⚙ settings and its screens (🌐 Dịch bằng, 📖 Thuật ngữ, 🧠 Model), the same in the floating panel and on the
 * app's start screen: this class saves, the [host] shows the panels and applies the changes.
 */
class SettingsScreens(private val context: Context, private val scope: CoroutineScope, private val host: SettingsHost) {
    companion object {
        const val REQ_BACKUP = 3
        const val REQ_RESTORE = 4
    }

    private val prefs = Prefs(context)
    private val repo = ProfileRepo(context)
    private val keyVault by lazy { KeyVault(context) }
    private val modelStore by lazy { AppEngine.store(context) }
    private var modelsPanel: ModelsPanel? = null
    private var manifest: List<ManifestModel>? = null
    private var modelBusy: String? = null
    private var privateIds: Set<String> = emptySet()
    private var dataPanel: dev.screentrans.ui.DataPanel? = null

    fun profile(id: String = host.gameId()) = repo.getOrDefault(id, repo.label(id))

    fun values() = profile().let { p ->
        SettingsValues(
            readable = p.style == "classic", textScale = prefs.textScale,
            growLong = prefs.longText != "shrink", game = repo.label(p.id),
            ocrEngine = prefs.ocrEngine, translation = translationName(p.providerFor(dev.screentrans.core.profile.Profile.ONE_SHOT)), screenScope = p.scope == "screen",
            ocrScale = prefs.ocrScale,
        )
    }

    fun setScreenScope(screen: Boolean) {
        val p = profile()
        val newScope = if (screen) "screen" else "region"
        if (p.scope == newScope) return
        repo.save(p.copy(scope = newScope))
        host.changed(SettingsChange.SCOPE)
    }

    fun setOcr(engine: String) {
        if (engine == prefs.ocrEngine) return
        prefs.ocrEngine = engine
        host.changed(SettingsChange.OCR)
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
            onGrowLong = { growLong ->
                prefs.longText = if (growLong) "grow" else "shrink"
                host.changed(SettingsChange.STYLE)
                panel.render(values())
            },
            onOcrEngine = { engine ->
                setOcr(engine)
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

    fun showTranslationChoices(anchor: View) {
        val p = profile()
        val popup = PopupMenu(context, anchor)
        popup.menu.addConnectionHeading("Ngoại tuyến")
        localModels().forEach { (id, label) ->
            popup.menu.add(label).setOnMenuItemClickListener {
                val changedModel = prefs.modelId != id
                prefs.modelId = id
                repo.save(profile(p.id).withEngine("local"))
                host.changed(if (changedModel) SettingsChange.MODEL else SettingsChange.GAME)
                true
            }
        }
        popup.menu.addConnectionHeading("Trực tuyến")
        for ((engine, provider) in NAMES) {
            val selected = prefs.llmModels[engine] ?: DEFAULT_MODELS[engine].orEmpty()
            val choices = (listOf(selected) + SUGGESTED_MODELS[engine].orEmpty()).distinct()
            choices.forEach { model ->
                popup.menu.add(if (model.isBlank()) provider else "$provider · $model").setOnMenuItemClickListener {
                    if (!keyVault.has(engine)) {
                        showLlm(engine, model)
                    } else {
                        prefs.llmModels = LlmPrefsLogic.models(prefs.llmModels, engine, model)
                        repo.save(profile(p.id).copy(engine = engine))
                        host.changed(SettingsChange.GAME)
                    }
                    true
                }
            }
        }
        popup.show()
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

    /** The host Activity forwards its result; returns true when the request was ours. */
    fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?): Boolean {
        if (requestCode != REQ_BACKUP && requestCode != REQ_RESTORE) return false
        val uri = if (resultCode == Activity.RESULT_OK) data?.data else null
        if (uri == null) {
            dataMessage = "Đã hủy."
            renderData()
            return true
        }
        scope.launch {
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    if (requestCode == REQ_BACKUP) {
                        context.contentResolver.openOutputStream(uri)!!.use { backupStore().writeZip(it) }
                    } else {
                        context.contentResolver.openInputStream(uri)!!.use { backupStore().restore(it) }
                    }
                }
            }
            dataMessage = result.fold(
                onSuccess = {
                    if (requestCode == REQ_BACKUP) "Đã sao lưu. Giữ file zip này để khôi phục khi cài lại app."
                    else "Đã khôi phục xong — hãy đóng và mở lại app (khóa LLM cần nhập lại)."
                },
                onFailure = { "Lỗi: ${it.message}" },
            )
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
    fun showLlm(initialEngine: String? = null, initialModel: String? = null) {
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
            repo.save(profile(p.id).withEngine(e.engine).copy(llmNotes = e.notes))  // the game the panel showed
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

    private fun renderModels(message: String) {
        modelsPanel?.render(modelRows(), modelBusy, message)
    }

    /** 🧠 Model: the published models (Hugging Face), the private list (🔒, with the user's read-only token) and the
     * downloaded ones; download / use / delete. */
    fun showModels() {
        val panel = ModelsPanel(context,
            onDownload = { r -> downloadModel(r, use = false) },
            onUse = { r -> if (r.status == "missing") downloadModel(r, use = true) else useModel(r) },
            onDelete = { r ->
                modelStore.delete(r.id)
                renderModels("Đã xóa ${r.label}.")
            },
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

    private fun loadModelLists() {
        modelsPanel?.setTokenSaved(keyVault.has(HF_TOKEN))
        renderModels("Đang đọc danh sách model…")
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
            renderModels(notes.joinToString("\n"))
        }
    }

    private fun downloadModel(r: ModelRow, use: Boolean) {
        val m = manifest?.firstOrNull { it.id == r.id } ?: return
        if (modelBusy != null) return
        modelBusy = r.id
        renderModels("Đang tải ${r.label}…")
        scope.launch {
            var shownAt = 0L
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    val token = if (r.id in privateIds) keyVault.key(HF_TOKEN) else null  // public: never the token
                    modelStore.download(m, token) { done, total ->
                        val now = SystemClock.uptimeMillis()
                        if (now - shownAt > 300) {
                            shownAt = now
                            scope.launch { renderModels("Đang tải ${r.label}: ${done * 100 / maxOf(total, 1L)}%") }
                        }
                    }
                }
            }
            modelBusy = null
            result.fold(
                onSuccess = { if (use) useModel(r) else renderModels("Đã tải ${r.label}.") },
                onFailure = { renderModels("Không tải được: ${it.message}") },
            )
        }
    }

    private fun useModel(r: ModelRow) {
        prefs.modelId = r.id
        host.changed(SettingsChange.MODEL)  // the old model keeps translating until the new one is loaded
        renderModels("Đang chuyển sang ${r.label}…")
    }
}
