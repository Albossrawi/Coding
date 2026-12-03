package com.shipmentscanner.app

import android.graphics.Color
import android.view.LayoutInflater
import android.view.ViewGroup
import androidx.recyclerview.widget.RecyclerView
import com.shipmentscanner.app.databinding.ItemScanBinding
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class ScanAdapter(
    private val records: List<ScanRecord>,
    private val onClick: (ScanRecord) -> Unit,
) : RecyclerView.Adapter<ScanAdapter.Holder>() {

    class Holder(val b: ItemScanBinding) : RecyclerView.ViewHolder(b.root)

    private val timeFormat = SimpleDateFormat("HH:mm:ss", Locale.getDefault())

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int) =
        Holder(ItemScanBinding.inflate(LayoutInflater.from(parent.context), parent, false))

    override fun getItemCount() = records.size

    override fun onBindViewHolder(h: Holder, position: Int) {
        val r = records[position]
        h.b.sscc.text = r.sscc
        h.b.details.text = buildString {
            append(timeFormat.format(Date(r.scannedAt)))
            r.postalCode?.let { append("  •  Postal code $it") }
        }
        h.b.result.text = when (r.status) {
            ScanRecord.Status.PENDING -> "Waiting…"
            ScanRecord.Status.LOOKING_UP -> "Looking up on myDSV…"
            ScanRecord.Status.FOUND -> "Shipment ID: ${r.shipmentId}"
            ScanRecord.Status.NOT_FOUND -> "Not found" + (r.message?.let { ": $it" } ?: "")
            ScanRecord.Status.ERROR -> "Error" + (r.message?.let { ": $it" } ?: "")
        }
        h.b.result.setTextColor(when (r.status) {
            ScanRecord.Status.FOUND -> Color.rgb(0x1B, 0x7F, 0x3B)
            ScanRecord.Status.NOT_FOUND, ScanRecord.Status.ERROR -> Color.rgb(0xC6, 0x28, 0x28)
            else -> Color.GRAY
        })
        h.b.root.setOnClickListener { onClick(r) }
    }
}
