import Cocoa

func mouse(_ point: CGPoint) throws -> [CGEvent] {
  try [CGEventType.leftMouseDown, .leftMouseUp].map { type in
    guard
      let event = CGEvent(
        mouseEventSource: nil, mouseType: type, mouseCursorPosition: point, mouseButton: .left)
    else { throw Failure("mouse_event_creation") }
    event.setIntegerValueField(.mouseEventClickState, value: 1)
    return event
  }
}
func keys(_ req: Obj) throws -> [CGEvent] {
  var flags = CGEventFlags()
  var code: UInt16 = 0
  var chars = [UInt16]()
  if req["cmd"] as? String == "type" {
    guard let text = req["text"] as? String, !text.isEmpty else { throw Failure("missing_text") }
    chars = Array(text.utf16)
  } else {
    guard let k = req["keyCode"] as? UInt16, k < 128, let mods = req["modifiers"] as? [String]
    else { throw Failure("invalid_shortcut") }
    code = k
    for m in mods {
      switch m {
      case "cmd": flags.insert(.maskCommand)
      case "shift": flags.insert(.maskShift)
      case "ctrl": flags.insert(.maskControl)
      case "alt": flags.insert(.maskAlternate)
      default: throw Failure("invalid_modifier")
      }
    }
  }
  var events = [CGEvent]()
  var i = 0
  repeat {
    var end = min(i + 20, chars.count)
    if end < chars.count && (0xD800...0xDBFF).contains(chars[end - 1]) { end -= 1 }
    let part = Array(chars[i..<end])
    for down in [true, false] {
      guard let ev = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: down) else {
        throw Failure("key_event_creation")
      }
      ev.flags = flags
      if !part.isEmpty {
        ev.keyboardSetUnicodeString(stringLength: part.count, unicodeString: part)
      }
      events.append(ev)
    }
    i = end
  } while i < chars.count
  return events
}
func execute(_ req: Obj, _ frame: Frame?, _ original: Identity?, _ pending: inout Pending?) -> Obj {
  let start = now()
  var result = Obj()
  do {
    guard let frame, req["frame"] as? String == frame.token else { throw Failure("frame_mismatch") }
    let w = frame.window
    let turn = req["turn_id"] as? Int
    var candidate: Pending?
    var checkPoint: CGPoint?
    if req["cmd"] as? String != "click" { try w.check() }
    let win = try focused(w)
    guard CGPreflightPostEventAccess() else { throw Failure("event_permission") }
    let events: [CGEvent]
    if req["cmd"] as? String == "click" {
      guard let x = req["x"] as? Int, let y = req["y"] as? Int, (0...1000).contains(x),
        (0...1000).contains(y)
      else { throw Failure("coordinate_range") }
      let r = w.rect
      let p = CGPoint(
        x: r.minX + min(r.width - 1, CGFloat(x) * r.width / 1000),
        y: r.minY + min(r.height - 1, CGFloat(y) * r.height / 1000))
      result["point"] = [p.x, p.y]
      try unobstructed(w, p)
      checkPoint = p
      var target: AXUIElement?
      let err = AXUIElementCopyElementAtPosition(
        try bounded(AXUIElementCreateSystemWide()), Float(p.x), Float(p.y), &target)
      guard err == .success, var el = target else { throw Failure("ax_hit_\(err.rawValue)") }
      var info = try describe(el)
      for _ in 0..<3 where !roles.contains(info.0) {
        el = try attr(el, "AXParent") as! AXUIElement
        info = try describe(el)
      }
      let (role, label, bounds, _, enabled) = info
      result["role"] = role
      result["label"] = label
      guard roles.contains(role) else { throw Failure("not_actionable") }
      guard enabled else { throw Failure("disabled") }
      guard bounds.contains(p) else { throw Failure("outside_control") }
      guard CFEqual(try attr(el, "AXWindow"), win) else { throw Failure("different_window") }
      guard let expected = req["target"] as? String, !expected.isEmpty else {
        throw Failure("missing_target")
      }
      guard label.caseInsensitiveCompare(expected) == .orderedSame else {
        throw Failure("label_mismatch")
      }
      var pid: pid_t = 0
      guard AXUIElementGetPid(el, &pid) == .success, pid == w.pid else {
        throw Failure("app_changed")
      }
      if let turn {
        guard let original else { throw Failure("identity_unavailable") }
        guard bounds.equalTo(original.bounds) else { throw Failure("target_moved") }
        guard role == original.role, label == original.label, CFEqual(original.element, el) else {
          throw Failure("target_identity_changed")
        }
        candidate = Pending(turn, w, original)
      }
      events = try mouse(p)
    } else {
      let focus =
        try attr(AXUIElementCreateApplication(w.pid), "AXFocusedUIElement") as! AXUIElement
      guard CFEqual(try attr(focus, "AXWindow"), win) || CFEqual(focus, win) else {
        throw Failure("focus_changed")
      }
      if req["cmd"] as? String == "type" {
        guard ["AXTextField", "AXTextArea", "AXComboBox"].contains(try describe(focus).0) else {
          throw Failure("not_editable")
        }
      }
      events = try keys(req)
      if let turn { candidate = Pending(turn, w, nil) }
    }
    if let p = checkPoint { try unobstructed(w, p) }
    try w.check()
    if let candidate {
      pending = candidate
      result["pending"] = true
    }
    result["validation_ms"] = elapsed(start)
    let posted = now()
    for e in events { e.post(tap: .cghidEventTap) }
    result["dispatch_ms"] = elapsed(posted)
  } catch {
    result["validation_ms"] = elapsed(start)
    result["error"] = (error as? Failure)?.reason ?? error.localizedDescription
  }
  return result
}
