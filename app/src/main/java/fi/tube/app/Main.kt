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

class Main : Activity() {
    private lateinit var screen: WebView
    private var ready = false
    private var shared = ""

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        Jobs.init(this)
        screen = WebView(this)
        screen.setBackgroundColor(Color.rgb(15, 20, 25))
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
        shared = value.getCharSequenceExtra(Intent.EXTRA_TEXT)?.toString().orEmpty().take(4096)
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

    inner class Bridge {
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
                    if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
                        != PackageManager.PERMISSION_GRANTED && !getPreferences(0).contains("asked")) {
                        getPreferences(0).edit().putBoolean("asked", true).apply()
                        requestPermissions(arrayOf(android.Manifest.permission.POST_NOTIFICATIONS), 7)
                    }
                    val service = Intent(this@Main, Worker::class.java)
                    service.putExtra("tasks", JSONArray(tasks).toString())
                    startForegroundService(service)
                } catch (_: Exception) {
                    Toast.makeText(this@Main, "Käynnistys epäonnistui. Tarkista tiedot.", Toast.LENGTH_LONG).show()
                }
            }
        }
    }
}

fun validate(j: JSONObject) {
    if (j.optString("format") == "update") return
    require(j.getString("key").matches(Regex("[a-zA-Z0-9_-]{11}")))
    require(j.getString("format") in listOf("mp4","mkv","mp3","m4a","opus"))
    require(j.getInt("quality") in listOf(2160,1440,1080,720,480,360))
    val start = j.getLong("start")
    val end = j.getLong("end")
    require(start in 0L..359999999L && (end == -1L || end in (start + 1)..359999999L))
}

object Jobs {
    private lateinit var prefs: SharedPreferences
    private val rows = mutableListOf<JSONObject>()
    private val active = setOf("queue","running")

    @Synchronized fun init(context: Context) {
        if (::prefs.isInitialized) return
        prefs = context.getSharedPreferences("queue", 0)
        val data = JSONArray(prefs.getString("data","[]")!!)
        for (i in 0 until data.length()) {
            val j = data.getJSONObject(i)
            if (j.optString("state") in active) j.put("state","error").put("detail","Keskeytyi. Yritä uudelleen.")
            rows.add(j)
        }
    }
    private fun save() {
        while (rows.count { it.optString("state") !in active } > 30) {
            rows.removeAt(rows.indexOfLast { it.optString("state") !in active })
        }
        prefs.edit().putString("data", list()).apply()
    }
    private fun row(id: String) = rows.find { it.optString("id") == id }
    @Synchronized fun add(j: JSONObject) { rows.add(0, JSONObject(j.toString())); save() }
    @Synchronized fun list() = JSONArray(rows).toString()
    @Synchronized fun uri(id: String): Uri? = row(id)?.optString("uri")?.takeIf { it.startsWith("content://media/") }?.let { Uri.parse(it) }
    @Synchronized fun clear() { rows.removeAll { it.optString("state") !in active }; save() }
    @Synchronized fun live(id: String) = row(id)?.optString("state") in active
    @Synchronized fun set(id: String, state: String, detail: String, percent: Int = -1, uri: Uri? = null): Boolean {
        if (!live(id)) return false
        row(id)!!.put("state",state).put("detail",detail).put("percent",percent).put("uri",uri?.toString())
        if (state != "running") save()
        return true
    }
    fun cancel(id: String) {
        if (set(id,"cancel","Peruttu")) {
            Thread {
                runCatching { com.yausername.youtubedl_android.YoutubeDL.destroyProcessById(id) }
            }.start()
        }
    }
}
