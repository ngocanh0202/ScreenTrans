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

/** What "Dịch bằng" shows: the game's engine and notes, the app-wide remote settings. */
data class LlmValues(
    val game: String,
    val engine: String,
    val savedKeys: Set<String>,
    val models: Map<String, String>,
    val liveModels: Map<String, String>,
    val kaggleUrl: String,
    val dailyLimit: Int,
    val usedToday: Int,
    val notes: String,
    val localModelId: String = "",
)

/** What the user saved: [key] only when typed (null = unchanged), [deleteKey] for the shown engine. */
data class LlmEdit(
    val engine: String,
    val key: String?,
    val deleteKey: Boolean,
    val model: String,
    val liveModel: String,
    val kaggleUrl: String,
    val dailyLimit: Int,
    val notes: String,
    val localModelId: String = "",  // the on-device model chosen under "Máy"
)

/**
 * "🌐 Dịch bằng" (Phase 5): the game's translation engine [Máy | Gemini | OpenAI | Claude | Custom server], key (a saved
 * key is never shown), model name, Custom server URL, daily limit, characters used today, privacy warning, game notes.
 * A focusable overlay (keyboard) that scrolls. Same fields as the Windows settings window.
 */
@SuppressLint("ViewConstructor")
class LlmPanel(
    context: Context,
    private val v: LlmValues,
    private val onSave: (LlmEdit) -> Unit,
    private val onClose: () -> Unit,
    private val onMoreModels: () -> Unit,
    private val localModels: () -> List<Pair<String, String>>,
    private val installedModel: () -> String,
) : LinearLayout(context) {
    private val accent = ScreenTheme.primary
    private val idle = ScreenTheme.elevated
    private var engine = ""
    private var deleteKey = false
    private val provider = context.dashboardButton("", icon = context.getDrawable(R.drawable.ic_outline_translate)?.apply { setTint(ScreenTheme.primary) }) { chooseProvider() }
    private val key = field("Dán key / token vào đây",  // no keyboard suggestions / learning of the key
        InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS)
    private val deleteButton = context.dashboardButton("Xóa khóa", icon = context.getDrawable(R.drawable.ic_outline_delete)?.apply { setTint(ScreenTheme.text) }) { deleteKey = true; key.setText(""); show() }
    private val model = field("Tên model", InputType.TYPE_CLASS_TEXT)
    private val liveModel = field("Để trống: dùng model ở trên", InputType.TYPE_CLASS_TEXT)
    private val modelChips = FlowLayout(context)  // the provider's usual models: tap to fill (any name can be typed)
    private val liveChips = FlowLayout(context)
    private val url = field("https://….ngrok-free.app", InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI)
    private val limit = field("Ký tự mỗi ngày", InputType.TYPE_CLASS_NUMBER).apply { setText(v.dailyLimit.toString()) }
    private val privacy = TextView(context).apply { textSize = 12f; setTextColor(ScreenTheme.warning) }
    private val notes = field("Bối cảnh, nhân vật, cách xưng hô (vd: Vertin: nữ, gọi Sonetto là \"em\")",
        InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE).apply { setText(v.notes); minLines = 2 }
    private var localId = v.localModelId
    private var savedLocalId = v.localModelId
    private val localChips = FlowLayout(context)  // the on-device models: tap to choose, "+ Tải thêm…" opens 🧠 Model
    private lateinit var localCard: LinearLayout
    private lateinit var remoteCard: LinearLayout
    private data class Draft(val key: String, val deleteKey: Boolean, val model: String, val liveModel: String, val url: String)
    private val drafts = mutableMapOf<String, Draft>()
    private var urlRow: android.view.View? = null

    init {
        orientation = VERTICAL
        background = ScreenTheme.panel(context)
        val pad = context.dp(12)
        setPadding(pad, pad, pad, pad)
        val body = LinearLayout(context).apply { orientation = VERTICAL }
        body.addView(context.dashboardLabel("Bộ dịch", 22f, bold = true))
        body.addDashboardItem(context.dashboardLabel(v.game, 13f, ScreenTheme.muted), 4)
        body.addDashboardCard("Bộ dịch đang dùng").addDashboardItem(provider)
        localCard = body.addDashboardCard("Mô hình ngoại tuyến")
        localCard.addDashboardItem(localChips)
        localCard.addDashboardItem(context.dashboardButton("Quản lý model", icon = context.getDrawable(R.drawable.ic_outline_model)?.apply { setTint(ScreenTheme.primary) }, action = onMoreModels))
        remoteCard = body.addDashboardCard("Cấu hình trực tuyến")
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
            orientation = HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            addView(key, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))
            addView(deleteButton)
        })
        row("Tên model", LinearLayout(context).apply {
            orientation = VERTICAL
            addView(model)
            addView(modelChips)
        })
        row("Model cho Live (nhanh / rẻ hơn, để trống = như trên)", LinearLayout(context).apply {
            orientation = VERTICAL
            addView(liveModel)
            addView(liveChips)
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
        pick(v.engine.takeIf { it in NAMES } ?: "local")
    }

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        val installed = installedModel()
        if (installed != savedLocalId) {
            savedLocalId = installed
            localId = installed
        }
        showLocal()
    }

    private fun chooseProvider() {
        PopupMenu(context, provider).apply {
            menu.addConnectionHeading("Ngoại tuyến")
            menu.add("Model trên máy").setOnMenuItemClickListener { pick("local"); true }
            menu.addConnectionHeading("Trực tuyến")
            NAMES.forEach { (id, label) ->
                menu.add(label).setOnMenuItemClickListener { pick(id); true }
            }
            show()
        }
    }

    private fun pick(id: String) {
        if (engine == id) return
        if (engine in NAMES) {
            drafts[engine] = Draft(key.text.toString(), deleteKey, model.text.toString(), liveModel.text.toString(), url.text.toString())
        }
        engine = id
        val draft = drafts[id]
        key.setText(draft?.key.orEmpty())
        deleteKey = draft?.deleteKey ?: false
        model.setText(draft?.model ?: v.models[id] ?: DEFAULT_MODELS[id] ?: "")
        liveModel.setText(draft?.liveModel ?: v.liveModels[id] ?: "")
        val suggested = dev.screentrans.core.llm.SUGGESTED_MODELS[id].orEmpty()
        for ((chips, target) in listOf(modelChips to model, liveChips to liveModel)) {
            chips.removeAllViews()
            suggested.forEach { name -> chips.addView(suggestion(name) { target.setText(name) }) }
        }
        url.setText(draft?.url ?: v.kaggleUrl)
        show()
    }

    private fun show() {
        val remote = engine in NAMES
        provider.text = NAMES[engine] ?: "Model trên máy"
        localCard.visibility = if (remote) GONE else VISIBLE
        remoteCard.visibility = if (remote) VISIBLE else GONE
        urlRow?.visibility = if (engine == "kaggle") VISIBLE else GONE
        val saved = engine in v.savedKeys && !deleteKey
        key.hint = if (saved) "•••• (đã lưu — nhập để thay)" else "Dán key / token vào đây"
        deleteButton.isEnabled = saved
        deleteButton.alpha = if (saved) 1f else 0.4f
        privacy.text = if (remote) "Chữ trong game sẽ được gửi tới ${NAMES[engine]} để dịch (tính phí theo tài khoản của bạn). " +
            "Lỗi / hết hạn mức → tự dùng model trên máy." else ""
    }

    private fun showLocal() {
        localChips.removeAllViews()
        localModels().forEach { (id, name) ->
            localChips.addView(suggestion(name) { localId = id; showLocal() }.apply {
                val color = if (id == localId) accent else idle
                (background as GradientDrawable).setColor(color)
                setTextColor(ScreenTheme.textOn(color))
            })
        }
    }

    private fun edit() = LlmEdit(
        engine = engine,
        key = key.text.toString().takeIf { it.isNotBlank() },
        deleteKey = deleteKey,
        model = model.text.toString().trim(),
        liveModel = liveModel.text.toString().trim(),
        kaggleUrl = url.text.toString().trim(),
        dailyLimit = limit.text.toString().toIntOrNull()?.coerceAtLeast(1000) ?: v.dailyLimit,
        notes = notes.text.toString().trim(),
        localModelId = localId,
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
        setPadding(context.dp(7), context.dp(4), context.dp(7), context.dp(4))
        background = GradientDrawable().apply { setColor(idle); cornerRadius = context.dp(6).toFloat() }
        setOnClickListener { action() }
    }

    private fun caption(t: String) = TextView(context).apply {
        text = t; textSize = 12f; setTextColor(ScreenTheme.muted); setPadding(0, context.dp(8), 0, context.dp(2))
    }

}
