package dev.screentrans.engine

import android.graphics.Bitmap
import com.google.android.gms.tasks.Tasks
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.latin.TextRecognizerOptions
import screentrans.text.Deskew
import screentrans.text.Line

/** ML Kit Latin text recognition (bundled model, no Play Services download). Call off the main thread. */
class MlKitOcr : IOcrEngine, AutoCloseable {
    private val recognizer = TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS)

    override fun close() = recognizer.close()

    override fun recognize(bitmap: Bitmap): List<Line> {
        val text = Tasks.await(recognizer.process(InputImage.fromBitmap(bitmap, 0)))
        return text.textBlocks.flatMap { block ->
            block.lines.mapNotNull { line ->
                val b = line.boundingBox ?: return@mapNotNull null
                val corners = line.cornerPoints?.takeIf { it.size == 4 }?.map { it.x.toFloat() to it.y.toFloat() }
                // the angle from the corners themselves: no dependence on how ML Kit signs Line.angle
                val angle = corners?.let(Deskew::angleOf) ?: 0f
                if (corners != null && kotlin.math.abs(angle) >= Deskew.STRAIGHT_DEG) {
                    // tilted text: the line's box in its straightened frame (see Deskew)
                    val box = Deskew.fromCorners(corners, angle)
                    Line(line.text, box[0], box[1], box[2], box[3], angle)
                } else {
                    Line(line.text, b.left.toFloat(), b.top.toFloat(), b.width().toFloat(), b.height().toFloat())
                }
            }
        }
    }
}
