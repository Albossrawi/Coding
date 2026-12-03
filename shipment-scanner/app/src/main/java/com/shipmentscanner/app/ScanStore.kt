package com.shipmentscanner.app

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject

data class ScanRecord(
    val id: Long,
    val scannedAt: Long,
    val sscc: String,
    val postalCode: String?,
    var status: Status = Status.PENDING,
    var shipmentId: String? = null,
    var message: String? = null,
) {
    enum class Status { PENDING, LOOKING_UP, FOUND, NOT_FOUND, ERROR }
}

/** Keeps the scan list on the device (survives app restarts). */
class ScanStore(context: Context) {
    private val prefs = context.getSharedPreferences("scans", Context.MODE_PRIVATE)
    val records: MutableList<ScanRecord> = load()

    fun save() {
        val arr = JSONArray()
        records.forEach { r ->
            arr.put(JSONObject().apply {
                put("id", r.id); put("scannedAt", r.scannedAt); put("sscc", r.sscc)
                put("postalCode", r.postalCode ?: JSONObject.NULL)
                put("status", r.status.name)
                put("shipmentId", r.shipmentId ?: JSONObject.NULL)
                put("message", r.message ?: JSONObject.NULL)
            })
        }
        prefs.edit().putString("records", arr.toString()).apply()
    }

    private fun load(): MutableList<ScanRecord> {
        val json = prefs.getString("records", null) ?: return mutableListOf()
        val arr = JSONArray(json)
        return MutableList(arr.length()) { i ->
            val o = arr.getJSONObject(i)
            ScanRecord(
                id = o.getLong("id"),
                scannedAt = o.getLong("scannedAt"),
                sscc = o.getString("sscc"),
                postalCode = o.optStringOrNull("postalCode"),
                // A lookup interrupted by closing the app goes back in the queue.
                status = ScanRecord.Status.valueOf(o.getString("status")).let {
                    if (it == ScanRecord.Status.LOOKING_UP) ScanRecord.Status.PENDING else it
                },
                shipmentId = o.optStringOrNull("shipmentId"),
                message = o.optStringOrNull("message"),
            )
        }
    }

    fun toCsv(): String = buildString {
        appendLine("scanned_at,sscc,postal_code,shipment_id,status")
        records.forEach { r ->
            val time = java.text.SimpleDateFormat("yyyy-MM-dd HH:mm:ss", java.util.Locale.US)
                .format(java.util.Date(r.scannedAt))
            appendLine(listOf(time, r.sscc, r.postalCode ?: "", r.shipmentId ?: "", r.status.name)
                .joinToString(",") { "\"" + it.replace("\"", "\"\"") + "\"" })
        }
    }

    private fun JSONObject.optStringOrNull(key: String): String? =
        if (isNull(key)) null else optString(key)
}
