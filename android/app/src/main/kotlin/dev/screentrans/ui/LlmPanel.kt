package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.text.InputType
import android.view.View
import dev.screentrans.R
import dev.screentrans.core.llm.DEFAULT_MODELS
import dev.screentrans.core.llm.NAMES
import dev.screentrans.core.llm.SUGGESTED_MODELS
import dev.screentrans.core.ui.Questions

/** What "Khóa API" shows: the app-wide settings of the online translators, [engine] first. */
data class LlmValues(
    val engine: String,
    val savedKeys: Set<String>,
    val models: Map<String, String>,
    val kaggleUrl: String,
    val dailyLimit: Int,
    val usedToday: Int,
)

/** What the user saved, for [engine]: [key] only when typed (null = unchanged). */
data class LlmEdit(
    val engine: String,
    val key: String?,
    val model: String,
    val kaggleUrl: String,
    val dailyLimit: Int,
)

/**
 * "Khóa API": what each online translator [Gemini | OpenAI | Claude | Custom server] needs: its key (a saved one is never
 * shown), model name, the address of Custom server, the daily limit. It never changes which translator the game uses
 * (TranslatorPicker). What is typed for one provider waits while another is shown; "Lưu" saves the one shown.
 */
@SuppressLint("ViewConstructor")
class LlmPanel(
    context: Context,
    private var v: LlmValues,
    /** When not all of it could be saved, everything typed stays. */
    private val onSave: (LlmEdit) -> SavedKeys,
    /** All that was typed is saved. */
    private val onAllSaved: () -> Unit,
    /** The key of the provider goes; then the values of now. */
    private val onDeleteKey: (provider: String, done: (LlmValues) -> Unit) -> Unit,
    onClose: (() -> Unit)?,
) : SettingsPage(context, "Khóa API", onClose), KeepsTyped {
    /** What came of "Lưu": the values of now, and [error] when not all of it could be saved. */
    class SavedKeys(val values: LlmValues, val error: String = "")

    private data class Draft(val key: String, val model: String, val url: String)
    private class Typed(val engine: String, val drafts: Map<String, Draft>, val limit: String)

    private var engine = ""
    private val drafts = mutableMapOf<String, Draft>()
    private val provider = ChoiceButton(context, "Nhà cung cấp") { pick(it) }
    private val key = context.textBox("").apply { typeNames(secret = true) }
    private val deleteButton = context.button("Xóa khóa đã lưu", R.drawable.ic_outline_delete) {
        val asked = engine
        askFirst(this, Questions.deleteKey(NAMES.getValue(asked))) { deleteKey(asked) }
    }
    private val model = context.textBox("Tên model").apply { typeNames() }
    private val modelChips = FlowLayout(context, context.space("s"))  // the provider's usual models: tap to fill (any name can be typed)
    private val url = context.textBox("https://….ngrok-free.app").apply {
        inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
    }
    private val urlRow = context.field("Địa chỉ Custom server", url)
    private val limit = context.textBox("Ký tự mỗi ngày").apply { inputType = InputType.TYPE_CLASS_NUMBER }
    private val used = note("")
    private val privacy = note("", ScreenTheme.warning)
    private val message = MessageLine(context)
    private val saveRow = context.saveRow(::save, ::undo)

    init {
        add(note("Bộ dịch trực tuyến cần khóa của bạn. Lưu khóa xong, chọn “Trực tuyến” ở nhóm Bộ dịch."), "xs")
        add(context.field("Nhà cung cấp", provider), "l")
        add(context.field("Khóa API / token", key))
        add(deleteButton, "s")
        add(context.field("Tên model", model, modelChips))
        add(urlRow)
        add(context.field("Giới hạn mỗi ngày", limit, used))
        add(privacy)
        add(message, "s")
        add(saveRow)
        for (box in listOf(key, model, url, limit)) box.whenTyped(::showSave)
        limit.setText(v.dailyLimit.toString())
        pick(v.engine.takeIf { it in NAMES } ?: NAMES.keys.first())
    }

    /** Show what [id] has, typed or saved. */
    fun pick(id: String) {
        if (engine == id) return
        if (engine in NAMES) drafts[engine] = draft()
        engine = id
        fill(drafts[id])
    }

    private fun fill(draft: Draft?) {
        key.setText(draft?.key.orEmpty())
        model.setText(draft?.model ?: savedModel(engine))
        url.setText(draft?.url ?: v.kaggleUrl)
        modelChips.removeAllViews()
        for (name in SUGGESTED_MODELS[engine].orEmpty()) modelChips.addView(suggestion(name))
        message.say("")
        show()
    }

    private fun suggestion(name: String): View = context.button(name) { model.setText(name) }.apply { textSize = 12f }

    private fun draft() = Draft(key.text.toString(), model.text.toString(), url.text.toString())

    private fun savedModel(id: String): String = v.models[id] ?: DEFAULT_MODELS[id] ?: ""

    private fun typedIn(id: String, d: Draft) =
        d.key.isNotBlank() || d.model.trim() != savedModel(id).trim() || (id == "kaggle" && d.url.trim() != v.kaggleUrl.trim())

    private fun limitTyped() = limit.text.toString() != v.dailyLimit.toString()

    override fun unsaved(): Boolean = limitTyped() || (drafts + (engine to draft())).any { (id, d) -> typedIn(id, d) }

    private fun showSave() = saveRow.enable(unsaved())

    private fun show() {
        showSave()
        val name = NAMES.getValue(engine)
        provider.show(NAMES.toList(), engine)
        urlRow.visibility = if (engine == "kaggle") VISIBLE else GONE
        val saved = engine in v.savedKeys
        key.hint = if (saved) "Đã lưu, nhập để thay" else "Dán khóa vào đây"
        deleteButton.visibility = if (saved) VISIBLE else GONE
        used.text = "Đã dùng hôm nay: ${"%,d".format(v.usedToday)} ký tự"
        privacy.text = "Chữ trong game sẽ được gửi tới $name để dịch (tính phí theo tài khoản của bạn). " +
            "Lỗi hoặc hết hạn mức thì tự dùng model trên máy."
    }

    private fun save() {
        val result = onSave(LlmEdit(
            engine = engine,
            key = key.text.toString().takeIf { it.isNotBlank() },
            model = model.text.toString().trim(),
            kaggleUrl = url.text.toString().trim(),
            dailyLimit = limit.text.toString().toIntOrNull()?.coerceAtLeast(1000) ?: v.dailyLimit,
        ))
        v = result.values
        if (result.error.isEmpty()) {
            drafts.remove(engine)
            limit.setText(v.dailyLimit.toString())
            fill(null)
            val others = drafts.filter { (id, d) -> typedIn(id, d) }.keys.joinToString { NAMES.getValue(it) }
            if (others.isEmpty()) onAllSaved()
            message.say(if (others.isEmpty()) "Đã lưu." else "Đã lưu. Chưa lưu: $others.", ScreenTheme.successText)
        } else {
            show()
            message.say(result.error, ScreenTheme.errorText)
        }
    }

    private fun deleteKey(asked: String) = onDeleteKey(asked) { now ->
        v = now
        show()
        val name = NAMES.getValue(asked)
        if (asked in now.savedKeys) message.say("Không xóa được khóa $name. Hãy thử lại.", ScreenTheme.errorText)
        else message.say("Đã xóa khóa $name.", ScreenTheme.successText)
    }

    private fun undo() {
        drafts.clear()
        limit.setText(v.dailyLimit.toString())
        fill(null)
    }

    override fun typed(): Any? = if (unsaved()) Typed(engine, drafts + (engine to draft()), limit.text.toString()) else null

    override fun typeAgain(before: Any): Boolean {
        if (before !is Typed) return true
        drafts.clear()
        drafts += before.drafts
        engine = before.engine
        limit.setText(before.limit)
        fill(drafts[engine])
        return true
    }
}
