package vn.offline.tudien

import java.text.Normalizer
import java.text.SimpleDateFormat
import java.util.Collections
import java.util.Date
import java.util.Locale
import java.util.Random
import java.util.TimeZone

/** Shared normalization rules: tools/importer/import_ocr.py uses the same steps. */
object WordLogic {
    val alphabet = listOf("A", "Ă", "Â", "B", "C", "D", "Đ", "E", "Ê", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O", "Ô", "Ơ", "P", "Q", "R", "S", "T", "U", "Ư", "V", "W", "X", "Y", "Z")

    fun indexPrefixes(letter: String): List<String> {
        val key = normalized(letter)
        val forms = mapOf("a" to "aàảãáạ", "ă" to "ăằẳẵắặ", "â" to "âầẩẫấậ", "e" to "eèẻẽéẹ",
            "ê" to "êềểễếệ", "i" to "iìỉĩíị", "o" to "oòỏõóọ", "ô" to "ôồổỗốộ",
            "ơ" to "ơờởỡớợ", "u" to "uùủũúụ", "ư" to "ưừửữứự", "y" to "yỳỷỹýỵ")
        return forms[key]?.map { it.toString() } ?: listOf(key)
    }

    fun normalized(text: String): String = Normalizer.normalize(text, Normalizer.Form.NFC)
        .trim().replace(Regex("[\\s\\p{Z}\\u0085]+"), " ").lowercase(Locale.ROOT)

    fun folded(text: String): String = Normalizer.normalize(normalized(text), Normalizer.Form.NFD)
        .replace(Regex("\\p{M}+"), "").replace('đ', 'd')

    fun ftsQuery(text: String): String = Regex("[\\p{L}\\p{N}]+")
        .findAll(folded(text)).take(8).joinToString(" AND ") { "\"${it.value}*\"" }

    fun dayKey(date: Date = Date(), zone: TimeZone = TimeZone.getDefault()): String =
        SimpleDateFormat("yyyy-MM-dd", Locale.ROOT).apply { timeZone = zone }.format(date)

    fun dailyCandidate(keys: List<String>, recent: Set<String>, random: Random): String? {
        val unseen = keys.filterNot { it in recent }
        val pool = unseen.ifEmpty { keys }
        return pool.takeIf { it.isNotEmpty() }?.let { it[random.nextInt(it.size)] }
    }

    fun shuffled(keys: List<String>, seed: Long, avoidFirst: String = ""): List<String> {
        val result = keys.distinct().sorted().toMutableList()
        Collections.shuffle(result, Random(seed))
        if (result.size > 1 && result.first() == avoidFirst) Collections.swap(result, 0, 1)
        return result
    }

    fun speechChunks(text: String, limit: Int = 3500): List<String> {
        require(limit > 1)
        var remaining = text.trim()
        val chunks = mutableListOf<String>()
        while (remaining.length > limit) {
            var end = remaining.lastIndexOf(' ', limit).takeIf { it > limit / 2 } ?: limit
            if (Character.isHighSurrogate(remaining[end - 1])) end--
            chunks.add(remaining.substring(0, end).trim())
            remaining = remaining.substring(end).trim()
        }
        if (remaining.isNotEmpty()) chunks.add(remaining)
        return chunks
    }
}
