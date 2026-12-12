package dev.screentrans.engine

import android.content.Context
import android.graphics.Bitmap
import dev.screentrans.core.EngineBundle
import dev.screentrans.core.ModelInstall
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

    private fun asset(context: Context, path: String) = context.assets.open(path).bufferedReader().readText()

    /** The models downloaded in Settings → Model. */
    fun store(context: Context) = dev.screentrans.core.model.ModelStore(File(context.filesDir, "models"))

    /** Built on the engine thread: the chosen model (downloaded) or the bundled one, ONNX, glossaries and OCR. */
    fun bundle(context: Context): EngineBundle<Bitmap> {
        val prefs = dev.screentrans.ui.Prefs(context)
        val chosen = prefs.modelId
        val downloaded = if (chosen != MODEL_ID) store(context).dirFor(chosen) else null  // deleted: the bundled one
        val modelDir = downloaded ?: ModelInstaller.install(context)
        val modelId = if (downloaded != null) chosen else MODEL_ID
        val mt = Translator(modelDir, threads = 2)
        val translator = SentenceTranslator { texts ->
            texts.map { text ->
                if (text.isBlank()) "" else splitLong(text, mt::countTokens).joinToString(" ") { mt.translate(it) }
            }
        }
        val games = context.assets.list("glossary/games").orEmpty().sorted().map { asset(context, "glossary/games/$it") }
        val glossary = Glossary.load(*(games + asset(context, "glossary/common.json")).toTypedArray())
        val common = asset(context, "glossary/common_words_en.txt").lines().map { it.trim().lowercase() }.toSet()
        // training data (📊 Dữ liệu, default off): fresh pairs -> filesDir/translations.jsonl, same fields as Windows
        val dataLogger = dev.screentrans.core.DataLogger(context.filesDir) { prefs.savePairs }
        val pipeline = Pipeline(translator, modelId, glossary, TranslationCache(5000), ProperNounTracker(common),
            pairLogger = { game, model, source, translation -> dataLogger.logPair(game, model, source, translation) })
        // OCR: PaddleOCR (PP-OCRv5) or ML Kit; Paddle that cannot load / keeps failing falls back to ML Kit
        var ocrNotice: String? = null
        val ocr: IOcrEngine = if (prefs.ocrEngine == "paddle") {
            try {
                FallbackOcr(PaddleOcr(context)) { MlKitOcr() }
            } catch (e: Throwable) {  // models / OpenCV missing: never leave the app without OCR
                android.util.Log.e("ScreenTrans", "PaddleOCR cannot start", e)
                ocrNotice = "PaddleOCR không chạy được trên máy này (${e.message ?: e.javaClass.simpleName}) — dùng ML Kit."
                MlKitOcr()
            }
        } else {
            MlKitOcr()
        }
        // remote LLM engines per game (Phase 5): keys from the Android Keystore, context / usage under filesDir/llm
        val llm = dev.screentrans.core.llm.LlmEngines(File(context.filesDir, "llm"), KeyVault(context), translator, modelId)
        return EngineBundle(
            ocr = { bitmap -> recognizeScaled(ocr, bitmap, prefs.ocrScale) },
            pipeline = pipeline, warmUp = { mt.translate("Hello.") },
            close = { ocr.close(); mt.close() },  // ONNX sessions + ML Kit are native memory
            llm = llm,
            notice = ocrNotice,
        )
    }
}
