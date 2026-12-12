//
//  ClipboardHistoryArchive.swift
//  Tether
//
//  The clipboard history's file format: a JSON index in Application Support,
//  images as PNG files beside it, named by the entry's id so each is written
//  once. ClipboardHistory reads it at startup and writes it after each change.
//

import Foundation

enum ClipboardHistoryArchive {
    private enum Source: Codable {
        case local(String)
        case remote(String)
    }

    private struct Record: Codable {
        let id: UUID
        let content: String
        let timestamp: Date
        let source: Source
        let imageFile: String?
        // Optional so an index written without it still decodes.
        let peerKind: PeerKind?
    }

    private static var directory: URL {
        FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("ClipboardHistory", isDirectory: true)
    }

    private static var indexURL: URL { directory.appendingPathComponent("index.json") }
    private static var imagesDirectory: URL { directory.appendingPathComponent("images", isDirectory: true) }

    // The saved history, newest first. An entry whose image file is gone is skipped.
    static func load() -> [ClipboardEntry] {
        guard let data = try? Data(contentsOf: indexURL) else { return [] }
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        guard let records = try? decoder.decode([Record].self, from: data) else { return [] }
        return records.compactMap { record in
            var image: Data?
            if let file = record.imageFile {
                guard let png = try? Data(contentsOf: imagesDirectory.appendingPathComponent(file)) else { return nil }
                image = png
            }
            let source: ClipboardEntry.ClipboardSource
            switch record.source {
            case .local(let name): source = .local(name)
            case .remote(let name): source = .remote(name)
            }
            return ClipboardEntry(
                id: record.id,
                content: record.content,
                timestamp: record.timestamp,
                source: source,
                image: image,
                peer: record.peerKind ?? .desktop
            )
        }
    }

    // Writes `entries` as the saved history, and removes image files no entry uses.
    static func save(_ entries: [ClipboardEntry]) {
        let fm = FileManager.default
        try? fm.createDirectory(at: imagesDirectory, withIntermediateDirectories: true)

        var used = Set<String>()
        let records = entries.map { entry -> Record in
            var file: String?
            if let png = entry.image {
                let name = "\(entry.id.uuidString).png"
                let url = imagesDirectory.appendingPathComponent(name)
                if !fm.fileExists(atPath: url.path) {
                    try? png.write(to: url, options: .atomic)
                }
                used.insert(name)
                file = name
            }
            let source: Source
            switch entry.source {
            case .local(let name): source = .local(name)
            case .remote(let name): source = .remote(name)
            }
            return Record(
                id: entry.id,
                content: entry.content,
                timestamp: entry.timestamp,
                source: source,
                imageFile: file,
                peerKind: entry.source.isRemote ? entry.peer : nil
            )
        }

        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        if let data = try? encoder.encode(records) {
            try? data.write(to: indexURL, options: .atomic)
        }
        for name in (try? fm.contentsOfDirectory(atPath: imagesDirectory.path)) ?? [] where !used.contains(name) {
            try? fm.removeItem(at: imagesDirectory.appendingPathComponent(name))
        }
    }
}
