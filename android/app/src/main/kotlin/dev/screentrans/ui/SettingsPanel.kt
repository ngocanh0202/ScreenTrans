package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.view.MotionEvent
import android.view.View

/**
 * The settings over the game: what is changed while playing, on one compact panel that a tap outside closes. The app's own
 * screen has the same settings in groups ([GroupList]). Its [tools] and the other buttons close it and open their page.
 */
@SuppressLint("ViewConstructor")
class SettingsPanel(
    context: Context,
    /** The game's translator (TranslatorPicker); the caller renders it. */
    translator: View,
    display: DisplayActions,
    onOcrScale: (Float) -> Unit,
    /** Under the translator. */
    translatorTools: List<PanelTile>,
    tools: List<PanelTile>,
    private val onClose: () -> Unit,
) : SettingsPage(context, "Cài đặt", onClose), ShowsSettings {
    private val game = note("")
    private val controls = DisplayControls(context, display)
    private val ocrScale = OcrScale(context, onOcrScale)

    init {
        section("Bộ dịch")
        add(game, "xs")
        add(translator, "s")
        translatorTools.forEach { add(tile(it), "s") }
        section("Hiển thị")
        add(controls)
        section("Nhận diện chữ")
        add(ocrScale)
        section("Công cụ")
        tools.forEach { add(tile(it), "s") }
    }

    private fun tile(tile: PanelTile) = context.button(tile.label, tile.icon) {
        onClose()
        tile.action()
    }

    override fun show(values: SettingsValues) {
        game.text = "Game: ${values.game}"
        controls.show(values)
        ocrScale.show(values.ocrScale)
    }

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(event: MotionEvent): Boolean {
        if (event.actionMasked == MotionEvent.ACTION_OUTSIDE) {
            onClose()
            return true
        }
        return super.onTouchEvent(event)
    }
}
