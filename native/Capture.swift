import Cocoa
import ScreenCaptureKit

struct Window {
  let id: UInt32, pid: Int32, rect: CGRect
  init() throws {
    guard
      let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], 0)
        as? [Obj],
      let first = windows.first(where: {
        ($0["kCGWindowLayer"] as? Int) == 0 && ($0["kCGWindowAlpha"] as? Double ?? 0) > 0
      }), let pid0 = first["kCGWindowOwnerPID"] as? Int32
    else { throw Failure("no_window") }
    var w = first
    let same = windows.filter {
      ($0["kCGWindowOwnerPID"] as? Int32) == pid0 && ($0["kCGWindowLayer"] as? Int) == 0
    }
    if same.count > 1,
      let focused = try? attr(AXUIElementCreateApplication(pid0), "AXFocusedWindow"),
      let target = try? describe(focused as! AXUIElement).2,
      let match = same.first(where: { row in
        guard let b = row["kCGWindowBounds"] as? NSDictionary,
          let rect = CGRect(dictionaryRepresentation: b)
        else { return false }
        return rect.equalTo(target)
      })
    {
      w = match
    }
    guard let win = w["kCGWindowNumber"] as? UInt32, let owner = w["kCGWindowOwnerPID"] as? Int32,
      let bounds = w["kCGWindowBounds"] as? NSDictionary,
      let r = CGRect(dictionaryRepresentation: bounds)
    else { throw Failure("no_window") }
    id = win
    pid = owner
    rect = r
  }
  func check() throws {
    let current = try Window()
    guard current.id == id, current.pid == pid else { throw Failure("window_changed") }
    guard current.rect == rect else { throw Failure("window_moved") }
  }
}
func box(_ r: CGRect) -> [CGFloat] { [r.minX, r.minY, r.width, r.height] }
struct Frame {
  let window: Window
  let token = UUID().uuidString
  let created = now()
}
func capture() async throws -> (Frame, Obj, Data) {
  guard CGPreflightScreenCaptureAccess() else { throw Failure("screen_permission") }
  let w = try Window()
  let content = try await SCShareableContent.excludingDesktopWindows(
    true, onScreenWindowsOnly: true)
  guard let target = content.windows.first(where: { $0.windowID == w.id }),
    let display = content.displays.max(by: {
      $0.frame.intersection(w.rect).area < $1.frame.intersection(w.rect).area
    }),
    let mode = CGDisplayCopyDisplayMode(display.displayID)
  else { throw Failure("capture_target_missing") }
  let filter = SCContentFilter(desktopIndependentWindow: target)
  let scale = CGFloat(filter.pointPixelScale)
  let cfg = SCStreamConfiguration()
  cfg.width = Int((w.rect.width * scale).rounded())
  cfg.height = Int((w.rect.height * scale).rounded())
  cfg.showsCursor = false
  cfg.ignoreShadowsSingleWindow = true
  let img = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: cfg)
  try w.check()
  guard
    let jpeg = NSBitmapImageRep(cgImage: img).representation(
      using: .jpeg, properties: [.compressionFactor: 0.85])
  else { throw Failure("jpeg_failed") }
  let frame = Frame(window: w)
  let meta: Obj = [
    "frame": frame.token, "window": w.id, "pid": w.pid, "window_points": box(w.rect),
    "display_points": box(display.frame), "display_pixels": [mode.pixelWidth, mode.pixelHeight],
    "display_id": display.displayID, "scale": scale, "image_pixels": [img.width, img.height],
    "app": target.owningApplication?.bundleIdentifier ?? "",
  ]
  return (frame, meta, jpeg)
}
extension CGRect { var area: CGFloat { width * height } }
