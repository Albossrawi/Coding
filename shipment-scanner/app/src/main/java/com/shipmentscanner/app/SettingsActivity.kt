package com.shipmentscanner.app

import android.os.Bundle
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import com.shipmentscanner.app.databinding.ActivitySettingsBinding

class SettingsActivity : AppCompatActivity() {

    private lateinit var b: ActivitySettingsBinding
    private lateinit var settings: AppSettings

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        b = ActivitySettingsBinding.inflate(layoutInflater)
        setContentView(b.root)
        supportActionBar?.setDisplayHomeAsUpEnabled(true)
        settings = AppSettings(this)
        load()

        b.save.setOnClickListener {
            val regex = b.regex.text.toString()
            if (runCatching { Regex(regex) }.isFailure) {
                b.regex.error = "Not a valid regular expression"; return@setOnClickListener
            }
            settings.startUrl = b.startUrl.text.toString()
            settings.searchUrlTemplate = b.searchUrl.text.toString()
            settings.searchInputSelector = b.selector.text.toString()
            settings.shipmentIdRegex = regex
            settings.requireCodeOnPage = b.requireCode.isChecked
            settings.timeoutSeconds = b.timeout.text.toString().toIntOrNull() ?: 30
            Toast.makeText(this, "Saved", Toast.LENGTH_SHORT).show()
            finish()
        }
        b.reset.setOnClickListener { settings.resetToDefaults(); load() }
    }

    private fun load() {
        b.startUrl.setText(settings.startUrl)
        b.searchUrl.setText(settings.searchUrlTemplate)
        b.selector.setText(settings.searchInputSelector)
        b.regex.setText(settings.shipmentIdRegex)
        b.requireCode.isChecked = settings.requireCodeOnPage
        b.timeout.setText(settings.timeoutSeconds.toString())
    }

    override fun onSupportNavigateUp(): Boolean { finish(); return true }
}
