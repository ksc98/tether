//
//  ClipboardHistory.swift
//  Tether
//
//  The clipboard history: the view model's entries, moved here so the
//  Shortcuts actions, which can run with no view model, record into the same
//  list. Kept across launches: a JSON index in Application Support, images as
//  PNG files beside it named by the entry's id.
//

import Foundation
import Observation

@MainActor
@Observable
final class ClipboardHistory {
    static let shared = ClipboardHistory()

    static let maxEntries = 200
    static let maxImages = 40

    // Newest first.
    private(set) var entries: [ClipboardEntry] = []

    private init() {
        entries = ClipboardHistoryArchive.load()
    }

    // Records an entry. A repeat of the newest entry is skipped (a doorbell tap
    // can deliver the same copy twice: the "updated" push after a background
    // wake, then the "content" answering the tap's request). A repeat of an
    // older entry moves it to the top instead of adding a second row.
    // Returns false when nothing changed.
    @discardableResult
    func add(_ entry: ClipboardEntry) -> Bool {
        if let newest = entries.first, newest.holdsSame(as: entry) { return false }
        var entry = entry
        if let index = entries.firstIndex(where: { $0.holdsSame(as: entry) }) {
            // The same id keeps an image's file.
            entry.id = entries.remove(at: index).id
        }
        entries.insert(entry, at: 0)
        prune()
        save()
        return true
    }

    func remove(_ entry: ClipboardEntry) {
        entries.removeAll { $0.id == entry.id }
        save()
    }

    func clear() {
        entries.removeAll()
        save()
    }

    // Drops the oldest entries past the caps on entries and on images.
    private func prune() {
        if entries.count > Self.maxEntries {
            entries.removeLast(entries.count - Self.maxEntries)
        }
        var images = entries.filter { $0.image != nil }.count
        var index = entries.count - 1
        while images > Self.maxImages, index >= 0 {
            if entries[index].image != nil {
                entries.remove(at: index)
                images -= 1
            }
            index -= 1
        }
    }

    private func save() {
        ClipboardHistoryArchive.save(entries)
    }
}

extension ClipboardEntry {
    // Same text, or the same image bytes.
    func holdsSame(as other: ClipboardEntry) -> Bool {
        if let image { return other.image == image }
        return other.image == nil && other.content == content
    }
}
