import Foundation
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers

let colorSpace = CGColorSpace(name: CGColorSpace.sRGB)!
func color(_ red: CGFloat, _ green: CGFloat, _ blue: CGFloat, _ alpha: CGFloat = 1) -> CGColor {
    CGColor(srgbRed: red, green: green, blue: blue, alpha: alpha)
}

func renderPNG(size: Int) throws -> Data {
    let canvas = CGContext(data: nil, width: size, height: size, bitsPerComponent: 8,
                           bytesPerRow: 0, space: colorSpace,
                           bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    let scale = CGFloat(size) / 1024
    canvas.scaleBy(x: scale, y: scale)
    let tile = CGPath(roundedRect: CGRect(x: 90, y: 90, width: 844, height: 844),
                      cornerWidth: 185, cornerHeight: 185, transform: nil)
    canvas.saveGState()
    canvas.addPath(tile)
    canvas.clip()
    let background = CGGradient(colorsSpace: colorSpace,
                                colors: [color(0.09, 0.22, 0.28), color(0.035, 0.07, 0.12)] as CFArray,
                                locations: nil)!
    canvas.drawLinearGradient(background, start: CGPoint(x: 180, y: 900),
                              end: CGPoint(x: 810, y: 150), options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
    canvas.restoreGState()
    canvas.setStrokeColor(color(0.36, 0.63, 0.68, 0.6))
    canvas.setLineWidth(10)
    canvas.addPath(tile)
    canvas.strokePath()

    let center = CGPoint(x: 512, y: 512)
    let aqua = color(0.18, 0.93, 0.78)
    canvas.setLineCap(.round)
    canvas.setLineJoin(.round)
    for radius in [153.0, 259.0] {
        canvas.setStrokeColor(color(0.27, 0.79, 0.76, radius == 153 ? 0.30 : 0.68))
        canvas.setLineWidth(radius == 153 ? 15 : 22)
        canvas.strokeEllipse(in: CGRect(x: center.x - radius, y: center.y - radius,
                                        width: radius * 2, height: radius * 2))
    }

    func stroke(_ points: [CGPoint], width: CGFloat, ink: CGColor) {
        canvas.setStrokeColor(ink)
        canvas.setLineWidth(width)
        canvas.addLines(between: points)
        canvas.strokePath()
    }
    for sign: CGFloat in [-1, 1] {
        stroke([CGPoint(x: 512, y: 512 + sign * 234), CGPoint(x: 512, y: 512 + sign * 309)],
               width: 30, ink: aqua)
        stroke([CGPoint(x: 512 + sign * 265, y: 512), CGPoint(x: 512 + sign * 310, y: 512)],
               width: 29, ink: aqua)
    }
    let waveform: [CGPoint] = [
        CGPoint(x: 270, y: 512), CGPoint(x: 390, y: 512), CGPoint(x: 445, y: 602),
        CGPoint(x: 511, y: 398), CGPoint(x: 585, y: 549), CGPoint(x: 619, y: 512),
        CGPoint(x: 754, y: 512)
    ]
    stroke(waveform, width: 61, ink: color(0.025, 0.095, 0.13))
    stroke(waveform, width: 34, ink: color(0.52, 1.0, 0.88))

    let data = NSMutableData()
    guard let image = canvas.makeImage(),
          let png = CGImageDestinationCreateWithData(data, UTType.png.identifier as CFString, 1, nil) else {
        throw CocoaError(.fileWriteUnknown)
    }
    CGImageDestinationAddImage(png, image, nil)
    guard CGImageDestinationFinalize(png) else { throw CocoaError(.fileWriteUnknown) }
    return data as Data
}

func icnsChunk(_ type: String, _ contents: Data) -> Data {
    var chunk = Data(type.utf8)
    var length = UInt32(8 + contents.count).bigEndian
    withUnsafeBytes(of: &length) { chunk.append(contentsOf: $0) }
    chunk.append(contents)
    return chunk
}

// PNG-backed ICNS types include both standard and Retina Dock sizes.
let representations = [
    ("icp4", 16), ("icp5", 32), ("ic07", 128), ("ic08", 256), ("ic09", 512),
    ("ic11", 32), ("ic12", 64), ("ic13", 256), ("ic14", 512), ("ic10", 1024),
]
var contents = Data()
for (type, size) in representations {
    contents.append(icnsChunk(type, try renderPNG(size: size)))
}
try icnsChunk("icns", contents).write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
