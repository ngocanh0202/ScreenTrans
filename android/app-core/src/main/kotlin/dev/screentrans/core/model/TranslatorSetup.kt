package dev.screentrans.core.model

import com.google.gson.Gson
import com.google.gson.JsonParser
import dev.screentrans.core.llm.DEFAULT_MODELS
import dev.screentrans.core.llm.NAMES
import dev.screentrans.core.llm.SUGGESTED_MODELS
import dev.screentrans.core.profile.Profile

/**
 * The translator used last of each kind ([OFFLINE] | [ONLINE]); (provider, model). [MARIAN]: the last Marian model, also
 * after another offline translator was chosen. Saved as JSON text in the settings.
 */
object LastTranslators {
    const val MARIAN = "local"

    /** Broken text, an unknown translator or one of the other kind is left out. */
    fun parse(text: String): Map<String, Pair<String, String>> {
        val root = runCatching { JsonParser.parseString(text) }.getOrNull()?.takeIf { it.isJsonObject } ?: return emptyMap()
        return buildMap {
            for ((kind, e) in root.asJsonObject.entrySet()) {
                val parts = e.takeIf { it.isJsonArray }?.asJsonArray
                    ?.map { v -> v.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString } ?: continue
                val provider = parts.getOrNull(0) ?: continue
                val model = parts.getOrNull(1) ?: continue
                if (parts.size == 2 && provider in Profile.PROVIDERS && (translatorKind(provider) == kind || (kind == MARIAN && provider == MARIAN))) put(kind, provider to model)
            }
        }
    }

    fun dump(last: Map<String, Pair<String, String>>): String = Gson().toJson(last.mapValues { listOf(it.value.first, it.value.second) })
}

/** What the engine said about the translator [name] of [game]: [fallback] works in its place because of [reason]. */
data class TranslatorFailure(val game: String, val name: String, val fallback: String, val reason: String)

/** What the engine is told to use: [provider] can be used now; [model]: the on-device one, chosen or standing in. */
data class ResolvedTranslator(val provider: String, val model: String)

/** The answer to a choice of the user. */
sealed interface TranslatorChoice {
    /** It is the game's translator already. */
    data object Same : TranslatorChoice

    /** It cannot be used yet: nothing changes, the place where it is made usable opens. */
    data class SetUp(val provider: String, val model: String) : TranslatorChoice

    data class Use(val provider: String, val model: String, val last: Map<String, Pair<String, String>>) : TranslatorChoice
}

/** What the translator picker shows for [game]. */
data class PickerState(
    val game: String,
    val kind: String,
    /** The translators of [kind]. */
    val rows: List<CatalogItem>,
    val currentLabel: String,
    /** Where each side of the switch leads. */
    val targets: Map<String, Pair<String, String>>,
    val status: TranslatorStatus,
    /** What else to know about the translator, "" for nothing. */
    val note: String = "",
)

/**
 * The rules of a game's one translator (shared/fixtures/translator_catalog/README.md, "Chọn bộ dịch"), over what this phone
 * has now. Same as `select_translator`, `_resolve`, `translator_status` and `_translator_view` in windows/app/main.py.
 */
data class TranslatorSetup(
    /** On-device models on the phone. */
    val installed: Set<String>,
    /** The app's default on-device model; always usable. */
    val defaultModel: String,
    /** Online translators with a saved key. */
    val keys: Set<String> = emptySet(),
    val hasUrl: Boolean = false,
    /** The app-wide model of each online translator, where the user typed one. */
    val models: Map<String, String> = emptyMap(),
    val last: Map<String, Pair<String, String>> = emptyMap(),
    /** Not one more character may be sent today. */
    val limitReached: Boolean = false,
    /** Offline translators of this phone other than the Marian models: why each cannot be used now, "" when it can. */
    val helpers: Map<String, String> = emptyMap(),
) {
    /** An online translator's app-wide model; "" when it has no such name (Custom server knows its own). */
    fun cloudModel(provider: String): String =
        models[provider]?.takeIf { it.isNotBlank() } ?: if (provider == "kaggle") "" else DEFAULT_MODELS[provider].orEmpty()

    /** The choice with its model spelled out where the profile leaves it to the app. */
    fun named(choice: Pair<String, String>): Pair<String, String> =
        choice.first to choice.second.ifEmpty { if (choice.first == "local") defaultModel else cloudModel(choice.first) }

    /** Why this translator cannot be used now, "" when it can. */
    fun unusable(choice: Pair<String, String>): String {
        val (provider, model) = choice
        return when {
            provider == "local" -> if (model.isEmpty() || model == defaultModel || model in installed) "" else NOT_DOWNLOADED
            translatorKind(provider) == OFFLINE -> helpers[provider] ?: WINDOWS_ONLY
            provider !in NAMES -> CANNOT_START  // Google Dịch: this app has no client for it, nothing is ever sent
            provider == "kaggle" && !hasUrl -> NO_ADDRESS
            provider !in keys -> NO_KEY
            else -> ""
        }
    }

    /** The on-device model that works in place of a translator that cannot: the one chosen last if it is here. */
    val fallbackModel: String
        get() = (last[LastTranslators.MARIAN] ?: last[OFFLINE])?.takeIf { it.first == "local" && it.second in installed }?.second ?: defaultModel

    fun resolve(choice: Pair<String, String>): ResolvedTranslator = when {
        unusable(choice).isNotEmpty() -> ResolvedTranslator("local", fallbackModel)
        choice.first == "local" -> ResolvedTranslator("local", named(choice).second)
        else -> ResolvedTranslator(choice.first, fallbackModel)
    }

    /** [failure]: what the engine reported last, of whatever game. */
    fun status(game: String, choice: Pair<String, String>, failure: TranslatorFailure? = null): TranslatorStatus {
        val kind = translatorKind(choice.first)
        val name = if (choice.first == "local") named(choice).second else providerName(choice.first)
        val known = unusable(choice).ifEmpty { if (kind == ONLINE && limitReached) DAILY_LIMIT else "" }
        if (known.isNotEmpty()) return TranslatorStatus(kind, name, fallbackModel, known)
        // the limit is over again (another day, a higher limit): that failure says nothing about now
        val lasting = failure?.takeIf { it.game == game && it.name == name && it.reason != DAILY_LIMIT }
        return if (lasting == null) TranslatorStatus(kind, name) else TranslatorStatus(kind, name, lasting.fallback, lasting.reason)
    }

    private fun rows(items: List<CatalogItem>, choice: Pair<String, String>): List<CatalogItem> =
        TranslatorCatalog.withModels(items, NAMES.keys.associateWith { listOf(cloudModel(it)) + SUGGESTED_MODELS[it].orEmpty() },
            named(choice))

    private fun targets(rows: List<CatalogItem>): Map<String, Pair<String, String>> {
        val offline = last[OFFLINE]?.takeIf { unusable(it).isEmpty() } ?: ("local" to "")
        val chosen = last[ONLINE]?.takeIf { it.first in NAMES }
        val others = rows.filter { it.group == ONLINE }
        val online = chosen?.takeIf { unusable(it).isEmpty() }
            ?: others.firstOrNull { it.ready }?.let { it.provider to it.model }
            ?: chosen ?: others.first().let { it.provider to it.model }
        return mapOf(OFFLINE to named(offline), ONLINE to named(online))
    }

    /** [items]: TranslatorCatalog.build with `named(choice)`. */
    fun picker(game: String, items: List<CatalogItem>, choice: Pair<String, String>, failure: TranslatorFailure? = null): PickerState {
        val all = rows(items, choice)
        val (provider, model) = named(choice)
        val kind = translatorKind(provider)
        val label = all.firstOrNull { it.provider == provider && it.model == model }?.label
            ?: if (provider == "local") model else providerName(provider)
        return PickerState(game, kind, all.filter { it.group == kind }, label, targets(all), status(game, choice, failure),
            if (provider == HyMt.PROVIDER && unusable(choice).isEmpty()) HyMt.liveNote(fallbackModel) else "")
    }

    /** The user chose [wanted] for a game that has [old]. */
    fun choose(old: Pair<String, String>, wanted: Pair<String, String>): TranslatorChoice {
        val (provider, model) = wanted
        // the app-wide model: the game keeps following it
        val choice = provider to if (translatorKind(provider) == ONLINE && model == cloudModel(provider)) "" else model
        return when {
            unusable(choice).isNotEmpty() -> TranslatorChoice.SetUp(provider, model)
            named(old) == named(choice) -> TranslatorChoice.Same
            else -> TranslatorChoice.Use(choice.first, choice.second,
                last + (translatorKind(old.first) to old) + (translatorKind(provider) to choice) +
                    listOf(old, choice).filter { it.first == "local" }.map { LastTranslators.MARIAN to it })
        }
    }
}
