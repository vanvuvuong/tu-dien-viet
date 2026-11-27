package vn.offline.tudien

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.content.SharedPreferences
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.provider.Settings
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.text.Editable
import android.text.InputFilter
import android.text.TextWatcher
import android.text.Spannable
import android.text.SpannableString
import android.text.style.ForegroundColorSpan
import android.text.style.RelativeSizeSpan
import android.text.style.StyleSpan
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.*
import org.json.JSONArray
import org.json.JSONObject
import java.text.Collator
import java.util.Locale

data class ReaderAction(val title: String, val description: String = "", val icon: Int = R.drawable.ic_book, val action: () -> Unit)

/** Native settings, notes, reference pages and optional system speech. */
class ReaderTools(
    private val activity: Activity,
    private val prefs: SharedPreferences,
    private val openWord: (String) -> Unit,
    private val openIndex: (String) -> Unit,
    private val fontChanged: (Float) -> Unit,
    private val themeChanged: () -> Unit,
    private val importDictionary: () -> Unit,
    private val restoreDictionary: () -> Unit,
    private val exportNotes: () -> Unit,
    private val importNotes: () -> Unit,
    private val datasetDescription: () -> String,
) {
    private var engine: TextToSpeech? = null
    private var speechReady = false
    private var engineGeneration = 0L
    private data class SpeechRequest(val ticket: SpeechSession.Ticket, val text: String)
    private val speechSession = SpeechSession()
    private var pendingSpeech: SpeechRequest? = null
    private var lastUtterance: String? = null
    private val speechObservers = mutableSetOf<() -> Unit>()
    private val readingDialogs = mutableSetOf<AlertDialog>()
    private val main = android.os.Handler(android.os.Looper.getMainLooper())
    private var closed = false
    private var speechActive = false

    fun note(key: String): String = prefs.getString("note:$key", "").orEmpty()
    fun noteKeys(): Set<String> = prefs.getStringSet("note_keys", emptySet()).orEmpty().toSet()

    private fun saveNote(key: String, value: String) {
        val keys = noteKeys().toMutableSet()
        val edit = prefs.edit()
        if (value.isBlank()) { keys.remove(key); edit.remove("note:$key") }
        else { keys.add(key); edit.putString("note:$key", value.trim()) }
        edit.putStringSet("note_keys", keys).apply()
    }

    fun editNote(word: Word, changed: () -> Unit = {}) {
        val input = EditText(activity).apply {
            setText(note(word.key))
            textSize = fontSize()
            hint = "Cách dùng, ví dụ, điều cần nhớ…"
            minLines = 5
            maxLines = 12
            gravity = Gravity.TOP
            inputType = android.text.InputType.TYPE_CLASS_TEXT or android.text.InputType.TYPE_TEXT_FLAG_MULTI_LINE
            filters = arrayOf(InputFilter.LengthFilter(20_000))
        }
        AlertDialog.Builder(activity).setTitle("Ghi chú · ${word.headword}")
            .setView(padded(input)).setPositiveButton("Lưu") { _, _ -> saveNote(word.key, input.text.toString()); changed() }
            .setNegativeButton("Hủy", null)
            .setNeutralButton("Xóa ghi chú") { _, _ -> saveNote(word.key, ""); changed() }.show()
    }

    fun showNotes() {
        val all = noteKeys().sortedWith(Collator.getInstance(Locale("vi", "VN")))
        if (all.isEmpty()) { toast("Chưa có ghi chú. Mở một từ rồi chạm biểu tượng ghi chú."); return }
        val column = column()
        val search = EditText(activity).apply { hint = "Tìm từ hoặc nội dung ghi chú"; maxLines = 1 }
        val list = ListView(activity)
        val visible = all.toMutableList()
        val rows = object : BaseAdapter() {
            override fun getCount() = visible.size
            override fun getItem(position: Int) = visible[position]
            override fun getItemId(position: Int) = position.toLong()
            override fun getView(position: Int, recycled: View?, parent: ViewGroup): View {
                val key = visible[position]
                return navigationButton(ReaderAction(key, note(key).replace('\n', ' ').take(100), R.drawable.ic_note) {
                    list.performItemClick(list, position, position.toLong())
                })
            }
        }
        list.adapter = rows
        styleNavigationList(list)
        column.addView(search)
        column.addView(list, LinearLayout.LayoutParams(-1, minOf(dp(330), (activity.resources.displayMetrics.heightPixels * .5).toInt())))
        val dialog = AlertDialog.Builder(activity).setTitle("Ghi chú · ${all.size}")
            .setView(column).setNegativeButton("Đóng", null).create()
        list.setOnItemClickListener { _, _, index, _ ->
            val key = visible[index]
            AlertDialog.Builder(activity).setTitle(key).setMessage(note(key))
                .setPositiveButton("Sửa") { _, _ ->
                    editNote(Word(key, key, "", "")) { dialog.dismiss(); showNotes() }
                }.setNeutralButton("Xem nghĩa") { _, _ -> dialog.dismiss(); openWord(key) }
                .setNegativeButton("Đóng", null).show()
        }
        search.addTextChangedListener(watcher {
            val key = WordLogic.folded(search.text.toString())
            visible.clear()
            visible.addAll(all.filter { key in WordLogic.folded(it) || key in WordLogic.folded(note(it)) })
            rows.notifyDataSetChanged()
        })
        dialog.show()
    }

    fun backup(): JSONObject = JSONObject().put("schema_version", 1)
        .put("notes", JSONObject().apply { noteKeys().sorted().forEach { put(it, note(it)) } })
        .put("favorites", JSONArray(prefs.getStringSet("favorites", emptySet()).orEmpty().sorted()))

    fun restoreBackup(json: JSONObject): Int {
        require(json.getInt("schema_version") == 1)
        val notes = json.getJSONObject("notes")
        val values = mutableListOf<Pair<String, String>>()
        notes.keys().forEach { raw ->
            val value = notes.get(raw)
            require(value is String && value.length <= 20_000 && raw.length <= 300)
            values.add(WordLogic.normalized(raw) to value)
        }
        val saved = prefs.getStringSet("favorites", emptySet()).orEmpty().toMutableSet()
        json.optJSONArray("favorites")?.let { array ->
            for (i in 0 until array.length()) {
                val value = array.get(i)
                require(value is String && value.length <= 300)
                saved.add(WordLogic.normalized(value))
            }
        }
        values.forEach { (key, value) -> saveNote(key, value) }
        prefs.edit().putStringSet("favorites", saved).apply()
        return values.size
    }

    fun definitionView(word: Word, isFavorite: () -> Boolean, toggleFavorite: () -> Unit, notesChanged: () -> Unit): View {
        val content = column()
        val actions = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
        val saved = iconButton(R.drawable.ic_saved, "Lưu hoặc bỏ lưu từ") {
            toggleFavorite()
        }
        fun updateSaved() { saved.alpha = if (isFavorite()) 1f else .45f; saved.contentDescription = if (isFavorite()) "Bỏ lưu từ" else "Lưu từ" }
        saved.setOnClickListener { toggleFavorite(); updateSaved() }
        updateSaved()
        val noteView = text("", fontSize() - 2).apply { setTypeface(typeface, Typeface.ITALIC) }
        fun updateNote() { noteView.text = note(word.key).let { if (it.isBlank()) "" else "Ghi chú của bạn\n$it" } }
        updateNote()
        actions.addView(saved)
        actions.addView(iconButton(R.drawable.ic_speak, "Đọc từ") { speak(word) })
        actions.addView(iconButton(R.drawable.ic_note, "Thêm hoặc sửa ghi chú") { editNote(word) { updateNote(); notesChanged() } })
        content.addView(actions)
        val definitionHeader = LinearLayout(activity).apply { gravity = Gravity.CENTER_VERTICAL }
        definitionHeader.addView(text("Giải nghĩa", 15f).apply { setTypeface(typeface, Typeface.BOLD) }, LinearLayout.LayoutParams(0, -2, 1f))
        definitionHeader.addView(Button(activity).apply { bindDefinitionSpeech(this) { word } })
        content.addView(definitionHeader)
        content.addView(text(word.body, fontSize()).apply { typeface = Typeface.SERIF; setTextIsSelectable(true); setLineSpacing(dp(5).toFloat(), 1f) })
        content.addView(noteView)
        content.addView(text(word.source, 12f))
        return ScrollView(activity).apply { addView(content) }
    }

    fun autoSpeak(word: Word) {
        if (prefs.getBoolean("tts_auto", false)) startSpeech(word, SpeechSession.Part.WORD)
    }

    fun speak(word: Word) {
        if (speechSession.matches(word.key, SpeechSession.Part.WORD)) stop()
        else startSpeech(word, SpeechSession.Part.WORD)
    }

    fun speakDefinition(word: Word) {
        if (speechSession.matches(word.key, SpeechSession.Part.DEFINITION)) stop()
        else startSpeech(word, SpeechSession.Part.DEFINITION)
    }

    fun bindDefinitionSpeech(button: Button, word: () -> Word?) {
        button.isAllCaps = false
        button.minimumHeight = dp(48)
        button.setCompoundDrawablesWithIntrinsicBounds(R.drawable.ic_speak, 0, 0, 0)
        button.compoundDrawablePadding = dp(5)
        val update: () -> Unit = {
            val entry = word()
            val active = entry != null && speechSession.matches(entry.key, SpeechSession.Part.DEFINITION)
            button.text = if (active) "Dừng đọc" else "Đọc giải nghĩa"
            button.contentDescription = if (active) "Dừng đọc phần giải nghĩa" else "Đọc thành tiếng phần giải nghĩa"
            button.isEnabled = entry != null
        }
        button.setOnClickListener { word()?.let(::speakDefinition) }
        button.addOnAttachStateChangeListener(object : View.OnAttachStateChangeListener {
            override fun onViewAttachedToWindow(view: View) { speechObservers.add(update); update() }
            override fun onViewDetachedFromWindow(view: View) { speechObservers.remove(update) }
        })
        update()
    }

    fun refreshSpeechControls() { if (!closed) speechObservers.toList().forEach { it() } }

    fun setSpeechActive(active: Boolean) {
        speechActive = active
        if (!active) stop()
    }

    private fun startSpeech(word: Word, part: SpeechSession.Part) {
        if (!speechActive || closed || activity.isDestroyed || activity.isFinishing) return
        stop()
        val ticket = speechSession.begin(word.key, part)
        pendingSpeech = SpeechRequest(ticket, word.headword + if (part == SpeechSession.Part.DEFINITION) ". ${word.body}" else "")
        refreshSpeechControls()
        if (engine == null) {
            val expectedEngine = ++engineGeneration
            speechReady = false
            engine = TextToSpeech(activity) { status ->
                main.post {
                    if (!closed && !activity.isDestroyed && expectedEngine == engineGeneration) {
                        speechReady = status == TextToSpeech.SUCCESS
                        if (speechReady) {
                            observeEngine()
                            playPending()
                        } else {
                            stop(); engineGeneration++; engine?.shutdown(); engine = null
                            toast("Không khởi tạo được bộ đọc của điện thoại.")
                        }
                    }
                }
            }
        } else if (speechReady) playPending()
    }

    private fun playPending() {
        val tts = engine ?: return
        val request = pendingSpeech ?: return
        pendingSpeech = null
        if (!speechSession.isCurrent(request.ticket)) return
        val voice = tts.voices.orEmpty().filter { it.locale.language == "vi" && !it.isNetworkConnectionRequired }
            .sortedBy { it.name }.firstOrNull()
        if (voice == null) {
            stop()
            AlertDialog.Builder(activity).setTitle("Chưa có giọng Việt ngoại tuyến")
                .setMessage("Ứng dụng dùng giọng đọc đã cài trên điện thoại. Chọn hoặc cài một giọng tiếng Việt ngoại tuyến trong cài đặt hệ thống.")
                .setPositiveButton("Cài đặt giọng đọc") { _, _ -> voiceSettings() }.setNegativeButton("Đóng", null).show()
            return
        }
        if (tts.setVoice(voice) != TextToSpeech.SUCCESS) { stop(); toast("Không chọn được giọng đọc."); return }
        tts.setSpeechRate(prefs.getFloat("tts_rate", 1f))
        val chunks = WordLogic.speechChunks(request.text, minOf(3500, TextToSpeech.getMaxSpeechInputLength()))
        lastUtterance = "${request.ticket.generation}:${chunks.lastIndex}"
        chunks.forEachIndexed { index, part ->
            if (tts.speak(part, if (index == 0) TextToSpeech.QUEUE_FLUSH else TextToSpeech.QUEUE_ADD, null, "${request.ticket.generation}:$index") == TextToSpeech.ERROR) {
                stop(); toast("Bộ đọc không phát được nội dung."); return
            }
        }
    }

    private fun observeEngine() {
        engine?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(id: String?) = Unit
            override fun onDone(id: String?) { if (id != null) finishSpeech(id, false, onlyLast = true) }
            @Deprecated("Legacy engine callback")
            override fun onError(id: String?) { if (id != null) finishSpeech(id, true) }
            override fun onError(id: String?, error: Int) { if (id != null) finishSpeech(id, true) }
            override fun onStop(id: String?, interrupted: Boolean) { if (id != null) finishSpeech(id, false) }
        })
    }

    private fun finishSpeech(id: String, error: Boolean, onlyLast: Boolean = false) {
        main.post {
            if (!closed && !activity.isDestroyed && (!onlyLast || lastUtterance == id)) {
                val generation = id.substringBefore(':').toLongOrNull()
                if (generation != null && speechSession.complete(generation)) {
                    pendingSpeech = null
                    if (error) engine?.stop()
                    refreshSpeechControls()
                    if (error) toast("Bộ đọc không phát được nội dung.")
                }
            }
        }
    }

    private fun voiceSettings() {
        stop(); engineGeneration++; speechReady = false; engine?.shutdown(); engine = null
        try { activity.startActivity(Intent("com.android.settings.TTS_SETTINGS")) }
        catch (_: android.content.ActivityNotFoundException) { activity.startActivity(Intent(Settings.ACTION_SETTINGS)) }
    }

    fun stop() { pendingSpeech = null; lastUtterance = null; speechSession.cancel(); engine?.stop(); refreshSpeechControls() }
    fun close() {
        stop(); closed = true; speechObservers.clear()
        readingDialogs.toList().forEach { it.dismiss() }
        readingDialogs.clear()
        engineGeneration++; engine?.shutdown(); engine = null
    }

    fun settings() {
        val content = column()
        val originalDark = prefs.getBoolean("dark", false)
        section(content, "Cỡ chữ")
        val sizeLabel = text("${fontSize().toInt()} sp", 14f)
        val preview = text("Ngôn ngữ\nMỗi ngày khám phá một từ mới.", fontSize()).apply { typeface = Typeface.SERIF }
        content.addView(sizeLabel)
        content.addView(SeekBar(activity).apply {
            max = 20
            progress = fontSize().toInt() - 16
            contentDescription = "Cỡ chữ từ 16 đến 36 sp"
            setOnSeekBarChangeListener(slider { value ->
                val size = value + 16f
                sizeLabel.text = "${size.toInt()} sp"
                preview.textSize = size
                prefs.edit().putFloat("font_size", size).apply()
                fontChanged(size)
            })
        })
        content.addView(preview)
        section(content, "Giao diện")
        content.addView(RadioGroup(activity).apply {
            orientation = RadioGroup.HORIZONTAL
            val light = RadioButton(activity).apply { id = View.generateViewId(); text = "Sáng" }
            val dark = RadioButton(activity).apply { id = View.generateViewId(); text = "Tối" }
            addView(light); addView(dark)
            check(if (originalDark) dark.id else light.id)
            setOnCheckedChangeListener { _, selected -> prefs.edit().putBoolean("dark", selected == dark.id).apply() }
        })
        section(content, "Đọc thành tiếng · giọng hệ thống")
        content.addView(CheckBox(activity).apply {
            text = "Tự đọc khi mở mục từ"
            isChecked = prefs.getBoolean("tts_auto", false)
            setOnCheckedChangeListener { _, checked -> prefs.edit().putBoolean("tts_auto", checked).apply() }
        })
        content.addView(description("Tự đọc chỉ đọc đầu mục. Dùng nút Đọc giải nghĩa ngay cạnh nội dung để đọc hoặc dừng phần mô tả."))
        val rate = text("Tốc độ: %.2f×".format(prefs.getFloat("tts_rate", 1f)), 14f)
        content.addView(rate)
        content.addView(SeekBar(activity).apply {
            max = 20
            progress = ((prefs.getFloat("tts_rate", 1f) - .5f) * 20).toInt()
            contentDescription = "Tốc độ đọc"
            setOnSeekBarChangeListener(slider { value ->
                val speed = .5f + value * .05f
                prefs.edit().putFloat("tts_rate", speed).apply()
                rate.text = "Tốc độ: %.2f×".format(speed)
            })
        })
        button(content, "Giọng đọc của điện thoại") { voiceSettings() }
        button(content, "Nghe thử") { speak(Word("ngôn ngữ", "Ngôn ngữ", "Mỗi ngày khám phá một từ mới.", "")) }
        section(content, "Tra cứu")
        var settingsDialog: AlertDialog? = null
        button(content, "Chỉ mục các từ · A–Z") { settingsDialog?.dismiss(); showIndex() }
        section(content, "Dữ liệu từ điển")
        content.addView(text(datasetDescription(), 13f))
        button(content, "Nhập bộ từ điển JSONL") { settingsDialog?.dismiss(); importDictionary() }
        button(content, "Dùng lại dữ liệu đi kèm") { settingsDialog?.dismiss(); restoreDictionary() }
        section(content, "Ghi chú và từ đã lưu")
        button(content, "Xuất bản sao lưu") { exportNotes() }
        button(content, "Nhập bản sao lưu") { importNotes() }
        settingsDialog = AlertDialog.Builder(activity).setTitle("Cài đặt")
            .setView(ScrollView(activity).apply { addView(content) }).setPositiveButton("Xong", null).create()
        settingsDialog.setOnDismissListener {
            if (originalDark != prefs.getBoolean("dark", false)) themeChanged()
        }
        settingsDialog.show()
    }

    fun showIndex() {
        val grid = GridView(activity).apply {
            layoutParams = LinearLayout.LayoutParams(-1, minOf(dp(400), (activity.resources.displayMetrics.heightPixels * .6).toInt()))
            numColumns = 5
            verticalSpacing = dp(4)
            horizontalSpacing = dp(4)
            adapter = object : ArrayAdapter<String>(activity, android.R.layout.simple_list_item_1, WordLogic.alphabet) {
                override fun getView(position: Int, recycled: View?, parent: ViewGroup): View =
                    (super.getView(position, recycled, parent) as TextView).apply {
                        gravity = Gravity.CENTER
                        textSize = 22f
                        minHeight = dp(52)
                        setTypeface(typeface, Typeface.BOLD)
                        setTextColor(color(android.R.attr.colorAccent))
                        background = navigationBackground()
                        contentDescription = "Tra các từ bắt đầu bằng chữ ${WordLogic.alphabet[position]}"
                    }
            }
        }
        val content = column().apply {
            addView(description("Chạm một ô chữ cái để mở danh sách từ tương ứng."))
            addView(grid)
        }
        val dialog = AlertDialog.Builder(activity).setTitle("Chỉ mục các từ · A–Z").setView(content)
            .setNegativeButton("Đóng", null).create()
        grid.setOnItemClickListener { _, _, position, _ -> dialog.dismiss(); openIndex(WordLogic.alphabet[position]) }
        dialog.show()
    }

    fun showGuide() {
        stop()
        val guide = activity.assets.open("book_guide.json").bufferedReader().use { JSONObject(it.readText()) }
        try {
            val local = activity.assets.open("book_guide_local.json").bufferedReader().use { JSONObject(it.readText()) }
            guide.put("sections", local.getJSONArray("sections"))
            guide.put("source_note", local.getString("source_note"))
            guide.put("license", local.getString("license"))
        } catch (_: java.io.IOException) { /* The F-Droid flavor has only the original open guide. */ }
        val sections = guide.getJSONArray("sections")
        val choices = mutableListOf(
            ReaderAction("Bảng chữ viết tắt", "Mở bảng tra các ký hiệu d., đ., đg., cn., cv.…", R.drawable.ic_search) {
                showAbbreviations(guide.getJSONArray("abbreviations"), back = true)
            },
            ReaderAction("Bảng chữ cái và thứ tự tra cứu", "Xem thứ tự chữ cái và dấu thanh", R.drawable.ic_search) {
                showText("Bảng chữ cái và thứ tự tra cứu", guide.getString("alphabet_help"), back = true)
            }
        )
        for (i in 0 until sections.length()) {
            val item = sections.getJSONObject(i)
            choices.add(ReaderAction(item.getString("title"), "Mở để đọc nội dung phần này") {
                showText(item.getString("title"), item.getString("body"), back = true)
            })
        }
        val raw = try { activity.assets.open("book_guide_ocr.json").bufferedReader().use { JSONObject(it.readText()) } }
                  catch (_: java.io.IOException) { null }
        if (raw != null) choices.add(ReaderAction("Bản OCR · trang 10–16", "Chọn trang để mở văn bản OCR đối chiếu") {
            val pages = raw.getJSONArray("pages")
            navigation("Bản OCR đối chiếu", "Chọn trang muốn đọc.", (0 until pages.length()).map { index ->
                val page = pages.getJSONObject(index)
                ReaderAction("Trang PDF ${page.getInt("page")}", "Mở văn bản OCR của trang này") {
                    showText("Trang PDF ${page.getInt("page")}", "OCR nguyên văn, có thể còn nhận sai chữ.\n\n${page.getString("text")}", back = true)
                }
            }, keepParent = true, backLabel = "Quay lại")
        })
        choices.add(ReaderAction("Nguồn nội dung", "Xem thông tin sách, trang trích và giấy phép", R.drawable.ic_info) {
            showText("Nguồn nội dung", guide.getString("source_note"), back = true)
        })
        navigation("Nội dung và cấu tạo", "Chọn một nút có mũi tên để xem tiếp.", choices, keepParent = true)
    }

    private fun showAbbreviations(array: JSONArray, back: Boolean = false) {
        val content = column()
        val search = EditText(activity).apply { hint = "Tìm ký hiệu hoặc lời giải"; maxLines = 1 }
        val list = ListView(activity)
        val all = (0 until array.length()).map { array.getJSONObject(it).let { item -> "${item.getString("symbol")}   ${item.getString("meaning")}" } }
        val visible = all.toMutableList()
        val adapter = object : ArrayAdapter<String>(activity, android.R.layout.simple_list_item_1, visible) {
            override fun areAllItemsEnabled() = false
            override fun isEnabled(position: Int) = false
            override fun getView(position: Int, recycled: View?, parent: ViewGroup): View =
                (super.getView(position, recycled, parent) as TextView).apply {
                    setTextColor(color(android.R.attr.textColorPrimary))
                    setTypeface(Typeface.DEFAULT, Typeface.NORMAL)
                }
        }
        list.adapter = adapter
        content.addView(search)
        content.addView(description("Bảng thông tin: ký hiệu — lời giải. Các dòng bên dưới không phải nút mở trang."))
        content.addView(list, LinearLayout.LayoutParams(-1, minOf(dp(380), (activity.resources.displayMetrics.heightPixels * .5).toInt())))
        search.addTextChangedListener(watcher {
            val query = WordLogic.folded(search.text.toString())
            visible.clear(); visible.addAll(all.filter { query in WordLogic.folded(it) }); adapter.notifyDataSetChanged()
        })
        showReadingDialog(AlertDialog.Builder(activity).setTitle("Bảng chữ viết tắt").setView(content)
            .setPositiveButton(if (back) "Quay lại" else "Đóng", null).create())
    }

    private fun showText(title: String, value: String, back: Boolean = false) {
        stop()
        showReadingDialog(AlertDialog.Builder(activity).setTitle(title).setView(ScrollView(activity).apply {
            addView(text(value, fontSize()).apply { setTextIsSelectable(true); setLineSpacing(dp(5).toFloat(), 1f) })
        }).setPositiveButton(if (back) "Quay lại" else "Đóng", null).create())
    }

    fun licenses() {
        val choices = listOf("Mã nguồn · AGPL-3.0-or-later" to "license.txt",
            "Tài nguyên CC0 của dự án · không phải bộ sách" to "cc0-license.txt",
            "Thành phần Apache-2.0" to "apache-license.txt", "Thông báo và ghi công" to "notice.txt")
        navigation("Giấy phép", "Chọn thành phần để mở toàn văn giấy phép.", choices.map { (title, file) ->
            ReaderAction(title, "Mở toàn văn", R.drawable.ic_info) {
                showText(title, activity.assets.open(file).bufferedReader().use { it.readText() }, back = true)
            }
        }, keepParent = true)
    }

    fun navigation(title: String, hint: String, actions: List<ReaderAction>, keepParent: Boolean = false, backLabel: String = "Đóng") {
        stop()
        lateinit var dialog: AlertDialog
        val content = column()
        content.addView(description(hint))
        val list = ListView(activity)
        styleNavigationList(list)
        list.adapter = object : BaseAdapter() {
            override fun getCount() = actions.size
            override fun getItem(position: Int) = actions[position]
            override fun getItemId(position: Int) = position.toLong()
            override fun getView(position: Int, recycled: View?, parent: ViewGroup): View {
                val item = actions[position]
                return navigationButton(item.copy(action = { if (!keepParent) dialog.dismiss(); item.action() }))
            }
        }
        val estimatedHeight = dp(actions.size * 90).coerceAtLeast(dp(80))
        content.addView(list, LinearLayout.LayoutParams(-1, minOf(estimatedHeight, (activity.resources.displayMetrics.heightPixels * .57).toInt())))
        dialog = AlertDialog.Builder(activity).setTitle(title).setView(content).setPositiveButton(backLabel, null).create()
        showReadingDialog(dialog)
    }

    private fun showReadingDialog(dialog: AlertDialog) {
        if (closed || activity.isFinishing || activity.isDestroyed) return
        readingDialogs.add(dialog)
        dialog.setOnDismissListener { readingDialogs.remove(dialog) }
        dialog.show()
    }

    fun menu(anchor: View, items: List<Triple<Int, String, () -> Unit>>) {
        val content = column()
        val height = minOf(dp(items.size * 64 + 20), (activity.resources.displayMetrics.heightPixels * .68).toInt())
        val popup = PopupWindow(ScrollView(activity).apply { addView(content) }, dp(285), height, true).apply {
            setBackgroundDrawable(GradientDrawable().apply { setColor(color(R.attr.cardBackground)); cornerRadius = dp(12).toFloat() })
            elevation = dp(10).toFloat()
            isOutsideTouchable = true
        }
        for ((icon, title, action) in items) {
            val row = navigationButton(ReaderAction(title, icon = icon) { popup.dismiss(); action() })
            content.addView(row, LinearLayout.LayoutParams(-1, -2).apply { setMargins(0, dp(3), 0, dp(3)) })
        }
        popup.showAsDropDown(anchor, 0, 0, Gravity.END)
    }

    private fun fontSize() = prefs.getFloat("font_size", 20f)
    private fun dp(value: Int) = (value * activity.resources.displayMetrics.density).toInt()
    private fun color(attr: Int) = android.util.TypedValue().also { activity.theme.resolveAttribute(attr, it, true) }.data
    private fun toast(value: String) { Toast.makeText(activity, value, Toast.LENGTH_LONG).show() }
    private fun column() = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(18), dp(8), dp(18), dp(12)) }
    private fun text(value: String, size: Float) = TextView(activity).apply { text = value; textSize = size; setPadding(0, dp(8), 0, dp(8)) }
    private fun description(value: String) = text(value, 13f).apply {
        setTypeface(Typeface.DEFAULT, Typeface.NORMAL)
        setTextColor(color(R.attr.mutedTextColor))
    }
    private fun navigationBackground(): RippleDrawable {
        val accent = color(android.R.attr.colorAccent)
        val shape = GradientDrawable().apply {
            cornerRadius = dp(10).toFloat()
            setColor(color(R.attr.cardBackground))
            setStroke(dp(1).coerceAtLeast(1), accent)
        }
        return RippleDrawable(ColorStateList.valueOf(Color.argb(45, Color.red(accent), Color.green(accent), Color.blue(accent))), shape, null)
    }
    private fun navigationButton(item: ReaderAction) = Button(activity).apply {
        val value = item.title + if (item.description.isEmpty()) "" else "\n" + item.description
        text = SpannableString(value).apply {
            setSpan(StyleSpan(Typeface.BOLD), 0, item.title.length, Spannable.SPAN_EXCLUSIVE_EXCLUSIVE)
            if (item.description.isNotEmpty()) {
                val start = item.title.length + 1
                setSpan(StyleSpan(Typeface.NORMAL), start, length, Spannable.SPAN_EXCLUSIVE_EXCLUSIVE)
                setSpan(RelativeSizeSpan(.82f), start, length, Spannable.SPAN_EXCLUSIVE_EXCLUSIVE)
                setSpan(ForegroundColorSpan(color(R.attr.mutedTextColor)), start, length, Spannable.SPAN_EXCLUSIVE_EXCLUSIVE)
            }
        }
        typeface = Typeface.DEFAULT
        isAllCaps = false
        setSingleLine(false)
        textSize = 15f
        gravity = Gravity.START or Gravity.CENTER_VERTICAL
        minimumHeight = dp(if (item.description.isEmpty()) 56 else 76)
        setPadding(dp(12), dp(12), dp(10), dp(12))
        setTextColor(color(android.R.attr.colorAccent))
        background = navigationBackground()
        val icon = activity.getDrawable(item.icon)!!.mutate().apply {
            setTint(color(android.R.attr.colorAccent)); setBounds(0, 0, dp(24), dp(24))
        }
        val arrow = activity.getDrawable(R.drawable.ic_chevron_next)!!.mutate().apply {
            setTint(color(android.R.attr.colorAccent)); setBounds(0, 0, dp(20), dp(20))
        }
        setCompoundDrawablesRelative(icon, null, arrow, null)
        compoundDrawablePadding = dp(10)
        contentDescription = item.title + ". Nhấn để mở." + if (item.description.isEmpty()) "" else " " + item.description
        setOnClickListener { item.action() }
    }
    private fun styleNavigationList(list: ListView) {
        list.divider = android.graphics.drawable.ColorDrawable(Color.TRANSPARENT)
        list.dividerHeight = dp(8)
        list.setSelector(android.graphics.drawable.ColorDrawable(Color.TRANSPARENT))
        list.itemsCanFocus = true
        list.clipToPadding = false
        list.setPadding(dp(1), dp(3), dp(1), dp(3))
    }
    private fun padded(view: View) = column().apply { addView(view) }
    private fun section(parent: LinearLayout, title: String) { parent.addView(text(title, 16f).apply { setTypeface(typeface, Typeface.BOLD); setPadding(0, dp(20), 0, dp(6)) }) }
    private fun button(parent: LinearLayout, title: String, action: () -> Unit) { parent.addView(Button(activity).apply { text = title; isAllCaps = false; setOnClickListener { action() } }) }
    private fun iconButton(icon: Int, label: String, action: () -> Unit) = ImageButton(activity).apply {
        setImageResource(icon); contentDescription = label; layoutParams = ViewGroup.LayoutParams(dp(48), dp(48)); setOnClickListener { action() }
        val out = android.util.TypedValue(); activity.theme.resolveAttribute(android.R.attr.selectableItemBackgroundBorderless, out, true)
        setBackgroundResource(out.resourceId)
    }
    private fun watcher(changed: () -> Unit) = object : TextWatcher {
        override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
        override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = changed()
        override fun afterTextChanged(s: Editable?) = Unit
    }
    private fun slider(changed: (Int) -> Unit) = object : SeekBar.OnSeekBarChangeListener {
        override fun onProgressChanged(view: SeekBar?, progress: Int, fromUser: Boolean) { if (fromUser) changed(progress) }
        override fun onStartTrackingTouch(view: SeekBar?) = Unit
        override fun onStopTrackingTouch(view: SeekBar?) = Unit
    }
}
