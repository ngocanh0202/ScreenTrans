package dev.screentrans.engine

import android.content.Context
import android.graphics.Bitmap
import kotlinx.coroutines.runBlocking
import screentrans.text.Deskew
import screentrans.text.Line

/**
 * PaddleOCR (bundled PP-OCRv5 mobile det + rec, assets/ocr_models/): slower than ML Kit, better on small,
 * stylised and tilted text. Throws from the constructor when the models / OpenCV cannot load ([AppEngine] then
 * falls back to ML Kit). Call off the main thread.
 */
class PaddleOcr(context: Context) : IOcrEngine {
    private companion object {
        const val MIN_CONFIDENCE = 0.5f  // CTC average below this is mostly noise (icons, textures)
    }

    // the screen is ~2400 px long: the detector reads at most 1280 px on its longest side (PP-OCR mobile reads 960;
    // the SDK's default "min side >= 64" kept the full screen and took seconds per frame on a phone)
    private val config = com.paddle.ocr.PaddleOCRConfig(detLimitSideLen = 1280, detLimitType = "max")

    // create() is suspend in the SDK; this runs on the engine thread, so runBlocking is safe here
    private val ocr = runBlocking {
        com.paddle.ocr.PaddleOCR.create(
            context = context,
            config = config,
            engineConfig = com.paddle.ocr.EngineConfig(numThreads = 4),
            detModelAssetPath = "ocr_models/det/inference.onnx",
            recModelAssetPath = "ocr_models/rec/inference.onnx",
            recConfigAssetPath = "ocr_models/rec/inference.yml",
        )
    }

    private val lock = Any()  // Live OCR and one-shot jobs run on two threads: one image at a time

    override fun recognize(bitmap: Bitmap): List<Line> {
        if (bitmap.width < 8 || bitmap.height < 8) return emptyList()
        val result = synchronized(lock) { runBlocking { ocr.recognize(bitmap) } }
        return result.results.mapNotNull { r ->
            val text = r.text.trim()
            if (text.isEmpty() || r.confidence < MIN_CONFIDENCE) return@mapNotNull null
            val pts = r.box.points
            if (pts.size != 4) return@mapNotNull null
            val corners = pts.map { it.x to it.y }
            val angle = Deskew.angleOf(corners)
            if (kotlin.math.abs(angle) >= Deskew.STRAIGHT_DEG) {
                val box = Deskew.fromCorners(corners, angle)
                Line(text, box[0], box[1], box[2], box[3], angle)
            } else {
                val left = pts.minOf { it.x }
                val top = pts.minOf { it.y }
                Line(text, left, top, pts.maxOf { it.x } - left, pts.maxOf { it.y } - top)
            }
        }
    }

    override fun close() {
        runBlocking { ocr.release() }
    }
}
