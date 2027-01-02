// The iPhone's slow-motion camera for lib/camera/slowmo_camera.dart: 1080p at 240 pictures a second from the 1x lens, set up
// for measuring rather than for looks: a short exposure (the ball stays round), no stabilization (it bends the picture), the
// focus held while filming. Clips are .mov with the moment filming began inside, as the iPhone's own, so Swing Lab on the Mac
// files them by that.
//
// Channels: "swinglab/camera" (open, close, start, stop, cut, loudest), "swinglab/camera/events" (level, ended, interrupted,
// resumed) and the view "swinglab/camera/preview".
import AVFoundation
import CoreMotion
import Flutter
import UIKit

final class SlowMoCamera: NSObject, FlutterStreamHandler, AVCaptureFileOutputRecordingDelegate {
  /// Longest exposure: a ball at 50 m/s smears 5 cm in it, and 20 cm in the 1/240 s the iPhone would take in poor light.
  static let longest = CMTime(value: 1, timescale: 1000)

  let session = AVCaptureSession()
  private let movie = AVCaptureMovieFileOutput()
  private let queue = DispatchQueue(label: "swinglab.camera")  // everything that touches the session
  private let motion = CMMotionManager()
  private weak var preview: PreviewView?
  private var device: AVCaptureDevice?
  private var turns: AnyObject?  // AVCaptureDevice.RotationCoordinator (iOS 17)
  private var ready = false
  private var held = false  // the player pointed at something to focus on: it stays there
  private var fps = 0.0
  private var events: FlutterEventSink?
  private var watching: [NSObjectProtocol] = []

  // the recording under way (main thread)
  private var onStart: FlutterResult?
  private var onStop: FlutterResult?
  private var began: Date?

  static func register(with registrar: FlutterPluginRegistrar) {
    let camera = SlowMoCamera()
    let channel = FlutterMethodChannel(name: "swinglab/camera", binaryMessenger: registrar.messenger())
    channel.setMethodCallHandler { call, result in camera.handle(call, result) }
    FlutterEventChannel(name: "swinglab/camera/events", binaryMessenger: registrar.messenger()).setStreamHandler(camera)
    registrar.register(PreviewFactory(camera), withId: "swinglab/camera/preview")
  }

  private func handle(_ call: FlutterMethodCall, _ result: @escaping FlutterResult) {
    let a = call.arguments as? [String: Any] ?? [:]
    switch call.method {
    case "open": open(result)
    case "close": close(result)
    case "start": start(a["path"] as? String ?? "", result)
    case "stop": stop(result)
    case "cut":
      cut(
        a["from"] as? String ?? "", a["to"] as? String ?? "", a["start"] as? Double ?? 0, a["end"] as? Double ?? 0,
        Date(timeIntervalSince1970: (a["began_ms"] as? Double ?? 0) / 1000), result)
    case "loudest":
      loudest(a["path"] as? String ?? "", a["start"] as? Double ?? 0, a["end"] as? Double ?? 0, result)
    default: result(FlutterMethodNotImplemented)
    }
  }

  private static func problem(_ code: String, _ words: String) -> FlutterError {
    FlutterError(code: code, message: words, details: nil)
  }

  private func main(_ work: @escaping () -> Void) { DispatchQueue.main.async(execute: work) }

  // MARK: events

  func onListen(withArguments arguments: Any?, eventSink sink: @escaping FlutterEventSink) -> FlutterError? {
    events = sink
    return nil
  }

  func onCancel(withArguments arguments: Any?) -> FlutterError? {
    events = nil
    return nil
  }

  private func tell(_ kind: String, _ more: [String: Any] = [:]) {
    main { self.events?(more.merging(["kind": kind]) { a, _ in a }) }
  }

  // MARK: open and close

  private func open(_ result: @escaping FlutterResult) {
    AVCaptureDevice.requestAccess(for: .video) { yes in
      guard yes else {
        return self.main {
          result(Self.problem("refused", "Swing Lab may not use the camera. Allow it in the iPhone's Settings › Apps › Swing Lab."))
        }
      }
      // without the microphone the clips are silent, and the hit can't be heard in them
      AVCaptureDevice.requestAccess(for: .audio) { sound in
        self.queue.async {
          do {
            if !self.ready { try self.build(sound) }
            if !self.session.isRunning { self.session.startRunning() }
            let fps = self.fps
            self.main {
              self.watch()
              UIApplication.shared.isIdleTimerDisabled = true
              result(["fps": fps, "sound": sound])
            }
          } catch {
            self.main { result(Self.problem("camera", error.localizedDescription)) }
          }
        }
      }
    }
  }

  private struct Failed: LocalizedError {
    let errorDescription: String?
    init(_ words: String) { errorDescription = words }
  }

  /// The fastest 1080p the 1x lens has, up to 240 a second; plain 8-bit color before HDR.
  private static func best(_ d: AVCaptureDevice) -> (AVCaptureDevice.Format, Double)? {
    var out: (AVCaptureDevice.Format, Double)?
    for f in d.formats {
      let size = CMVideoFormatDescriptionGetDimensions(f.formatDescription)
      guard size.width == 1920, size.height == 1080 else { continue }
      let most = min(240, f.videoSupportedFrameRateRanges.map { $0.maxFrameRate }.max() ?? 0)
      let plain = CMFormatDescriptionGetMediaSubType(f.formatDescription) == kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange
      if most > (out?.1 ?? 0) || (most == out?.1 && plain) { out = (f, most) }
    }
    return out
  }

  private func build(_ sound: Bool) throws {
    guard let d = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back) else {
      throw Failed("This phone has no camera Swing Lab can use.")
    }
    guard let (format, most) = Self.best(d), most >= 119 else {
      throw Failed("This phone's camera has no slow motion at 1080p.")
    }
    session.beginConfiguration()
    var done = false
    defer {
      if !done {  // the next try starts clean
        session.inputs.forEach { session.removeInput($0) }
        session.outputs.forEach { session.removeOutput($0) }
      }
      session.commitConfiguration()
    }
    session.sessionPreset = .inputPriority  // the format below decides, not a preset
    let eye = try AVCaptureDeviceInput(device: d)
    guard session.canAddInput(eye), session.canAddOutput(movie) else {
      throw Failed("The camera is in use by another app.")
    }
    session.addInput(eye)
    if sound, let mic = AVCaptureDevice.default(for: .audio), let ear = try? AVCaptureDeviceInput(device: mic),
      session.canAddInput(ear)
    {
      session.addInput(ear)
    }
    session.addOutput(movie)
    movie.movieFragmentInterval = .invalid  // one plain file: the clips are short
    movie.minFreeDiskSpaceLimit = 500_000_000

    try d.lockForConfiguration()
    d.activeFormat = format
    let each = CMTime(value: 1, timescale: CMTimeScale(most.rounded()))
    d.activeVideoMinFrameDuration = each
    d.activeVideoMaxFrameDuration = each
    d.activeMaxExposureDuration = CMTimeMaximum(Self.longest, format.minExposureDuration)  // after the format, which resets it
    if d.isFocusModeSupported(.continuousAutoFocus) { d.focusMode = .continuousAutoFocus }
    if d.isExposureModeSupported(.continuousAutoExposure) { d.exposureMode = .continuousAutoExposure }
    d.unlockForConfiguration()

    if let c = movie.connection(with: .video) {
      if c.isVideoStabilizationSupported { c.preferredVideoStabilizationMode = .off }
      if movie.availableVideoCodecTypes.contains(.hevc) {
        movie.setOutputSettings([AVVideoCodecKey: AVVideoCodecType.hevc], for: c)
      }
    }
    device = d
    fps = most
    held = false
    done = true
    ready = true
  }

  private func close(_ result: @escaping FlutterResult) {
    motion.stopDeviceMotionUpdates()
    watching.forEach { NotificationCenter.default.removeObserver($0) }
    watching = []
    turns = nil
    UIApplication.shared.isIdleTimerDisabled = false
    queue.async {
      if self.movie.isRecording { self.movie.stopRecording() }
      if self.session.isRunning { self.session.stopRunning() }
      // the next time the phone may stand elsewhere: what the player pointed at counts no more
      if self.held, let d = self.device, (try? d.lockForConfiguration()) != nil {
        let middle = CGPoint(x: 0.5, y: 0.5)
        if d.isFocusPointOfInterestSupported { d.focusPointOfInterest = middle }
        if d.isFocusModeSupported(.continuousAutoFocus) { d.focusMode = .continuousAutoFocus }
        if d.isExposurePointOfInterestSupported {
          d.exposurePointOfInterest = middle
          d.exposureMode = .continuousAutoExposure
        }
        d.unlockForConfiguration()
        self.held = false
      }
      self.main { result(nil) }
    }
  }

  // MARK: how it stands

  /// Ten times a second: how far the phone is from level, whether it is too dark, and which way up the picture goes.
  private func watch() {
    if watching.isEmpty {
      let n = NotificationCenter.default
      watching = [
        n.addObserver(forName: .AVCaptureSessionWasInterrupted, object: session, queue: .main) { [weak self] _ in
          self?.tell("interrupted")
        },
        n.addObserver(forName: .AVCaptureSessionInterruptionEnded, object: session, queue: .main) { [weak self] _ in
          self?.tell("resumed")
        },
        n.addObserver(forName: .AVCaptureSessionRuntimeError, object: session, queue: .main) { [weak self] _ in
          guard let self = self else { return }
          self.tell("interrupted")
          self.queue.async {
            if !self.session.isRunning { self.session.startRunning() }
            if self.session.isRunning { self.tell("resumed") }
          }
        },
      ]
    }
    guard motion.isDeviceMotionAvailable, !motion.isDeviceMotionActive else { return }
    motion.deviceMotionUpdateInterval = 0.1
    motion.startDeviceMotionUpdates(to: .main) { [weak self] m, _ in
      guard let self = self, let d = self.device else { return }
      self.turnPreview()
      var out: [String: Any] = [:]
      // at the longest exposure and still a whole stop too dark
      out["dark"] = d.exposureTargetOffset < -1
      if let g = m?.gravity, g.x * g.x + g.y * g.y > 0.25 {  // lying flat, it has no level
        let a = atan2(g.x, -g.y) * 180 / .pi
        out["roll"] = a - (a / 90).rounded() * 90
      }
      self.tell("level", out)
    }
  }

  func show(on view: PreviewView) {
    preview = view
    turns = nil
    view.picture.session = session
    view.picture.videoGravity = .resizeAspect  // all of it: what isn't on the screen isn't in the clip
    view.onTap = { [weak self] p in self?.focus(on: p) }
  }

  private func turnPreview() {
    guard let view = preview, let d = device, let c = view.picture.connection else { return }
    if #available(iOS 17.0, *) {
      let t: AVCaptureDevice.RotationCoordinator
      if let have = turns as? AVCaptureDevice.RotationCoordinator {
        t = have
      } else {
        t = AVCaptureDevice.RotationCoordinator(device: d, previewLayer: view.picture)
        turns = t
      }
      let a = t.videoRotationAngleForHorizonLevelPreview
      if c.videoRotationAngle != a, c.isVideoRotationAngleSupported(a) { c.videoRotationAngle = a }
    } else if c.isVideoOrientationSupported {
      let o = Self.orientation(view)
      if c.videoOrientation != o { c.videoOrientation = o }
    }
  }

  private static func orientation(_ view: UIView?) -> AVCaptureVideoOrientation {
    switch view?.window?.windowScene?.interfaceOrientation {
    case .landscapeLeft: return .landscapeLeft
    case .portrait: return .portrait
    default: return .landscapeRight
    }
  }

  /// Focuses there, and stays there until the camera is opened again.
  private func focus(on p: CGPoint) {
    queue.async {
      guard let d = self.device, !self.movie.isRecording, (try? d.lockForConfiguration()) != nil else { return }
      if d.isFocusPointOfInterestSupported, d.isFocusModeSupported(.autoFocus) {
        d.focusPointOfInterest = p
        d.focusMode = .autoFocus  // once, then it holds
        self.held = true
      }
      if d.isExposurePointOfInterestSupported {
        d.exposurePointOfInterest = p
        d.exposureMode = .continuousAutoExposure
      }
      d.unlockForConfiguration()
    }
  }

  // MARK: filming

  private func start(_ path: String, _ result: @escaping FlutterResult) {
    guard onStart == nil, onStop == nil else { return result(Self.problem("busy", "The camera is filming already.")) }
    // read on the main thread; which way up the clip goes is the phone's, not the screen's (iOS 17)
    let angle: CGFloat?
    if #available(iOS 17.0, *) {
      angle = (turns as? AVCaptureDevice.RotationCoordinator)?.videoRotationAngleForHorizonLevelCapture
    } else {
      angle = nil
    }
    let old = Self.orientation(preview)
    onStart = result
    began = nil
    queue.async {
      guard self.ready, self.session.isRunning, !self.movie.isRecording, let c = self.movie.connection(with: .video) else {
        return self.main {
          self.onStart?(Self.problem("camera", "The camera isn't running."))
          self.onStart = nil
        }
      }
      if #available(iOS 17.0, *) {
        if let a = angle, c.isVideoRotationAngleSupported(a) { c.videoRotationAngle = a }
      } else if c.isVideoOrientationSupported {
        c.videoOrientation = old
      }
      if let d = self.device, !self.held, d.isFocusModeSupported(.locked), (try? d.lockForConfiguration()) != nil {
        d.focusMode = .locked
        d.unlockForConfiguration()
      }
      self.movie.metadata = Self.card(Date())
      self.movie.startRecording(to: URL(fileURLWithPath: path), recordingDelegate: self)
    }
  }

  private func stop(_ result: @escaping FlutterResult) {
    guard onStop == nil else { return result(Self.problem("busy", "The camera is stopping already.")) }
    onStop = result
    queue.async {
      if self.movie.isRecording { return self.movie.stopRecording() }
      self.main {  // it ended by itself just before
        self.onStop?(Self.problem("camera", "Nothing was being filmed."))
        self.onStop = nil
      }
    }
  }

  private func started(_ at: Date) {
    main {
      self.began = at
      self.onStart?(at.timeIntervalSince1970 * 1000)
      self.onStart = nil
    }
  }

  /// iOS 18.2 says exactly when the first picture was taken, on the session's own clock.
  @available(iOS 18.2, *)
  func fileOutput(
    _ output: AVCaptureFileOutput, didStartRecordingTo fileURL: URL, startPTS: CMTime, from connections: [AVCaptureConnection]
  ) {
    let clock = session.synchronizationClock ?? CMClockGetHostTimeClock()
    let ago = CMTimeGetSeconds(CMTimeSubtract(CMClockGetTime(clock), startPTS))
    started(Date(timeIntervalSinceNow: ago.isFinite && ago > -1 && ago < 5 ? -ago : 0))
  }

  /// Before that: when it says so, a few hundredths of a second late.
  func fileOutput(_ output: AVCaptureFileOutput, didStartRecordingTo fileURL: URL, from connections: [AVCaptureConnection]) {
    started(Date())
  }

  func fileOutput(
    _ output: AVCaptureFileOutput, didFinishRecordingTo outputFileURL: URL, from connections: [AVCaptureConnection],
    error: Error?
  ) {
    queue.async {
      if let d = self.device, !self.held, d.isFocusModeSupported(.continuousAutoFocus), (try? d.lockForConfiguration()) != nil {
        d.focusMode = .continuousAutoFocus
        d.unlockForConfiguration()
      }
    }
    // an error can still leave a whole file (a full disk, a phone call)
    let whole = error == nil || ((error as NSError?)?.userInfo[AVErrorRecordingSuccessfullyFinishedKey] as? Bool ?? false)
    let seconds = CMTimeGetSeconds(AVURLAsset(url: outputFileURL).duration)
    main {
      let words = error?.localizedDescription ?? "The camera stopped."
      if let r = self.onStart {  // it never got going
        r(Self.problem("camera", words))
        self.onStart = nil
      }
      let good = whole && seconds.isFinite && seconds > 0
      if let r = self.onStop {
        r(good ? seconds : Self.problem("camera", words))
        self.onStop = nil
      } else {
        self.tell("ended", good ? ["why": words, "seconds": seconds] : ["why": words])
      }
      self.began = nil
    }
  }

  // MARK: clips

  /// What the iPhone's own clips say about themselves, without a place.
  private static func card(_ began: Date) -> [AVMetadataItem] {
    let f = DateFormatter()
    f.locale = Locale(identifier: "en_US_POSIX")
    f.dateFormat = "yyyy-MM-dd'T'HH:mm:ssZ"
    return [
      (AVMetadataIdentifier.quickTimeMetadataCreationDate, f.string(from: began)),
      (AVMetadataIdentifier.quickTimeMetadataMake, "Apple"),
      (AVMetadataIdentifier.quickTimeMetadataModel, UIDevice.current.model),
      (AVMetadataIdentifier.quickTimeMetadataSoftware, "Swing Lab"),
    ].map { id, words in
      let item = AVMutableMetadataItem()
      item.identifier = id
      item.dataType = kCMMetadataBaseDataType_UTF8 as String
      item.value = words as NSString
      return item
    }
  }

  /// start to end (s) of a recording into a clip of its own, the pictures as they are (not compressed again).
  private func cut(
    _ from: String, _ to: String, _ start: Double, _ end: Double, _ began: Date, _ result: @escaping FlutterResult
  ) {
    let asset = AVURLAsset(url: URL(fileURLWithPath: from))
    guard let job = AVAssetExportSession(asset: asset, presetName: AVAssetExportPresetPassthrough) else {
      return result(Self.problem("cut", "The video can't be cut."))
    }
    job.outputURL = URL(fileURLWithPath: to)
    job.outputFileType = .mov
    job.timeRange = CMTimeRange(
      start: CMTime(seconds: start, preferredTimescale: 24000), end: CMTime(seconds: end, preferredTimescale: 24000))
    job.metadata = Self.card(began)
    job.exportAsynchronously {
      if job.status == .completed {  // too large for an iCloud backup: 25 MB a swing
        var file = URL(fileURLWithPath: to)
        var keep = URLResourceValues()
        keep.isExcludedFromBackup = true
        try? file.setResourceValues(keep)
      }
      let ok = job.status == .completed, words = job.error?.localizedDescription ?? "The video can't be cut."
      self.main { result(ok ? nil : Self.problem("cut", words)) }
    }
  }

  /// The sharpest sound between start and end (s): {at (s in the recording), over (how many times louder than the rest)}, or nil.
  private func loudest(_ path: String, _ start: Double, _ end: Double, _ result: @escaping FlutterResult) {
    DispatchQueue.global(qos: .userInitiated).async {
      let found = try? Self.listen(path, start, end)
      self.main { result(found ?? nil) }
    }
  }

  private static func listen(_ path: String, _ start: Double, _ end: Double) throws -> [String: Double]? {
    let asset = AVURLAsset(url: URL(fileURLWithPath: path))
    guard let track = asset.tracks(withMediaType: .audio).first else { return nil }
    let rate = 48000.0
    let reader = try AVAssetReader(asset: asset)
    let out = AVAssetReaderTrackOutput(
      track: track,
      outputSettings: [
        AVFormatIDKey: kAudioFormatLinearPCM, AVSampleRateKey: rate, AVNumberOfChannelsKey: 1, AVLinearPCMBitDepthKey: 16,
        AVLinearPCMIsFloatKey: false, AVLinearPCMIsBigEndianKey: false, AVLinearPCMIsNonInterleaved: false,
      ])
    guard reader.canAdd(out) else { return nil }
    reader.add(out)
    reader.timeRange = CMTimeRange(
      start: CMTime(seconds: start, preferredTimescale: 48000), end: CMTime(seconds: end, preferredTimescale: 48000))
    guard reader.startReading() else { return nil }
    var ear = Ear(rate: rate)
    while let b = out.copyNextSampleBuffer() {
      guard let block = CMSampleBufferGetDataBuffer(b) else { continue }
      var bytes = [Int16](repeating: 0, count: CMBlockBufferGetDataLength(block) / 2)
      let size = bytes.count * 2
      guard size > 0, CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: size, destination: &bytes) == noErr else {
        continue
      }
      ear.hear(bytes, at: CMTimeGetSeconds(CMSampleBufferGetPresentationTimeStamp(b)))
    }
    return ear.peak(from: start, to: end).map { ["at": $0.at, "over": $0.over] }
  }
}

/// Finds a hit in sound: the loudest 2 ms, against the middle loudness.
struct Ear {
  let rate: Double
  private var loud: [(at: Double, level: Double)] = []

  init(rate: Double) { self.rate = rate }

  mutating func hear(_ samples: [Int16], at t: Double) {
    let step = max(1, Int(rate * 0.002))
    var i = 0
    while i < samples.count {
      let j = min(samples.count, i + step)
      var top = 0
      for k in i..<j { top = max(top, abs(Int(samples[k]))) }
      loud.append((t + Double(i) / rate, Double(top)))
      i = j
    }
  }

  func peak(from: Double, to: Double) -> (at: Double, over: Double)? {
    let w = loud.filter { $0.at >= from && $0.at <= to }
    guard w.count >= 20, let top = w.max(by: { $0.level < $1.level }), top.level > 0 else { return nil }
    let middle = max(1, w.map { $0.level }.sorted()[w.count / 2])
    // where it begins: the first of the 20 ms before the loudest that is half as loud
    let first = w.first { $0.at >= top.at - 0.02 && $0.level >= top.level / 2 } ?? top
    return (first.at, top.level / middle)
  }
}

/// What the camera sees.
final class PreviewView: UIView {
  var onTap: ((CGPoint) -> Void)?
  override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }
  var picture: AVCaptureVideoPreviewLayer { layer as! AVCaptureVideoPreviewLayer }

  override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
    super.touchesEnded(touches, with: event)
    if let p = touches.first?.location(in: self) { onTap?(picture.captureDevicePointConverted(fromLayerPoint: p)) }
  }
}

private final class PreviewFactory: NSObject, FlutterPlatformViewFactory {
  private let camera: SlowMoCamera
  init(_ camera: SlowMoCamera) { self.camera = camera }

  func create(withFrame frame: CGRect, viewIdentifier viewId: Int64, arguments args: Any?) -> FlutterPlatformView {
    let v = PreviewView(frame: frame)
    v.backgroundColor = .black
    camera.show(on: v)
    return Preview(v)
  }
}

private final class Preview: NSObject, FlutterPlatformView {
  private let shown: PreviewView
  init(_ v: PreviewView) { shown = v }
  func view() -> UIView { shown }
}
