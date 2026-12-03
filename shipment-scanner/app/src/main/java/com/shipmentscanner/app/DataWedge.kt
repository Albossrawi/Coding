package com.shipmentscanner.app

import android.content.Context
import android.content.Intent
import android.os.Bundle

/**
 * Configures Zebra DataWedge (built into the TC77) so that every hardware scan is sent to
 * this app as a broadcast intent instead of being typed in as keystrokes.
 *
 * Uses the DataWedge intent API: https://techdocs.zebra.com/datawedge/latest/guide/api/
 */
object DataWedge {
    const val SCAN_ACTION = "com.shipmentscanner.app.SCAN"
    const val EXTRA_DATA = "com.symbol.datawedge.data_string"
    const val EXTRA_LABEL_TYPE = "com.symbol.datawedge.label_type"

    private const val DW_ACTION = "com.symbol.datawedge.api.ACTION"
    private const val PROFILE_NAME = "ShipmentScanner"

    /** Creates (or updates) a DataWedge profile bound to this app. Safe to call on every start. */
    fun configure(context: Context) {
        send(context, "com.symbol.datawedge.api.CREATE_PROFILE", PROFILE_NAME)

        val profile = Bundle().apply {
            putString("PROFILE_NAME", PROFILE_NAME)
            putString("PROFILE_ENABLED", "true")
            putString("CONFIG_MODE", "UPDATE")
            putParcelableArray("APP_LIST", arrayOf(Bundle().apply {
                putString("PACKAGE_NAME", context.packageName)
                putStringArray("ACTIVITY_LIST", arrayOf("*"))
            }))
            putParcelableArrayList("PLUGIN_CONFIG", arrayListOf(
                Bundle().apply {
                    putString("PLUGIN_NAME", "BARCODE")
                    putString("RESET_CONFIG", "true")
                    putBundle("PARAM_LIST", Bundle().apply {
                        putString("scanner_selection", "auto")
                        putString("scanner_input_enabled", "true")
                        putString("decoder_code128", "true")
                        putString("decoder_gs1_databar", "true")
                        putString("decoder_i2of5", "true")
                        putString("decoder_qrcode", "true")
                        putString("decoder_datamatrix", "true")
                    })
                },
                Bundle().apply {
                    putString("PLUGIN_NAME", "INTENT")
                    putString("RESET_CONFIG", "true")
                    putBundle("PARAM_LIST", Bundle().apply {
                        putString("intent_output_enabled", "true")
                        putString("intent_action", SCAN_ACTION)
                        putString("intent_delivery", "2") // 2 = broadcast
                    })
                },
                Bundle().apply {
                    // Turn off keystroke output so scans don't get typed into text fields.
                    putString("PLUGIN_NAME", "KEYSTROKE")
                    putString("RESET_CONFIG", "true")
                    putBundle("PARAM_LIST", Bundle().apply {
                        putString("keystroke_output_enabled", "false")
                    })
                },
            ))
        }
        send(context, "com.symbol.datawedge.api.SET_CONFIG", profile)
    }

    private fun send(context: Context, extraKey: String, value: Any) {
        val intent = Intent(DW_ACTION).setPackage("com.symbol.datawedge")
        when (value) {
            is String -> intent.putExtra(extraKey, value)
            is Bundle -> intent.putExtra(extraKey, value)
        }
        context.sendBroadcast(intent)
    }
}
