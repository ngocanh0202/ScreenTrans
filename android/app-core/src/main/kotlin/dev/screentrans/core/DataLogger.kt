package dev.screentrans.core

import com.google.gson.JsonObject
import java.io.File
import java.io.IOException

/**
 * translations.jsonl + corrections.jsonl (training data for Phase 6), same fields as windows/app/datalog.py.
 * Nothing is written while [enabled] is false (the user's "Ghi dữ liệu dịch" setting, default off; read at call time).
 */
class DataLogger(private val dir: File, private val enabled: () -> Boolean) {
    @Synchronized
    fun logPair(game: String, model: String, source: String, translation: String) {
        if (!enabled()) return
        val row = JsonObject().apply {
            addProperty("source", source)
            addProperty("translation", translation)
            addProperty("model", model)
            addProperty("game", game)
        }
        append("translations.jsonl", row)
    }

    @Synchronized
    fun logCorrection(game: String, model: String, source: String, machine: String, corrected: String) {
        if (!enabled()) return
        val row = JsonObject().apply {
            addProperty("ts", System.currentTimeMillis() / 1000.0)
            addProperty("game", game)
            addProperty("model", model)
            addProperty("source", source)
            addProperty("machine", machine)
            addProperty("corrected", corrected)
        }
        append("corrections.jsonl", row)
    }

    private fun append(name: String, row: JsonObject) {
        try {
            dir.mkdirs()
            File(dir, name).appendText(row.toString() + "\n", Charsets.UTF_8)
        } catch (e: IOException) {
            // the disk is full: only training data is missing, the translation is there and must reach the user
        }
    }
}
