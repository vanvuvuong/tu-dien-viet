package vn.offline.tudien

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import org.json.JSONObject
import java.io.FileOutputStream
import java.security.MessageDigest

data class WordRef(val key: String, val headword: String, val preview: String = "")
data class Word(val key: String, val headword: String, val body: String, val source: String)

/** One read-only, prebuilt database; personal data stays in SharedPreferences. */
class DictionaryDb private constructor(private val db: SQLiteDatabase, val info: JSONObject) {
    val fingerprint: String get() = info.getString("sha256")

    fun cards(): List<WordRef> = refs(
        "SELECT normalized, MIN(headword), '' FROM entries WHERE eligible=1 " +
            "GROUP BY normalized ORDER BY normalized", emptyArray()
    )

    fun search(query: String, inDefinitions: Boolean = false, alphabet: String? = null, offset: Int = 0): List<WordRef> {
        val normalized = WordLogic.normalized(query)
        val key = WordLogic.folded(query)
        val arguments = mutableListOf<String>()
        val where = if (alphabet != null) {
            val prefixes = WordLogic.indexPrefixes(alphabet)
            prefixes.forEach { arguments.addAll(listOf(it, it + '\uFFFF')) }
            "(" + prefixes.joinToString(" OR ") { "(normalized >= ? AND normalized < ?)" } + ")"
        } else if (key.isEmpty()) "1=1" else {
            arguments.addAll(listOf(key, key + '\uFFFF'))
            var clause = "(search_key >= ? AND search_key < ?)"
            val match = WordLogic.ftsQuery(query)
            if (inDefinitions && match.isNotEmpty()) {
                clause += " OR id IN (SELECT rowid FROM entries_fts WHERE entries_fts MATCH ?)"
                arguments.add(match)
            }
            "($clause)"
        }
        arguments.addAll(listOf(normalized, key))
        return refs(
            "SELECT normalized, MIN(headword), MIN(substr(body,1,150)) FROM entries WHERE $where " +
                "GROUP BY normalized ORDER BY MIN(CASE WHEN normalized=? THEN 0 " +
                "WHEN search_key=? THEN 1 ELSE 2 END), normalized LIMIT 81 OFFSET ${offset.coerceAtLeast(0)}", arguments.toTypedArray()
        )
    }

    fun find(key: String): Word? {
        val meanings = mutableListOf<String>()
        val pages = linkedSetOf<Int>()
        val sources = linkedSetOf<String>()
        var headword = ""
        db.rawQuery(
            "SELECT headword,body,page,source,homonym FROM entries WHERE normalized=? ORDER BY homonym,id",
            arrayOf(key)
        ).use { cursor ->
            val multiple = cursor.count > 1
            while (cursor.moveToNext()) {
                if (headword.isEmpty()) headword = cursor.getString(0)
                val homonym = cursor.getInt(4)
                val label = if (multiple) "${cursor.getString(0)}${if (homonym > 0) " ($homonym)" else ""}\n" else ""
                meanings.add(label + cursor.getString(1))
                if (!cursor.isNull(2)) pages.add(cursor.getInt(2))
                cursor.getString(3).takeIf { it.isNotBlank() }?.let(sources::add)
            }
        }
        if (meanings.isEmpty()) return null
        val source = buildList {
            addAll(sources)
            if (pages.isNotEmpty()) add("Trang PDF: ${pages.joinToString(", ")}")
        }.joinToString("\n")
        return Word(key, headword, meanings.joinToString("\n\n"), source)
    }

    private fun refs(sql: String, args: Array<String>): List<WordRef> = buildList {
        db.rawQuery(sql, args).use { cursor ->
            while (cursor.moveToNext()) add(WordRef(cursor.getString(0), cursor.getString(1), cursor.getString(2)))
        }
    }

    fun close() = db.close()

    companion object {
        @Synchronized
        fun open(context: Context): DictionaryDb {
            val preferences = context.getSharedPreferences("dictionary", Context.MODE_PRIVATE)
            val imported = preferences.getString("override", null)?.let { raw ->
                try { JSONObject(raw) } catch (_: Exception) { null }
            }?.takeIf { metadata ->
                val hash = metadata.optString("sha256")
                hash.matches(Regex("[0-9a-f]{64}")) && context.getDatabasePath("dictionary-$hash.sqlite").exists()
            }
            val info = imported ?: context.assets.open("dictionary.json").bufferedReader().use { JSONObject(it.readText()) }
            val hash = info.getString("sha256")
            require(hash.matches(Regex("[0-9a-f]{64}"))) { "Database checksum is invalid" }
            val target = context.getDatabasePath("dictionary-$hash.sqlite")
            target.parentFile!!.mkdirs()
            if (!target.exists()) {
                val temporary = java.io.File(target.path + ".tmp")
                try {
                    FileOutputStream(temporary).use { output ->
                        context.assets.open("dictionary.sqlite").use { it.copyTo(output) }
                        output.fd.sync()
                    }
                    val digest = MessageDigest.getInstance("SHA-256")
                    temporary.inputStream().use { input ->
                        val buffer = ByteArray(32768)
                        while (true) {
                            val n = input.read(buffer)
                            if (n < 0) break
                            digest.update(buffer, 0, n)
                        }
                    }
                    require(digest.digest().joinToString("") { "%02x".format(it) } == hash) { "Database checksum mismatch" }
                    check(temporary.renameTo(target)) { "Could not install dictionary" }
                } finally {
                    temporary.delete()
                }
            }
            val db = SQLiteDatabase.openDatabase(target.path, null,
                SQLiteDatabase.OPEN_READONLY or SQLiteDatabase.NO_LOCALIZED_COLLATORS)
            try {
                check(db.version == 1) { "Unsupported dictionary schema" }
                db.rawQuery("SELECT normalized,headword,body,page,source,homonym,search_key,eligible FROM entries LIMIT 0", null).close()
                // Only obsolete, app-owned content databases are removed. Preferences are separate.
                context.databaseList().filter { it.startsWith("dictionary-") && it.endsWith(".sqlite") && it != target.name }
                    .forEach { context.deleteDatabase(it) }
                return DictionaryDb(db, info)
            } catch (error: Exception) {
                db.close()
                throw error
            }
        }
    }
}
