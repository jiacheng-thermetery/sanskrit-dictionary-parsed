package org.sktwords.app

import android.app.Application

/** Owns the engine, so that it lives as long as the process and not as long as a screen. */
class App : Application() {
    lateinit var engine: Engine
        private set

    override fun onCreate() {
        super.onCreate()
        engine = Engine(this)
        engine.start()
    }
}
