from pathlib import Path

root = Path("project")
main = root / "app/src/main/java/ai/vesper/app/MainActivity.kt"
s = main.read_text()

# Use a cache-backed FileProvider URI rather than an IS_PENDING MediaStore image.
# This avoids unfinished public MediaStore rows and grants the camera app explicit URI access.
if "import android.content.ClipData" not in s:
    s = s.replace("import android.content.ContentValues\n", "import android.content.ContentValues\nimport android.content.ClipData\n", 1)
if "import androidx.core.content.FileProvider" not in s:
    s = s.replace("import androidx.core.content.ContextCompat\n", "import androidx.core.content.ContextCompat\nimport androidx.core.content.FileProvider\n", 1)

if "private var pendingCameraUri: Uri? = null" not in s:
    anchor = "    private var fileCallback: ValueCallback<Array<Uri>>? = null\n"
    if anchor not in s:
        raise SystemExit("Cannot find WebView file callback property.")
    s = s.replace(anchor, anchor + "    private var pendingCameraUri: Uri? = null\n    private var pendingCameraFile: File? = null\n", 1)
elif "private var pendingCameraFile: File? = null" not in s:
    s = s.replace("    private var pendingCameraUri: Uri? = null\n", "    private var pendingCameraUri: Uri? = null\n    private var pendingCameraFile: File? = null\n", 1)

start = s.find("    private val cameraCaptureLauncher = ")
end = s.find("    private val filePicker = ", start if start >= 0 else 0)
if end < 0:
    raise SystemExit("Cannot find the file-picker launcher anchor.")
if start < 0:
    start = end
camera_section = r"""    private val cameraCaptureLauncher = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        val uri = pendingCameraUri
        val photoFile = pendingCameraFile
        pendingCameraUri = null
        pendingCameraFile = null
        val callback = fileCallback
        fileCallback = null

        // Some camera apps return RESULT_CANCELED despite writing their requested output.
        // A non-empty output file is the reliable success test.
        if (uri != null && photoFile != null && photoFile.isFile && photoFile.length() > 0L) {
            callback?.onReceiveValue(arrayOf(uri))
        } else {
            try { photoFile?.delete() } catch (_: Exception) { }
            callback?.onReceiveValue(null)
        }
    }

    private fun createCameraOutputUri(): Uri {
        val directory = File(cacheDir, "camera-captures")
        if (!directory.exists() && !directory.mkdirs()) {
            throw IllegalStateException("Android could not create a temporary photo folder.")
        }
        val photoFile = File.createTempFile("vesper-camera-", ".jpg", directory)
        return try {
            val uri = FileProvider.getUriForFile(this, "${packageName}.camera-provider", photoFile)
            pendingCameraFile = photoFile
            uri
        } catch (error: Exception) {
            photoFile.delete()
            throw error
        }
    }

"""
s = s[:start] + camera_section + s[end:]

chooser_start = s.find("            override fun onShowFileChooser(")
chooser_end = s.find("            override fun onPermissionRequest(", chooser_start if chooser_start >= 0 else 0)
if chooser_start < 0 or chooser_end < 0:
    raise SystemExit("Cannot find WebView file chooser override.")

chooser = r"""            override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>, params: FileChooserParams): Boolean {
                fileCallback?.onReceiveValue(null)
                fileCallback = callback

                val acceptsImages = params.acceptTypes.any { type ->
                    type.trim().lowercase().let { it.startsWith("image/") || it == "*/*" }
                }
                if (params.isCaptureEnabled && acceptsImages) {
                    return try {
                        val output = createCameraOutputUri()
                        pendingCameraUri = output
                        val captureIntent = Intent(MediaStore.ACTION_IMAGE_CAPTURE).apply {
                            putExtra(MediaStore.EXTRA_OUTPUT, output)
                            clipData = ClipData.newUri(contentResolver, "VesperAI photo", output)
                            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
                        }
                        cameraCaptureLauncher.launch(captureIntent)
                        true
                    } catch (_: Exception) {
                        pendingCameraFile?.let { try { it.delete() } catch (_: Exception) { } }
                        pendingCameraFile = null
                        pendingCameraUri = null
                        fileCallback = null
                        callback.onReceiveValue(null)
                        false
                    }
                }

                // Generic photo and file uploads continue using Android's document picker.
                val intent = params.createIntent()
                if (params.mode == FileChooserParams.MODE_OPEN_MULTIPLE) {
                    intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
                }
                return try {
                    filePicker.launch(intent)
                    true
                } catch (_: Exception) {
                    fileCallback = null
                    callback.onReceiveValue(null)
                    false
                }
            }

"""
s = s[:chooser_start] + chooser + s[chooser_end:]

s = s.replace(
    "    override fun onDestroy() {\n        stopNativeAudioCapture()\n        fileCallback?.onReceiveValue(null)\n",
    "    override fun onDestroy() {\n        stopNativeAudioCapture()\n        try { pendingCameraFile?.delete() } catch (_: Exception) { }\n        pendingCameraFile = null\n        pendingCameraUri = null\n        fileCallback?.onReceiveValue(null)\n",
    1
)
main.write_text(s)

manifest = root / "app/src/main/AndroidManifest.xml"
m = manifest.read_text()
provider = """        <provider
            android:name="androidx.core.content.FileProvider"
            android:authorities="${applicationId}.camera-provider"
            android:exported="false"
            android:grantUriPermissions="true">
            <meta-data
                android:name="android.support.FILE_PROVIDER_PATHS"
                android:resource="@xml/camera_file_paths" />
        </provider>
"""
if "androidx.core.content.FileProvider" not in m:
    if "</application>" not in m:
        raise SystemExit("Cannot find application closing tag in AndroidManifest.xml.")
    m = m.replace("</application>", provider + "    </application>", 1)
manifest.write_text(m)

xml_dir = root / "app/src/main/res/xml"
xml_dir.mkdir(parents=True, exist_ok=True)
(xml_dir / "camera_file_paths.xml").write_text("""<?xml version="1.0" encoding="utf-8"?>
<paths xmlns:android="http://schemas.android.com/apk/res/android">
    <cache-path name="camera_captures" path="camera-captures/" />
</paths>
""")

if "FileProvider.getUriForFile" not in s or "ClipData.newUri" not in s:
    raise SystemExit("Camera FileProvider hardening did not apply correctly.")
if "androidx.core.content.FileProvider" not in m:
    raise SystemExit("Camera FileProvider manifest entry is missing.")
