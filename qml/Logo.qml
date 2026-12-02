import QtQuick

Image {
    id: logo

    property int size: 36

    width: size
    height: size
    source: Qt.resolvedUrl("fiordland.svg")
    sourceSize.width: size * 2
    sourceSize.height: size * 2
    fillMode: Image.PreserveAspectFit
    smooth: true
    mipmap: true
}
