import QtQuick

Item {
    id: backdrop

    property string source
    property string softSource
    property real blur: 0
    readonly property bool hasImage: sharp.status === Image.Ready
    readonly property bool covered: hasImage && soft.status === Image.Ready && (blur <= 0 || blur >= 1)

    Rectangle {
        anchors.fill: parent
        visible: !backdrop.covered
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#161718" }
            GradientStop { position: 0.55; color: "#131415" }
            GradientStop { position: 1.0; color: "#0B0C0D" }
        }
    }

    Rectangle {
        visible: !backdrop.hasImage
        width: parent.width * 1.2
        height: width
        x: parent.width * 0.35
        y: parent.height * 0.25
        radius: width / 2
        color: Theme.alpha(Theme.tertiary, 0.06)
    }

    Image {
        id: sharp
        anchors.fill: parent
        source: backdrop.source
        fillMode: Image.PreserveAspectCrop
        sourceSize.width: 2560
        asynchronous: true
        cache: true
        opacity: 1 - backdrop.blur
        visible: opacity > 0.01
    }

    Image {
        id: soft
        anchors.fill: parent
        source: backdrop.softSource
        fillMode: Image.PreserveAspectCrop
        smooth: true
        mipmap: false
        asynchronous: true
        opacity: backdrop.blur
        visible: opacity > 0.01
    }

    Behavior on blur {
        enabled: Motion.animate
        NumberAnimation { duration: Motion.durExtraLong; easing.type: Easing.BezierSpline; easing.bezierCurve: Motion.standard }
    }
}
