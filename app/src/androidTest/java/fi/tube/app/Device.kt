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
    @Test fun check() {
        val test = InstrumentationRegistry.getInstrumentation()
        val key = "YE7VzlLtp-4"
        val screen = test.startActivitySync(Intent(test.targetContext,Main::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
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
        screen.Bridge().submit("""[{"key":"$key","format":"mp4","mute":true,"quality":360,"start":15000,"end":18500}]""")
        repeat(150) {
            Thread.sleep(1000)
            val row = JSONArray(Jobs.list()).optJSONObject(0) ?: return@repeat
            val state = row.optString("state")
            if (state=="error") {
                val reason = row.optString("detail").replace(Regex("https?://\\S+"),"…").take(150)
                Log.i("DeviceCheck","remote "+reason)
                check(listOf("403","vahvistusta","laatu","yhteys","429","pyyntöjä","video","saatavilla","[youtube]").any { reason.contains(it,true) }) { reason }
                return
            }
            if (state=="done") {
                val uri = checkNotNull(Jobs.uri(row.getString("id")))
                val reader = android.media.MediaMetadataRetriever()
                try {
                    reader.setDataSource(screen,uri)
                    checkNotNull(reader.getFrameAtTime())
                    Log.i("DeviceCheck","decoded")
                } finally {
                    reader.release()
                    screen.contentResolver.delete(uri,null,null)
                }
                return
            }
        }
        error("timeout")
    }
}
