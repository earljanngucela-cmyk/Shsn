# VesperAI Android build

This repository is prepared to build the native Android version of VesperAI.

## Upload the project

Upload the file `VesperAI-Android-Project.zip` to this repository's root (same level as this README).

The GitHub Actions workflow at `.github/workflows/build-apk.yml` will then run automatically. When it succeeds:

1. Open the **Actions** tab.
2. Open **Build VesperAI native Android APK**.
3. Open the successful run.
4. Download the **VesperAI-Android-debug-APK** artifact.

The artifact contains `app-debug.apk`.

This is a native Kotlin/Jetpack Compose Android project. It does not use WebView. See the project's README and FEATURE_PARITY.md inside the ZIP for scope and known unported web features.

No Supabase database or SQL changes are part of this build.
