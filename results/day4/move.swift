import Cocoa
let a=NSRunningApplication.runningApplications(withBundleIdentifier:"com.apple.calculator").first!
let root=AXUIElementCreateApplication(a.processIdentifier)
var v:CFTypeRef?
precondition(AXUIElementCopyAttributeValue(root,"AXFocusedWindow" as CFString,&v) == .success)
let win=v as! AXUIElement
var pos:CFTypeRef?
AXUIElementCopyAttributeValue(win,"AXPosition" as CFString,&pos)
var p=CGPoint.zero
AXValueGetValue(pos as! AXValue,.cgPoint,&p)
print(p)
p.x+=CGFloat(Int(CommandLine.arguments[1])!)
let err=AXUIElementSetAttributeValue(win,"AXPosition" as CFString,AXValueCreate(.cgPoint,&p)!)
print(err.rawValue)
