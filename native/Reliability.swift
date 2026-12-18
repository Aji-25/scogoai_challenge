import Cocoa

struct Identity {
  let element: AXUIElement
  let role: String
  let label: String
  let bounds: CGRect
}

// Check front-to-back window order as well as the accessibility hit test.
// Transparent or non-interactive overlays can still obscure the click point.
func unobstructed(_ w: Window, _ point: CGPoint) throws {
  guard
    let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], 0)
      as? [Obj]
  else { throw Failure("window_list_failed") }
  for row in windows {
    if row["kCGWindowNumber"] as? UInt32 == w.id {
      guard let b = row["kCGWindowBounds"] as? NSDictionary,
        CGRect(dictionaryRepresentation: b) == w.rect
      else { throw Failure("target_moved") }
      return
    }
    guard (row["kCGWindowAlpha"] as? Double ?? 0) > 0,
      let b = row["kCGWindowBounds"] as? NSDictionary, let r = CGRect(dictionaryRepresentation: b)
    else { continue }
    // macOS reports a screen-sized Dock tracking surface. The system-wide
    // AX hit test still rejects actual Dock controls at the pointer.
    if row["kCGWindowLayer"] as? Int32 == CGWindowLevelForKey(.dockWindow),
       let pid=row["kCGWindowOwnerPID"] as? Int32,
       NSRunningApplication(processIdentifier:pid)?.bundleIdentifier=="com.apple.dock",
       r.contains(w.rect) {continue}
    if r.contains(point) { throw Failure("target_occluded") }
  }
  throw Failure("target_window_missing")
}

final class Pending {
  let turn: Int
  let window: Window
  let target: Identity?
  let priorFocus: AXUIElement?
  init(_ turn: Int, _ window: Window, _ target: Identity?) {
    self.turn = turn
    self.window = window
    self.target = target
    if let f = try? attr(AXUIElementCreateApplication(window.pid), "AXFocusedUIElement") {
      priorFocus = (f as! AXUIElement)
    } else {
      priorFocus = nil
    }
  }
  func observation() -> String {
    do {
      try window.check()
      if let focus = priorFocus,
        let current = try? attr(AXUIElementCreateApplication(window.pid), "AXFocusedUIElement"),
        !CFEqual(focus, current)
      {
        return "focus_changed"
      }
      guard let target else { return "uncertain" }
      let (role, label, bounds, _, enabled) = try describe(target.element)
      if bounds != target.bounds || role != target.role || label != target.label || !enabled {
        return "target_changed"
      }
      return "uncertain"
    } catch let error as Failure {
      return ["window_changed", "window_moved"].contains(error.reason) ? error.reason : "uncertain"
    } catch { return "uncertain" }
  }
}
