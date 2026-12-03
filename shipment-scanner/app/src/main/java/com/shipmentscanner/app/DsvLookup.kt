package com.shipmentscanner.app

import android.annotation.SuppressLint
import android.os.Handler
import android.os.Looper
import android.webkit.CookieManager
import android.webkit.WebView
import android.webkit.WebViewClient
import org.json.JSONObject

/**
 * Looks up an SSCC on myDSV by driving the real website inside a WebView, using the session of
 * whoever logged in on the device. There is no API key involved: the user logs in once in the
 * built-in browser and the session cookie is kept.
 *
 * Each lookup: open the search page → type the SSCC into the search box and press Enter →
 * poll the page text until a shipment ID shows up, a "no results" message appears, or it times out.
 */
class DsvLookup(private val webView: WebView, private val settings: AppSettings) {

    sealed class Outcome {
        data class Found(val shipmentId: String) : Outcome()
        data class NotFound(val reason: String) : Outcome()
        object NeedsLogin : Outcome()
        data class Error(val reason: String) : Outcome()
    }

    private enum class Phase { SEARCH_PENDING, WAITING_FOR_RESULT }

    private val handler = Handler(Looper.getMainLooper())
    private var code: String? = null
    private var phase = Phase.SEARCH_PENDING
    private var startedAt = 0L
    private var searchedAt = 0L
    private var callback: ((Outcome) -> Unit)? = null
    private var unconfirmedMatch: String? = null

    val isBusy get() = code != null

    init {
        setup()
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun setup() {
        webView.settings.javaScriptEnabled = true
        webView.settings.domStorageEnabled = true
        webView.settings.databaseEnabled = true
        CookieManager.getInstance().setAcceptCookie(true)
        CookieManager.getInstance().setAcceptThirdPartyCookies(webView, true) // SSO logins
        webView.webViewClient = WebViewClient() // keep all navigation inside the app
    }

    fun openHome() = webView.loadUrl(settings.startUrl)

    fun lookup(scannedCode: String, onDone: (Outcome) -> Unit) {
        cancel()
        code = scannedCode
        callback = onDone
        startedAt = System.currentTimeMillis()
        unconfirmedMatch = null
        val template = settings.searchUrlTemplate
        if (template.contains("{code}")) {
            phase = Phase.WAITING_FOR_RESULT
            searchedAt = startedAt
            webView.loadUrl(template.replace("{code}", scannedCode))
        } else {
            phase = Phase.SEARCH_PENDING
            webView.loadUrl(settings.startUrl)
        }
        handler.postDelayed(::tick, 1500)
    }

    fun cancel() {
        handler.removeCallbacksAndMessages(null)
        code = null
        callback = null
    }

    private fun finish(outcome: Outcome) {
        val cb = callback
        cancel()
        CookieManager.getInstance().flush()
        cb?.invoke(outcome)
    }

    private fun tick() {
        val c = code ?: return
        val elapsed = System.currentTimeMillis() - startedAt
        if (elapsed > settings.timeoutSeconds * 1000L) {
            finish(unconfirmedMatch?.let {
                Outcome.NotFound("Timed out. Possible shipment ID $it, but the SSCC wasn't on the page")
            } ?: Outcome.NotFound("Timed out: no shipment ID found on the page"))
            return
        }
        webView.evaluateJavascript(PROBE_JS) { raw ->
            if (code != c) return@evaluateJavascript // cancelled meanwhile
            val probe = runCatching { JSONObject(raw) }.getOrNull()
            if (probe == null) {
                schedule(); return@evaluateJavascript
            }
            if (probe.optBoolean("login")) {
                finish(Outcome.NeedsLogin); return@evaluateJavascript
            }
            when (phase) {
                Phase.SEARCH_PENDING ->
                    if (probe.optString("ready") == "complete") submitSearch(c) else schedule()
                Phase.WAITING_FOR_RESULT -> checkResult(c, probe.optString("text"))
            }
        }
    }

    private fun schedule(delayMs: Long = 1000) = handler.postDelayed(::tick, delayMs)

    private fun submitSearch(c: String) {
        val js = SEARCH_JS
            .replace("__CODE__", JSONObject.quote(c))
            .replace("__SELECTOR__", JSONObject.quote(settings.searchInputSelector))
        webView.evaluateJavascript(js) { raw ->
            if (code != c) return@evaluateJavascript
            if (raw?.trim('"') == "OK") {
                phase = Phase.WAITING_FOR_RESULT
                searchedAt = System.currentTimeMillis()
            }
            // "NOINPUT": the page (likely a single-page app) is still rendering; try again.
            schedule()
        }
    }

    private fun checkResult(c: String, text: String) {
        val regex = runCatching { Regex(settings.shipmentIdRegex) }.getOrElse {
            finish(Outcome.Error("Invalid shipment ID pattern in Settings")); return
        }
        val match = regex.find(text)
        if (match != null) {
            val id = (match.groups[1] ?: match.groups[0])!!.value.trim()
            val codeOnPage = text.contains(c) || (c.length == 20 && text.contains(c.substring(2)))
            if (codeOnPage || !settings.requireCodeOnPage) {
                finish(Outcome.Found(id)); return
            }
            unconfirmedMatch = id
        }
        // Give the results a moment to render before trusting a "no results" message.
        if (System.currentTimeMillis() - searchedAt > 3000 && NO_RESULTS.containsMatchIn(text)) {
            finish(Outcome.NotFound("myDSV reported no results")); return
        }
        schedule()
    }

    companion object {
        private val NO_RESULTS =
            Regex("(?i)no (results|shipments?|matches)( were)? found|nothing (was )?found|0 results")

        /** Returns login state, document readiness and the visible page text. */
        private val PROBE_JS = """
            (function() {
              var pw = Array.prototype.some.call(document.querySelectorAll('input[type=password]'),
                function(e) { return e.offsetWidth > 0 || e.offsetHeight > 0; });
              var url = location.href.toLowerCase();
              var loginUrl = /login|signin|sign-in|b2clogin|microsoftonline|\/oauth|\/authorize/.test(url);
              var text = document.body ? document.body.innerText : '';
              return { login: pw || (loginUrl && !text.match(/shipment/i)),
                       ready: document.readyState,
                       text: text.substring(0, 200000) };
            })();
        """.trimIndent()

        /** Finds the search box, types the code in a way React/Angular notice, and submits. */
        private val SEARCH_JS = """
            (function(code, selector) {
              function visible(e) { return e && (e.offsetWidth > 0 || e.offsetHeight > 0); }
              var input = null;
              if (selector) { input = document.querySelector(selector); }
              if (!visible(input)) {
                var candidates = Array.prototype.filter.call(
                  document.querySelectorAll('input[type=search], input[type=text], input:not([type])'), visible);
                function score(e) {
                  var s = ((e.placeholder || '') + ' ' + (e.getAttribute('aria-label') || '') + ' ' +
                           (e.name || '') + ' ' + (e.id || '')).toLowerCase();
                  var n = 0;
                  if (/search|søg|sök|such/.test(s)) n += 2;
                  if (/track|shipment|sscc|reference|booking|consignment/.test(s)) n += 3;
                  if (e.type === 'search') n += 1;
                  return n;
                }
                candidates.sort(function(a, b) { return score(b) - score(a); });
                input = candidates[0] || null;
              }
              if (!input) return 'NOINPUT';
              input.focus();
              var setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
              setter.call(input, code);
              input.dispatchEvent(new Event('input', { bubbles: true }));
              input.dispatchEvent(new Event('change', { bubbles: true }));
              ['keydown', 'keypress', 'keyup'].forEach(function(t) {
                input.dispatchEvent(new KeyboardEvent(t, { key: 'Enter', code: 'Enter',
                  keyCode: 13, which: 13, bubbles: true }));
              });
              if (input.form) {
                try { input.form.requestSubmit(); } catch (e) { try { input.form.submit(); } catch (e2) {} }
              }
              return 'OK';
            })(__CODE__, __SELECTOR__);
        """.trimIndent()
    }
}
