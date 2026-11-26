# Plan: PaddleOCR Optional Engine for Android

**Date:** 2026-11-26  
**Feature:** Add PaddleOCR as an optional OCR engine alongside ML Kit on Android, supporting Vietnamese + English.

## Context

Android currently uses **ML Kit Latin** (`MlKitOcr`) as the only OCR engine — hardcoded in `AppEngine.bundle()`. The comment in `SettingsPanel.kt` says "Phase 5/7 add more here." Windows already has a multi-engine pattern with `engines.py` (Windows OCR + RapidOCR/PaddleOCR).

**Goal:** Add PaddleOCR as a selectable alternative, following the same multi-engine pattern. Vietnamese is the key differentiator — ML Kit Latin struggles with Vietnamese diacritics, while PP-OCRv4 handles it well.

## Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Update source | Keep GitHub Releases | Already works well (plan 2026-11-24) |
| PaddleOCR role | Optional engine, not replacement | Safe migration; users can test both |
| Languages | Vietnamese + English | PP-OCRv4_mobile_rec supports both |
| Model delivery | Bundle in assets (det + rec) | Simpler than on-demand download; ~25 MB total |
| SDK integration | Git submodule of `ppocr-sdk` | Official source, easy updates, no Maven issues |

## Architecture

```
android/
├── ppocr-sdk/               ← [submodule] PaddleOCR Android SDK (read-only)
├── app/
│   ├── build.gradle.kts     ← add implementation(project(":ppocr-sdk"))
│   └── src/main/
│       ├── kotlin/dev/screentrans/
│       │   ├── engine/
│       │   │   ├── AppEngine.kt      ← modify: engine selection, PaddleOcr factory
│       │   │   ├── MlKitOcr.kt        ← rename from inline class in AppEngine.kt
│       │   │   └── PaddleOcr.kt       ← NEW: wrapper around ppocr-sdk
│       │   └── ui/
│       │       └── SettingsPanel.kt   ← modify: add OCR engine selector
│       └── assets/
│           ├── ocr_models/            ← NEW: PaddleOCR model files
│           │   ├── det/
│           │   │   └── inference.onnx
│           │   ├── rec/
│           │   │   ├── inference.onnx
│           │   │   ├── inference.yml
│           │   │   └── VERSION
│           │   └── model/             ← existing translation models (unchanged)
```

## Files to Change

| File | Action | Description |
|------|--------|-------------|
| `android/settings.gradle.kts` | Edit | Add `include(":ppocr-sdk")` |
| `android/app/build.gradle.kts` | Edit | Add dependency on `:ppocr-sdk` |
| `android/app/src/main/kotlin/dev/screentrans/engine/PaddleOcr.kt` | **New** | PaddleOCR wrapper implementing `recognize(Bitmap): List<Line>` |
| `android/app/src/main/kotlin/dev/screentrans/engine/MlKitOcr.kt` | **New** | Extract ML Kit class from AppEngine.kt into its own file |
| `android/app/src/main/kotlin/dev/screentrans/engine/AppEngine.kt` | Edit | Add engine selection, factory, PaddleOcr model installer |
| `android/app/src/main/kotlin/dev/screentrans/ui/SettingsPanel.kt` | Edit | Add OCR engine selector UI (radio group) |
| `android/app/src/main/kotlin/dev/screentrans/ui/Prefs.kt` | Edit | Add `ocrEngine` property |

## Tasks

### Task 1: Extract MlKitOcr into its own file

**Goal:** Clean separation. Currently `MlKitOcr` is an inline class in `AppEngine.kt`. Move it to `MlKitOcr.kt`.

**Steps:**
1. Create `android/app/src/main/kotlin/dev/screentrans/engine/MlKitOcr.kt` with the existing `MlKitOcr` class
2. Remove the class from `AppEngine.kt` (keep imports)

**No tests to update** — `MlKitOcr` is only called internally via `AppEngine.bundle()`.

---

### Task 2: Add Prefs key for OCR engine selection

**Goal:** Store user's choice between "mlkit" and "paddleocr".

**File:** `android/app/src/main/kotlin/dev/screentrans/ui/Prefs.kt`

Add to the `Prefs` data class:
```kotlin
var ocrEngine: String by this.string("ocr_engine", "mlkit")
```

Default is `"mlkit"` (current behavior preserved).

---

### Task 3: Create PaddleOcr wrapper

**Goal:** Wrapper around ppocr-sdk that matches `MlKitOcr`'s interface (`recognize(bitmap: Bitmap): List<Line>`).

**File:** `android/app/src/main/kotlin/dev/screentrans/engine/PaddleOcr.kt` (new)

```kotlin
package dev.screentrans.engine

import android.content.Context
import android.graphics.Bitmap
import dev.screentrans.core.ModelInstall
import screentrans.text.Deskew
import screentrans.text.Line
import java.io.File

/** PaddleOCR wrapper: uses bundled PP-OCRv4 models for Vietnamese + English recognition. */
class PaddleOcr(private val context: Context) : AutoCloseable {
    // Lazy init from ppocr-sdk; models installed to filesDir/ocr_models/
    private val ocr by lazy {
        val modelDir = OcrModelInstaller.install(context)
        com.paddle.ocr.PaddleOCR.create(
            context = context,
            detModelPath = File(modelDir, "det/inference.onnx").absolutePath,
            recModelPath = File(modelDir, "rec/inference.onnx").absolutePath,
            recConfigPath = File(modelDir, "rec/inference.yml").absolutePath,
        )
    }

    fun recognize(bitmap: Bitmap): List<Line> {
        val result = ocr.recognize(bitmap)
        return result.mapNotNull { box ->
            val text = box.text ?: return@mapNotNull null
            val b = box.box
            if (b.size != 4) return@mapNotNull null
            val corners = b.map { it.x.toFloat() to it.y.toFloat() }
            val angle = Deskew.angleOf(corners)
            if (kotlin.math.abs(angle) >= Deskew.STRAIGHT_DEG) {
                val box2 = Deskew.fromCorners(corners, angle)
                Line(text, box2[0], box2[1], box2[2], box2[3], angle)
            } else {
                val left = b.minOf { it.x.toFloat() }
                val top = b.minOf { it.y.toFloat() }
                val width = b.maxOf { it.x.toFloat() } - left
                val height = b.maxOf { it.y.toFloat() } - top
                Line(text, left, top, width, height)
            }
        }
    }

    override fun close() {
        try { ocr.close() } catch (_: Exception) {}
    }
}
```

**Key details:**
- Uses `com.paddle.ocr.PaddleOCR.create()` from ppocr-sdk
- Models loaded from filesDir (installed by `OcrModelInstaller`)
- Reuses existing `Deskew` utilities for corner/angle processing (same pattern as `MlKitOcr`)
- Implements `AutoCloseable` like `MlKitOcr`

---

### Task 4: Create OcrModelInstaller

**Goal:** Copy PaddleOCR models from assets to filesDir, version-checked. Same pattern as existing `ModelInstaller`.

**File:** `android/app/src/main/kotlin/dev/screentrans/engine/PaddleOcr.kt` (companion object)

```kotlin
object OcrModelInstaller {
    fun install(context: Context): File {
        val bundled = context.assets.open("ocr_models/VERSION").bufferedReader().readText().trim()
        val dir = File(context.filesDir, "ocr_models")
        val versionFile = File(dir, "VERSION")
        val installed = if (versionFile.isFile) versionFile.readText().trim() else null
        if (!ModelInstall.needsCopy(installed, bundled)) return dir
        dir.deleteRecursively()
        dir.mkdirs()
        copyAssetsRecursive(context, "ocr_models", dir)
        versionFile.writeText(bundled)
        return dir
    }

    private fun copyAssetsRecursive(context: Context, assetPath: String, destDir: File) {
        val entries = context.assets.list(assetPath).orEmpty()
        for (name in entries) {
            val childAsset = "$assetPath/$name"
            val childDest = File(destDir, name)
            val inputStream = context.assets.open(childAsset)
            if (inputStream.available() > 0) {
                // It's a file (assets.list returns directories too; check by trying to read)
                val tmp = File(childDest.path + ".part")
                inputStream.use { it.copyTo(tmp.outputStream()) }
                check(tmp.renameTo(childDest)) { "cannot install $name" }
            } else {
                // It's a directory — recurse
                childDest.mkdirs()
                copyAssetsRecursive(context, childAsset, childDest)
            }
        }
    }
}
```

---

### Task 5: Modify AppEngine.bundle() for engine selection

**Goal:** Read `Prefs.ocrEngine`, create the appropriate OCR instance.

**File:** `android/app/src/main/kotlin/dev/screentrans/engine/AppEngine.kt`

Changes to `bundle()`:
```kotlin
val prefs = dev.screentrans.ui.Prefs(context)
val ocrName = prefs.ocrEngine
val ocr = when (ocrName) {
    "paddleocr" -> PaddleOcr(context)
    else -> MlKitOcr()  // default, mlkit
}
```

Update `close()` to handle both types:
```kotlin
close = { ocr.close(); mt.close() },
```

Also add a companion constant:
```kotlin
const val PADDLEOCR_MODEL_ID = "paddleocr-vietnamese"  // for model catalog if needed later
```

---

### Task 6: Add OCR engine selector to SettingsPanel

**Goal:** Radio buttons in the "Bộ OCR" section so users can switch between ML Kit and PaddleOCR.

**File:** `android/app/src/main/kotlin/dev/screentrans/ui/SettingsPanel.kt`

In the existing "Bộ OCR" section (line 65-66), add a radio group:
```kotlin
caption("Bộ OCR")
val ocrGroup = LinearLayout(context).apply {
    orientation = HORIZONTAL
    val mlKitBtn = segment("ML Kit", { onOcrEngine?.invoke("mlkit") })
    val paddleBtn = segment("PaddleOCR", { onOcrEngine?.invoke("paddleocr") })
    addView(mlKitBtn)
    addView(paddleBtn)
    // Style: highlight the active one
}
```

Add `onOcrEngine` parameter to `SettingsPanel` constructor and `render()` method to update selection state.

**Pass-through in SettingsScreens.kt:** Add `onOcrEngine` callback that saves to `prefs.ocrEngine` and notifies the host of a settings change.

---

### Task 7: Add PaddleOCR SDK as submodule + update build files

**Goal:** Integrate ppocr-sdk into the project.

**Steps:**
1. Add git submodule: `git submodule add https://github.com/PaddlePaddle/PaddleOCR.git external/paddle-ocr`
2. In `external/paddle-ocr`, extract the `ppocr-sdk` module (or copy just the SDK source)
3. Create `android/ppocr-sdk/` directory with the SDK's `build.gradle.kts` and Java source
4. Update `android/settings.gradle.kts`:
   ```kotlin
   include(":ppocr-sdk")
   project(":ppocr-sdk").projectDir = file("ppocr-sdk")
   ```
5. Update `android/app/build.gradle.kts`:
   ```kotlin
   implementation(project(":ppocr-sdk"))
   ```

**Note:** The ppocr-sdk depends on `onnxruntime-android`. Since the project already uses ORT 1.32.0 and ppocr-sdk expects 1.21.1, we may need to either:
- Use a transitive dependency exclusion in app/build.gradle.kts
- Or update ppocr-sdk's build.gradle to use ORT 1.32.0 (compatible — newer ORT is backward compatible)

---

### Task 8: Bundle PP-OCRv4 models in assets

**Goal:** Download and place the detection + recognition models in `android/app/src/main/assets/ocr_models/`.

**Models to download from HuggingFace:**
- **Detection (language-agnostic):** `PaddlePaddle/PP-OCRv4_mobile_det` → `inference.onnx`
- **Recognition (Vietnamese + English):** `PaddlePaddle/PP-OCRv4_mobile_rec` → `inference.onnx` + `inference.yml`

**Directory structure:**
```
android/app/src/main/assets/ocr_models/
├── VERSION          ← e.g. "v4-mobile-20261126"
├── det/
│   └── inference.onnx
└── rec/
    ├── inference.onnx
    └── inference.yml
```

**Steps:**
1. Download the model files from HuggingFace (links in search results above)
2. Place them in `android/app/src/main/assets/ocr_models/`
3. Create `VERSION` file with a date-based version string
4. Add `.onnx` and `inference.yml` to `.gitignore` (they're large binary files) — OR use LFS

**Size estimate:** ~25 MB total (det: ~9 MB, rec model: ~16 MB). This adds to the APK size but is acceptable for a translation app.

---

### Task 9: Update SettingsScreens.kt — pass engine change callback

**Goal:** Wire the OCR engine selector from SettingsPanel through to Prefs and trigger a settings change notification.

**File:** `android/app/src/main/kotlin/dev/screentrans/SettingsScreens.kt`

In `settingsPanel()`, add an `onOcrEngine` parameter:
```kotlin
onOcrEngine = { engine ->
    prefs.ocrEngine = engine
    host.changed(SettingsChange.OCR_ENGINE)  // or reuse SettingsChange.MODEL
},
```

---

## Risk & Mitigation

| Risk | Impact | Mitigation |
|------|--------|------------|
| PaddleOCR SDK API differs from docs | Task 3 fails | Check actual SDK source; adapt wrapper accordingly |
| ORT version mismatch (1.21.1 vs 1.32.0) | Build failure | Use exclude + app's ORT, or patch ppocr-sdk build.gradle |
| APK size increase (~25 MB) | User concern | Bundle in assets; can switch to on-demand download later |
| PaddleOCR slower on low-end devices | UX impact | Keep ML Kit as default; document that PaddleOCR is for accuracy |
| Vietnamese model not bundled (wrong rec model) | Poor VN OCR | Use `PP-OCRv4_mobile_rec` which supports multilingual including Vietnamese |

## Testing

1. **Build test:** `./gradlew :app:assembleDebug` — verify ppocr-sdk compiles and links
2. **ML Kit still works:** Default engine should behave exactly as before
3. **PaddleOCR recognition:** Test with Vietnamese text screenshots — compare accuracy vs ML Kit
4. **Engine switching:** Toggle between engines in settings; app should rebuild engine bundle
5. **Model install:** First launch copies models from assets to filesDir correctly
6. **Close/release:** Ensure native resources are freed when engine is closed

## Out of Scope

- Windows PaddleOCR improvements (already exists as RapidOCR)
- On-demand model download for PaddleOCR (bundled for v1)
- Model catalog integration (PaddleOCR models not in manifest)
- GPU/NNAPI acceleration for PaddleOCR
- Orientation detection / deskewing improvements specific to PaddleOCR
