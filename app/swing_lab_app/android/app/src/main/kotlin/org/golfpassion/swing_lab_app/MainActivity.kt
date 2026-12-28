package org.golfpassion.swing_lab_app

import android.Manifest
import android.content.pm.PackageManager
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

// Swing Lab's pages (from the Mac, in the app's web view) ask for the camera and microphone to film
// swings; on Android the app itself must hold those permissions first ("swinglab/permissions").
class MainActivity : FlutterActivity() {
    private var pending: MethodChannel.Result? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "swinglab/permissions").setMethodCallHandler { call, result ->
            if (call.method != "cameraAndMic") return@setMethodCallHandler result.notImplemented()
            val need = arrayOf(Manifest.permission.CAMERA, Manifest.permission.RECORD_AUDIO)
                .filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
            if (need.isEmpty()) return@setMethodCallHandler result.success(true)
            pending?.success(false)
            pending = result
            requestPermissions(need.toTypedArray(), 4242)
        }
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == 4242) {
            pending?.success(grantResults.all { it == PackageManager.PERMISSION_GRANTED })
            pending = null
        }
    }
}
