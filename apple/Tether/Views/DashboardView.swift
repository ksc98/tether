//
//  DashboardView.swift
//  Tether
//
//  Main dashboard: connection status, discovered hosts, quick actions.
//

import SwiftUI
import TetherFramework

struct DashboardView: View {
    @Environment(TetherViewModel.self) private var viewModel

    @State private var manualHost = ""
    @State private var manualPort = "5134"
    @State private var showManualConnect = false
    @State private var bluetoothHosts: [DiscoveredHost] = []
    @State private var bluetoothSearching = false
    @State private var bluetoothSearched = false

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 20) {
                    // Status Card
                    statusCard

                    // Speed test and quick actions (when connected)
                    if viewModel.appState == .connected {
                        speedTestCard
                        quickActions
                    }

                    #if os(iOS)
                    if viewModel.showBackgroundDeliveryNudge {
                        backgroundDeliveryNudge
                    }
                    #endif

                    // Discovered Hosts (when not connected)
                    if viewModel.appState != .connected {
                        discoveredHostsSection
                    }
                }
                .padding()
            }
            .background(Color.groupedBackground)
            .navigationTitle("Tether")
            .toolbar {
                ToolbarItem(placement: .primaryAction) {
                    if viewModel.appState == .connected {
                        Button {
                            viewModel.disconnect()
                        } label: {
                            Image(systemName: "xmark.circle.fill")
                                .foregroundStyle(.secondary)
                        }
                        .accessibilityLabel("Disconnect")
                    } else {
                        Button {
                            showManualConnect.toggle()
                        } label: {
                            Image(systemName: "network")
                                .foregroundStyle(.teal)
                        }
                        .accessibilityLabel("Connect Manually")
                    }
                }
            }
            .sheet(isPresented: $showManualConnect) {
                manualConnectSheet
                    .onAppear(perform: prefillManualConnect)
            }
        }
    }

    // MARK: - Status Card

    private var statusCard: some View {
        VStack(spacing: 16) {
            // Large icon
            ZStack {
                Circle()
                    .fill(statusGradient)
                    .frame(width: 80, height: 80)

                Image(systemName: statusIcon)
                    .font(.system(size: 32, weight: .medium))
                    .foregroundStyle(.white)
            }
            .shadow(color: statusAccentColor.opacity(0.4), radius: 12, y: 4)
            .accessibilityHidden(true)

            VStack(spacing: 6) {
                if let deviceName = viewModel.connectedDeviceName,
                   viewModel.appState == .connected
                {
                    Text(deviceName)
                        .font(.title2.weight(.semibold))

                    ConnectionStatusView(state: viewModel.appState)
                } else {
                    Text("No Connection")
                        .font(.title2.weight(.semibold))

                    ConnectionStatusView(state: viewModel.appState)
                }
            }

            // Fingerprint
            if !viewModel.certificateManager.myFingerprint.isEmpty {
                VStack(spacing: 4) {
                    Text("Your Fingerprint")
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                        .textCase(.uppercase)

                    Text(formatFingerprint(viewModel.certificateManager.myFingerprint))
                        .font(.system(.caption, design: .monospaced))
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                        .textSelection(.enabled)
                }
                .padding(.top, 4)
            }
        }
        .padding(24)
        .frame(maxWidth: .infinity)
        .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 20))
    }

    private var statusIcon: String {
        switch viewModel.appState {
        case .connected: "link"
        case .connecting, .pairing: "arrow.triangle.2.circlepath"
        case .discovering: "magnifyingglass"
        case .disconnected: "link.badge.plus"
        }
    }

    private var statusAccentColor: Color {
        switch viewModel.appState {
        case .connected: .green
        case .connecting, .pairing, .discovering: .orange
        case .disconnected: .teal
        }
    }

    private var statusGradient: LinearGradient {
        LinearGradient(
            colors: [statusAccentColor, statusAccentColor.opacity(0.7)],
            startPoint: .topLeading,
            endPoint: .bottomTrailing
        )
    }

    // MARK: - Speed Test

    private var speedTestCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("Speed Test")
                    .font(.headline)
                    .foregroundStyle(.secondary)
                Spacer()
                if let phase = viewModel.speedTestPhase {
                    Text(phase.rawValue)
                        .font(.caption2.weight(.medium))
                        .foregroundStyle(.secondary)
                } else if let result = viewModel.speedTestResult {
                    Text(result.measuredAt, style: .relative)
                        .font(.caption2)
                        .foregroundStyle(.tertiary)
                }
            }

            HStack(spacing: 12) {
                if viewModel.speedTestRunning {
                    VStack(alignment: .leading, spacing: 6) {
                        ProgressView(value: viewModel.speedTestProgress)
                            .tint(.teal)
                        Text(viewModel.speedTestPhase == .ping
                             ? "Measuring round trip…"
                             : String(format: "%.0f Mb/s", viewModel.speedTestLiveRate))
                            .font(.caption.monospacedDigit())
                            .foregroundStyle(.secondary)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                } else if let result = viewModel.speedTestResult {
                    speedTestStat(title: "Ping", value: String(format: "%.0f", result.roundTripMilliseconds), unit: "ms")
                    speedTestStat(title: "Up", value: String(format: "%.0f", result.uploadMegabitsPerSecond), unit: "Mb/s")
                    speedTestStat(title: "Down", value: String(format: "%.0f", result.downloadMegabitsPerSecond), unit: "Mb/s")
                } else if let error = viewModel.speedTestError {
                    Text(error)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .frame(maxWidth: .infinity, alignment: .leading)
                } else {
                    Text("Measures the Wi-Fi link to the desktop, about ten seconds.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }

                Button {
                    viewModel.runSpeedTest()
                } label: {
                    Group {
                        if viewModel.speedTestRunning {
                            ProgressView()
                        } else {
                            Label("Run", systemImage: "gauge.with.needle")
                                .labelStyle(.titleAndIcon)
                        }
                    }
                    .font(.subheadline.weight(.semibold))
                    .frame(minWidth: 72)
                    .padding(.vertical, 10)
                    .padding(.horizontal, 12)
                    .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 12))
                }
                .buttonStyle(.plain)
                .disabled(viewModel.speedTestRunning)
            }
        }
    }

    private func speedTestStat(title: LocalizedStringKey, value: String, unit: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(title)
                .font(.caption2)
                .foregroundStyle(.secondary)
            HStack(alignment: .firstTextBaseline, spacing: 3) {
                Text(value)
                    .font(.title3.weight(.semibold).monospacedDigit())
                Text(unit)
                    .font(.caption2)
                    .foregroundStyle(.secondary)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    // MARK: - Quick Actions

    private var quickActions: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Quick Actions")
                .font(.headline)
                .foregroundStyle(.secondary)

            HStack(spacing: 12) {
                actionButton(
                    title: "Send Clipboard",
                    icon: "doc.on.clipboard.fill",
                    color: .teal
                ) {
                    viewModel.sendClipboard()
                }

                actionButton(
                    title: "Get Clipboard",
                    icon: "arrow.down.doc.fill",
                    color: .indigo
                ) {
                    viewModel.requestClipboard()
                }
            }
        }
    }

    #if os(iOS)
    private var backgroundDeliveryNudge: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top, spacing: 12) {
                Image(systemName: "bell.badge")
                    .font(.title3)
                    .foregroundStyle(.teal)
                    .accessibilityHidden(true)

                VStack(alignment: .leading, spacing: 4) {
                    Text("Receive while Tether is closed")
                        .font(.subheadline.weight(.semibold))
                    Text("Get files and clipboard from your computer, even when closed.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }

            HStack {
                Button("Not Now") {
                    viewModel.dismissBackgroundDeliveryNudge()
                }
                .buttonStyle(.bordered)

                Button("Turn On") {
                    viewModel.backgroundDelivery = true
                }
                .buttonStyle(.borderedProminent)
                .tint(.teal)
            }
            .frame(maxWidth: .infinity, alignment: .trailing)
        }
        .padding()
        .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 14))
    }
    #endif

    private func actionButton(
        title: LocalizedStringKey,
        icon: String,
        color: Color,
        action: @escaping () -> Void
    ) -> some View {
        Button(action: action) {
            VStack(spacing: 10) {
                Image(systemName: icon)
                    .font(.title2)
                    .foregroundStyle(color)
                    .accessibilityHidden(true)

                Text(title)
                    .font(.caption.weight(.medium))
                    .foregroundStyle(.primary)
            }
            .frame(maxWidth: .infinity)
            .padding(.vertical, 16)
            .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 14))
        }
        .buttonStyle(.plain)
    }

    // MARK: - Discovered Hosts

    private var discoveredHostsSection: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("Discovered Devices")
                    .font(.headline)
                    .foregroundStyle(.secondary)

                Spacer()

                if viewModel.discovery.isScanning {
                    ProgressView()
                        .controlSize(.small)
                }
            }

            if viewModel.discovery.hosts.isEmpty {
                VStack(spacing: 12) {
                    Image(systemName: "radar")
                        .font(.system(size: 36))
                        .foregroundStyle(.tertiary)
                        .accessibilityHidden(true)

                    Text("Searching for tetherd on your network…")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)

                    Text("Make sure tetherd is running on your Linux machine.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 32)
            } else {
                ForEach(viewModel.discovery.hosts) { host in
                    Button {
                        viewModel.connectTo(host: host)
                    } label: {
                        HStack(spacing: 14) {
                            Image(systemName: "desktopcomputer")
                                .font(.title3)
                                .foregroundStyle(.teal)
                                .frame(width: 36)
                                .accessibilityHidden(true)

                            VStack(alignment: .leading, spacing: 2) {
                                Text(host.name)
                                    .font(.body.weight(.medium))
                                    .foregroundStyle(.primary)

                                if !host.fingerprint.isEmpty {
                                    Text(formatFingerprint(String(host.fingerprint.prefix(16))) + "…")
                                        .font(.system(.caption2, design: .monospaced))
                                        .foregroundStyle(.secondary)
                                }
                            }

                            Spacer()

                            if viewModel.certificateManager.isHostKnown(host.fingerprint) {
                                Image(systemName: "checkmark.shield.fill")
                                    .foregroundStyle(.green)
                                    .font(.subheadline)
                                    .accessibilityLabel("Paired")
                            }

                            Image(systemName: "chevron.right")
                                .font(.caption)
                                .foregroundStyle(.tertiary)
                                .accessibilityHidden(true)
                        }
                        .padding(14)
                        .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 14))
                    }
                    .buttonStyle(.plain)
                }
            }
        }
    }

    // MARK: - Manual Connect Sheet

    private var manualConnectSheet: some View {
        NavigationStack {
            Form {
                Section("Host") {
                    TextField("Host or IP", text: $manualHost)
                        .urlInput()
                        .autocorrectionDisabled()

                    TextField("Port", text: $manualPort)
                        .numberInput()
                }

                Section {
                    Button("Connect") {
                        let port = UInt16(manualPort) ?? 5134
                        viewModel.connectTo(host: manualHost, port: port)
                        showManualConnect = false
                    }
                    .disabled(manualHost.isEmpty)
                }

                bluetoothSection
            }
            .navigationTitle("Manual Connection")
            .inlineNavigationTitle()
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { showManualConnect = false }
                }
            }
        }
        .presentationDetents([.medium])
    }

    // For networks that block mDNS: the computer reports its address over the Bluetooth bond.
    private var bluetoothSection: some View {
        Section {
            Button(action: findOverBluetooth) {
                HStack {
                    Label("Find over Bluetooth", systemImage: "antenna.radiowaves.left.and.right")
                    Spacer()
                    if bluetoothSearching {
                        ProgressView()
                    }
                }
            }
            .disabled(bluetoothSearching)

            ForEach(bluetoothHosts) { host in
                Button(host.name) {
                    viewModel.connectTo(host: host)
                    showManualConnect = false
                }
            }
        } footer: {
            if bluetoothSearched && !bluetoothSearching && bluetoothHosts.isEmpty {
                Text("No computer found. Pair this \(ThisDevice.name) with your computer in Bluetooth settings and make sure tetherd is running.")
            }
        }
    }

    // MARK: - Helpers

    private func findOverBluetooth() {
        bluetoothSearching = true
        Task {
            let hosts = await viewModel.bluetooth.lookup()
            bluetoothSearching = false
            bluetoothSearched = true
            bluetoothHosts = hosts
            if hosts.count == 1 {
                viewModel.connectTo(host: hosts[0])
                showManualConnect = false
            }
        }
    }

    // Seed the sheet with the address that last worked, so recovering a connection
    // discovery cannot make is a tap rather than a retype.
    private func prefillManualConnect() {
        bluetoothHosts = []
        bluetoothSearched = false
        let lastFingerprint = viewModel.certificateManager.lastConnectedFingerprint
        guard manualHost.isEmpty,
              let endpoint = lastFingerprint.flatMap(ShareSender.endpoint(for:)) ?? ShareSender.mostRecentEndpoint()
        else { return }
        manualHost = endpoint.host
        manualPort = String(endpoint.port)
    }

    private func formatFingerprint(_ fp: String) -> String {
        var result = ""
        for (i, char) in fp.enumerated() {
            if i > 0 && i % 2 == 0 { result += ":" }
            result.append(char)
        }
        return result
    }
}

#Preview {
    DashboardView()
        .environment(TetherViewModel())
        .preferredColorScheme(.dark)
}
