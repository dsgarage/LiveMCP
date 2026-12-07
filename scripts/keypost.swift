// 指定プロセスへキーを送る（CGEventPostToPid）。使い方: keypost <pid> <keycode> <flags>
//   flags は数値（shift=0x20000 / control=0x40000 / option=0x80000 / command=0x100000）
// ビルド: bash scripts/build-keypost.sh（~/bin_gui/keypost へ出力）
import Foundation
import CoreGraphics

let args = CommandLine.arguments
guard args.count >= 3,
      let pid = Int32(args[1]),
      let keycode = UInt16(args[2]) else {
    FileHandle.standardError.write("usage: keypost <pid> <keycode> [flags]\n".data(using: .utf8)!)
    exit(2)
}
let flagsValue: UInt64 = args.count >= 4 ? (UInt64(args[3]) ?? 0) : 0
let flags = CGEventFlags(rawValue: flagsValue)

for down in [true, false] {
    guard let ev = CGEvent(keyboardEventSource: nil, virtualKey: CGKeyCode(keycode), keyDown: down) else {
        FileHandle.standardError.write("CGEvent の作成に失敗しました\n".data(using: .utf8)!)
        exit(1)
    }
    ev.flags = flags
    ev.postToPid(pid)
    usleep(20_000)
}
