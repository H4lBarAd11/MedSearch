// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import SwiftUI

/// A shade under the pointer, deeper while pressed.
private struct Shade<S: Shape>: ViewModifier {
    let shape: S
    var pressed = false
    var deep = 0.16
    var behind = false
    var reach: CGFloat = 0
    @State private var over = false
    @Environment(\.isEnabled) private var enabled
    @Environment(\.colorSchemeContrast) private var contrast
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var depth: Double {
        guard enabled, over || pressed else { return 0 }
        return (pressed ? deep : 0.08) * (contrast == .increased ? 1.6 : 1)
    }
    private var shade: some View { shape.fill(Color.primary.opacity(depth)).padding(-reach).allowsHitTesting(false).accessibilityHidden(true) }

    func body(content: Content) -> some View {
        content
            .background { if behind { shade } }
            .overlay { if !behind { shade } }
            .onHover { over = $0 }
            .animation(reduceMotion ? nil : .easeOut(duration: 0.12), value: depth)
    }
}

/// The system's button, shaded.
struct Shaded<S: Shape>: PrimitiveButtonStyle {
    let shape: S
    let border: ButtonBorderShape
    var prominent = false
    func makeBody(configuration: Configuration) -> some View { Face(configuration: configuration, style: self) }

    private struct Face: View {
        let configuration: Configuration
        let style: Shaded
        @GestureState private var pressed = false
        var body: some View {
            Group {
                if style.prominent { Button(configuration).buttonStyle(.borderedProminent) } else { Button(configuration).buttonStyle(.bordered) }
            }
            .buttonBorderShape(style.border)
            #if os(macOS)
            // The system's button already shades a little when pressed.
            .modifier(Shade(shape: style.shape, pressed: pressed, deep: 0.1))
            .simultaneousGesture(DragGesture(minimumDistance: 0).updating($pressed) { _, state, _ in state = true })
            #endif
        }
    }
}

/// Liquid Glass in a capsule, washed with the button's own colour (its tint), the words in that colour.
/// The wash lies over clear glass: SwiftUI gives a style the tint only as something to paint with.
struct TintedGlass: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View { Face(configuration: configuration) }

    private struct Face: View {
        let configuration: Configuration
        @Environment(\.isEnabled) private var enabled
        @Environment(\.controlSize) private var size
        var body: some View {
            let small = size == .small || size == .mini
            configuration.label
                .foregroundStyle(.tint)
                .padding(.horizontal, small ? 9 : 12).padding(.vertical, small ? 3 : 5)
                .background(Capsule().fill(.tint.opacity(0.13)))
                .glassEffect(.regular.interactive(), in: .capsule)
                #if os(macOS)
                .contentShape(.capsule)
                .modifier(Shade(shape: Capsule(), pressed: configuration.isPressed, deep: 0.1))
                #else
                // Apple asks for 44 points a side to touch: the capsule looks as it did, the finger has more.
                .frame(minWidth: 44, minHeight: 44)
                .contentShape(.rect)
                #endif
                .opacity(enabled ? 1 : 0.4)
        }
    }
}

extension ButtonStyle where Self == TintedGlass {
    static var shaded: Self { .init() }
}
extension PrimitiveButtonStyle where Self == GlassProminentButtonStyle {
    /// The one action a sheet is for: the glass filled with its colour.
    static var shadedProminent: Self { .glassProminent }
}
extension PrimitiveButtonStyle where Self == Shaded<Capsule> {
    static var shadedPill: Self { .init(shape: Capsule(), border: .capsule) }
    static var shadedPillProminent: Self { .init(shape: Capsule(), border: .capsule, prominent: true) }
}
extension PrimitiveButtonStyle where Self == Shaded<Circle> {
    static var shadedRoundProminent: Self { .init(shape: Circle(), border: .circle, prominent: true) }
}

/// A button with no border of its own.
struct ShadedPlain<S: Shape>: ButtonStyle {
    let shape: S
    var reach: CGFloat = 0
    var tinted = false
    func makeBody(configuration: Configuration) -> some View {
        Group { if tinted { configuration.label.foregroundStyle(.tint) } else { configuration.label } }
            .modifier(Shade(shape: shape, pressed: configuration.isPressed, behind: true, reach: reach))
            .modifier(Dim())
    }
    private struct Dim: ViewModifier {
        @Environment(\.isEnabled) private var enabled
        func body(content: Content) -> some View { content.opacity(enabled ? 1 : 0.4) }
    }
}

// Round as the glass buttons: one line's height makes a capsule of these corners, more lines a rounded box.
extension ButtonStyle where Self == ShadedPlain<RoundedRectangle> {
    /// A whole row.
    static var shadedRow: Self { .init(shape: .rect(cornerRadius: 16), reach: 4) }
}
extension ButtonStyle where Self == ShadedPlain<Capsule> {
    /// Words or an icon alone.
    static var shadedText: Self { .init(shape: Capsule(), reach: 5, tinted: true) }
}

extension View {
    /// The Mac's plain buttons in a panel or sheet.
    @ViewBuilder func macButtons() -> some View {
        #if os(macOS)
        buttonStyle(.shaded)
        #else
        self
        #endif
    }
    @ViewBuilder func macDefaultButton() -> some View {
        #if os(macOS)
        // A capsule as the rest: on a Mac the system's own is a rounded square.
        buttonStyle(.shadedProminent).buttonBorderShape(.capsule)
        #else
        self
        #endif
    }
    /// On a touch screen, the 44 points a side Apple asks for, around a small control that keeps its look.
    @ViewBuilder func touchTarget() -> some View {
        #if os(iOS)
        frame(minWidth: 44, minHeight: 44).contentShape(.rect)
        #else
        self
        #endif
    }

    /// A 44-point target on iOS that takes no room: the glyph keeps its own size in the layout.
    @ViewBuilder func touchTargetInPlace() -> some View {
        #if os(iOS)
        padding(14).contentShape(.rect).padding(-14)
        #else
        self
        #endif
    }

    func hoverShade() -> some View { modifier(Shade(shape: Capsule())) }
}
