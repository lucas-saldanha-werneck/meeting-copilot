// meeting-copilot's native audio capture on the Mac: the call's sound (everything the Mac plays, the other
// people's voices) and the microphone (you), as 16 kHz mono 16-bit PCM, with no page open and no transcription
// on the Mac. The copilot streams both to its transcription (Deepgram or Parakeet on a server).
//
// System audio: a Core Audio process tap on every process (macOS 14.2+), read through a private aggregate
// device. Permission: "System Audio Recording Only" (Privacy & Security > Screen & System Audio Recording).
// Microphone: AVAudioEngine's input. Permission: Microphone.
// Both permissions belong to this app (Meeting Copilot Capture.app), asked once, the first time it runs.
//
// Output: frames of 1 tag byte ("S" system, "M" microphone, "E" error text, "I" info text) + 4-byte big-endian
// length + payload, on a Unix socket (--socket PATH; the copilot listens there) or stdout (--socket -).
// --seconds N: stop after N seconds (tests). --no-mic / --no-system: one source only.
// It stops when the socket closes, on SIGTERM, or when the copilot that started it (--parent PID) is gone.

import AVFoundation
import CoreAudio
import Foundation

let RATE = 16000.0

final class Out {
    private let fd: Int32
    private let lock = NSLock()
    init(fd: Int32) { self.fd = fd }
    func send(_ tag: UInt8, _ data: Data) {
        var head = Data([tag])
        var n = UInt32(data.count).bigEndian
        head.append(Data(bytes: &n, count: 4))
        lock.lock(); defer { lock.unlock() }
        for chunk in [head, data] {
            let ok = chunk.withUnsafeBytes { p -> Bool in
                var off = 0
                while off < chunk.count {
                    let w = write(fd, p.baseAddress! + off, chunk.count - off)
                    if w <= 0 { return false }
                    off += w
                }
                return true
            }
            if !ok { exit(0) }   // the copilot closed the socket: nothing to do any more
        }
    }
    func info(_ s: String) { send(UInt8(ascii: "I"), Data(s.utf8)) }
    func error(_ s: String) { send(UInt8(ascii: "E"), Data(s.utf8)) }
}

/// Any float PCM format -> 16 kHz mono Int16 little endian.
final class To16k {
    private let conv: AVAudioConverter
    private let outFormat = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: RATE, channels: 1, interleaved: true)!
    init?(from: AVAudioFormat) {
        guard let c = AVAudioConverter(from: from, to: outFormat) else { return nil }
        conv = c
    }
    func convert(_ buf: AVAudioPCMBuffer) -> Data? {
        let cap = AVAudioFrameCount(Double(buf.frameLength) * RATE / buf.format.sampleRate) + 32
        guard let out = AVAudioPCMBuffer(pcmFormat: outFormat, frameCapacity: cap) else { return nil }
        var given = false
        var err: NSError?
        conv.convert(to: out, error: &err) { _, status in
            if given { status.pointee = .noDataNow; return nil }
            given = true
            status.pointee = .haveData
            return buf
        }
        if err != nil || out.frameLength == 0 { return nil }
        return Data(bytes: out.int16ChannelData![0], count: Int(out.frameLength) * 2)
    }
}

func prop<T>(_ obj: AudioObjectID, _ sel: AudioObjectPropertySelector, _ value: inout T,
             scope: AudioObjectPropertyScope = kAudioObjectPropertyScopeGlobal) -> OSStatus {
    var addr = AudioObjectPropertyAddress(mSelector: sel, mScope: scope, mElement: kAudioObjectPropertyElementMain)
    var size = UInt32(MemoryLayout<T>.size)
    return AudioObjectGetPropertyData(obj, &addr, 0, nil, &size, &value)
}

final class SystemTap {
    var tap = AudioObjectID(kAudioObjectUnknown)
    var agg = AudioObjectID(kAudioObjectUnknown)
    var proc: AudioDeviceIOProcID?
    var conv: To16k?
    var format: AVAudioFormat?

    func start(_ out: Out) -> Bool {
        let desc = CATapDescription(stereoGlobalTapButExcludeProcesses: [])
        desc.uuid = UUID()
        desc.muteBehavior = .unmuted
        desc.isPrivate = true
        desc.name = "meeting-copilot"
        var st = AudioHardwareCreateProcessTap(desc, &tap)
        if st != noErr { out.error("system audio: no tap (\(st)); is System Audio Recording allowed?"); return false }
        var asbd = AudioStreamBasicDescription()
        st = prop(tap, kAudioTapPropertyFormat, &asbd)
        guard st == noErr, let fmt = AVAudioFormat(streamDescription: &asbd) else {
            out.error("system audio: tap format (\(st))"); return false
        }
        format = fmt
        conv = To16k(from: fmt)
        var outDev = AudioObjectID(kAudioObjectUnknown)
        _ = prop(AudioObjectID(kAudioObjectSystemObject), kAudioHardwarePropertyDefaultSystemOutputDevice, &outDev)
        var uidRef: Unmanaged<CFString>?
        _ = prop(outDev, kAudioDevicePropertyDeviceUID, &uidRef)
        guard let uidValue = uidRef?.takeRetainedValue() else { out.error("system audio: no output device"); return false }
        let uid = uidValue as String
        let aggDesc: [String: Any] = [
            kAudioAggregateDeviceNameKey: "meeting-copilot tap",
            kAudioAggregateDeviceUIDKey: UUID().uuidString,
            kAudioAggregateDeviceMainSubDeviceKey: uid,
            kAudioAggregateDeviceIsPrivateKey: true,
            kAudioAggregateDeviceIsStackedKey: false,
            kAudioAggregateDeviceTapAutoStartKey: true,
            kAudioAggregateDeviceSubDeviceListKey: [[kAudioSubDeviceUIDKey: uid]],
            kAudioAggregateDeviceTapListKey: [[kAudioSubTapDriftCompensationKey: true,
                                              kAudioSubTapUIDKey: desc.uuid.uuidString]],
        ]
        st = AudioHardwareCreateAggregateDevice(aggDesc as CFDictionary, &agg)
        if st != noErr { out.error("system audio: no aggregate device (\(st))"); return false }
        let q = DispatchQueue(label: "tap")
        st = AudioDeviceCreateIOProcIDWithBlock(&proc, agg, q) { [weak self] _, input, _, _, _ in
            guard let self, let fmt = self.format, let conv = self.conv,
                  let buf = AVAudioPCMBuffer(pcmFormat: fmt, bufferListNoCopy: input, deallocator: nil),
                  let d = conv.convert(buf) else { return }
            out.send(UInt8(ascii: "S"), d)
        }
        if st != noErr { out.error("system audio: no IO proc (\(st))"); return false }
        st = AudioDeviceStart(agg, proc)
        if st != noErr { out.error("system audio: start failed (\(st))"); return false }
        out.info("system audio on (\(Int(fmt.sampleRate)) Hz, \(fmt.channelCount) ch)")
        return true
    }

    func stop() {
        if let proc { AudioDeviceStop(agg, proc); AudioDeviceDestroyIOProcID(agg, proc) }
        if agg != kAudioObjectUnknown { AudioHardwareDestroyAggregateDevice(agg) }
        if tap != kAudioObjectUnknown { AudioHardwareDestroyProcessTap(tap) }
    }
}

final class Mic {
    let engine = AVAudioEngine()
    var conv: To16k?

    func start(_ out: Out) -> Bool {
        let sem = DispatchSemaphore(value: 0)
        var allowed = false
        AVCaptureDevice.requestAccess(for: .audio) { ok in allowed = ok; sem.signal() }
        sem.wait()
        if !allowed { out.error("microphone: not allowed (Privacy & Security > Microphone)"); return false }
        let input = engine.inputNode
        let fmt = input.outputFormat(forBus: 0)
        guard fmt.sampleRate > 0, let c = To16k(from: fmt) else { out.error("microphone: no input device"); return false }
        conv = c
        input.installTap(onBus: 0, bufferSize: 4096, format: fmt) { [weak self] buf, _ in
            if let d = self?.conv?.convert(buf) { out.send(UInt8(ascii: "M"), d) }
        }
        do { try engine.start() } catch { out.error("microphone: \(error)"); return false }
        out.info("microphone on (\(Int(fmt.sampleRate)) Hz)")
        return true
    }

    func stop() { engine.stop() }
}

// ---- main
var args = Array(CommandLine.arguments.dropFirst())
func opt(_ name: String) -> String? {
    guard let i = args.firstIndex(of: name), i + 1 < args.count else { return nil }
    return args[i + 1]
}
let sockPath = opt("--socket") ?? "-"
var fd: Int32 = 1
if sockPath != "-" {
    fd = socket(AF_UNIX, SOCK_STREAM, 0)
    var addr = sockaddr_un()
    addr.sun_family = sa_family_t(AF_UNIX)
    let bytes = Array(sockPath.utf8)
    guard bytes.count < MemoryLayout.size(ofValue: addr.sun_path) else { exit(2) }
    withUnsafeMutableBytes(of: &addr.sun_path) { p in
        for (i, b) in bytes.enumerated() { p[i] = b }
        p[bytes.count] = 0
    }
    let ok = withUnsafePointer(to: &addr) {
        $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
            connect(fd, $0, socklen_t(MemoryLayout<sockaddr_un>.size))
        }
    }
    if ok != 0 { FileHandle.standardError.write("cannot connect to \(sockPath)\n".data(using: .utf8)!); exit(2) }
}
signal(SIGPIPE, SIG_IGN)
let out = Out(fd: fd)
let sys = SystemTap()
let mic = Mic()
var any = false
if !args.contains("--no-system") { any = sys.start(out) || any }
if !args.contains("--no-mic") { any = mic.start(out) || any }
if !any { out.error("nothing to capture"); exit(1) }

let stopAll = {
    sys.stop()
    mic.stop()
    exit(0)
}
for s in [SIGTERM, SIGINT] {
    signal(s, SIG_IGN)
    let src = DispatchSource.makeSignalSource(signal: s, queue: .main)
    src.setEventHandler { stopAll() }
    src.resume()
    _ = Unmanaged.passRetained(src)
}
if let secs = opt("--seconds"), let n = Double(secs) {
    DispatchQueue.main.asyncAfter(deadline: .now() + n) { stopAll() }
}
if let p = opt("--parent"), let pid = pid_t(p) {
    Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { _ in if kill(pid, 0) != 0 { stopAll() } }
}
if fd != 1 {   // the copilot closed its end: stop (a read of 0 bytes)
    DispatchQueue.global().async {
        var b = [UInt8](repeating: 0, count: 64)
        while read(fd, &b, 64) > 0 {}
        DispatchQueue.main.async { stopAll() }
    }
}
RunLoop.main.run()
