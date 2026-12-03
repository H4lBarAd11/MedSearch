// Confirms with Touch ID, or the password without it. Exit 0: confirmed; 1: not.
import Foundation
import LocalAuthentication

let reason = CommandLine.arguments.count > 1 ? CommandLine.arguments[1]
                                              : "renew the signing of your apps"
let context = LAContext()
context.localizedFallbackTitle = "Use Password"
var error: NSError?
let policy: LAPolicy = context.canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: &error)
    ? .deviceOwnerAuthenticationWithBiometrics : .deviceOwnerAuthentication
let done = DispatchSemaphore(value: 0)
var confirmed = false
context.evaluatePolicy(policy, localizedReason: reason) { ok, _ in
    confirmed = ok
    done.signal()
}
// Ten minutes.
if done.wait(timeout: .now() + 600) == .timedOut { exit(1) }
exit(confirmed ? 0 : 1)
