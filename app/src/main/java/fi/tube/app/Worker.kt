package fi.tube.app

import android.app.*
import android.content.*
import android.os.*
import android.provider.MediaStore
import android.webkit.MimeTypeMap
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import android.provider.DocumentsContract
import android.net.Uri
import org.json.*
import java.io.File
import java.util.concurrent.Executors

class Worker : Service() {
    private val pool = Executors.newSingleThreadExecutor()
    private val previews = Executors.newSingleThreadExecutor()
    private var pending = 0
    private var latestStart = 0
    private val notifications by lazy { getSystemService(NotificationManager::class.java) }
    private val root by lazy { File(noBackupFilesDir,"work") }
    @Volatile private var current = ""
    private var last = 0L
    override fun onBind(intent: Intent?) = null
    override fun onCreate() {
        super.onCreate()
        Jobs.init(this)
        notifications.createNotificationChannel(NotificationChannel("tube","Tube", NotificationManager.IMPORTANCE_LOW))

    }

    private fun note(label: String, p: Int): Notification {
        val click = PendingIntent.getActivity(this, 0, Intent(this, Main::class.java), PendingIntent.FLAG_IMMUTABLE)
        return Notification.Builder(this,"tube").setContentTitle("Tube").setContentText(label)
            .setSmallIcon(android.R.drawable.stat_sys_download)
            .setContentIntent(click).setOngoing(true).setOnlyAlertOnce(true)
            .setProgress(100,p.coerceAtLeast(0),p < 0).build()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (pending==0) startForeground(1, note("Valmistellaan…",-1))
        latestStart = startId
        val data = JSONArray(intent?.getStringExtra("tasks") ?: "[]")
        for (i in 0 until data.length()) {
            val job = data.getJSONObject(i)
            Jobs.add(job)
            val executor = if (job.optString("format")=="preview") previews else pool
            pending++
            try {
                executor.execute {
                    try { runTask(job) }
                    finally {
                        Handler(mainLooper).post {
                            pending--
                            if (pending==0) stopSelfResult(latestStart)
                        }
                    }
                }
            } catch (_: java.util.concurrent.RejectedExecutionException) {
                pending--
                Jobs.pause(job.getString("id"))
            }
        }
        if (pending==0) stopSelfResult(startId)
        return START_NOT_STICKY
    }

    private fun progress(id: String, text: String, percent: Int = -1) {
        if (!Jobs.set(id,"running",text,percent)) return
        val now = SystemClock.elapsedRealtime()
        if ((current.isEmpty() || current==id) && now - last > 850) {
            last = now
            notifications.notify(1,note(text,percent))
        }
    }

    private fun runTask(j: JSONObject) {
        val id = j.getString("id")
        if (!Jobs.live(id)) return
        if (j.optString("format")!="preview") current = id
        val dir = File(root,id)
        val power = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"Tube:Work")
        try {
            power.acquire(2 * 60 * 60 * 1000L)
            progress(id,"Valmistellaan…")
            synchronized(this) {
                YoutubeDL.init(this)
                FFmpeg.init(this)
                if (!Jobs.live(id)) return
                val settings = getSharedPreferences("engine", MODE_PRIVATE)
                val youtube = j.has("key") && !j.has("link") && j.optString("format") != "preview"
                if (youtube && !BuildConfig.DEBUG && !settings.getBoolean("updated",false)) {
                    progress(id,"Tarkistetaan latausmoottorin päivitys…")
                    runCatching {
                        YoutubeDL.updateYoutubeDL(this, YoutubeDL.UpdateChannel.STABLE)
                        settings.edit().putBoolean("updated",true).apply()
                    }
                    if (!Jobs.live(id)) return
                }
                if (j.getString("format") == "update") {
                    progress(id,"Tarkistetaan päivitystä…")
                    YoutubeDL.updateYoutubeDL(this, YoutubeDL.UpdateChannel.STABLE)
                    settings.edit().putBoolean("updated",true).apply()
                    Jobs.set(id,"done","Ajan tasalla " + YoutubeDL.versionName(this).orEmpty(),100)
                    return
                }
            }
            if (j.getString("format") == "repair") {
                dir.mkdirs()
                val staged = File(dir,"input.media")
                if (!staged.isFile) {
                    progress(id,"Luetaan valittua videota…")
                    val part = File(dir,"input.tmp")
                    val source = Uri.parse(j.getString("input"))
                    checkNotNull(contentResolver.openInputStream(source)).use { input ->
                        part.outputStream().use { output ->
                            val buffer = ByteArray(256*1024)
                            while (Jobs.live(id)) {
                                val n = input.read(buffer)
                                if (n<0) break
                                output.write(buffer,0,n)
                            }
                        }
                    }
                    if (!Jobs.live(id)) return
                    check(part.length()>0 && part.renameTo(staged)) { "Videota ei voitu lukea." }
                }
            }
            val tools = File(dir,"engine").apply { mkdirs() }
            for (name in listOf("host.py","media.py","profiles.json")) {
                assets.open(name).use { input -> File(tools,name).outputStream().use { input.copyTo(it) } }
            }
            root.mkdirs()
            val bin = applicationInfo.nativeLibraryDir
            val base = File(noBackupFilesDir,YoutubeDL.baseName)
            val home = File(base,"packages/python/usr").absolutePath
            val pb = ProcessBuilder("$bin/libpython.so","-u",File(tools,"host.py").absolutePath)
                .directory(root).redirectError(ProcessBuilder.Redirect.to(File("/dev/null")))
            pb.environment().apply {
                put("LD_LIBRARY_PATH","$home/lib:$base/packages/ffmpeg/usr/lib")
                put("SSL_CERT_FILE","$home/etc/tls/cert.pem")
                put("PATH",(System.getenv("PATH") ?: "") + ":" + bin)
                put("PYTHONHOME",home)
                put("HOME",home)
                put("PYTHONDONTWRITEBYTECODE","1")
                put("TMPDIR",cacheDir.absolutePath)
                put("TUBE_BIN",bin)
                put("TUBE_YT",File(File(base,YoutubeDL.ytdlpDirName),YoutubeDL.ytdlpBin).absolutePath)
            }
            val proc = pb.start()
            var result: JSONObject? = null
            var lastLine = ""
            try {
                proc.outputStream.write((j.toString()+"\n").toByteArray())
                proc.outputStream.flush()
                Jobs.attach(id,proc)
                proc.inputStream.bufferedReader().useLines { lines ->
                    lines.forEach { line ->
                        lastLine = line.take(200)
                        val msg = runCatching { JSONObject(line) }.getOrNull()
                        if (msg?.optString("state") == "running") {
                            progress(id,msg.optString("detail"),msg.optInt("percent",-1))
                            if (msg.has("hardware")) Codec.encode(dir,msg,pb.environment(),id)
                        } else if (msg != null) result = msg
                    }
                }
                proc.waitFor()
            } finally { if (proc.isAlive) proc.destroyForcibly() }
            if (!Jobs.live(id)) return
            val reply = result ?: error(lastLine.ifBlank { "Moottori ei vastannut." })
            if (reply.optString("state") != "done") error(reply.optString("detail"))
            if (j.optBoolean("verify")) {
                Jobs.set(id,"done",reply.optString("detail"),100)
                return
            }
            if (reply.has("preview")) {
                Jobs.preview = reply.getJSONObject("preview").put("id",id).put("key",j.getString("key")).toString()
                Jobs.previewId = id
                Jobs.set(id,"done","Valmis",100)
                return
            }
            val file = File(reply.getString("path")).canonicalFile
            require(file.path.startsWith(dir.canonicalPath + "/") && file.isFile && file.length() > 0)
            progress(id,"Tallennetaan…")
            publish(file,id)
        } catch (e: Exception) {
            val message = if (j.optString("format")=="repair" && (e is SecurityException || e is java.io.FileNotFoundException))
                "Tiedoston käyttöoikeus puuttuu. Valitse video uudelleen." else e.message.orEmpty()
            val detail = when {
                Regex("""(?i)\b(?:HTTP(?: error)?|server returned|status(?: code)?)\s*[:=]?\s*403\b""").containsMatchIn(message) ->
                    "Palvelu esti pyynnön (403). Tarkista videon saatavuus selaimessa."
                message.contains("Requested format") -> "Laatua ei saatavilla. Kokeile muuta muotoa tai nopeaa rajausta."
                message.contains("No space") -> "Tallennustila loppui."
                message.contains("Sign in",true) -> "Palvelu vaatii kirjautumisen."
                else -> message.lineSequence().lastOrNull { it.isNotBlank() }?.take(180) ?: "Käsittely epäonnistui."
            }
            Jobs.set(id,"error",detail)
        } finally {
            if (power.isHeld) power.release()
            if (current==id) current = ""
            if (!Jobs.finish(id)) dir.deleteRecursively()
        }
    }

    private fun publish(file: File, id: String) {
        val raw = getSharedPreferences("settings",0).getString("folder",null)
        val type = when (file.extension) {
            "mkv" -> "video/x-matroska"
            "opus" -> "audio/ogg"
            else -> MimeTypeMap.getSingleton().getMimeTypeFromExtension(file.extension) ?: "application/octet-stream"
        }
        val values = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME,file.name)
            put(MediaStore.MediaColumns.MIME_TYPE,type)
            put(MediaStore.MediaColumns.RELATIVE_PATH,Environment.DIRECTORY_DOWNLOADS + "/Tube")
            put(MediaStore.MediaColumns.IS_PENDING,1)
        }
        val uri = (if (raw != null) {
            val tree = Uri.parse(raw)
            val parent = DocumentsContract.buildDocumentUriUsingTree(tree,DocumentsContract.getTreeDocumentId(tree))
            DocumentsContract.createDocument(contentResolver,parent,type,file.name)
        } else contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI,values)) ?: error("Tarkista tallennuskansio.")
        var done = false
        try {
            var copied = 0L
            file.inputStream().use { input ->
                checkNotNull(contentResolver.openOutputStream(uri)).use { output ->
                    val bytes = ByteArray(256 * 1024)
                    while (Jobs.live(id)) {
                        val n = input.read(bytes)
                        if (n < 0) break
                        output.write(bytes,0,n)
                        copied += n
                    }
                }
            }
            if (!Jobs.live(id)) return
            check(copied > 0 && copied == file.length()) { "Tallennus jäi kesken. Tarkista vapaa tila." }
            if (raw == null) {
                val size = contentResolver.openFileDescriptor(uri,"r")?.use { it.statSize }
                check(size == null || size < 0 || size == copied) { "Tallennus jäi kesken. Tarkista vapaa tila." }
            }
            values.clear()
            values.put(MediaStore.MediaColumns.IS_PENDING,0)
            if (raw == null) check(contentResolver.update(uri,values,null,null) > 0)
            done = Jobs.set(id,"done","Valmis · "+file.name,100,uri)
        } finally {
            if (!done) runCatching { if (raw == null) contentResolver.delete(uri,null,null) else DocumentsContract.deleteDocument(contentResolver,uri) }
        }
    }

    override fun onTimeout(startId: Int, fgsType: Int) {
        Jobs.suspendAll()
        previews.shutdownNow()
        pool.shutdownNow()
        stopSelf()
    }

    override fun onDestroy() {
        if (pending>0) Jobs.suspendAll()
        previews.shutdownNow()
        pool.shutdownNow()
        super.onDestroy()
    }
}
