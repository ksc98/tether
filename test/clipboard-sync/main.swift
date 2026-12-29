// swiftc apple/Tether/Intents/ClipboardSync.swift test/clipboard-sync/main.swift -o /tmp/test-sync && /tmp/test-sync
func check(_ phone: String, _ desktop: String, _ expected: ClipboardSync.Action,
           last: String = "old", changed: Bool = true, previous: String? = nil, elapsed: Double = 10) {
    let action = ClipboardSync.action(phone: phone, desktop: desktop, last: last,
                                      desktopChanged: changed, previousInput: previous,
                                      secondsSincePress: elapsed)
    precondition(action == expected, "Unexpected action for \(phone), \(desktop)")
}

check("new", "image:desktop", .push)
check("image:phone", "desktop", .push)
check("new", "desktop", .push, last: "", changed: false)
check("old", "desktop", .pull)
check("", "desktop", .pull, changed: false)
check("same", "same", .keep)
check("old", "desktop", .pull, last: "desktop", changed: false, previous: "old", elapsed: 0.3)
check("old", "desktop", .push, last: "desktop", changed: false, previous: "old", elapsed: 2)
check("new", "desktop", .push, last: "desktop", changed: false, previous: "old", elapsed: 0.3)
check("", "", .keep)
