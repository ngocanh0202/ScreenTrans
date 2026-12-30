package dev.screentrans.engine

import android.content.Context
import android.graphics.Bitmap
import dev.screentrans.core.EngineBundle
import dev.screentrans.core.ModelInstall
import dev.screentrans.core.OcrReader
import dev.screentrans.core.model.HyMt
import screentrans.mt.Translator
import screentrans.text.Deskew
import screentrans.text.Glossary
import screentrans.text.Line
import screentrans.text.Pipeline
import screentrans.text.ProperNounTracker
import screentrans.text.SentenceTranslator
import screentrans.text.TranslationCache
import screentrans.text.splitLong
import java.io.File

/** Copies assets/model/ to filesDir/model/ when the bundled VERSION differs from the installed one. */
object ModelInstaller {
    @Synchronized  // another source: the next engine starts while the one before may still copy
    fun install(context: Context): File {
        val bundled = context.assets.open("model/VERSION").bufferedReader().readText().trim()
        val dir = File(context.filesDir, "model")
        val versionFile = File(dir, "VERSION")
        val installed = if (versionFile.isFile) versionFile.readText().trim() else null
        if (!ModelInstall.needsCopy(installed, bundled)) return dir
        dir.deleteRecursively()
        dir.mkdirs()
        for (name in context.assets.list("model").orEmpty()) {
            if (name == "VERSION") continue
            val tmp = File(dir, "$name.part")
            context.assets.open("model/$name").use { input -> tmp.outputStream().use { input.copyTo(it) } }
            check(tmp.renameTo(File(dir, name))) { "cannot install $name" }
        }
        versionFile.writeText(bundled)  // last: a half-copied model is never marked as installed
        return dir
    }
}

object AppEngine {
    const val MODEL_ID = "opus-mt-en-vi"
    const val PADDLE = "PP-OCRv5"
    const val ML_KIT = "ML Kit"
    private const val KEEP_MODELS = 1  // on-device models loaded beside the default one (the game's)

    /** A downloaded model lies in a folder named after its version; the bundled one has a file that tells it. */
    private fun versionOf(dir: File) = File(dir, "VERSION").takeIf { it.isFile }?.readText()?.trim() ?: dir.name

    private fun marian(dir: File): Pair<Translator, SentenceTranslator> {
        val mt = Translator(dir, threads = 2)
        return mt to SentenceTranslator { texts ->
            texts.map { text -> if (text.isBlank()) "" else splitLong(text, mt::countTokens).joinToString(" ") { mt.translate(it) } }
        }
    }

    private fun asset(context: Context, path: String) = context.assets.open(path).bufferedReader().readText()

    /** The translations remembered for the next start: in no backup, and gone with the history. */
    fun remembered(context: Context) = File(context.noBackupFilesDir, "translations.cache")

    /** The models downloaded in Settings → Model. */
    fun store(context: Context) = dev.screentrans.core.model.ModelStore(File(context.filesDir, "models"))

    /** Built on the engine thread: the chosen model (downloaded) or the bundled one, ONNX, glossaries and OCR. */
    fun bundle(context: Context): EngineBundle<Bitmap> {
        val prefs = dev.screentrans.ui.Prefs(context)
        val chosen = prefs.modelId
        val downloaded = if (chosen != MODEL_ID) store(context).dirFor(chosen) else null  // deleted: the bundled one
        val modelDir = downloaded ?: ModelInstaller.install(context)
        val modelId = if (downloaded != null) chosen else MODEL_ID
        val (mt, translator) = marian(modelDir)
        // of what is loaded: a model that is updated keeps its id
        val versions = hashMapOf(modelId to versionOf(modelDir))
        val games = context.assets.list("glossary/games").orEmpty().sorted().map { asset(context, "glossary/games/$it") }
        val glossary = Glossary.load(*(games + asset(context, "glossary/common.json")).toTypedArray())
        val common = asset(context, "glossary/common_words_en.txt").lines().map { it.trim().lowercase() }.toSet()
        // training data (📊 Dữ liệu, default off): fresh pairs -> filesDir/translations.jsonl, same fields as Windows
        val dataLogger = dev.screentrans.core.DataLogger(context.filesDir) { prefs.savePairs }
        val pipeline = Pipeline(translator, modelId, glossary, TranslationCache(5000, remembered(context)) { prefs.saveHistory },
            ProperNounTracker(common), versionOf = { versions[it] ?: if (it == HyMt.MODEL_ID) HyMt.model.version else "0" },
            pairLogger = { game, model, source, translation -> dataLogger.logPair(game, model, source, translation) })
        // OCR per mode: PaddleOCR (PP-OCRv5) or ML Kit, each made once on first use; "auto" = the app setting.
        // Paddle that cannot load / keeps failing falls back to ML Kit, and the reader says so (EngineEvent.Fallback).
        var ocrNotice: String? = null
        val made = ArrayList<IOcrEngine>()
        val readers = HashMap<String, OcrReader<Bitmap>>()
        fun reader(name: String): OcrReader<Bitmap> = synchronized(readers) {
            val resolved = if (name == "paddle" || name == "mlkit") name else prefs.ocrEngine
            readers.getOrPut(resolved) {
                if (resolved == "paddle") {
                    try {
                        val ocr = FallbackOcr(PaddleOcr(context)) { MlKitOcr() }  // closes its ML Kit itself
                        synchronized(made) { made.add(ocr) }
                        OcrReader(PADDLE, { bitmap -> recognizeScaled(ocr, bitmap, prefs.ocrScale) },
                            label = { if (ocr.fellBack == null) PADDLE else ML_KIT }, reason = { ocr.fellBack })
                    } catch (e: Throwable) {  // models / OpenCV missing: never leave the app without OCR
                        android.util.Log.e("ScreenTrans", "PaddleOCR cannot start", e)
                        val why = "PaddleOCR không chạy được trên máy này (${e.message ?: e.javaClass.simpleName})"
                        ocrNotice = "$why — dùng ML Kit."
                        val kit = MlKitOcr().also { synchronized(made) { made.add(it) } }
                        OcrReader(PADDLE, { bitmap -> recognizeScaled(kit, bitmap, prefs.ocrScale) }, label = { ML_KIT }, reason = { why })
                    }
                } else {
                    val kit = MlKitOcr().also { synchronized(made) { made.add(it) } }
                    OcrReader(ML_KIT, { bitmap -> recognizeScaled(kit, bitmap, prefs.ocrScale) })
                }
            }
        }
        val default = reader("auto")
        // the downloaded model the game chose, beside the default one above
        val others = LinkedHashMap<String, Pair<Translator, SentenceTranslator>>(4, 0.75f, true)
        fun local(id: String): Pair<SentenceTranslator, String>? {
            others[id]?.let { return it.second to id }
            val dir = (if (id == MODEL_ID) ModelInstaller.install(context) else store(context).dirFor(id)) ?: return null
            val loaded = marian(dir)
            others[id] = loaded
            versions[id] = versionOf(dir)
            while (others.size > KEEP_MODELS) {  // the least recently chosen one: native memory back
                val oldest = others.keys.first()
                others.remove(oldest)?.first?.close()
            }
            return loaded.second to id
        }
        // remote LLM engines per game (Phase 5): keys from the Android Keystore, context / usage under filesDir/llm
        val llm = dev.screentrans.core.llm.LlmEngines(File(context.filesDir, "llm"), KeyVault(context))
        return EngineBundle(
            ocr = default.read,
            pipeline = pipeline, warmUp = { mt.translate("Hello.") },
            close = {  // ONNX sessions + ML Kit are native memory
                synchronized(made) { made.forEach { it.close() } }
                others.values.forEach { it.first.close() }
                mt.close()
            },
            llm = llm,
            helper = HyMtApp.helper(context),
            notice = ocrNotice,
            ocrFor = ::reader,
            localFor = ::local,
            keepLocal = { ids ->  // a model the game does not use any more gives its native memory back (spec decision 3)
                others.keys.filter { it !in ids }.forEach { id -> others.remove(id)?.first?.close() }
            },
        )
    }
}
