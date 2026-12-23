from pathlib import Path
import sys
root = Path(sys.argv[1])
main = root / "app/src/main/java/ai/vesper/app/MainActivity.kt"
app = root / "app/src/main/assets/vesper/src/app.js"
s = main.read_text()
old = """        WindowCompat.setDecorFitsSystemWindows(window, false)
        window.statusBarColor = Color.TRANSPARENT
        window.navigationBarColor = Color.TRANSPARENT
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) window.isNavigationBarContrastEnforced = false
"""
new = """        // Keep Android system bars outside the WebView viewport.
        WindowCompat.setDecorFitsSystemWindows(window, true)
        window.statusBarColor = Color.rgb(8, 9, 13)
        window.navigationBarColor = Color.rgb(8, 9, 13)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) window.isNavigationBarContrastEnforced = true
"""
if old in s: s = s.replace(old, new, 1)
old_insets = """        ViewCompat.setOnApplyWindowInsetsListener(webView) { view, insets ->
            val safeInsets = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            val imeInsets = insets.getInsets(WindowInsetsCompat.Type.ime())
            view.setPadding(safeInsets.left, safeInsets.top, safeInsets.right, maxOf(safeInsets.bottom, imeInsets.bottom))
            insets
        }
        ViewCompat.requestApplyInsets(webView)
"""
if old_insets in s:
    s = s.replace(old_insets, "        // System-bar insets are handled by the Android decor view, not WebView padding.\n        webView.setPadding(0, 0, 0, 0)\n", 1)
if "setDecorFitsSystemWindows(window, true)" not in s or "webView.setPadding(0, 0, 0, 0)" not in s:
    raise SystemExit("Could not apply tablet system-bar viewport fix.")
main.write_text(s)
s = app.read_text()
start = s.find("async function configureLiveMicrophone(session) {")
end = s.find("\nasync function stopLiveCamera(session)", start)
if start < 0 or end < 0: raise SystemExit("Could not locate configureLiveMicrophone().")
new_fn = r'''async function configureLiveMicrophone(session) {
  const AudioContextClass = window.AudioContext || window.webkitAudioContext;
  if (!AudioContextClass) throw new Error('This browser does not support live audio.');
  if (!navigator.mediaDevices?.getUserMedia) throw new Error('Microphone access is unavailable in this WebView. Update Android System WebView and allow microphone access for VesperAI.');
  session.audioContext = new AudioContextClass({ latencyHint: 'interactive' });
  try { await session.audioContext.resume(); } catch (error) {
    throw new Error('Android could not activate the audio engine: ' + (error.message || error));
  }
  if (session.audioContext.state !== 'running') throw new Error('Android did not start the audio engine. Close other apps using the microphone and try again.');
  let captureError = null;
  const captureOptions = [
    { audio: true, video: false },
    { audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false }, video: false }
  ];
  for (const constraints of captureOptions) {
    try {
      session.mediaStream = await navigator.mediaDevices.getUserMedia(constraints);
      const tracks = session.mediaStream.getAudioTracks();
      if (!tracks.length || tracks.every(track => track.readyState !== 'live')) throw new Error('Android returned no active microphone track.');
      tracks.forEach(track => { track.enabled = true; });
      if (!session.active || state.liveSession !== session) { stopLiveCapture(session); return; }
      session.micSource = session.audioContext.createMediaStreamSource(session.mediaStream);
      break;
    } catch (error) {
      captureError = error;
      stopLiveCapture(session);
      if (error?.name === 'NotAllowedError' || error?.name === 'SecurityError') {
        throw new Error('Microphone permission was denied. Allow VesperAI microphone access in Android Settings, then try Live mode again.');
      }
    }
  }
  if (!session.micSource) {
    const detail = captureError?.message || 'Android could not initialize its microphone input.';
    throw new Error('Could not start the microphone audio source. Close other apps using the microphone, check Android microphone privacy access, and try again. (' + detail + ')');
  }
  if (!session.active || state.liveSession !== session) { stopLiveCapture(session); return; }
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
}'''
s = s[:start] + new_fn + s[end:]
app.write_text(s)
