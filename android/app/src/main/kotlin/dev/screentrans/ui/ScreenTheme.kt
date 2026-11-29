package dev.screentrans.ui

import android.content.Context
import android.graphics.drawable.GradientDrawable

/** The same palette as the Windows control window. */
internal object ScreenTheme {
    val primary = 0xFFFF9800.toInt()
    val secondary = 0xFFCC5500.toInt()
    val accentHover = 0xFFFF5722.toInt()
    val glow = 0x26FF9800
    val page = 0xFF121212.toInt()
    val surface = 0xFF212121.toInt()
    val elevated = 0xFF2C2C2C.toInt()
    val border = 0xFF424242.toInt()
    val text = 0xFFE0E0E0.toInt()
    val muted = 0xFF9E9E9E.toInt()
    val onPrimary = page
    val success = 0xFF2E7D32.toInt()
    val warning = 0xFFFBC02D.toInt()
    val error = 0xFFD32F2F.toInt()

    fun textOn(background: Int): Int = if (background == primary || background == warning) onPrimary else text

    fun translucent(color: Int, alpha: Int): Int = (alpha shl 24) or (color and 0xFFFFFF)

    fun panel(context: Context): GradientDrawable = GradientDrawable().apply {
        setColor(surface)
        cornerRadius = context.dp(12).toFloat()
        setStroke(context.dp(1).coerceAtLeast(1), border)
    }
}
