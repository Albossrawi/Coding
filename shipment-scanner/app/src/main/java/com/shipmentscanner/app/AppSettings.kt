package com.shipmentscanner.app

import android.content.Context

/**
 * Lookup settings, editable on the device (menu → Settings), so the myDSV search can be tuned
 * without rebuilding the app.
 */
class AppSettings(context: Context) {
    private val prefs = context.getSharedPreferences("settings", Context.MODE_PRIVATE)

    /** Page that has the shipment search box. Used when [searchUrlTemplate] is empty. */
    var startUrl: String
        get() = prefs.getString(KEY_START_URL, null) ?: DEFAULT_START_URL
        set(v) = prefs.edit().putString(KEY_START_URL, v.trim()).apply()

    /**
     * Optional direct search URL with `{code}` where the SSCC goes. If myDSV puts the search term
     * in the address bar, paste that URL here (replacing the number with {code}); it is faster
     * and more reliable than typing into the search box.
     */
    var searchUrlTemplate: String
        get() = prefs.getString(KEY_SEARCH_URL, null) ?: ""
        set(v) = prefs.edit().putString(KEY_SEARCH_URL, v.trim()).apply()

    /** Optional CSS selector of the search box. Empty = find it automatically. */
    var searchInputSelector: String
        get() = prefs.getString(KEY_INPUT_SELECTOR, null) ?: ""
        set(v) = prefs.edit().putString(KEY_INPUT_SELECTOR, v.trim()).apply()

    /** Regex run over the result page text. Group 1 (or the whole match) is the shipment ID. */
    var shipmentIdRegex: String
        get() = prefs.getString(KEY_REGEX, null) ?: DEFAULT_REGEX
        set(v) = prefs.edit().putString(KEY_REGEX, v.trim()).apply()

    /** Only accept a match when the scanned SSCC also appears on the page (avoids stale results). */
    var requireCodeOnPage: Boolean
        get() = prefs.getBoolean(KEY_REQUIRE_CODE, true)
        set(v) = prefs.edit().putBoolean(KEY_REQUIRE_CODE, v).apply()

    var timeoutSeconds: Int
        get() = prefs.getInt(KEY_TIMEOUT, 30)
        set(v) = prefs.edit().putInt(KEY_TIMEOUT, v.coerceIn(5, 120)).apply()

    fun resetToDefaults() = prefs.edit().clear().apply()

    companion object {
        const val DEFAULT_START_URL = "https://mydsv.dsv.com/"
        const val DEFAULT_REGEX =
            "(?i)shipment\\s*(?:id|no\\.?|number)\\s*[:#]?\\s*([A-Z0-9][A-Z0-9-]{4,})"
        private const val KEY_START_URL = "start_url"
        private const val KEY_SEARCH_URL = "search_url"
        private const val KEY_INPUT_SELECTOR = "input_selector"
        private const val KEY_REGEX = "regex"
        private const val KEY_REQUIRE_CODE = "require_code"
        private const val KEY_TIMEOUT = "timeout"
    }
}
