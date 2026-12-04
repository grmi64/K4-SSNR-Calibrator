import AppKit

final class Calibrator: NSObject, NSApplicationDelegate, NSWindowDelegate {
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 560, height: 330),
                          styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
    let transport = NSSegmentedControl(labels: ["TCP/IP", "USB CAT"], trackingMode: .selectOne,
                                       target: nil, action: nil)
    let address = NSTextField()
    private let addressPreference = "radioIPv4Address"
    let devices = NSPopUpButton()
    let baud = NSPopUpButton()
    let usb = NSStackView()
    let refresh = NSButton(title: "Refresh USB", target: nil, action: nil)
    let check = NSButton(title: "Check radio", target: nil, action: nil)
    let scan = NSButton(title: "Scan and calibrate", target: nil, action: nil)
    let cancel = NSButton(title: "Cancel scan", target: nil, action: nil)
    let reset = NSButton(title: "Calibrate here", target: nil, action: nil)
    let message = NSTextField(wrappingLabelWithString: "Tune Main to a quiet frequency and turn on SSNR.")
    let reading = NSTextField(labelWithString: "")
    let details = NSTextField(wrappingLabelWithString:
        "Elecraft K4 • Firmware R40 or newer • Main receiver in USB or LSB")
    var checkedHz: Int?
    var working = false
    var cancellationURL: URL?
    let worker = DispatchQueue(label: "com.dxcaliber.k4ssnr.cat")

    func applicationDidFinishLaunching(_ notification: Notification) {
        let title = NSTextField(labelWithString: "K4 SSNR Calibrator")
        title.font = .systemFont(ofSize: 24, weight: .semibold)
        let emblem = NSImageView()
        emblem.image = NSImage(systemSymbolName: "scope", accessibilityDescription: nil)?
            .withSymbolConfiguration(.init(pointSize: 28, weight: .medium))
        emblem.contentTintColor = .systemTeal
        let heading = NSStackView(views: [emblem, title])
        heading.spacing = 10
        reset.image = NSImage(systemSymbolName: "scope", accessibilityDescription: nil)
        reset.imagePosition = .imageLeading
        scan.image = NSImage(systemSymbolName: "waveform.path", accessibilityDescription: nil)
        scan.imagePosition = .imageLeading
        details.textColor = .secondaryLabelColor
        address.placeholderString = "K4 local IPv4 address"
        address.stringValue = UserDefaults.standard.string(forKey: addressPreference) ?? ""
        address.setAccessibilityLabel("K4 local IPv4 address")
        devices.setAccessibilityLabel("K4 USB CAT port")
        baud.setAccessibilityLabel("CAT baud rate")
        baud.addItems(withTitles: ["9600", "19200", "38400", "57600", "115200"])
        baud.selectItem(withTitle: "38400")
        transport.selectedSegment = 0

        for view in [devices, baud, refresh] { usb.addArrangedSubview(view) }
        usb.spacing = 8
        let actions = NSStackView(views: [check, reset, scan, cancel])
        actions.spacing = 8
        let stack = NSStackView(views: [heading, details, transport, address, usb, actions, reading, message])
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 12
        stack.translatesAutoresizingMaskIntoConstraints = false
        window.contentView?.addSubview(stack)
        if let content = window.contentView {
            NSLayoutConstraint.activate([
                stack.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 22),
                stack.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -22),
                stack.topAnchor.constraint(equalTo: content.topAnchor, constant: 18),
                address.widthAnchor.constraint(equalTo: stack.widthAnchor),
                message.widthAnchor.constraint(equalTo: stack.widthAnchor)
            ])
        }
        reading.font = .monospacedDigitSystemFont(ofSize: 17, weight: .medium)
        message.setAccessibilityRole(.staticText)
        transport.target = self
        transport.action = #selector(connectionChanged)
        refresh.target = self
        refresh.action = #selector(refreshPorts)
        for control in [devices, baud] {
            control.target = self
            control.action = #selector(invalidate)
        }
        address.target = self
        address.action = #selector(addressChanged)
        NotificationCenter.default.addObserver(self, selector: #selector(addressChanged),
                                               name: NSControl.textDidChangeNotification, object: address)
        check.target = self
        check.action = #selector(checkRadio)
        reset.target = self
        reset.action = #selector(calibrate)
        scan.target = self
        scan.action = #selector(scanAndCalibrate)
        cancel.target = self
        cancel.action = #selector(cancelScan)
        cancel.isHidden = true
        refreshPorts()
        connectionChanged()
        window.title = "K4 SSNR Calibrator"
        window.delegate = self
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        working ? .terminateCancel : .terminateNow
    }
    func windowShouldClose(_ sender: NSWindow) -> Bool { !working }

    @objc func refreshPorts() {
        let previous = devices.titleOfSelectedItem
        let names = (try? FileManager.default.contentsOfDirectory(atPath: "/dev")) ?? []
        let ports = names.filter { $0.hasPrefix("cu.usbserial") || $0.hasPrefix("cu.usbmodem") }.sorted()
        devices.removeAllItems()
        devices.addItems(withTitles: ports.isEmpty ? ["No USB CAT ports found"] : ports)
        if let previous { devices.selectItem(withTitle: previous) }
        devices.isEnabled = !ports.isEmpty
        invalidate()
    }

    @objc func connectionChanged() {
        let lan = transport.selectedSegment == 0
        address.isHidden = !lan
        usb.isHidden = lan
        message.stringValue = lan
            ? "Enter the K4’s local IPv4 address. CAT uses TCP port 9200."
            : "Select the USB CAT port and match the baud rate on the K4."
        invalidate()
    }

    @objc func addressChanged() {
        let value = address.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        UserDefaults.standard.set(value, forKey: addressPreference)
        invalidate()
    }

    @objc func invalidate() {
        checkedHz = nil
        reading.stringValue = ""
        reset.isEnabled = false
        scan.isEnabled = false
    }

    @objc func checkRadio() { perform(expected: nil) }

    @objc func calibrate() {
        guard let hz = checkedHz else { return }
        let prompt = NSAlert()
        prompt.messageText = "Calibrate at this frequency?"
        prompt.informativeText = "Listen first. Start calibration when there is only band noise in the Main receiver’s passband."
        prompt.addButton(withTitle: "Calibrate")
        prompt.addButton(withTitle: "Cancel")
        prompt.beginSheetModal(for: window) { response in
            if response == .alertFirstButtonReturn { self.perform(expected: hz) }
        }
    }

    @objc func scanAndCalibrate() {
        guard let hz = checkedHz else { return }
        let prompt = NSAlert()
        prompt.messageText = "Find a quiet frequency and calibrate?"
        prompt.informativeText = "The app enables TX TEST for the scan if needed and restores the starting state after returning VFO A. Unlock VFO A and leave the radio controls alone while it runs."
        prompt.addButton(withTitle: "Start scan")
        prompt.addButton(withTitle: "Cancel")
        prompt.beginSheetModal(for: window) { response in
            if response == .alertFirstButtonReturn { self.perform(expected: hz, scanning: true) }
        }
    }

    @objc func cancelScan() {
        guard let url = cancellationURL else { return }
        do {
            try Data().write(to: url, options: .atomic)
            cancel.isEnabled = false
            message.stringValue = "Cancelling and restoring the radio…"
        } catch {
            message.stringValue = "Could not request cancellation. Wait for the scan to finish."
        }
    }

    func perform(expected: Int?, scanning: Bool = false) {
        guard !working else { return }
        let lan = transport.selectedSegment == 0
        let endpoint = lan ? address.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
                           : "/dev/" + (devices.titleOfSelectedItem ?? "")
        var arguments = [lan ? "lan" : "usb", endpoint, "--baud", baud.titleOfSelectedItem ?? "38400"]
            + (expected.map { ["--expected-hz", String($0)] } ?? [])
        if scanning {
            let url = FileManager.default.temporaryDirectory
                .appendingPathComponent("k4-ssnr-" + UUID().uuidString)
            cancellationURL = url
            arguments += ["--scan-cancel", url.path]
        }
        setWorking(true)
        message.stringValue = scanning ? "Checking K4 scan settings…" :
            (expected == nil ? "Reading K4 status…" : "Sending calibration reset…")
        let command = arguments
        worker.async {
            let result = Self.query(command) { progress in
                DispatchQueue.main.async {
                    if self.cancel.isEnabled { self.message.stringValue = progress }
                }
            }
            DispatchQueue.main.async { self.show(result, calibrated: expected != nil) }
        }
    }

    func setWorking(_ value: Bool) {
        working = value
        for control in [transport, address, baud, refresh, check] { control.isEnabled = !value }
        devices.isEnabled = !value && devices.titleOfSelectedItem != "No USB CAT ports found"
        reset.isEnabled = !value && checkedHz != nil
        scan.isEnabled = !value && checkedHz != nil
        cancel.isHidden = !value || cancellationURL == nil
        cancel.isEnabled = !cancel.isHidden
    }

    func show(_ result: [String: Any], calibrated: Bool) {
        if let url = cancellationURL { try? FileManager.default.removeItem(at: url) }
        cancellationURL = nil
        invalidate()
        if result["cancelled"] as? Bool == true {
            message.stringValue = "Scan cancelled. Starting radio settings restored."
        } else if let error = result["error"] as? String {
            message.stringValue = error
        } else if let hz = result["hz"] as? Int, let dbm = result["dbm"] as? Int,
                  let level = result["level"] as? Int, let mode = result["mode"] as? String {
            reading.stringValue = String(format: "%.6f MHz  ·  %d dBm  ·  SSNR level %d",
                                         Double(hz) / 1_000_000, dbm, level)
            if mode != "1" && mode != "2" {
                message.stringValue = "Set the Main receiver to USB or LSB, then check the radio again."
            } else if result["ssnr_active"] as? Bool != true {
                message.stringValue = "Turn on SSNR on the Main receiver, then check the radio again."
            } else {
                checkedHz = hz
                if let quiet = result["scan_hz"] as? Int, let dbm = result["scan_dbm"] as? Int {
                    message.stringValue = String(format: "Reset sent at %.6f MHz (%d dBm). Starting frequency restored.",
                                                 Double(quiet) / 1_000_000, dbm)
                } else {
                    message.stringValue = calibrated
                        ? "Reset sent. Listen to the receiver to check the result."
                        : "Ready to calibrate. The dBm reading is the median of three samples."
                }
            }
        }
        setWorking(false)
    }

    static func query(_ arguments: [String], progress: (String) -> Void) -> [String: Any] {
        guard let resources = Bundle.main.resourceURL else { return ["error": "App resources are missing."] }
        #if arch(arm64)
        let architecture = "arm64"
        #else
        let architecture = "x86_64"
        #endif
        let process = Process()
        process.executableURL = resources.appendingPathComponent("Runtime/\(architecture)/python/bin/python3")
        process.arguments = ["-B", resources.appendingPathComponent("radio.py").path] + arguments
        let output = Pipe()
        process.standardOutput = output
        do {
            try process.run()
            var buffer = Data()
            var result: [String: Any] = [:]
            while let chunk = try output.fileHandleForReading.read(upToCount: 4096), !chunk.isEmpty {
                buffer.append(chunk)
                while let end = buffer.firstIndex(of: 10) {
                    let line = buffer[..<end]
                    buffer.removeSubrange(...end)
                    guard let event = try JSONSerialization.jsonObject(with: line) as? [String: Any] else { continue }
                    if let text = event["progress"] as? String { progress(text) } else { result = event }
                }
            }
            process.waitUntilExit()
            if !result.isEmpty { return result }
        } catch {
            // Scan cleanup cannot be confirmed if the helper returns no result.
        }
        let advice = arguments.contains("--scan-cancel") ? " Check VFO A and TX TEST on the K4." : ""
        return ["error": "Could not read a result from the K4 connection helper." + advice]
    }
}

let application = NSApplication.shared
let delegate = Calibrator()
application.setActivationPolicy(.regular)
application.delegate = delegate
application.run()
