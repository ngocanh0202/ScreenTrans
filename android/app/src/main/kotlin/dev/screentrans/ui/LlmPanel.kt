package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.drawable.GradientDrawable
import android.text.InputType
import android.view.Gravity
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.PopupMenu
import android.widget.ScrollView
import android.widget.TextView
import dev.screentrans.R
import dev.screentrans.core.llm.DEFAULT_MODELS
import dev.screentrans.core.llm.NAMES

/** What "Khóa API" shows: the app-wide settings of the online translators, [engine] first, and the game's notes. */
data class LlmValues(
    val game: String,
    val engine: String,
    val savedKeys: Set<String>,
    val models: Map<String, String>,
    val kaggleUrl: String,
    val dailyLimit: Int,
    val usedToday: Int,
    val notes: String,
)

/** What the user saved: [key] only when typed (null = unchanged), [deleteKey] for the shown engine. */
data class LlmEdit(
    val engine: String,
    val key: String?,
    val deleteKey: Boolean,
    val model: String,
    val kaggleUrl: String,
    val dailyLimit: Int,
    val notes: String,
)

/**
 * "Khóa API": what each online translator [Gemini | OpenAI | Claude | Custom server] needs: key (a saved key is never
 * shown), model name, Custom server URL, daily limit, characters used today, privacy warning, game notes. It never changes
 * which translator the game uses (TranslatorPicker). A focusable overlay (keyboard) that scrolls.
 */
@SuppressLint("ViewConstructor")
class LlmPanel(
    context: Context,
    private val v: LlmValues,
    private val onSave: (LlmEdit) -> Unit,
    private val onClose: () -> Unit,
) : LinearLayout(context), TypedPage {
    private var engine = ""
    private var deleteKey = false
    private val provider = context.dashboardButton("", icon = context.getDrawable(R.drawable.ic_outline_key)?.apply { setTint(ScreenTheme.primary) }) { chooseProvider() }
    private val key = field("Dán key / token vào đây",  // no keyboard suggestions / learning of the key
        InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS)
    private val deleteButton = context.dashboardButton("Xóa khóa", icon = context.getDrawable(R.drawable.ic_outline_delete)?.apply { setTint(ScreenTheme.text) }) { deleteKey = true; key.setText(""); show() }
    private val model = field("Tên model", InputType.TYPE_CLASS_TEXT)
    private val modelChips = FlowLayout(context)  // the provider's usual models: tap to fill (any name can be typed)
    private val url = field("https://….ngrok-free.app", InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI)
    private val limit = field("Ký tự mỗi ngày", InputType.TYPE_CLASS_NUMBER).apply { setText(v.dailyLimit.toString()) }
    private val privacy = TextView(context).apply { textSize = 12f; setTextColor(ScreenTheme.warning) }
    private val notes = field("Bối cảnh, nhân vật, cách xưng hô (vd: Vertin: nữ, gọi Sonetto là \"em\")",
        InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE).apply { setText(v.notes); minLines = 2 }
    private data class Draft(val key: String, val deleteKey: Boolean, val model: String, val url: String)
    private val drafts = mutableMapOf<String, Draft>()
    private var urlRow: android.view.View? = null

    init {
        orientation = VERTICAL
        background = ScreenTheme.panel(context)
        val pad = context.dp(12)
        setPadding(pad, pad, pad, pad)
        val body = LinearLayout(context).apply { orientation = VERTICAL }
        body.addView(context.dashboardLabel("Khóa API", 22f, bold = true))
        body.addDashboardItem(context.dashboardLabel(v.game, 13f, ScreenTheme.muted), 4)
        body.addDashboardCard("Nhà cung cấp").addDashboardItem(provider)
        val remoteCard = body.addDashboardCard("Cấu hình trực tuyến")
        fun row(label: String, view: android.view.View): android.view.View {
            val r = LinearLayout(context).apply {
                orientation = VERTICAL
                addView(caption(label))
                addView(view)
            }
            remoteCard.addDashboardItem(r)
            return r
        }
        row("Key / token", LinearLayout(context).apply {
            orientation = VERTICAL  // the box has its own row, its button goes under it
            addView(key)
            addView(deleteButton, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        })
        row("Tên model", LinearLayout(context).apply {
            orientation = VERTICAL
            addView(model)
            addView(modelChips)
        })
        urlRow = row("URL Custom server", url)
        row("Giới hạn mỗi ngày (đã dùng hôm nay: ${v.usedToday} ký tự)", limit)
        remoteCard.addDashboardItem(privacy)
        row("Ghi chú game cho LLM", notes)
        addView(ScrollView(context).apply { addView(body) }, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        addDashboardItem(context.dashboardRow(
            context.dashboardButton("Hủy", icon = context.getDrawable(R.drawable.ic_outline_close)?.apply { setTint(ScreenTheme.text) }, action = onClose),
            context.dashboardButton("Lưu", ScreenTheme.primary,
                icon = context.getDrawable(R.drawable.ic_outline_check)?.apply { setTint(ScreenTheme.textOn(ScreenTheme.primary)) }) { onSave(edit()) },
        ))
        pick(v.engine.takeIf { it in NAMES } ?: NAMES.keys.first())
    }

    private fun chooseProvider() {
        PopupMenu(context, provider).apply {
            NAMES.forEach { (id, label) ->
                menu.add(label).setOnMenuItemClickListener { pick(id); true }
            }
            show()
        }
    }

    private fun pick(id: String) {
        if (engine == id) return
        if (engine in NAMES) drafts[engine] = draft()
        engine = id
        val draft = drafts[id]
        key.setText(draft?.key.orEmpty())
        deleteKey = draft?.deleteKey ?: false
        model.setText(draft?.model ?: savedModel(id))
        val suggested = dev.screentrans.core.llm.SUGGESTED_MODELS[id].orEmpty()
        modelChips.removeAllViews()
        suggested.forEach { name -> modelChips.addView(suggestion(name) { model.setText(name) }) }
        url.setText(draft?.url ?: v.kaggleUrl)
        show()
    }

    private fun draft() = Draft(key.text.toString(), deleteKey, model.text.toString(), url.text.toString())

    private fun savedModel(id: String): String = v.models[id] ?: DEFAULT_MODELS[id] ?: ""

    override fun unsaved(): Boolean {
        val typed = drafts + (engine to draft())
        return limit.text.toString() != v.dailyLimit.toString() || notes.text.toString().trim() != v.notes.trim() ||
            typed.any { (id, d) ->
                d.key.isNotBlank() || d.deleteKey || d.model.trim() != savedModel(id).trim() || d.url.trim() != v.kaggleUrl.trim()
            }
    }

    private fun show() {
        val name = NAMES.getValue(engine)
        provider.text = name
        provider.contentDescription = "Chọn nhà cung cấp. $name"
        urlRow?.visibility = if (engine == "kaggle") VISIBLE else GONE
        val saved = engine in v.savedKeys && !deleteKey
        key.hint = if (saved) "•••• (đã lưu — nhập để thay)" else "Dán key / token vào đây"
        deleteButton.isEnabled = saved
        deleteButton.alpha = if (saved) 1f else 0.4f
        privacy.text = "Khi game dùng $name, chữ trong game được gửi tới $name để dịch (tính phí theo tài khoản của bạn). " +
            "Lỗi / hết hạn mức → dùng model trên máy."
    }

    private fun edit() = LlmEdit(
        engine = engine,
        key = key.text.toString().takeIf { it.isNotBlank() },
        deleteKey = deleteKey,
        model = model.text.toString().trim(),
        kaggleUrl = url.text.toString().trim(),
        dailyLimit = limit.text.toString().toIntOrNull()?.coerceAtLeast(1000) ?: v.dailyLimit,
        notes = notes.text.toString().trim(),
    )

    private fun field(hint: String, type: Int) = EditText(context).apply {
        this.hint = hint
        setHintTextColor(ScreenTheme.muted)
        setTextColor(ScreenTheme.text)
        inputType = type
    }

    private fun suggestion(label: String, action: () -> Unit) = TextView(context).apply {
        text = label
        textSize = 12f
        setTextColor(ScreenTheme.text)
        gravity = Gravity.CENTER
        minHeight = context.dp(48)
        minWidth = context.dp(48)
        setPadding(context.dp(12), context.dp(4), context.dp(12), context.dp(4))
        background = GradientDrawable().apply { setColor(ScreenTheme.elevated); cornerRadius = context.dp(6).toFloat() }
        setOnClickListener { action() }
    }

    private fun caption(t: String) = TextView(context).apply {
        text = t; textSize = 12f; setTextColor(ScreenTheme.muted); setPadding(0, context.dp(8), 0, context.dp(2))
    }

}
