from pathlib import Path
import sys
root = Path(sys.argv[1])
main = root / 'app/src/main/java/ai/vesper/app/MainActivity.kt'
app = root / 'app/src/main/assets/vesper/src/app.js'
bridge = root / 'app/src/main/assets/vesper/src/native-download.js'
css = root / 'app/src/main/assets/vesper/styles.css'

s = main.read_text()
# Correct the escaped Kotlin dollar so the real navigation-bar inset is injected into the sidebar CSS.
s = s.replace(r"'\${bottomCssPx}px'", r"'${bottomCssPx}px'")
imports = '''import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.audiofx.AcousticEchoCanceler
import android.media.audiofx.NoiseSuppressor
import android.media.audiofx.AutomaticGainControl
'''
if 'import android.media.AudioRecord' not in s:
    s = s.replace('import android.graphics.Color\n', 'import android.graphics.Color\n' + imports, 1)

fields = '''    private var pendingNativeAudioReply: JavaScriptReplyProxy? = null
    private var pendingNativeAudioRequestId: String? = null
    @Volatile private var nativeAudioRunning = false
    private var nativeAudioRecord: AudioRecord? = null
    private var nativeAudioThread: Thread? = null
    private var nativeAudioManager: AudioManager? = null
    private var previousAudioMode: Int = AudioManager.MODE_NORMAL
    private var nativeAudioFocusRequest: AudioFocusRequest? = null
    private var nativeAudioFocusListener = AudioManager.OnAudioFocusChangeListener { }
    private var echoCanceler: AcousticEchoCanceler? = null
    private var noiseSuppressor: NoiseSuppressor? = null
    private var automaticGainControl: AutomaticGainControl? = null

    private val nativeAudioPermissionLauncher = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        val reply = pendingNativeAudioReply
        val requestId = pendingNativeAudioRequestId
        pendingNativeAudioReply = null
        pendingNativeAudioRequestId = null
        if (reply != null && requestId != null) {
            if (granted) startNativeAudioCapture(reply, requestId)
            else postNativeReply(reply, requestId, "ERROR:Microphone permission was denied. Allow VesperAI to use the microphone in Android Settings.")
        }
    }

'''
needle = '    private val maxDownloadBytes = 100L * 1024L * 1024L\n'
if 'private var nativeAudioRunning' not in s:
    s = s.replace(needle, needle + '\n' + fields, 1)

methods = r'''    private fun postNativeReply(replyProxy: JavaScriptReplyProxy, requestId: String, value: Any) {
        runOnUiThread {
            try {
                replyProxy.postMessage(JSONObject().put("id", requestId).put("value", value).toString())
            } catch (_: Exception) { }
        }
    }

    private fun beginNativeAudioCapture(replyProxy: JavaScriptReplyProxy, requestId: String) {
        runOnUiThread {
            if (nativeAudioRunning && nativeAudioRecord?.recordingState == AudioRecord.RECORDSTATE_RECORDING) {
                postNativeReply(replyProxy, requestId, true)
                return@runOnUiThread
            }
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                startNativeAudioCapture(replyProxy, requestId)
            } else {
                pendingNativeAudioReply = replyProxy
                pendingNativeAudioRequestId = requestId
                nativeAudioPermissionLauncher.launch(Manifest.permission.RECORD_AUDIO)
            }
        }
    }

    private fun createNativeAudioRecord(): AudioRecord {
        val sampleRates = intArrayOf(48000, 44100, 16000)
        val sources = intArrayOf(MediaRecorder.AudioSource.VOICE_COMMUNICATION, MediaRecorder.AudioSource.MIC, MediaRecorder.AudioSource.VOICE_RECOGNITION)
        var lastError: Exception? = null
        for (sampleRate in sampleRates) {
            val minimum = try {
                AudioRecord.getMinBufferSize(sampleRate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
            } catch (_: Exception) { AudioRecord.ERROR }
            if (minimum <= 0) continue
            for (source in sources) {
                var recorder: AudioRecord? = null
                try {
                    val builder = AudioRecord.Builder()
                        .setAudioSource(source)
                        .setAudioFormat(AudioFormat.Builder()
                            .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                            .setSampleRate(sampleRate)
                            .setChannelMask(AudioFormat.CHANNEL_IN_MONO)
                            .build())
                        .setBufferSizeInBytes(maxOf(minimum * 2, sampleRate / 10 * 2))
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) builder.setPrivacySensitive(true)
                    recorder = builder.build()
                    if (recorder.state != AudioRecord.STATE_INITIALIZED) throw IllegalStateException("Android could not initialize its microphone recorder (rate=$sampleRate, source=$source).")
                    recorder.startRecording()
                    if (recorder.recordingState != AudioRecord.RECORDSTATE_RECORDING) throw IllegalStateException("Android did not enter microphone recording mode.")
                    return recorder
                } catch (error: Exception) {
                    lastError = error
                    try { recorder?.release() } catch (_: Exception) { }
                }
            }
        }
        throw IllegalStateException("No supported Android microphone input could be opened. " + (lastError?.message ?: "Try allowing microphone access and checking the device microphone privacy switch."))
    }

    private fun startNativeAudioCapture(replyProxy: JavaScriptReplyProxy, requestId: String) {
        try {
            stopNativeAudioCapture()
            val manager = getSystemService(AUDIO_SERVICE) as AudioManager
            nativeAudioManager = manager
            previousAudioMode = manager.mode
            manager.mode = AudioManager.MODE_IN_COMMUNICATION
            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    val attributes = AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .build()
                    val focusRequest = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
                        .setAudioAttributes(attributes)
                        .setOnAudioFocusChangeListener(nativeAudioFocusListener)
                        .setWillPauseWhenDucked(false)
                        .build()
                    nativeAudioFocusRequest = focusRequest
                    manager.requestAudioFocus(focusRequest)
                } else {
                    @Suppress("DEPRECATION")
                    manager.requestAudioFocus(nativeAudioFocusListener, AudioManager.STREAM_VOICE_CALL, AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
                }
            } catch (_: Exception) { }

            val recorder = createNativeAudioRecord()
            nativeAudioRecord = recorder
            try { if (AcousticEchoCanceler.isAvailable()) echoCanceler = AcousticEchoCanceler.create(recorder.audioSessionId)?.apply { enabled = true } } catch (_: Exception) { }
            try { if (NoiseSuppressor.isAvailable()) noiseSuppressor = NoiseSuppressor.create(recorder.audioSessionId)?.apply { enabled = true } } catch (_: Exception) { }
            try { if (AutomaticGainControl.isAvailable()) automaticGainControl = AutomaticGainControl.create(recorder.audioSessionId)?.apply { enabled = true } } catch (_: Exception) { }

            nativeAudioRunning = true
            val sampleRate = recorder.sampleRate
            nativeAudioThread = Thread({
                val samplesPerFrame = maxOf(1, (sampleRate * 40) / 1000)
                val input = ShortArray(samplesPerFrame)
                try {
                    while (nativeAudioRunning && nativeAudioRecord === recorder && !Thread.currentThread().isInterrupted) {
                        var count = 0
                        while (count < samplesPerFrame && nativeAudioRunning && nativeAudioRecord === recorder) {
                            val read = recorder.read(input, count, samplesPerFrame - count, AudioRecord.READ_BLOCKING)
                            if (read < 0) throw IllegalStateException("Android microphone read failed (code $read).")
                            if (read > 0) count += read
                        }
                        if (!nativeAudioRunning || count == 0) break
                        val output = if (sampleRate == 16000) input.copyOf(count) else resamplePcm16(input, count, sampleRate, 16000)
                        val bytes = ByteArray(output.size * 2)
                        for (i in output.indices) {
                            val value = output[i].toInt()
                            bytes[i * 2] = (value and 0xff).toByte()
                            bytes[i * 2 + 1] = ((value shr 8) and 0xff).toByte()
                        }
                        val encoded = Base64.encodeToString(bytes, Base64.NO_WRAP)
                        val quoted = JSONObject.quote(encoded)
                        runOnUiThread {
                            if (nativeAudioRunning && nativeAudioRecord === recorder && !isFinishing && !isDestroyed) {
                                webView.evaluateJavascript("window.VesperNativeAudio&&window.VesperNativeAudio.onPcm($quoted)", null)
                            }
                        }
                    }
                } catch (error: Exception) {
                    if (nativeAudioRunning && nativeAudioRecord === recorder) {
                        val quoted = JSONObject.quote(error.message ?: "Android microphone capture stopped unexpectedly.")
                        runOnUiThread {
                            if (nativeAudioRunning && nativeAudioRecord === recorder && !isFinishing && !isDestroyed) {
                                webView.evaluateJavascript("window.VesperNativeAudio&&window.VesperNativeAudio.onError($quoted)", null)
                                stopNativeAudioCapture()
                            }
                        }
                    }
                }
            }, "VesperNativeAudioCapture").apply { priority = Thread.NORM_PRIORITY + 1; start() }
            postNativeReply(replyProxy, requestId, true)
        } catch (error: Exception) {
            stopNativeAudioCapture()
            postNativeReply(replyProxy, requestId, "ERROR:" + (error.message ?: "Android could not start microphone capture."))
        }
    }

    private fun resamplePcm16(input: ShortArray, count: Int, inputRate: Int, outputRate: Int): ShortArray {
        if (count <= 0) return ShortArray(0)
        val outputCount = maxOf(1, (count.toLong() * outputRate / inputRate).toInt())
        return ShortArray(outputCount) { index ->
            val position = index.toDouble() * inputRate / outputRate
            val left = position.toInt().coerceIn(0, count - 1)
            val right = (left + 1).coerceAtMost(count - 1)
            val fraction = position - left
            (input[left] + (input[right] - input[left]) * fraction).toInt().coerceIn(Short.MIN_VALUE.toInt(), Short.MAX_VALUE.toInt()).toShort()
        }
    }

    private fun stopNativeAudioCapture() {
        nativeAudioRunning = false
        val recorder = nativeAudioRecord
        nativeAudioRecord = null
        try { recorder?.stop() } catch (_: Exception) { }
        try { recorder?.release() } catch (_: Exception) { }
        nativeAudioThread?.interrupt()
        nativeAudioThread = null
        try { echoCanceler?.release() } catch (_: Exception) { }
        try { noiseSuppressor?.release() } catch (_: Exception) { }
        try { automaticGainControl?.release() } catch (_: Exception) { }
        echoCanceler = null
        noiseSuppressor = null
        automaticGainControl = null
        val manager = nativeAudioManager
        if (manager != null) {
            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    nativeAudioFocusRequest?.let { manager.abandonAudioFocusRequest(it) }
                } else {
                    @Suppress("DEPRECATION")
                    manager.abandonAudioFocus(nativeAudioFocusListener)
                }
            } catch (_: Exception) { }
            try { manager.mode = previousAudioMode } catch (_: Exception) { }
        }
        nativeAudioFocusRequest = null
        nativeAudioManager = null
    }

'''
if 'private fun beginNativeAudioCapture' not in s:
    s = s.replace('    private fun handleNativeMessage(rawMessage: String, replyProxy: JavaScriptReplyProxy) {\n', methods + '    private fun handleNativeMessage(rawMessage: String, replyProxy: JavaScriptReplyProxy) {\n', 1)

old = '''        val requestId = request.optString("id")
        val result: Any = try {
            when (request.optString("action")) {
                "begin" -> {'''
new = '''        val requestId = request.optString("id")
        when (request.optString("action")) {
            "audioStart" -> { beginNativeAudioCapture(replyProxy, requestId); return }
            "audioStop" -> { stopNativeAudioCapture(); postNativeReply(replyProxy, requestId, true); return }
            else -> { }
        }
        val result: Any = try {
            when (request.optString("action")) {
                "begin" -> {'''
if old not in s:
    raise SystemExit('Could not locate native message action routing.')
s = s.replace(old, new, 1)
s = s.replace('    override fun onDestroy() {\n        fileCallback?.onReceiveValue(null)\n', '    override fun onDestroy() {\n        stopNativeAudioCapture()\n        fileCallback?.onReceiveValue(null)\n', 1)

old_insets = '''        // System-bar insets are handled by the Android decor view, not WebView padding.
        webView.setPadding(0, 0, 0, 0)
'''
new_insets = '''        // Keep the WebView viewport unchanged; reserve the Android navigation area only
        // for the sidebar footer so the signed-in account control remains tappable.
        webView.setPadding(0, 0, 0, 0)
        ViewCompat.setOnApplyWindowInsetsListener(window.decorView) { _, insets ->
            val bottomPx = insets.getInsets(WindowInsetsCompat.Type.navigationBars()).bottom
            val bottomCssPx = (bottomPx / resources.displayMetrics.density).coerceAtLeast(0f)
            webView.post {
                webView.evaluateJavascript(
                    "document.documentElement.style.setProperty('--android-safe-bottom', '\${bottomCssPx}px')",
                    null
                )
            }
            insets
        }
        ViewCompat.requestApplyInsets(window.decorView)
'''
if old_insets in s:
    s = s.replace(old_insets, new_insets, 1)
elif '--android-safe-bottom' not in s:
    raise SystemExit('Could not apply system navigation inset handling.')
s = s.replace(r"'\${bottomCssPx}px'", r"'${bottomCssPx}px'")
main.write_text(s)

s = bridge.read_text()
if 'startNativeLiveAudio' not in s:
    s += '''

// Native Android Live audio uses AudioRecord instead of WebView getUserMedia.
let nativeLiveAudioFrameHandler = null;
let nativeLiveAudioErrorHandler = null;
if (typeof window !== 'undefined') {
  window.VesperNativeAudio = window.VesperNativeAudio || {};
  window.VesperNativeAudio.onPcm = encoded => {
    if (nativeLiveAudioFrameHandler) nativeLiveAudioFrameHandler(String(encoded || ''));
  };
  window.VesperNativeAudio.onError = message => {
    if (nativeLiveAudioErrorHandler) nativeLiveAudioErrorHandler(String(message || 'Android microphone capture stopped.'));
  };
}

export function hasNativeLiveAudio() {
  return Boolean(getBridge());
}

export async function startNativeLiveAudio(onFrame, onError) {
  if (!getBridge()) throw new Error('Native Android audio is unavailable in this build.');
  nativeLiveAudioFrameHandler = typeof onFrame === 'function' ? onFrame : null;
  nativeLiveAudioErrorHandler = typeof onError === 'function' ? onError : null;
  try {
    const result = await nativeRequest('audioStart');
    if (result !== true) throw new Error(String(result || 'Android could not start native microphone capture.').replace(/^ERROR:/, ''));
    return true;
  } catch (error) {
    nativeLiveAudioFrameHandler = null;
    nativeLiveAudioErrorHandler = null;
    throw error;
  }
}

export function stopNativeLiveAudio() {
  nativeLiveAudioFrameHandler = null;
  nativeLiveAudioErrorHandler = null;
  if (getBridge()) void nativeRequest('audioStop').catch(() => {});
}
'''
bridge.write_text(s)

s = app.read_text()
old_import = "import { downloadBlob } from './native-download.js';"
new_import = "import { downloadBlob, hasNativeLiveAudio, startNativeLiveAudio, stopNativeLiveAudio } from './native-download.js';"
if old_import in s and new_import not in s: s = s.replace(old_import, new_import, 1)
old_stop = '''function stopLiveCapture(session) {
  if (session.processor) {'''
new_stop = '''function stopLiveCapture(session) {
  if (session.nativeAudio) {
    session.nativeAudio = false;
    stopNativeLiveAudio();
  }
  if (session.processor) {'''
if old_stop in s: s = s.replace(old_stop, new_stop, 1)
needle = '''async function configureLiveMicrophone(session) {
  const AudioContextClass = window.AudioContext || window.webkitAudioContext;
  if (!AudioContextClass) throw new Error('This browser does not support live audio.');
'''
replacement = '''async function configureLiveMicrophone(session) {
  const AudioContextClass = window.AudioContext || window.webkitAudioContext;
  if (!AudioContextClass) throw new Error('This browser does not support live audio playback.');
  session.audioContext = new AudioContextClass({ latencyHint: 'interactive' });
  try { await session.audioContext.resume(); } catch (error) {
    throw new Error('Android could not activate audio playback: ' + (error.message || error));
  }
  if (session.audioContext.state !== 'running') throw new Error('Android did not activate audio playback.');
  if (hasNativeLiveAudio()) {
    session.nativeAudio = true;
    await startNativeLiveAudio(encoded => {
      if (!session.active || !session.connected || !session.contextReady || session.socket?.readyState !== WebSocket.OPEN) return;
      try {
        session.socket.send(JSON.stringify({ realtimeInput: { audio: { mimeType: 'audio/pcm;rate=16000', data: encoded } } }));
      } catch (error) { console.warn('Could not send native microphone audio to Gemini Live:', error); }
    }, message => {
      console.error('Native microphone capture failed:', message);
      setLiveStatus(session, 'Microphone stopped', message);
    });
    return;
  }
'''
if needle not in s:
    raise SystemExit('Could not find configureLiveMicrophone opening block.')
s = s.replace(needle, replacement, 1)
old_ctx = '''  session.audioContext = new AudioContextClass({ latencyHint: 'interactive' });
  try { await session.audioContext.resume(); } catch (error) {
    throw new Error('Android could not activate the audio engine: ' + (error.message || error));
  }
  if (session.audioContext.state !== 'running') throw new Error('Android did not start the audio engine. Close other apps using the microphone and try again.');
'''
if old_ctx in s: s = s.replace(old_ctx, '', 1)
s = s.replace("  if (!navigator.mediaDevices?.getUserMedia || typeof WebSocket === 'undefined') {\n    showToast('Live mode requires a browser with microphone and WebSocket support.', 'error');",
              "  if ((!hasNativeLiveAudio() && !navigator.mediaDevices?.getUserMedia) || typeof WebSocket === 'undefined') {\n    showToast('Live mode requires microphone capture and WebSocket support.', 'error');", 1)
s = s.replace('    micSource: null, processor: null, silenceGain: null, playingNodes: new Set(), nextPlaybackTime: 0,',
              '    micSource: null, processor: null, silenceGain: null, nativeAudio: false, playingNodes: new Set(), nextPlaybackTime: 0,', 1)
app.write_text(s)

s = css.read_text()
old_sidebar = '.sidebar{width:286px;min-width:286px;background:#090a0e;border-right:1px solid #171a21;display:flex;flex-direction:column;padding:18px 14px 12px;'
new_sidebar = '.sidebar{width:286px;min-width:286px;background:#090a0e;border-right:1px solid #171a21;display:flex;flex-direction:column;padding:18px 14px max(88px,calc(12px + var(--android-safe-bottom,0px)));'
if old_sidebar in s: s = s.replace(old_sidebar, new_sidebar, 1)
else: raise SystemExit('Could not locate desktop sidebar padding.')
old_mobile = 'position:fixed;left:0;top:0;bottom:0;width:min(320px,85vw)'
new_mobile = 'position:fixed;left:0;top:0;bottom:var(--android-safe-bottom,0px);width:min(320px,85vw)'
if old_mobile in s: s = s.replace(old_mobile, new_mobile, 1)
elif new_mobile not in s: raise SystemExit('Could not locate mobile sidebar position.')

# Cap the recent-chat viewport at six rows; older conversations stay available by scrolling.
old_recent = '.recent-chats{overflow:auto;flex:1;display:flex;flex-direction:column;gap:3px;min-height:0}'
new_recent = '.recent-chats{overflow:auto;flex:0 1 auto;max-height:252px;display:flex;flex-direction:column;gap:3px;min-height:0}'
if old_recent in s: s = s.replace(old_recent, new_recent, 1)
elif new_recent not in s: raise SystemExit('Could not locate recent chats sidebar rule.')

old_bottom = '.sidebar-bottom{position:relative;padding-top:10px}'
new_bottom = '.sidebar-bottom{position:relative;padding-top:10px;flex-shrink:0}'
if old_bottom in s: s = s.replace(old_bottom, new_bottom, 1)
elif new_bottom not in s: raise SystemExit('Could not locate sidebar account footer rule.')

old_collapsed = '.sidebar.collapsed{transform:translateX(-105%);width:min(320px,85vw);min-width:0;padding:18px 14px 12px}'
new_collapsed = '.sidebar.collapsed{transform:translateX(-105%);width:min(320px,85vw);min-width:0;padding:18px 14px max(88px,calc(12px + var(--android-safe-bottom,0px)))}'
if old_collapsed in s: s = s.replace(old_collapsed, new_collapsed, 1)
elif new_collapsed not in s: raise SystemExit('Could not locate collapsed mobile sidebar padding.')

css.write_text(s)
