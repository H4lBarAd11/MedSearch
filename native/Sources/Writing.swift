// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import Foundation
#if os(iOS)
import BackgroundTasks
import UIKit
#endif

/// An answer the AI is writing. On iPhone and iPad it goes on while you are in another app: iOS shows it on the
/// lock screen and in the Dynamic Island, and lets it be stopped there. The built-in model may not use the GPU
/// in the background: it pauses there, and goes on when MedSearch is back on the screen. Nothing on a Mac.
@MainActor
final class Writing {
    #if os(iOS)
    private let title: String
    private var task: BGContinuedProcessingTask?
    private var fallback: UIBackgroundTaskIdentifier = .invalid
    private var pieces: Int64 = 0
    private var ended = false
    private static var open: [ObjectIdentifier: Writing] = [:]
    #endif

    /// `what` as the lock screen says it ("Explaining a paper"); `detail` beneath it.
    init(_ what: String, _ detail: String) {
        #if os(iOS)
        title = what
        Self.watch()
        let id = (Bundle.main.bundleIdentifier ?? "com.halbarad.medsearch") + ".answer." + UUID().uuidString
        // Registered for this answer alone, before it is asked for: a name may be registered once.
        let registered = BGTaskScheduler.shared.register(forTaskWithIdentifier: id, using: .main) { [weak self] task in
            MainActor.assumeIsolated {
                guard let task = task as? BGContinuedProcessingTask else { return }
                guard let self, !self.ended else { task.setTaskCompleted(success: true); return }
                self.started(task)
            }
        }
        let request = BGContinuedProcessingTaskRequest(identifier: id, title: what, subtitle: Self.short(detail))
        request.strategy = .fail
        do {
            guard registered else { throw CocoaError(.featureUnsupported) }
            try BGTaskScheduler.shared.submit(request)
        } catch {
            // Without it, the half-minute iOS gives any app that asks.
            fallback = UIApplication.shared.beginBackgroundTask(withName: what) { [weak self] in self?.letGo() }
        }
        Self.open[ObjectIdentifier(self)] = self
        #endif
    }

    /// A piece of the answer came.
    func step() {
        #if os(iOS)
        pieces += 1
        // How long an answer will be isn't known: the bar fills toward nine tenths, then waits for the end.
        task?.progress.completedUnitCount = min(90, 10 + pieces / 8)
        #endif
    }

    /// Written, stopped or failed.
    func end() {
        #if os(iOS)
        guard !ended else { return }
        ended = true
        if let task {
            task.progress.completedUnitCount = 100
            task.setTaskCompleted(success: true)
        }
        letGo()
        #endif
    }

    #if os(iOS)
    private func started(_ task: BGContinuedProcessingTask) {
        self.task = task
        task.progress.totalUnitCount = 100
        task.progress.completedUnitCount = min(90, 10 + pieces / 8)
        task.expirationHandler = { [weak self, weak task] in
            // Stopped from the lock screen, or by iOS: the answer goes on only while MedSearch is on the screen.
            // iOS ends an app that doesn't complete an expired task.
            task?.setTaskCompleted(success: false)
            Task { @MainActor in self?.task = nil }
        }
        if UIApplication.shared.applicationState == .background { say(paused: Self.builtInWriting) }
    }

    private func letGo() {
        if fallback != .invalid { UIApplication.shared.endBackgroundTask(fallback); fallback = .invalid }
        Self.open[ObjectIdentifier(self)] = nil
    }

    private func say(paused: Bool) {
        task?.updateTitle(title, subtitle: paused ? "Paused: open MedSearch to go on" : "Writing…")
    }

    private static func short(_ s: String) -> String { s.count > 60 ? String(s.prefix(59)) + "…" : s }

    // ── The built-in model, as the app leaves the screen and comes back ──

    private static var watching = false

    /// From launch: the built-in model's one-line summaries need the pause too, before any answer is written.
    static func watch() {
        guard !watching else { return }
        watching = true
        let centre = NotificationCenter.default
        // Work sent to the GPU before the app is in the background finishes; after, iOS refuses it.
        centre.addObserver(forName: UIApplication.didEnterBackgroundNotification, object: nil, queue: .main) { _ in
            MainActor.assumeIsolated {
                library("ms_pause").map { unsafeBitCast($0, to: (@convention(c) (Int32) -> Void).self)(1) }
                let paused = builtInWriting
                for w in open.values { w.say(paused: paused) }
            }
        }
        centre.addObserver(forName: UIApplication.willEnterForegroundNotification, object: nil, queue: .main) { _ in
            MainActor.assumeIsolated {
                library("ms_pause").map { unsafeBitCast($0, to: (@convention(c) (Int32) -> Void).self)(0) }
                for w in open.values { w.say(paused: false) }
            }
        }
    }

    private static var builtInWriting: Bool {
        library("ms_writing").map { unsafeBitCast($0, to: (@convention(c) () -> Int32).self)() > 0 } ?? false
    }

    /// The built-in model's library: the one Python loads (the same file, so the same pause), loaded here
    /// if Python hasn't yet, or a model starting while the app is away would not know to wait.
    private static func library(_ name: String) -> UnsafeMutableRawPointer? {
        guard let url = Bundle.main.privateFrameworksURL?.appending(path: "MedSearchLLM.framework/MedSearchLLM"),
              let handle = dlopen(url.resolvingSymlinksInPath().path, RTLD_LAZY) else { return nil }
        return dlsym(handle, name)
    }
    #endif
}
