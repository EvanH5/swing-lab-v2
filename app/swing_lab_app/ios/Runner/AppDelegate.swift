import Flutter
import UIKit

@main
@objc class AppDelegate: FlutterAppDelegate, FlutterImplicitEngineDelegate {
  override func application(
    _ application: UIApplication,
    didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?
  ) -> Bool {
    return super.application(application, didFinishLaunchingWithOptions: launchOptions)
  }

  func didInitializeImplicitFlutterEngine(_ engineBridge: FlutterImplicitEngineBridge) {
    GeneratedPluginRegistrant.register(with: engineBridge.pluginRegistry)
    if let r = engineBridge.pluginRegistry.registrar(forPlugin: "SlowMoCamera") { SlowMoCamera.register(with: r) }
    if let r = engineBridge.pluginRegistry.registrar(forPlugin: "Screen") {
      // lib/camera/screen.dart: the screen stays on while a test is going
      FlutterMethodChannel(name: "swinglab/screen", binaryMessenger: r.messenger()).setMethodCallHandler { call, result in
        guard call.method == "keepOn" else { return result(FlutterMethodNotImplemented) }
        UIApplication.shared.isIdleTimerDisabled = call.arguments as? Bool ?? false
        result(nil)
      }
    }
  }
}
