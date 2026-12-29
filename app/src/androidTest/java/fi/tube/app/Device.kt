package fi.tube.app

import android.content.Intent
import android.util.Log
import android.webkit.WebView
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONArray
import org.junit.Test
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

class Device {
    @Test fun local() {
        runCheck(false)
    }

    @Test fun remote() {
        runCheck(true)
    }

    private fun runCheck(online: Boolean) {
        val test = InstrumentationRegistry.getInstrumentation()
        val key = if (online) "YE7VzlLtp-4" else "Ab_01234-56"
        val screen = test.startActivitySync(Intent(test.targetContext,Main::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
            action = Intent.ACTION_SEND
            type = "text/plain"
            putExtra(Intent.EXTRA_TEXT, "https://youtu.be/$key?t=15")
        }) as Main
        Thread.sleep(4500)
        val ready = CountDownLatch(1)
        test.runOnMainSync {
            val view = screen.findViewById<android.view.ViewGroup>(android.R.id.content).getChildAt(0) as WebView
            view.evaluateJavascript("document.getElementById('source').value") { value ->
                if (value.contains(key)) ready.countDown()
            }
        }
        check(ready.await(10,TimeUnit.SECONDS)) { "UI" }
        Jobs.clear()
        if (!online) {
            org.junit.Assume.assumeTrue(test.targetContext.assets.list("")!!.contains("fixture"))
            val task = org.json.JSONObject().put("id",java.util.UUID.randomUUID().toString()).put("state","paused")
            val id = task.getString("id")
            val partial = java.io.File(screen.noBackupFilesDir,"work/$id")
            partial.mkdirs()
            Jobs.add(task)
            checkNotNull(Jobs.resume(id))
            Jobs.cancel(id)
            repeat(50) { if (partial.exists()) Thread.sleep(20) }
            check(!partial.exists())
            Jobs.clear()
            val summaryReady = CountDownLatch(1)
            test.runOnMainSync {
                val view = screen.findViewById<android.view.ViewGroup>(android.R.id.content).getChildAt(0) as WebView
                val poll = object: Runnable {
                    override fun run() {
                        view.evaluateJavascript("""
                            !document.getElementById('summary').hidden &&
                            document.getElementById('title').textContent.length>0 &&
                            document.getElementById('status').className==='good'
                        """.trimIndent()) { ok ->
                            if (ok=="true") summaryReady.countDown()
                            else if (summaryReady.count>0) view.postDelayed(this,300)
                        }
                    }
                }
                view.post(poll)
            }
            check(summaryReady.await(30,TimeUnit.SECONDS)) { "metadata "+Jobs.list().take(250) }
            Log.i("DeviceCheck","metadata OK")
            for (fmt in listOf("mp4","gif","jpg")) {
                val parts = if (fmt=="mp4") ""","pieces":[{"start":500,"end":2500},{"start":3000,"end":4000}]""" else ""
                screen.Bridge().submit("""[{"key":"Ab_01234-56","format":"$fmt","exact":true,"quality":360,"start":500,"end":2500$parts}]""")
                await(screen,fmt,false)
            }
            screen.Bridge().submit("""[{"key":"Ab_01234-56","format":"mp4","smart":true,"exact":true,"quality":4320,"start":250,"end":3250}]""")
            await(screen,"mp4",false)
            screen.Bridge().submit("""[{"key":"Ab_01234-56","format":"preview","play":true,"quality":360,"start":500,"end":-1}]""")
            await(screen,"preview",false)
            val loaded = CountDownLatch(1)
            test.runOnMainSync {
                val view = screen.findViewById<android.view.ViewGroup>(android.R.id.content).getChildAt(0) as WebView
                view.evaluateJavascript("""
                    window.receive('https://youtu.be/Ab_01234-56',false)
                    loadMedia(JSON.parse(Tube.peek('')))
                """.trimIndent(),null)
                val poll = object: Runnable {
                    override fun run() {
                        view.evaluateJavascript("""
                            (function(){
                              const player=document.getElementById('film')
                              if (player.readyState<2 || player.hidden) return false
                              document.getElementById('next').click()
                              const a=Number(document.getElementById('seek').value)
                              document.getElementById('prev').click()
                              const b=Number(document.getElementById('seek').value)
                              return a===542 && b===500
                            })()
                        """.trimIndent()) { ok ->
                            if (ok=="true") loaded.countDown()
                            else if (loaded.count>0) view.postDelayed(this,300)
                        }
                    }
                }
                view.postDelayed(poll,500)
            }
            check(loaded.await(15,TimeUnit.SECONDS)) { "preview frames" }
            Jobs.clear()
            check(Jobs.preview.isEmpty() && Jobs.previewId.isEmpty())
            Log.i("DeviceCheck","preview frames OK")
            val profile = org.json.JSONObject(screen.Bridge().capabilities())
            check(profile.has("h26430") && profile.has("av1Enc60"))
            Log.i("DeviceCheck","profile OK")
            screen.Bridge().submit("""[{"key":"net_test_1","link":"https://vimeo.com/33951933","format":"mp4","start":1000,"end":4000,"mute":true,"quality":1080,"exact":true}]""")
            await(screen,"mp4",false)
            screen.Bridge().submit("""[{"key":"net_page_1","link":"https://media.example.org/watch","format":"mp4","start":1000,"end":4000,"mute":true,"quality":1080,"exact":true}]""")
            await(screen,"mp4",false)
            Log.i("DeviceCheck","HTML OK")
            for (method in listOf("testEncoder","localCut")) {
                screen.Bridge().submit("""[{"key":"Ab_01234-56","format":"mp4","start":0,"end":3000,"quality":1080,"exact":true,"$method":true}]""")
                await(screen,"mp4",false)
                Log.i("DeviceCheck","$method OK")
            }
            for (split in listOf(false,true)) {
                screen.Bridge().submit("""[{"key":"Ab_01234-56","format":"mp4","start":10000,"end":24000,"quality":1080,"exact":true,"testSync":true,"split":$split,"expectAudio":true}]""")
                await(screen,"mp4",false)
                Log.i("DeviceCheck","Sync recovery 10-24 split=$split OK")
            }
            val resolver = screen.contentResolver
            val values = android.content.ContentValues().apply {
                put(android.provider.MediaStore.MediaColumns.DISPLAY_NAME,"sample.mp4")
                put(android.provider.MediaStore.MediaColumns.MIME_TYPE,"video/mp4")
            }
            val source = checkNotNull(resolver.insert(android.provider.MediaStore.Downloads.EXTERNAL_CONTENT_URI,values))
            try {
                val bytes = screen.assets.open("fixture.mp4").use { it.readBytes() }
                checkNotNull(resolver.openOutputStream(source)).use { it.write(bytes) }
                for (policy in listOf("quality","compatible")) {
                    val spec = org.json.JSONObject().put("format","repair").put("input",source.toString()).put("policy",policy)
                    screen.Bridge().submit(JSONArray().put(spec).toString())
                    await(screen,"repair",false)
                    check(checkNotNull(resolver.openInputStream(source)).use { it.readBytes() }.contentEquals(bytes))
                }
            } finally { resolver.delete(source,null,null) }
            var detail = ""
            for (limited in listOf(true,false)) {
                screen.Bridge().submit("""[{"key":"Ab_01234-56","format":"mp4","start":1000,"end":4000,"quality":360,"exact":true,"limited":$limited}]""")
                val until = System.currentTimeMillis()+30000
                while (System.currentTimeMillis()<until && JSONArray(Jobs.list()).optJSONObject(0)?.optString("state")!="error") Thread.sleep(250)
                val message = JSONArray(Jobs.list()).getJSONObject(0).getString("detail")
                check(message.contains("[429:") && (limited || detail==message)) { message }
                detail = message
                Jobs.clear()
            }
            Log.i("DeviceCheck","HTTP 429 pause OK")
            return
        }
        screen.Bridge().submit("""[{"format":"update"}]""")
        await(screen,"update",true)
        screen.Bridge().submit("""[{"key":"$key","format":"mp4","mute":true,"quality":360,"start":15000,"end":18500}]""")
        await(screen,"mp4",true)
    }

    private fun await(screen: Main, fmt: String, remote: Boolean) {
        repeat(150) {
            Thread.sleep(1000)
            val row = JSONArray(Jobs.list()).optJSONObject(0) ?: return@repeat
            if (row.optString("format") != fmt) return@repeat
            val state = row.optString("state")
            if (state=="error") {
                val reason = row.optString("detail").replace(Regex("https?://\\S+"),"…").take(150)
                Log.i("DeviceCheck","$remote $fmt "+reason)
                error(reason)
            }
            if (state=="done") {
                if (fmt=="preview") {
                    val data = org.json.JSONObject(Jobs.preview)
                    check(data.getString("clip").length in 2000..950000 && data.getDouble("rate")>0)
                    Log.i("DeviceCheck","preview "+data.getDouble("rate"))
                    return
                }
                if (fmt=="update") {
                    Log.i("DeviceCheck",row.optString("detail"))
                    Jobs.clear()
                    return
                }
                val uri = checkNotNull(Jobs.uri(row.getString("id")))
                try {
                    if (fmt=="mp4" || fmt=="repair") {
                        val reader = android.media.MediaMetadataRetriever()
                        try {
                            reader.setDataSource(screen,uri)
                            check(row.getString("detail").startsWith("Valmis · "))
                            Log.i("DeviceCheck",row.getString("detail"))
                            for (time in listOf(300000L,1500000L,2600000L)) {
                                checkNotNull(reader.getFrameAtTime(time,android.media.MediaMetadataRetriever.OPTION_CLOSEST)).recycle()
                            }
                            val ms = reader.extractMetadata(android.media.MediaMetadataRetriever.METADATA_KEY_DURATION)!!.toLong()
                            if (row.optBoolean("testSync")) {
                                check(ms in 13900..14100) { "duration $ms" }
                                check(reader.extractMetadata(android.media.MediaMetadataRetriever.METADATA_KEY_HAS_AUDIO) == "yes")
                                checkNotNull(reader.getFrameAtTime(13000000L,android.media.MediaMetadataRetriever.OPTION_CLOSEST)).recycle()
                            } else if (!remote) check(ms in 2750..3250) { "duration $ms" }
                            Log.i("DeviceCheck","$remote $fmt "+row.optString("policy")+" decoded $ms")
                        } finally { reader.release() }
                    } else {
                        val image = screen.contentResolver.openInputStream(uri).use { android.graphics.BitmapFactory.decodeStream(it) }
                        checkNotNull(image)
                        Log.i("DeviceCheck","$remote $fmt decoded " + image.width)
                    }
                } finally {
                    screen.contentResolver.delete(uri,null,null)
                    Jobs.clear()
                }
                return
            }
        }
        error("timeout")
    }
}
