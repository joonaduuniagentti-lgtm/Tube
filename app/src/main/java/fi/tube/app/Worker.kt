package fi.tube.app

import android.app.*
import android.content.*
import android.os.*
import android.provider.MediaStore
import android.webkit.MimeTypeMap
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import org.json.*
import java.io.File
import java.util.concurrent.Executors

class Worker : Service() {
    private val pool = Executors.newSingleThreadExecutor()
    private val notifications by lazy { getSystemService(NotificationManager::class.java) }
    private val profiles by lazy { JSONObject(assets.open("profiles.json").bufferedReader().use { it.readText() }) }
    private val root by lazy { File(cacheDir,"work") }
    @Volatile private var current = ""
    private var last = 0L
    override fun onBind(intent: Intent?) = null
    override fun onCreate() {
        super.onCreate()
        Jobs.init(this)
        notifications.createNotificationChannel(NotificationChannel("tube","Tube", NotificationManager.IMPORTANCE_LOW))
        pool.execute { root.deleteRecursively() }
    }

    private fun note(label: String, p: Int): Notification {
        val click = PendingIntent.getActivity(this, 0, Intent(this, Main::class.java), PendingIntent.FLAG_IMMUTABLE)
        return Notification.Builder(this,"tube").setContentTitle("Tube").setContentText(label)
            .setSmallIcon(android.R.drawable.stat_sys_download)
            .setContentIntent(click).setOngoing(true).setOnlyAlertOnce(true)
            .setProgress(100,p.coerceAtLeast(0),p < 0).build()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        startForeground(1, note("Valmistellaan…",-1))
        val data = JSONArray(intent?.getStringExtra("tasks") ?: "[]")
        for (i in 0 until data.length()) {
            val job = data.getJSONObject(i)
            Jobs.add(job)
            pool.execute { runTask(job) }
        }
        pool.execute { Handler(mainLooper).post { stopSelfResult(startId) } }
        return START_NOT_STICKY
    }

    private fun progress(id: String, text: String, percent: Int = -1) {
        if (!Jobs.set(id,"running",text,percent)) return
        val now = SystemClock.elapsedRealtime()
        if (now - last > 850) {
            last = now
            notifications.notify(1,note(text,percent))
        }
    }

    private fun runTask(j: JSONObject) {
        val id = j.getString("id")
        if (!Jobs.live(id)) return
        current = id
        val dir = File(root,id)
        val power = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"Tube:Work")
        try {
            power.acquire(2 * 60 * 60 * 1000L)
            progress(id,"Valmistellaan…")
            YoutubeDL.init(this)
            FFmpeg.init(this)
            if (!Jobs.live(id)) return
            if (j.getString("format") == "update") {
                progress(id,"Tarkistetaan päivitystä…")
                YoutubeDL.updateYoutubeDL(this, YoutubeDL.UpdateChannel.STABLE)
                Jobs.set(id,"done","Ajan tasalla " + YoutubeDL.versionName(this).orEmpty(),100)
                return
            }
            check(dir.mkdirs())
            val format = j.getString("format")
            val start = j.getLong("start")
            val end = j.getLong("end")
            val section = start > 0 || end >= 0
            val exact = section && j.optBoolean("exact")
            val profile = if (format == "mp4" && exact) "avc" else format
            val quality = j.getInt("quality").toString()
            val args = mutableListOf<String>()
            fun append(key: String) {
                val a = profiles.getJSONArray(key)
                for (i in 0 until a.length()) args.add(a.getString(i).replace("@", quality))
            }
            append("base")
            append(profile)
            val stamp = if (section) " [" + start + "-" + (if (end < 0) "" else end.toString()) + "]" else ""
            if (section) {
                val until = if (end < 0) "inf" else (end / 1000.0).toString()
                args.addAll(listOf("--download-sections", "*" + start / 1000.0 + "-" + until))
                if (exact) args.add("--force-keyframes-at-cuts")
                progress(id,"Rajataan…")
            } else {
                if (j.optBoolean("subs") && format in listOf("mp4","mkv")) append("subs")
                if (j.optBoolean("meta")) args.add("--embed-metadata")
                progress(id,"Haetaan…")
            }
            args.addAll(listOf("-o", File(dir,"%(title).65B [%(id)s]" + stamp + ".%(ext)s").absolutePath))
            val req = YoutubeDLRequest("https://www.youtube.com/watch?v=" + j.getString("key")).addCommands(args)
            val percent = Regex("""\[download\]\s+(\d+(?:\.\d+)?)%""")
            YoutubeDL.execute(req,id,false) { _, eta, line ->
                val p = percent.find(line)?.groupValues?.get(1)?.toFloatOrNull()?.toInt()
                if (p != null) {
                    val left = if (eta in 1..86400) " · " + eta + " s" else ""
                    progress(id,"Ladataan " + p + " %" + left,p)
                } else if (line.startsWith("[Merger]") || line.startsWith("[ExtractAudio]")) progress(id,"Viimeistellään…")
            }
            if (!Jobs.live(id)) return
            val file = dir.listFiles()?.filter { it.isFile && it.extension == format && it.length() > 0 }
                ?.maxByOrNull { it.length() } ?: error("Tiedostoa ei muodostunut.")
            progress(id,"Tallennetaan…")
            publish(file,id)
        } catch (e: Exception) {
            val message = e.message.orEmpty()
            val detail = when {
                message.contains("403") -> "Pääsy estetty (403). Kokeile päivitystä."
                message.contains("Requested format") -> "Laatua ei saatavilla. Kokeile muuta muotoa tai nopeaa rajausta."
                message.contains("No space") -> "Tallennustila loppui."
                message.contains("Sign in",true) -> "Palvelu vaatii kirjautumisen."
                else -> message.lineSequence().lastOrNull { it.isNotBlank() }?.take(180) ?: "Käsittely epäonnistui."
            }
            Jobs.set(id,"error",detail)
        } finally {
            if (power.isHeld) power.release()
            current = ""
            dir.deleteRecursively()
        }
    }

    private fun publish(file: File, id: String) {
        val values = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME,file.name)
            put(MediaStore.MediaColumns.MIME_TYPE,MimeTypeMap.getSingleton().getMimeTypeFromExtension(file.extension)
                ?: "application/octet-stream")
            put(MediaStore.MediaColumns.RELATIVE_PATH,Environment.DIRECTORY_DOWNLOADS + "/Tube")
            put(MediaStore.MediaColumns.IS_PENDING,1)
        }
        val uri = contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI,values) ?: error("Tallennus epäonnistui.")
        var done = false
        try {
            file.inputStream().use { input ->
                checkNotNull(contentResolver.openOutputStream(uri)).use { output ->
                    val bytes = ByteArray(256 * 1024)
                    while (Jobs.live(id)) {
                        val n = input.read(bytes)
                        if (n < 0) break
                        output.write(bytes,0,n)
                    }
                }
            }
            if (!Jobs.live(id)) return
            values.clear()
            values.put(MediaStore.MediaColumns.IS_PENDING,0)
            check(contentResolver.update(uri,values,null,null) > 0)
            done = Jobs.set(id,"done",file.name,100,uri)
        } finally {
            if (!done) contentResolver.delete(uri,null,null)
        }
    }

    override fun onDestroy() {
        if (current.isNotEmpty()) Jobs.cancel(current)
        pool.shutdownNow()
        super.onDestroy()
    }
}
