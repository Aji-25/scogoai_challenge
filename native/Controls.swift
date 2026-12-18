import Cocoa

func bounded(_ e: AXUIElement) throws -> AXUIElement {
  guard AXUIElementSetMessagingTimeout(e, 0.15) == .success else {
    throw Failure("ax_timeout_setup")
  }
  return e
}
func attr(_ e: AXUIElement, _ name: String) throws -> AnyObject {
  var v: CFTypeRef?
  let err = AXUIElementCopyAttributeValue(try bounded(e), name as CFString, &v)
  guard err == .success, let v else { throw Failure("ax_\(name)_\(err.rawValue)") }
  return v
}
func focused(_ w: Window) throws -> AXUIElement {
  guard AXIsProcessTrusted() else { throw Failure("accessibility_permission") }
  return try attr(AXUIElementCreateApplication(w.pid), "AXFocusedWindow") as! AXUIElement
}
let roles: Set<String> = [
  "AXButton", "AXLink", "AXCheckBox", "AXRadioButton", "AXTextField", "AXTextArea", "AXMenuButton",
  "AXPopUpButton", "AXComboBox", "AXSwitch", "AXMenuItem", "AXSearchField",
]
func describe(_ e: AXUIElement) throws -> (String, String, CGRect, [AXUIElement], Bool) {
  var raw: CFArray?
  let keys = [
    "AXRole", "AXTitle", "AXDescription", "AXPosition", "AXSize", "AXChildren", "AXEnabled",
  ]
  let err = AXUIElementCopyMultipleAttributeValues(try bounded(e), keys as CFArray, [], &raw)
  guard err == .success, let a = raw as? [Any], a.count == keys.count else {
    throw Failure("ax_read_\(err.rawValue)")
  }
  var p = CGPoint.zero
  var s = CGSize.zero
  if CFGetTypeID(a[3] as CFTypeRef) == AXValueGetTypeID() {
    AXValueGetValue(a[3] as! AXValue, .cgPoint, &p)
  }
  if CFGetTypeID(a[4] as CFTypeRef) == AXValueGetTypeID() {
    AXValueGetValue(a[4] as! AXValue, .cgSize, &s)
  }
  let label = [a[1], a[2]].compactMap { $0 as? String }.first { !$0.isEmpty } ?? ""
  return (
    a[0] as? String ?? "", label, CGRect(origin: p, size: s), a[5] as? [AXUIElement] ?? [],
    a[6] as? Bool ?? true
  )
}
func controls(remember: ((Identity) -> Void)? = nil) throws -> Obj {
  let w = try Window()
  let start = now()
  var stack = [try focused(w)]
  var out = [Obj]()
  var nodes = 0
  while let el = stack.popLast() {
    guard elapsed(start) < 1200, nodes < 4000 else { throw Failure("ax_scan_budget") }
    nodes += 1
    let (role, label, r, children, enabled) = try describe(el)
    stack.append(contentsOf: children)
    if roles.contains(role), !label.isEmpty, !r.isEmpty,
      w.rect.contains(CGPoint(x: r.midX, y: r.midY))
    {
      remember?(Identity(element: el, role: role, label: label, bounds: r))
      out.append(["role": role, "label": label, "points": box(r), "enabled": enabled])
    }
  }
  try w.check()
  return ["window": w.id, "controls": out, "nodes": nodes, "scan_ms": elapsed(start)]
}
