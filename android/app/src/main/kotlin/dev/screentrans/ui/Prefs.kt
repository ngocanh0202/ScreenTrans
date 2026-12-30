package dev.screentrans.ui

import android.content.Context
import dev.screentrans.core.RelRect

/** Remembered translation region (as fractions of the screen) and bubble position. */
class Prefs(context: Context) {
    private val sp = context.getSharedPreferences("screentrans", Context.MODE_PRIVATE)

    /** Translation regions; the old single "region" key is still read. */
    var regions: List<RelRect>
        get() = RelRect.parseList(sp.getString("regions", null) ?: sp.getString("region", null))
        set(value) = sp.edit().putString("regions", RelRect.serializeList(value)).remove("region").apply()

    /** Live scope: "screen" or "region" (default; the 4a modes dialogue/area become region). */
    var liveScope: String
        get() = sp.getString("live_scope", null).takeIf { it == "screen" } ?: "region"
        set(v) = sp.edit().putString("live_scope", v).apply()

    /** Game picked by hand in the bubble menu ("" = detect automatically). */
    var manualGame: String
        get() = sp.getString("manual_game", "") ?: ""
        set(v) = sp.edit().putString("manual_game", v).apply()

    /** The regions / Live mode above were moved into the default game profile (4b). */
    var profilesMigrated: Boolean
        get() = sp.getBoolean("profiles_migrated", false)
        set(v) = sp.edit().putBoolean("profiles_migrated", v).apply()

    /** Bubble panel mode: "once" (one press, one translation) or "live" (translate automatically). */
    var translateMode: String
        get() = sp.getString("translate_mode", "once") ?: "once"
        set(v) = sp.edit().putString("translate_mode", v).apply()

    /** Translation text size factor (settings "Cỡ chữ"): 0.8, 1, 1.25 or 1.5. */
    var textScale: Float
        get() = sp.getFloat("text_scale", 1f)
        set(v) = sp.edit().putFloat("text_scale", v).apply()

    /** Long translations: "grow" (extend the box downwards first) or "shrink" (smaller font only). */
    var longText: String
        get() = sp.getString("long_text", "grow") ?: "grow"
        set(v) = sp.edit().putString("long_text", v).apply()

    /** Background darkness of the "Dễ đọc" style (settings "Độ tối nền"; Live shows at most 80 %). */
    var dim: Float
        get() = sp.getFloat("dim", dev.screentrans.core.Layout.DEFAULT_DIM)
        set(v) = sp.edit().putFloat("dim", v).apply()

    var bubbleX: Int
        get() = sp.getInt("bubble_x", 0)
        set(v) = sp.edit().putInt("bubble_x", v).apply()

    var bubbleY: Int
        get() = sp.getInt("bubble_y", 400)
        set(v) = sp.edit().putInt("bubble_y", v).apply()

    /** Remote LLM model names chosen by the user (engine -> model); defaults are not stored. */
    var llmModels: Map<String, String>
        get() = try {
            com.google.gson.JsonParser.parseString(sp.getString("llm_models", "{}") ?: "{}").asJsonObject.entrySet()
                .filter { it.value.isJsonPrimitive }.associate { it.key to it.value.asString }
        } catch (e: Exception) {
            emptyMap()
        }
        set(v) = sp.edit().putString("llm_models", com.google.gson.Gson().toJson(v)).apply()

    /** The translator chosen last of each kind (offline / online): where the picker's switch leads back to. */
    var lastTranslator: Map<String, Pair<String, String>>
        get() = dev.screentrans.core.model.LastTranslators.parse(sp.getString("last_translator", "{}") ?: "{}")
        set(v) = sp.edit().putString("last_translator", dev.screentrans.core.model.LastTranslators.dump(v)).apply()

    /** The custom-server URL (training/kaggle_serve.ipynb). */
    var kaggleUrl: String
        get() = sp.getString("kaggle_url", "") ?: ""
        set(v) = sp.edit().putString("kaggle_url", v).apply()

    /** The private model list's Hugging Face repo (its token is in KeyVault as "hf", never here). */
    var privateModelsRepo: String
        get() = sp.getString("private_models_repo", "anhbui02/screentrans-models-private") ?: ""
        set(v) = sp.edit().putString("private_models_repo", v).apply()

    /**
     * The app-wide on-device model: games without one of their own use it, and it stands in for a translator that fails.
     * No longer a setting (each game chooses): an older build's value stays.
     */
    var modelId: String
        get() = sp.getString("model_id", "opus-mt-en-vi") ?: "opus-mt-en-vi"
        set(v) = sp.edit().putString("model_id", v).apply()

    /** OCR engine: "paddle" (default, PP-OCRv5, more accurate; falls back to ML Kit if it cannot run) or "mlkit" (fast). */
    var ocrEngine: String
        get() = sp.getString("ocr_engine", "paddle") ?: "paddle"
        set(v) = sp.edit().putString("ocr_engine", v).apply()

    var ocrScale: Float
        get() = sp.getFloat("ocr_scale", 1f)
        set(v) = sp.edit().putFloat("ocr_scale", v).apply()

    fun lastReleaseCheck(version: String): Long =
        if (sp.getString("release_check_version", null) == version) sp.getLong("release_check_time", 0L) else 0L

    fun recordReleaseCheck(version: String, now: Long) {
        sp.edit().putString("release_check_version", version).putLong("release_check_time", now).apply()
    }

    var deferredReleaseVersion: String?
        get() = sp.getString("deferred_release_version", null)
        set(v) = sp.edit().putString("deferred_release_version", v).apply()

    /** "📊 Dữ liệu": record translations.jsonl + corrections.jsonl for fine-tuning (default off, on-device only). */
    var savePairs: Boolean
        get() = sp.getBoolean("save_pairs", false)
        set(v) = sp.edit().putBoolean("save_pairs", v).apply()

    /** "Lưu lịch sử": keep translated sentences on the device. Change it with AppHistory.setSaving (the open store). */
    var saveHistory: Boolean
        get() = sp.getBoolean("save_history", true)
        set(v) = sp.edit().putBoolean("save_history", v).apply()

    /** The game translated last ("" = none yet), never the home screen. */
    var lastGame: String
        get() = sp.getString("last_game", "") ?: ""
        set(v) = sp.edit().putString("last_game", v).apply()

    /** Characters sent to remote engines per day. */
    var dailyLimit: Int
        get() = sp.getInt("llm_daily_limit", 50_000)
        set(v) = sp.edit().putInt("llm_daily_limit", v).apply()

    /** All settings are [values] now (a restore; types as in PrefsXml.parse). Waits for the disk; false: they are not saved. */
    fun replaceAll(values: Map<String, Any>): Boolean = sp.edit().clear().apply {
        for ((name, v) in values) when (v) {
            is String -> putString(name, v)
            is Int -> putInt(name, v)
            is Long -> putLong(name, v)
            is Float -> putFloat(name, v)
            is Boolean -> putBoolean(name, v)
            is Set<*> -> putStringSet(name, v.filterIsInstance<String>().toSet())
        }
    }.commit()

    /** Generic boolean read (for keys not yet promoted to typed properties). */
    fun getBoolean(key: String, default: Boolean) = sp.getBoolean(key, default)

    /** Raw editor for one-off writes used outside the typed API. */
    fun edit() = sp.edit()
}
