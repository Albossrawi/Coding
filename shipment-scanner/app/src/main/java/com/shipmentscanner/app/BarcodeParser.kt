package com.shipmentscanner.app

/**
 * Works out what a scanned label barcode is.
 *
 * DSV parcel labels carry two barcodes:
 *  - an SSCC (GS1-128, Application Identifier "00" + 18 digits), e.g. 00370733748741475842
 *  - a postal code barcode (often GS1-128 AI "420" + postal code, sometimes the bare code)
 */
object BarcodeParser {

    sealed class Result {
        /** [full] is the 20-digit "00"-prefixed value printed on the label, [sscc] the 18 digits. */
        data class Sscc(val full: String, val sscc: String) : Result()
        data class PostalCode(val code: String) : Result()
        data class Unknown(val raw: String) : Result()
    }

    private const val GS = '\u001D' // FNC1 separator some scanners transmit

    fun parse(raw: String): Result {
        val cleaned = clean(raw)
        if (cleaned.isEmpty()) return Result.Unknown(raw)

        // SSCC: "00" + 18 digits, or just the 18 digits.
        if (cleaned.length == 20 && cleaned.startsWith("00") && cleaned.all { it.isDigit() }) {
            val sscc = cleaned.substring(2)
            if (isValidGs1CheckDigit(sscc)) return Result.Sscc(cleaned, sscc)
        }
        if (cleaned.length == 18 && cleaned.all { it.isDigit() } && isValidGs1CheckDigit(cleaned)) {
            return Result.Sscc("00$cleaned", cleaned)
        }

        // Postal code: GS1 AI 420 (ship-to postal code) or AI 421 (with 3-digit ISO country).
        if (cleaned.startsWith("420") && cleaned.length in 4..23) {
            return Result.PostalCode(cleaned.substring(3))
        }
        if (cleaned.startsWith("421") && cleaned.length in 7..15) {
            return Result.PostalCode(cleaned.substring(6))
        }
        // A bare postal code: short, mostly digits/letters (covers DK/SE/DE/UK style codes).
        if (cleaned.length in 3..10 && cleaned.matches(Regex("[A-Za-z0-9 -]+"))) {
            return Result.PostalCode(cleaned)
        }
        return Result.Unknown(cleaned)
    }

    /** Strips AIM symbology prefixes (e.g. "]C1"), FNC1 characters, brackets and whitespace. */
    fun clean(raw: String): String {
        var s = raw.trim()
        if (s.length >= 3 && s[0] == ']') s = s.substring(3)
        s = s.replace(GS.toString(), "")
        // Human-readable form such as "(00) 3 7073374 874147584 2"
        if (s.startsWith("(")) s = s.replace("(", "").replace(")", "").replace(" ", "")
        return s.trim()
    }

    /** GS1 mod-10 check digit: weights 3,1,3,1... from the right, excluding the check digit. */
    fun isValidGs1CheckDigit(digits: String): Boolean {
        if (digits.length < 2 || !digits.all { it.isDigit() }) return false
        val body = digits.dropLast(1)
        val sum = body.reversed().mapIndexed { i, c -> (c - '0') * if (i % 2 == 0) 3 else 1 }.sum()
        return (10 - sum % 10) % 10 == digits.last() - '0'
    }
}
