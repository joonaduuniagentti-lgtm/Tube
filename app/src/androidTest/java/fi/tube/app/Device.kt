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
        val key = "YE7VzlLtp-4"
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
            for (fmt in listOf("mp4","gif","jpg")) {
                val parts = if (fmt=="mp4") ""","pieces":[{"start":500,"end":2500},{"start":3000,"end":4000}]""" else ""
                screen.Bridge().submit("""[{"key":"Ab_01234-56","format":"$fmt","exact":true,"quality":360,"start":500,"end":2500$parts}]""")
                await(screen,fmt,false)
            }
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
                if (fmt=="update") {
                    Log.i("DeviceCheck",row.optString("detail"))
                    Jobs.clear()
                    return
                }
                val uri = checkNotNull(Jobs.uri(row.getString("id")))
                try {
                    if (fmt=="mp4") {
                        val reader = android.media.MediaMetadataRetriever()
                        try {
                            reader.setDataSource(screen,uri)
                            checkNotNull(reader.getFrameAtTime())
                            val ms = reader.extractMetadata(android.media.MediaMetadataRetriever.METADATA_KEY_DURATION)!!.toLong()
                            if (!remote) check(ms in 2750..3250) { "duration $ms" }
                            Log.i("DeviceCheck","$remote $fmt decoded $ms")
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
