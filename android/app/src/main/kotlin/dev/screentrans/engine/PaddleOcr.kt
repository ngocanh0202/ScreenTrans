package dev.screentrans.engine

import android.content.Context
import android.graphics.Bitmap
import kotlinx.coroutines.runBlocking
import screentrans.text.Deskew
import screentrans.text.Line

/** PaddleOCR wrapper: uses bundled PP-OCRv5 models for Vietnamese + English recognition. */
class PaddleOcr(context: Context) : IOcrEngine, AutoCloseable {
    // create() is suspend in the SDK; bundle() runs on engine thread so runBlocking is safe here.
    // Models are in assets/ocr_models/ (det/ and rec/)
    private val ocr = runBlocking {
        com.paddle.ocr.PaddleOCR.create(
            context = context,
            config = com.paddle.ocr.PaddleOCRConfig(),
            engineConfig = com.paddle.ocr.EngineConfig(),
            detModelAssetPath = "ocr_models/det/inference.onnx",
            recModelAssetPath = "ocr_models/rec/inference.onnx",
            recConfigAssetPath = "ocr_models/rec/inference.yml",
        )
    }

    override fun recognize(bitmap: Bitmap): List<Line> {
        val result = runBlocking { ocr.recognize(bitmap) }
        return result.results.mapNotNull { r ->
            val text = r.text ?: return@mapNotNull null
            val pts = r.box.points
            if (pts.size != 4) return@mapNotNull null
            val corners = pts.map { it.x.toFloat() to it.y.toFloat() }
            val angle = Deskew.angleOf(corners)
            if (kotlin.math.abs(angle) >= Deskew.STRAIGHT_DEG) {
                val box2 = Deskew.fromCorners(corners, angle)
                Line(text, box2[0], box2[1], box2[2], box2[3], angle)
            } else {
                val left = pts.minOf { it.x.toFloat() }
                val top = pts.minOf { it.y.toFloat() }
                val width = pts.maxOf { it.x.toFloat() } - left
                val height = pts.maxOf { it.y.toFloat() } - top
                Line(text, left, top, width, height)
            }
        }
    }

    override fun close() {
        runBlocking { ocr.release() }
    }
}