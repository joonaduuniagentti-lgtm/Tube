package fi.tube.app

import android.app.*
import android.content.*
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.*
import android.view.*
import android.webkit.*
import android.widget.Toast
import org.json.*
import java.util.UUID
import java.io.File

class Main : Activity() {
    private lateinit var screen: WebView
    private var ready = false
    private var shared = ""

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        Jobs.init(this)
        screen = WebView(this)
        screen.setBackgroundColor(Color.rgb(11, 16, 22))
        screen.setOnApplyWindowInsetsListener { view, w ->
            val insets = if (Build.VERSION.SDK_INT >= 30) {
                w.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or WindowInsets.Type.ime())
            } else {
                @Suppress("DEPRECATION")
                w.systemWindowInsets
            }
            view.setPadding(insets.left, insets.top, insets.right, insets.bottom)
            w
        }
        screen.settings.apply {
            javaScriptEnabled = true
            allowFileAccess = false
            allowContentAccess = false
            blockNetworkLoads = true
            domStorageEnabled = true
        }
        screen.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(v: WebView, r: WebResourceRequest) = true
            override fun onPageFinished(v: WebView, url: String) {
                if (url == "file:///android_asset/index.html") {
                    ready = true
                    deliver()
                }
            }
        }
        screen.addJavascriptInterface(Bridge(), "Tube")
        setContentView(screen)
        if (state == null) receive(intent)
        screen.loadUrl("file:///android_asset/index.html")
    }

    override fun onNewIntent(value: Intent) {
        super.onNewIntent(value)
        receive(value)
    }

    private fun receive(value: Intent) {
        if (value.action != Intent.ACTION_SEND) return
        shared = value.getCharSequenceExtra(Intent.EXTRA_TEXT)?.toString().orEmpty()
        if (shared.length > 16384) {
            shared = ""
            Toast.makeText(this,"Jaettu teksti on liian pitkä. Liitä pelkkä videolinkki.",Toast.LENGTH_LONG).show()
            return
        }
        deliver()
    }

    private fun deliver() {
        if (!ready || shared.isEmpty()) return
        screen.evaluateJavascript("window.receive(" + JSONObject.quote(shared) + ")", null)
        shared = ""
    }

    override fun onDestroy() {
        screen.removeJavascriptInterface("Tube")
        screen.destroy()
        super.onDestroy()
    }

    private fun startTasks(tasks: JSONArray) {
        startForegroundService(Intent(this@Main, Worker::class.java).putExtra("tasks",tasks.toString()))
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode,resultCode,data)
        if (resultCode != RESULT_OK) return
        val uri = data?.data ?: return
        if (requestCode == 12 || requestCode == 13) {
            if (uri.scheme != "content") return
            val spec = JSONObject().put("format","repair").put("input",uri.toString())
                .put("policy",if (requestCode == 13) "compatible" else "quality")
            Bridge().submit(JSONArray().put(spec).toString())
            return
        }
        if (requestCode != 11) return
        try {
            contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
            getSharedPreferences("settings",0).edit().putString("folder",uri.toString()).apply()
        } catch (_: Exception) {
            Toast.makeText(this,"Kansiota ei voi käyttää.",Toast.LENGTH_LONG).show()
        }
    }

    inner class Bridge {
        @JavascriptInterface fun capabilities() = Codec.profile
        @JavascriptInterface fun peek(id: String) = if (Jobs.previewId == id) "" else Jobs.preview
        @JavascriptInterface fun version() = BuildConfig.VERSION_NAME
        @JavascriptInterface fun checkVersion() {
            Thread {
                val latest = runCatching {
                    val link = java.net.URL("https://raw.githubusercontent.com/joonaduuniagentti-lgtm/Tube/main/ui/manifest.json")
                    val connection = link.openConnection().apply { connectTimeout = 8000; readTimeout = 8000 }
                    val body = connection.getInputStream().bufferedReader().use { it.readText() }
                    JSONObject(body).getString("version")
                }.getOrDefault("")
                runOnUiThread { if (!isDestroyed) screen.evaluateJavascript("window.versionResult(" + JSONObject.quote(latest) + ")",null) }
            }.start()
        }
        private fun safely(action: () -> Unit) {
            runOnUiThread {
                try { action() } catch (_: RuntimeException) {
                    Toast.makeText(this@Main,"Toimintoa ei voitu avata.",Toast.LENGTH_SHORT).show()
                }
            }
        }
        @JavascriptInterface fun releases() {
            safely { startActivity(Intent(Intent.ACTION_VIEW,Uri.parse("https://github.com/joonaduuniagentti-lgtm/Tube/actions/workflows/build.yml"))) }
        }
        @JavascriptInterface fun folder(): String {
            val raw = getSharedPreferences("settings",0).getString("folder",null) ?: return "Lataukset / Tube"
            return Uri.parse(raw).lastPathSegment?.substringAfterLast(':') ?: "Valittu kansio"
        }
        @JavascriptInterface fun choose(reset: Boolean) {
            if (reset) getSharedPreferences("settings",0).edit().remove("folder").apply()
            else safely { startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT_TREE)
                .addFlags(Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION or Intent.FLAG_GRANT_READ_URI_PERMISSION),11) }
        }
        @JavascriptInterface fun repair(compatible: Boolean) {
            safely {
                val picker = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                    type = "video/*"
                    addCategory(Intent.CATEGORY_OPENABLE)
                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                }
                startActivityForResult(picker,if (compatible) 13 else 12)
            }
        }
        @JavascriptInterface fun dropLookup(token: String) {
            safely { Jobs.dropLookup(token) }
        }
        @JavascriptInterface fun pause(id: String) = Jobs.pause(id)
        @JavascriptInterface fun resume(id: String) {
            safely { Jobs.resume(id)?.let {
                try { startTasks(JSONArray().put(it)) } catch (e: RuntimeException) { Jobs.pause(id); throw e }
            } }
        }
        @JavascriptInterface fun list() = Jobs.list()
        @JavascriptInterface fun clear() = Jobs.clear()
        @JavascriptInterface fun cancel(id: String) = Jobs.cancel(id)
        @JavascriptInterface fun open(id: String) {
            val uri = Jobs.uri(id) ?: return
            runOnUiThread {
                try {
                    startActivity(Intent(Intent.ACTION_VIEW).setDataAndType(uri, contentResolver.getType(uri))
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
                } catch (_: Exception) {
                    Toast.makeText(this@Main, "Avaa tiedosto Lataukset-kansiosta.", Toast.LENGTH_SHORT).show()
                }
            }
        }
        @JavascriptInterface fun submit(raw: String) {
            runOnUiThread {
                try {
                    val specs = JSONArray(raw)
                    require(specs.length() in 1..16)
                    val tasks = List(specs.length()) { i ->
                        val spec = specs.getJSONObject(i)
                        validate(spec)
                        spec.put("id", UUID.randomUUID().toString())
                            .put("state", "queue").put("detail", "Jonossa")
                    }
                    if (!tasks[0].has("lookup") && Build.VERSION.SDK_INT >= 33 && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
                        != PackageManager.PERMISSION_GRANTED && !getPreferences(0).contains("asked")) {
                        getPreferences(0).edit().putBoolean("asked", true).apply()
                        requestPermissions(arrayOf(android.Manifest.permission.POST_NOTIFICATIONS), 7)
                    }
                    startTasks(JSONArray(tasks))
                } catch (_: Exception) {
                    Toast.makeText(this@Main, "Käynnistys epäonnistui. Tarkista tiedot.", Toast.LENGTH_LONG).show()
                }
            }
        }
    }
}

fun validate(j: JSONObject) {
    if (j.optString("format") == "update") return
    require(j.optString("policy","auto") in listOf("auto","quality","compatible"))
    if (j.optString("format")=="repair") {
        require(Uri.parse(j.getString("input")).scheme=="content")
        return
    }
    if (j.has("link")) {
        val link = j.getString("link")
        require(link.length<=4096 && Uri.parse(link).scheme=="https")
        require(j.getString("key").matches(Regex("net_[a-z0-9]{1,7}_[a-z0-9]{1,7}")))
    } else require(j.getString("key").matches(Regex("[a-zA-Z0-9_-]{11}")))
    require(j.getString("format") in listOf("mp4","mkv","mp3","m4a","opus","gif","jpg","preview"))
    require(j.getInt("quality") in listOf(4320,2160,1440,1080,720,480,360))
    val start = j.getLong("start")
    val end = j.getLong("end")
    require(start in 0L..359999999L && (end == -1L || end in (start + 1)..359999999L))
}

object Jobs {
    private lateinit var prefs: SharedPreferences
    private val rows = mutableListOf<JSONObject>()
    private val active = setOf("queue","running","paused","pausing")
    @Volatile var preview = ""
    @Volatile var previewId = ""
    private lateinit var root: File
    private val pipes = mutableMapOf<String,java.lang.Process>()

    @Synchronized fun init(context: Context) {
        if (::prefs.isInitialized) return
        root = File(context.noBackupFilesDir,"work")
        prefs = context.getSharedPreferences("queue", 0)
        val data = JSONArray(prefs.getString("data","[]")!!)
        for (i in 0 until data.length()) {
            val j = data.getJSONObject(i)
            if (j.optString("state") in active) j.put("state","paused").put("detail","Tauolla")
            rows.add(j)
        }
        // Only inspect pre-existing work directories. Never race newly queued jobs.
        val retained = rows.filter { it.optString("state") in active }.map { it.optString("id") }.toSet()
        val stale = root.listFiles()?.filter { it.isDirectory && it.name !in retained }.orEmpty()
        if (stale.isNotEmpty()) Thread { stale.forEach { it.deleteRecursively() } }.start()
    }
    private fun save() {
        while (rows.count { it.optString("state") !in active } > 30) {
            rows.removeAt(rows.indexOfLast { it.optString("state") !in active })
        }
        prefs.edit().putString("data",JSONArray(rows.filterNot { it.has("lookup") }).toString()).apply()
    }
    private fun row(id: String) = rows.find { it.optString("id") == id }
    @Synchronized fun dropLookup(token: String) {
        rows.filter { it.has("lookup") && (token.isEmpty() || token==it.optString("lookup")) }.forEach {
            signal(it.getString("id"),false)
            rows.remove(it)
        }
    }
    @Synchronized fun add(j: JSONObject) {
        if (j.has("lookup")) dropLookup("")
        if (row(j.getString("id")) == null) rows.add(0, JSONObject(j.toString()))
        save()
    }
    @Synchronized fun list() = JSONArray(rows).toString()
    @Synchronized fun uri(id: String): Uri? = row(id)?.optString("uri")?.takeIf { it.startsWith("content://") }?.let { Uri.parse(it) }
    @Synchronized fun clear() { preview = ""; previewId = ""; rows.removeAll { it.optString("state") !in active }; save() }
    @Synchronized fun live(id: String) = row(id)?.optString("state") in setOf("running","queue")
    @Synchronized fun set(id: String, state: String, detail: String, percent: Int = -1, uri: Uri? = null): Boolean {
        if (!live(id) && !(row(id)?.optString("state") == "pausing" && state == "paused")) return false
        row(id)!!.put("state",state).put("detail",detail).put("percent",percent).put("uri",uri?.toString())
        if (state !in active) row(id)?.remove("input")
        if (state=="done") row(id)?.remove("link")
        if (state=="done" && row(id)?.has("lookup")==true) rows.removeAll { it.optString("id")==id }
        if (state != "running") save()
        return true
    }

    @Synchronized fun attach(id: String, p: java.lang.Process) {
        pipes[id] = p
        if (!live(id)) signal(id, row(id)?.optString("state")=="pausing")
    }
    private fun signal(id: String, pause: Boolean) {
        val p = pipes[id] ?: return
        runCatching { p.outputStream.write(("{\"pause\":" + pause + "}\n").toByteArray()); p.outputStream.flush() }
    }
    @Synchronized fun pause(id: String) {
        val job = row(id) ?: return
        if (!live(id)) return
        if (job.optString("state")=="queue") set(id,"paused","Tauolla")
        else {
            set(id,"pausing","Pysäytetään…")
            signal(id,true)
        }
    }
    @Synchronized fun resume(id: String): JSONObject? {
        val job = row(id) ?: return null
        if (job.optString("state")!="paused") return null
        job.put("state","queue").put("detail","Jonossa")
        save()
        return JSONObject(job.toString())
    }
    @Synchronized fun cancel(id: String) {
        val job = row(id) ?: return
        if (job.optString("state") !in active) return
        if (job.optString("state") in setOf("paused","queue")) Thread { File(root,id).deleteRecursively() }.start()
        job.remove("input")
        job.put("state","cancel").put("detail","Peruttu")
        save()
        signal(id,false)
    }
    @Synchronized fun suspendAll() {
        rows.toList().forEach { pause(it.getString("id")) }
    }
    @Synchronized fun finish(id: String): Boolean {
        pipes.remove(id)
        if (row(id)?.optString("state")=="pausing") set(id,"paused","Tauolla")
        return row(id)?.optString("state")=="paused"
    }
}
