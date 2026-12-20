package org.htmldisplay.share

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.SeekBar
import android.widget.TextView
import java.util.Locale
import java.util.concurrent.Executors
import kotlin.math.roundToInt

/** Launcher: MPV remote. Android Share: forward one URL and close on success. */
class MainActivity : Activity() {
    private val preferences by lazy { getSharedPreferences("settings", MODE_PRIVATE) }
    private val worker = Executors.newSingleThreadExecutor()
    private val handler = Handler(Looper.getMainLooper())
    private val isShare by lazy { intent?.action == Intent.ACTION_SEND && intent.type == "text/plain" }
    private var sharedUrl: String? = null
    private var attempted = false
    private var polling = false
    private var pollInFlight = false
    private var scrubbing = false
    private var lastStatus: MpvClient.Status? = null

    private lateinit var root: LinearLayout
    private lateinit var addressField: EditText
    private lateinit var notice: TextView
    private lateinit var manualUrlField: EditText
    private lateinit var manualFeedback: TextView
    private lateinit var manualPlayButton: Button
    private lateinit var source: TextView
    private lateinit var playback: TextView
    private lateinit var position: TextView
    private lateinit var seekBar: SeekBar
    private lateinit var pauseButton: Button
    private lateinit var stopButton: Button
    private lateinit var backwardButton: Button
    private lateinit var forwardButton: Button
    private var sendButton: Button? = null
    private var settingsPanel: LinearLayout? = null

    private val pollTask = object : Runnable {
        override fun run() {
            if (!polling || pollInFlight) return
            val address = savedAddress()
            if (address == null) {
                notice.text = "Set the MPV server address in Settings."
                return
            }
            pollInFlight = true
            worker.execute {
                val result = runCatching { MpvClient(address).status() }
                runOnUiThread {
                    pollInFlight = false
                    if (!polling || isFinishing || isDestroyed) return@runOnUiThread
                    result.onSuccess { renderStatus(it); notice.text = "" }
                        .onFailure { notice.text = "Connection: " + it.message }
                    handler.postDelayed(this, 1000L)
                }
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        sharedUrl = if (isShare) ShareUrl.extract(intent.getStringExtra(Intent.EXTRA_TEXT)) else null
        attempted = savedInstanceState?.getBoolean("attempted") ?: false

        // Earlier releases saved the full /api/player/play endpoint.
        val old = preferences.getString("server", null)
            ?: preferences.getString("endpoint", "").orEmpty()
        ServerAddress.normalize(old)?.let { preferences.edit().putString("server", it).apply() }

        root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(32, 40, 32, 32)
        }
        setContentView(root)
        if (isShare) showShareScreen() else showRemoteScreen()
    }

    private fun add(parent: LinearLayout, view: View) {
        parent.addView(view, LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ))
    }

    private fun label(value: String, size: Float = 16f) = TextView(this).apply {
        text = value
        textSize = size
        setPadding(0, 8, 0, 8)
    }

    private fun savedAddress(): String? = ServerAddress.normalize(
        preferences.getString("server", "") ?: ""
    )

    private fun buildSettings(parent: LinearLayout): LinearLayout {
        val panel = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        add(panel, label("MPV server (not the full /api/player/play URL):"))
        addressField = EditText(this).apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            setSingleLine()
            hint = "http://html-display:8081"
            setText(savedAddress().orEmpty())
        }
        add(panel, addressField)
        add(panel, Button(this).apply {
            text = "Save address"
            setOnClickListener {
                val address = ServerAddress.normalize(addressField.text.toString())
                if (address == null) {
                    notice.text = "Enter http://host:8081 (no path or query)."
                    return@setOnClickListener
                }
                preferences.edit().putString("server", address).apply()
                addressField.setText(address)
                notice.text = "Server saved."
                if (!isShare) {
                    lastStatus = null
                    handler.removeCallbacks(pollTask)
                    if (polling) handler.post(pollTask)
                }
            }
        })
        add(parent, panel)
        return panel
    }

    private fun showShareScreen() {
        add(root, label("Share to MPV", 22f))
        notice = label(if (sharedUrl == null) "No HTTP(S) link found in shared text."
                       else "Shared URL: " + sharedUrl)
        add(root, notice)
        buildSettings(root)
        val button = Button(this).apply {
            text = "Send video"
            isEnabled = sharedUrl != null
            setOnClickListener { sendSharedUrl() }
        }
        sendButton = button
        add(root, button)
        if (sharedUrl != null && savedAddress() != null && !attempted) sendSharedUrl()
    }

    private fun sendSharedUrl() {
        val url = sharedUrl ?: return
        val address = ServerAddress.normalize(addressField.text.toString())
        if (address == null) {
            notice.text = "Configure the MPV server address first."
            return
        }
        preferences.edit().putString("server", address).apply()
        attempted = true
        sendButton?.isEnabled = false
        notice.text = "Sending video…"
        worker.execute {
            val result = runCatching {
                val code = HttpPoster.send(address + "/api/player/play", url)
                if (code !in 200..299) error("HTTP " + code)
            }
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                result.onSuccess { finish() }
                    .onFailure {
                        notice.text = "Could not send: " + it.message
                        sendButton?.isEnabled = true
                    }
            }
        }
    }

    private fun showRemoteScreen() {
        add(root, label("HTML Display · MPV Remote", 22f))
        notice = label("")
        add(root, notice)
        add(root, Button(this).apply {
            text = "Settings"
            setOnClickListener {
                settingsPanel?.visibility =
                    if (settingsPanel?.visibility == View.VISIBLE) View.GONE else View.VISIBLE
            }
        })
        settingsPanel = buildSettings(root).apply {
            visibility = if (savedAddress() == null) View.VISIBLE else View.GONE
        }
        add(root, label("Play a video URL"))
        manualUrlField = EditText(this).apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            setSingleLine()
            hint = "https://www.youtube.com/watch?v=..."
        }
        add(root, manualUrlField)
        manualPlayButton = Button(this).apply {
            text = "Play URL"
            setOnClickListener { playManualUrl() }
        }
        add(root, manualPlayButton)
        manualFeedback = label("")
        add(root, manualFeedback)

        playback = label("Connecting…", 18f)
        source = label("No video")
        position = label("0:00 / 0:00")
        add(root, playback)
        add(root, source)
        add(root, position)

        seekBar = SeekBar(this).apply {
            max = 1000
            isEnabled = false
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onStartTrackingTouch(bar: SeekBar) { scrubbing = true }
                override fun onProgressChanged(bar: SeekBar, progress: Int, fromUser: Boolean) {
                    if (fromUser) {
                        val duration = lastStatus?.duration ?: 0.0
                        position.text = time(duration * progress / 1000.0) + " / " + time(duration)
                    }
                }
                override fun onStopTrackingTouch(bar: SeekBar) {
                    scrubbing = false
                    val duration = lastStatus?.duration ?: 0.0
                    if (duration > 0) seekTo(duration * bar.progress / 1000.0)
                }
            })
        }
        add(root, seekBar)

        val controls = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        backwardButton = Button(this).apply {
            text = "−10s"
            setOnClickListener { seekRelative(-10.0) }
        }
        pauseButton = Button(this).apply {
            text = "Pause"
            setOnClickListener {
                val paused = lastStatus?.state == "paused"
                performCommand { if (paused) resume() else pause() }
            }
        }
        forwardButton = Button(this).apply {
            text = "+10s"
            setOnClickListener { seekRelative(10.0) }
        }
        stopButton = Button(this).apply {
            text = "Stop"
            setOnClickListener { performCommand { stop() } }
        }
        for (button in listOf(backwardButton, pauseButton, forwardButton, stopButton)) {
            controls.addView(button, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        }
        add(root, controls)
        add(root, label("Volume is managed separately by HTML Display / Home Assistant."))
        updateControls(null)
    }

    private fun playManualUrl() {
        val address = savedAddress()
        if (address == null) {
            manualFeedback.text = "Set the MPV server address in Settings first."
            return
        }
        val url = manualUrlField.text.toString().trim()
        if (!ShareUrl.isWebUrl(url)) {
            manualFeedback.text = "Enter a valid http:// or https:// video URL."
            return
        }
        manualPlayButton.isEnabled = false
        manualFeedback.text = "Sending video…"
        worker.execute {
            val result = runCatching { MpvClient(address).play(url) }
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                manualPlayButton.isEnabled = true
                result.onSuccess {
                    manualFeedback.text = "Video accepted. Checking playback status…"
                }.onFailure {
                    manualFeedback.text = "Could not play URL: " + it.message
                }
                if (polling && !pollInFlight) {
                    handler.removeCallbacks(pollTask)
                    handler.post(pollTask)
                }
            }
        }
    }

    private fun renderStatus(s: MpvClient.Status) {
        lastStatus = s
        val stateLabel = s.state.replaceFirstChar { it.uppercase() }
        playback.text = stateLabel +
            (if (s.bufferPercent != null && s.state == "buffering")
                " · " + s.bufferPercent.roundToInt() + "% buffered" else "") +
            (if (s.error.isNotBlank()) " · " + s.error else "")
        source.text = s.source.ifBlank { "No video" }
        if (!scrubbing) {
            position.text = time(s.position) + " / " + time(s.duration)
            seekBar.progress = if (s.canSeek) ((s.position / s.duration) * 1000)
                .coerceIn(0.0, 1000.0).roundToInt() else 0
        }
        updateControls(s)
    }

    private fun updateControls(s: MpvClient.Status?) {
        val canSeek = s?.canSeek == true
        seekBar.isEnabled = canSeek
        backwardButton.isEnabled = canSeek
        forwardButton.isEnabled = canSeek
        pauseButton.isEnabled = s?.state in setOf("playing", "paused", "buffering")
        pauseButton.text = if (s?.state == "paused") "Play" else "Pause"
        stopButton.isEnabled = s?.active == true
    }

    private fun seekRelative(delta: Double) {
        val current = lastStatus ?: return
        if (!current.canSeek) return
        seekTo((current.position + delta).coerceIn(0.0, minOf(current.duration, 86400.0)))
    }

    private fun seekTo(seconds: Double) {
        performCommand { seek(seconds.coerceIn(0.0, 86400.0)) }
    }

    private fun performCommand(command: MpvClient.() -> Unit) {
        val address = savedAddress() ?: run {
            notice.text = "Set the MPV server address first."
            return
        }
        worker.execute {
            val result = runCatching { MpvClient(address).command() }
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                result.onFailure { notice.text = "Control failed: " + it.message }
                if (polling && !pollInFlight) {
                    handler.removeCallbacks(pollTask)
                    handler.post(pollTask)
                }
            }
        }
    }

    private fun time(value: Double): String {
        val total = (if (value.isFinite()) value.coerceAtLeast(0.0) else 0.0).toLong()
        return if (total >= 3600) String.format(Locale.US, "%d:%02d:%02d",
            total / 3600, (total / 60) % 60, total % 60)
        else String.format(Locale.US, "%d:%02d", total / 60, total % 60)
    }

    override fun onResume() {
        super.onResume()
        if (!isShare) {
            polling = true
            handler.removeCallbacks(pollTask)
            handler.post(pollTask)
        }
    }

    override fun onPause() {
        polling = false
        handler.removeCallbacks(pollTask)
        super.onPause()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putBoolean("attempted", attempted)
        super.onSaveInstanceState(outState)
    }

    override fun onDestroy() {
        handler.removeCallbacks(pollTask)
        worker.shutdown()
        super.onDestroy()
    }
}
