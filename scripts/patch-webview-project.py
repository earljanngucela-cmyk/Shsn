from pathlib import Path
import sys

project = Path(sys.argv[1] if len(sys.argv) > 1 else "project").resolve()

def replace_once(relative_path, old, new, label):
    path = project / relative_path
    source = path.read_text(encoding="utf-8")
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one match, found {count} in {relative_path}")
    path.write_text(source.replace(old, new, 1), encoding="utf-8")

def replace_between(relative_path, start_marker, end_marker, replacement, label):
    path = project / relative_path
    source = path.read_text(encoding="utf-8")
    start = source.find(start_marker)
    if start < 0:
        raise SystemExit(f"{label}: start marker missing in {relative_path}")
    end = source.find(end_marker, start + len(start_marker))
    if end < 0:
        raise SystemExit(f"{label}: end marker missing in {relative_path}")
    path.write_text(source[:start] + replacement + source[end:], encoding="utf-8")

# Android native wrapper.
kotlin = "app/src/main/java/ai/vesper/app/MainActivity.kt"
replace_once(kotlin, """import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Bundle
""", """import android.app.Activity
import android.content.ContentValues
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.MediaStore
import android.util.Base64
import android.webkit.JavascriptInterface
""", "Kotlin imports")
replace_once(kotlin, """import androidx.core.content.ContextCompat
import androidx.webkit.WebViewAssetLoader
""", """import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.webkit.WebViewAssetLoader
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
""", "AndroidX imports")
replace_once(kotlin, "    private var pendingResources: Array<String> = emptyArray()\n", """    private var pendingResources: Array<String> = emptyArray()
    @Volatile private var trustedAppPageLoaded = false

    inner class AndroidDownloadBridge {
        @JavascriptInterface
        fun saveFile(base64Data: String, requestedName: String, requestedMimeType: String): String {
            return try {
                if (!trustedAppPageLoaded) throw SecurityException("Downloads are only available from the VesperAI app page.")
                if (base64Data.length > 42_000_000) throw IllegalArgumentException("This file is too large to save from the Android app.")
                val bytes = Base64.decode(base64Data, Base64.DEFAULT)
                if (bytes.isEmpty()) throw IllegalArgumentException("The file is empty.")
                if (bytes.size > 30 * 1024 * 1024) throw IllegalArgumentException("The file exceeds VesperAI's 30 MB download limit.")
                val safeName = requestedName.substringAfterLast('/').substringAfterLast('\\\\')
                    .replace(Regex("[^A-Za-z0-9._() -]"), "_").trim().take(120).ifBlank { "generated-file" }
                val safeMime = requestedMimeType.takeIf { it.matches(Regex("[A-Za-z0-9.+-]+/[A-Za-z0-9.+-]+")) } ?: "application/octet-stream"
                val savedUri = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    val values = ContentValues().apply {
                        put(MediaStore.Downloads.DISPLAY_NAME, safeName)
                        put(MediaStore.Downloads.MIME_TYPE, safeMime)
                        put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
                        put(MediaStore.Downloads.IS_PENDING, 1)
                    }
                    val uri = contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                        ?: throw IllegalStateException("Android could not create the download file.")
                    try {
                        contentResolver.openOutputStream(uri, "w")?.use { it.write(bytes) }
                            ?: throw IllegalStateException("Android could not open the download file.")
                        contentResolver.update(uri, ContentValues().apply { put(MediaStore.Downloads.IS_PENDING, 0) }, null, null)
                    } catch (error: Exception) {
                        contentResolver.delete(uri, null, null)
                        throw error
                    }
                    uri
                } else {
                    val directory = getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS) ?: filesDir
                    if (!directory.exists() && !directory.mkdirs()) throw IllegalStateException("Could not create the Downloads folder.")
                    val file = File(directory, safeName)
                    FileOutputStream(file).use { it.write(bytes) }
                    Uri.fromFile(file)
                }
                JSONObject().put("ok", true).put("uri", savedUri.toString()).put("filename", safeName).toString()
            } catch (error: Exception) {
                JSONObject().put("ok", false).put("error", error.message ?: "Android could not save this file.").toString()
            }
        }
    }
""", "native download bridge")
replace_once(kotlin, """        window.statusBarColor = android.graphics.Color.rgb(8, 9, 13)
        window.navigationBarColor = android.graphics.Color.rgb(8, 9, 13)
""", """        WindowCompat.setDecorFitsSystemWindows(window, false)
        window.statusBarColor = android.graphics.Color.TRANSPARENT
        window.navigationBarColor = android.graphics.Color.TRANSPARENT
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            window.isStatusBarContrastEnforced = false
            window.isNavigationBarContrastEnforced = false
        }
""", "edge-to-edge window setup")
replace_once(kotlin, """        webView = WebView(this)
        setContentView(webView)
        webView.settings.apply {
""", """        webView = WebView(this)
        webView.setBackgroundColor(android.graphics.Color.rgb(8, 9, 13))
        ViewCompat.setOnApplyWindowInsetsListener(webView) { view, insets ->
            val safeInsets = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            // Respect Android system bars and cutouts on target SDK 35 edge-to-edge devices.
            view.setPadding(safeInsets.left, safeInsets.top, safeInsets.right, safeInsets.bottom)
            insets
        }
        setContentView(webView)
        ViewCompat.requestApplyInsets(webView)
        webView.settings.apply {
""", "WebView system insets")
replace_once(kotlin, "        CookieManager.getInstance().setAcceptCookie(true)\n", "        webView.addJavascriptInterface(AndroidDownloadBridge(), \"VesperAndroid\")\n        CookieManager.getInstance().setAcceptCookie(true)\n", "native download bridge registration")
replace_once(kotlin, """        webView.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest) = assetLoader.shouldInterceptRequest(request.url)
""", """        webView.webViewClient = object : WebViewClient() {
            override fun onPageStarted(view: WebView, url: String, favicon: android.graphics.Bitmap?) {
                trustedAppPageLoaded = url.startsWith("https://appassets.androidplatform.net/")
                super.onPageStarted(view, url, favicon)
            }
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest) = assetLoader.shouldInterceptRequest(request.url)
""", "trusted local page tracking")
replace_once(kotlin, """            override fun onPermissionRequest(request: PermissionRequest) {
                runOnUiThread {
                    val needed = request.resources.filter { it == PermissionRequest.RESOURCE_AUDIO_CAPTURE || it == PermissionRequest.RESOURCE_VIDEO_CAPTURE }.toTypedArray()
""", """            override fun onPermissionRequest(request: PermissionRequest) {
                runOnUiThread {
                    if (request.origin.host != "appassets.androidplatform.net") { request.deny(); return@runOnUiThread }
                    val needed = request.resources.filter { it == PermissionRequest.RESOURCE_AUDIO_CAPTURE || it == PermissionRequest.RESOURCE_VIDEO_CAPTURE }.toTypedArray()
""", "local-origin permission gate")

# Live microphone: request capture and resume audio from the original tap.
app_path = "app/src/main/assets/vesper/src/app.js"
replace_once(app_path,
    "import { createDocumentArtifact, buildGeneratedFile, getGeneratedArtifact, triggerArtifactDownload, decodeLibraryPathToken, encodeLibraryPathToken, encodeMarkerFilename, updateGeneratedArtifact, saveGeneratedFileArtifact } from './document-generator.js';",
    "import { createDocumentArtifact, buildGeneratedFile, getGeneratedArtifact, triggerArtifactDownload, downloadBlobToDevice, decodeLibraryPathToken, encodeLibraryPathToken, encodeMarkerFilename, updateGeneratedArtifact, saveGeneratedFileArtifact } from './document-generator.js';",
    "artifact downloader import")
replace_once(app_path, """          const blob = await downloadPrivateFile(path);
          const url = URL.createObjectURL(blob);
          try {
            const anchor = document.createElement('a'); anchor.href = url; anchor.download = filename || 'generated-file'; anchor.style.display = 'none';
            document.body.append(anchor); anchor.click(); anchor.remove();
          } finally { setTimeout(() => URL.revokeObjectURL(url), 1500); }
""", """          const blob = await downloadPrivateFile(path);
          await downloadBlobToDevice(blob, filename || 'generated-file');
""", "generated-file card download")
replace_once(app_path, """          const blob = await downloadPrivateFile(path);
          const url = URL.createObjectURL(blob);
          try {
            const anchor = document.createElement('a'); anchor.href = url; anchor.download = filename; anchor.style.display = 'none';
            document.body.append(anchor); anchor.click(); anchor.remove();
          } finally { setTimeout(() => URL.revokeObjectURL(url), 1500); }
""", """          const blob = await downloadPrivateFile(path);
          await downloadBlobToDevice(blob, filename);
""", "inline Library download")
replace_between(app_path, "async function configureLiveMicrophone(session) {", "\nasync function stopLiveCamera(session) {", """async function configureLiveMicrophone(session) {
  const AudioContextClass = window.AudioContext || window.webkitAudioContext;
  if (!AudioContextClass) throw new Error('This browser does not support live audio.');
  try {
    // Start audio and microphone capture synchronously from the original tap.
    session.audioContext = new AudioContextClass();
    const resumeAudio = session.audioContext.resume().catch(error => error);
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }, video: false
      });
    } catch (firstError) {
      if (!['OverconstrainedError', 'NotReadableError', 'AbortError'].includes(firstError?.name)) throw firstError;
      console.warn('Retrying Live microphone with basic audio constraints:', firstError);
      stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
    }
    session.mediaStream = stream;
    if (!session.active || state.liveSession !== session) {
      for (const track of stream.getTracks()) track.stop();
      session.mediaStream = null;
      return;
    }
    const resumeError = await resumeAudio;
    if (resumeError && session.audioContext.state !== 'running') await session.audioContext.resume();
    if (!session.active || state.liveSession !== session) { stopLiveCapture(session); return; }
    session.micSource = session.audioContext.createMediaStreamSource(session.mediaStream);
    session.processor = session.audioContext.createScriptProcessor(4096, 1, 1);
    session.silenceGain = session.audioContext.createGain();
    session.silenceGain.gain.value = 0;
    session.processor.onaudioprocess = event => {
      if (!session.active || !session.connected || !session.contextReady || session.socket?.readyState !== WebSocket.OPEN) return;
      const input = event.inputBuffer.getChannelData(0);
      const mono16k = downsampleFloat32(input, session.audioContext.sampleRate, 16000);
      if (!mono16k.length) return;
      try { session.socket.send(JSON.stringify({ realtimeInput: { audio: { mimeType: 'audio/pcm;rate=16000', data: pcm16Base64(mono16k) } } })); }
      catch (error) { console.warn('Could not send microphone audio to Gemini Live:', error); }
    };
    session.micSource.connect(session.processor);
    session.processor.connect(session.silenceGain);
    session.silenceGain.connect(session.audioContext.destination);
  } catch (error) {
    stopLiveCapture(session);
    if (session.audioContext && session.audioContext.state !== 'closed') { try { await session.audioContext.close(); } catch {} }
    session.audioContext = null;
    const detail = error?.message || String(error || 'Unknown microphone error');
    const friendly = error?.name === 'NotAllowedError' || error?.name === 'SecurityError'
      ? 'Microphone permission was denied. Allow microphone access for VesperAI in Android app permissions, then try again.'
      : error?.name === 'NotFoundError' ? 'No microphone was found on this device.' : 'Could not start the microphone. ' + detail;
    throw new Error(friendly);
  }
}
""" + "\n", "Live microphone function")
replace_once(app_path, """  state.liveSession = session;
  await memoryLoadPromise;
  session.memoryInstruction = state.memory.enabled
""", """  state.liveSession = session;
  const microphoneSetup = configureLiveMicrophone(session).then(() => null, error => error);
  setLiveOverlayVisible(true);
  setLiveStatus(session, 'Requesting microphone access…', 'Allow microphone access to start talking.');
  syncSendButtonState();
  try {
    await memoryLoadPromise;
    session.memoryInstruction = state.memory.enabled
""", "start microphone immediately on tap")
replace_once(app_path, """  setLiveOverlayVisible(true);
  setLiveStatus(session, 'Connecting to Gemini 4 Live…', 'Preparing your microphone.');
  syncSendButtonState();
  try {
    if (!session.chatId) {
""", """    if (!session.chatId) {
""", "Live mode cleanup scope")
replace_once(app_path, """    setLiveStatus(session, 'Requesting microphone access…', 'Allow microphone access to start talking.');
    await configureLiveMicrophone(session);
    let lastError = null;
""", """    const microphoneError = await microphoneSetup;
    if (microphoneError) throw microphoneError;
    if (!session.active || state.liveSession !== session) return;
    let lastError = null;
""", "await microphone startup")

# Native save for locally generated blobs (works in WebView where blob: downloads are unsupported).
doc_path = "app/src/main/assets/vesper/src/document-generator.js"
replace_between(doc_path, "export async function triggerArtifactDownload(id) {", "\nexport function decodeLibraryPathToken(token) {", """async function blobToBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(reader.error || new Error('Could not prepare this file for download.'));
    reader.onload = () => {
      const result = String(reader.result || '');
      const comma = result.indexOf(',');
      if (comma < 0) reject(new Error('Could not encode this file for download.'));
      else resolve(result.slice(comma + 1));
    };
    reader.readAsDataURL(blob);
  });
}

export async function downloadBlobToDevice(blob, filename = 'generated-file') {
  if (!(blob instanceof Blob)) throw new Error('The requested download is not a valid file.');
  const safeName = String(filename || 'generated-file').replace(/[\\\\/\\\\\\\\]/g, '_').trim() || 'generated-file';
  const bridge = window.VesperAndroid;
  if (bridge && typeof bridge.saveFile === 'function') {
    const base64 = await blobToBase64(blob);
    let response;
    try { response = JSON.parse(bridge.saveFile(base64, safeName, blob.type || 'application/octet-stream')); }
    catch (error) { throw new Error(error?.message || 'Android could not save this file.'); }
    if (!response?.ok) throw new Error(response?.error || 'Android could not save this file.');
    return response;
  }
  const url = URL.createObjectURL(blob);
  try {
    const anchor = document.createElement('a'); anchor.href = url; anchor.download = safeName; anchor.style.display = 'none';
    document.body.append(anchor); anchor.click(); anchor.remove();
  } finally { setTimeout(() => URL.revokeObjectURL(url), 3000); }
  return { ok: true, native: false };
}

export async function triggerArtifactDownload(id) {
  const record = await getGeneratedArtifact(id);
  if (!record?.blob) throw new Error('That generated file is not available on this device.');
  return downloadBlobToDevice(record.blob, record.name || 'generated-file');
}
""" + "\n", "artifact download function")

# Viewport fallback for older WebView engines.
css_path = project / "app/src/main/assets/vesper/styles.css"
css = css_path.read_text(encoding="utf-8")
if "--vesper-viewport-height" not in css:
    css += """

/* Android/WebView viewport fallback; system-bar insets are applied by the native shell. */
:root { --vesper-viewport-height: 100vh; }
@supports (height: 100dvh) { :root { --vesper-viewport-height: 100dvh; } }
.auth-screen,
.app-shell { height: var(--vesper-viewport-height); min-height: 0; }
"""
    css_path.write_text(css, encoding="utf-8")

# Make this APK install as an update over the previous release.
gradle_path = project / "app/build.gradle.kts"
gradle = gradle_path.read_text(encoding="utf-8")
if "versionCode = 1" not in gradle or 'versionName = "1.0.0"' not in gradle:
    raise SystemExit("Expected original versionCode/versionName values were not found")
gradle_path.write_text(gradle.replace("versionCode = 1", "versionCode = 2", 1).replace('versionName = "1.0.0"', 'versionName = "1.0.1"', 1), encoding="utf-8")

readme_path = project / "README-WEBVIEW.md"
readme = readme_path.read_text(encoding="utf-8")
old_note = "- JavaScript, DOM storage, cookies, file picking, camera/microphone permission requests, downloads, and Android back navigation are enabled for the web app."
new_note = "- JavaScript, DOM storage, cookies, file picking, camera/microphone permission requests, native Downloads-folder saving for generated chat artifacts, direct URL downloads, and Android back navigation are enabled. The WebView respects Android system-bar insets. Live audio starts capture from the tap and retries with basic microphone constraints when a device rejects enhanced processing options."
if old_note in readme:
    readme_path.write_text(readme.replace(old_note, new_note, 1), encoding="utf-8")

print("Applied VesperAI microphone, Android screen-inset, and native chat-artifact download fixes.")
