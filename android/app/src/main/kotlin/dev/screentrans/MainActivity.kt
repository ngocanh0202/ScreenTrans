package dev.screentrans

import android.Manifest
import android.app.Activity
import android.app.Dialog
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.graphics.drawable.Drawable
import android.media.projection.MediaProjectionManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.Window
import android.view.WindowInsets
import android.view.inputmethod.InputMethodManager
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import android.window.OnBackInvokedCallback
import android.window.OnBackInvokedDispatcher
import dev.screentrans.core.Step
import dev.screentrans.core.nextStep
import dev.screentrans.core.profile.Profile
import dev.screentrans.core.profile.ProfileLogic
import dev.screentrans.ui.Prefs
import dev.screentrans.ui.ScreenTheme
import dev.screentrans.ui.SettingsPanel
import dev.screentrans.ui.UpdateDialog
import dev.screentrans.ui.addDashboardCard
import dev.screentrans.ui.addDashboardItem
import dev.screentrans.ui.dashboardButton
import dev.screentrans.ui.dashboardLabel
import dev.screentrans.ui.dashboardRow
import dev.screentrans.ui.dp
import dev.screentrans.ui.markDashboardChoice
import dev.screentrans.ui.paintDashboardButton
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch

class MainActivity : Activity() {
    private lateinit var content: FrameLayout
    private lateinit var home: View
    private lateinit var status: TextView
    private lateinit var sourceHint: TextView
    private lateinit var sourceButton: Button
    private lateinit var regionScope: Button
    private lateinit var screenScope: Button
    private lateinit var chooseRegion: Button
    private lateinit var oneShot: Button
    private lateinit var live: Button
    private lateinit var subtitlesLabel: TextView
    // per mode (Profile.ONE_SHOT / LIVE): the choice buttons and the "Đang dùng: …" line under each
    private val translatorButtons = HashMap<String, Button>()
    private val translatorInUse = HashMap<String, TextView>()
    private val ocrButtons = HashMap<String, Button>()
    private val ocrInUse = HashMap<String, TextView>()
    private val pages = ArrayDeque<View>()
    private var unregisterPageBack: (() -> Unit)? = null
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val prefs by lazy { Prefs(this) }
    private var actionAfterBackground: DashboardAction? = null
    private var updateDialog: Dialog? = null
    private var updateAskedVersion: String? = null

    private val screens by lazy {
        SettingsScreens(this, scope, object : SettingsHost {
            override fun present(panel: View, focusable: Boolean) = openPage(panel)

            override fun dismiss() = closePage()

            override fun gameId(): String = CaptureService.dashboardGameId()
                ?: ProfileLogic.pickGame(null, prefs.manualGame, packageName)

            override fun changed(change: SettingsChange) {
                CaptureService.settingsChanged(change)
                this@MainActivity.refresh()
            }

            override fun refresh() = this@MainActivity.refresh()
        })
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        content = FrameLayout(this).apply {
            setBackgroundColor(ScreenTheme.page)
            val pad = dp(16)
            setPadding(pad, pad, pad, pad)
            setOnApplyWindowInsetsListener { v, insets ->
                if (Build.VERSION.SDK_INT >= 30) {
                    val bars = insets.getInsets(WindowInsets.Type.systemBars() or
                        WindowInsets.Type.displayCutout() or WindowInsets.Type.ime())
                    v.setPadding(pad + bars.left, pad + bars.top, pad + bars.right, pad + bars.bottom)
                }
                insets
            }
        }
        home = buildHome()
        setContentView(content)
        content.requestApplyInsets()
        renderPage()
        if (savedInstanceState?.getBoolean(IN_SETTINGS) == true) openSettings()
        refresh()
        AppBackup.runner(this).cleanUp()
        scope.launch { CaptureService.running.collect { refresh() } }
        scope.launch { CaptureService.liveRunning.collect { refresh() } }
        scope.launch { CaptureService.inUse.collect { refresh() } }
        screens.prefetchModels()  // the translator menus list the published models too
        UpdateCenter.maybeCheck(this, scope) {
            refresh()
            content.post { maybeAskUpdate() }
        }
    }

    private fun buildHome(): View {
        val body = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val header = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = android.view.Gravity.CENTER_VERTICAL }
        header.addView(dashboardLabel("ScreenTrans", 26f, bold = true))
        header.addView(View(this).apply { layoutParams = LinearLayout.LayoutParams(0, 0, 1f) })
        header.addView(dashboardLabel(UpdateCenter.buildInfo(this@MainActivity).version, 12f, ScreenTheme.muted))
        body.addView(header)
        status = dashboardLabel("", 14f, ScreenTheme.primary, bold = true)
        body.addDashboardItem(status, 4)

        body.addDashboardCard("Nguồn chụp và phạm vi").apply {
            sourceHint = dashboardLabel("", 13f, ScreenTheme.muted)
            sourceButton = dashboardButton("", icon = outlineIcon(R.drawable.ic_outline_camera, ScreenTheme.primary)) {
                if (CaptureService.running.value) CaptureService.stop(this@MainActivity) else requestSource()
            }
            regionScope = dashboardButton("Dịch vùng", icon = outlineIcon(R.drawable.ic_outline_region, ScreenTheme.primary)) { screens.setScreenScope(false) }
            screenScope = dashboardButton("Toàn màn hình", icon = outlineIcon(R.drawable.ic_outline_screen, ScreenTheme.primary)) { screens.setScreenScope(true) }
            chooseRegion = dashboardButton("Chọn vùng dịch…", icon = outlineIcon(R.drawable.ic_outline_crop, ScreenTheme.primary)) { runOnSource(DashboardAction.REGION) }
            addDashboardItem(sourceHint)
            addDashboardItem(sourceButton)
            addDashboardItem(dashboardRow(regionScope, screenScope))
            addDashboardItem(chooseRegion)
        }

        body.addDashboardCard("Dịch màn hình").apply {
            oneShot = dashboardButton("Dịch một lần", ScreenTheme.primary, icon = outlineIcon(R.drawable.ic_outline_translate, ScreenTheme.textOn(ScreenTheme.primary))) { runOnSource(DashboardAction.ONCE) }
            live = dashboardButton("Bật Live", icon = outlineIcon(R.drawable.ic_outline_live, ScreenTheme.primary)) {
                if (CaptureService.liveRunning.value) CaptureService.runDashboard(DashboardAction.STOP_LIVE)
                else runOnSource(DashboardAction.START_LIVE)
            }
            addDashboardItem(oneShot)
            addDashboardItem(live)
        }

        // spec 2026-12-22 §3: one row per mode, what really runs under each choice
        body.addDashboardCard("Bộ dịch").apply {
            for ((mode, title) in MODES) {
                addDashboardItem(dashboardLabel(title, 13f))
                val button = dashboardButton("", icon = outlineIcon(R.drawable.ic_outline_translate, ScreenTheme.primary)) {
                    screens.showTranslatorChoices(translatorButtons.getValue(mode), mode)
                }
                translatorButtons[mode] = button
                addDashboardItem(button, 3)
                translatorInUse[mode] = dashboardLabel("", 12f, ScreenTheme.muted).also { addDashboardItem(it, 2) }
            }
        }

        body.addDashboardCard("Nhận diện chữ (OCR)").apply {
            addDashboardItem(dashboardLabel("Bỏ sót chữ nhỏ? Tăng “Độ nhận diện chữ” trong Cài đặt.", 12f, ScreenTheme.muted), 2)
            for ((mode, title) in MODES) {
                addDashboardItem(dashboardLabel(title, 13f))
                val button = dashboardButton("", icon = outlineIcon(R.drawable.ic_outline_ocr, ScreenTheme.primary)) {
                    screens.showOcrChoices(ocrButtons.getValue(mode), mode)
                }
                ocrButtons[mode] = button
                addDashboardItem(button, 3)
                ocrInUse[mode] = dashboardLabel("", 12f, ScreenTheme.muted).also { addDashboardItem(it, 2) }
            }
        }

        body.addDashboardCard("Phụ đề dịch sẵn").apply {
            addDashboardItem(dashboardLabel("Đoạn có trong file phụ đề của game hiện bản dịch sẵn, không gọi bộ dịch.", 12f, ScreenTheme.muted), 2)
            subtitlesLabel = dashboardLabel("", 13f).also { addDashboardItem(it, 2) }
            addDashboardItem(dashboardButton("Phụ đề…", icon = outlineIcon(R.drawable.ic_outline_notes, ScreenTheme.primary),
                action = screens::showSubtitles))
        }

        body.addDashboardCard("Công cụ").apply {
            addDashboardItem(dashboardRow(
                dashboardButton("Thuật ngữ", icon = outlineIcon(R.drawable.ic_outline_terms, ScreenTheme.primary), action = screens::showTerms),
                dashboardButton("Dữ liệu", icon = outlineIcon(R.drawable.ic_outline_data, ScreenTheme.primary), action = screens::showData),
            ))
        }
        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(ScrollView(context).apply {
                isFillViewport = true
                addView(body)
            }, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
            addDashboardItem(dashboardButton("Cài đặt đầy đủ", icon = outlineIcon(R.drawable.ic_outline_settings, ScreenTheme.primary), action = ::openSettings), 8)
        }
    }

    private fun outlineIcon(resId: Int, color: Int): Drawable? = getDrawable(resId)?.apply { setTint(color) }

    private fun openSettings() = openPage(screens.settingsPanel(emptyList(), onClose = null))

    private fun openPage(panel: View) {
        hideEditor()
        if (pages.isEmpty() && Build.VERSION.SDK_INT >= 33) {
            val dispatcher = onBackInvokedDispatcher
            val callback = OnBackInvokedCallback { closePage() }
            dispatcher.registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT, callback)
            unregisterPageBack = { dispatcher.unregisterOnBackInvokedCallback(callback) }
        }
        pages.addLast(panel)
        renderPage()
    }

    private fun closePage() {
        if (pages.isEmpty()) return
        hideEditor()
        pages.removeLast()
        if (pages.isEmpty()) {
            unregisterPageBack?.invoke()
            unregisterPageBack = null
        }
        renderPage()
        refresh()
    }

    private fun hideEditor() {
        val focused = currentFocus ?: return
        getSystemService(InputMethodManager::class.java).hideSoftInputFromWindow(focused.windowToken, 0)
        focused.clearFocus()
    }

    private fun renderPage() {
        // The last page detaches from its old wrapper before it is shown again.
        val panel = pages.lastOrNull()
        content.removeAllViews()
        if (panel == null) {
            content.addView(home, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        } else {
            (panel.parent as? LinearLayout)?.removeView(panel)
            content.addView(LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                addView(dashboardButton("Quay lại", icon = outlineIcon(R.drawable.ic_outline_arrow_back, ScreenTheme.primary), action = ::closePage), LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
                addView(panel, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f).apply { topMargin = dp(10) })
            }, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        }
    }

    // API 33+ goes through the platform callback registered by openPage.
    @android.annotation.SuppressLint("GestureBackNavigation")
    @Deprecated("Android versions before API 33 use onBackPressed.")
    override fun onBackPressed() {
        @Suppress("DEPRECATION")
        if (Build.VERSION.SDK_INT < 33 && pages.isNotEmpty()) closePage() else super.onBackPressed()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putBoolean(IN_SETTINGS, pages.any { it is SettingsPanel })
        super.onSaveInstanceState(outState)
    }

    override fun onResume() {
        super.onResume()
        refresh()
        maybeAskUpdate()
    }

    override fun onStart() {
        super.onStart()
        OwnScreen.started()
    }

    override fun onStop() {
        super.onStop()
        OwnScreen.stopped()
        actionAfterBackground?.let(CaptureService::runDashboard)
        actionAfterBackground = null
        AppHistory.flushSoon()
    }

    override fun onDestroy() {
        unregisterPageBack?.invoke()
        updateDialog?.dismiss()
        scope.cancel()
        super.onDestroy()
    }

    private fun runOnSource(action: DashboardAction) {
        if (step() != Step.RUNNING) return
        // Let the target app come to the front before using its frame or showing the region selector.
        actionAfterBackground = action
        if (!moveTaskToBack(true)) {
            actionAfterBackground = null
            Toast.makeText(this, "Mở ứng dụng cần dịch và dùng nút nổi ScreenTrans.", Toast.LENGTH_SHORT).show()
        }
    }

    private fun maybeAskUpdate() {
        val flow = UpdateCenter.flow
        val info = flow.info ?: return
        if (flow.phase != "available" || isFinishing || isDestroyed) return
        if (prefs.deferredReleaseVersion == info.version || updateAskedVersion == info.version || updateDialog?.isShowing == true) return
        updateAskedVersion = info.version
        updateDialog = Dialog(this).apply {
            requestWindowFeature(Window.FEATURE_NO_TITLE)
            setContentView(UpdateDialog(this@MainActivity, info.version,
                onConfirm = { dismiss(); screens.confirmUpdate() },
                onDefer = { prefs.deferredReleaseVersion = info.version; dismiss() },
                notes = info.notes,
            ))
            window?.setBackgroundDrawable(ColorDrawable(Color.TRANSPARENT))
            setCanceledOnTouchOutside(false)
            setOnDismissListener { updateDialog = null }
            show()
            window?.setLayout((resources.displayMetrics.widthPixels * 0.9f).toInt(), WRAP_CONTENT)
        }
    }

    private fun step() = nextStep(
        Settings.canDrawOverlays(this),
        Build.VERSION.SDK_INT < 33 || checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED,
        CaptureService.running.value,
        notificationsAsked = prefs.getBoolean("notifications_asked", false),
    )

    private fun refresh() {
        val step = step()
        val running = CaptureService.running.value
        val ready = step == Step.RUNNING
        val translatingLive = CaptureService.liveRunning.value
        val values = screens.values()
        status.text = when {
            running && !ready -> "Cần quyền hiển thị nút nổi"
            translatingLive -> "Live đang chạy"
            running -> "Sẵn sàng dịch"
            else -> "Chưa chọn nguồn chụp"
        }
        sourceHint.text = when (step) {
            Step.OVERLAY -> "Cấp quyền hiển thị nút nổi để chọn nguồn và xem bản dịch."
            Step.NOTIFICATIONS -> "Cho phép thông báo để dừng phiên chụp từ thanh thông báo."
            Step.CAPTURE -> "Android cho chọn một ứng dụng hoặc toàn bộ màn hình."
            Step.RUNNING -> "Nguồn chụp đang được chia sẻ."
        }
        sourceButton.text = if (running) "Dừng chia sẻ" else when (step) {
            Step.OVERLAY -> "Cho phép hiển thị trên ứng dụng khác"
            Step.NOTIFICATIONS -> "Cho phép thông báo"
            Step.CAPTURE -> "Chọn nguồn chụp…"
            Step.RUNNING -> "Dừng chia sẻ"
        }
        subtitlesLabel.text = screens.subtitleSummary()
        regionScope.markDashboardChoice(!values.screenScope)
        screenScope.markDashboardChoice(values.screenScope)
        chooseRegion.isEnabled = ready
        oneShot.isEnabled = ready
        live.isEnabled = ready
        listOf(chooseRegion, oneShot, live).forEach { it.alpha = if (it.isEnabled) 1f else 0.5f }
        live.text = if (translatingLive) "Dừng Live" else "Bật Live"
        live.paintDashboardButton(if (translatingLive) ScreenTheme.success else ScreenTheme.elevated)
        live.setCompoundDrawablesWithIntrinsicBounds(
            outlineIcon(
                if (translatingLive) R.drawable.ic_outline_stop else R.drawable.ic_outline_live,
                if (translatingLive) ScreenTheme.text else ScreenTheme.primary,
            ), null, null, null,
        )
        for ((mode, title) in MODES) {
            translatorButtons.getValue(mode).apply {
                text = screens.translatorChoice(mode)
                contentDescription = "Chọn bộ dịch cho $title. $text"
            }
            translatorInUse.getValue(mode).text = screens.translatorInUse(mode)
            ocrButtons.getValue(mode).apply {
                text = screens.ocrChoice(mode)
                contentDescription = "Chọn bộ nhận diện chữ cho $title. $text"
            }
            ocrInUse.getValue(mode).text = screens.ocrInUse(mode)
        }
        (pages.lastOrNull() as? SettingsPanel)?.render(values)
    }

    private fun requestSource() {
        when (step()) {
            Step.OVERLAY -> startActivity(
                Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName"))
            )
            Step.NOTIFICATIONS -> if (Build.VERSION.SDK_INT >= 33) {
                prefs.edit().putBoolean("notifications_asked", true).apply()
                requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), REQ_NOTIFY)
            }
            Step.CAPTURE -> {
                val manager = getSystemService(MediaProjectionManager::class.java)
                @Suppress("DEPRECATION")
                startActivityForResult(manager.createScreenCaptureIntent(), REQ_CAPTURE)
            }
            Step.RUNNING -> Unit
        }
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        refresh()
    }

    @Deprecated("Permission and document results still use Activity callbacks.")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        @Suppress("DEPRECATION")
        super.onActivityResult(requestCode, resultCode, data)
        if (screens.onActivityResult(requestCode, resultCode, data)) return
        if (requestCode == REQ_CAPTURE && resultCode == RESULT_OK && data != null) {
            CaptureService.start(this, resultCode, data)
            moveTaskToBack(true)
        }
        refresh()
    }

    private companion object {
        const val REQ_NOTIFY = 1
        const val REQ_CAPTURE = 2
        const val IN_SETTINGS = "screen_settings"
        val MODES = listOf(Profile.ONE_SHOT to "Dịch một lần", Profile.LIVE to "Live")
    }
}
