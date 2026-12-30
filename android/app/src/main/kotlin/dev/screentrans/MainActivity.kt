package dev.screentrans

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.app.Dialog
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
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
import dev.screentrans.core.ui.PageStack
import dev.screentrans.core.ui.Tokens
import dev.screentrans.ui.BottomNav
import dev.screentrans.ui.Prefs
import dev.screentrans.ui.ScreenTheme
import dev.screentrans.ui.SettingsPanel
import dev.screentrans.ui.TypedPage
import dev.screentrans.ui.UpdateDialog
import dev.screentrans.ui.addDashboardCard
import dev.screentrans.ui.addDashboardItem
import dev.screentrans.ui.bottomNav
import dev.screentrans.ui.button
import dev.screentrans.ui.dashboardButton
import dev.screentrans.ui.dashboardLabel
import dev.screentrans.ui.dashboardRow
import dev.screentrans.ui.dp
import dev.screentrans.ui.emptyState
import dev.screentrans.ui.markDashboardChoice
import dev.screentrans.ui.outlineIcon
import dev.screentrans.ui.paintDashboardButton
import dev.screentrans.ui.space
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch

class MainActivity : Activity() {
    private lateinit var content: FrameLayout
    private lateinit var nav: BottomNav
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
    private lateinit var translatorGame: TextView
    // per mode (Profile.ONE_SHOT / LIVE): the OCR buttons and the "Đang dùng: …" line under each
    private val ocrButtons = HashMap<String, Button>()
    private val ocrInUse = HashMap<String, TextView>()
    private val stack = PageStack()
    private lateinit var tabView: View                      // the page of stack.tab
    private val children = HashMap<String, View>()          // the pages of stack.pages, by name
    private var unregisterBack: (() -> Unit)? = null
    private var leaveDialog: Dialog? = null
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val prefs by lazy { Prefs(this) }
    private var actionAfterBackground: DashboardAction? = null
    private var updateDialog: Dialog? = null
    private var updateAskedVersion: String? = null

    private val screens by lazy {
        SettingsScreens(this, scope, object : SettingsHost {
            override fun present(panel: View, focusable: Boolean, page: String) = openPage(page, panel)

            override fun dismiss() {
                if (stack.page != null) goBack()
            }

            override fun close() = leave(listOf(frontPage()), ::goBack)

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
            val pad = space("l")
            setPadding(pad, pad, pad, pad)
        }
        nav = bottomNav(Tokens.NAV) { tab -> if (tab != stack.tab || stack.page != null) leave(children.values + tabView) { selectTab(tab) } }
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(ScreenTheme.page)
            addView(content, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
            addView(nav, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            setOnApplyWindowInsetsListener { v, insets ->
                if (Build.VERSION.SDK_INT >= 30) {
                    val bars = insets.getInsets(WindowInsets.Type.systemBars() or
                        WindowInsets.Type.displayCutout() or WindowInsets.Type.ime())
                    v.setPadding(bars.left, bars.top, bars.right, bars.bottom)
                }
                insets
            }
        }
        home = buildHome()
        setContentView(root)
        // The bar makes room for the keyboard. Asked at the window's top view: before Android 15 the insets that reach
        // our own views no longer say anything about the keyboard.
        window.decorView.setOnApplyWindowInsetsListener { v, insets ->
            nav.visibility = if (keyboardOpen(insets)) View.GONE else View.VISIBLE
            v.onApplyWindowInsets(insets)
        }
        root.requestApplyInsets()
        val shown = savedInstanceState?.getStringArrayList(PAGES).orEmpty()
        selectTab(shown.firstOrNull() ?: PageStack.HOME)
        shown.drop(1).forEach(screens::open)
        AppBackup.runner(this).cleanUp()
        scope.launch { CaptureService.running.collect { refresh() } }
        scope.launch { CaptureService.liveRunning.collect { refresh() } }
        scope.launch { CaptureService.inUse.collect { refresh() } }
        screens.prefetchModels()  // the translator list shows the published models too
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
        status = dashboardLabel("", 14f, bold = true)
        body.addDashboardItem(status, 4)
        body.addDashboardItem(screens.translatorBadge(), 6)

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

        body.addDashboardCard("Bộ dịch").apply {
            translatorGame = dashboardLabel("", 13f, ScreenTheme.muted).also { addDashboardItem(it, 2) }
            addDashboardItem(screens.translatorPicker())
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
            addDashboardItem(dashboardButton("Dữ liệu", icon = outlineIcon(R.drawable.ic_outline_data, ScreenTheme.primary), action = screens::showData))
        }
        return scrolling(body)
    }

    private fun scrolling(page: View) = ScrollView(this).apply {
        isFillViewport = true
        addView(page)
    }

    /** The page of a tab, made anew each time the tab is chosen: what it shows may have changed meanwhile. */
    private fun tabPage(tab: String): View = when (tab) {
        "history" -> scrolling(emptyState("Trang này đang được làm", "Câu đã dịch vẫn được lưu như trước.", "Về Trang chính") {
            selectTab(PageStack.HOME)
        })
        "terms" -> screens.termsPanel(
            onSaved = {
                Toast.makeText(this, "Đã lưu thuật ngữ.", Toast.LENGTH_SHORT).show()
                selectTab(tab)
            },
            onClose = { selectTab(tab) },  // "Hủy": back to the saved terms
        )
        "settings" -> screens.settingsPanel(emptyList(), onClose = null)
        else -> home
    }

    private fun selectTab(tab: String) {
        stack.select(tab)
        tabView = tabPage(stack.tab)
        renderPage()
        refresh()
    }

    private fun openPage(name: String, panel: View) {
        stack.push(name)
        children[name] = panel
        renderPage()
    }

    /** What the Back button does while stack.canGoBack. */
    private fun goBack() {
        val tab = stack.tab
        stack.back()
        if (stack.tab != tab) return selectTab(stack.tab)
        renderPage()
        refresh()
    }

    /** Do [go], which drops [pages]; first ask when one of them holds text that is not saved. */
    private fun leave(pages: List<View>, go: () -> Unit) {
        if (pages.none { it is TypedPage && it.unsaved() }) return go()
        leaveDialog?.dismiss()
        leaveDialog = AlertDialog.Builder(this)
            .setTitle("Có thay đổi chưa lưu")
            .setMessage("Rời trang này thì thay đổi sẽ mất.")
            .setPositiveButton("Ở lại", null)
            .setNegativeButton("Bỏ thay đổi") { _, _ -> go() }
            .show()
    }

    private fun frontPage(): View = stack.page?.let { children[it] } ?: tabView

    private fun hideEditor() {
        val focused = currentFocus ?: return
        getSystemService(InputMethodManager::class.java).hideSoftInputFromWindow(focused.windowToken, 0)
        focused.clearFocus()
    }

    private fun renderPage() {
        hideEditor()
        children.keys.retainAll(stack.pages.toSet())
        nav.show(stack.tab)
        content.removeAllViews()
        val panel = frontPage()
        if (stack.page == null) {
            content.addView(panel, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        } else {
            (panel.parent as? LinearLayout)?.removeView(panel)  // the wrapper it was shown in before
            content.addView(LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                addView(button("Quay lại", R.drawable.ic_outline_arrow_back) { leave(listOf(frontPage()), ::goBack) }, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
                addView(panel, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f).apply { topMargin = dp(10) })
            }, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        }
        listenForBack()
    }

    /** Android 13+: Back is ours only while there is somewhere to go back to. */
    private fun listenForBack() {
        if (Build.VERSION.SDK_INT < 33) return
        if (!stack.canGoBack) {
            unregisterBack?.invoke()
            unregisterBack = null
        } else if (unregisterBack == null) {
            val dispatcher = onBackInvokedDispatcher
            val callback = OnBackInvokedCallback { leave(listOf(frontPage()), ::goBack) }
            dispatcher.registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT, callback)
            unregisterBack = { dispatcher.unregisterOnBackInvokedCallback(callback) }
        }
    }

    private fun keyboardOpen(insets: WindowInsets): Boolean {
        if (Build.VERSION.SDK_INT >= 30) return insets.getInsets(WindowInsets.Type.ime()).bottom > 0
        @Suppress("DEPRECATION")  // the stable inset is the navigation bar alone
        return insets.systemWindowInsetBottom > insets.stableInsetBottom
    }

    // Before Android 13. From then on the system calls the callback of listenForBack instead, as the manifest's
    // enableOnBackInvokedCallback asks; without callback handling this still does the same.
    @android.annotation.SuppressLint("GestureBackNavigation")
    @Deprecated("Android 13 and later use OnBackInvokedCallback.")
    override fun onBackPressed() {
        @Suppress("DEPRECATION")
        if (stack.canGoBack) leave(listOf(frontPage()), ::goBack) else super.onBackPressed()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putStringArrayList(PAGES, ArrayList(listOf(stack.tab) + stack.pages))
        super.onSaveInstanceState(outState)
    }

    override fun onResume() {
        super.onResume()
        refresh()
        maybeAskUpdate()
    }

    override fun onRestart() {
        super.onRestart()
        // the user comes back from a game, maybe another one, where terms can be added too
        if (stack.tab == "terms" && stack.page == null && (tabView as? TypedPage)?.unsaved() == false) selectTab(stack.tab)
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
        unregisterBack?.invoke()
        leaveDialog?.dismiss()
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
            ocrButtons.getValue(mode).apply {
                text = screens.ocrChoice(mode)
                contentDescription = "Chọn bộ nhận diện chữ cho $title. $text"
            }
            ocrInUse.getValue(mode).text = screens.ocrInUse(mode)
        }
        translatorGame.text = values.game
        screens.renderTranslator()
        (frontPage() as? SettingsPanel)?.render(values)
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
        const val PAGES = "screen_pages"  // the tab, then the child pages
        val MODES = listOf(Profile.ONE_SHOT to "Dịch một lần", Profile.LIVE to "Live")
    }
}
