from pathlib import Path
import sys

root = Path(sys.argv[1] if len(sys.argv) > 1 else "project")
app_path = root / "app/src/main/assets/vesper/src/app.js"
bridge_path = root / "app/src/main/assets/vesper/src/native-download.js"
main_path = root / "app/src/main/java/ai/vesper/app/MainActivity.kt"

# Keep the existing Live-mode bridge and microphone implementation untouched.
app = app_path.read_text(encoding="utf-8")
old_import = "import { downloadBlob, hasNativeLiveAudio, startNativeLiveAudio, stopNativeLiveAudio } from './native-download.js';"
new_import = "import { downloadBlob, hasNativeLiveAudio, startNativeLiveAudio, stopNativeLiveAudio, hasNativeTextToSpeech, speakNativeText, stopNativeTextToSpeech, hasNativeShare, shareNativeUrl } from './native-download.js';"
if old_import in app:
    app = app.replace(old_import, new_import, 1)
elif new_import not in app:
    raise SystemExit("Could not locate the native-download import in app.js.")

# Always build share links against the browser version of VesperAI, not the local WebView asset URL.
app = app.replace("const url = new URL(window.location.href);\n  url.searchParams.set('vesper-share', token);",
                  "const url = new URL('https://beamish-torte-c2c7c9.netlify.app/');\n  url.searchParams.set('vesper-share', token);", 1)

share_start = app.find("async function shareAssistantMessage(message) {")
share_end = app.find("\nasync function decodeSharedMessageToken(token) {", share_start)
if share_start < 0 or share_end < 0:
    raise SystemExit("Could not locate the assistant message share handler.")
share_function = r'''async function shareAssistantMessage(message) {
  const content = stripGeneratedFileMarkers(String(message?.content || '')).trim();
  if (!content) {
    showToast('There is no response text to share.', '');
    return;
  }

  try {
    const payload = { version: 1, type: 'vesper-assistant-message', content };
    const rawToken = 'r.' + bytesToBase64Url(new TextEncoder().encode(JSON.stringify(payload)));
    let url;
    if (rawToken.length <= 180000) {
      url = new URL('https://beamish-torte-c2c7c9.netlify.app/');
      url.searchParams.set('vesper-share', rawToken);
      url.hash = '';
      url = url.href;
    } else {
      // Compress larger messages before handing the URL to Android's native share intent.
      url = await createSharedMessageUrl({ content });
      const token = new URL(url).searchParams.get('vesper-share') || '';
      if (token.length > 180000) throw new Error('This response is too large to share safely as a link.');
    }

    if (hasNativeShare()) {
      // Android opens ACTION_SEND directly. The payload is only the share URL.
      await shareNativeUrl(url);
      return;
    }
    if (typeof navigator.share === 'function') {
      try {
        await navigator.share({ url });
        return;
      } catch (error) {
        if (error?.name === 'AbortError') return;
        console.warn('Native browser sharing failed; copying the share URL instead.', error);
      }
    }
    await copyTextToClipboard(url, 'Share link copied. You can send it to anyone.');
  } catch (error) {
    showToast(error?.message || 'Could not create a share link.', 'error');
  }
}'''
app = app[:share_start] + share_function + app[share_end:]

# The WebView's browser engine does not provide speechSynthesis on every Android build.
# Use Android TextToSpeech when the native bridge exists; keep normal browser TTS as fallback.
stop_start = app.find("function stopAssistantSpeech() {")
stop_end = app.find("\nfunction ensureAssistantAudioPlayer() {", stop_start)
if stop_start < 0 or stop_end < 0:
    raise SystemExit("Could not locate the audio stop handler.")
stop_function = r'''function stopAssistantSpeech() {
  speechPlaybackToken += 1;
  if (speechPlaybackTimer) clearInterval(speechPlaybackTimer);
  speechPlaybackTimer = null;
  stopNativeTextToSpeech();
  try { window.speechSynthesis?.cancel(); } catch {}
  speechPlayerElement?.remove();
  speechPlayerElement = null;
}'''
app = app[:stop_start] + stop_function + app[stop_end:]

audio_start = app.find("function playAssistantMessageAudio(message) {")
audio_end = app.find("\nfunction makeMessageActionButton(kind, message) {", audio_start)
if audio_start < 0 or audio_end < 0:
    raise SystemExit("Could not locate the assistant message audio handler.")
audio_function = r'''function playAssistantMessageAudio(message) {
  const useNativeSpeech = hasNativeTextToSpeech();
  if (!useNativeSpeech && (!('speechSynthesis' in window) || typeof SpeechSynthesisUtterance === 'undefined')) {
    showToast('Audio playback is not supported by this browser.', 'error');
    return;
  }
  const source = document.createElement('div');
  source.innerHTML = renderMarkdown(stripGeneratedFileMarkers(message?.content || ''));
  source.querySelectorAll('button,script,style').forEach(node => node.remove());
  const spokenText = String(source.innerText || source.textContent || '').replace(/\s+/g, ' ').trim();
  const chunks = splitSpeechText(spokenText);
  if (!chunks.length) { showToast('There is no readable text in this response.', 'error'); return; }

  stopAssistantSpeech();
  const token = speechPlaybackToken;
  const player = ensureAssistantAudioPlayer();
  const detail = player.querySelector('.assistant-audio-player-copy small');
  const fill = player.querySelector('.assistant-audio-progress span');
  let index = 0;
  let chunkStartedAt = 0;
  let expectedChunkDuration = 1000;

  const startProgress = () => {
    if (token !== speechPlaybackToken) return;
    chunkStartedAt = performance.now();
    if (speechPlaybackTimer) clearInterval(speechPlaybackTimer);
    speechPlaybackTimer = setInterval(() => {
      const fraction = Math.min(0.98, Math.max(0, (performance.now() - chunkStartedAt) / expectedChunkDuration));
      fill.style.width = Math.min(99, ((index + fraction) / chunks.length) * 100) + '%';
    }, 100);
  };
  const finishChunk = () => {
    if (token !== speechPlaybackToken) return;
    index += 1;
    if (speechPlaybackTimer) clearInterval(speechPlaybackTimer);
    speechPlaybackTimer = null;
    fill.style.width = Math.min(99, (index / chunks.length) * 100) + '%';
    speakNext();
  };
  const failPlayback = error => {
    if (token !== speechPlaybackToken || error?.name === 'AbortError') return;
    showToast('Audio playback stopped unexpectedly: ' + (error?.message || 'Android speech engine error.'), 'error');
    stopAssistantSpeech();
  };
  const speakNext = () => {
    if (token !== speechPlaybackToken || !speechPlayerElement) return;
    if (index >= chunks.length) {
      if (speechPlaybackTimer) clearInterval(speechPlaybackTimer);
      speechPlaybackTimer = null;
      fill.style.width = '100%';
      detail.textContent = 'Finished';
      player.classList.add('is-finished');
      setTimeout(() => { if (token === speechPlaybackToken) stopAssistantSpeech(); }, 1800);
      return;
    }
    const chunk = chunks[index];
    expectedChunkDuration = Math.max(1000, (chunk.split(/\s+/).length / 2.6) * 1000);
    detail.textContent = 'Playing · ' + (index + 1) + ' of ' + chunks.length;

    if (useNativeSpeech) {
      speakNativeText(chunk, startProgress).then(finishChunk).catch(failPlayback);
      return;
    }

    const utterance = new SpeechSynthesisUtterance(chunk);
    utterance.onstart = startProgress;
    utterance.onend = finishChunk;
    utterance.onerror = event => {
      if (token !== speechPlaybackToken || event.error === 'canceled' || event.error === 'interrupted') return;
      failPlayback(new Error(event.error || 'Browser speech synthesis failed.'));
    };
    window.speechSynthesis.speak(utterance);
  };
  speakNext();
}'''
app = app[:audio_start] + audio_function + app[audio_end:]
app_path.write_text(app, encoding="utf-8")

# Add Android-native TextToSpeech and Android share-sheet helpers without changing Live audio capture.
bridge = bridge_path.read_text(encoding="utf-8")
if "export function hasNativeTextToSpeech()" not in bridge:
    bridge += r'''

// Android TextToSpeech is separate from Live mode's AudioRecord microphone bridge.
const nativeTtsTasks = new Map();
if (typeof window !== 'undefined') {
  window.VesperNativeTts = window.VesperNativeTts || {};
  window.VesperNativeTts.onStart = utteranceId => {
    nativeTtsTasks.get(String(utteranceId || ''))?.onStart?.();
  };
  window.VesperNativeTts.onDone = utteranceId => {
    const task = nativeTtsTasks.get(String(utteranceId || ''));
    if (!task) return;
    nativeTtsTasks.delete(String(utteranceId || ''));
    clearTimeout(task.timer);
    task.resolve(true);
  };
  window.VesperNativeTts.onError = (utteranceId, message) => {
    const id = String(utteranceId || '');
    const task = nativeTtsTasks.get(id);
    if (!task) return;
    nativeTtsTasks.delete(id);
    clearTimeout(task.timer);
    task.reject(new Error(String(message || 'Android speech playback failed.')));
  };
}

export function hasNativeTextToSpeech() {
  return Boolean(getBridge());
}

export async function speakNativeText(text, onStart) {
  if (!getBridge()) throw new Error('Android TextToSpeech is unavailable in this WebView.');
  const utteranceId = crypto.randomUUID();
  const completion = new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      nativeTtsTasks.delete(utteranceId);
      reject(new Error('Android speech playback did not finish in time.'));
    }, 180000);
    nativeTtsTasks.set(utteranceId, { resolve, reject, timer, onStart: typeof onStart === 'function' ? onStart : null });
  });
  try {
    const result = await nativeRequest('ttsSpeak', { text: String(text || ''), utteranceId });
    if (result !== true) throw new Error(String(result || 'Android could not start speech playback.').replace(/^ERROR:/, ''));
  } catch (error) {
    const task = nativeTtsTasks.get(utteranceId);
    if (task) {
      nativeTtsTasks.delete(utteranceId);
      clearTimeout(task.timer);
      task.reject(error);
    }
  }
  return completion;
}

export function stopNativeTextToSpeech() {
  for (const [id, task] of nativeTtsTasks) {
    clearTimeout(task.timer);
    task.reject(new DOMException('Speech playback was stopped.', 'AbortError'));
    nativeTtsTasks.delete(id);
  }
  if (getBridge()) void nativeRequest('ttsStop').catch(() => {});
}

export function hasNativeShare() {
  return Boolean(getBridge());
}

export async function shareNativeUrl(url) {
  if (!getBridge()) throw new Error('Android sharing is unavailable in this WebView.');
  const result = await nativeRequest('shareUrl', { url: String(url || '') });
  if (result !== true) throw new Error(String(result || 'Android could not open the share sheet.').replace(/^ERROR:/, ''));
  return true;
}
'''
    bridge_path.write_text(bridge, encoding="utf-8")

# Patch the Android shell with a distinct TTS engine and ACTION_SEND bridge.
main = main_path.read_text(encoding="utf-8")
if "import android.speech.tts.TextToSpeech" not in main:
    main = main.replace("import android.media.audiofx.AutomaticGainControl\n", "import android.media.audiofx.AutomaticGainControl\nimport android.speech.tts.TextToSpeech\nimport android.speech.tts.UtteranceProgressListener\n", 1)
if "import java.util.Locale" not in main:
    main = main.replace("import java.util.UUID\n", "import java.util.UUID\nimport java.util.Locale\n", 1)

field_anchor = "    private var pendingNativeAudioReply: JavaScriptReplyProxy? = null\n"
fields = '''    private data class PendingNativeTtsCommand(
        val reply: JavaScriptReplyProxy,
        val requestId: String,
        val utteranceId: String,
        val text: String
    )
    private var nativeTextToSpeech: TextToSpeech? = null
    private var nativeTextToSpeechReady = false
    private val pendingNativeTtsCommands = mutableListOf<PendingNativeTtsCommand>()

'''
if "private var nativeTextToSpeech: TextToSpeech?" not in main:
    if main.count(field_anchor) != 1:
        raise SystemExit("Could not find the native audio fields insertion point in MainActivity.kt.")
    main = main.replace(field_anchor, fields + field_anchor, 1)

method_anchor = "    private fun handleNativeMessage(rawMessage: String, replyProxy: JavaScriptReplyProxy) {\n"
methods = r'''    private fun notifyNativeTtsEvent(event: String, utteranceId: String, message: String = "") {
        val quotedId = JSONObject.quote(utteranceId)
        val quotedMessage = JSONObject.quote(message)
        val arguments = if (event == "onError") "$quotedId,$quotedMessage" else quotedId
        runOnUiThread {
            if (!isFinishing && !isDestroyed) {
                webView.evaluateJavascript("window.VesperNativeTts&&window.VesperNativeTts.$event($arguments)", null)
            }
        }
    }

    private fun installNativeTtsListener(engine: TextToSpeech) {
        engine.setAudioAttributes(
            AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                .build()
        )
        engine.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(utteranceId: String?) {
                if (!utteranceId.isNullOrBlank()) notifyNativeTtsEvent("onStart", utteranceId)
            }
            override fun onDone(utteranceId: String?) {
                if (!utteranceId.isNullOrBlank()) notifyNativeTtsEvent("onDone", utteranceId)
            }
            override fun onError(utteranceId: String?) {
                if (!utteranceId.isNullOrBlank()) notifyNativeTtsEvent("onError", utteranceId, "Android TextToSpeech could not read this response.")
            }
            override fun onError(utteranceId: String?, errorCode: Int) {
                if (!utteranceId.isNullOrBlank()) notifyNativeTtsEvent("onError", utteranceId, "Android TextToSpeech failed (code $errorCode).")
            }
        })
    }

    private fun enqueueNativeTtsCommand(command: PendingNativeTtsCommand) {
        val engine = nativeTextToSpeech
        if (!nativeTextToSpeechReady || engine == null) {
            postNativeReply(command.reply, command.requestId, "ERROR:Android speech engine is not ready.")
            return
        }
        val status = engine.speak(command.text, TextToSpeech.QUEUE_FLUSH, null, command.utteranceId)
        if (status == TextToSpeech.SUCCESS) {
            postNativeReply(command.reply, command.requestId, true)
        } else {
            postNativeReply(command.reply, command.requestId, "ERROR:Android could not queue this speech response.")
        }
    }

    private fun speakNativeText(
        replyProxy: JavaScriptReplyProxy,
        requestId: String,
        text: String,
        utteranceId: String
    ) {
        if (text.isBlank() || utteranceId.isBlank()) {
            postNativeReply(replyProxy, requestId, "ERROR:There is no text to read aloud.")
            return
        }
        runOnUiThread {
            val command = PendingNativeTtsCommand(replyProxy, requestId, utteranceId, text)
            val readyEngine = nativeTextToSpeech
            if (nativeTextToSpeechReady && readyEngine != null) {
                enqueueNativeTtsCommand(command)
                return@runOnUiThread
            }
            pendingNativeTtsCommands.add(command)
            if (nativeTextToSpeech == null) {
                nativeTextToSpeech = TextToSpeech(applicationContext) { status ->
                    runOnUiThread {
                        val engine = nativeTextToSpeech
                        if (status != TextToSpeech.SUCCESS || engine == null) {
                            nativeTextToSpeechReady = false
                            val waiting = pendingNativeTtsCommands.toList()
                            pendingNativeTtsCommands.clear()
                            waiting.forEach { postNativeReply(it.reply, it.requestId, "ERROR:Android could not initialize TextToSpeech. Check the device's installed speech services.") }
                            return@runOnUiThread
                        }
                        val languageStatus = engine.setLanguage(Locale.getDefault())
                        if (languageStatus == TextToSpeech.LANG_MISSING_DATA || languageStatus == TextToSpeech.LANG_NOT_SUPPORTED) {
                            engine.setLanguage(Locale.US)
                        }
                        installNativeTtsListener(engine)
                        nativeTextToSpeechReady = true
                        val waiting = pendingNativeTtsCommands.toList()
                        pendingNativeTtsCommands.clear()
                        waiting.forEach { enqueueNativeTtsCommand(it) }
                    }
                }
            }
        }
    }

    private fun stopNativeTextToSpeech() {
        runOnUiThread {
            try { nativeTextToSpeech?.stop() } catch (_: Exception) { }
            val waiting = pendingNativeTtsCommands.toList()
            pendingNativeTtsCommands.clear()
            waiting.forEach { postNativeReply(it.reply, it.requestId, "ERROR:Speech playback was stopped.") }
        }
    }

    private fun shareNativeUrl(replyProxy: JavaScriptReplyProxy, requestId: String, rawUrl: String) {
        runOnUiThread {
            val result: Any = try {
                val uri = Uri.parse(rawUrl)
                if (uri.scheme != "https" || uri.host != "beamish-torte-c2c7c9.netlify.app") {
                    throw IllegalArgumentException("Only VesperAI web share links can be shared from this app.")
                }
                val sendIntent = Intent(Intent.ACTION_SEND).apply {
                    type = "text/plain"
                    putExtra(Intent.EXTRA_TEXT, uri.toString())
                }
                startActivity(Intent.createChooser(sendIntent, null))
                true
            } catch (error: Exception) {
                "ERROR:" + (error.message ?: "Android could not open the share sheet.")
            }
            postNativeReply(replyProxy, requestId, result)
        }
    }

'''
if "private fun speakNativeText(" not in main:
    if main.count(method_anchor) != 1:
        raise SystemExit("Could not find the native message dispatcher insertion point in MainActivity.kt.")
    main = main.replace(method_anchor, methods + method_anchor, 1)

routing_anchor = '''        when (request.optString("action")) {
            "audioStart" -> { beginNativeAudioCapture(replyProxy, requestId); return }
            "audioStop" -> { stopNativeAudioCapture(); postNativeReply(replyProxy, requestId, true); return }
            else -> { }
        }
'''
routing = '''        when (request.optString("action")) {
            "audioStart" -> { beginNativeAudioCapture(replyProxy, requestId); return }
            "audioStop" -> { stopNativeAudioCapture(); postNativeReply(replyProxy, requestId, true); return }
            "ttsSpeak" -> { speakNativeText(replyProxy, requestId, request.optString("text"), request.optString("utteranceId")); return }
            "ttsStop" -> { stopNativeTextToSpeech(); postNativeReply(replyProxy, requestId, true); return }
            "shareUrl" -> { shareNativeUrl(replyProxy, requestId, request.optString("url")); return }
            else -> { }
        }
'''
if routing_anchor in main:
    main = main.replace(routing_anchor, routing, 1)
elif '"ttsSpeak" -> { speakNativeText' not in main or '"shareUrl" -> { shareNativeUrl' not in main:
    raise SystemExit("Could not locate the native action routing block in MainActivity.kt.")

ondestroy_old = '''    override fun onDestroy() {
        stopNativeAudioCapture()
'''
ondestroy_new = '''    override fun onDestroy() {
        stopNativeAudioCapture()
        stopNativeTextToSpeech()
        try { nativeTextToSpeech?.shutdown() } catch (_: Exception) { }
        nativeTextToSpeech = null
        nativeTextToSpeechReady = false
'''
if ondestroy_old in main:
    main = main.replace(ondestroy_old, ondestroy_new, 1)
elif 'nativeTextToSpeech?.shutdown()' not in main:
    raise SystemExit("Could not add native TextToSpeech cleanup to onDestroy().")

main_path.write_text(main, encoding="utf-8")
print("Added Android-native message speech playback and URL-only native sharing; Live audio capture was left unchanged.")
