package com.shipmentscanner.app

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.Bundle
import android.view.Menu
import android.view.MenuItem
import android.view.View
import android.view.inputmethod.EditorInfo
import android.widget.LinearLayout
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import androidx.recyclerview.widget.LinearLayoutManager
import com.shipmentscanner.app.databinding.ActivityMainBinding
import java.io.File

class MainActivity : AppCompatActivity() {

    private lateinit var b: ActivityMainBinding
    private lateinit var store: ScanStore
    private lateinit var settings: AppSettings
    private lateinit var lookup: DsvLookup
    private lateinit var adapter: ScanAdapter

    /** Postal code scanned before its SSCC; attached to the next SSCC. */
    private var pendingPostalCode: String? = null
    private var pausedForLogin = false
    private var browserExpanded = false

    private val scanReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            intent.getStringExtra(DataWedge.EXTRA_DATA)?.let(::onScan)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        b = ActivityMainBinding.inflate(layoutInflater)
        setContentView(b.root)

        store = ScanStore(this)
        settings = AppSettings(this)
        lookup = DsvLookup(b.webView, settings)

        adapter = ScanAdapter(store.records, ::onRecordClicked)
        b.list.layoutManager = LinearLayoutManager(this)
        b.list.adapter = adapter

        b.browserToggle.setOnClickListener { setBrowserExpanded(!browserExpanded) }
        b.resumeButton.setOnClickListener {
            pausedForLogin = false
            setBrowserExpanded(false)
            updateBanner()
            processQueue()
        }
        b.manualLookup.setOnClickListener { submitManual() }
        b.manualInput.setOnEditorActionListener { _, actionId, _ ->
            if (actionId == EditorInfo.IME_ACTION_SEARCH) { submitManual(); true } else false
        }

        DataWedge.configure(this)
        lookup.openHome()
        updateBanner()
        processQueue()
    }

    override fun onResume() {
        super.onResume()
        ContextCompat.registerReceiver(
            this, scanReceiver, IntentFilter(DataWedge.SCAN_ACTION),
            ContextCompat.RECEIVER_EXPORTED, // DataWedge is a separate app
        )
    }

    override fun onPause() {
        super.onPause()
        unregisterReceiver(scanReceiver)
        store.save()
    }

    override fun onBackPressed() {
        if (browserExpanded && b.webView.canGoBack()) b.webView.goBack()
        else if (browserExpanded) setBrowserExpanded(false)
        else super.onBackPressed()
    }

    // ---- Scanning -------------------------------------------------------------------------

    private fun submitManual() {
        val text = b.manualInput.text.toString()
        if (text.isNotBlank()) onScan(text)
        b.manualInput.text = null
    }

    private fun onScan(raw: String) {
        when (val r = BarcodeParser.parse(raw)) {
            is BarcodeParser.Result.Sscc -> addSscc(r.full)
            is BarcodeParser.Result.PostalCode -> addPostalCode(r.code)
            is BarcodeParser.Result.Unknown -> toast("Unrecognised barcode: ${r.raw}")
        }
    }

    private fun addSscc(sscc: String) {
        val existing = store.records.indexOfFirst { it.sscc == sscc }
        if (existing >= 0) {
            val r = store.records[existing]
            toast("Already scanned")
            if (r.status == ScanRecord.Status.NOT_FOUND || r.status == ScanRecord.Status.ERROR) {
                r.status = ScanRecord.Status.PENDING; r.message = null
                adapter.notifyItemChanged(existing)
                processQueue()
            }
            b.list.scrollToPosition(existing)
            return
        }
        val record = ScanRecord(
            id = System.nanoTime(),
            scannedAt = System.currentTimeMillis(),
            sscc = sscc,
            postalCode = pendingPostalCode,
        )
        pendingPostalCode = null
        store.records.add(0, record)
        adapter.notifyItemInserted(0)
        b.list.scrollToPosition(0)
        store.save()
        updateBanner()
        processQueue()
    }

    private fun addPostalCode(code: String) {
        // Postal code scanned right after an SSCC belongs to that SSCC.
        val last = store.records.firstOrNull()
        if (last != null && last.postalCode == null &&
            System.currentTimeMillis() - last.scannedAt < 60_000) {
            store.records[0] = last.copy(postalCode = code)
            adapter.notifyItemChanged(0)
            store.save()
        } else {
            pendingPostalCode = code
        }
        updateBanner()
    }

    // ---- Lookup queue ---------------------------------------------------------------------

    private fun processQueue() {
        if (pausedForLogin || lookup.isBusy) return
        // Oldest pending first (list is newest-first).
        val index = store.records.indexOfLast { it.status == ScanRecord.Status.PENDING }
        if (index < 0) return
        val record = store.records[index]
        record.status = ScanRecord.Status.LOOKING_UP
        adapter.notifyItemChanged(index)

        lookup.lookup(record.sscc) { outcome ->
            val i = store.records.indexOfFirst { it.id == record.id }
            if (i < 0) { processQueue(); return@lookup }
            val r = store.records[i]
            when (outcome) {
                is DsvLookup.Outcome.Found -> {
                    r.status = ScanRecord.Status.FOUND; r.shipmentId = outcome.shipmentId; r.message = null
                }
                is DsvLookup.Outcome.NotFound -> {
                    r.status = ScanRecord.Status.NOT_FOUND; r.message = outcome.reason
                }
                is DsvLookup.Outcome.Error -> {
                    r.status = ScanRecord.Status.ERROR; r.message = outcome.reason
                }
                DsvLookup.Outcome.NeedsLogin -> {
                    r.status = ScanRecord.Status.PENDING
                    pausedForLogin = true
                    setBrowserExpanded(true)
                }
            }
            adapter.notifyItemChanged(i)
            store.save()
            updateBanner()
            processQueue()
        }
    }

    private fun onRecordClicked(r: ScanRecord) {
        val items = arrayOf("Look up again", "Show in browser", "Copy shipment ID", "Delete")
        AlertDialog.Builder(this)
            .setTitle(r.sscc)
            .setItems(items) { _, which ->
                when (which) {
                    0 -> { r.status = ScanRecord.Status.PENDING; r.message = null; refreshAll(); processQueue() }
                    1 -> setBrowserExpanded(true)
                    2 -> r.shipmentId?.let { copy(it) } ?: toast("No shipment ID yet")
                    3 -> { store.records.remove(r); refreshAll() }
                }
            }
            .show()
    }

    // ---- UI helpers -----------------------------------------------------------------------

    private fun setBrowserExpanded(expanded: Boolean) {
        browserExpanded = expanded
        // The WebView always stays attached (lookups run in it); collapsing just shrinks it.
        val params = b.webView.layoutParams as LinearLayout.LayoutParams
        params.height = if (expanded) 0 else 1
        params.weight = if (expanded) 1.5f else 0f
        b.webView.layoutParams = params
        b.browserToggle.text = getString(if (expanded) R.string.hide_browser else R.string.show_browser)
    }

    private fun updateBanner() {
        b.loginBanner.visibility = if (pausedForLogin) View.VISIBLE else View.GONE
        val found = store.records.count { it.status == ScanRecord.Status.FOUND }
        b.summary.text = buildString {
            append("${store.records.size} scanned, $found found")
            pendingPostalCode?.let { append("  •  Postal code $it waiting for SSCC") }
        }
    }

    private fun refreshAll() {
        adapter.notifyDataSetChanged()
        store.save()
        updateBanner()
    }

    private fun copy(text: String) {
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as android.content.ClipboardManager
        cm.setPrimaryClip(android.content.ClipData.newPlainText("Shipment ID", text))
        toast("Copied $text")
    }

    private fun toast(msg: String) = Toast.makeText(this, msg, Toast.LENGTH_SHORT).show()

    // ---- Menu -----------------------------------------------------------------------------

    override fun onCreateOptionsMenu(menu: Menu): Boolean {
        menuInflater.inflate(R.menu.main, menu)
        return true
    }

    override fun onOptionsItemSelected(item: MenuItem): Boolean = when (item.itemId) {
        R.id.action_export -> { exportCsv(); true }
        R.id.action_settings -> { startActivity(Intent(this, SettingsActivity::class.java)); true }
        R.id.action_clear -> {
            AlertDialog.Builder(this)
                .setMessage("Delete all scans from this device?")
                .setPositiveButton("Delete") { _, _ ->
                    lookup.cancel(); store.records.clear(); pendingPostalCode = null; refreshAll()
                }
                .setNegativeButton("Cancel", null)
                .show()
            true
        }
        else -> super.onOptionsItemSelected(item)
    }

    private fun exportCsv() {
        val dir = File(cacheDir, "exports").apply { mkdirs() }
        val file = File(dir, "scans.csv").apply { writeText(store.toCsv()) }
        val uri = FileProvider.getUriForFile(this, "$packageName.files", file)
        val share = Intent(Intent.ACTION_SEND)
            .setType("text/csv")
            .putExtra(Intent.EXTRA_STREAM, uri)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        startActivity(Intent.createChooser(share, "Export scans"))
    }
}
