package vn.offline.tudien

import android.content.Context
import android.content.ContextWrapper
import android.app.Activity
import android.app.Instrumentation
import android.os.Bundle
import org.json.JSONObject
import java.io.File
import java.io.StringReader
import java.io.StringWriter
import java.util.UUID

/** Runs against real Android SQLite in isolated cache directories, not the user's workspace. */
class AdminStoreInstrumentation : Instrumentation() {
    private val directories = mutableListOf<File>()
    override fun onCreate(arguments: Bundle?) { super.onCreate(arguments); start() }
    override fun onStart() {
        try {
            testPersistenceSearchUndoSplitAndExportImportRoundTrip()
            finish(Activity.RESULT_OK, Bundle().apply { putString("stream", "OK: Admin SQLite persistence, FTS, split, undo/redo and export/import round-trip.\n") })
        } catch (error: Throwable) {
            finish(Activity.RESULT_CANCELED, Bundle().apply { putString("stream", error.stackTraceToString()) })
        } finally { directories.forEach { it.deleteRecursively() } }
    }
    private fun isolated(): Context {
        val directory = File(targetContext.cacheDir, "admin-test-" + UUID.randomUUID()).apply { mkdirs() }
        directories.add(directory)
        return object : ContextWrapper(targetContext) {
            override fun getDatabasePath(name: String) = File(directory, name)
            override fun databaseList() = directory.list() ?: emptyArray()
            override fun deleteDatabase(name: String) = getDatabasePath(name).delete()
        }
    }

    fun testPersistenceSearchUndoSplitAndExportImportRoundTrip() {
        val workspace = isolated()
        var store = AdminStore.open(workspace)
        try {
            val original = store.search("").first().entry
            val changed = original.copy(body = "đg. Điệnthoạikiểmthử. cây thử d. 1 Một. 2 Hai. 3 Ba. 4 Bốn. 5 Năm. 6 Sáu.", adminNote = "Ghi chú trên máy.")
            store.save(original, changed)
            assertTrue(store.search("dienthoaikiemthu", inBody = true).any { it.entry.id == original.id })
            val (first, child) = changed.split(changed.body.indexOf("cây thử"), "cây thử")
            store.change(mapOf(changed.id to changed, child.id to null), mapOf(first.id to first, child.id to child))
            assertTrue(store.find(child.id)!!.body.endsWith("6 Sáu."))
            assertTrue(store.undo())
            assertNull(store.find(child.id))
            assertEquals(changed, store.find(changed.id))
            assertEquals(1, store.stats().changed)
            assertEquals(1, store.search("", modifiedOnly = true).size)
            assertTrue(store.undo(true))
            val output = StringWriter()
            assertEquals(2, store.exportPatch(output))
            val patch = output.toString()
            assertEquals(4L, JSONObject(patch).getLong("revision"))
            store.close()
            store = AdminStore.open(workspace)
            assertEquals(first, store.find(first.id))
            assertEquals(child, store.find(child.id))
            val restored = AdminStore.open(isolated())
            try {
                assertEquals(2, restored.importPatch(StringReader(patch)))
                assertEquals(first, restored.find(first.id))
                assertEquals(child, restored.find(child.id))
                assertEquals(0, restored.importPatch(StringReader(patch)))
                val full = StringWriter()
                assertTrue(restored.exportDictionary(full) > 0)
                assertTrue(full.toString().lineSequence().any { it.contains(child.id) })
            } finally { restored.close() }
        } finally { store.close() }
    }

    private fun assertTrue(value: Boolean) { check(value) { "Expected true" } }
    private fun assertNull(value: Any?) { check(value == null) { "Expected null, got $value" } }
    private fun assertEquals(expected: Any?, actual: Any?) { check(expected == actual) { "Expected $expected, got $actual" } }
}
