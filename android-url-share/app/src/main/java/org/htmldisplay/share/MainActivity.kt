package org.htmldisplay.share

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.text.InputType
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import java.util.concurrent.Executors

/**
 * App launcher: configure the endpoint.
 * Share intent: forward the shared HTTP(S) link to that endpoint.
 */
class MainActivity : Activity() {
    private val preferences by lazy { getSharedPreferences("settings", MODE_PRIVATE) }
    private val worker = Executors.newSingleThreadExecutor()
    private var sharedUrl: String? = null
    private var attempted = false
    private lateinit var endpointField: EditText
    private lateinit var status: TextView
    private lateinit var sendButton: Button

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        sharedUrl = if (intent?.action == Intent.ACTION_SEND && intent.type == "text/plain") {
            ShareUrl.extract(intent.getStringExtra(Intent.EXTRA_TEXT))
        } else null
        attempted = savedInstanceState?.getBoolean("attempted") ?: false

        val layout = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(32, 40, 32, 32)
        }
        fun add(view: android.view.View) {
            layout.addView(view, LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ))
        }
        add(TextView(this).apply {
            text = "Share to MPV — HTTP URL forwarder"
            textSize = 20f
        })
        add(TextView(this).apply { text = "Complete HTTP POST endpoint:" })
        endpointField = EditText(this).apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            setSingleLine()
            hint = "http://html-display:8081/api/player/play"
            setText(preferences.getString("endpoint", ""))
        }
        add(endpointField)
        val saveButton = Button(this).apply { text = "Save endpoint" }
        add(saveButton)
        status = TextView(this).apply {
            text = when {
                intent?.action == Intent.ACTION_SEND && sharedUrl == null ->
                    "No valid HTTP(S) link in shared text."
                sharedUrl != null -> "Shared URL: $sharedUrl"
                else -> "Save your local endpoint, then share a URL to this app."
            }
        }
        add(status)
        sendButton = Button(this).apply { text = "Send shared URL" }
        add(sendButton)
        sendButton.isEnabled = sharedUrl != null
        setContentView(layout)

        saveButton.setOnClickListener {
            val endpoint = endpointField.text.toString().trim()
            if (!ShareUrl.validEndpoint(endpoint)) {
                status.text = "Enter an http:// or https:// endpoint with a path."
                return@setOnClickListener
            }
            preferences.edit().putString("endpoint", endpoint).apply()
            status.text = "Endpoint saved."
        }
        sendButton.setOnClickListener {
            val endpoint = endpointField.text.toString().trim()
            if (!ShareUrl.validEndpoint(endpoint)) {
                status.text = "Configure a valid endpoint first."
                return@setOnClickListener
            }
            preferences.edit().putString("endpoint", endpoint).apply()
            forward(endpoint)
        }
        val stored = preferences.getString("endpoint", "").orEmpty()
        if (sharedUrl != null && ShareUrl.validEndpoint(stored) && !attempted) {
            forward(stored)
        }
    }

    private fun forward(endpoint: String) {
        val url = sharedUrl ?: return
        attempted = true
        sendButton.isEnabled = false
        status.text = "Sending…"
        worker.execute {
            val outcome = try {
                val code = HttpPoster.send(endpoint, url)
                if (code in 200..299) null else "Endpoint returned HTTP $code"
            } catch (ex: Exception) {
                ex.message ?: ex.javaClass.simpleName
            }
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                if (outcome == null) {
                    status.text = "Accepted by endpoint."
                    finish()
                } else {
                    status.text = "Could not send: $outcome"
                    sendButton.isEnabled = true
                }
            }
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putBoolean("attempted", attempted)
        super.onSaveInstanceState(outState)
    }

    override fun onDestroy() {
        worker.shutdown()
        super.onDestroy()
    }
}
