pragma Singleton
import QtQuick

QtObject {
    id: theme

    property bool dark: true
    property bool lowEnd: false

    readonly property color primary: dark ? "#D3D6DB" : "#3B4047"
    readonly property color inkPrimary: dark ? "#1B1D20" : "#FFFFFF"
    readonly property color primaryContainer: dark ? "#3A3E44" : "#DDE0E5"
    readonly property color inkPrimaryContainer: dark ? "#EDEEF0" : "#1B1D20"
    readonly property color secondary: dark ? "#B6BAC0" : "#585C62"
    readonly property color secondaryContainer: dark ? "#33373C" : "#E1E3E7"
    readonly property color inkSecondaryContainer: dark ? "#E1E3E6" : "#1B1D20"
    readonly property color tertiary: dark ? "#B6BAC0" : "#585C62"
    readonly property color tertiaryContainer: dark ? "#3A3E44" : "#DDE0E5"
    readonly property color inkTertiaryContainer: dark ? "#E1E3E6" : "#1B1D20"
    readonly property color error: dark ? "#FFB4AB" : "#BA1A1A"
    readonly property color errorContainer: dark ? "#93000A" : "#FFDAD6"
    readonly property color inkErrorContainer: dark ? "#FFDAD6" : "#410002"
    readonly property color surface: dark ? "#1B1C1E" : "#F5F5F6"
    readonly property color surfaceDim: dark ? "#1B1C1E" : "#D9DADC"
    readonly property color surfaceBright: dark ? "#3A3C40" : "#F5F5F6"
    readonly property color surfaceContainerLowest: dark ? "#151617" : "#FFFFFF"
    readonly property color surfaceContainerLow: dark ? "#1F2022" : "#F0F0F2"
    readonly property color surfaceContainer: dark ? "#242527" : "#EAEAEC"
    readonly property color surfaceContainerHigh: dark ? "#2D2E31" : "#E4E4E6"
    readonly property color surfaceContainerHighest: dark ? "#37383C" : "#DEDEE0"
    readonly property color inkSurface: dark ? "#E6E7E9" : "#1B1C1E"
    readonly property color inkSurfaceVariant: dark ? "#B0B3B9" : "#47494E"
    readonly property color outline: dark ? "#878A90" : "#76787D"
    readonly property color outlineVariant: dark ? "#45474B" : "#C4C6CA"
    readonly property color scrim: "#000000"

    readonly property color inkError: dark ? "#690005" : "#FFFFFF"

    readonly property color glass: alpha(surfaceContainer, lowEnd ? 0.94 : 0.72)
    readonly property color glassHigh: alpha(surfaceContainerHigh, lowEnd ? 0.96 : 0.78)
    readonly property color cardFill: alpha(surfaceContainerHighest, lowEnd ? 0.5 : 0.42)
    readonly property color cardSelected: alpha(primaryContainer, 0.78)
    readonly property color iceStroke: alpha(inkSurface, 0.08)

    readonly property int none: 0
    readonly property int xs: 4
    readonly property int sm: 8
    readonly property int md: 12
    readonly property int lg: 16
    readonly property int lgInc: 20
    readonly property int xl: 28
    readonly property int xlInc: 32
    readonly property int xxl: 48

    readonly property string font: "Inter"
    readonly property string display: Qt.fontFamilies().indexOf("Inter Display") >= 0 ? "Inter Display" : "Inter"
    readonly property string mono: "JetBrains Mono"
    readonly property string symbols: "Material Symbols Rounded"
    readonly property bool hasSymbols: Qt.fontFamilies().indexOf(symbols) >= 0

    readonly property var displayL: ({ size: 57, line: 64, weight: 400 })
    readonly property var displayM: ({ size: 45, line: 52, weight: 400 })
    readonly property var displayS: ({ size: 36, line: 44, weight: 400 })
    readonly property var headlineL: ({ size: 32, line: 40, weight: 500 })
    readonly property var headlineM: ({ size: 28, line: 36, weight: 500 })
    readonly property var headlineS: ({ size: 24, line: 32, weight: 500 })
    readonly property var titleL: ({ size: 22, line: 28, weight: 600 })
    readonly property var titleM: ({ size: 16, line: 24, weight: 600 })
    readonly property var titleS: ({ size: 14, line: 20, weight: 600 })
    readonly property var bodyL: ({ size: 16, line: 24, weight: 500 })
    readonly property var bodyM: ({ size: 14, line: 20, weight: 500 })
    readonly property var bodyS: ({ size: 12, line: 16, weight: 500 })
    readonly property var labelL: ({ size: 14, line: 20, weight: 600 })
    readonly property var labelM: ({ size: 12, line: 16, weight: 600 })
    readonly property var labelS: ({ size: 11, line: 16, weight: 600 })

    function alpha(c, a) {
        return Qt.rgba(c.r, c.g, c.b, a)
    }

    function mix(a, b, t) {
        return Qt.rgba(a.r + (b.r - a.r) * t, a.g + (b.g - a.g) * t, a.b + (b.b - a.b) * t, a.a + (b.a - a.a) * t)
    }

    function layer(base, content, state) {
        return mix(base, content, state)
    }
}
