import Cocoa
import CoreImage
import ScreenCaptureKit

// SCStream callbacks replace one retained surface. Encoding never queues frames.
final class Live: NSObject, SCStreamOutput, SCStreamDelegate {
  let lock = NSLock()
  let context = CIContext()
  var stream: SCStream?
  var window: Window?
  private var latest: CVPixelBuffer?
  private var encoded: Data?
  private var busy = false
  private var seq = 0, dirty = 0
  private var overwritten = 0, consumed = 0
  private var newest: UInt64 = 0
  func stats() -> Obj {
    lock.withLock {
      [
        "frames": seq, "overwritten_unread": overwritten, "slots": latest == nil ? 0 : 1,
        "age_ms": newest == 0 ? -1 : elapsed(newest), "cached": encoded != nil,
        "window": window?.id ?? 0, "window_rect": window.map { box($0.rect) } ?? [],
        "cpu_seconds": Double(clock()) / Double(CLOCKS_PER_SEC),
      ]
    }
  }
  private var failure: String?
  private var readout: Obj?
  private var identities = [Identity]()
  func expected(_ req: Obj) -> Identity? {
    lock.withLock {
      if let i = req["control"] as? Int {
        return identities.indices.contains(i) ? identities[i] : nil
      }
      guard let r = window?.rect, let x = req["x"] as? Int, let y = req["y"] as? Int else {
        return nil
      }
      let p = CGPoint(
        x: r.minX + CGFloat(x) * r.width / 1000, y: r.minY + CGFloat(y) * r.height / 1000)
      return identities.first { $0.bounds.contains(p) }
    }
  }
  private var generation = 0

  func stream(_ stream: SCStream, didStopWithError error: Error) {
    lock.withLock {
      guard self.stream === stream else { return }
      failure = error.localizedDescription
      latest = nil
    }
  }
  func stream(
    _ stream: SCStream, didOutputSampleBuffer sample: CMSampleBuffer, of type: SCStreamOutputType
  ) {
    guard type == .screen, sample.isValid,
      let info =
        (CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false)
        as? [[SCStreamFrameInfo: Any]])?.first,
      let status = info[.status] as? Int
    else { return }
    if status == SCFrameStatus.idle.rawValue { return }
    guard status == SCFrameStatus.complete.rawValue, let buffer = sample.imageBuffer else {
      lock.withLock { if self.stream === stream { latest = nil } }
      return
    }
    let regions = (info[.dirtyRects] as? [Any])?.count ?? -1
    lock.withLock {
      guard self.stream === stream else { return }
      if regions == 0 && latest != nil { return }
      if latest != nil && consumed != seq { overwritten += 1 }
      newest = now()
      latest = buffer
      encoded = nil
      if !busy {
        busy = true
        DispatchQueue.global(qos: .utility).async { self.compress() }
      }
      seq += 1
      dirty = regions
    }
  }
  func start(source:Window? = nil) async throws {
    let w = try source ?? Window()
    if let old = window, old.id == w.id, old.pid == w.pid, old.rect == w.rect,
      lock.withLock({ stream != nil && failure == nil }) { return }
    if let stream { try await stream.stopCapture() }
    lock.withLock {
      stream = nil
      window = nil
      encoded = nil
      newest = 0
      latest = nil
      failure = nil
    }
    let list = try await SCShareableContent.excludingDesktopWindows(true, onScreenWindowsOnly: true)
    guard let target = list.windows.first(where: { $0.windowID == w.id }) else {
      throw Failure("stream_target_missing")
    }
    let filter = SCContentFilter(desktopIndependentWindow: target)
    let cfg = SCStreamConfiguration()
    cfg.width = Int(w.rect.width * CGFloat(filter.pointPixelScale))
    cfg.height = Int(w.rect.height * CGFloat(filter.pointPixelScale))
    cfg.showsCursor = false
    cfg.ignoreShadowsSingleWindow = true
    cfg.minimumFrameInterval = CMTime(value: 1, timescale: 30)
    cfg.queueDepth = 3
    let s = SCStream(filter: filter, configuration: cfg, delegate: self)
    try s.addStreamOutput(self, type: .screen, sampleHandlerQueue: DispatchQueue(label: "screen"))
    lock.withLock { stream = s; window = w }
    do { try await s.startCapture() } catch {
      lock.withLock { stream = nil; window = nil; latest = nil }
      throw error
    }
  }
  func begin() throws -> Frame {
    guard let window else { throw Failure("no_stream") }
    try window.check()
    let id = lock.withLock {
      generation += 1
      readout = nil
      identities = []
      return generation
    }
    DispatchQueue.global(qos: .userInitiated).async {
      let result: Obj
      var saved = [Identity]()
      do { result = try controls { saved.append($0) } } catch {
        result = ["error": (error as? Failure)?.reason ?? error.localizedDescription]
      }
      self.lock.withLock {
        if id == self.generation {
          self.readout = result
          self.identities = saved
        }
      }
    }
    return Frame(window: window)
  }
  func map() -> Obj { lock.withLock { readout ?? ["error": "map_pending"] } }
  func snapshot() throws -> (Obj, Data) {
    guard let window else { throw Failure("no_stream") }
    try window.check()
    let (buffer, count, regions, err, cached) = lock.withLock {
      consumed = seq
      return (latest, seq, dirty, failure, encoded)
    }
    guard let buffer else { throw Failure(err ?? "no_complete_frame") }
    let data = try cached ?? encode(buffer)
    return (
      [
        "sequence": count, "dirty_rects": regions, "cached": cached != nil,
        "image_pixels": [CVPixelBufferGetWidth(buffer), CVPixelBufferGetHeight(buffer)],
      ], data
    )
  }
  private func compress() {
    while true {
      let (buf, n) = lock.withLock { (latest, seq) }
      let data = buf.flatMap { try? encode($0) }
      if lock.withLock({ () -> Bool in
        if seq != n || latest !== buf { return false }
        encoded = data
        busy = false
        return true
      }) {
        return
      }
    }
  }
  private func encode(_ buffer: CVPixelBuffer) throws -> Data {
    let img = CIImage(cvPixelBuffer: buffer)
    guard
      let data = context.jpegRepresentation(
        of: img, colorSpace: CGColorSpaceCreateDeviceRGB(),
        options: [kCGImageDestinationLossyCompressionQuality as CIImageRepresentationOption: 0.85])
    else { throw Failure("jpeg_failed") }
    return data
  }
}
