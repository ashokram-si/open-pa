#!/usr/bin/env swift
// Draw Open PA's macOS AppIcon.icns: a receipt with a torn bottom edge and an
// undo arrow on it. Original artwork, the same mark as app/Sources/OpenPAClient/UI/Mark.swift.
// Usage: swift app/scripts/make_icon.swift [output.icns]
import AppKit
import CoreGraphics
import Foundation

let outPath = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "app/Resources/AppIcon.icns"

func color(_ hex: UInt32, alpha: CGFloat = 1) -> CGColor {
    CGColor(srgbRed: CGFloat((hex >> 16) & 0xFF) / 255, green: CGFloat((hex >> 8) & 0xFF) / 255,
            blue: CGFloat(hex & 0xFF) / 255, alpha: alpha)
}

let ink = color(0x17150F), yellow = color(0xFFD02E), red = color(0xD3122A), paper = color(0xFFFEF9)

func drawIcon(size px: Int) -> NSBitmapImageRep {
    let rep = NSBitmapImageRep(
        bitmapDataPlanes: nil, pixelsWide: px, pixelsHigh: px, bitsPerSample: 8, samplesPerPixel: 4,
        hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState()
    let ctx = NSGraphicsContext(bitmapImageRep: rep)!.cgContext
    // Draw on a 1024 grid with the origin at the top left.
    let s = CGFloat(px) / 1024
    ctx.translateBy(x: 0, y: CGFloat(px))
    ctx.scaleBy(x: s, y: -s)
    func p(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: x, y: y) }

    // The plate, inset like other macOS icons.
    let plate = CGPath(roundedRect: CGRect(x: 100, y: 100, width: 824, height: 824),
                       cornerWidth: 185, cornerHeight: 185, transform: nil)
    ctx.saveGState()
    ctx.setShadow(offset: CGSize(width: 0, height: -12 * s), blur: 28 * s, color: color(0x000000, alpha: 0.3))
    ctx.addPath(plate)
    ctx.setFillColor(yellow)
    ctx.fillPath()
    ctx.restoreGState()

    // The receipt: straight sides, six torn teeth at the bottom.
    let left: CGFloat = 302, right: CGFloat = 722, top: CGFloat = 212, low: CGFloat = 806, tooth: CGFloat = 56
    let receipt = CGMutablePath()
    receipt.move(to: p(left, top))
    receipt.addLine(to: p(right, top))
    receipt.addLine(to: p(right, low))
    let step = (right - left) / 12
    for i in 1...12 { receipt.addLine(to: p(right - CGFloat(i) * step, i % 2 == 1 ? low - tooth : low)) }
    receipt.closeSubpath()
    ctx.setLineJoin(.round)
    ctx.addPath(receipt)
    ctx.setFillColor(paper)
    ctx.fillPath()
    ctx.addPath(receipt)
    ctx.setStrokeColor(ink)
    ctx.setLineWidth(34)
    ctx.strokePath()

    // One printed line.
    ctx.setLineCap(.butt)
    ctx.setLineWidth(38)
    ctx.move(to: p(376, 316))
    ctx.addLine(to: p(648, 316))
    ctx.strokePath()

    // The undo arrow: right along the top, round, and back.
    ctx.setStrokeColor(red)
    ctx.setLineWidth(54)
    ctx.move(to: p(450, 470))
    ctx.addLine(to: p(545, 470))
    ctx.addArc(center: p(545, 555), radius: 85, startAngle: -.pi / 2, endAngle: .pi / 2, clockwise: false)
    ctx.addLine(to: p(420, 640))
    ctx.strokePath()
    ctx.setFillColor(red)
    ctx.setLineWidth(16)
    ctx.move(to: p(368, 470))
    ctx.addLine(to: p(466, 390))
    ctx.addLine(to: p(466, 550))
    ctx.closePath()
    ctx.drawPath(using: .fillStroke)

    NSGraphicsContext.restoreGraphicsState()
    return rep
}

let fm = FileManager.default
let tmpDir = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("OpenPA-\(ProcessInfo.processInfo.processIdentifier).iconset")
try? fm.removeItem(at: tmpDir)
try fm.createDirectory(at: tmpDir, withIntermediateDirectories: true)

// iconset names: icon_<pt>x<pt>.png and the 2x variant with an "@2x" suffix.
let specs: [(String, Int)] = [16, 32, 128, 256, 512].flatMap { pt in
    [1, 2].map { scale in ("icon_\(pt)x\(pt)\(scale == 2 ? "@" + "2x" : "").png", pt * scale) }
}

for (name, px) in specs {
    let data = drawIcon(size: px).representation(using: .png, properties: [:])!
    try data.write(to: tmpDir.appendingPathComponent(name))
}

let outURL = URL(fileURLWithPath: outPath)
try fm.createDirectory(at: outURL.deletingLastPathComponent(), withIntermediateDirectories: true)

let proc = Process()
proc.executableURL = URL(fileURLWithPath: "/usr/bin/iconutil")
proc.arguments = ["-c", "icns", tmpDir.path, "-o", outURL.path]
try proc.run()
proc.waitUntilExit()
guard proc.terminationStatus == 0 else {
    fputs("iconutil failed with status \(proc.terminationStatus)\n", stderr)
    exit(1)
}

// Keep a 512px preview copy only if OPENPA_ICON_PREVIEW is set.
if let preview = ProcessInfo.processInfo.environment["OPENPA_ICON_PREVIEW"], !preview.isEmpty {
    try? fm.removeItem(atPath: preview)
    try fm.copyItem(at: tmpDir.appendingPathComponent("icon_512x512.png"), to: URL(fileURLWithPath: preview))
}

try? fm.removeItem(at: tmpDir)
print("wrote \(outURL.path)")
