import QtQuick

Item {
    id: ai
    property string source
    property string name
    property int size: 40
    width: size
    height: size
    Image {
        id: img
        anchors.fill: parent
        source: ai.source
        sourceSize.width: ai.size * 2
        sourceSize.height: ai.size * 2
        fillMode: Image.PreserveAspectFit
        smooth: true
        mipmap: true
        asynchronous: true
        visible: status === Image.Ready
    }
    Rectangle {
        anchors.fill: parent
        visible: img.status !== Image.Ready
        radius: ai.size * 0.28
        color: Theme.primaryContainer
        Txt {
            anchors.centerIn: parent
            text: ai.name.length ? ai.name.charAt(0).toUpperCase() : "?"
            role: ai.size >= 56 ? Theme.headlineS : Theme.titleM
            color: Theme.inkPrimaryContainer
        }
    }
}
