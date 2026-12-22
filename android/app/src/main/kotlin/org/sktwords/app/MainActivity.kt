package org.sktwords.app

import android.annotation.SuppressLint
import android.app.Activity
import android.content.ClipboardManager
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import android.util.Log
import android.webkit.ConsoleMessage
import android.webkit.JavascriptInterface
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.TextView
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.webkit.WebViewAssetLoader

/**
 * The only screen: a WebView with the page in assets/ui. The page is not loaded again when
 * the device is turned or the theme or font size changes (configChanges in the manifest).
 */
class MainActivity : Activity() {
    private lateinit var engine: Engine
    private lateinit var root: FrameLayout
    private var web: WebView? = null
    @Volatile private var systemDark = false   // read by the page on another thread
    private var pageReady = false               // the page has installed its callbacks
    private val onState: (Engine.State) -> Unit = { sendState() }
    private var shared: String? = null          // a text from another app that it has not got yet

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        engine = (application as App).engine
        shared = if (savedInstanceState == null) textOf(intent) else savedInstanceState.getString(SHARED)

        WindowCompat.setDecorFitsSystemWindows(window, false)
        root = FrameLayout(this)
        setContentView(root)
        ViewCompat.setOnApplyWindowInsetsListener(root) { view, insets ->
            val edge = insets.getInsets(WindowInsetsCompat.Type.systemBars() or
                WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime())
            view.setPadding(edge.left, edge.top, edge.right, edge.bottom)
            WindowInsetsCompat.CONSUMED         // the page must not make room for them again
        }
        systemDark = isDark(resources.configuration)
        showTheme(systemDark)

        web = try {
            createWebView()
        } catch (e: RuntimeException) {         // no WebView on this device, or it is being updated
            Log.e(TAG, "no WebView", e)
            showNoWebView()
            return
        }
        root.addView(web)
        engine.listener = onState
        web?.loadUrl("$ORIGIN/assets/ui/index.html")
    }

    private fun showNoWebView() = root.addView(TextView(this).apply {
        setText(R.string.no_webview)
        setTextColor(getColor(R.color.ink))
        textSize = 18f
        val space = (24 * resources.displayMetrics.density).toInt()
        setPadding(space, space, space, space)
    })

    override fun onDestroy() {
        if (engine.listener === onState) engine.listener = null     // a new screen may have it by now
        web?.let {
            root.removeView(it)
            it.destroy()
        }
        web = null
        super.onDestroy()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putString(SHARED, shared)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        textOf(intent)?.let {
            shared = it
            sendShared()
        }
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        web?.settings?.textZoom = (newConfig.fontScale * 100).toInt()
        run("window.dispatchEvent(new Event('resize'))")        // it measures its letters again
        val dark = isDark(newConfig)
        if (dark != systemDark) {
            systemDark = dark
            run("window.sktOnSystemTheme()")
        }
    }

    /** Closes an open panel of the page, else leaves; the page stays as it is for the next time. */
    @Deprecated("The replacement needs Android 13")
    @SuppressLint("GestureBackNavigation", "MissingSuperCall")
    override fun onBackPressed() {
        val view = web
        if (view == null || !pageReady) {
            leave()
            return
        }
        view.evaluateJavascript("window.sktOnBack()") { used -> if (used != "true") leave() }
    }

    private fun leave() {
        // without a page nothing is lost, and the next start tries again
        if (web == null || !moveTaskToBack(false)) finish()
    }

    // -- the page ---------------------------------------------------------------------------

    @SuppressLint("SetJavaScriptEnabled")       // only the page in the APK is ever loaded
    private fun createWebView(): WebView {
        val assets = WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(this))
            .build()
        val view = WebView(this)
        view.setBackgroundColor(Color.TRANSPARENT)
        view.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true            // history, settings and the draft
            allowFileAccess = false
            allowContentAccess = false
            mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            setGeolocationEnabled(false)
            setSupportZoom(false)
            textZoom = (resources.configuration.fontScale * 100).toInt()
        }
        view.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest) =
                assets.shouldInterceptRequest(request.url)
                    ?: WebResourceResponse("text/plain", "utf-8", 404, "Not Found", emptyMap(),
                        ByteArray(0).inputStream())

            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true

            override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                // the system took its memory: load the page again, which restores its text
                Log.w(TAG, "the page's process has gone")
                if (view !== web) return true
                if (++pageLosses < MAX_LOSSES) {
                    recreate()
                } else {                        // a WebView that cannot show the page at all
                    pageReady = false
                    web = null
                    root.removeView(view)
                    view.destroy()
                    pageLosses = 0              // the next start tries again
                    showNoWebView()
                }
                return true
            }
        }
        view.webChromeClient = object : WebChromeClient() {
            // the console can quote the reader's text; true keeps it out of the log
            override fun onConsoleMessage(message: ConsoleMessage) = !BuildConfig.DEBUG
        }
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG)
        view.addJavascriptInterface(Bridge(), "SktBridge")
        return view
    }

    private fun run(script: String) {
        if (pageReady) web?.evaluateJavascript(script, null)
    }

    private fun sendState() {
        val state = engine.state
        run("window.sktOnEngineState(${jsString(state.name)},${jsString(state.message)})")
    }

    private fun sendShared() {
        val text = shared ?: return
        if (!pageReady) return
        shared = null
        run("window.sktOnSharedText(${jsString(text)})")
    }

    private fun answer(requestId: String, json: String) =
        run("window.sktOnResult(${jsString(requestId)},${jsString(json)})")

    /** window.SktBridge. The page calls these on a thread of the WebView. */
    private inner class Bridge {
        @JavascriptInterface
        fun analyze(requestId: String, text: String, optionsJson: String) = runOnUiThread {
            engine.analyze(text, optionsJson) { answer(requestId, it) }
        }

        @JavascriptInterface
        fun info(requestId: String) = runOnUiThread {
            engine.info { answer(requestId, it) }
        }

        @JavascriptInterface
        fun ready() = runOnUiThread {
            pageReady = true
            pageLosses = 0
            sendState()
            sendShared()
        }

        @JavascriptInterface
        fun retry() = runOnUiThread { engine.start() }

        @JavascriptInterface
        fun readClipboard(): String {
            val clip = getSystemService(ClipboardManager::class.java).primaryClip
            return if (clip == null || clip.itemCount == 0) "" else clip.getItemAt(0).text?.toString().orEmpty()
        }

        @JavascriptInterface
        fun systemTheme(): String = if (systemDark) "dark" else "light"

        @JavascriptInterface
        fun setTheme(theme: String) = runOnUiThread { showTheme(theme == "dark") }
    }

    // -- the window ---------------------------------------------------------------------------

    private fun isDark(config: Configuration) =
        config.uiMode and Configuration.UI_MODE_NIGHT_MASK == Configuration.UI_MODE_NIGHT_YES

    /** The colour behind the system bars, and icons on them that can be seen. */
    private fun showTheme(dark: Boolean) {
        val page = getColor(if (dark) R.color.page_dark else R.color.page_light)
        root.setBackgroundColor(page)
        window.navigationBarColor = when {
            Build.VERSION.SDK_INT >= 26 -> Color.TRANSPARENT
            dark -> page
            else -> Color.BLACK                 // Android 7 draws white buttons only
        }
        if (Build.VERSION.SDK_INT >= 29) window.isNavigationBarContrastEnforced = false
        WindowCompat.getInsetsController(window, root).run {
            isAppearanceLightStatusBars = !dark
            isAppearanceLightNavigationBars = !dark
        }
    }

    private fun textOf(intent: Intent?): String? {
        if (intent == null || intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return null
        val text = try {
            when (intent.action) {
                Intent.ACTION_SEND -> intent.getCharSequenceExtra(Intent.EXTRA_TEXT)
                Intent.ACTION_PROCESS_TEXT -> intent.getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT)
                else -> null
            }
        } catch (e: RuntimeException) {         // extras of a class that this app does not have
            Log.w(TAG, "an intent that cannot be read")
            null
        }
        return text?.let { sharedText(it.toString()) }?.takeIf(String::isNotEmpty)
    }

    private companion object {
        const val TAG = "sktwords"
        const val ORIGIN = "https://appassets.androidplatform.net"
        const val SHARED = "shared"
        const val MAX_LOSSES = 3

        /** How often the page's process has gone since a page was last ready. */
        var pageLosses = 0
    }
}
