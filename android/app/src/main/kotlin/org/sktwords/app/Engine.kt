package org.sktwords.app

import android.app.Application
import android.os.Handler
import android.os.Looper
import android.system.Os
import android.util.Log
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.util.concurrent.LinkedBlockingQueue

/**
 * The analyser: unpacks its data, starts Python, and answers requests one after another.
 *
 * Python runs on one thread of its own. All methods are called on the main thread, and
 * [listener] and the answers are called there.
 */
class Engine(private val app: Application) {

    /** "extracting", "loading", "ready" or "error", and a sentence for the reader or "". */
    data class State(val name: String, val message: String = "")

    var state = State("loading")
        private set
    var listener: ((State) -> Unit)? = null

    private val main = Handler(Looper.getMainLooper())
    private val jobs = LinkedBlockingQueue<() -> Unit>()
    private var starting = false

    // these belong to the worker thread
    private var api: PyObject? = null
    private var damaged = false

    init {
        // The usual stack of 1 MB is an eighth of what the engine was tested with.
        val worker = Thread(null, { while (true) jobs.take().invoke() }, "python", STACK_BYTES)
        worker.isDaemon = true
        worker.start()
    }

    /** Starts the analyser. While it is starting, or when it runs, only the state is sent again. */
    fun start() {
        if (starting || state.name == "ready") {
            listener?.invoke(state)
            return
        }
        starting = true
        set(State("loading"))
        jobs.put {
            val result = try {
                startUp()
            } catch (e: Throwable) {        // also a library that cannot be loaded
                Log.e(TAG, "start-up failed", e)
                State("error", when (e) {
                    is NoSpaceException -> app.getString(R.string.no_space,
                        (e.neededBytes / MB).toInt() + 1, (e.freeBytes / MB).toInt())
                    is IOException -> app.getString(R.string.unpack_failed)
                    else -> app.getString(R.string.start_failed)
                })
            }
            main.post {
                starting = false
                set(result)
            }
        }
    }

    fun analyze(text: String, options: String, done: (String) -> Unit) = ask(done) {
        // half of a surrogate pair has no place in a Python string
        it.callAttr("analyze_json", String(text.toByteArray()), options)
    }

    fun info(done: (String) -> Unit) = ask(done) { it.callAttr("info_json") }

    private fun ask(done: (String) -> Unit, call: (PyObject) -> PyObject) {
        jobs.put {
            val answer = try {
                api?.let { call(it).toString() } ?: failure(R.string.not_started)
            } catch (e: Throwable) {
                logFailure("request failed", e.toString())
                failure(R.string.analysis_failed)
            }
            main.post { done(answer) }
        }
    }

    private fun failure(sentence: Int): String =
        JSONObject().put("ok", false).put("error", app.getString(sentence)).toString()

    private fun set(new: State) {
        state = new
        listener?.invoke(new)
    }

    // -- on the worker thread ---------------------------------------------------------------

    private fun startUp(): State {
        val data = unpack()
        if (!Python.isStarted()) {
            // Python copies the environment when it starts; the path is the same every time
            Os.setenv("SKTWORDS_DATA", data.path, true)
            Python.start(AndroidPlatform(app))
        }
        damaged = true          // until the engine has shown that it can read the files
        val mobile = Python.getInstance().getModule("sktwords.mobile")
        val answer = JSONObject(mobile.callAttr("warm_up").toString())
        if (!answer.getBoolean("ok")) {
            Log.e(TAG, "warm_up: ${answer.optString("detail", answer.optString("error"))}")
            return State("error", app.getString(R.string.start_failed))
        }
        Log.i(TAG, "loaded in ${answer.optInt("load_ms")} ms")
        damaged = false
        api = mobile
        return State("ready")
    }

    private fun unpack(): File {
        val manifest = Manifest.parse(
            app.assets.open("data/manifest.txt").bufferedReader().use { it.readText() })
        val installer = DataInstaller(File(app.filesDir, "data"), manifest,
            // ZipInputStream asks for 512 bytes at a time, and every read of an asset is a native call
            open = { app.assets.open("data/bundle.zip").buffered(1 shl 16) })
        if (damaged) installer.discard()
        damaged = false
        val began = System.nanoTime()
        var shown = -PROGRESS_STEP
        val data = installer.install { percent ->
            if (percent >= shown + PROGRESS_STEP) {
                shown = percent
                main.post { set(State("extracting", app.getString(R.string.unpacking, percent))) }
            }
        }
        if (shown >= 0) Log.i(TAG, "unpacked in ${(System.nanoTime() - began) / 1_000_000} ms")
        main.post { set(State("loading")) }
        return data
    }

    companion object {
        private const val TAG = "sktwords"
        private const val MB = 1_000_000L
        private const val STACK_BYTES = 8L shl 20
        private const val PROGRESS_STEP = 10        // a screen reader speaks every message

        /** The message of a failure can quote the reader's text: only for debug builds. */
        private fun logFailure(what: String, detail: String) {
            Log.w(TAG, if (BuildConfig.DEBUG) "$what: $detail" else what)
        }
    }
}
