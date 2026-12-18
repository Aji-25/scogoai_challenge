import Cocoa

typealias Obj = [String: Any]
struct Failure: Error {
  let reason: String
  init(_ reason: String) { self.reason = reason }
}
func now() -> UInt64 { DispatchTime.now().uptimeNanoseconds }
func elapsed(_ t: UInt64) -> Double { Double(now() - t) / 1e6 }
func readExact(_ n: Int) throws -> Data {
  var b = Data()
  while b.count < n {
    let chunk = FileHandle.standardInput.readData(ofLength: n - b.count)
    if chunk.isEmpty { throw Failure("pipe_eof") }
    b.append(chunk)
  }
  return b
}
func header(_ n: Int) -> Data {
  var v = UInt32(n).bigEndian
  return withUnsafeBytes(of: &v) { Data($0) }
}
// Frame length includes type byte. JPEG payload starts with a metadata length.
func send(_ obj: Obj, _ jpg: Data? = nil) throws {
  let meta = try JSONSerialization.data(withJSONObject: obj)
  var data = Data([jpg == nil ? 1 : 2])
  if jpg != nil { data.append(header(meta.count)) }
  data.append(meta)
  if let jpg { data.append(jpg) }
  try FileHandle.standardOutput.write(contentsOf: header(data.count) + data)
}
@main struct Helper {
  static func main() async {
    var frame: Frame?
    let live = Live()
    var turn = 0
    var pending: Pending?
    while true {
      do {
        let n = Int(
          try readExact(4).withUnsafeBytes { $0.loadUnaligned(as: UInt32.self).bigEndian })
        guard (1...1_048_576).contains(n) else { throw Failure("bad_length") }
        let data = try readExact(n)
        guard data.first == 1,
          let req = try JSONSerialization.jsonObject(with: data.dropFirst()) as? Obj
        else { throw Failure("bad_message") }
        switch req["cmd"] as? String {
        case "stats": try send(live.stats())
        case "stream":
          try await live.start()
          try send(["running": true])
        case "begin":
          guard let id = req["turn_id"] as? Int, id > turn else { throw Failure("old_turn") }
          turn = id
          frame = nil
          pending = nil
          try await live.start()
          let fresh = try live.begin()
          frame = fresh
          let w = fresh.window
          try send([
            "window": w.id, "window_points": box(w.rect), "frame": fresh.token,
            "app": NSRunningApplication(processIdentifier: w.pid)?.bundleIdentifier ?? "",
          ])
        case "cancel":
          guard let id = req["turn_id"] as? Int, id > turn else { throw Failure("old_turn") }
          turn = id
          try send(["turn_id": turn])
        case "map": try send(live.map())
        case "latest":
          let (meta, data) = try live.snapshot()
          try send(meta, data)
        case "ping": try send(["pid": getpid()])
        case "click", "type", "shortcut":
          guard turn == 0 || req["turn_id"] as? Int == turn else { throw Failure("turn_cancelled") }
          if let pending, pending.turn == turn { throw Failure("duplicate_action_blocked") }
          let response = execute(req, frame, live.expected(req), &pending)
          frame = nil
          try send(response)
        case "observe":
          guard let pending, req["turn_id"] as? Int == pending.turn else {
            throw Failure("no_pending_action")
          }
          try send(["signal": pending.observation(), "turn_id": pending.turn])
        case "controls": try send(controls())
        case "capture":
          frame = nil
          let (fresh, meta, jpg) = try await capture()
          frame = fresh
          try send(meta, jpg)
        default: throw Failure("unknown_command")
        }
      } catch {
        let reason = (error as? Failure)?.reason ?? error.localizedDescription
        if reason == "pipe_eof" {
          try? await live.stream?.stopCapture()
          return
        }
        fputs(reason + "\n", stderr)
        try? send(["error": reason])
        if reason == "bad_length" { return }
      }
    }
  }
}
