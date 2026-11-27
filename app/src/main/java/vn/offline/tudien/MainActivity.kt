package vn.offline.tudien

import android.app.Activity
import android.app.AlertDialog
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.graphics.Rect
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.text.Editable
import android.text.TextWatcher
import android.util.Log
import android.util.TypedValue
import android.view.GestureDetector
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.InputMethodManager
import android.widget.BaseAdapter
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.ListView
import android.widget.PopupMenu
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import android.widget.AbsListView
import android.widget.ImageButton
import android.widget.ProgressBar
import android.window.OnBackInvokedDispatcher
import org.json.JSONArray
import org.json.JSONObject
import java.util.Random
import java.util.concurrent.Executors
import kotlin.math.abs

/** A single native screen. Database work always runs on the one background worker. */
class MainActivity : Activity() {
    private val prefs by lazy { getSharedPreferences("reader", Context.MODE_PRIVATE) }
    private val worker = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    @Volatile private var database: DictionaryDb? = null
    private var ready = false
    private var tab = 0
    private var searchRequest = 0
    private var cardRequest = 0
    private var busy = false
    private var cards = emptyList<WordRef>()
    private var navigator: WordNavigator? = null
    private var currentWord: Word? = null
    private var shownDay = ""
    private var indexPrefix: String? = null
    private var hasMore = false
    private var loadingResults = false
    private lateinit var reader: ReaderTools
    private val rows = mutableListOf<WordRef>()
    private lateinit var query: EditText
    private lateinit var searchBody: CheckBox
    private lateinit var results: ListView
    private lateinit var status: TextView
    private lateinit var scroll: ScrollView
    private lateinit var wordView: TextView
    private lateinit var bodyView: TextView
    private lateinit var sourceView: TextView
    private lateinit var caption: TextView
    private lateinit var favorite: Button
    private lateinit var previous: Button
    private lateinit var next: Button
    private lateinit var randomWord: Button
    private var wordRequest = 0
    private var wordDialog: AlertDialog? = null
    private lateinit var gestures: GestureDetector
    private var swipeStartedOnCard = false
    private val adapter = WordAdapter()
    private val searchTask = Runnable { search() }
    private val dayTimer = object : Runnable {
        override fun run() {
            if (ready && tab == 1 && shownDay != WordLogic.dayKey()) showToday()
            main.postDelayed(this, 60_000)
        }
    }

    override fun onCreate(state: Bundle?) {
        setTheme(if (prefs.getBoolean("dark", false)) R.style.AppTheme_Dark else R.style.AppTheme)
        super.onCreate(state)
        setContentView(R.layout.activity_main)
        val root = findViewById<View>(R.id.root)
        root.setOnApplyWindowInsetsListener { _, insets ->
            root.setPadding(insets.systemWindowInsetLeft, insets.systemWindowInsetTop,
                insets.systemWindowInsetRight, insets.systemWindowInsetBottom)
            insets.consumeSystemWindowInsets()
        }
        root.requestApplyInsets()
        window.statusBarColor = color(R.attr.pageBackground)
        window.navigationBarColor = color(R.attr.pageBackground)
        if (!prefs.getBoolean("dark", false)) {
            window.decorView.systemUiVisibility = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or
                (if (Build.VERSION.SDK_INT >= 26) View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR else 0)
        }
        if (Build.VERSION.SDK_INT >= 33) {
            onBackInvokedDispatcher.registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT) { goBack() }
        }
        query = findViewById(R.id.query)
        searchBody = findViewById(R.id.search_body)
        results = findViewById(R.id.results)
        status = findViewById(R.id.search_status)
        scroll = findViewById(R.id.card_scroll)
        wordView = findViewById(R.id.card_word)
        bodyView = findViewById(R.id.card_body)
        sourceView = findViewById(R.id.card_source)
        caption = findViewById(R.id.card_caption)
        favorite = findViewById(R.id.card_favorite)
        previous = findViewById(R.id.previous)
        next = findViewById(R.id.next)
        randomWord = findViewById(R.id.random_word)
        bodyView.textSize = fontSize()
        reader = ReaderTools(this, prefs, ::openWord, ::selectLetter,
            { size -> bodyView.textSize = size }, { recreate() }, ::pickDictionary,
            { DictionaryImporter.restoreBundled(this); recreate() }, ::exportPersonalData, ::importPersonalData,
            { if (ready) "${database!!.info.optString("name")}\n${database!!.info.optInt("entries")} mục" else "Đang mở dữ liệu…" })
        reader.bindDefinitionSpeech(findViewById(R.id.card_read_definition)) { currentWord?.takeUnless { busy } }
        results.adapter = adapter
        results.setOnScrollListener(object : AbsListView.OnScrollListener {
            override fun onScrollStateChanged(view: AbsListView?, state: Int) = Unit
            override fun onScroll(view: AbsListView?, first: Int, visible: Int, total: Int) {
                if (ready && tab == 0 && hasMore && !loadingResults && total > 0 && first + visible >= total - 5) search(false)
            }
        })
        results.setOnItemClickListener { _, _, index, _ -> openWord(rows[index].key) }
        query.setText(state?.getString("query") ?: "")
        searchBody.isChecked = state?.getBoolean("search_body") ?: false
        query.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {
                if (WordLogic.normalized(s.toString()) != indexPrefix) indexPrefix = null
                scheduleSearch()
            }
            override fun afterTextChanged(s: Editable?) = Unit
        })
        query.setOnEditorActionListener { _, _, _ -> hideKeyboard(); search(); true }
        searchBody.setOnCheckedChangeListener { _, checked -> if (checked) indexPrefix = null; scheduleSearch() }
        listOf(R.id.tab_search, R.id.tab_daily, R.id.tab_random).forEachIndexed { index, id ->
            findViewById<Button>(id).setOnClickListener { selectTab(index) }
        }
        findViewById<Button>(R.id.menu_button).setOnClickListener(::showMenu)
        favorite.setOnClickListener { currentWord?.let { word -> toggleFavorite(word.key); updateFavorite() } }
        findViewById<ImageButton>(R.id.card_speak).setOnClickListener { currentWord?.let(reader::speak) }
        findViewById<ImageButton>(R.id.card_note).setOnClickListener { currentWord?.let { reader.editNote(it, ::updateNoteBadge) } }
        next.setOnClickListener { moveCard(1) }
        previous.setOnClickListener { moveCard(-1) }
        randomWord.setOnClickListener { jumpRandom() }
        gestures = GestureDetector(this, object : GestureDetector.SimpleOnGestureListener() {
            override fun onFling(first: MotionEvent?, last: MotionEvent, velocityX: Float, velocityY: Float): Boolean {
                if (first == null || !swipeStartedOnCard) return false
                val dx = last.x - first.x
                val dy = last.y - first.y
                if (abs(dx) < dp(72) || abs(dx) < abs(dy) * 1.5f || abs(velocityX) < dp(100)) return false
                moveCard(if (dx < 0) 1 else -1)
                return true
            }
        })
        selectTab(state?.getInt("tab") ?: prefs.getInt("tab", 0))
        async({
            val db = DictionaryDb.open(applicationContext)
            database = db
            db.cards()
        }, { loaded ->
            cards = loaded
            ready = true
            val info = database!!.info
            findViewById<TextView>(R.id.dataset_label).text =
                "${if (info.optBoolean("sample")) "DỮ LIỆU MẪU · " else ""}${info.optString("name")} · ${info.getInt("entries")} mục"
            prepareNavigator()
            selectTab(tab)
        }, { error ->
            findViewById<TextView>(R.id.dataset_label).text = "Không mở được dữ liệu từ điển."
            report(error)
        })
    }

    override fun onResume() {
        super.onResume()
        reader.setSpeechActive(true)
        main.post(dayTimer)
    }

    override fun onPause() {
        main.removeCallbacks(dayTimer)
        if (::reader.isInitialized) reader.setSpeechActive(false)
        super.onPause()
    }

    override fun onSaveInstanceState(state: Bundle) {
        state.putInt("tab", tab)
        state.putString("query", query.text.toString())
        state.putBoolean("search_body", searchBody.isChecked)
        super.onSaveInstanceState(state)
    }

    override fun onDestroy() {
        main.removeCallbacksAndMessages(null)
        scroll.animate().cancel()
        wordDialog?.dismiss()
        if (::reader.isInitialized) reader.close()
        worker.execute { database?.close(); database = null }
        worker.shutdown()
        super.onDestroy()
    }

    @Deprecated("Compatibility with Android 6–12")
    // API 33+ uses the OnBackInvokedDispatcher callback registered in onCreate.
    @SuppressLint("GestureBackNavigation")
    override fun onBackPressed() = goBack()

    private fun goBack() {
        if (tab != 0) selectTab(0) else finish()
    }

    override fun dispatchTouchEvent(event: MotionEvent): Boolean {
        if (::gestures.isInitialized && tab == 2) {
            if (event.actionMasked == MotionEvent.ACTION_DOWN) {
                val bounds = Rect()
                scroll.getGlobalVisibleRect(bounds)
                swipeStartedOnCard = bounds.contains(event.rawX.toInt(), event.rawY.toInt())
            }
            if (gestures.onTouchEvent(event)) {
                val cancel = MotionEvent.obtain(event).apply { action = MotionEvent.ACTION_CANCEL }
                super.dispatchTouchEvent(cancel)
                cancel.recycle()
                return true
            }
        }
        return super.dispatchTouchEvent(event)
    }

    private fun selectTab(selected: Int) {
        if (::reader.isInitialized) reader.stop()
        tab = selected.coerceIn(0, 2)
        prefs.edit().putInt("tab", tab).apply()
        searchRequest++
        cardRequest++
        wordRequest++
        wordDialog?.dismiss()
        currentWord = null
        busy = false
        loadingResults = false
        scroll.animate().cancel()
        scroll.translationX = 0f
        scroll.alpha = 1f
        findViewById<View>(R.id.search_pane).visibility = if (tab == 0) View.VISIBLE else View.GONE
        findViewById<View>(R.id.card_pane).visibility = if (tab == 0) View.GONE else View.VISIBLE
        findViewById<View>(R.id.card_navigation).visibility = if (tab == 2) View.VISIBLE else View.GONE
        listOf(R.id.tab_search, R.id.tab_daily, R.id.tab_random).forEachIndexed { index, id ->
            findViewById<Button>(id).apply {
                background = GradientDrawable().apply {
                    cornerRadius = dp(8).toFloat()
                    setColor(if (index == tab) color(android.R.attr.colorAccent) else Color.TRANSPARENT)
                }
                setTextColor(if (index == tab) {
                    if (prefs.getBoolean("dark", false)) Color.rgb(30, 32, 35) else Color.WHITE
                } else color(android.R.attr.textColorPrimary))
                val icon = resources.getDrawable(listOf(R.drawable.ic_search, R.drawable.ic_calendar, R.drawable.ic_shuffle)[index], theme).mutate()
                icon.setTint(currentTextColor)
                setCompoundDrawablesWithIntrinsicBounds(null, icon, null, null)
                compoundDrawablePadding = dp(4)
            }
        }
        if (tab != 0) hideKeyboard()
        if (!ready) {
            wordView.text = "Đang tải…"
            bodyView.text = ""
            favorite.isEnabled = false
            updateNavigation()
            return
        }
        when (tab) {
            0 -> search()
            1 -> showToday()
            2 -> navigator?.current?.let { loadCard(it) } ?: emptyCard()
        }
    }

    private fun scheduleSearch() {
        searchRequest++ // Invalidate an in-flight result as soon as the query changes.
        main.removeCallbacks(searchTask)
        main.postDelayed(searchTask, 180)
    }

    private fun search(reset: Boolean = true) {
        if (!ready || tab != 0) return
        if (!reset && (loadingResults || !hasMore)) return
        val request = if (reset) ++searchRequest else searchRequest
        val offset = if (reset) 0 else rows.size
        loadingResults = true
        val text = query.text.toString()
        val definitions = searchBody.isChecked
        val alphabet = indexPrefix
        status.text = "Đang tìm…"
        async({ database!!.search(text, definitions, alphabet, offset) }, { found ->
            if (request != searchRequest || tab != 0) return@async
            loadingResults = false
            hasMore = found.size > 80
            if (reset) rows.clear()
            rows.addAll(found.take(80))
            adapter.notifyDataSetChanged()
            if (reset) results.setSelection(0)
            status.text = when {
                rows.isEmpty() -> "Không tìm thấy. Thử bỏ dấu hoặc tìm trong phần nghĩa."
                hasMore -> "${rows.size} đầu mục · cuộn để xem tiếp"
                else -> "${rows.size} đầu mục · chạm để xem nghĩa"
            }
        }, { error -> if (request == searchRequest) { loadingResults = false; status.text = "Không tìm được dữ liệu." }; report(error) })
    }

    private fun selectLetter(letter: String) {
        searchBody.isChecked = false
        query.setText(WordLogic.normalized(letter))
        indexPrefix = WordLogic.normalized(letter)
        selectTab(0)
    }

    private fun prepareNavigator() {
        val keys = cards.map { it.key }
        val restored = stringList(prefs.getString("browse_history", "[]"))
        val legacy = if (restored.isEmpty() && prefs.getString("deck_version", "") == database!!.fingerprint && prefs.contains("deck_seed")) {
            WordLogic.shuffled(keys, prefs.getLong("deck_seed", 0), prefs.getString("deck_avoid", "").orEmpty())
                .getOrNull(prefs.getInt("deck_position", 0))
        } else null
        navigator = WordNavigator(keys, restored, prefs.getInt("browse_position", restored.lastIndex), legacy)
        saveNavigator()
    }

    private fun saveNavigator() {
        val saved = navigator?.snapshot() ?: return
        prefs.edit().putString("browse_history", JSONArray(saved.history).toString())
            .putInt("browse_position", saved.position).apply()
    }

    private fun moveCard(direction: Int) {
        if (!ready || busy || tab != 2) return
        val nav = navigator ?: return
        if (!(if (direction < 0) nav.back() else nav.next())) return
        saveNavigator()
        nav.current?.let { loadCard(it, direction) }
    }

    private fun jumpRandom() {
        if (!ready || busy || tab != 2) return
        val nav = navigator ?: return
        if (!nav.jumpRandom()) return
        saveNavigator()
        nav.current?.let { loadCard(it, 1) }
    }

    private fun showToday() {
        val day = WordLogic.dayKey()
        if (shownDay == day && currentWord != null) return
        shownDay = day
        val history = jsonArray(prefs.getString("daily_history", "[]"))
        val keys = cards.map { it.key }
        val today = (0 until history.length()).mapNotNull { history.optJSONObject(it) }
            .firstOrNull { it.optString("day") == day && it.optString("key") in keys }
        val recent = (0 until minOf(history.length(), 30)).mapNotNull { history.optJSONObject(it)?.optString("key") }.toSet()
        val key = today?.optString("key") ?: WordLogic.dailyCandidate(keys, recent, Random())
        if (key == null) { emptyCard(); return }
        if (today == null) {
            val updated = JSONArray().put(JSONObject().put("day", day).put("key", key))
            for (i in 0 until minOf(history.length(), 89)) {
                history.optJSONObject(i)?.takeIf { it.optString("day") != day }?.let(updated::put)
            }
            prefs.edit().putString("daily_history", updated.toString()).apply()
        }
        loadCard(key)
    }

    private fun loadCard(key: String, direction: Int = 0) {
        reader.stop()
        val request = ++cardRequest
        busy = true
        updateNavigation()
        async({ database!!.find(key) }, { word ->
            if (request != cardRequest) return@async
            if (word == null) { emptyCard(); return@async }
            val render = {
                currentWord = word
                wordView.text = word.headword
                bodyView.text = word.body
                sourceView.text = word.source
                scroll.scrollTo(0, 0)
                caption.text = if (tab == 1) "TỪ CỦA NGÀY · $shownDay" else "KHÁM PHÁ · ${(navigator?.catalogPosition ?: 0) + 1} / ${navigator?.size ?: 0}"
                findViewById<TextView>(R.id.card_hint).text = if (tab == 1)
                    "Mỗi ngày một từ · hoạt động hoàn toàn ngoại tuyến"
                else "Quay lại: lịch sử · Ngẫu nhiên: nhảy từ khác · Tiếp theo: đi tiếp"
                updateFavorite()
                updateNoteBadge()
                if (wordDialog == null && hasWindowFocus()) reader.autoSpeak(word)
            }
            val animations = Settings.Global.getFloat(contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) > 0
            if (direction == 0 || !animations) {
                render()
                busy = false
                updateNavigation()
            } else {
                scroll.animate().translationX(-direction * scroll.width.toFloat()).alpha(0f).setDuration(140).withEndAction {
                    if (request == cardRequest) {
                        render()
                        scroll.translationX = direction * scroll.width.toFloat()
                        scroll.animate().translationX(0f).alpha(1f).setDuration(180).withEndAction {
                            if (request == cardRequest) { busy = false; updateNavigation() }
                        }.start()
                    }
                }.start()
            }
        }, { error -> if (request == cardRequest) { busy = false; updateNavigation() }; report(error) })
    }

    private fun emptyCard() {
        reader.stop()
        currentWord = null
        busy = false
        wordView.text = "Chưa có từ"
        bodyView.text = "Bộ dữ liệu chưa có mục đủ điều kiện để giới thiệu. Mục đó vẫn có thể tra ở phần Tra từ."
        sourceView.text = ""
        caption.text = ""
        favorite.isEnabled = false
        updateNavigation()
    }

    private fun updateNavigation() {
        previous.isEnabled = ready && !busy && navigator?.canBack == true
        next.isEnabled = ready && !busy && navigator?.canNext == true
        randomWord.isEnabled = ready && !busy && navigator?.canRandom == true
        findViewById<ImageButton>(R.id.card_speak).isEnabled = ready && !busy && currentWord != null
        if (::reader.isInitialized) reader.refreshSpeechControls()
    }

    private fun updateFavorite() {
        favorite.isEnabled = currentWord != null
        val saved = currentWord?.key in favorites()
        favorite.text = if (saved) "★" else "☆"
        favorite.contentDescription = if (saved) "Bỏ lưu từ" else "Lưu từ yêu thích"
    }

    private fun updateNoteBadge() {
        val value = currentWord?.let { reader.note(it.key) }.orEmpty()
        findViewById<TextView>(R.id.card_note_badge).text = if (value.isBlank()) "Thêm ghi chú" else "Có ghi chú · chạm để sửa"
    }

    private fun favorites() = prefs.getStringSet("favorites", emptySet()).orEmpty().toMutableSet()

    private fun toggleFavorite(key: String): Boolean {
        val saved = favorites()
        if (!saved.add(key)) saved.remove(key)
        prefs.edit().putStringSet("favorites", saved).apply()
        return key in saved
    }

    private fun openWord(key: String) {
        if (!ready) return
        val request = ++wordRequest
        wordDialog?.dismiss()
        reader.stop()
        hideKeyboard()
        async({ database!!.find(key) }, { word ->
            if (request != wordRequest) return@async
            if (word == null) { toast("Mục này không có trong bộ dữ liệu hiện tại."); return@async }
            val history = listOf(key) + stringList(prefs.getString("history", "[]")).filterNot { it == key }.take(49)
            prefs.edit().putString("history", JSONArray(history).toString()).apply()
            val dialog = AlertDialog.Builder(this).setTitle(word.headword)
                .setView(reader.definitionView(word, { key in favorites() }, { toggleFavorite(key); updateFavorite() }, ::updateNoteBadge))
                .setPositiveButton("Đóng", null).create()
            wordDialog = dialog
            dialog.setOnDismissListener {
                if (wordDialog === dialog) { wordDialog = null; reader.stop() }
            }
            dialog.show()
            reader.autoSpeak(word)
        })
    }

    private fun showMenu(anchor: View) {
        reader.menu(anchor, listOf(
            Triple(R.drawable.ic_saved, "Từ đã lưu") { showList("Từ đã lưu", favorites().sorted()) },
            Triple(R.drawable.ic_history, "Lịch sử") {
                reader.navigation("Lịch sử", "Chọn danh sách muốn mở.", listOf(
                    ReaderAction("Lịch sử tra", "Xem lại những từ đã mở", R.drawable.ic_history) {
                        showList("Lịch sử tra", stringList(prefs.getString("history", "[]")))
                    },
                    ReaderAction("Từ của các ngày", "Mở danh sách từ được giới thiệu mỗi ngày", R.drawable.ic_calendar) {
                        val entries = jsonArray(prefs.getString("daily_history", "[]"))
                        val days = (0 until entries.length()).mapNotNull { entries.optJSONObject(it) }
                        showList("Từ của các ngày", days.map { it.optString("key") }, days.map { it.optString("day") })
                    }
                ))
            },
            Triple(R.drawable.ic_shuffle, "Từ ngẫu nhiên") { selectTab(2) },
            Triple(R.drawable.ic_note, "Ghi chú") { reader.showNotes() },
            Triple(R.drawable.ic_search, "Chỉ mục các từ · A–Z") { reader.showIndex() },
            Triple(R.drawable.ic_book, "Nội dung và cấu tạo") { reader.showGuide() },
            Triple(R.drawable.ic_settings, "Cài đặt") { reader.settings() },
            Triple(R.drawable.ic_info, "Thông tin và giấy phép") { showAbout() }
        ))
    }

    private fun showAbout() {
        val version = packageManager.getPackageInfo(packageName, 0).versionName
        val data = if (ready) "${database!!.info.optString("name")}\n${database!!.info.optInt("entries")} mục\n" +
            "Giấy phép dữ liệu: ${database!!.info.optString("license", "Dữ liệu riêng do người dùng cung cấp")}"
            else "Đang mở dữ liệu…"
        AlertDialog.Builder(this).setTitle("Từ điển Việt · $version")
            .setMessage("© 2026 Từ điển Việt contributors\nMã nguồn: AGPL-3.0-or-later\nCó thể chia sẻ và sửa đổi theo giấy phép; phần mềm không có bảo đảm.\nAndroid 6.0+ · hoạt động ngoại tuyến\n\n$data\n\nGiấy phép mã nguồn không thay thế giấy phép của bộ từ điển được nhập.")
            .setPositiveButton("Đóng", null).setNeutralButton("Giấy phép") { _, _ -> reader.licenses() }.show()
    }

    private fun documentIntent(action: String, request: Int, title: String? = null) {
        val intent = Intent(action).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "*/*"
            if (action == Intent.ACTION_CREATE_DOCUMENT) {
                type = "application/json"
                putExtra(Intent.EXTRA_TITLE, title)
            } else putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("application/json", "application/jsonl", "application/x-ndjson", "application/x-jsonlines", "application/octet-stream", "text/*"))
        }
        try { startActivityForResult(intent, request) }
        catch (_: android.content.ActivityNotFoundException) { toast("Điện thoại không có trình chọn tệp.") }
    }

    private fun pickDictionary() = documentIntent(Intent.ACTION_OPEN_DOCUMENT, 1001)
    private fun exportPersonalData() = documentIntent(Intent.ACTION_CREATE_DOCUMENT, 1002, "tu-dien-viet-ghi-chu.json")
    private fun importPersonalData() = documentIntent(Intent.ACTION_OPEN_DOCUMENT, 1003)

    @Deprecated("Native document picker compatibility with Android 6+")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        val uri = data?.data ?: return
        if (resultCode != RESULT_OK || requestCode !in 1001..1003) return
        val progress = AlertDialog.Builder(this).setTitle(if (requestCode == 1001) "Đang nhập từ điển…" else "Đang xử lý ghi chú…")
            .setView(ProgressBar(this)).setCancelable(false).show()
        when (requestCode) {
            1001 -> async({ DictionaryImporter.importJsonl(applicationContext, uri) }, { info ->
                progress.dismiss(); toast("Đã nhập ${info.getInt("entries")} mục."); recreate()
            }, { error -> progress.dismiss(); toast(error.message ?: "Không nhập được tệp.") })
            1002 -> async({
                val json = reader.backup().toString(2)
                contentResolver.openOutputStream(uri, "wt")!!.bufferedWriter(Charsets.UTF_8).use { it.write(json) }
            }, { progress.dismiss(); toast("Đã lưu bản sao ghi chú và từ yêu thích.") }, { error -> progress.dismiss(); report(error) })
            1003 -> async({
                val text = contentResolver.openInputStream(uri)!!.bufferedReader(Charsets.UTF_8).use { input ->
                    val result = StringBuilder()
                    val buffer = CharArray(8192)
                    while (true) {
                        val size = input.read(buffer)
                        if (size < 0) break
                        require(result.length + size <= 8 * 1024 * 1024) { "Bản sao lưu quá lớn." }
                        result.append(buffer, 0, size)
                    }
                    result.toString().removePrefix("\uFEFF")
                }
                reader.restoreBackup(JSONObject(text))
            }, { count -> progress.dismiss(); updateNoteBadge(); updateFavorite(); toast("Đã nhập $count ghi chú.") },
                { error -> progress.dismiss(); toast(error.message ?: "Bản sao lưu không hợp lệ.") })
        }
    }

    private fun showList(title: String, keys: List<String>, labels: List<String> = emptyList()) {
        if (!ready) return
        if (keys.isEmpty()) { toast("Danh sách đang trống."); return }
        async({ keys.mapIndexedNotNull { index, key -> database!!.find(key)?.let {
            key to (labels.getOrNull(index)?.let { date -> "$date · " }.orEmpty() + it.headword)
        } } }, { found ->
            if (found.isEmpty()) { toast("Các từ đã lưu không có trong bộ dữ liệu hiện tại."); return@async }
            reader.navigation(title, "Chạm một từ để mở phần giải nghĩa.", found.map { (key, label) ->
                ReaderAction(label, "Mở giải nghĩa") { openWord(key) }
            })
        })
    }

    private inner class WordAdapter : BaseAdapter() {
        override fun getCount() = rows.size
        override fun getItem(position: Int) = rows[position]
        override fun getItemId(position: Int) = position.toLong()
        override fun getView(position: Int, recycled: View?, parent: ViewGroup): View {
            val row = recycled ?: LayoutInflater.from(this@MainActivity).inflate(android.R.layout.simple_list_item_2, parent, false)
            row.minimumHeight = dp(72)
            row.findViewById<TextView>(android.R.id.text1).apply {
                text = rows[position].headword
                textSize = 21f
                typeface = Typeface.SERIF
            }
            row.findViewById<TextView>(android.R.id.text2).apply {
                text = rows[position].preview.replace('\n', ' ')
                textSize = 13f
                maxLines = 2
                ellipsize = android.text.TextUtils.TruncateAt.END
            }
            return row
        }
    }

    private fun <T> async(task: () -> T, done: (T) -> Unit, failed: (Exception) -> Unit = ::report) {
        if (worker.isShutdown) return
        worker.execute {
            try {
                val value = task()
                main.post { if (!isDestroyed && !isFinishing) done(value) }
            } catch (error: Exception) {
                main.post { if (!isDestroyed && !isFinishing) failed(error) }
            }
        }
    }

    private fun color(attribute: Int): Int = TypedValue().also { theme.resolveAttribute(attribute, it, true) }.data
    private fun dp(value: Int) = (value * resources.displayMetrics.density).toInt()
    private fun fontSize() = prefs.getFloat("font_size", 20f)
    private fun jsonArray(value: String?): JSONArray = try { JSONArray(value ?: "[]") } catch (_: Exception) { JSONArray() }
    private fun stringList(value: String?): List<String> = jsonArray(value).let { array -> (0 until array.length()).map { array.optString(it) } }
    private fun toast(message: String) { Toast.makeText(this, message, Toast.LENGTH_SHORT).show() }
    private fun report(error: Exception) { Log.e("TuDienViet", "Operation failed", error); toast("Không đọc được dữ liệu. Thử mở lại ứng dụng.") }
    private fun hideKeyboard() { (getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager).hideSoftInputFromWindow(query.windowToken, 0); query.clearFocus() }
}
