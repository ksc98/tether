// A shortcut press expresses intent to send a new phone copy, even if the
// desktop also changed. iOS doesn't supply a copy timestamp to Shortcuts.
enum ClipboardSync {
    enum Action { case push, pull, keep }

    static func action(phone: String, desktop: String, last: String,
                       desktopChanged: Bool, previousInput: String?,
                       secondsSincePress: Double) -> Action {
        guard phone != desktop else { return .keep }
        // A second Get Clipboard can run before the first Copy to Clipboard
        // finishes. A later deliberate re-copy must still be able to push.
        let repeatPress = phone == previousInput && secondsSincePress >= 0 && secondsSincePress < 2
        if !phone.isEmpty && phone != last && !repeatPress { return .push }
        if !desktop.isEmpty && (desktopChanged || phone.isEmpty || repeatPress) { return .pull }
        return .keep
    }
}
