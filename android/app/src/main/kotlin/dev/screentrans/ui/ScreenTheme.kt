package dev.screentrans.ui

import android.content.Context
import android.graphics.drawable.GradientDrawable
import dev.screentrans.core.ui.Tokens

/** The same palette as the Windows control window. */
internal object ScreenTheme {
    val primary = color("primary")
    val secondary = color("secondary")
    val accentHover = color("accent_hover")
    val glow = color("bg_glow")
    val page = color("bg_page")
    val surface = color("bg_surface")
    val elevated = color("bg_surface_elevated")
    val border = color("border")
    val text = color("text_primary")
    val muted = color("text_secondary")
    val onPrimary = color("text_on_primary")
    val success = color("success")
    val successText = color("success_text")
    val warning = color("warning")
    val error = color("error")
    val errorText = color(Tokens.ERROR_TEXT)

    private fun color(name: String): Int = Tokens.COLORS.getValue(name).toInt()

    fun textOn(background: Int): Int = if (background == primary || background == warning) onPrimary else text

    fun translucent(color: Int, alpha: Int): Int = (alpha shl 24) or (color and 0xFFFFFF)

    /** A filled shape with the corners of [radius] (Tokens.RADIUS) and a thin edge. */
    fun box(context: Context, fill: Int, edge: Int = fill, radius: String = "control"): GradientDrawable = GradientDrawable().apply {
        setColor(fill)
        cornerRadius = context.dp(Tokens.RADIUS.getValue(radius)).toFloat()
        setStroke(context.dp(1).coerceAtLeast(1), edge)
    }

    fun panel(context: Context): GradientDrawable = box(context, surface, border, "panel")
}
