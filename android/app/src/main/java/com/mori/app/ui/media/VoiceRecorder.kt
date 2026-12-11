package com.mori.app.ui.media

import android.content.Context
import android.media.MediaRecorder
import android.os.Build
import java.io.File

/**
 * 真实录音：MIC → AAC 封装为 .m4a，落在 cacheDir/voice。
 * 只负责采集，不做识别；识别由 Repository.transcribeVoice 走业务服务。
 */
class VoiceRecorder(private val context: Context) {
    private var recorder: MediaRecorder? = null
    private var target: File? = null

    fun start(): Result<File> = try {
        val dir = File(context.cacheDir, "voice").apply { mkdirs() }
        val file = File(dir, "v-${System.currentTimeMillis()}.m4a")
        val r = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            MediaRecorder(context)
        } else {
            @Suppress("DEPRECATION")
            MediaRecorder()
        }
        r.setAudioSource(MediaRecorder.AudioSource.MIC)
        r.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
        r.setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
        r.setAudioSamplingRate(16_000)
        r.setAudioEncodingBitRate(64_000)
        r.setOutputFile(file.absolutePath)
        r.prepare()
        r.start()
        recorder = r
        target = file
        Result.success(file)
    } catch (e: Exception) {
        runCatching { recorder?.release() }
        recorder = null
        Result.failure(e)
    }

    fun stop(): File? {
        val file = target
        try { recorder?.stop() } catch (_: Exception) {
            // 录制过短会抛 RuntimeException，此时文件不可用
            file?.delete()
            recorder?.release()
            recorder = null
            target = null
            return null
        }
        runCatching { recorder?.release() }
        recorder = null
        target = null
        return file?.takeIf { it.exists() && it.length() > 0 }
    }

    fun cancel() {
        runCatching { recorder?.stop() }
        runCatching { recorder?.release() }
        recorder = null
        target?.delete()
        target = null
    }
}
