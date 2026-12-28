package fi.tube.app

import android.media.*
import android.os.SystemClock
import java.util.concurrent.atomic.AtomicLong
import java.io.File
import org.json.JSONObject

object Codec {
    val profile: String by lazy {
        val result = JSONObject()
        val list = runCatching { MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos.filter { it.isHardwareAccelerated } }.getOrDefault(emptyList())
        val sizes = listOf(7680 to 4320,3840 to 2160,2560 to 1440,1920 to 1080,1280 to 720,854 to 480,640 to 360)
        for ((key,mime) in mapOf("h264" to "video/avc","hevc" to "video/hevc","av1" to "video/av01","vp9" to "video/x-vnd.on2.vp9")) {
            for (encode in listOf(false,true)) {
                val caps = list.filter { it.isEncoder==encode && mime in it.supportedTypes }.mapNotNull {
                    runCatching { it.getCapabilitiesForType(mime).videoCapabilities }.getOrNull()
                }
                for (rate in listOf(30,60)) {
                    val size = sizes.firstOrNull { (w,h) ->
                        caps.any { runCatching { it.areSizeAndRateSupported(w,h,rate.toDouble()) }.getOrDefault(false) }
                    }
                    result.put(key+(if (encode) "Enc" else "")+rate,size?.second ?: 0)
                }
            }
        }
        result.toString()
    }

    private fun fill(image: Image, frame: ByteArray, w: Int, h: Int) {
        require(image.width==w && image.height==h && image.planes.size==3)
        var offset = 0
        for ((i,plane) in image.planes.withIndex()) {
            val width = if (i==0) w else w/2
            val height = if (i==0) h else h/2
            val buffer = plane.buffer
            val start = buffer.position()
            repeat(height) { y ->
                val row = start+y*plane.rowStride
                if (plane.pixelStride==1) {
                    buffer.position(row)
                    buffer.put(frame,offset,width)
                } else {
                    for (x in 0 until width) buffer.put(row+x*plane.pixelStride,frame[offset+x])
                }
                offset += width
            }
        }
        check(offset==frame.size)
    }

    fun encode(dir: File, msg: JSONObject, env: Map<String,String>, id: String) {
        val result = runCatching {
            val src = File(msg.getString("file")).canonicalFile
            require(src.path.startsWith(dir.canonicalPath+"/") && src.isFile)
            val mime = when(msg.getString("hardware")) {
                "hevc" -> "video/hevc"
                "av1" -> "video/av01"
                else -> "video/avc"
            }
            val fps = msg.getDouble("rate")
            require(fps in 1.0..120.0)
            val reader = MediaMetadataRetriever()
            val (w,h) = try {
                reader.setDataSource(src.path)
                require((reader.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_ROTATION)?.toInt() ?: 0)==0)
                reader.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)!!.toInt() to
                    reader.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)!!.toInt()
            } finally { reader.release() }
            require(w in 16..8192 && h in 16..8192 && w%2==0 && h%2==0)
            val color = MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420Flexible
            val info = MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos
                .filter { it.isEncoder && it.isHardwareAccelerated && it.supportedTypes.contains(mime) }
                .first { c ->
                    val caps = c.getCapabilitiesForType(mime)
                    caps.videoCapabilities?.areSizeAndRateSupported(w,h,fps)==true && color in caps.colorFormats
                }
            val caps = info.getCapabilitiesForType(mime)
            val format = MediaFormat.createVideoFormat(mime,w,h).apply {
                setInteger(MediaFormat.KEY_COLOR_FORMAT,color)
                setInteger(MediaFormat.KEY_BIT_RATE,caps.videoCapabilities!!.bitrateRange.clamp((w*h*fps*.11).toInt().coerceAtLeast(750000)))
                setFloat(MediaFormat.KEY_FRAME_RATE,fps.toFloat())
                setInteger(MediaFormat.KEY_I_FRAME_INTERVAL,1)
                setInteger(MediaFormat.KEY_MAX_B_FRAMES,0)
            }
            val codec = MediaCodec.createByCodecName(info.name)
            try {
                codec.configure(format,null,null,MediaCodec.CONFIGURE_FLAG_ENCODE)
                codec.start()
                val mux = MediaMuxer(File(dir,"accelerated.mp4").path,MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
                try {
                    val pix = "yuv420p"
                    val process = ProcessBuilder(env.getValue("TUBE_BIN")+"/libffmpeg.so","-nostdin","-v","error",
                        "-protocol_whitelist","file","-format_whitelist","mov,matroska,webm,avi,mpegts,mpeg,flv,asf,ogg",
                        "-i",src.path,"-map","0:V:0","-vf","fps=$fps","-pix_fmt",pix,"-f","rawvideo","-")
                        .apply { environment().putAll(env) }.redirectError(File("/dev/null")).start()
                    val pulse = AtomicLong(SystemClock.elapsedRealtime())
                    val guard = kotlin.concurrent.thread(isDaemon=true) {
                        try {
                            while (process.isAlive) {
                                Thread.sleep(250)
                                if (!Jobs.live(id) || SystemClock.elapsedRealtime()-pulse.get()>30000) {
                                    process.destroyForcibly()
                                    break
                                }
                            }
                        } catch (_: InterruptedException) {}
                    }
                    try {
                        var track = -1
                        var count = 0L
                        var ended = false
                        val buf = MediaCodec.BufferInfo()
                        val frame = ByteArray(w*h*3/2)
                        val input = java.io.DataInputStream(process.inputStream.buffered(262144))
                        var active = SystemClock.elapsedRealtime()
                        while (Jobs.live(id)) {
                            check(SystemClock.elapsedRealtime()-active<30000)
                            val index = if (ended) -1 else codec.dequeueInputBuffer(5000)
                            if (index>=0) {
                                val first = input.read()
                                ended = first<0
                                if (!ended) {
                                    frame[0] = first.toByte()
                                    input.readFully(frame,1,frame.size-1)
                                    fill(checkNotNull(codec.getInputImage(index)),frame,w,h)
                                }
                                codec.queueInputBuffer(index,0,if (ended) 0 else frame.size,
                                    (count*1000000.0/fps).toLong(),if (ended) MediaCodec.BUFFER_FLAG_END_OF_STREAM else 0)
                                count++
                                active = SystemClock.elapsedRealtime()
                                pulse.set(active)
                            }
                            val out = codec.dequeueOutputBuffer(buf,if (index<0) 5000L else 0L)
                            if (out==MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                                check(track<0)
                                track = mux.addTrack(codec.outputFormat)
                                mux.start()
                            } else if (out>=0) {
                                if (buf.size>0 && buf.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG==0) {
                                    check(track>=0)
                                    mux.writeSampleData(track,codec.getOutputBuffer(out)!!,buf)
                                }
                                codec.releaseOutputBuffer(out,false)
                                active = SystemClock.elapsedRealtime()
                                pulse.set(active)
                                if (buf.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM!=0) break
                            }
                        }
                        check(ended && Jobs.live(id) && process.waitFor()==0)
                        mux.stop()
                    } finally { guard.interrupt(); process.destroyForcibly() }
                } finally { mux.release() }
            } finally { codec.release() }
            if (info.isHardwareAccelerated) "GPU" else "CPU"
        }.getOrDefault("failed")
        File(dir,"hw.tmp").apply { writeText(result); check(renameTo(File(dir,"hw.done"))) }
    }
}
