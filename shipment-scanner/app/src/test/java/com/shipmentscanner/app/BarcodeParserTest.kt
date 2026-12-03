package com.shipmentscanner.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class BarcodeParserTest {

    @Test fun ssccWithAiPrefix() {
        val r = BarcodeParser.parse("00370733748741475842")
        assertEquals(BarcodeParser.Result.Sscc("00370733748741475842", "370733748741475842"), r)
    }

    @Test fun ssccWithoutAiPrefix() {
        val r = BarcodeParser.parse("370733748741475842")
        assertEquals(BarcodeParser.Result.Sscc("00370733748741475842", "370733748741475842"), r)
    }

    @Test fun ssccWithSymbologyIdAndFnc1() {
        val r = BarcodeParser.parse("]C1\u001D00370733748741475842")
        assertTrue(r is BarcodeParser.Result.Sscc)
    }

    @Test fun ssccHumanReadable() {
        val r = BarcodeParser.parse("(00) 3 7073374 874147584 2")
        assertTrue(r is BarcodeParser.Result.Sscc)
    }

    @Test fun badCheckDigitIsNotSscc() {
        val r = BarcodeParser.parse("00370733748741475843")
        assertTrue(r !is BarcodeParser.Result.Sscc)
    }

    @Test fun postalCodeWithAi420() {
        assertEquals(BarcodeParser.Result.PostalCode("2650"), BarcodeParser.parse("4202650"))
    }

    @Test fun barePostalCode() {
        assertEquals(BarcodeParser.Result.PostalCode("2650"), BarcodeParser.parse("2650"))
    }
}
